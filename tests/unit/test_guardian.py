"""End-to-end offline Guardian regressions using accepted Phase 6 fixtures."""

import runpy
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from threading import Event

import pytest

from trishul.contracts.guardian import (
    GuardianControl,
    GuardianObservation,
    GuardianPolicy,
    GuardianProtection,
    GuardianQuote,
    GuardianResolution,
)
from trishul.contracts.policy_integration import ExposureMember
from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority import ledger as ledger_storage
from trishul.risk_authority.continuous_state import ContinuousRisk
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
from trishul.risk_authority.guardian_scheduler import GuardianScheduler
from trishul.risk_authority.ledger import CandidateLedger, LedgerResult
from trishul.risk_authority.policy_ledger import PolicyLedger
from trishul.risk_authority.prepared_accounts import PreparedAccounts
from trishul.risk_authority.priority_writer import PriorityGuardianWriter

FIXTURE = runpy.run_path(str(Path(__file__).with_name("test_policy_integration.py")))
V = {"schema_version": 1}
OWNER = "owner-proposer"


def use(path, *kits, portfolios=None):
    baseline, clock = FIXTURE["open_ledger"](path, kits)
    db = GuardianLedger(path, clock, baseline.trust)
    assert db.enable_guardian().status == "committed"
    ready = [
        FIXTURE["install"](
            db, clock, kit, portfolio=portfolios[i] if portfolios else None, hybrid_limit="900"
        )
        for i, kit in enumerate(kits)
    ]
    return db, clock, ready


def review(ready, obj, label, **kwargs):
    return FIXTURE["signed"](obj, record_digest(ready.enrollment.scope), label, **kwargs)


def configuration(db, ready, *, protect=("cancel", "reduce"), minimum="50", buffer="0"):
    policy = GuardianPolicy(
        **V,
        scope=ready.enrollment.scope,
        enrollment=record_digest(ready.enrollment),
        predecessor=None,
        valid_until=ready.clock.at + timedelta(hours=1),
        max_evidence_age_seconds=120,
        minimum_free_margin=minimum,
        drawdown_buffer=buffer,
        protection=protect,
    )
    assert (
        db.configure_guardian(
            policy,
            review(ready, policy, f"guardian-config-{ready.request.session.account.account_id}"),
            OWNER,
        ).status
        == "committed"
    )
    return policy


def observation(ready, reports, *, sequence=1, predecessor=None, **changes):
    at = ready.clock.at
    price = ready.request.sizing.entry
    quote = GuardianQuote(
        **V,
        instrument=ready.request.signal.instrument_id,
        observed_at=ready.request.sizing.observed_at,
        expires_at=at + timedelta(minutes=2),
        bid=price - Decimal("0.1"),
        ask=price,
    )
    return GuardianObservation.model_validate(
        dict(
            **V,
            session=ready.request.session,
            feed="checkpoint-feed",
            sequence=sequence,
            predecessor=predecessor,
            event_at=at,
            received_at=at,
            expires_at=at + timedelta(minutes=2),
            checkpoint=record_digest(ready.checkpoint),
            registry=record_digest(reports[0]),
            reconciliation=record_digest(reports[1]),
            connected=True,
            available_margin=ready.request.snapshot.available_margin,
            quotes=(quote,),
        )
        | changes
    )


def healthy(db, ready, *, members=(), **config):
    policy = configuration(db, ready, **config)
    reports = FIXTURE["observations"](db, ready, members=members)
    item = observation(ready, reports)
    outcome = db.observe_guardian(item)
    assert outcome.reason == "verified_observation"
    return policy, reports, item


def control(db, ready, action, label):
    current = db.guardian_state(ready.request.session)
    request = GuardianControl(
        **V,
        session=ready.request.session,
        expected_state=record_digest(current),
        action=action,
        reason="fixture-operator-review",
    )
    return db.control_guardian(request, review(ready, request, label, at=ready.clock.at), OWNER)


def position(ready, *, qty="2", risk="12.50"):
    return ExposureMember(
        **V,
        obligation="offline-position",
        kind="position",
        group="fixture-idea",
        instrument_id=ready.request.signal.instrument_id,
        side="long",
        quantity=qty,
        risk=risk,
    )


def protection(ready, policy, reports, *, quantity="1", label="reduce-first", **changes):
    return GuardianProtection.model_validate(
        dict(
            **V,
            session=ready.request.session,
            policy=record_digest(policy),
            registry=record_digest(reports[0]),
            reconciliation=record_digest(reports[1]),
            request_id=label,
            obligation="offline-position",
            target_id="offline-position",
            side="long",
            action="reduce",
            reduce_by=quantity,
            expires_at=ready.clock.at + timedelta(seconds=30),
        )
        | changes
    )


@pytest.mark.parametrize("mode", ["manual", "automatic", "hybrid"])
def test_guardian_required_by_direct_and_batch_entry_points(tmp_path, mode):
    kit = FIXTURE["prepare"](mode=mode)
    path = tmp_path / "required.sqlite"
    db, clock, (ready,) = use(path, kit)
    reports = FIXTURE["observations"](db, ready)
    request = FIXTURE["admission"](ready, reports)
    legacy = PolicyLedger(path, clock, db.trust)
    assert legacy.reserve_policy(request).reason == "guardian_unavailable"
    assert db.reserve_policy_batch((request,))[0].reason == "guardian_unavailable"
    assert (
        CandidateLedger(path, clock).reserve_managed(request.request).reason
        == "policy_admission_required"
    )
    healthy(db, ready)
    committed = db.reserve_policy_batch((request,))[0]
    assert committed.status == "committed"
    replayed = legacy.reserve_policy(request)
    assert replayed.status == "replayed" and replayed.intent is None
    with db._connect() as conn:
        assert conn.execute("SELECT count(*) FROM guardian_admission_proofs").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"connected": False}, "connection_or_heartbeat_stale"),
        ({"available_margin": None}, "margin_unavailable_or_below_buffer"),
        ({"available_margin": "50"}, "margin_unavailable_or_below_buffer"),
        ({"quotes": ()}, "quote_unavailable"),
        ({"registry": "f" * 64}, "exposure_unverified"),
        ({"checkpoint": "f" * 64}, "checkpoint_or_policy_unverified"),
    ],
)
def test_mandatory_unknowns_are_durable_holds(tmp_path, changes, reason):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "uncertain.sqlite", kit)
    reports = FIXTURE["observations"](db, ready)
    configuration(db, ready)
    item = observation(ready, reports, **changes)
    assert db.observe_guardian(item).reason == reason
    state = db.guardian_state(item.session)
    assert state.mode == "hold" and state.latch is not None
    assert db.reserve_policy(FIXTURE["admission"](ready, reports)).reason == "guardian_hold"


def test_validated_quote_and_exact_expiry_are_checked_at_commit(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "stale.sqlite", kit)
    configuration(db, ready)
    reports = FIXTURE["observations"](db, ready)
    item = observation(ready, reports, expires_at=clock.at + timedelta(seconds=15))
    assert db.observe_guardian(item).status == "committed"
    candidate = FIXTURE["admission"](ready, reports)
    wrong = candidate.request.model_copy(
        update={"sizing": candidate.request.sizing.model_copy(update={"entry": Decimal("101")})}
    )
    assert (
        db.reserve_policy(candidate.model_copy(update={"request": wrong})).reason
        == "guardian_quote_stale_or_changed"
    )
    clock.at = item.expires_at
    assert db.reserve_policy(candidate).reason == "guardian_stale_evidence"
    assert db.expire_guardian(item.session).status == "committed"
    assert db.guardian_state(item.session).mode == "hold"


def test_duplicate_gap_wrong_fence_and_restart_latch(tmp_path):
    kit = FIXTURE["prepare"]()
    path = tmp_path / "persistent.sqlite"
    db, clock, (ready,) = use(path, kit)
    _, reports, item = healthy(db, ready)
    assert db.observe_guardian(item).status == "replayed"
    wrong = item.model_copy(
        update={"session": item.session.model_copy(update={"fencing_token": 999})}
    )
    assert db.observe_guardian(wrong).reason == "guardian_unverified_feed_or_fence"
    assert db.observe_guardian(item.model_copy(update={"sequence": 3})).status == "conflict"
    prior = db.guardian_state(item.session)
    restarted = GuardianLedger(path, clock, db.trust)
    assert restarted.guardian_state(item.session) == prior
    clock.at += timedelta(seconds=1)
    successor = observation(ready, reports, sequence=2, predecessor=record_digest(item))
    assert restarted.observe_guardian(successor).status == "committed"
    assert restarted.guardian_state(item.session).mode == "recovery"
    assert (
        restarted.reserve_policy(FIXTURE["admission"](ready, reports)).reason == "guardian_recovery"
    )
    assert control(restarted, ready, "reset", "guardian-reset").status == "committed"
    assert restarted.guardian_state(item.session).mode == "healthy"


def test_manual_kill_vetoes_already_prepared_proof_and_needs_fresh_reset(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "cas.sqlite", kit)
    _, reports, item = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    original = db._prepare_admission

    def kill_after_preflight(candidate):
        compiled = original(candidate)
        assert compiled is not None
        assert control(db, ready, "kill", "kill-race").status == "committed"
        return compiled

    monkeypatch.setattr(db, "_prepare_admission", kill_after_preflight)
    assert db.reserve_policy(request).reason == "guardian_kill"
    assert (
        control(db, ready, "reset", "early-reset").reason == "guardian_recovery_evidence_required"
    )
    assert db.proof(kit.scope, request.request.intent_id) is None
    clock.at += timedelta(seconds=1)
    assert (
        db.observe_guardian(
            observation(ready, reports, sequence=2, predecessor=record_digest(item))
        ).status
        == "committed"
    )
    assert db.guardian_state(item.session).mode == "kill"
    assert control(db, ready, "reset", "after-fresh").status == "committed"
    assert db.guardian_state(item.session).mode == "healthy"


def test_unverified_shared_scope_does_not_block_independent_account(tmp_path):
    kits = tuple(FIXTURE["prepare"](name) for name in ("shared-a", "shared-b", "alone"))
    db, _, (a, b, c) = use(
        tmp_path / "peer.sqlite", *kits, portfolios=("same", "same", "independent")
    )
    _, ar, _ = healthy(db, a)
    _, br, item = healthy(db, b)
    _, cr, _ = healthy(db, c)
    assert (
        db.observe_guardian(
            observation(b, br, sequence=2, predecessor=record_digest(item), connected=False)
        ).status
        == "committed"
    )
    out = db.reserve_policy_batch(
        tuple(FIXTURE["admission"](r, p) for r, p in ((a, ar), (b, br), (c, cr)))
    )
    assert [r.reason for r in out] == ["guardian_portfolio_uncertain", "guardian_hold", "reserved"]


def test_floating_drawdown_and_exact_buffer_use_incremental_checkpoints(tmp_path):
    kit = FIXTURE["prepare"](ceiling="200")
    db, clock, (ready,) = use(tmp_path / "drawdown.sqlite", kit)
    configuration(db, ready, buffer="190")
    reports = FIXTURE["observations"](db, ready)
    item = observation(ready, reports)
    assert db.observe_guardian(item).status == "committed"
    request = FIXTURE["admission"](ready, reports)
    assert (
        db.reserve_policy(request).status == "committed"
    )  # remaining exactly equals the reviewed buffer
    mark = FIXTURE["equity"](
        kit.scope, item.session, 3, clock.at, floating="-250", prior=ready.checkpoint.latest
    )
    assert db.append_equity(mark).status == "committed"
    ready.checkpoint = db.checkpoint(kit.scope)
    reports = FIXTURE["observations"](db, ready)  # Regenerate exposure feeds for updated checkpoint
    assert (
        db.observe_guardian(
            observation(ready, reports, sequence=2, predecessor=record_digest(item))
        ).reason
        == "provider_drawdown_breach"
    )
    assert db.guardian_state(item.session).mode == "breach"


def test_partial_protection_unknown_and_reviewed_reconciliation(tmp_path):
    kit = FIXTURE["prepare"]()
    path = tmp_path / "reduce.sqlite"
    db, clock, (ready,) = use(path, kit)
    member = position(ready)
    policy, reports, _ = healthy(db, ready, members=(member,))
    assert control(db, ready, "kill", "kill-but-protect").status == "committed"
    bad = protection(ready, policy, reports, quantity="3", label="bad-reversal")
    assert db.queue_protection(bad, review(ready, bad, "bad-approval"), OWNER).status == "denied"
    request = protection(ready, policy, reports)
    consent = review(ready, request, "allow-reduction")
    assert db.queue_protection(request, consent, OWNER).status == "committed"
    assert db.queue_protection(request, consent, OWNER).status == "replayed"
    duplicate = protection(ready, policy, reports, label="duplicate-position")
    assert (
        db.queue_protection(duplicate, review(ready, duplicate, "second-reduction"), OWNER).status
        == "busy"
    )
    intent = db.protective_intent(request.session, request.request_id)
    adapter = FakeProtectiveAdapter(
        (
            FixtureTarget(
                request.session, request.target_id, "reduce", request.side, member.quantity
            ),
        ),
        maximum_reduction=Decimal("0.5"),
        lose_ack=True,
    )
    assert db.step_protection(request.session, request.request_id, adapter).status == "unknown"
    actual = adapter.lookup(record_digest(intent))
    assert actual.outcome == "partial" and actual.reduced_by == Decimal("0.5")
    restarted = GuardianLedger(path, clock, db.trust)
    assert (
        restarted.step_protection(request.session, request.request_id, adapter).status == "unknown"
    )
    assert adapter.lookup(record_digest(intent)) == actual
    stale = GuardianResolution(
        **V,
        intent=record_digest(intent),
        receipt=actual,
        registry=request.registry,
        reconciliation=request.reconciliation,
    )
    assert (
        restarted.reconcile_protection(stale, review(ready, stale, "stale-pair"), OWNER).status
        == "denied"
    )
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    fresh = FIXTURE["observations"](
        restarted, ready, members=(member.model_copy(update={"quantity": Decimal("1.5")}),), seq=2
    )
    resolved = stale.model_copy(
        update={"registry": record_digest(fresh[0]), "reconciliation": record_digest(fresh[1])}
    )
    assert (
        restarted.reconcile_protection(
            resolved, review(ready, resolved, "verified-partial"), OWNER
        ).status
        == "committed"
    )
    assert restarted.guardian_state(request.session).mode == "kill"


def test_scheduler_keeps_protection_lane_available_when_monitor_stalls(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "scheduler.sqlite", kit)
    member = position(ready)
    policy, reports, item = healthy(db, ready, members=(member,))
    request = protection(ready, policy, reports)
    assert (
        db.queue_protection(request, review(ready, request, "approve-lane"), OWNER).status
        == "committed"
    )
    adapter = FakeProtectiveAdapter(
        (
            FixtureTarget(
                request.session, request.target_id, "reduce", request.side, member.quantity
            ),
        )
    )
    active, release = Event(), Event()

    def stalled(_):
        active.set()
        assert release.wait(2)
        return LedgerResult("committed", "fixture-released")

    monkeypatch.setattr(db, "observe_guardian", stalled)
    scheduler = GuardianScheduler(db, workers=1, capacity=1)
    with ThreadPoolExecutor(max_workers=1) as executor:
        try:
            running = executor.submit(scheduler.observe, item, timeout=0.08)
            assert active.wait(1)
            assert scheduler.observe(item).reason == "guardian_scheduler_backpressure"
            assert (
                scheduler.protect(request.session, request.request_id, adapter).status
                == "committed"
            )
            assert running.result().status == "unknown"
        finally:
            release.set()
            assert scheduler.close()


def test_kill_before_first_observation_blocks_bootstrap(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "cold-kill.sqlite", kit)
    configuration(db, ready)
    session = ready.request.session
    request = GuardianControl(
        **V, session=session, expected_state=None, action="kill", reason="operator-cold-stop"
    )
    assert (
        db.control_guardian(request, review(ready, request, "cold-kill"), OWNER).status
        == "committed"
    )
    assert db.guardian_state(session).observation is None
    clock.at += timedelta(seconds=1)
    reports = FIXTURE["observations"](db, ready)
    assert db.observe_guardian(observation(ready, reports)).status == "committed"
    assert db.reserve_policy(FIXTURE["admission"](ready, reports)).reason == "guardian_kill"
    assert control(db, ready, "reset", "cold-reset").status == "committed"


def test_batch_rolls_back_first_reservation_if_guardian_expires_before_commit(
    tmp_path, monkeypatch
):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "batch-expiry.sqlite", kit)
    configuration(db, ready)
    reports = FIXTURE["observations"](db, ready)
    deadline = clock.at + timedelta(seconds=1)
    assert (
        db.observe_guardian(observation(ready, reports, expires_at=deadline)).status == "committed"
    )
    selected = FIXTURE["admission"](ready, reports)
    reserve = db._reserve

    def interpose(*args, **kwargs):
        result = reserve(*args, **kwargs)
        if result.status == "committed":
            clock.at = deadline
        return result

    monkeypatch.setattr(db, "_reserve", interpose)
    assert db.reserve_policy_batch((selected,))[0].reason == "policy_batch_expired"
    assert db.proof(kit.scope, selected.request.intent_id) is None
    assert db.balances(selected.request.session.account)[0].total == 0


def test_cancel_requires_acked_order_and_confirmed_cancellation(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "cancel.sqlite", kit)
    policy, reports, _ = healthy(db, ready)
    candidate = FIXTURE["admission"](ready, reports)
    opened = db.reserve_policy(candidate)
    assert opened.status == "committed"
    request = candidate.request
    member = ExposureMember(
        **V,
        obligation=request.intent_id,
        kind="reservation",
        group="fixture-idea",
        instrument_id=request.signal.instrument_id,
        side="long",
        quantity=opened.intent.quantity,
        risk=db.balances(request.session.account)[0].total,
    )
    missing = protection(
        ready,
        policy,
        reports,
        label="cancel-before-ack",
        action="cancel",
        quantity="0",
        obligation=request.intent_id,
        target_id="order",
    )
    assert (
        db.queue_protection(missing, review(ready, missing, "unacked-cancel"), OWNER).status
        == "denied"
    )
    build_report = FIXTURE["_PHASE6"]["report_for"]
    assert (
        db.apply_report(
            build_report(request, "accepted", event_at=clock.at, received_at=clock.at)
        ).status
        == "committed"
    )
    evidence = FIXTURE["observations"](db, ready, members=(member,), seq=2)
    cancel = protection(
        ready,
        policy,
        evidence,
        label="cancel-acked",
        action="cancel",
        quantity="0",
        obligation=request.intent_id,
        target_id="order",
    )
    assert (
        db.queue_protection(cancel, review(ready, cancel, "acked-cancel"), OWNER).status
        == "committed"
    )
    fake = FakeProtectiveAdapter(
        (FixtureTarget(request.session, "order", "cancel", "long", member.quantity),)
    )
    assert (
        db.step_protection(request.session, cancel.request_id, fake).reason
        == "guardian_protection_applied"
    )
    assert db.balances(request.session.account)[0].reserved == member.risk
    intent = db.protective_intent(request.session, cancel.request_id)
    actual = fake.lookup(record_digest(intent))
    clock.at += timedelta(seconds=1)
    assert (
        db.apply_report(
            build_report(request, "canceled", event_at=clock.at, received_at=clock.at)
        ).status
        == "committed"
    )
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    pair = FIXTURE["observations"](db, ready, seq=3)
    resolution = GuardianResolution(
        **V,
        intent=record_digest(intent),
        receipt=actual,
        registry=record_digest(pair[0]),
        reconciliation=record_digest(pair[1]),
    )
    assert (
        db.reconcile_protection(
            resolution, review(ready, resolution, "cancel-observed"), OWNER
        ).status
        == "committed"
    )
    assert db.balances(request.session.account)[0].total == 0


def test_protective_write_uncertainty_never_repeats_fake_effect(tmp_path, monkeypatch):
    from trishul.risk_authority import ledger

    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "unknown-write.sqlite", kit)
    member = position(ready)
    policy, reports, _ = healthy(db, ready, members=(member,))
    action = protection(ready, policy, reports)
    assert (
        db.queue_protection(action, review(ready, action, "before-unknown"), OWNER).status
        == "committed"
    )
    intent = db.protective_intent(action.session, action.request_id)
    adapter = FakeProtectiveAdapter(
        (FixtureTarget(action.session, action.target_id, "reduce", "long", member.quantity),)
    )
    original = ledger._commit

    def drop_commit(conn):
        row = conn.execute("SELECT status FROM guardian_protective").fetchone()
        if row[0] == "applied":
            raise sqlite3.OperationalError("fixture-commit-uncertain")
        original(conn)

    monkeypatch.setattr(ledger, "_commit", drop_commit)
    assert db.step_protection(action.session, action.request_id, adapter).status == "unknown"
    receipt = adapter.lookup(record_digest(intent))
    assert receipt.reduced_by == Decimal("1")
    assert db.step_protection(action.session, action.request_id, adapter).status == "unknown"
    assert adapter.lookup(record_digest(intent)) == receipt


def test_direct_guardian_expiry_during_mutation_rolls_back(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "direct-expiry.sqlite", kit)
    configuration(db, ready)
    pair = FIXTURE["observations"](db, ready)
    deadline = clock.at + timedelta(seconds=1)
    assert db.observe_guardian(observation(ready, pair, expires_at=deadline)).status == "committed"
    original = db._adjust_totals

    def cross_boundary(*args):
        original(*args)
        clock.at = deadline

    monkeypatch.setattr(db, "_adjust_totals", cross_boundary)
    candidate = FIXTURE["admission"](ready, pair)
    assert db.reserve_policy(candidate).reason == "guardian_expired_at_commit"
    assert db.proof(kit.scope, candidate.request.intent_id) is None
    assert db.balances(candidate.request.session.account)[0].total == 0


def test_reconnect_keeps_kill_latch_and_rejects_old_fence(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "reconnect.sqlite", kit)
    _, _, old = healthy(db, ready)
    assert control(db, ready, "kill", "reconnect-kill").status == "committed"
    with db._connect() as conn:
        lease, _ = db._lease(conn, record_digest(old.session.account))
    assert db.revoke_lease(lease).status == "committed"
    clock.at += timedelta(seconds=1)
    claim = FIXTURE["new_claim"](ready.request, worker="new-fixture")
    fresh = db.claim_lease(claim).lease
    assert fresh is not None and fresh.session.fencing_token > lease.session.fencing_token
    assert db.observe_guardian(old).reason == "guardian_unverified_feed_or_fence"
    ready.request = FIXTURE["bound"](kit.request, fresh).model_copy(update={"observations": ()})
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    mark = FIXTURE["equity"](kit.scope, fresh.session, 3, clock.at, prior=ready.checkpoint.latest)
    assert db.append_equity(mark).status == "committed"
    ready.checkpoint = db.checkpoint(kit.scope)
    pair = FIXTURE["observations"](db, ready, seq=2)
    updated = observation(ready, pair, sequence=1, predecessor=record_digest(old))
    assert db.observe_guardian(updated).status == "committed"
    assert db.guardian_state(fresh.session).mode == "kill"
    assert db.reserve_policy(FIXTURE["admission"](ready, pair)).reason == "guardian_kill"


@pytest.mark.parametrize("mode", ["manual", "automatic", "hybrid", "news"])
def test_prepared_matches_full_admission_and_replay(tmp_path, mode):
    kit = FIXTURE["prepare"](
        mode="manual" if mode == "news" else mode,
        extra=(FIXTURE["news_rule"](),) if mode == "news" else (),
    )
    path = tmp_path / "prepared.sqlite"
    if mode == "news":
        prior, clock = FIXTURE["open_ledger"](path, (kit,))
        db = GuardianLedger(path, clock, prior.trust)
        assert db.enable_guardian().status == "committed"
        ready = FIXTURE["install"](
            db,
            clock,
            kit,
            news=(
                FIXTURE["news_calendar"](
                    kit.scope, clock.at, cutoff=clock.at + timedelta(seconds=30)
                ),
            ),
        )
    else:
        db, _, (ready,) = use(path, kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    engine = PreparedAccounts(db)
    assert engine.reserve(request).reason == "prepared_state_unavailable"
    assert engine.refresh(request.request.session.account)
    oracle = db._prepare_admission(request)
    assert oracle is not None
    candidate = engine.prepare((request,))
    assert candidate._plans == (oracle,)
    result = candidate.commit()[0]
    assert result.status == "committed"
    assert result.intent == oracle.authorization.commit.intent
    assert candidate.commit()[0].reason == "prepared_batch_consumed"
    replay = engine.reserve(request)
    assert replay.status == "replayed" and replay.intent is None
    assert db.proof(kit.scope, request.request.intent_id) == oracle.proof


@pytest.mark.parametrize("event", ["kill", "exposure", "rollback", "expire"])
def test_prepared_refuses_changed_authority_without_full_evaluation(tmp_path, monkeypatch, event):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "changed.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    engine = PreparedAccounts(db)
    assert engine.refresh(request.request.session.account)
    candidate = engine.prepare((request,))
    assert candidate._plans[0] is not None
    if event == "kill":
        assert control(db, ready, "kill", "prepared-kill-race").status == "committed"
    elif event == "exposure":
        changed = reports[0].model_copy(update={"sequence": reports[0].sequence + 1})
        assert db.observe_exposure(changed).status == "committed"
    elif event == "rollback":
        clock.at -= timedelta(microseconds=1)
    else:
        clock.at = candidate._plans[0].proof.expires_at

    def no_locked_evaluation(*args, **kwargs):
        pytest.fail("prepared-only transaction attempted full evaluation")

    monkeypatch.setattr(db, "_evaluate_admission", no_locked_evaluation)
    assert candidate.commit()[0].status in {"denied", "busy"}
    assert db.proof(kit.scope, request.request.intent_id) is None


def test_priority_writer_keeps_prepared_batch_together(tmp_path):
    a, b = (FIXTURE["prepare"](name) for name in ("batch-a", "batch-b"))
    db, _, ready = use(tmp_path / "prepared-batch.sqlite", a, b, portfolios=("pair", "pair"))
    requests = tuple(FIXTURE["admission"](kit, healthy(db, kit)[1]) for kit in ready)
    engine = PreparedAccounts(db)
    for request in requests:
        assert engine.refresh(request.request.session.account)
    batch = engine.prepare(requests)
    writer = PriorityGuardianWriter(db, regular=1, protective=1)
    try:
        outcome = writer.reserve_batch(batch, timeout=5)
    finally:
        assert writer.close(timeout=5)
    assert outcome.queue_ns is not None and outcome.operation_ns is not None
    assert [result.status for result in outcome.results] == ["committed", "committed"]
    assert outcome.results[0].intent != outcome.results[1].intent


def test_prepared_refreshes_shared_exposure_after_peer_receipts(tmp_path):
    kits = tuple(FIXTURE["prepare"](name) for name in ("peer-a", "peer-b"))
    db, _, (left, right) = use(
        tmp_path / "prepared-peer.sqlite", *kits, portfolios=("pair", "pair")
    )
    _, left_reports, _ = healthy(db, left)
    _, right_reports, prior = healthy(db, right)
    request = FIXTURE["admission"](left, left_reports)
    engine = PreparedAccounts(db)
    assert engine.refresh(request.request.session.account)
    original = engine.prepare((request,))._plans[0]
    assert original is not None
    changed = tuple(
        feed.model_copy(update={"sequence": feed.sequence + 1}) for feed in right_reports
    )
    assert all(db.observe_exposure(feed).status == "committed" for feed in changed)
    next_evidence = observation(right, changed, sequence=2, predecessor=record_digest(prior))
    assert db.observe_guardian(next_evidence).status == "committed"
    updated = engine.prepare((request,))
    oracle = db._prepare_admission(request)
    assert oracle is not None and oracle.versions != original.versions
    assert updated._plans == (oracle,)
    assert updated.commit()[0].status == "committed"


def test_prepared_batch_requires_reconciliation_after_uncertain_commit(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "prepared-unknown.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    engine = PreparedAccounts(db)
    assert engine.refresh(request.request.session.account)
    batch = engine.prepare((request,))
    commit = ledger_storage._commit

    def lose_receipt(connection):
        commit(connection)
        raise sqlite3.OperationalError("synthetic lost commit receipt")

    monkeypatch.setattr(ledger_storage, "_commit", lose_receipt)
    assert batch.commit()[0].status == "unknown"
    assert batch.commit()[0].reason == "prepared_batch_consumed"
    saved = db.reconcile(request.request)
    assert (saved.status, saved.intent) == ("replayed", None)


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("warm", [False, True])
def test_prepared_failed_evaluation_records_checkpoint_hold(tmp_path, batch, warm):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "prepared-hold.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    engine = PreparedAccounts(db)
    if warm:
        assert engine.refresh(request.request.session.account)
    invalid_snapshot = request.request.snapshot.model_copy(
        update={"balance": request.request.snapshot.balance + Decimal(1)}
    )
    invalid = request.model_copy(
        update={"request": request.request.model_copy(update={"snapshot": invalid_snapshot})}
    )
    result = engine.prepare((invalid,)).commit()[0] if batch else engine.reserve(invalid)
    assert result.reason == "checkpoint_not_current"
    assert db.hold(kit.scope)[1] == "checkpoint_not_current"
    assert db.proof(kit.scope, invalid.request.intent_id) is None


def test_independent_wave_records_partial_outcomes_and_kill(tmp_path):
    kits = tuple(FIXTURE["prepare"](name) for name in ("wave-a", "wave-b"))
    db, _, ready = use(tmp_path / "independent-wave.sqlite", *kits)
    reports = [healthy(db, item)[1] for item in ready]
    requests = tuple(
        FIXTURE["admission"](item, pair) for item, pair in zip(ready, reports, strict=True)
    )
    engine = PreparedAccounts(db)
    for request in requests:
        assert engine.refresh(request.request.session.account)
    assert control(db, ready[0], "kill", "independent-wave-kill").status == "committed"
    results = engine.reserve_independent(requests)
    assert results[0].reason == "guardian_kill"
    assert results[1].status == "committed"
    assert db.proof(kits[0].scope, requests[0].request.intent_id) is None
    assert db.proof(kits[1].scope, requests[1].request.intent_id) is not None


def test_independent_wave_conserves_shared_portfolio(tmp_path):
    kits = tuple(FIXTURE["prepare"](name) for name in ("shared-wave-a", "shared-wave-b"))
    db, _, ready = use(tmp_path / "independent-shared.sqlite", *kits, portfolios=("pair", "pair"))
    reports = [healthy(db, item)[1] for item in ready]
    requests = tuple(
        FIXTURE["admission"](item, pair) for item, pair in zip(ready, reports, strict=True)
    )
    engine = PreparedAccounts(db)
    for request in requests:
        assert engine.refresh(request.request.session.account)
    outcomes = engine.reserve_independent(requests)
    assert all(item.status == "committed" for item in outcomes)
    account_a, portfolio_a = db.balances(requests[0].request.session.account)
    account_b, portfolio_b = db.balances(requests[1].request.session.account)
    assert portfolio_a == portfolio_b
    assert portfolio_a.total == account_a.total + account_b.total
    assert db.reconcile(requests[0].request).status == "replayed"
    assert db.reconcile(requests[1].request).status == "replayed"


def test_continuous_owner_rebuilds_and_matches_full_evaluator(tmp_path):
    kit = FIXTURE["prepare"]()
    left, clock, (ready,) = use(tmp_path / "continuous.sqlite", kit)
    _, reports, previous = healthy(left, ready)
    request = FIXTURE["admission"](ready, reports)
    owner = ContinuousRisk(left)
    assert owner.register(request.request.session.account)
    initial = owner.snapshot(request.request.session.account)
    assert initial is not None

    # Changes made through an independent ledger invalidate the derived state.
    changed = tuple(feed.model_copy(update={"sequence": feed.sequence + 1}) for feed in reports)
    assert all(left.observe_exposure(feed).status == "committed" for feed in changed)
    assert owner.snapshot(request.request.session.account) is None
    evidence = observation(ready, changed, sequence=2, predecessor=record_digest(previous))
    assert owner.observe_guardian(evidence).status == "committed"
    snapshot = owner.snapshot(request.request.session.account)
    assert snapshot is not None and snapshot.versions != initial.versions
    fresh = FIXTURE["admission"](ready, changed)
    oracle = left._prepare_admission(fresh)
    assert oracle is not None

    # A new owner has no volatile state. Registration rebuilds from committed evidence.
    restarted = GuardianLedger(tmp_path / "continuous.sqlite", clock, left.trust)
    recovered = ContinuousRisk(restarted)
    assert recovered.snapshot(fresh.request.session.account) is None
    assert recovered.register(fresh.request.session.account)
    assert recovered.snapshot(fresh.request.session.account) == snapshot
    result = recovered.reserve((fresh,))[0]
    assert result.status == "committed"
    assert result.intent == oracle.authorization.commit.intent
    assert restarted.proof(kit.scope, fresh.request.intent_id) == oracle.proof


def test_continuous_owner_exposure_sequence_gap_fails_closed(tmp_path):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "continuous-gap.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    owner = ContinuousRisk(db)
    assert owner.register(request.request.session.account)
    gap = reports[0].model_copy(update={"sequence": reports[0].sequence + 2})
    result = owner.observe_exposure(gap)
    assert result.status != "unknown"
    assert owner.snapshot(request.request.session.account) is None
    assert owner.reserve((request,))[0].status != "committed"
    assert db.proof(kit.scope, request.request.intent_id) is None


def test_continuous_coordinator_orders_shared_wave_and_preserves_oracle(tmp_path):
    kits = tuple(FIXTURE["prepare"](name) for name in ("continuous-a", "continuous-b"))
    db, _, ready = use(tmp_path / "continuous-wave.sqlite", *kits, portfolios=("pair", "pair"))
    reports = [healthy(db, item)[1] for item in ready]
    requests = tuple(
        FIXTURE["admission"](item, pair) for item, pair in zip(ready, reports, strict=True)
    )
    owner = ContinuousRisk(db, capacity=2)
    assert all(owner.register(request.request.session.account) for request in requests)
    outcomes = owner.reserve(tuple(reversed(requests)))
    assert all(result.status == "committed" for result in outcomes)
    for kit, request in zip(kits, requests, strict=True):
        proof = db.proof(kit.scope, request.request.intent_id)
        assert proof is not None and proof.request_digest == record_digest(request)
    first, portfolio = db.balances(requests[0].request.session.account)
    second, other = db.balances(requests[1].request.session.account)
    assert portfolio == other and portfolio.total == first.total + second.total


def test_continuous_owner_capacity_and_busy_are_explicit(tmp_path):
    kits = tuple(FIXTURE["prepare"](name) for name in ("capacity-a", "capacity-b"))
    db, _, ready = use(tmp_path / "continuous-capacity.sqlite", *kits)
    reports = [healthy(db, item)[1] for item in ready]
    requests = tuple(
        FIXTURE["admission"](item, pair) for item, pair in zip(ready, reports, strict=True)
    )
    owner = ContinuousRisk(db, capacity=1)
    assert owner.register(requests[0].request.session.account)
    assert not owner.register(requests[1].request.session.account)
    assert owner._owner.acquire(blocking=False)
    try:
        result = owner.reserve((requests[0],))[0]
        assert result.reason == "risk_coordinator_busy"
    finally:
        owner._owner.release()
    assert db.proof(kits[0].scope, requests[0].request.intent_id) is None


def test_continuous_coordinator_unknown_commit_requires_reconciliation(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "continuous-unknown.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    owner = ContinuousRisk(db)
    assert owner.register(request.request.session.account)
    commit = ledger_storage._commit

    def lose_receipt(connection):
        commit(connection)
        raise sqlite3.OperationalError("synthetic lost commit receipt")

    monkeypatch.setattr(ledger_storage, "_commit", lose_receipt)
    assert owner.reserve((request,))[0].status == "unknown"
    assert owner.reserve((request,))[0].reason == "risk_reconciliation_required"
    result = owner.reconcile(request)
    assert result.status == "replayed" and result.intent is None
    monkeypatch.setattr(ledger_storage, "_commit", commit)
    replay = owner.reserve((request,))[0]
    assert replay.status == "replayed" and replay.intent is None


@pytest.mark.parametrize("mode", ["manual", "automatic", "hybrid", "news"])
def test_continuous_admission_matches_authoritative_policy(tmp_path, mode):
    kit = FIXTURE["prepare"](
        mode="manual" if mode == "news" else mode,
        extra=(FIXTURE["news_rule"](),) if mode == "news" else (),
    )
    path = tmp_path / "continuous-oracle.sqlite"
    if mode == "news":
        prior, clock = FIXTURE["open_ledger"](path, (kit,))
        db = GuardianLedger(path, clock, prior.trust)
        assert db.enable_guardian().status == "committed"
        ready = FIXTURE["install"](
            db,
            clock,
            kit,
            news=(
                FIXTURE["news_calendar"](
                    kit.scope, clock.at, cutoff=clock.at + timedelta(seconds=30)
                ),
            ),
        )
    else:
        db, _, (ready,) = use(path, kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    oracle = db._prepare_admission(request)
    assert oracle is not None
    owner = ContinuousRisk(db)
    assert owner.register(request.request.session.account)
    outcome = owner.reserve((request,))[0]
    assert outcome.status == "committed"
    assert outcome.intent == oracle.authorization.commit.intent
    assert db.proof(kit.scope, request.request.intent_id) == oracle.proof


def test_continuous_equity_updates_durable_checkpoint_and_restarts(tmp_path):
    kit = FIXTURE["prepare"]()
    path = tmp_path / "continuous-equity.sqlite"
    db, clock, (ready,) = use(path, kit)
    healthy(db, ready)
    owner = ContinuousRisk(db)
    assert owner.register(ready.request.session.account)
    initial = owner.snapshot(ready.request.session.account)
    assert initial is not None
    event = FIXTURE["equity"](
        kit.scope,
        ready.request.session,
        ready.checkpoint.latest.observation.sequence + 1,
        clock.at,
        prior=ready.checkpoint.latest,
    )
    assert owner.append_equity(event).status == "committed"
    checkpoint = db.checkpoint(kit.scope)
    assert checkpoint.event_digest == record_digest(event)
    # A later feed is required before new risk, preserving the evidence gate.
    assert owner.snapshot(ready.request.session.account) is None
    restarted = GuardianLedger(path, clock, db.trust)
    assert restarted.checkpoint(kit.scope) == checkpoint
    assert ContinuousRisk(restarted).snapshot(ready.request.session.account) is None


def test_priority_writer_protects_between_independent_account_commits(tmp_path, monkeypatch):
    kits = tuple(FIXTURE["prepare"](name) for name in ("writer-a", "writer-b", "protect-c"))
    db, _, ready = use(tmp_path / "wave-priority.sqlite", *kits)
    reports = []
    for index, item in enumerate(ready):
        members = (position(item),) if index == 2 else ()
        reports.append(healthy(db, item, members=members))
    requests = tuple(FIXTURE["admission"](ready[index], reports[index][1]) for index in range(2))
    owner = ContinuousRisk(db)
    for request in requests:
        assert owner.register(request.request.session.account)
    member = position(ready[2])
    action = protection(ready[2], reports[2][0], reports[2][1])
    assert (
        db.queue_protection(action, review(ready[2], action, "wave-protection"), OWNER).status
        == "committed"
    )
    adapter = FakeProtectiveAdapter(
        (FixtureTarget(action.session, action.target_id, "reduce", action.side, member.quantity),)
    )
    started, release = Event(), Event()
    calls = []
    reserve = owner.reserve
    protect = db.step_protection

    def controlled(items):
        calls.append("admission")
        if len(calls) == 1:
            started.set()
            assert release.wait(3)
        return reserve(items)

    def protective(*args):
        calls.append("protection")
        return protect(*args)

    monkeypatch.setattr(owner, "reserve", controlled)
    monkeypatch.setattr(db, "step_protection", protective)
    writer = PriorityGuardianWriter(db, regular=2, protective=1)
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            wave = pool.submit(writer.reserve_wave, owner, requests, timeout=5)
            assert started.wait(2)
            protection_result = pool.submit(
                writer.protect, action.session, action.request_id, adapter, timeout=5
            )
            with writer._monitor:
                assert writer._monitor.wait_for(lambda: bool(writer._work[1]), timeout=2)
            release.set()
            assert protection_result.result(timeout=5).result.status == "committed"
            outcomes = wave.result(timeout=5)
            assert all(item.result.status == "committed" for item in outcomes)
            assert calls == ["admission", "protection", "admission"]
        finally:
            release.set()
            assert writer.close(timeout=5)


def test_priority_wave_timeout_requires_finished_operation_and_reconciliation(
    tmp_path, monkeypatch
):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "wave-timeout.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    owner = ContinuousRisk(db)
    assert owner.register(request.request.session.account)
    started, release, finished = Event(), Event(), Event()
    original = owner.reserve

    def stalled(items):
        started.set()
        assert release.wait(3)
        try:
            return original(items)
        finally:
            finished.set()

    monkeypatch.setattr(owner, "reserve", stalled)
    writer = PriorityGuardianWriter(db, regular=1, protective=1)
    try:
        outcome = writer.reserve_wave(owner, (request,), timeout=0.2)[0]
        assert started.is_set() and outcome.result.status == "unknown"
        assert (
            writer.reserve_wave(owner, (request,))[0].result.reason
            == "risk_reconciliation_required"
        )
        assert writer.reconcile_wave(owner, request).reason == "priority_operation_running"
        release.set()
        assert finished.wait(3)
        result = writer.reconcile_wave(owner, request)
        assert result.status == "replayed" and result.intent is None
        assert db.reconcile(request.request).status == "replayed"
    finally:
        release.set()
        assert writer.close(timeout=5)


def test_replayed_observation_reuses_only_current_projection(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "replayed-projection.sqlite", kit)
    _, reports, observation_record = healthy(db, ready)
    owner = ContinuousRisk(db)
    assert owner.register(ready.request.session.account)
    original = owner.snapshot(ready.request.session.account)
    assert original is not None
    prepare = db._prepare_account
    calls = []

    def counted(account):
        calls.append(account)
        return prepare(account)

    monkeypatch.setattr(db, "_prepare_account", counted)
    assert owner.observe_guardian(observation_record).status == "replayed"
    assert calls == []
    assert owner.snapshot(ready.request.session.account) == original
    updated = reports[0].model_copy(update={"sequence": reports[0].sequence + 1})
    assert db.observe_exposure(updated).status == "committed"
    assert owner.observe_guardian(observation_record).status == "replayed"
    assert len(calls) == 1
    assert owner.snapshot(ready.request.session.account) is None


def test_priority_writer_bounds_regular_starvation_during_protection(tmp_path):
    kit = FIXTURE["prepare"]()
    db, _, _ = use(tmp_path / "priority-fairness.sqlite", kit)
    writer = PriorityGuardianWriter(db, regular=2, protective=16)
    started, release = Event(), Event()
    order = []

    def block():
        started.set()
        assert release.wait(3)
        return LedgerResult("committed", "fixture_start")

    def record(label):
        order.append(label)
        return LedgerResult("committed", "fixture_recorded")

    with ThreadPoolExecutor(max_workers=12) as pool:
        try:
            first = pool.submit(writer._submit, block, protective=False, timeout=5)
            assert started.wait(2)
            protected = [
                pool.submit(writer._submit, lambda: record("protect"), protective=True, timeout=5)
                for _ in range(10)
            ]
            regular = pool.submit(
                writer._submit, lambda: record("regular"), protective=False, timeout=5
            )
            with writer._monitor:
                assert writer._monitor.wait_for(
                    lambda: len(writer._work[1]) == 10 and len(writer._work[0]) == 1,
                    timeout=3,
                )
            release.set()
            assert first.result(timeout=5).result.status == "committed"
            assert all(item.result(timeout=5).result.status == "committed" for item in protected)
            assert regular.result(timeout=5).result.status == "committed"
            assert order == ["protect"] * 8 + ["regular"] + ["protect"] * 2
        finally:
            release.set()
            assert writer.close(timeout=5)


def test_sustained_protection_services_waiting_admission(tmp_path, monkeypatch):
    kits = tuple(FIXTURE["prepare"](f"load-{index}") for index in range(12))
    db, _, ready = use(tmp_path / "sustained-protection.sqlite", *kits)
    records = [
        healthy(db, item, members=(position(item),) if index >= 2 else ())
        for index, item in enumerate(ready)
    ]
    requests = tuple(FIXTURE["admission"](ready[index], records[index][1]) for index in range(2))
    owner = ContinuousRisk(db)
    for item in requests:
        assert owner.register(item.request.session.account)
    actions = []
    for index in range(2, 12):
        item = ready[index]
        member = position(item)
        action = protection(item, records[index][0], records[index][1], label=f"protect-{index}")
        assert (
            db.queue_protection(
                action, review(item, action, f"approve-protect-{index}"), OWNER
            ).status
            == "committed"
        )
        adapter = FakeProtectiveAdapter(
            (
                FixtureTarget(
                    action.session, action.target_id, "reduce", action.side, member.quantity
                ),
            )
        )
        actions.append((action, adapter))
    first_started, release_first = Event(), Event()
    first_protection, release_protection = Event(), Event()
    order = []
    reserve = owner.reserve
    protect = db.step_protection

    def controlled(items):
        order.append("admission")
        if len(order) == 1:
            first_started.set()
            assert release_first.wait(5)
        return reserve(items)

    def protective(*args):
        order.append("protect")
        if not first_protection.is_set():
            first_protection.set()
            assert release_protection.wait(5)
        return protect(*args)

    monkeypatch.setattr(owner, "reserve", controlled)
    monkeypatch.setattr(db, "step_protection", protective)
    writer = PriorityGuardianWriter(db, regular=2, protective=16)
    with ThreadPoolExecutor(max_workers=12) as pool:
        try:
            wave = pool.submit(writer.reserve_wave, owner, requests, timeout=5)
            assert first_started.wait(2)
            protection_futures = [
                pool.submit(writer.protect, action.session, action.request_id, adapter, timeout=5)
                for action, adapter in actions
            ]
            with writer._monitor:
                assert writer._monitor.wait_for(lambda: len(writer._work[1]) == 10, timeout=4)
            release_first.set()
            assert first_protection.wait(2)
            with writer._monitor:
                assert writer._monitor.wait_for(lambda: len(writer._work[0]) == 1, timeout=4)
            release_protection.set()
            results = wave.result(timeout=10)
            assert all(item.result.status == "committed" for item in results)
            assert all(
                item.result(timeout=10).result.status == "committed" for item in protection_futures
            )
            second = order.index("admission", 1)
            assert order[1:second] == ["protect"] * 8
            assert order[second + 1 :] == ["protect"] * 2
            for action, adapter in actions:
                intent = db.protective_intent(action.session, action.request_id)
                receipt = adapter.lookup(record_digest(intent))
                assert receipt.outcome == "applied"
        finally:
            release_first.set()
            release_protection.set()
            assert writer.close(timeout=5)


@pytest.mark.parametrize("batch", [False, True])
def test_prepared_policy_revocation_matches_current_ledger_hold(tmp_path, batch):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "prepared-revocation.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    engine = PreparedAccounts(db)
    assert engine.refresh(request.request.session.account)
    prepared = engine.prepare((request,))
    assert prepared._plans[0] is not None
    revocation = FIXTURE["request"](
        kit.scope,
        action="revoke",
        predecessor=ready.checkpoint.policy_digest,
        key="prepared-policy-revoke",
    )
    assert db.policies.change(revocation, FIXTURE["review"](revocation)).status == "committed"
    assert db.hold(kit.scope)[1] == "reviewed_policy_transition"
    result = prepared.commit()[0] if batch else engine.reserve(request)
    assert (result.status, result.reason) == ("denied", "new_risk_hold")
    assert db.reserve_policy(request).reason == "new_risk_hold"
    assert db.proof(kit.scope, request.request.intent_id) is None


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("batch", [False, True])
def test_missing_operational_evidence_matches_accepted_evaluator(tmp_path, warm, batch):
    kit = FIXTURE["prepare"]()
    db, _, (ready,) = use(tmp_path / "missing-operational.sqlite", kit)
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    invalid = request.model_copy(update={"frame": "f" * 64})
    engine = PreparedAccounts(db)
    if warm:
        assert engine.refresh(request.request.session.account)
    result = engine.prepare((invalid,)).commit()[0] if batch else engine.reserve(invalid)
    reference = db.reserve_policy(invalid)
    assert (result.status, result.reason) == (reference.status, reference.reason)
    assert (result.status, result.reason) == ("denied", "unverified_operational_evidence")
    assert db.hold(kit.scope) is None
    assert db.proof(kit.scope, invalid.request.intent_id) is None


def test_portfolio_lookup_preserves_order_duplicates_and_missing_accounts(tmp_path):
    kits = tuple(FIXTURE["prepare"](name) for name in ("lookup-a", "lookup-b"))
    db, _, ready = use(tmp_path / "lookup.sqlite", *kits, portfolios=("portfolio-a", "portfolio-b"))
    key_a = record_digest(ready[0].request.session.account)
    key_b = record_digest(ready[1].request.session.account)
    assert db._account_portfolios((key_b, "f" * 64, key_a, key_b)) == (
        "portfolio-b",
        None,
        "portfolio-a",
        "portfolio-b",
    )
    assert db._account_portfolios(()) == ()
    unavailable = GuardianLedger(tmp_path / "missing.sqlite", db._clock, db.trust)
    assert unavailable._account_portfolios(()) is None


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("changes_after_observation", [False, True])
def test_unhealthy_mandatory_watcher_preserves_guardian_latch(
    tmp_path, monkeypatch, warm, batch, changes_after_observation
):
    kit = FIXTURE["prepare"](mode="automatic")
    path = tmp_path / "prepared-watcher.sqlite"
    prior, clock = FIXTURE["open_ledger"](path, (kit,))
    db = GuardianLedger(path, clock, prior.trust)
    assert db.enable_guardian().status == "committed"
    db.watcher.enable_watcher()
    scope = record_digest(kit.scope)
    source = FIXTURE["Source"](
        **V,
        source_id="fixture-watch",
        revision=1,
        predecessor=None,
        scope=FIXTURE["Scope"](
            **V, issuer="Fixture Firm", policy_scope=scope, locale="en", rights_id="fixture"
        ),
        url="https://issuer.fixture.test/terms",
        format="text",
        destinations=(
            FIXTURE["Destination"](
                **V,
                host="issuer.fixture.test",
                path="/terms",
                allow_descendants=False,
                query_keys=(),
            ),
        ),
        role="terms",
        effective=FIXTURE["Interval"](**V, start=FIXTURE["NOW"] - 30 * FIXTURE["DAY"], end=None),
        rights="synthetic_bytes",
        priority="active_mandatory",
        enabled=True,
        fresh_seconds=600,
        authored_by=OWNER,
    )
    approval = FIXTURE["WatchReview"](
        **V,
        operation="register-authoritative-source",
        subject=record_digest(source),
        scope=scope,
        proposer=OWNER,
        reviewer="fixture-reviewer",
        request_digest="0" * 64,
        predecessor=None,
        action="register",
        rollback_target=None,
        issued_at=FIXTURE["NOW"],
        expires_at=FIXTURE["NOW"] + FIXTURE["HOUR"],
    )
    registered = db.watcher.register(
        source,
        approval.model_copy(update={"request_digest": FIXTURE["review_payload"](approval)}),
    )
    ready = FIXTURE["install"](db, clock, kit, watcher_sources=(registered,))
    reports = FIXTURE["observations"](db, ready)
    configuration(db, ready)
    observed = observation(ready, reports)
    if changes_after_observation:
        monkeypatch.setattr(
            db.watcher,
            "health_within",
            lambda connection, source, at: (True, at + timedelta(hours=1)),
        )
    outcome = db.observe_guardian(observed)
    state = db.guardian_state(observed.session)
    if changes_after_observation:
        assert outcome.reason == "verified_observation" and state.mode == "healthy"
    else:
        assert outcome.reason == "mandatory_watcher_unavailable"
        assert state.mode == "hold" and state.latch is not None
    request = FIXTURE["admission"](ready, reports)
    engine = PreparedAccounts(db)
    if warm:
        assert engine.refresh(request.request.session.account)
    if changes_after_observation:
        monkeypatch.setattr(
            db.watcher, "health_within", lambda connection, source, at: (False, None)
        )
    oracle_path = tmp_path / "watcher-oracle.sqlite"
    shutil.copyfile(path, oracle_path)
    oracle = GuardianLedger(oracle_path, clock, db.trust)
    reference = oracle.reserve_policy(request)
    result = engine.prepare((request,)).commit()[0] if batch else engine.reserve(request)
    assert (result.status, result.reason) == (reference.status, reference.reason)
    expected = "watcher_material_uncertainty" if changes_after_observation else "guardian_hold"
    assert result.reason == expected
    if changes_after_observation:
        assert db.hold(kit.scope)[1] == oracle.hold(kit.scope)[1] == expected
    else:
        assert db.guardian_state(observed.session) == state
    assert db.proof(kit.scope, request.request.intent_id) is None


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("batch", [False, True])
def test_news_window_denial_matches_accepted_evaluator(tmp_path, warm, batch):
    kit = FIXTURE["prepare"](extra=(FIXTURE["news_rule"](),))
    path = tmp_path / "news-prohibited.sqlite"
    prior, clock = FIXTURE["open_ledger"](path, (kit,))
    db = GuardianLedger(path, clock, prior.trust)
    assert db.enable_guardian().status == "committed"
    ready = FIXTURE["install"](
        db,
        clock,
        kit,
        news=(
            FIXTURE["news_calendar"](kit.scope, clock.at, cutoff=clock.at - timedelta(seconds=1)),
        ),
    )
    _, reports, _ = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    engine = PreparedAccounts(db)
    if warm:
        assert engine.refresh(request.request.session.account)
    result = engine.prepare((request,)).commit()[0] if batch else engine.reserve(request)
    reference = db.reserve_policy(request)
    assert (result.status, result.reason) == (reference.status, reference.reason)
    assert (result.status, result.reason) == ("denied", "strategy_behavior_prohibited")
    assert db.proof(kit.scope, request.request.intent_id) is None


def test_priority_writer_bounds_repeated_regular_waits(tmp_path):
    kit = FIXTURE["prepare"]()
    db, _, _ = use(tmp_path / "priority-multiple-rounds.sqlite", kit)
    writer = PriorityGuardianWriter(db, regular=4, protective=32)
    started, release = Event(), Event()
    order = []

    def block():
        started.set()
        assert release.wait(5)
        return LedgerResult("committed", "fixture_start")

    def record(label):
        order.append(label)
        return LedgerResult("committed", "fixture_recorded")

    with ThreadPoolExecutor(max_workers=28) as pool:
        try:
            first = pool.submit(writer._submit, block, protective=False, timeout=5)
            assert started.wait(2)
            protected = [
                pool.submit(writer._submit, lambda: record("protect"), protective=True, timeout=5)
                for _ in range(24)
            ]
            regular = [
                pool.submit(writer._submit, lambda: record("regular"), protective=False, timeout=5)
                for _ in range(3)
            ]
            with writer._monitor:
                assert writer._monitor.wait_for(
                    lambda: len(writer._work[1]) == 24 and len(writer._work[0]) == 3,
                    timeout=4,
                )
            release.set()
            assert first.result(timeout=5).result.status == "committed"
            assert all(item.result(timeout=5).result.status == "committed" for item in protected)
            assert all(item.result(timeout=5).result.status == "committed" for item in regular)
            assert order == (["protect"] * 8 + ["regular"]) * 3
        finally:
            release.set()
            assert writer.close(timeout=5)


@pytest.mark.parametrize("update", ["refresh", "checkpoint", "disconnect", "material_equity"])
def test_independent_admission_revalidates_maintenance_before_write(tmp_path, monkeypatch, update):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "maintenance-race.sqlite", kit)
    _, reports, previous = healthy(db, ready)
    request = FIXTURE["admission"](ready, reports)
    owner = ContinuousRisk(db)
    assert owner.register(request.request.session.account)
    original = db._reserve
    advanced = False

    def advance_then_reserve(*args, **kwargs):
        nonlocal advanced
        assert not advanced
        assert kwargs["prepared"] is not None
        advanced = True
        if update in {"checkpoint", "material_equity"}:
            mark = FIXTURE["equity"](
                ready.enrollment.scope,
                ready.request.session,
                ready.checkpoint.latest.observation.sequence + 1,
                clock.at,
                prior=ready.checkpoint.latest,
                gross="8000" if update == "material_equity" else "10000",
            )
            assert db.append_equity(mark).status == "committed"
        else:
            successor = observation(
                ready,
                reports,
                sequence=2,
                predecessor=record_digest(previous),
                connected=update != "disconnect",
            )
            assert db.observe_guardian(successor).status == "committed"
        return original(*args, **kwargs)

    monkeypatch.setattr(db, "_reserve", advance_then_reserve)
    (result,) = owner.reserve((request,))
    assert advanced
    proof = db.proof(kit.scope, request.request.intent_id)
    if update == "refresh":
        assert result.status == "committed", result
        assert proof is not None and proof.request_digest == record_digest(request)
        assert db.reconcile(request.request).status == "replayed"
    else:
        assert (result.status, result.reason) == (
            "denied",
            {
                "checkpoint": "admission_predecessor_changed",
                "disconnect": "guardian_hold",
                "material_equity": "new_risk_hold",
            }[update],
        )
        assert proof is None
        if update == "checkpoint":
            assert db.hold(kit.scope) is None


@pytest.mark.parametrize("phase", ["half_pair", "mixed_epoch", "complete_successor"])
def test_independent_offer_refuses_incompatible_maintenance_evidence(tmp_path, monkeypatch, phase):
    kits = tuple(FIXTURE["prepare"](name) for name in ("maintained", "peer"))
    db, clock, (left, right) = use(
        tmp_path / "maintenance-shared.sqlite", *kits, portfolios=("shared", "shared")
    )
    _, left_pair, _ = healthy(db, left)
    _, right_pair, prior = healthy(db, right)
    request = FIXTURE["admission"](
        right if phase == "complete_successor" else left,
        right_pair if phase == "complete_successor" else left_pair,
    )
    owner = ContinuousRisk(db)
    assert owner.register(request.request.session.account)
    original = db._reserve

    def advance_then_reserve(*args, **kwargs):
        assert kwargs["prepared"] is not None
        if phase == "mixed_epoch":
            clock.at += timedelta(seconds=1)
            mark = FIXTURE["equity"](
                right.enrollment.scope,
                right.request.session,
                right.checkpoint.latest.observation.sequence + 1,
                clock.at,
                prior=right.checkpoint.latest,
            )
            assert db.append_equity(mark).status == "committed"
            right.checkpoint = db.checkpoint(right.enrollment.scope)
        pair = tuple(
            feed.model_copy(
                update={
                    "sequence": feed.sequence + 1,
                    "as_of": right.checkpoint.latest.observation.event_at,
                    "received_at": clock.at,
                }
            )
            for feed in right_pair
        )
        assert db.observe_exposure(pair[0]).status == "committed"
        if phase != "half_pair":
            assert db.observe_exposure(pair[1]).status == "committed"
            evidence = observation(right, pair, sequence=2, predecessor=record_digest(prior))
            assert db.observe_guardian(evidence).reason == "verified_observation"
        return original(*args, **kwargs)

    monkeypatch.setattr(db, "_reserve", advance_then_reserve)
    (result,) = owner.reserve((request,))
    assert (result.status, result.reason) == {
        "half_pair": ("busy", "reconciliation_pending"),
        "mixed_epoch": ("denied", "exposure_unreconciled"),
        "complete_successor": ("denied", "guardian_evidence_changed"),
    }[phase]
    assert db.reconcile(request.request).status == "absent"


def portfolio_publication_fixture(db, items, *, loss=False):
    from trishul.risk_authority.checkpoints import advance

    evidence = []
    for i, (ready, pair, previous) in enumerate(items):
        event = FIXTURE["equity"](
            ready.enrollment.scope,
            ready.request.session,
            ready.checkpoint.latest.observation.sequence + 1,
            ready.clock.at,
            prior=ready.checkpoint.latest,
            gross="8000" if loss and i == 0 else "10000",
        )
        with db._connect() as conn:
            projected = db._projection(conn, ready.enrollment, ready.clock.at)
        checkpoint = advance(projected[0], event, ready.checkpoint)
        feeds = tuple(feed.model_copy(update={"sequence": feed.sequence + 1}) for feed in pair)
        observation_record = observation(
            ready,
            feeds,
            sequence=previous.sequence + 1,
            predecessor=record_digest(previous),
            checkpoint=record_digest(checkpoint),
        )
        evidence.append((event, *feeds, observation_record))
    return tuple(evidence)


@pytest.mark.parametrize(
    "case", ["complete", "loss", "missing", "timestamp", "bad_feed", "interrupt", "lost_ack"]
)
def test_publish_complete_portfolio_uses_existing_lineage_and_vetoes(tmp_path, monkeypatch, case):
    kits = tuple(FIXTURE["prepare"](name) for name in ("publish-a", "publish-b"))
    path = tmp_path / "portfolio-publication.sqlite"
    db, clock, items = use(path, *kits, portfolios=("publication", "publication"))
    parts = [healthy(db, item) for item in items]
    requests = tuple(FIXTURE["admission"](ready, parts[i][1]) for i, ready in enumerate(items))
    evidence = portfolio_publication_fixture(
        db,
        [(ready, parts[i][1], parts[i][2]) for i, ready in enumerate(items)],
        loss=case == "loss",
    )
    observer = GuardianLedger(path, clock, db.trust)
    original = tuple(observer.guardian_state(item.request.session) for item in items)
    if case == "missing":
        evidence = evidence[:1]
    elif case in {"timestamp", "bad_feed"}:
        event, registry, reconciliation, obs = evidence[0]
        changes = (
            {"as_of": clock.at - timedelta(seconds=1)}
            if case == "timestamp"
            else {"authority": "untrusted-reconciliation"}
        )
        evidence = ((event, registry, reconciliation.model_copy(update=changes), obs), evidence[1])

    observe = db._observe_guardian
    seen = []

    def inspect(conn, item):
        seen.append(item.session.account)
        assert tuple(observer.guardian_state(r.request.session) for r in items) == original
        if case == "interrupt" and len(seen) == 2:
            raise sqlite3.OperationalError("synthetic interruption before commit")
        return observe(conn, item)

    monkeypatch.setattr(db, "_observe_guardian", inspect)
    if case == "lost_ack":
        from trishul.risk_authority import ledger as ledger_storage

        commit = ledger_storage._commit

        def lose_ack(connection):
            commit(connection)
            raise sqlite3.OperationalError("synthetic lost publication acknowledgement")

        with monkeypatch.context() as patch:
            patch.setattr(ledger_storage, "_commit", lose_ack)
            result = db.publish_complete_portfolio(evidence)
    else:
        result = db.publish_complete_portfolio(evidence)
    reopened = GuardianLedger(path, clock, db.trust)
    if case in {"missing", "timestamp", "interrupt"}:
        assert result.status == ("unknown" if case == "interrupt" else "denied")
        assert tuple(reopened.guardian_state(r.request.session) for r in items) == original
        if case == "missing":
            # Separately arriving evidence follows the existing immediate path.
            assert reopened.observe_exposure(evidence[0][1]).status == "committed"
            assert reopened.reserve_policy(requests[0]).reason == "guardian_exposure_unavailable"
        else:
            assert reopened.reserve_policy(requests[0]).status == "committed"
        return
    if case == "bad_feed":
        assert result.reason == "unverified_exposure_source"
        assert reopened.reserve_policy(requests[0]).status != "committed"
        assert reopened.reserve_policy(requests[1]).status != "committed"
        return
    assert result.status == ("unknown" if case == "lost_ack" else "committed")
    assert len(seen) == 2
    assert reopened.reserve_policy(requests[0]).reason == (
        "guardian_breach" if case == "loss" else "guardian_evidence_changed"
    )
    assert tuple(reopened.balances(r.request.session.account)[0].total for r in items) == (0, 0)
    assert reopened.publish_complete_portfolio(evidence).status == "replayed"
    if case == "complete":
        fresh = []
        for ready, (_, registry, reconciliation, _) in zip(items, evidence, strict=True):
            ready.checkpoint = reopened.checkpoint(ready.enrollment.scope)
            fresh.append(FIXTURE["admission"](ready, (registry, reconciliation)))
        assert all(reopened.reserve_policy(request).status == "committed" for request in fresh)
        replay = reopened.reserve_policy(fresh[0])
        assert replay.status == "replayed" and replay.intent is None
        reopened = GuardianLedger(path, clock, db.trust)
        account_a, portfolio = reopened.balances(items[0].request.session.account)
        account_b, recovered = reopened.balances(items[1].request.session.account)
        assert portfolio == recovered and portfolio.total == account_a.total + account_b.total
