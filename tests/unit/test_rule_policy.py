import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import localcontext
from hashlib import sha256
from importlib.metadata import version

import pytest

from trishul.contracts.firm import (
    DrawdownLimit,
    FirmBinding,
    FirmObservation,
    FirmRule,
    FirmScope,
    ResetSchedule,
    RuleSource,
)
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.rule_evidence import (
    AccountBinding,
    ActorScope,
    Cohort,
    EventWindow,
    Interval,
    ProductScope,
    ResetClock,
    ReviewApproval,
    record_digest,
)
from trishul.contracts.rule_policy import (
    BaselinePolicy,
    BehaviorFact,
    CaptureExcerpt,
    Clause,
    ConsistencyCheck,
    CoverageManifest,
    CycleEvidence,
    DrawdownCheck,
    EquityPoint,
    EvaluationInput,
    EvidenceLink,
    ExposureMember,
    GroupedExposure,
    Lots,
    MeasuredValue,
    MeasurementCheck,
    Money,
    NewsCheck,
    NewsEvidence,
    PermissionCheck,
    PolicyChange,
    PolicyDraft,
    PolicyRule,
    PolicyScope,
    ProfitDay,
    QualifyingDaysCheck,
    QuantityCount,
    Rate,
    Requirement,
    RetainedExcerpt,
    RuleClaim,
    SourceAuthority,
    UnsupportedCheck,
    ValidatedSize,
)
from trishul.contracts.types import canonical_bytes
from trishul.firm_intelligence import evaluate as evaluate_p4
from trishul.rule_evidence.evaluate import evaluate, evaluate_at
from trishul.rule_evidence.policies import PolicyStore, ResolvedPolicy
from trishul.rule_evidence.store import EvidenceStore

V = {"schema_version": 1}
NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


class Clock:
    at = NOW

    def now_utc(self):
        return self.at

    def monotonic_ns(self):
        return 0


def scope(account="fixture-a"):
    binding = AccountBinding(
        **V,
        account=AccountIdentity(
            **V,
            environment="offline",
            broker_id="fixture",
            server_id="fixture",
            account_id=account,
        ),
        scope=ProductScope(
            **V,
            firm="fixture-firm",
            program="fixture-program",
            stage="fixture-stage",
            tier="fixture-tier",
            nominal_size="1000",
            vendor="fixture-vendor",
            region="fixture-region",
            currency="USD",
            addons=(),
        ),
        purchased_at=NOW - DAY,
    )
    return PolicyScope(
        **V,
        binding=binding,
        cohort=Cohort(
            **V,
            cohort_id="fixture-cohort",
            purchased=interval(NOW - DAY, NOW),
        ),
    )


def interval(start=NOW, end=None):
    return Interval(**V, start=start, end=end)


def drawdown(**overrides):
    config = dict(
        type="drawdown",
        period="overall",
        tracking="static",
        basis="equity",
        anchor_basis="equity",
        limit=Money(**V, unit="cash", currency="USD", amount="50.00"),
        breach_when="ge",
        reset=None,
        fees="net",
        cash_flow="neutralize",
    )
    return DrawdownCheck(**V, **(config | overrides))


def entry(
    check=None,
    *,
    state="known",
    rule_id="drawdown",
    family="drawdown",
    rule_type="overall_drawdown",
    provenance="provider",
):
    return PolicyRule(
        **V,
        requirement=Requirement(**V, rule_id=rule_id, family=family, rule_type=rule_type),
        claim=RuleClaim(
            **V,
            state=state,
            check=check,
            provider_consequence=(
                None
                if provenance == "internal_limit"
                else "none"
                if state in {"disabled", "not_applicable"}
                else "hard_breach"
            ),
        ),
        provenance=provenance,
        evidence=None,
    )


def manifest(sc, *entries):
    return CoverageManifest(
        **V,
        manifest_id=f"coverage-{sc.binding.account.account_id}",
        scope=sc,
        effective=interval(),
        requirements=tuple(rule.requirement for rule in entries),
    )


def provenance(sc, rules, kind="account_agreement"):
    issuer = sc.binding.scope.firm if kind != "owner_attestation" else "fixture-owner"
    excerpt = RetainedExcerpt(
        **V,
        scope=sc,
        issuer=issuer,
        clauses=tuple(
            Clause(**V, locator=f"section-{i}", field=rule.requirement.rule_id, claim=rule.claim)
            for i, rule in enumerate(rules)
        ),
    )
    raw = canonical_bytes(excerpt)
    digest = sha256(raw).hexdigest()
    url = "https://fixture.invalid/terms" if kind == "official_baseline" else None
    authority = SourceAuthority(
        **V,
        authority_id=f"fixture-{kind}",
        scope=sc,
        issuer=issuer,
        kind=kind,
        destination=url,
        permitted_content=digest,
        retention="synthetic_excerpt_permitted",
        effective=interval(NOW - DAY),
    )
    capture = CaptureExcerpt(
        **V,
        authority_digest=record_digest(authority),
        destination=url,
        observed_at=NOW - HOUR,
        received_at=NOW - HOUR,
        fresh_until=NOW + 5 * DAY,
        content_sha256=digest,
        retained_ascii=raw.decode("ascii"),
    )
    linked = tuple(
        rule.model_copy(
            update={
                "evidence": EvidenceLink(
                    **V,
                    capture_digest=record_digest(capture),
                    locator=f"section-{i}",
                )
            }
        )
        for i, rule in enumerate(rules)
    )
    return authority, capture, linked


def repository(path, manifest, authorities=(), clock=None):
    actors = tuple(
        ActorScope(
            **V, actor=name, role=role, scopes=(record_digest(manifest.scope),), synthetic_only=True
        )
        for name, role in (("owner-proposer", "proposer"), ("fixture-reviewer", "reviewer"))
    )
    db = PolicyStore(
        path,
        clock or Clock(),
        actors,
        manifests=(record_digest(manifest),),
        authorities=tuple(map(record_digest, authorities)),
    )
    db.initialize()
    db.enable_policies()
    return db


def seed(db, coverage, auth, capture):
    assert db.save_manifest(coverage).status == "committed"
    assert db.register_authority(auth).status == "committed"
    assert db.retain_excerpt(capture).status == "committed"


def draft(
    coverage, entries, *, mode="manual", baseline_digest=None, start=NOW, key="draft-a", end=None
):
    return PolicyDraft(
        **V,
        draft_id=key,
        scope=coverage.scope,
        manifest_digest=record_digest(coverage),
        mode=mode,
        baseline_digest=baseline_digest,
        interval=interval(start, end),
        author="owner-proposer",
        previous_draft=None,
        entries=entries,
    )


def request(
    sc,
    *,
    action="publish",
    proposed=None,
    baseline=None,
    predecessor=None,
    target=None,
    at=NOW,
    key="change-a",
):
    return PolicyChange(
        **V,
        change_id=key,
        scope=sc,
        proposer="owner-proposer",
        action=action,
        draft_digest=record_digest(proposed) if proposed else None,
        baseline_digest=record_digest(baseline) if baseline else None,
        predecessor=predecessor,
        rollback_target=target,
        effective_at=at,
    )


def review(change, *, at=NOW, reviewer="fixture-reviewer"):
    return ReviewApproval(
        **V,
        kind="review_approval",
        approval_id=f"review-{change.change_id}",
        reviewer=reviewer,
        request_digest=record_digest(change),
        scope_digest=record_digest(change.scope),
        issued_at=at,
        expires_at=at + HOUR,
        provenance="synthetic_fixture",
    )


def change(db, req):
    return db.change(req, review(req, at=db._clock.at))


def point(sc, sequence, at, balance, *, floating="0", fees="0", cash="0", received=None):
    return EquityPoint(
        **V,
        sequence=sequence,
        scope=sc,
        currency="USD",
        event_at=at,
        received_at=received or at,
        gross_balance=balance,
        floating_pnl=floating,
        fees=fees,
        cash_flow=cash,
    )


def inputs(
    sc,
    *,
    at=NOW + HOUR,
    known=None,
    equity=(),
    measurements=(),
    exposures=(),
    behaviors=(),
    cycles=(),
    news=(),
):
    return EvaluationInput(
        **V,
        scope=sc,
        observed_at=at,
        known_at=known or at,
        opened_at=NOW,
        max_equity_age_seconds=3600,
        equity=equity,
        measurements=measurements,
        exposures=exposures,
        behaviors=behaviors,
        cycles=cycles,
        news=news,
    )


def pure(rule, data):
    c = manifest(data.scope, rule)
    return evaluate(ResolvedPolicy("resolved", c, (rule,), (), "f" * 64), data).assessments[0]


def manual_fixture(path, clock=None):
    sc = scope()
    rule = entry(drawdown(), provenance="user_attested")
    coverage = manifest(sc, rule)
    auth, capture, linked = provenance(sc, (rule,))
    db = repository(path, coverage, (auth,), clock)
    seed(db, coverage, auth, capture)
    proposed = draft(coverage, linked)
    assert db.save_draft(proposed).status == "committed"
    initial = change(db, request(sc, proposed=proposed))
    assert initial.status == "committed"
    return db, coverage, linked, initial


def test_manual_agreement_offline_and_exact_scope(tmp_path):
    path = tmp_path / "manual.sqlite"
    db, coverage, _, _ = manual_fixture(path)
    sc = coverage.scope
    data = inputs(sc, equity=(point(sc, 1, NOW, "1000"), point(sc, 2, NOW + HOUR, "975")))
    result = evaluate_at(db, data)
    assert result.assessments[0].outcome == "pass"
    assert result.assessments[0].origin == "user_attested"
    assert not result.blocks_new_risk
    assert not result.authorizes_new_risk
    other = scope("fixture-b")
    assert evaluate_at(db, inputs(other)).blocks_new_risk
    assert not evaluate_at(db, data).authorizes_new_risk
    assert evaluate_at(db, data) == result
    assert evaluate_at(db, data).protective_authority == "independent"
    assert len(db.policy_audit_history()) == 6


@pytest.mark.parametrize(
    "change_kind", ["omit", "locator", "claim", "untrusted", "unsupported", "unknown"]
)
def test_unverified_manual_draft_can_be_saved_but_not_published(tmp_path, change_kind):
    sc = scope()
    original = entry(drawdown(), provenance="user_attested")
    coverage = manifest(sc, original)
    kind = "owner_attestation" if change_kind == "untrusted" else "account_agreement"
    auth, capture, linked = provenance(sc, (original,), kind)
    db = repository(tmp_path / "draft.sqlite", coverage, (auth,))
    seed(db, coverage, auth, capture)
    rule = linked[0]
    if change_kind == "locator":
        rule = rule.model_copy(
            update={"evidence": rule.evidence.model_copy(update={"locator": "elsewhere"})}
        )
    if change_kind == "claim":
        rule = rule.model_copy(
            update={
                "claim": original.claim.model_copy(
                    update={
                        "check": drawdown(breach_when="gt"),
                    }
                )
            }
        )
    if change_kind == "unknown":
        rule = entry(state="unknown")
    if change_kind == "unsupported":
        rule = entry(
            UnsupportedCheck(
                **V,
                type="unsupported",
                capability="provider_highwater_lock",
                required_version=2,
                reason="Pending",
            ),
            state="unsupported",
        )
    proposed = draft(coverage, () if change_kind == "omit" else (rule,))
    assert db.save_draft(proposed).status == "committed"
    req = request(sc, proposed=proposed)
    assert change(db, req).reason == "mandatory_evidence_incomplete"
    assert db.historical_at(sc, effective=NOW, known=NOW).status == "absent"
    assert [(n, reason) for n, reason, _ in db.rejection_history()] == [
        (1, "mandatory_evidence_incomplete")
    ]


@pytest.mark.parametrize(
    "forgery", ["bytes", "hash", "issuer", "foreign_scope", "destination", "future"]
)
def test_retained_source_forgery_rejected(tmp_path, forgery):
    sc = scope()
    rule = entry(drawdown())
    cov = manifest(sc, rule)
    auth, capture, _ = provenance(sc, (rule,), "official_baseline")
    changes = {
        "bytes": {"retained_ascii": capture.retained_ascii + " "},
        "hash": {"content_sha256": "a" * 64},
        "issuer": {
            "retained_ascii": capture.retained_ascii.replace("fixture-firm", "other-issuer")
        },
        "foreign_scope": {
            "retained_ascii": capture.retained_ascii.replace("fixture-a", "fixture-b")
        },
        "destination": {"destination": "https://elsewhere.invalid/terms"},
        "future": {"received_at": NOW + HOUR},
    }
    db = repository(tmp_path / "source.sqlite", cov, (auth,))
    assert db.register_authority(auth).status == "committed"
    assert db.retain_excerpt(capture.model_copy(update=changes[forgery])).status == "denied"
    assert db.retain_excerpt(capture).status == "committed"


def test_absence_requires_exact_disabled_clause_and_pinned_manifest(tmp_path):
    sc = scope()
    disabled = entry(state="disabled")
    required = manifest(sc, disabled)
    auth, capture, linked = provenance(sc, (disabled,))
    db = repository(tmp_path / "disabled.sqlite", required, (auth,))
    smaller = required.model_copy(update={"manifest_id": "other-requirements"})
    assert db.save_manifest(smaller).reason == "manifest_not_pinned"
    seed(db, required, auth, capture)
    proposed = draft(required, linked)
    assert db.save_draft(proposed).status == "committed"
    assert change(db, request(sc, proposed=proposed)).status == "committed"
    assert evaluate_at(db, inputs(sc)).assessments[0].outcome == "not_applicable"


@pytest.mark.parametrize(
    ("mode", "local_amount", "local_basis", "balance", "floating", "expected"),
    [
        ("automatic", None, None, "970", "0", ("pass",)),
        ("hybrid", "20", "equity", "970", "0", ("pass", "breach")),
        ("hybrid", "80", "equity", "940", "0", ("breach", "pass")),
        ("hybrid", "20", "balance", "970", "10", ("pass", "breach")),
    ],
)
def test_modes_independently_intersect_reviewed_terms(
    tmp_path,
    mode,
    local_amount,
    local_basis,
    balance,
    floating,
    expected,
):
    sc = scope()
    rule = entry(drawdown())
    required = manifest(sc, rule)
    auth, capture, linked = provenance(sc, (rule,), "official_baseline")
    db = repository(tmp_path / "auto.sqlite", required, (auth,))
    seed(db, required, auth, capture)
    baseline = BaselinePolicy(
        **V,
        baseline_id="official-a",
        scope=sc,
        manifest_digest=record_digest(required),
        interval=interval(),
        proposer="owner-proposer",
        entries=linked,
    )
    assert db.save_baseline(baseline).status == "committed"
    internal = (
        ()
        if local_amount is None
        else (
            entry(
                drawdown(
                    limit=Money(**V, unit="cash", currency="USD", amount=local_amount),
                    basis=local_basis,
                ),
                provenance="internal_limit",
            ),
        )
    )
    proposed = draft(required, internal, mode=mode, baseline_digest=record_digest(baseline))
    assert db.save_draft(proposed).status == "committed"
    req = request(sc, proposed=proposed)
    assert change(db, req).reason == "mandatory_evidence_incomplete"
    assert (
        change(
            db, request(sc, action="approve_baseline", baseline=baseline, key="approve-rules")
        ).status
        == "committed"
    )
    assert change(db, req).status == "committed"
    if mode == "hybrid":
        with pytest.raises(ValueError, match="cannot change"):
            draft(required, linked, mode=mode, baseline_digest=record_digest(baseline))
    data = inputs(
        sc,
        equity=(
            point(sc, 1, NOW, "1000"),
            point(sc, 2, NOW + HOUR, balance, floating=floating),
        ),
    )
    assert tuple(r.outcome for r in evaluate_at(db, data).assessments) == expected


def test_replacement_bitemporal_restart_rollback_revocation_and_audit(tmp_path):
    path = tmp_path / "history.sqlite"
    clock = Clock()
    db, cov, linked, initial = manual_fixture(path, clock)
    sc = cov.scope
    later = NOW + HOUR
    clock.at = NOW + timedelta(minutes=3)
    second = draft(cov, linked, start=later, key="draft-b")
    assert db.save_draft(second).status == "committed"
    replace = request(
        sc, action="replace", proposed=second, predecessor=initial.digest, at=later, key="replace"
    )
    actual = change(db, replace)
    assert actual.status == "committed"
    assert change(db, replace).status == "replayed"
    conflict = replace.model_copy(update={"change_id": "stale-writer"})
    assert change(db, conflict).reason == "policy_predecessor_mismatch"
    db = repository(path, cov, clock=clock)
    assert db.historical_at(sc, effective=later, known=NOW).revision.change.action == "publish"
    assert db.historical_at(sc, effective=later, known=clock.at).revision.change.action == "replace"
    assert (
        db.historical_at(
            sc, effective=later - timedelta(microseconds=1), known=clock.at
        ).revision.change.action
        == "publish"
    )

    pinned, _, _ = provenance(sc, linked, "account_agreement")
    db = repository(path, cov, (pinned,), clock)
    clock.at = later + HOUR
    rollback = request(
        sc,
        action="rollback",
        target=initial.digest,
        predecessor=actual.digest,
        at=clock.at,
        key="rollback",
    )
    reverted = change(db, rollback)
    assert reverted.status == "committed"
    revoke = request(sc, action="revoke", predecessor=reverted.digest, at=clock.at, key="revoke")
    assert change(db, revoke).status == "committed"
    assert db.historical_at(sc, effective=clock.at, known=clock.at).status == "revoked"
    assert db.historical_at(sc, effective=later, known=later).revision.change.action == "replace"
    assert db.rejection_history()[0][1] == "policy_predecessor_mismatch"


@pytest.mark.parametrize("failure", ["stale", "self", "different_request", "unqualified"])
def test_rejected_review_redacts_and_survives_restart(tmp_path, failure):
    path = tmp_path / "audit.sqlite"
    db, cov, linked, initial = manual_fixture(path)
    new = draft(cov, linked, key="draft-new", start=NOW + HOUR)
    db.save_draft(new)
    req = request(
        cov.scope,
        action="replace",
        proposed=new,
        predecessor=initial.digest,
        at=NOW + HOUR,
        key="replace",
    )
    bad = review(req)
    match failure:
        case "stale":
            bad = review(req, at=NOW - HOUR)
        case "self":
            bad = review(req, reviewer="owner-proposer")
        case "different_request":
            bad = bad.model_copy(update={"request_digest": "a" * 64})
        case "unqualified":
            bad = review(req, reviewer="unqualified-reviewer")
    assert db.change(req, bad).status == "denied"
    assert db.change(req, bad).status == "denied"
    restarted = repository(path, cov)
    assert len(restarted.rejection_history()) == 1
    assert restarted.rejection_history()[0][1] == "invalid_policy_review"
    with closing(sqlite3.connect(path)) as conn:
        assert "unqualified-reviewer" not in repr(
            conn.execute("SELECT * FROM policy_rejections").fetchall()
        )


def test_audit_failure_denies_change_and_retries_after_recovery(tmp_path):
    path = tmp_path / "fault.sqlite"
    db, cov, linked, initial = manual_fixture(path)
    new = draft(cov, linked, key="draft-new", start=NOW + HOUR)
    db.save_draft(new)
    req = request(
        cov.scope,
        action="replace",
        proposed=new,
        predecessor=initial.digest,
        at=NOW + HOUR,
        key="replace",
    )
    bad = review(req, reviewer="owner-proposer")
    with closing(sqlite3.connect(path, autocommit=True)) as conn:
        conn.execute("""CREATE TRIGGER reject_audit BEFORE INSERT ON policy_rejections
                      BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        assert db.change(req, bad).reason == "rejection_audit_unavailable"
        assert (
            db.historical_at(cov.scope, effective=NOW + HOUR, known=NOW).revision.change.action
            == "publish"
        )
        conn.execute("DROP TRIGGER reject_audit")
    assert db.change(req, bad).reason == "invalid_policy_review"
    assert len(db.rejection_history()) == 1


def test_policy_extension_preserves_legacy_archive(tmp_path):
    path = tmp_path / "legacy.sqlite"
    original = EvidenceStore(path, Clock())
    original.initialize()
    sc = scope()
    cov = manifest(sc, entry(drawdown()))
    db = repository(path, cov)
    assert db.save_manifest(cov).status == "committed"
    original.initialize()
    assert original.audit_history() == ()
    with closing(sqlite3.connect(path, autocommit=True)) as conn:
        conn.execute("DROP TABLE policy_meta")
    assert db.historical_at(sc, effective=NOW, known=NOW).status == "unavailable"


@pytest.mark.parametrize(
    ("balance", "op", "outcome"),
    [("950", "ge", "breach"), ("950", "gt", "pass"), ("949.9999999999999999", "gt", "breach")],
)
def test_exact_equality_and_phase_four_parity(balance, op, outcome):
    sc = scope()
    at = NOW + HOUR
    points = (point(sc, 1, NOW, "1000"), point(sc, 2, at, balance))
    with localcontext() as ctx:
        ctx.prec = 3
        assert (
            pure(entry(drawdown(breach_when=op)), inputs(sc, at=at, equity=points)).outcome
            == outcome
        )
    firm_scope = FirmScope(
        **V, firm_id="fixture-firm", program_id="fixture-program", phase_id="fixture-stage"
    )
    rule = FirmRule(
        **V,
        scope=firm_scope,
        revision="v1",
        source=RuleSource(
            **V,
            reference="fixture",
            digest="f" * 64,
            verification="synthetic",
        ),
        effective_from=NOW,
        effective_until=None,
        currency="USD",
        daily=None,
        overall=DrawdownLimit(
            **V,
            basis="equity",
            high_water="static",
            unit="amount",
            threshold="50.00",
            equality="breach_on_equal" if op == "ge" else "breach_above",
        ),
        reset=ResetSchedule(
            **V,
            zone="UTC",
            tzdata_version=version("tzdata"),
            hour=0,
            minute=0,
            fold="reject",
            gap="reject",
        ),
        cash_flows="neutralize",
        fees="net",
        max_age_seconds=3600,
    )
    binding = FirmBinding(
        **V,
        account=sc.binding.account,
        scope=firm_scope,
        currency="USD",
        rule_digest=record_digest(rule),
        opened_at=NOW,
    )
    obs = tuple(
        FirmObservation(
            **V,
            binding=binding,
            sequence=p.sequence,
            event_at=p.event_at,
            received_at=p.received_at,
            gross_balance=p.gross_balance,
            floating_pnl=p.floating_pnl,
            cumulative_cash_flow=p.cash_flow,
            cumulative_fees=p.fees,
        )
        for p in points
    )
    result = evaluate_p4(rule, binding, obs, as_of=at)
    assert result.status == ("clear" if outcome == "pass" else outcome)


@pytest.mark.parametrize(
    ("tracking", "want"), [("static", "pass"), ("intraday", "breach"), ("end_of_day", "pass")]
)
def test_trailing_cashflows_fees_and_boundary_snapshot(tracking, want):
    sc = scope()
    midnight = NOW + 12 * HOUR
    at = midnight + HOUR
    reset = ResetClock(
        **V,
        zone="UTC",
        cutoff_minute=0,
        basis="fixed_utc",
        tzdata_revision=None,
        fold="reject",
        gap="reject",
    )
    rule = entry(drawdown(tracking=tracking, reset=reset if tracking == "end_of_day" else None))
    points = (
        point(sc, 1, NOW, "1000"),
        point(sc, 2, NOW + HOUR, "1200", cash="100", fees="1"),
        point(sc, 3, midnight, "1100", cash="100", fees="2"),
        point(sc, 4, at, "1060", cash="100", fees="3"),
    )
    # Last mark is 957, so the static and EOD limit still has seven units of room.
    assert pure(rule, inputs(sc, at=at, equity=points)).outcome == want
    if tracking == "end_of_day":
        no_reset = (points[0], points[1], points[3].model_copy(update={"sequence": 3}))
        assert pure(rule, inputs(sc, at=at, equity=no_reset)).reason == "missing_reset_snapshot"


@pytest.mark.parametrize(
    ("fold", "date", "boundary", "want"),
    [
        (
            "first",
            datetime(2026, 11, 1, 4, tzinfo=UTC),
            datetime(2026, 11, 1, 5, 30, tzinfo=UTC),
            "pass",
        ),
        (
            "second",
            datetime(2026, 11, 1, 4, tzinfo=UTC),
            datetime(2026, 11, 1, 6, 30, tzinfo=UTC),
            "pass",
        ),
        (
            "reject",
            datetime(2026, 11, 1, 4, tzinfo=UTC),
            datetime(2026, 11, 1, 5, 30, tzinfo=UTC),
            "unknown",
        ),
        (
            "reject",
            datetime(2026, 3, 8, 5, tzinfo=UTC),
            datetime(2026, 3, 8, 7, 30, tzinfo=UTC),
            "unknown",
        ),
    ],
)
def test_daily_wall_clock_fold_gap_and_pinned_tzdata(fold, date, boundary, want):
    sc = scope()
    reset = ResetClock(
        **V,
        zone="America/New_York",
        cutoff_minute=90 if date.month == 11 else 150,
        basis="iana_wall",
        tzdata_revision=version("tzdata"),
        fold=fold,
        gap="reject",
    )
    rule = entry(
        drawdown(period="daily", reset=reset, basis="higher_balance_equity"),
        rule_type="daily_drawdown",
    )
    data = inputs(
        sc,
        at=boundary,
        equity=(
            point(sc, 1, date, "1000"),
            point(sc, 2, boundary, "1010", floating="-20"),
        ),
    ).model_copy(update={"opened_at": date})
    assert pure(rule, data).outcome == want


def test_future_conflicting_and_stale_equity_fail_closed_and_replay():
    sc = scope()
    at = NOW + HOUR
    original = (point(sc, 1, NOW, "1000"), point(sc, 2, at, "940", received=at + HOUR))
    rule = entry(drawdown())
    assert pure(rule, inputs(sc, at=at, equity=original)).outcome == "unknown"
    known = at + HOUR
    received = inputs(sc, at=at, known=known, equity=original)
    assert pure(rule, received).outcome == "breach"
    assert pure(rule, received) == pure(rule, received)
    conflict = received.model_copy(update={"equity": (*original, point(sc, 2, at, "960"))})
    assert pure(rule, conflict).outcome == "unknown"


def test_fractional_lot_and_integer_contract_units():
    sc = scope()
    at = NOW + HOUR
    check = MeasurementCheck(
        **V,
        type="measurement",
        topic="lots",
        target="fixture-symbol",
        limit=Lots(**V, unit="lots", amount="0.125"),
        breach_when="gt",
    )
    rule = entry(check, rule_id="max-lots", family="position_risk", rule_type="quantity")
    measurement = MeasuredValue(
        **V,
        scope=sc,
        topic="lots",
        target="fixture-symbol",
        unit="lots",
        currency=None,
        value="0.126",
        events_digest="a" * 64,
        observed_at=at,
        received_at=at,
        fresh_until=at + HOUR,
    )
    assert pure(rule, inputs(sc, measurements=(measurement,))).outcome == "breach"
    with pytest.raises(ValueError, match="whole units"):
        ValidatedSize(**V, units="contracts", quantity="0.125", evidence_digest="a" * 64)
    with pytest.raises(ValueError, match="unit mismatch"):
        MeasurementCheck.model_validate(
            check.model_copy(
                update={
                    "limit": QuantityCount(**V, unit="contracts", count=4),
                }
            )
        )


def test_explicit_false_permission_vs_missing_and_consistency_cycle():
    sc = scope()
    at = NOW + HOUR
    rule = entry(
        PermissionCheck(
            **V, type="permission", behavior="automation", target="fixture-tool", allowed=False
        ),
        rule_id="ea",
        family="automation",
        rule_type="automation",
    )
    fact = BehaviorFact(
        **V,
        scope=sc,
        behavior="automation",
        target="fixture-tool",
        occurs=True,
        observed_at=at,
        received_at=at,
        fresh_until=at + HOUR,
        evidence_digest="a" * 64,
    )
    assert pure(rule, inputs(sc, behaviors=(fact,))).outcome == "breach"
    assert pure(rule, inputs(sc)).outcome == "unknown"
    assert (
        pure(rule, inputs(sc, behaviors=(fact.model_copy(update={"occurs": False}),))).outcome
        == "pass"
    )
    consistency = entry(
        ConsistencyCheck(
            **V,
            type="consistency",
            limit=Rate(**V, unit="fraction", fraction="0.50", denominator="cycle_net"),
            cycle="fixture-cycle",
            breach_when="ge",
        ),
        rule_id="consistency",
        family="consistency",
        rule_type="consistency",
    )
    cycle = CycleEvidence(
        **V,
        scope=sc,
        cycle="fixture-cycle",
        currency="USD",
        completed_days=(
            ProfitDay(**V, closes_at=NOW - HOUR, net_profit="50"),
            ProfitDay(**V, closes_at=NOW, net_profit="50"),
        ),
        opened_at=NOW - DAY,
        through=at,
        received_at=at,
        fresh_until=at + HOUR,
        complete=True,
        journal_digest="b" * 64,
    )
    assert pure(consistency, inputs(sc, cycles=(cycle,))).outcome == "breach"
    assert (
        pure(
            consistency, inputs(sc, cycles=(cycle.model_copy(update={"complete": False}),))
        ).outcome
        == "unknown"
    )


def test_news_cutoffs_require_complete_scoped_calendar():
    sc = scope()
    at = NOW + HOUR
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
    rule = entry(check, rule_id="news", family="news", rule_type="news")
    calendar = NewsEvidence(
        **V,
        scope=sc,
        calendar=check.calendar,
        target=check.target,
        event="news_release",
        action="entry",
        event_times=(at + timedelta(seconds=60),),
        coverage=interval(at - HOUR, at + HOUR),
        received_at=NOW,
        fresh_until=at + HOUR,
        complete=True,
        calendar_digest="a" * 64,
    )
    assert pure(rule, inputs(sc, news=(calendar,))).outcome == "breach"
    assert (
        pure(
            rule,
            inputs(
                sc,
                news=(
                    calendar.model_copy(
                        update={
                            "event_times": (at - timedelta(seconds=60),),
                        }
                    ),
                ),
            ),
        ).outcome
        == "pass"
    )
    assert (
        pure(rule, inputs(sc, news=(calendar.model_copy(update={"complete": False}),))).outcome
        == "unknown"
    )


def test_missing_or_unsupported_rule_has_no_authority():
    sc = scope()
    definition = entry(
        UnsupportedCheck(
            **V,
            type="unsupported",
            capability="owner_linkage",
            required_version=2,
            reason="Missing",
        ),
        state="unsupported",
    )
    data = inputs(sc)
    policy = ResolvedPolicy("resolved", manifest(sc, definition), (), ())
    assert evaluate(policy, data).assessments[0].reason == "missing_mandatory_rule"
    assert pure(definition, data).outcome == "unsupported"


def test_grouped_idea_risk_requires_complete_exact_currency_scope():
    sc = scope()
    at = NOW + HOUR
    rule = entry(
        MeasurementCheck(
            **V,
            type="measurement",
            topic="idea_risk",
            target="fixture-idea",
            limit=Money(**V, unit="cash", currency="USD", amount="20.25"),
            breach_when="ge",
        ),
        rule_id="idea-risk",
        family="portfolio_risk",
        rule_type="idea_risk",
    )
    group = GroupedExposure(
        **V,
        scope=sc,
        metric="idea_risk",
        group="fixture-idea",
        currency="USD",
        observed_at=at,
        received_at=at,
        fresh_until=at + HOUR,
        complete=True,
        membership_digest="a" * 64,
        members=tuple(
            ExposureMember(
                **V,
                obligation=f"fixture-obligation-{i}",
                group="fixture-idea",
                cash=Money(**V, unit="cash", currency="USD", amount=cash),
                attribution_digest="b" * 64,
            )
            for i, cash in enumerate(("15.10", "5.15"))
        ),
    )
    assert pure(rule, inputs(sc, exposures=(group,))).outcome == "breach"
    incomplete = group.model_copy(update={"complete": False})
    assert pure(rule, inputs(sc, exposures=(incomplete,))).outcome == "unknown"
    foreign = group.model_copy(update={"scope": scope("fixture-b")})
    assert pure(rule, inputs(sc, exposures=(foreign,))).outcome == "unknown"
    with pytest.raises(ValueError, match="Ambiguous"):
        GroupedExposure.model_validate(group.model_copy(update={"members": group.members * 2}))


@pytest.mark.parametrize(("comparator", "outcome"), [("ge", "pass"), ("gt", "pending")])
def test_qualifying_days_equality_and_unknown_cycle(comparator, outcome):
    at = NOW + HOUR
    sc = scope()
    rule = entry(
        QualifyingDaysCheck(
            **V,
            type="qualifying_days",
            cycle="fixture-cycle",
            daily_profit=Money(**V, unit="cash", currency="USD", amount="10"),
            qualifies_when=comparator,
            minimum_days=2,
        ),
        rule_id="min-days",
        family="evaluation",
        rule_type="qualifying_days",
    )
    cycle = CycleEvidence(
        **V,
        scope=sc,
        cycle="fixture-cycle",
        currency="USD",
        completed_days=(
            ProfitDay(**V, closes_at=NOW - HOUR, net_profit="10"),
            ProfitDay(**V, closes_at=NOW, net_profit="10.01"),
        ),
        opened_at=NOW - DAY,
        through=at,
        received_at=at,
        fresh_until=at + HOUR,
        complete=True,
        journal_digest="b" * 64,
    )
    assert pure(rule, inputs(sc, cycles=(cycle,))).outcome == outcome
    assert pure(rule, inputs(sc)).outcome == "unknown"


def test_stale_authority_and_exact_approved_baseline_scope(tmp_path):
    sc = scope()
    rule = entry(drawdown())
    cov = manifest(sc, rule)
    auth, capture, linked = provenance(sc, (rule,), "official_baseline")
    db = repository(tmp_path / "baseline.sqlite", cov, (auth,))
    seed(db, cov, auth, capture)
    baselines = tuple(
        BaselinePolicy(
            **V,
            baseline_id=key,
            scope=sc,
            manifest_digest=record_digest(cov),
            interval=interval(),
            proposer="owner-proposer",
            entries=linked,
        )
        for key in ("first", "conflicting")
    )
    for baseline in baselines:
        assert db.save_baseline(baseline).status == "committed"
    assert (
        change(db, request(sc, action="approve_baseline", baseline=baselines[0])).status
        == "committed"
    )
    req = request(sc, action="approve_baseline", baseline=baselines[1], key="overlap")
    assert change(db, req).reason == "approved_baseline_overlap"
    proposed = draft(cov, (), mode="automatic", baseline_digest=record_digest(baselines[0]))
    assert db.save_draft(proposed).status == "committed"
    assert change(db, request(sc, proposed=proposed, key="activate")).status == "committed"
    stale_at = capture.fresh_until
    assert db.resolve_at(sc, effective=stale_at, known=stale_at).status == "unavailable"
    assert db.resolve_at(scope("fixture-b"), effective=NOW, known=NOW).status == "unavailable"


def test_failed_revision_transaction_recovers_without_partial_publication(tmp_path):
    path = tmp_path / "atomic-policy.sqlite"
    db, cov, linked, initial = manual_fixture(path)
    new = draft(cov, linked, key="draft-new", start=NOW + HOUR)
    assert db.save_draft(new).status == "committed"
    req = request(
        cov.scope,
        action="replace",
        proposed=new,
        predecessor=initial.digest,
        at=NOW + HOUR,
        key="replace",
    )
    with closing(sqlite3.connect(path, autocommit=True)) as conn:
        before = len(db.policy_audit_history())
        conn.execute("""CREATE TRIGGER reject_transition BEFORE INSERT ON policy_lineage
                      BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        assert change(db, req).status == "unknown"
        assert len(db.policy_audit_history()) == before
        assert (
            db.historical_at(cov.scope, effective=NOW + HOUR, known=NOW).revision.change.action
            == "publish"
        )
        conn.execute("DROP TRIGGER reject_transition")
    assert change(db, req).status == "committed"


def test_independent_anchor_basis_and_initial_denominator():
    sc = scope()
    at = NOW + HOUR
    points = (
        point(sc, 1, NOW, "1000", floating="20"),
        point(sc, 2, at, "995", floating="-45"),
    )
    check = drawdown(
        anchor_basis="balance",
        limit=Rate(**V, unit="fraction", fraction="0.05", denominator="initial_balance"),
    )
    assert pure(entry(check), inputs(sc, equity=points)).outcome == "breach"
    strict = drawdown(
        anchor_basis="balance",
        breach_when="gt",
        limit=Rate(**V, unit="fraction", fraction="0.05", denominator="initial_balance"),
    )
    assert pure(entry(strict), inputs(sc, equity=points)).outcome == "pass"


def test_replacement_rejects_gap_after_finite_interval(tmp_path):
    sc = scope()
    rules = (entry(drawdown()),)
    cov = manifest(sc, *rules)
    auth, capture, linked = provenance(sc, rules)
    db = repository(tmp_path / "gap.sqlite", cov, (auth,))
    seed(db, cov, auth, capture)
    first = draft(cov, linked, end=NOW + HOUR)
    assert db.save_draft(first).status == "committed"
    initial = change(db, request(sc, proposed=first))
    later = NOW + 2 * HOUR
    successor = draft(cov, linked, start=later, key="with-gap")
    assert db.save_draft(successor).status == "committed"
    req = request(
        sc, action="replace", proposed=successor, predecessor=initial.digest, at=later, key="later"
    )
    assert change(db, req).reason == "replacement_creates_gap"
    assert db.historical_at(sc, effective=later, known=NOW).status == "expired"


def test_revision_cutoff_uses_prior_anchor_without_retroactive_breaches():
    sc = scope()
    rule = entry(drawdown())
    cov = manifest(sc, rule)
    start = NOW + HOUR
    at = start + timedelta(minutes=15)
    before = (
        point(sc, 1, NOW, "1000"),
        point(sc, 2, NOW + timedelta(minutes=30), "900"),
    )
    valid = inputs(sc, at=at, equity=(*before, point(sc, 3, at, "975")))
    revised = ResolvedPolicy("resolved", cov, (rule,), (), "b" * 64, start)
    assert evaluate(revised, valid).assessments[0].outcome == "pass"
    changed = valid.model_copy(update={"equity": before})
    assert evaluate(revised, changed).assessments[0].reason == "missing_current_revision_equity"
    revised_breach = valid.model_copy(update={"equity": (*before, point(sc, 3, at, "945"))})
    assert evaluate(revised, revised_breach).assessments[0].outcome == "breach"


def test_unexpected_provider_rule_is_explicitly_unavailable():
    sc = scope()
    required = entry(drawdown())
    extra = required.model_copy(
        update={
            "requirement": required.requirement.model_copy(
                update={"rule_id": "extra-risk"},
            )
        }
    )
    coverage = manifest(sc, required)
    at = NOW + HOUR
    data = inputs(sc, at=at, equity=(point(sc, 1, NOW, "1000"), point(sc, 2, at, "999")))
    result = evaluate(ResolvedPolicy("resolved", coverage, (required, extra)), data)
    assert result.blocks_new_risk and not result.authorizes_new_risk
    assert any(
        a.reason == "unexpected_provider_rule" and a.rule_id == "extra-risk"
        for a in result.assessments
    )


def test_superseding_baseline_bitemporal_without_automatic_activation(tmp_path):
    clock = Clock()
    sc = scope()
    rule = entry(drawdown())
    required = manifest(sc, rule)
    auth, capture, linked = provenance(sc, (rule,), "official_baseline")
    db = repository(tmp_path / "baseline-supersede.sqlite", required, (auth,), clock=clock)
    seed(db, required, auth, capture)
    original = BaselinePolicy(
        **V,
        baseline_id="original-baseline",
        scope=sc,
        manifest_digest=record_digest(required),
        interval=interval(),
        proposer="owner-proposer",
        entries=linked,
    )
    assert db.save_baseline(original).status == "committed"
    original_approved = change(db, request(sc, action="approve_baseline", baseline=original))
    assert original_approved.status == "committed"
    local = entry(
        drawdown(
            limit=Money(**V, unit="cash", currency="USD", amount="14"),
        ),
        provenance="internal_limit",
    )
    old_draft = draft(required, (local,), mode="hybrid", baseline_digest=record_digest(original))
    assert db.save_draft(old_draft).status == "committed"
    initial = change(db, request(sc, proposed=old_draft, key="old-draft"))
    assert initial.status == "committed"
    boundary = NOW + HOUR
    clock.at = NOW + timedelta(minutes=5)
    successor = original.model_copy(
        update={"baseline_id": "next-baseline", "interval": interval(boundary)}
    )
    assert db.save_baseline(successor).status == "committed"
    req = request(
        sc,
        action="supersede_baseline",
        baseline=successor,
        predecessor=original_approved.digest,
        at=boundary,
        key="fresh-baseline",
    )
    assert change(db, req).status == "committed"
    assert db.baseline_at(sc, effective=boundary, known=NOW) == original
    assert (
        db.baseline_at(sc, effective=boundary - timedelta(microseconds=1), known=clock.at)
        == original
    )
    assert db.baseline_at(sc, effective=boundary, known=clock.at) == successor
    assert db.baseline_at(scope("fixture-foreign"), effective=boundary, known=clock.at) is None
    old = db.historical_at(sc, effective=boundary, known=clock.at).revision
    assert old.draft == old_draft and old.draft.entries == (local,)
    assert db.resolve_at(sc, effective=boundary, known=clock.at).status == "unavailable"
    assert db.resolve_at(sc, effective=boundary, known=NOW).status == "resolved"
    stale_req = req.model_copy(update={"change_id": "obsolete-cas", "baseline_digest": "c" * 64})
    assert change(db, stale_req).status != "committed"
