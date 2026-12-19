"""Original offline integration fixtures and regression coverage."""

import runpy
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from trishul.account_management import allocate_policy
from trishul.contracts.firm import FirmObservation
from trishul.contracts.policy_integration import (
    Enrollment,
    EquityEvent,
    EvidenceFrame,
    ExposureFeed,
    ExposureMember,
    HoldReset,
    IntegrationTrust,
    PolicyAdmission,
    ProtectiveRequest,
    StrategyProfile,
)
from trishul.contracts.rule_evidence import (
    AccountBinding,
    ActorScope,
    Cohort,
    Interval,
    ProductScope,
    ResetClock,
    ReviewApproval,
    record_digest,
)
from trishul.contracts.rule_policy import (
    BaselinePolicy,
    EquityPoint,
    EvaluationInput,
    Money,
    PermissionCheck,
    PolicyScope,
)
from trishul.contracts.ruleswatcher import AffectedBinding, Destination, Scope, Source, WatchReview
from trishul.contracts.types import utc_datetime
from trishul.firm_intelligence import evaluate as legacy_replay
from trishul.risk_authority.checkpoints import Projection, advance, boundary_token, legacy_result
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.ledger import CandidateLedger
from trishul.risk_authority.policy_ledger import PolicyLedger
from trishul.rule_evidence.evaluate import evaluate
from trishul.rule_evidence.policies import ResolvedPolicy
from trishul.ruleswatcher.store import review_payload

_HERE = Path(__file__).resolve().parent
_PHASE6 = runpy.run_path(str(_HERE / "test_multi_account.py"))
_PHASE65C = runpy.run_path(str(_HERE / "test_rule_policy.py"))
END, NOW, OPEN = (_PHASE6[name] for name in ("END", "NOW", "OPEN"))
TestClock, bound, fixture, new_claim, profile_for = (
    _PHASE6[name] for name in ("TestClock", "bound", "fixture", "new_claim", "profile_for")
)
draft, drawdown, entry, manifest, provenance, request, review = (
    _PHASE65C[name]
    for name in ("draft", "drawdown", "entry", "manifest", "provenance", "request", "review")
)

V = {"schema_version": 1}
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
ARCHIVE_SCOPE = "a" * 64


def policy_scope(request_):
    legacy = request_.binding
    scope = legacy.scope
    return PolicyScope(
        **V,
        binding=AccountBinding(
            **V,
            account=legacy.account,
            purchased_at=OPEN - DAY,
            scope=ProductScope(
                **V,
                firm=scope.firm_id,
                program=scope.program_id,
                stage=scope.phase_id,
                tier="fixture-tier",
                nominal_size=request_.snapshot.balance,
                vendor="fixture-vendor",
                region="fixture-region",
                currency=legacy.currency,
                addons=(),
            ),
        ),
        cohort=Cohort(
            **V,
            cohort_id="fixture-cohort",
            purchased=Interval(**V, start=OPEN - 2 * DAY, end=OPEN),
        ),
    )


def signed(obj, scope_digest, key, at=NOW, reviewer="fixture-reviewer"):
    return ReviewApproval(
        **V,
        kind="review_approval",
        approval_id=key,
        reviewer=reviewer,
        request_digest=record_digest(obj),
        scope_digest=scope_digest,
        issued_at=at,
        expires_at=at + HOUR,
        provenance="synthetic_fixture",
    )


@dataclass
class FixtureEvidence:
    request: object
    scope: object
    coverage: object
    authority: object
    capture: object
    rules: tuple
    mode: str


def prepare(
    account="account-a",
    *,
    currency="USD",
    ceiling="200",
    mode="manual",
    extra=(),
    symbol="EURUSD",
    initial_balance="10000",
):
    raw = fixture(account, currency=currency)
    raw = raw.model_copy(
        update={
            "snapshot": raw.snapshot.model_copy(
                update={
                    "balance": Decimal(initial_balance),
                    "equity": Decimal(initial_balance),
                }
            )
        }
    )
    valuation = raw.sizing.instrument.model_copy(
        update={
            "canonical_symbol": symbol,
            "display_pip": Decimal("0.10") if symbol == "XAUUSD" else None,
        }
    )
    raw = raw.model_copy(
        update={
            "sizing": raw.sizing.model_copy(update={"instrument": valuation}),
            "approval": raw.approval.model_copy(
                update={"instrument_digest": record_digest(valuation)}
            ),
        }
    )
    scope = policy_scope(raw)
    rule = entry(drawdown(limit=Money(**V, unit="cash", currency=currency, amount=ceiling)))
    evidence = manifest(scope, rule, *extra)
    auth, capture, links = provenance(
        scope,
        (rule, *extra),
        "account_agreement" if mode == "manual" else "official_baseline",
    )
    auth = auth.model_copy(update={"authority_id": f"authority-{account}"})
    capture = capture.model_copy(update={"authority_digest": record_digest(auth)})
    links = tuple(
        r.model_copy(
            update={
                "evidence": r.evidence.model_copy(
                    update={
                        "capture_digest": record_digest(capture),
                    }
                )
            }
        )
        for r in links
    )
    return FixtureEvidence(raw, scope, evidence, auth, capture, links, mode)


def open_ledger(path, fixtures, clock=None):
    clock = clock or TestClock()
    scopes = tuple([ARCHIVE_SCOPE, *(record_digest(f.scope) for f in fixtures)])
    actors = (
        ActorScope(
            **V, actor="owner-proposer", role="proposer", scopes=scopes, synthetic_only=True
        ),
        ActorScope(
            **V, actor="fixture-reviewer", role="reviewer", scopes=scopes, synthetic_only=True
        ),
    )
    trust = IntegrationTrust(
        **V,
        actors=actors,
        manifests=tuple(record_digest(f.coverage) for f in fixtures),
        authorities=tuple(record_digest(f.authority) for f in fixtures),
        registry_actor="registry-feed",
        reconciliation_actor="reconciliation-feed",
        checkpoint_actor="checkpoint-feed",
        archive_scope=ARCHIVE_SCOPE,
    )
    db = PolicyLedger(path, clock, trust, busy_ms=200)
    db.initialize()
    assert db.enable_account_management().status in {"committed", "replayed"}
    assert db.enable_policy_integration().status in {"committed", "replayed"}
    return db, clock


def equity(
    scope,
    session,
    sequence,
    at,
    *,
    gross="10000",
    floating="0",
    fees="0",
    cash="0",
    prior=None,
    boundary=False,
):
    obs = EquityPoint(
        **V,
        sequence=sequence,
        scope=scope,
        currency=scope.binding.scope.currency,
        event_at=at,
        received_at=at,
        gross_balance=gross,
        floating_pnl=floating,
        fees=fees,
        cash_flow=cash,
    )
    fake = EquityEvent(
        **V,
        feed="checkpoint-feed",
        session=session,
        event_id=f"fixture-event-{sequence}",
        observation=obs,
        predecessor=record_digest(prior) if prior else None,
        boundary_at=at if boundary else None,
        boundary_id="0" * 64 if boundary else None,
    )
    return fake.model_copy(update={"boundary_id": boundary_token(fake)}) if boundary else fake


def observations(db, ready, *, members=(), seq=1, checkpoint_time=None, market_time=None):
    p = ready.request
    scope = ready.enrollment.scope
    # Market event time for exposure as_of. Priority:
    # 1. Explicit market_time (for new market events without persisted checkpoint)
    # 2. Explicit checkpoint_time (from maintain/reconcile_fixture with new checkpoint)
    # 3. Snapshot observed_at (current receipt time, used when checkpoint not advanced)
    # 4. Checkpoint's latest observation event time (coherent with persisted checkpoint)
    if market_time is not None:
        as_of_time = market_time
    elif checkpoint_time is not None:
        as_of_time = checkpoint_time
    elif (
        ready.checkpoint is not None
        and ready.checkpoint.latest.observation.event_at >= p.snapshot.observed_at
    ):
        as_of_time = ready.checkpoint.latest.observation.event_at
    else:
        as_of_time = p.snapshot.observed_at
    result = []
    for name in ("registry", "reconciliation"):
        spread = ExposureFeed(
            **V,
            feed=name,
            authority=f"{name}-feed",
            scope=scope,
            session=p.session,
            venue=ready.enrollment.venue,
            currency=scope.binding.scope.currency,
            units=ready.enrollment.units,
            sequence=seq,
            as_of=as_of_time,
            received_at=ready.clock.at,
            expires_at=ready.clock.at + HOUR,
            members=members,
            complete=True,
        )
        assert db.observe_exposure(spread).status in {"committed", "replayed"}
        result.append(spread)
    return tuple(result)


@dataclass
class Ready:
    request: object
    enrollment: Enrollment
    checkpoint: object
    frame: EvidenceFrame
    profiles: tuple
    clock: object
    enrollment_approval: ReviewApproval


def news_rule():
    from trishul.contracts.rule_evidence import EventWindow
    from trishul.contracts.rule_policy import NewsCheck

    check = NewsCheck(
        **V,
        type="news",
        calendar="fixture-calendar",
        target="fixture-instrument",
        window=EventWindow(
            **V,
            type="event_window",
            event="news_release",
            before_seconds=60,
            after_seconds=60,
            start_included=True,
            end_included=False,
            applies_to=("entry",),
        ),
    )
    return entry(check, rule_id="news", family="news", rule_type="news")


def news_calendar(scope, at, *, cutoff):
    from trishul.contracts.rule_policy import NewsEvidence

    return NewsEvidence(
        **V,
        scope=scope,
        calendar="fixture-calendar",
        target="fixture-instrument",
        event="news_release",
        action="entry",
        event_times=(cutoff + timedelta(seconds=60),),
        coverage=Interval(**V, start=at - timedelta(hours=1), end=at + timedelta(hours=1)),
        received_at=at,
        fresh_until=at + timedelta(hours=1),
        complete=True,
        calendar_digest="a" * 64,
    )


def install(
    db,
    clock,
    kit,
    *,
    portfolio=None,
    shared_cap="10000",
    behaviors=(),
    desired_profiles=("1",),
    unit="lots",
    watcher_sources=(),
    hybrid_limit="5",
    news=(),
):
    raw = kit.request
    key = raw.session.account.account_id
    scope_digest = record_digest(kit.scope)
    profile = profile_for(raw, portfolio=portfolio or f"portfolio-{key}", shared_cap=shared_cap)
    assert db.register_profile(profile).status == "committed"
    lease = db.claim_lease(new_claim(raw)).lease
    assert lease is not None
    req = bound(raw, lease).model_copy(update={"observations": ()})
    enrollment = Enrollment(
        **V,
        scope=kit.scope,
        registry_profile_digest=record_digest(profile),
        venue="fixture-venue",
        units=unit,
        legacy_rule=raw.rule,
        legacy_binding=raw.binding,
        watcher_sources=watcher_sources,
        effective=Interval(**V, start=OPEN, end=None),
        equity_age_seconds=1800,
        predecessor=None,
    )
    enroll_approval = signed(enrollment, scope_digest, f"enroll-{key}")
    assert db.enroll(enrollment, enroll_approval, "owner-proposer").status == "committed"
    assert db.policies.save_manifest(kit.coverage).status == "committed"
    assert db.policies.register_authority(kit.authority).status == "committed"
    assert db.policies.retain_excerpt(kit.capture).status == "committed"
    internal = (
        (
            entry(
                drawdown(
                    limit=Money(
                        **V, unit="cash", currency=raw.binding.currency, amount=hybrid_limit
                    )
                ),
                provenance="internal_limit",
            ),
        )
        if kit.mode == "hybrid"
        else ()
    )
    baseline_digest = None
    if kit.mode != "manual":
        baseline = BaselinePolicy(
            **V,
            baseline_id=f"baseline-{key}",
            scope=kit.scope,
            manifest_digest=record_digest(kit.coverage),
            interval=Interval(**V, start=NOW, end=None),
            proposer="owner-proposer",
            entries=kit.rules,
        )
        assert db.policies.save_baseline(baseline).status == "committed"
        publish_baseline = request(
            kit.scope,
            action="approve_baseline",
            baseline=baseline,
            key=f"approve-baseline-{key}",
        )
        assert db.policies.change(publish_baseline, review(publish_baseline)).status == "committed"
        baseline_digest = record_digest(baseline)
    proposed = draft(
        kit.coverage,
        kit.rules if kit.mode == "manual" else internal,
        mode=kit.mode,
        baseline_digest=baseline_digest,
        key=f"manual-draft-{key}",
    )
    assert db.policies.save_draft(proposed).status == "committed"
    publish = request(kit.scope, proposed=proposed, key=f"publish-{key}")
    assert db.policies.change(publish, review(publish)).status == "committed"
    first = equity(kit.scope, lease.session, 1, OPEN, gross=raw.snapshot.balance, boundary=True)
    second = equity(kit.scope, lease.session, 2, NOW, gross=raw.snapshot.balance, prior=first)
    assert db.append_equity(first).reason == "checkpoint_updated"
    assert db.append_equity(second).reason == "checkpoint_updated"
    checkpoint = db.checkpoint(kit.scope)
    assert checkpoint is not None
    frame = EvidenceFrame(
        **V,
        facts=EvaluationInput(
            **V,
            scope=kit.scope,
            observed_at=NOW,
            known_at=NOW,
            opened_at=OPEN,
            max_equity_age_seconds=1800,
            equity=(),
            measurements=(),
            exposures=(),
            behaviors=behaviors,
            cycles=(),
            news=news,
        ),
        instrument_digest=record_digest(req.sizing.instrument),
        session=req.session,
        expires_at=END,
    )
    assert (
        db.register_frame(
            frame, signed(frame, scope_digest, f"frame-{key}"), "owner-proposer"
        ).status
        == "committed"
    )
    profiles = []
    for i, qty in enumerate(desired_profiles):
        sized = StrategyProfile(
            **V,
            scope=kit.scope,
            strategy=req.signal.strategy,
            venue="fixture-venue",
            instrument_digest=record_digest(req.sizing.instrument),
            config_digest=record_digest(req.sizing),
            group="fixture-idea",
            currency=kit.scope.binding.scope.currency,
            units=unit,
            quantity=qty,
            stress_drawdown_cash="0.5",
            historical_drawdowns_cash=("0.25",),
            confidence="0.95",
            per_order_loss_bound=req.risk_ceiling,
            margin_required="5",
            fee_per_unit_bound=req.sizing.round_trip_fee_per_lot,
            slippage_bound="0",
            valid=Interval(**V, start=NOW, end=END),
            provenance="synthetic_validated_fixture",
        )
        assert (
            db.register_strategy(
                sized, signed(sized, scope_digest, f"strategy-{key}-{i}"), "owner-proposer"
            ).status
            == "committed"
        )
        profiles.append(sized)
    return Ready(req, enrollment, checkpoint, frame, tuple(profiles), clock, enroll_approval)


def admission(ready, reports, desired="1"):
    return PolicyAdmission(
        **V,
        request=ready.request,
        enrollment=record_digest(ready.enrollment),
        policy=ready.checkpoint.policy_digest,
        checkpoint=record_digest(ready.checkpoint),
        registry=record_digest(reports[0]),
        reconciliation=record_digest(reports[1]),
        frame=record_digest(ready.frame),
        profiles=tuple(map(record_digest, ready.profiles)),
        desired_quantity=desired,
        group="fixture-idea",
    )


@pytest.mark.parametrize(
    ("mode", "symbol", "currency"),
    [
        ("manual", "EURUSD", "USD"),
        ("automatic", "USDJPY", "JPY"),
        ("hybrid", "XAUUSD", "USD"),
    ],
)
def test_offline_precedence_and_atomic_reservation(tmp_path, mode, symbol, currency):
    kit = prepare(mode=mode, symbol=symbol, currency=currency)
    path = tmp_path / "integrated.sqlite"
    db, clock = open_ledger(path, (kit,))
    ready = install(db, clock, kit)
    reports = observations(db, ready)
    candidate = admission(ready, reports)
    assert db.reserve_managed(candidate.request).reason == "policy_admission_required"
    stripped = CandidateLedger(path, clock)
    assert stripped.reserve_policy(candidate).reason == "integrated_authority_unavailable"
    preview = db.compatibility(candidate)
    result = allocate_policy(candidate.request.signal, (candidate,), db)[0]
    if mode == "hybrid":
        assert preview.outcome == "reject"
        assert result.status == "denied"
        assert db.proof(kit.scope, candidate.request.intent_id) is None
    else:
        assert preview.outcome == "accept"
        assert result.status == "committed"
        proof = db.proof(kit.scope, candidate.request.intent_id)
        assert proof is not None and proof.checkpoint == candidate.checkpoint
        assert proof.policy_approval == ready.checkpoint.policy_approval_digest
        assert not proof.authorizes_dispatch
        repeated = db.reserve_policy(candidate)
        assert repeated.status == "replayed" and repeated.intent is None
        stale = candidate.model_copy(update={"checkpoint": "f" * 64})
        assert db.reserve_policy(stale).reason == "policy_admission_payload_changed"


def test_verified_discrete_resize_and_futures_quantities(tmp_path):
    kit = prepare()
    db, clock = open_ledger(tmp_path / "resize.sqlite", (kit,))
    ready = install(db, clock, kit, desired_profiles=("1", "2"), unit="contracts")
    candidate = admission(ready, observations(db, ready), desired="2")
    preview = db.compatibility(candidate)
    assert preview.outcome == "resize" and preview.quantity == Decimal(1)
    assert preview.selected_profile == record_digest(ready.profiles[0])
    assert preview.current_headroom >= preview.per_order_stop_risk
    with pytest.raises(ValueError, match="exact currency and quantity"):
        StrategyProfile.model_validate(
            ready.profiles[0].model_copy(update={"quantity": Decimal("0.5")})
        )
    missing = candidate.model_copy(update={"profiles": ("a" * 64,)})
    assert db.compatibility(missing).outcome == "unknown"


def test_prohibited_behavior_cannot_be_resized(tmp_path):
    rule = entry(
        PermissionCheck(
            **V, type="permission", behavior="automation", target="fixture-robot", allowed=False
        ),
        family="automation",
        rule_type="automation",
        rule_id="automation",
    )
    kit = prepare(extra=(rule,))
    from trishul.contracts.rule_policy import BehaviorFact

    evidence = BehaviorFact(
        **V,
        scope=kit.scope,
        behavior="automation",
        target="fixture-robot",
        occurs=True,
        observed_at=NOW,
        received_at=NOW,
        fresh_until=END,
        evidence_digest="a" * 64,
    )
    db, clock = open_ledger(tmp_path / "prohibited.sqlite", (kit,))
    ready = install(db, clock, kit, behaviors=(evidence,), desired_profiles=("1", "2"))
    candidate = admission(ready, observations(db, ready), desired="2")
    assert db.compatibility(candidate).reason == "strategy_behavior_prohibited"
    assert db.reserve_policy(candidate).status == "denied"


def test_checkpoint_parity_and_latch_recovery_across_restart(tmp_path):
    kit = prepare(ceiling="35")
    path = tmp_path / "checkpoint.sqlite"
    db, clock = open_ledger(path, (kit,))
    ready = install(db, clock, kit)
    phase4 = legacy_replay(kit.request.rule, kit.request.binding, kit.request.observations, NOW)
    assert legacy_result(ready.checkpoint).status == phase4.status
    assert legacy_result(ready.checkpoint).overall == phase4.overall
    low_at = NOW + timedelta(seconds=1)
    clock.at = low_at
    low = equity(
        kit.scope, ready.request.session, 3, low_at, gross="9940", prior=ready.checkpoint.latest
    )
    assert db.append_equity(low).status == "committed"
    assert db.checkpoint(kit.scope).latched
    clock.at = low_at + timedelta(seconds=1)
    recovered = equity(kit.scope, ready.request.session, 4, clock.at, prior=low)
    assert db.append_equity(recovered).status == "committed"
    restarted, _ = open_ledger(path, (kit,), clock)
    cp = restarted.checkpoint(kit.scope)
    assert cp.latched and restarted.hold(kit.scope)[1] == "drawdown_latched"
    assert restarted.append_equity(recovered).status == "replayed"
    corrected = ready.request.snapshot.model_copy(update={"observed_at": clock.at})
    ready.request = ready.request.model_copy(update={"snapshot": corrected})
    observations(restarted, ready)
    reset = HoldReset(
        **V,
        enrollment_digest=record_digest(ready.enrollment),
        checkpoint_digest=record_digest(cp),
        previous_hold_digest=restarted.hold(kit.scope)[0],
        reason="fixture-reconciled",
    )
    assert (
        restarted.review_reset(
            kit.scope,
            reset,
            signed(reset, record_digest(kit.scope), "reset-explicit", clock.at),
            "owner-proposer",
        ).status
        == "committed"
    )
    assert not restarted.checkpoint(kit.scope).latched


def test_protective_reduce_is_independent_of_persistent_hold(tmp_path):
    kit = prepare()
    db, clock = open_ledger(tmp_path / "protective.sqlite", (kit,))
    ready = install(db, clock, kit)
    position = ExposureMember(
        **V,
        obligation="independent-position",
        kind="position",
        group="fixture-idea",
        instrument_id=ready.request.signal.instrument_id,
        side="long",
        quantity="2",
        risk="15",
    )
    reports = observations(db, ready, members=(position,))
    conflicting = ready.checkpoint.latest.model_copy(update={"event_id": "changed-content"})
    assert db.append_equity(conflicting).status == "conflict"
    assert db.reserve_policy(admission(ready, reports)).reason == "new_risk_hold"
    protect = ProtectiveRequest(
        **V,
        session=ready.request.session,
        enrollment_digest=record_digest(ready.enrollment),
        registry_digest=record_digest(reports[0]),
        reconciliation_digest=record_digest(reports[1]),
        obligation=position.obligation,
        action="reduce",
        reduce_by="1",
        request_id="reduce-position",
    )
    review_scope = record_digest(kit.scope)
    too_far = protect.model_copy(update={"reduce_by": Decimal("3")})
    assert (
        db.protective(too_far, signed(too_far, review_scope, "bad-reduce"), "owner-proposer").status
        == "denied"
    )
    assert (
        db.protective(
            protect, signed(protect, review_scope, "allowed-reduce"), "owner-proposer"
        ).status
        == "committed"
    )
    assert db.hold(kit.scope)[1] == "conflicting_equity_event"


def test_disagreeing_exposure_and_cross_account_are_held(tmp_path):
    first, second = prepare("first"), prepare("second")
    db, clock = open_ledger(tmp_path / "exposure.sqlite", (first, second))
    a = install(db, clock, first)
    b = install(db, clock, second)
    a_reports = observations(db, a)
    b_reports = observations(db, b)
    foreign = admission(a, b_reports)
    assert db.reserve_policy(foreign).status == "denied"
    conflict = a_reports[1].model_copy(update={"sequence": 2})
    assert db.observe_exposure(conflict).status == "committed"
    pending = db.reserve_policy(admission(a, a_reports))
    assert (pending.status, pending.reason) == ("busy", "reconciliation_pending")
    assert db.hold(first.scope) is None
    different = a_reports[0].model_copy(update={"sequence": 2, "complete": False})
    assert db.observe_exposure(different).status == "committed"
    assert db.reserve_policy(admission(a, a_reports)).reason == "new_risk_hold"
    assert db.hold(first.scope)[1] == "exposure_unreconciled"
    assert db.hold(second.scope) is None
    assert db.reserve_policy(admission(b, b_reports)).status == "committed"


def test_atomic_proof_write_failure_preserves_budget_and_reservation(tmp_path):
    kit = prepare()
    path = tmp_path / "atomic.sqlite"
    db, clock = open_ledger(path, (kit,))
    ready = install(db, clock, kit)
    candidate = admission(ready, observations(db, ready))
    with closing(sqlite3.connect(path, autocommit=True)) as conn:
        conn.execute("""CREATE TRIGGER reject_proof BEFORE INSERT ON policy_admission_proofs
                      BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        assert db.reserve_policy(candidate).status == "unknown"
        assert db.reconcile(candidate.request).status == "absent"
        assert db.balances(candidate.request.session.account)[0].total == 0
        conn.execute("DROP TRIGGER reject_proof")
    assert db.reserve_policy(candidate).status == "committed"


def test_archived_rejections_verified_restore_and_no_replay(tmp_path):
    kit = prepare()
    db, clock = open_ledger(tmp_path / "archive.sqlite", (kit,))
    assert db.policies._rejected("invalid_policy_review", "f" * 64).status == "denied"
    export = db.preview_rejection_archive()
    assert export.redacted and export.entries[0].fingerprint == "f" * 64
    malformed = export.model_copy(update={"predecessor": "e" * 64})
    assert (
        db.archive_rejections(
            malformed,
            signed(malformed, ARCHIVE_SCOPE, "bad-export"),
            "owner-proposer",
        ).status
        == "conflict"
    )
    assert (
        db.archive_rejections(
            export,
            signed(export, ARCHIVE_SCOPE, "export"),
            "owner-proposer",
        ).status
        == "committed"
    )
    assert db.policies.rejection_history() == ()
    assert db.rejection_archive(record_digest(export)) == export
    restored, _ = open_ledger(tmp_path / "restored.sqlite", (kit,), clock)
    consent = signed(export, ARCHIVE_SCOPE, "restore-existing")
    assert (
        restored.restore_rejection_archive(export, consent, "owner-proposer").status == "committed"
    )
    assert restored.restore_rejection_archive(export, consent, "owner-proposer").status == "denied"
    restored.policies._rejected("invalid_policy_review", "f" * 64)
    assert restored.policies.rejection_history() == ()


def test_atomic_policy_revocation_race_and_scope(tmp_path):
    kit = prepare()
    db, clock = open_ledger(tmp_path / "revoke-race.sqlite", (kit,))
    ready = install(db, clock, kit)
    candidate = admission(ready, observations(db, ready))
    revoke = request(
        kit.scope,
        action="revoke",
        predecessor=ready.checkpoint.policy_digest,
        key="fixture-revoke",
    )
    with ThreadPoolExecutor(max_workers=2) as workers:
        policy_job = workers.submit(db.policies.change, revoke, review(revoke))
        reservation = workers.submit(db.reserve_policy, candidate)
        assert policy_job.result().status == "committed"
        result = reservation.result()
    assert result.status in {"denied", "committed"}
    if result.status == "committed":
        assert db.proof(kit.scope, candidate.request.intent_id).policy == candidate.policy
    assert db.hold(kit.scope)[1] == "reviewed_policy_transition"
    signal = candidate.request.signal.model_copy(update={"signal_id": "after-revoke"})
    later = candidate.model_copy(
        update={
            "request": candidate.request.model_copy(
                update={
                    "signal": signal,
                    "intent_id": allocation_intent_id(signal, candidate.request.session.account),
                }
            )
        }
    )
    assert db.reserve_policy(later).reason == "new_risk_hold"


def test_policy_revision_rebuild_requires_verified_contiguous_history(tmp_path):
    kit = prepare()
    db, clock = open_ledger(tmp_path / "rebuild.sqlite", (kit,))
    ready = install(db, clock, kit)
    successor = draft(kit.coverage, kit.rules, key="later-draft", start=NOW + timedelta(seconds=5))
    assert db.policies.save_draft(successor).status == "committed"
    replace = request(
        kit.scope,
        action="replace",
        proposed=successor,
        predecessor=ready.checkpoint.policy_digest,
        at=successor.interval.start,
        key="later-policy",
    )
    assert db.policies.change(replace, review(replace)).status == "committed"
    assert db.hold(kit.scope)[1] == "reviewed_policy_transition"
    clock.at = successor.interval.start
    event = equity(kit.scope, ready.request.session, 3, clock.at, prior=ready.checkpoint.latest)
    assert db.append_equity(event).reason == "checkpoint_rebuild_required"
    proposal = db.preview_checkpoint_rebuild(kit.scope)
    assert proposal is not None and proposal.policy_digest != ready.checkpoint.policy_digest
    proof = signed(proposal, record_digest(kit.scope), "rebuild-after-change", clock.at)
    assert db.rebuild_checkpoint(kit.scope, proof, "owner-proposer").status == "committed"
    assert db.checkpoint(kit.scope) == proposal
    assert db.hold(kit.scope)[1] == "checkpoint_reconciled_requires_reset"
    forged = equity(kit.scope, ready.request.session, 5, clock.at, prior=event)
    assert db.append_equity(forged).status == "denied"
    assert db.checkpoint(kit.scope) == proposal


@pytest.mark.parametrize("tracking", ["static", "intraday", "end_of_day"])
@pytest.mark.parametrize("timezone", ["UTC", "America/New_York"])
def test_checkpoint_oracle_match_at_boundary_and_dst(tracking, timezone):
    kit = prepare()
    at = utc_datetime("2026-11-01T04:00:00Z")
    boundary = utc_datetime(
        "2026-11-02T00:00:00Z" if timezone == "UTC" else "2026-11-01T06:30:00Z",
    )
    limit = kit.request.rule.overall.model_copy(
        update={
            "high_water": {
                "static": "static",
                "intraday": "intraday_trailing",
                "end_of_day": "end_of_day_trailing",
            }[tracking],
        }
    )
    native = kit.request.rule.model_copy(
        update={
            "overall": limit,
            "effective_from": at,
            "effective_until": None,
            "reset": kit.request.rule.reset.model_copy(
                update={
                    "zone": timezone,
                    "hour": 0 if timezone == "UTC" else 1,
                    "minute": 0 if timezone == "UTC" else 30,
                    "fold": "reject" if timezone == "UTC" else "second",
                }
            ),
        }
    )
    old_binding = kit.request.binding.model_copy(
        update={"opened_at": at, "rule_digest": record_digest(native)}
    )
    enrollment = Enrollment(
        **V,
        scope=kit.scope,
        registry_profile_digest="e" * 64,
        venue="fixture",
        units="lots",
        legacy_rule=native,
        legacy_binding=old_binding,
        watcher_sources=(),
        effective=Interval(**V, start=at, end=None),
        equity_age_seconds=1800,
        predecessor=None,
    )
    effective = Interval(**V, start=at, end=None)
    clock = ResetClock(
        **V,
        zone=timezone,
        cutoff_minute=0 if timezone == "UTC" else 90,
        basis="fixed_utc" if timezone == "UTC" else "iana_wall",
        tzdata_revision=None if timezone == "UTC" else native.reset.tzdata_version,
        fold="reject" if timezone == "UTC" else "second",
        gap="reject",
    )
    c_rule = entry(drawdown(tracking=tracking, reset=clock if tracking == "end_of_day" else None))
    c_manifest = manifest(kit.scope, c_rule).model_copy(update={"effective": effective})
    frozen = ResolvedPolicy("resolved", c_manifest, (c_rule,), (), "a" * 64, at)
    project = Projection(frozen, "b" * 64, enrollment, effective)
    first = equity(kit.scope, kit.request.session, 1, at, boundary=True)
    second = equity(
        kit.scope,
        kit.request.session,
        2,
        boundary - timedelta(minutes=1),
        gross="10075",
        cash="25",
        fees="5",
        prior=first,
    )
    third = equity(
        kit.scope,
        kit.request.session,
        3,
        boundary,
        gross="10020",
        cash="25",
        fees="6",
        prior=second,
        boundary=True,
    )
    state = advance(project, first, None)
    state = advance(project, second, state)
    if tracking == "end_of_day":
        wrong = third.model_copy(update={"boundary_at": None, "boundary_id": None})
        with pytest.raises(ValueError, match="verified contiguous reset"):
            advance(project, wrong, state)
    checkpoint = advance(project, third, state)
    legacy = tuple(
        FirmObservation(
            **V,
            binding=old_binding,
            sequence=e.observation.sequence,
            event_at=e.observation.event_at,
            received_at=e.observation.received_at,
            gross_balance=e.observation.gross_balance,
            floating_pnl=e.observation.floating_pnl,
            cumulative_cash_flow=e.observation.cash_flow,
            cumulative_fees=e.observation.fees,
        )
        for e in (first, second, third)
    )
    oracle = legacy_replay(native, old_binding, legacy, boundary)
    assert legacy_result(checkpoint).overall == oracle.overall
    assert legacy_result(checkpoint).status == oracle.status
    data = EvaluationInput(
        **V,
        scope=kit.scope,
        observed_at=boundary,
        known_at=boundary,
        opened_at=at,
        max_equity_age_seconds=1800,
        equity=tuple(e.observation for e in (first, second, third)),
        exposures=(),
        measurements=(),
        behaviors=(),
        cycles=(),
        news=(),
    )
    assert (evaluate(frozen, data).assessments[0].outcome == "breach") == (
        checkpoint.policies[0].breached_at is not None
    )


def test_authoritative_watcher_peek_ignores_caller_fabricated_accounts(tmp_path):
    kit = prepare(mode="automatic")
    db, clock = open_ledger(tmp_path / "watch-hold.sqlite", (kit,))
    db.watcher.enable_watcher()
    scope_digest = record_digest(kit.scope)
    url = "https://issuer.fixture.test/terms"
    source = Source(
        **V,
        source_id="fixture-watch",
        revision=1,
        predecessor=None,
        scope=Scope(
            **V, issuer="Fixture Firm", policy_scope=scope_digest, locale="en", rights_id="fixture"
        ),
        url=url,
        format="text",
        destinations=(
            Destination(
                **V,
                host="issuer.fixture.test",
                path="/terms",
                allow_descendants=False,
                query_keys=(),
            ),
        ),
        role="terms",
        effective=Interval(**V, start=NOW - 30 * DAY, end=None),
        rights="synthetic_bytes",
        priority="active_mandatory",
        enabled=True,
        fresh_seconds=600,
        authored_by="owner-proposer",
    )
    approve = WatchReview(
        **V,
        operation="register-authoritative-source",
        subject=record_digest(source),
        scope=scope_digest,
        proposer="owner-proposer",
        reviewer="fixture-reviewer",
        request_digest="0" * 64,
        predecessor=None,
        action="register",
        rollback_target=None,
        issued_at=NOW,
        expires_at=NOW + HOUR,
    )
    registered = db.watcher.register(
        source, approve.model_copy(update={"request_digest": review_payload(approve)})
    )
    ready = install(db, clock, kit, watcher_sources=(registered,))
    invented = AffectedBinding(
        **V, account_scope="0" * 64, policy_scope=scope_digest, mode="automatic"
    )
    actual = db.watcher.affected_bindings(source, (invented,))
    assert len(actual) == 1 and actual[0].account_scope == record_digest(kit.scope.binding.account)
    result = db.reserve_policy(admission(ready, observations(db, ready)))
    assert result.reason == "watcher_material_uncertainty"
    assert db.hold(kit.scope)[1] == "watcher_material_uncertainty"


def test_rejection_audit_capacity_fails_closed(tmp_path):
    kit = prepare()
    path = tmp_path / "full-audit.sqlite"
    db, _ = open_ledger(path, (kit,))
    with closing(sqlite3.connect(path, autocommit=False)) as conn:
        conn.executemany(
            "INSERT INTO policy_rejections(reason,at,fingerprint) VALUES(?,?,?)",
            (("invalid_policy_review", NOW.isoformat(), f"{i:064x}") for i in range(4096)),
        )
        conn.commit()
    result = db.policies._rejected("invalid_policy_review", "f" * 64)
    assert result.status == "unknown" and result.reason == "rejection_audit_unavailable"
    assert len(db.preview_rejection_archive().entries) == 4096
