"""Exercise the isolated policy fence with the real protected fixture venue."""

import runpy
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from trishul.contracts.guardian import GuardianResolution
from trishul.contracts.rule_evidence import Interval, record_digest
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
from trishul.shiva.protected_fixture import position_id
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.orchestrator import SimulatorOrchestrator
from trishul.simulator.sizing_experiment import ExperimentalSizingPolicy

LIFECYCLE = runpy.run_path(str(Path(__file__).parent / "unit/test_a24_lifecycle.py"))
GUARD = LIFECYCLE["GUARD"]
EXPERIMENT = runpy.run_path(str(Path(__file__).parent / "experimental_reservation_fixture.py"))
ExperimentalRevocation = EXPERIMENT["ExperimentalRevocation"]
register_policy = EXPERIMENT["register_policy"]
reserve_experimental = EXPERIMENT["reserve_experimental"]
revoke_policy = EXPERIMENT["revoke_policy"]


def policy_for(ready, at):
    request = ready.request
    return ExperimentalSizingPolicy(
        schema_version=1,
        policy_id="offline-policy",
        revision="1",
        account=request.session.account,
        firm_scope_digest=record_digest(ready.enrollment.scope),
        strategy=request.signal.strategy,
        instrument_digest=record_digest(request.sizing.instrument),
        currency="USD",
        valid=Interval(schema_version=1, start=at, end=at + timedelta(minutes=2)),
        revoked_at=None,
        max_quantity=Decimal(1),
        min_stop_distance=Decimal("0.5"),
        max_stop_distance=Decimal(2),
        max_fee_per_lot=Decimal(0),
        max_fixed_fee=Decimal(0),
        max_slippage_buffer=Decimal(0),
        margin_per_lot=Decimal(5),
        max_stress_loss=Decimal(10),
        provenance="synthetic_fixture",
    )


def test_reviewed_policy_fences_protected_execution_and_recovery(tmp_path, monkeypatch):
    import trishul.a24.decision as decision

    db, clock, ready, guardian_policy, strategy, _, _, engine, candidate, intent_id, recover = (
        LIFECYCLE["setup"](tmp_path, lose_ack=True)
    )
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    review = GUARD["review"](ready, policy, "experimental-review")
    assert register_policy(db, scope, policy, review, GUARD["OWNER"]).status == "committed"
    digest = record_digest(policy)

    def isolated_reserve(ledger, admission, protection, *, acceptance=None):
        return reserve_experimental(ledger, admission, protection, digest, acceptance=acceptance)

    monkeypatch.setattr(decision, "reserve_protected", isolated_reserve)
    result = engine.route((candidate,), at=clock.at)[0]
    assert result.status == "unknown", result
    engine = recover(strategy)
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
    with db._connect() as connection:
        assert (
            connection.execute("SELECT count(*) FROM fixture_sizing_authorizations").fetchone()[0]
            == 1
        )
        assert (
            connection.execute("SELECT policy FROM fixture_sizing_authorizations").fetchone()[0]
            == digest
        )

    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    member = GUARD["position"](ready, qty="1").model_copy(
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
    reports = GUARD["FIXTURE"]["observations"](db, ready, members=(member, liability), seq=2)
    action = GUARD["protection"](
        ready,
        guardian_policy,
        reports,
        quantity="1",
        label="experimental-exit",
        obligation=member.obligation,
        target_id=member.obligation,
    )
    assert (
        engine.queue_exit(
            intent_id,
            action,
            GUARD["review"](ready, action, "experimental-exit-review"),
            GUARD["OWNER"],
            price=ready.request.sizing.stop,
        ).status
        == "committed"
    )
    protective = db.protective_intent(action.session, action.request_id)
    adapter = FakeProtectiveAdapter(
        (FixtureTarget(action.session, action.target_id, "reduce", action.side, member.quantity),)
    )
    assert db.step_protection(action.session, action.request_id, adapter).status == "committed"
    receipt = LIFECYCLE["protective_receipt"](db, action)
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    fresh = GUARD["FIXTURE"]["observations"](db, ready, members=(liability,), seq=3)
    resolution = GuardianResolution(
        schema_version=1,
        intent=record_digest(protective),
        receipt=receipt,
        registry=record_digest(fresh[0]),
        reconciliation=record_digest(fresh[1]),
    )
    outcome = engine.reconcile_exit(
        resolution,
        GUARD["review"](ready, resolution, "experimental-exit-reconciled"),
        GUARD["OWNER"],
    )
    assert outcome.status == "committed", outcome
    assert engine.runtime.position("primary", strategy) == 0
    assert recover(strategy).runtime.position("primary", strategy) == 0
    # Protective reconciliation does not settle the original risk reservation.
    assert db.balances(ready.request.session.account)[0].committed == Decimal(10)
    # The existing simulator treats the recorded trigger quote as its synthetic
    # settlement price; the Guardian receipt itself does not attest a fill price.
    replay = object.__new__(SimulatorOrchestrator)
    replay._runtime = SimpleNamespace(
        ledger=db, accounts={"primary": ready.request.session.account}
    )
    replay._authorities = {
        "primary": SimpleNamespace(source=SimpleNamespace(admission=candidate.admission))
    }
    closed = replay._refresh_positions()
    assert closed[intent_id][1] == Decimal("-10")
    accounting = PayoutAccountant()
    accounting.record_trading_pnl(
        "primary", closed[intent_id][1], "USD", clock.at, trade_id=intent_id
    )
    assert accounting.get_account_flow("primary").trading_pnl_realized == Decimal("-10")


def test_revocation_prevents_reservation_and_venue_dispatch(tmp_path):
    db, clock, ready, _, _, _, _, engine, candidate, _, _ = LIFECYCLE["setup"](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    assert (
        register_policy(
            db, scope, policy, GUARD["review"](ready, policy, "experimental-review"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    revoke = ExperimentalRevocation(
        schema_version=1, policy_digest=record_digest(policy), effective_at=clock.at, reason="test"
    )
    assert (
        revoke_policy(
            db, scope, revoke, GUARD["review"](ready, revoke, "experimental-revoke"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    protection = engine.runtime.protection_evidence(
        "primary", ready.request.session.account, candidate.signal
    )
    result = reserve_experimental(db, candidate.admission, protection, record_digest(policy))
    assert result.reason == "experimental_policy_unavailable"
    with db._connect() as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 0
        assert (
            connection.execute("SELECT count(*) FROM fixture_sizing_authorizations").fetchone()[0]
            == 0
        )


@pytest.mark.parametrize("change", ["wrong_policy", "price", "quantity", "fee", "hold"])
def test_rejected_evidence_never_reserves_or_dispatches(tmp_path, change):
    db, clock, ready, _, _, _, _, engine, candidate, _, _ = LIFECYCLE["setup"](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    assert (
        register_policy(
            db, scope, policy, GUARD["review"](ready, policy, "experimental-review"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    protection = engine.runtime.protection_evidence(
        "primary", ready.request.session.account, candidate.signal
    )
    admission = candidate.admission
    digest = record_digest(policy)
    if change == "wrong_policy":
        digest = "f" * 64
    elif change == "quantity":
        admission = admission.model_copy(update={"desired_quantity": Decimal(2)})
    elif change in {"price", "fee"}:
        sizing = admission.request.sizing
        update = {"entry": sizing.entry + 1} if change == "price" else {"fixed_fee": Decimal(1)}
        sizing = sizing.model_copy(update=update)
        admission = admission.model_copy(
            update={
                "request": admission.request.model_copy(update={"sizing": sizing}),
            }
        )
    else:
        assert GUARD["control"](db, ready, "kill", "experimental-kill").status == "committed"
    result = reserve_experimental(db, admission, protection, digest)
    assert result.status == "denied", result
    with db._connect() as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 0
        assert (
            connection.execute("SELECT count(*) FROM fixture_sizing_authorizations").fetchone()[0]
            == 0
        )


def test_separate_reviewer_and_immutable_revision_required(tmp_path):
    db, clock, ready, _, _, _, _, _, _, _, _ = LIFECYCLE["setup"](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    review = GUARD["review"](ready, policy, "experimental-review")
    same_actor = review.model_copy(update={"reviewer": GUARD["OWNER"]})
    assert register_policy(db, scope, policy, same_actor, GUARD["OWNER"]).status == "denied"
    assert register_policy(db, scope, policy, review, GUARD["OWNER"]).status == "committed"
    changed = policy.model_copy(update={"max_quantity": Decimal(2)})
    changed_review = GUARD["review"](ready, changed, "experimental-changed")
    assert register_policy(db, scope, changed, changed_review, GUARD["OWNER"]).status == "conflict"


def test_authorization_replay_requires_original_policy_and_payload(tmp_path):
    db, clock, ready, _, _, _, _, engine, candidate, _, _ = LIFECYCLE["setup"](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    assert (
        register_policy(
            db, scope, policy, GUARD["review"](ready, policy, "replay-policy"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    protection = engine.runtime.protection_evidence(
        "primary", ready.request.session.account, candidate.signal
    )
    digest = record_digest(policy)
    assert reserve_experimental(db, candidate.admission, protection, digest).status == "committed"
    assert reserve_experimental(db, candidate.admission, protection, digest).status == "replayed"
    assert reserve_experimental(db, candidate.admission, protection, "f" * 64).status == "conflict"
    altered = candidate.admission.model_copy(update={"desired_quantity": Decimal("0.5")})
    assert reserve_experimental(db, altered, protection, digest).status == "conflict"
    with db._connect() as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 1
        assert (
            connection.execute("SELECT count(*) FROM fixture_sizing_authorizations").fetchone()[0]
            == 1
        )


def test_interruption_rolls_back_reservation_and_policy_binding(tmp_path, monkeypatch):
    db, clock, ready, _, _, _, _, engine, candidate, _, _ = LIFECYCLE["setup"](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    assert (
        register_policy(
            db, scope, policy, GUARD["review"](ready, policy, "rollback-policy"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    protection = engine.runtime.protection_evidence(
        "primary", ready.request.session.account, candidate.signal
    )

    def interrupted(*_args):
        raise ValueError("simulated interruption before commit")

    monkeypatch.setattr(EXPERIMENT["_PolicyGuard"], "record", interrupted)
    result = reserve_experimental(db, candidate.admission, protection, record_digest(policy))
    assert result.status == "unknown"
    with db._connect() as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 0
        assert (
            connection.execute("SELECT count(*) FROM fixture_sizing_authorizations").fetchone()[0]
            == 0
        )


def test_concurrent_duplicate_original_identity_reserves_once(tmp_path):
    db, clock, ready, _, _, _, _, engine, candidate, _, _ = LIFECYCLE["setup"](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    assert (
        register_policy(
            db, scope, policy, GUARD["review"](ready, policy, "concurrent-policy"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    protection = engine.runtime.protection_evidence(
        "primary", ready.request.session.account, candidate.signal
    )
    digest = record_digest(policy)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: reserve_experimental(db, candidate.admission, protection, digest),
                range(2),
            )
        )
    assert sorted(item.status for item in results) == ["committed", "replayed"]
    with db._connect() as connection:
        assert connection.execute("SELECT count(*) FROM reservations").fetchone()[0] == 1
        assert (
            connection.execute("SELECT count(*) FROM fixture_sizing_authorizations").fetchone()[0]
            == 1
        )


def test_revocation_and_reservation_serialize(tmp_path):
    db, clock, ready, _, _, _, _, engine, candidate, _, _ = LIFECYCLE["setup"](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    assert (
        register_policy(
            db, scope, policy, GUARD["review"](ready, policy, "race-policy"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    digest = record_digest(policy)
    protection = engine.runtime.protection_evidence(
        "primary", ready.request.session.account, candidate.signal
    )
    revocation = ExperimentalRevocation(
        schema_version=1, policy_digest=digest, effective_at=clock.at, reason="race"
    )
    review = GUARD["review"](ready, revocation, "race-revoke")
    with ThreadPoolExecutor(max_workers=2) as pool:
        reserved = pool.submit(reserve_experimental, db, candidate.admission, protection, digest)
        revoked = pool.submit(revoke_policy, db, scope, revocation, review, GUARD["OWNER"])
        result, revoked_result = reserved.result(), revoked.result()
    assert revoked_result.status == "committed", revoked_result
    assert result.status in {"committed", "denied"}, result
    with db._connect() as connection:
        count = connection.execute("SELECT count(*) FROM reservations").fetchone()[0]
        bound = connection.execute("SELECT count(*) FROM fixture_sizing_authorizations").fetchone()[
            0
        ]
        assert count == bound == (1 if result.status == "committed" else 0)
    if result.status == "denied":
        assert result.reason == "experimental_policy_unavailable"


def test_two_quote_records_use_one_reviewed_policy(tmp_path, monkeypatch):
    import trishul.a24.decision as decision

    db, clock, ready, guardian_policy, strategy, _, _, engine, first, intent, _ = LIFECYCLE[
        "setup"
    ](tmp_path)
    policy = policy_for(ready, clock.at)
    scope = ready.enrollment.scope
    assert (
        register_policy(
            db, scope, policy, GUARD["review"](ready, policy, "two-quotes-policy"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    digest = record_digest(policy)

    def isolated_reserve(ledger, admission, protection, *, acceptance=None):
        return reserve_experimental(ledger, admission, protection, digest, acceptance=acceptance)

    monkeypatch.setattr(decision, "reserve_protected", isolated_reserve)
    assert engine.route((first,), at=clock.at)[0].status == "committed"
    assert (
        engine.advance(
            "primary", intent, "filled", cumulative=Decimal(1), fill_price=Decimal(100)
        ).status
        == "committed"
    )
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    member = GUARD["position"](ready, qty="1").model_copy(
        update={"obligation": position_id(intent)}
    )
    liability = member.model_copy(
        update={
            "kind": "reservation",
            "obligation": intent,
            "quantity": Decimal(1),
            "risk": db.balances(ready.request.session.account)[0].total,
        }
    )
    pair = GUARD["FIXTURE"]["observations"](db, ready, members=(member, liability), seq=2)
    action = GUARD["protection"](
        ready,
        guardian_policy,
        pair,
        quantity="1",
        label="two-quotes-exit",
        obligation=member.obligation,
        target_id=member.obligation,
    )
    assert (
        engine.queue_exit(
            intent,
            action,
            GUARD["review"](ready, action, "two-quotes-exit-review"),
            GUARD["OWNER"],
            price=ready.request.sizing.stop,
        ).status
        == "committed"
    )
    protective = db.protective_intent(action.session, action.request_id)
    adapter = FakeProtectiveAdapter(
        (FixtureTarget(action.session, action.target_id, "reduce", action.side, member.quantity),)
    )
    assert db.step_protection(action.session, action.request_id, adapter).status == "committed"
    receipt = LIFECYCLE["protective_receipt"](db, action)
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    pair = GUARD["FIXTURE"]["observations"](db, ready, members=(liability,), seq=3)
    resolution = GuardianResolution(
        schema_version=1,
        intent=record_digest(protective),
        receipt=receipt,
        registry=record_digest(pair[0]),
        reconciliation=record_digest(pair[1]),
    )
    assert (
        engine.reconcile_exit(
            resolution,
            GUARD["review"](ready, resolution, "two-quotes-exit-reconciled"),
            GUARD["OWNER"],
        ).status
        == "committed"
    )
    assert engine.runtime.position("primary", strategy) == 0
    clock.at = clock.at.replace(second=0) + timedelta(minutes=1)
    price = Decimal("100.1")
    sizing = ready.request.sizing.model_copy(
        update={
            "entry": price,
            "stop": price - 1,
            "observed_at": clock.at,
        }
    )
    ready.request = ready.request.model_copy(
        update={
            "sizing": sizing,
            "snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at}),
            "requested_at": clock.at,
        }
    )
    profile = ready.profiles[0].model_copy(update={"config_digest": record_digest(sizing)})
    assert (
        db.register_strategy(
            profile, GUARD["review"](ready, profile, "second-quote-profile"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    ready.profiles = (profile,)
    mark = GUARD["FIXTURE"]["equity"](
        scope, ready.request.session, 3, clock.at, prior=ready.checkpoint.latest
    )
    assert db.append_equity(mark).reason == "checkpoint_updated"
    ready.checkpoint = db.checkpoint(scope)
    frame = ready.frame.model_copy(
        update={
            "facts": ready.frame.facts.model_copy(
                update={"observed_at": clock.at, "known_at": clock.at}
            ),
        }
    )
    assert (
        db.register_frame(
            frame, GUARD["review"](ready, frame, "second-frame"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    ready.frame = frame
    reports = GUARD["FIXTURE"]["observations"](db, ready, members=(liability,), seq=4)
    # Fetch the persisted previous observation for the causal successor.
    with db._connect() as connection:
        row = connection.execute(
            "SELECT digest FROM guardian_observations ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
    observed = GUARD["observation"](ready, reports, sequence=2, predecessor=row[0])
    assert db.observe_guardian(observed).reason == "guardian_reviewed_reset_required"
    emissions = engine.runtime.ingest(LIFECYCLE["bar"](strategy, clock.at, 4, price), at=clock.at)
    signal = emissions[0].signal
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={
            "snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at}),
            "requested_at": clock.at,
        }
    )
    mark = GUARD["FIXTURE"]["equity"](
        scope, ready.request.session, 4, clock.at, prior=ready.checkpoint.latest
    )
    assert db.append_equity(mark).reason == "checkpoint_updated"
    ready.checkpoint = db.checkpoint(scope)
    frame = ready.frame.model_copy(
        update={
            "facts": ready.frame.facts.model_copy(
                update={"observed_at": clock.at, "known_at": clock.at}
            ),
        }
    )
    assert (
        db.register_frame(
            frame, GUARD["review"](ready, frame, "reset-frame"), GUARD["OWNER"]
        ).status
        == "committed"
    )
    ready.frame = frame
    reports = GUARD["FIXTURE"]["observations"](db, ready, members=(liability,), seq=5)
    next_observation = GUARD["observation"](
        ready, reports, sequence=3, predecessor=record_digest(observed)
    )
    assert db.observe_guardian(next_observation).reason == "guardian_reviewed_reset_required"
    assert GUARD["control"](db, ready, "reset", "two-quotes-reset").status == "committed"
    admission = GUARD["FIXTURE"]["admission"](ready, reports)
    admission = admission.model_copy(
        update={
            "request": admission.request.model_copy(update={"signal": signal}),
        }
    )
    candidate = decision.Candidate("primary", strategy, signal, admission)
    result = engine.route((candidate,), at=clock.at)[0]
    assert result.status == "committed", result
    second_intent = LIFECYCLE["allocation_intent_id"](signal, ready.request.session.account)
    assert (
        engine.advance(
            "primary", second_intent, "filled", cumulative=Decimal(1), fill_price=price
        ).status
        == "committed"
    )
    assert engine.runtime.position("primary", strategy) == 1
    with db._connect() as connection:
        rows = connection.execute(
            "SELECT policy,admission FROM fixture_sizing_authorizations ORDER BY intent"
        ).fetchall()
    assert len(rows) == 2 and {row[0] for row in rows} == {digest}
    assert rows[0][1] != rows[1][1]
