"""Exercise the real offline authorities, fixture venue, and frozen V11 together."""

import runpy
import subprocess
import sys
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from research_factory import Bar
from shared_features import FeatureSpec
from strategy_v6 import BarEvent as V11BarEvent
from strategy_v6 import Runtime, feature_combinations
from trishul.a24.brahma import BarEvent
from trishul.a24.decision import Candidate, DecisionEngine
from trishul.a24.features import FeatureCoordinator
from trishul.a24.protective_exit import protective_receipt, reconcile_exit
from trishul.a24.registry import StrategyRegistry
from trishul.contracts.execution import ExecutionReport
from trishul.contracts.guardian import GuardianResolution
from trishul.contracts.identity import StrategyIdentity
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.types import decode_contract
from trishul.dashboard.service import ALL_SCOPES, DashboardService, Principal
from trishul.offline.observer import FixtureObserver
from trishul.offline.runtime import OfflineRuntime
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
from trishul.shiva.execution import Shiva
from trishul.shiva.protected_fixture import position_id
from trishul.shiva.simulator import SimulatedBroker, next_report

GUARD = runpy.run_path(str(Path(__file__).with_name("test_guardian.py")))
FIXTURE = GUARD["FIXTURE"]
OWNER = GUARD["OWNER"]


def bar(strategy, at, sequence, price):
    return BarEvent(
        strategy.instrument,
        "M1",
        sequence,
        Bar(
            event_at=at,
            available_at=at,
            open=price,
            low=price,
            high=price,
            close=price,
            timeframe="M1",
        ),
    )


def setup(tmp_path, *, lose_ack=False, feature_name="features.sqlite"):
    risk_path = tmp_path / "risk.sqlite"
    feature_path = tmp_path / feature_name
    registry_path = tmp_path / "registry.sqlite"
    kit = FIXTURE["prepare"]()
    sizing = kit.request.sizing
    spec = FeatureSpec("sma", period=3)
    strategy = next(
        feature_combinations(
            name="a24-fixture",
            instrument=kit.request.signal.instrument_id,
            timeframe="M1",
            specifications=(spec,),
            thresholds=(sizing.entry - Decimal("0.00001"),),
            quantity=Decimal(1),
            stop_distance=sizing.entry - sizing.stop,
            take_distance=sizing.entry - sizing.stop,
        )
    )
    identity = StrategyIdentity(
        schema_version=1,
        strategy_id=strategy.identity,
        revision=str(strategy.version),
        artifact_digest=strategy.configuration_digest,
    )
    signal_template = kit.request.signal.model_copy(update={"strategy": identity})
    kit = replace(
        kit,
        request=kit.request.model_copy(
            update={
                "signal": signal_template,
                "approval": kit.request.approval.model_copy(update={"strategy": identity}),
            }
        ),
    )
    db, clock, (ready,) = GUARD["use"](risk_path, kit)
    policy, pair, _ = GUARD["healthy"](db, ready)
    account = ready.request.session.account
    subscriptions = ((strategy.instrument, "M1", spec),)
    registry = StrategyRegistry(registry_path, frozenset({"reviewer"}))
    approve(registry, strategy)
    accounts = {"primary": account}
    feature = FeatureCoordinator(feature_path, subscriptions)
    broker = SimulatedBroker(lose_ack=lose_ack)
    engine = DecisionEngine.recover(
        registry, accounts, db, Shiva(db, broker), feature, ((strategy, "primary"),)
    )
    baseline = Runtime((strategy,), (registry.approval(strategy, "primary"),), ("primary",))
    for sequence in range(1, 4):
        at = clock.at - timedelta(minutes=3 - sequence)
        event = bar(strategy, at, sequence, sizing.entry)
        emissions = engine.runtime.ingest(event, at=at)
        expected = baseline.on_market(
            V11BarEvent(sequence, strategy.instrument, "M1", event.bar), now=at
        )
        assert len(emissions) == len(expected)
        if emissions:
            assert replace(emissions[0].source, evaluated_monotonic_ns=0) == replace(
                expected[0], evaluated_monotonic_ns=0
            )
    (entry,) = emissions
    signal = entry.signal
    assert signal is not None and signal.side == "buy"
    admission = FIXTURE["admission"](ready, pair)
    admission = admission.model_copy(
        update={
            "request": admission.request.model_copy(update={"signal": signal}),
        }
    )
    candidate = Candidate("primary", strategy, signal, admission)
    intent_id = allocation_intent_id(signal, account)

    def recover(*strategies):
        reopened = GuardianLedger(risk_path, clock, db.trust)
        registry = StrategyRegistry(registry_path, frozenset({"reviewer"}))
        return DecisionEngine.recover(
            registry,
            accounts,
            reopened,
            Shiva(reopened, SimulatedBroker()),
            FeatureCoordinator(feature_path, subscriptions),
            tuple((version, "primary") for version in strategies),
        )

    return (
        db,
        clock,
        ready,
        policy,
        strategy,
        registry,
        broker,
        engine,
        candidate,
        intent_id,
        recover,
    )


def approve(registry, strategy):
    registry.propose(strategy, "proposer")
    registry.approve(
        strategy,
        reviewer="reviewer",
        evidence="a" * 64,
        deployment="active",
        accounts=("primary",),
    )


@pytest.mark.parametrize("trigger", ["stop", "take", "strategy"])
def test_protected_lifecycle_restarts_and_preserves_revoked_owner(tmp_path, trigger):
    db, clock, ready, policy, strategy, registry, broker, engine, candidate, intent_id, recover = (
        setup(tmp_path, lose_ack=trigger == "stop")
    )
    entry = engine.runtime.protection_evidence(
        "primary", ready.request.session.account, candidate.signal
    )
    first = engine.route((candidate,), at=clock.at)[0]
    assert first.status == ("unknown" if trigger == "stop" else "committed"), first
    engine = recover(strategy)
    assert engine.runtime.position("primary", strategy) == 0
    assert engine.route((candidate,), at=clock.at)[0].reason == "runtime_signal_missing_or_replayed"
    assert broker.calls == 0  # Protected effects use the durable venue exclusively.
    with db._connect() as connection:
        assert connection.execute("SELECT count(*) FROM shiva_brackets").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM shiva_bracket_events").fetchone()[0] == 1

    blocked = engine.advance(
        "primary", intent_id, "partial_fill", cumulative=Decimal("0.5"), fill_price=entry.stop
    )
    assert blocked.status == "denied"
    partial = engine.advance(
        "primary",
        intent_id,
        "partial_fill",
        cumulative=Decimal("0.5"),
        fill_price=entry.reference_price,
    )
    assert partial.status == "committed", partial
    assert engine.runtime.position("primary", strategy) == Decimal("0.5")
    engine = recover(strategy)
    assert engine.runtime.position("primary", strategy) == Decimal("0.5")
    terminal = engine.advance(
        "primary",
        intent_id,
        "canceled",
        cumulative=Decimal("0.5"),
    )
    assert terminal.status == "committed", terminal

    registry.revoke(strategy, reviewer="reviewer")
    upgraded = replace(strategy, version=2)
    approve(registry, upgraded)
    with pytest.raises(ValueError, match="original strategy version binding"):
        recover(upgraded)
    engine = recover(upgraded, strategy)
    assert engine.runtime.position("primary", strategy) == Decimal("0.5")
    assert engine.runtime.position("primary", upgraded) == 0
    assert not engine.runtime.entry_version_clear("primary", upgraded)
    close = None
    if trigger == "strategy":
        clock.at += timedelta(minutes=1)
        market = bar(strategy, clock.at, 4, entry.stop - Decimal("0.001"))
        emissions = engine.runtime.ingest(market, at=clock.at)
        close = next(item.source for item in emissions if item.source.action == "close")
        assert close.strategy_id == strategy.identity
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    member = GUARD["position"](ready, qty="0.5").model_copy(
        update={"obligation": position_id(intent_id)}
    )
    liability = member.model_copy(
        update={
            "kind": "reservation",
            "obligation": intent_id,
            "quantity": Decimal(1),
            "risk": db.balances(ready.request.session.account)[0].total,
        }
    )
    pair = FIXTURE["observations"](db, ready, members=(member, liability), seq=2)
    assert GUARD["control"](db, ready, "kill", "protect-while-killed").status == "committed"

    request = GUARD["protection"](
        ready,
        policy,
        pair,
        quantity="0.5",
        label="bracket-close",
        obligation=member.obligation,
        target_id=member.obligation,
    )
    approval = GUARD["review"](ready, request, "protect-reviewed")
    assert (
        engine.queue_exit(
            intent_id,
            request,
            approval,
            OWNER,
            price=entry.reference_price,
        ).reason
        == "protective_price_not_triggered"
    )
    quote = entry.stop if trigger == "stop" else entry.take
    queued = (
        engine.queue_strategy_close("primary", close, intent_id, request, approval, OWNER)
        if close is not None
        else engine.queue_exit(intent_id, request, approval, OWNER, price=quote)
    )
    assert queued.status == "committed", queued
    replay = engine.queue_exit(intent_id, request, approval, OWNER, price=None if close else quote)
    assert replay.status == "replayed"
    protective = db.protective_intent(request.session, request.request_id)
    adapter = FakeProtectiveAdapter(
        (
            FixtureTarget(
                request.session, request.target_id, "reduce", request.side, member.quantity
            ),
        )
    )
    effect = db.step_protection(request.session, request.request_id, adapter)
    assert effect.status == "committed", effect
    reopened = GuardianLedger(tmp_path / "risk.sqlite", clock, db.trust)
    receipt = protective_receipt(reopened, request)
    assert receipt == adapter.lookup(record_digest(protective))
    assert receipt.reduced_by == Decimal("0.5")
    assert engine.runtime.position("primary", strategy) == Decimal("0.5")

    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    fresh = FIXTURE["observations"](db, ready, members=(liability,), seq=3)
    resolution = GuardianResolution(
        schema_version=1,
        intent=record_digest(protective),
        receipt=receipt,
        registry=record_digest(fresh[0]),
        reconciliation=record_digest(fresh[1]),
    )
    consent = GUARD["review"](ready, resolution, "verified-bracket-exit")
    if trigger == "stop":
        with pytest.raises(ValueError, match="protective exit requires reconciliation"):
            recover(upgraded, strategy)
        outcome = reconcile_exit(
            reopened, resolution, consent, OWNER, boundary=engine.runtime.boundary
        )
        engine = recover(upgraded, strategy)
    else:
        outcome = engine.reconcile_exit(resolution, consent, OWNER)
    assert outcome.status == "committed", outcome
    assert engine.runtime.position("primary", strategy) == 0
    assert engine.reconcile_exit(resolution, consent, OWNER).status == "replayed"
    engine = recover(upgraded, strategy)
    assert engine.runtime.position("primary", strategy) == 0
    assert engine.runtime.position("primary", upgraded) == 0
    assert db.guardian_state(request.session).mode == "kill"


def test_restart_refuses_missing_confirmed_fixture_history(tmp_path):
    db, clock, _, _, strategy, _, _, engine, candidate, _, recover = setup(tmp_path)
    first = engine.route((candidate,), at=clock.at)[0]
    assert first.status == "committed", first
    with db._connect() as connection:
        connection.execute("DELETE FROM shiva_bracket_events")
    with pytest.raises(ValueError, match="exact ledger reconciliation"):
        recover(strategy)


def test_unwitnessed_fill_and_changed_bracket_cannot_mutate_exposure(tmp_path):
    db, clock, ready, _, strategy, _, _, engine, candidate, intent_id, recover = setup(tmp_path)
    first = engine.route((candidate,), at=clock.at)[0]
    assert first.status == "committed", first
    account = ready.request.session.account
    before = db.balances(account)
    with db._connect() as connection:
        row = connection.execute("SELECT payload FROM shiva_bracket_events").fetchone()
    acceptance = decode_contract(ExecutionReport, row[0])
    forged = next_report(
        acceptance,
        "filled",
        clock.at,
        cumulative=acceptance.requested_quantity,
        fill_price=ready.request.sizing.entry,
    )
    assert db.apply_report(forged).reason == "protected_fixture_witness_required"
    assert db.balances(account) == before
    assert engine.runtime.position("primary", strategy) == 0
    with db._connect() as connection:
        connection.execute("UPDATE shiva_brackets SET payload=?", (b"tampered",))
    blocked = engine.advance(
        "primary",
        intent_id,
        "filled",
        cumulative=acceptance.requested_quantity,
        fill_price=ready.request.sizing.entry,
    )
    assert blocked.status == "unknown"
    assert db.balances(account) == before
    with pytest.raises(ValueError, match="coverage"):
        recover(strategy)


def test_witnessed_complete_fill_survives_crash_before_ledger_reconciliation(tmp_path, monkeypatch):
    db, clock, ready, _, strategy, _, _, engine, candidate, intent_id, recover = setup(tmp_path)
    assert engine.route((candidate,), at=clock.at)[0].status == "committed"

    def interrupted(*_args):
        raise OSError("synthetic interruption after durable venue effect")

    with monkeypatch.context() as patch:
        patch.setattr(engine._shiva, "reconcile", interrupted)
        with pytest.raises(OSError, match="synthetic interruption"):
            engine.advance(
                "primary",
                intent_id,
                "filled",
                cumulative=Decimal(1),
                fill_price=ready.request.sizing.entry,
            )
    assert engine.runtime.position("primary", strategy) == 0
    engine = recover(strategy)
    assert engine.runtime.position("primary", strategy) == 1
    with db._connect() as connection:
        assert connection.execute("SELECT count(*) FROM shiva_bracket_events").fetchone()[0] == 2
        assert connection.execute("SELECT count(*) FROM conflicts").fetchone()[0] == 0


def test_blocked_research_worker_does_not_own_live_lifecycle(tmp_path):
    research = (
        "import sqlite3, sys; "
        "db = sqlite3.connect(sys.argv[1]); db.execute('BEGIN EXCLUSIVE'); "
        "print('ready', flush=True); sys.stdin.readline(); db.rollback()"
    )
    with subprocess.Popen(
        [sys.executable, "-I", "-c", research, str(tmp_path / "research.sqlite")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as worker:
        try:
            assert worker.stdout.readline().strip() == "ready"
            db, clock, ready, _, strategy, _, _, engine, candidate, intent_id, _ = setup(tmp_path)
            first = engine.route((candidate,), at=clock.at)[0]
            assert first.status == "committed", first
            assert (
                engine.advance(
                    "primary",
                    intent_id,
                    "filled",
                    cumulative=Decimal(1),
                    fill_price=ready.request.sizing.entry,
                ).status
                == "committed"
            )
            assert engine.runtime.position("primary", strategy) == 1
            assert db.balances(ready.request.session.account)[0].committed > 0
            assert worker.poll() is None
        finally:
            worker.communicate(input="release\n", timeout=10)


async def test_consolidated_fixture_restart_publishes_reconciled_delivery_and_dashboard(tmp_path):
    db, clock, ready, _, strategy, _, _, _, candidate, intent_id, _ = setup(
        tmp_path, feature_name="reference-features.sqlite"
    )
    account = ready.request.session.account
    accounts = {"primary": account}
    bindings = ((strategy, "primary"),)
    features = ((strategy.instrument, "M1", strategy.components[0].feature),)
    reviewers = frozenset({"reviewer"})

    def open_runtime(*, lose_ack=False):
        return OfflineRuntime(
            tmp_path, db.trust, clock, accounts, bindings, features, reviewers, lose_ack=lose_ack
        )

    original = open_runtime(lose_ack=True)
    for sequence in range(1, 4):
        at = clock.at - timedelta(minutes=3 - sequence)
        _, decisions = original.ingest(
            bar(strategy, at, sequence, ready.request.sizing.entry),
            at=at,
            admission=lambda _signal: candidate.admission,
        )
    assert [item.status for item in decisions] == ["unknown"]
    original.stop_intake()
    with pytest.raises(RuntimeError, match="intake is stopped"):
        original.ingest(
            bar(strategy, clock.at + timedelta(minutes=1), 4, ready.request.sizing.entry),
            at=clock.at + timedelta(minutes=1),
            admission=lambda _: None,
        )

    recovered = open_runtime()
    assert recovered.engine.runtime.position("primary", strategy) == 0
    notices = tmp_path / "notifications.sqlite"
    observer = FixtureObserver(recovered.ledger, accounts, clock, notifications=notices)
    await observer.start()
    try:
        acknowledged = await observer.refresh()
        assert [item.outcome for item in acknowledged.audit] == ["accepted"]
        fill = recovered.engine.advance(
            "primary",
            intent_id,
            "filled",
            cumulative=Decimal(1),
            fill_price=ready.request.sizing.entry,
        )
        assert fill.status == "committed"
        await observer.refresh()
        assert await observer.drain_notifications() == 2
        view = DashboardService(observer)
        snapshot = view.view(Principal("reader", ALL_SCOPES, frozenset({"primary"})), at=clock.at)
        assert snapshot.execution.acknowledgement_state == "filled"
        assert [item.outcome for item in snapshot.audit] == ["accepted", "filled"]
        assert snapshot.accounts[0].key == "primary"
        assert snapshot.accounts[0].exposure_risk > 0
        assert account.account_id not in snapshot.model_dump_json()
        empty = view.view(Principal("other", ALL_SCOPES, frozenset({"different"})), at=clock.at)
        assert empty.accounts == empty.audit == ()
    finally:
        recovered.stop_intake()
        await observer.stop()

    restarted = open_runtime()
    assert restarted.engine.runtime.position("primary", strategy) == 1
    observer = FixtureObserver(restarted.ledger, accounts, clock, notifications=notices)
    await observer.start()
    try:
        snapshot = await observer.refresh()
        assert await observer.drain_notifications() == 0
        for item in snapshot.audit:
            saved = await observer._store.read_outbox_by_notification_id(
                "execution-" + item.event_key
            )
            assert saved.status == "delivered"
            assert len(saved.attempts) == 1
    finally:
        restarted.stop_intake()
        await observer.stop()
