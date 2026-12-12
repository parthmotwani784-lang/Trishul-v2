"""Generate Phase 6.5B canonical schema and offline reference examples."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from pydantic.json_schema import models_json_schema

from trishul.contracts.identity import AccountIdentity
from trishul.contracts.rule_evidence import (
    AccountBinding,
    Capture,
    CashLimit,
    Cohort,
    FieldEvidence,
    Interval,
    MonitoringBudget,
    MonitoringCadence,
    ProductScope,
    ResearchCell,
    ResearchObservation,
    ReviewApproval,
    RevisionRequest,
    RuleDefinition,
    RuleProposal,
    RuleRevision,
    SourceHealth,
    SourceRevision,
    StrategyCompatibility,
    UnsupportedParameters,
    UnsupportedRule,
    record_digest,
)
from trishul.contracts.types import Contract, canonical_bytes, decode_contract

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)
DAY = timedelta(days=1)
MODELS = (
    SourceRevision,
    Capture,
    RuleProposal,
    UnsupportedRule,
    RevisionRequest,
    ReviewApproval,
    RuleRevision,
    ResearchObservation,
    MonitoringCadence,
    MonitoringBudget,
    SourceHealth,
    StrategyCompatibility,
)


def fixtures() -> dict[str, Contract]:
    scope = ProductScope(
        schema_version=1,
        firm="fixture-firm",
        program="fixture-program",
        stage="fixture-stage",
        tier="50k",
        nominal_size=Decimal("50000"),
        vendor="fixture-vendor",
        region="fixture-region",
        currency="USD",
        addons=("fixture-addon",),
    )
    window = Interval(schema_version=1, start=NOW - DAY, end=None)
    account = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="fixture-broker",
        server_id="fixture-server",
        account_id="fixture-account",
    )
    source = SourceRevision(
        schema_version=1,
        kind="source_revision",
        source_id="fixture-source",
        revision=1,
        predecessor=None,
        issuer=scope.firm,
        public_url="https://fixture.example/rules",
        scope=scope,
        locale="en",
        known_at=NOW - DAY,
        retention="fingerprint_permitted",
        provenance="synthetic_fixture",
        enabled_for_fetch=False,
    )
    capture = Capture(
        schema_version=1,
        kind="capture",
        capture_id="fixture-capture",
        source_digest=record_digest(source),
        observed_at=NOW - timedelta(minutes=2),
        received_at=NOW - timedelta(minutes=1),
        resolved_url=source.public_url,
        state="available",
        media_type="text",
        size_bytes=25,
        content_digest=sha256(b"synthetic fixture bytes").hexdigest(),
        validator=None,
        previous_capture=None,
    )
    parameters = CashLimit(
        schema_version=1,
        type="cash_limit",
        amount=Decimal("100.2500"),
        currency="USD",
        denominator="fixed_cash",
        basis="equity",
        comparator="le",
    )
    cited = (
        FieldEvidence(
            schema_version=1,
            field="parameters",
            capture_digest=record_digest(capture),
            locator="fixture-section-1",
            assertion_digest=record_digest(parameters),
            evidence_class="deterministic",
        ),
        FieldEvidence(
            schema_version=1,
            field="provider_consequence",
            capture_digest=record_digest(capture),
            locator="fixture-section-2",
            assertion_digest=sha256(b"hard_breach").hexdigest(),
            evidence_class="deterministic",
        ),
    )
    known = RuleDefinition(
        schema_version=1,
        rule_type="fixture-threshold",
        family="drawdown",
        status="known",
        mandatory=True,
        parameters=parameters,
        observation_clock="continuous",
        reset=None,
        exceptions=(),
        evidence=cited,
        provider_consequence="hard_breach",
        internal_admission="not_authorized",
    )
    proposal = RuleProposal(
        schema_version=1,
        kind="rule_proposal",
        proposal_id="fixture-proposal",
        proposer="fixture-proposer",
        scope=scope,
        cohort=Cohort(schema_version=1, cohort_id="fixture-cohort", purchased=window),
        provider_effective=window,
        known_at=NOW,
        rules=(known,),
        provenance="synthetic_fixture",
    )
    not_supported = RuleDefinition(
        schema_version=1,
        rule_type="fixture-discretion",
        family="strategy_continuity",
        status="unknown",
        mandatory=True,
        parameters=UnsupportedParameters(
            schema_version=1,
            type="unsupported",
            capability_id="behavior-review",
            required_version="1",
            reason="No approved behavior evaluator",
        ),
        observation_clock="unknown",
        reset=None,
        exceptions=(),
        evidence=(
            FieldEvidence(
                schema_version=1,
                field="provider_wording",
                capture_digest=record_digest(capture),
                locator="fixture-section-3",
                assertion_digest=sha256(b"unmodeled").hexdigest(),
                evidence_class="discretionary",
            ),
        ),
        provider_consequence="unknown",
        internal_admission="not_authorized",
    )
    unresolved = proposal.model_copy(
        update={"proposal_id": "fixture-unsupported-proposal", "rules": (not_supported,)}
    )
    unsupported = UnsupportedRule(
        schema_version=1,
        kind="unsupported_rule",
        entry_id="fixture-unsupported",
        rule_type=not_supported.rule_type,
        family=not_supported.family,
        scope=scope,
        proposal_digest=record_digest(unresolved),
        source_capture=record_digest(capture),
        reason="Discretionary behavior",
        required_evidence="Owner-reviewed behavior definition",
        required_capability="behavior-review",
        required_version="1",
        review_state="needs_evidence",
        affected_accounts=(account,),
        authorizes_new_risk=False,
    )
    request = RevisionRequest(
        schema_version=1,
        kind="revision_request",
        operation_id="fixture-op-1",
        proposer="fixture-proposer",
        action="publish",
        binding=AccountBinding(
            schema_version=1, account=account, scope=scope, purchased_at=NOW - DAY
        ),
        interval=Interval(schema_version=1, start=NOW + DAY, end=NOW + 2 * DAY),
        proposal_digest=record_digest(proposal),
        predecessor=None,
        rollback_target=None,
        rationale="Synthetic acceptance fixture",
    )
    approval = ReviewApproval(
        schema_version=1,
        kind="review_approval",
        approval_id="fixture-approval",
        reviewer="fixture-reviewer",
        request_digest=record_digest(request),
        scope_digest=record_digest(scope),
        issued_at=NOW,
        expires_at=NOW + timedelta(hours=1),
        provenance="synthetic_fixture",
    )
    revision = RuleRevision(
        schema_version=1,
        kind="rule_revision",
        request=request,
        approval_digest=record_digest(approval),
        resolved_proposal=record_digest(proposal),
        known_at=NOW,
        synthetic_only=True,
        authorizes_new_risk=False,
    )
    values: tuple[Contract, ...] = (
        source,
        capture,
        proposal,
        unsupported,
        request,
        approval,
        revision,
        ResearchObservation(
            schema_version=1,
            kind="research_observation",
            observation_id="fixture-research",
            corpus_digest=sha256(b"fixture-csv").hexdigest(),
            cells=(
                ResearchCell(schema_version=1, column="rule_id", value="fixture-research"),
                ResearchCell(schema_version=1, column="threshold_equality", value="unknown"),
            ),
            approved=False,
        ),
        MonitoringCadence(
            schema_version=1,
            kind="monitoring_cadence",
            active_hours=6,
            other_hours=24,
            discovery_days=7,
            audit_days=30,
        ),
        MonitoringBudget(
            schema_version=1,
            kind="monitoring_budget",
            attempts_per_day=100,
            extracts_per_day=20,
            retries_per_request=2,
        ),
        SourceHealth(
            schema_version=1,
            kind="source_health",
            source_digest=record_digest(source),
            checked_at=NOW,
            last_validated_at=None,
            fresh_until=None,
            state="unknown",
        ),
        StrategyCompatibility(
            schema_version=1,
            kind="strategy_compatibility",
            scope=scope,
            outcome="unknown",
            strategy_profile_digest=None,
            stress_drawdown_estimate=None,
            actual_headroom=None,
            proposed_order_risk=None,
            selected_validated_size=None,
            reason="fixture-unverified",
            authorizes_new_risk=False,
        ),
    )
    return {type(value).__name__: value for value in values} | {"UnsupportedProposal": unresolved}


def encoded(document: object) -> bytes:
    return (json.dumps(document, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    refs, definitions = models_json_schema([(model, "validation") for model in MODELS])
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:trishul-v2:rule-evidence:v1",
        "title": "TRISHUL V2 offline rule evidence",
        "oneOf": [refs[model, "validation"] for model in MODELS],
        **definitions,
    }
    examples = {}
    for name, fixture in fixtures().items():
        canonical = canonical_bytes(fixture)
        resolved = decode_contract(type(fixture), canonical)
        if canonical_bytes(resolved) != canonical:
            raise ValueError("Example is not canonical")
        examples[name] = resolved.model_dump(mode="json")
    for path, obj in (
        (ROOT / "schemas/rule_evidence/v1/evidence.schema.json", schema),
        (ROOT / "tests/fixtures/rule_evidence/v1/examples.json", examples),
    ):
        data = encoded(obj)
        if args.check:
            if path.read_bytes() != data:
                raise SystemExit(
                    f"Generated rule evidence artifact is stale: {path.relative_to(ROOT)}"
                )
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print(f"Verified rule evidence schema and {len(examples)} canonical examples")


if __name__ == "__main__":
    main()
