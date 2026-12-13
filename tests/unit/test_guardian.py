"""End-to-end offline Guardian regressions using accepted Phase 6 fixtures."""

import runpy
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
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
from trishul.risk_authority.guardian_scheduler import GuardianScheduler
from trishul.risk_authority.ledger import CandidateLedger, LedgerResult
from trishul.risk_authority.policy_ledger import PolicyLedger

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
