"""Generate and check version 1 of the offline Phase 6.5C policy namespace."""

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
    Cohort,
    Interval,
    ProductScope,
    ReviewApproval,
    record_digest,
)
from trishul.contracts.rule_policy import (
    BaselinePolicy,
    CaptureExcerpt,
    Clause,
    Compatibility,
    CoverageManifest,
    DrawdownCheck,
    EquityPoint,
    EvaluationInput,
    EvidenceLink,
    Money,
    PolicyChange,
    PolicyDraft,
    PolicyEvaluation,
    PolicyRevision,
    PolicyRule,
    PolicyScope,
    Requirement,
    RetainedExcerpt,
    RuleClaim,
    SourceAuthority,
    UnsupportedCheck,
    ValidatedSize,
)
from trishul.contracts.types import Contract, canonical_bytes, decode_contract

ROOT = Path(__file__).resolve().parents[1]
MODELS: tuple[type[Contract], ...] = (
    PolicyScope,
    CoverageManifest,
    SourceAuthority,
    CaptureExcerpt,
    RetainedExcerpt,
    BaselinePolicy,
    PolicyDraft,
    PolicyChange,
    ReviewApproval,
    PolicyRevision,
    EvaluationInput,
    PolicyEvaluation,
    Compatibility,
)


def fixtures() -> dict[str, Contract]:
    opening = datetime(2026, 1, 5, 12, tzinfo=UTC)
    purchase = opening - timedelta(days=1)
    future = opening + timedelta(days=1)
    effective = Interval(schema_version=1, start=opening, end=None)
    account = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="fixture",
        server_id="fixture",
        account_id="fixture-a",
    )
    product = ProductScope(
        schema_version=1,
        firm="fixture-firm",
        program="example",
        stage="example-stage",
        tier="example-tier",
        nominal_size=Decimal("1000"),
        vendor="fixture-vendor",
        region="fixture-region",
        currency="USD",
        addons=(),
    )
    scope = PolicyScope(
        schema_version=1,
        binding=AccountBinding(
            schema_version=1,
            account=account,
            scope=product,
            purchased_at=purchase,
        ),
        cohort=Cohort(
            schema_version=1,
            cohort_id="fixture-cohort",
            purchased=Interval(schema_version=1, start=purchase, end=opening),
        ),
    )
    required = Requirement(
        schema_version=1,
        rule_id="fixture-overall-dd",
        family="drawdown",
        rule_type="overall_drawdown",
    )
    manifest = CoverageManifest(
        schema_version=1,
        manifest_id="fixture-required-rules",
        scope=scope,
        effective=effective,
        requirements=(required,),
    )
    claim = RuleClaim(
        schema_version=1,
        state="known",
        provider_consequence="hard_breach",
        check=DrawdownCheck(
            schema_version=1,
            type="drawdown",
            period="overall",
            tracking="static",
            basis="equity",
            anchor_basis="equity",
            limit=Money(schema_version=1, unit="cash", amount=Decimal("50.125"), currency="USD"),
            breach_when="ge",
            reset=None,
            fees="net",
            cash_flow="neutralize",
        ),
    )
    retained = RetainedExcerpt(
        schema_version=1,
        scope=scope,
        issuer=product.firm,
        clauses=(
            Clause(
                schema_version=1,
                locator="example-section-1",
                field=required.rule_id,
                claim=claim,
            ),
        ),
    )
    raw = canonical_bytes(retained)
    digest = sha256(raw).hexdigest()
    authority = SourceAuthority(
        schema_version=1,
        authority_id="fixture-agreement",
        scope=scope,
        issuer=product.firm,
        kind="account_agreement",
        destination=None,
        permitted_content=digest,
        retention="synthetic_excerpt_permitted",
        effective=Interval(schema_version=1, start=purchase, end=None),
    )
    capture = CaptureExcerpt(
        schema_version=1,
        authority_digest=record_digest(authority),
        destination=None,
        observed_at=purchase,
        received_at=purchase,
        fresh_until=future,
        content_sha256=digest,
        retained_ascii=raw.decode("ascii"),
    )
    field = PolicyRule(
        schema_version=1,
        requirement=required,
        claim=claim,
        provenance="user_attested",
        evidence=EvidenceLink(
            schema_version=1,
            capture_digest=record_digest(capture),
            locator="example-section-1",
        ),
    )
    draft = PolicyDraft(
        schema_version=1,
        draft_id="fixture-manual-draft",
        scope=scope,
        manifest_digest=record_digest(manifest),
        mode="manual",
        baseline_digest=None,
        interval=effective,
        author="fixture-proposer",
        previous_draft=None,
        entries=(field,),
    )
    change = PolicyChange(
        schema_version=1,
        change_id="fixture-publish",
        scope=scope,
        proposer="fixture-proposer",
        action="publish",
        draft_digest=record_digest(draft),
        baseline_digest=None,
        predecessor=None,
        rollback_target=None,
        effective_at=opening,
    )
    review = ReviewApproval(
        schema_version=1,
        kind="review_approval",
        approval_id="fixture-approval",
        reviewer="fixture-reviewer",
        request_digest=record_digest(change),
        scope_digest=record_digest(scope),
        issued_at=opening,
        expires_at=future,
        provenance="synthetic_fixture",
    )
    revision = PolicyRevision(
        schema_version=1,
        change=change,
        approval_digest=record_digest(review),
        draft=draft,
        known_at=opening,
        authorizes_new_risk=False,
    )
    evidence = EvaluationInput(
        schema_version=1,
        scope=scope,
        observed_at=opening,
        known_at=opening,
        opened_at=opening,
        max_equity_age_seconds=60,
        measurements=(),
        exposures=(),
        behaviors=(),
        cycles=(),
        news=(),
        equity=(
            EquityPoint(
                schema_version=1,
                sequence=1,
                scope=scope,
                currency="USD",
                event_at=opening,
                received_at=opening,
                gross_balance=Decimal("1000"),
                floating_pnl=Decimal("0"),
                fees=Decimal("0"),
                cash_flow=Decimal("0"),
            ),
        ),
    )
    unsupported = RuleClaim(
        schema_version=1,
        state="unsupported",
        provider_consequence=None,
        check=UnsupportedCheck(
            schema_version=1,
            type="unsupported",
            capability="highwater_lock",
            required_version=2,
            reason="Provider-specific lock condition requires additional evidence",
        ),
    )
    size = ValidatedSize(
        schema_version=1,
        units="lots",
        quantity=Decimal("0.125"),
        evidence_digest="a" * 64,
    )
    return {
        type(record).__name__: record
        for record in (
            scope,
            manifest,
            retained,
            authority,
            capture,
            draft,
            change,
            review,
            revision,
            evidence,
            size,
        )
    } | {"UnsupportedClaim": unsupported}


def encode(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode("ascii")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    refs, definitions = models_json_schema([(model, "validation") for model in MODELS])
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:trishul-v2:rule-policy:v1",
        "title": "TRISHUL V2 offline rule policy",
        "oneOf": [refs[model, "validation"] for model in MODELS],
        **definitions,
    }
    examples = {}
    for name, fixture in fixtures().items():
        canonical = canonical_bytes(fixture)
        restored = decode_contract(type(fixture), canonical)
        if canonical_bytes(restored) != canonical:
            raise ValueError("Fixture lost canonical representation")
        examples[name] = restored.model_dump(mode="json")
    for path, value in (
        (ROOT / "schemas/rule_policy/v1/policy.schema.json", schema),
        (ROOT / "tests/fixtures/rule_policy/v1/examples.json", examples),
    ):
        data = encode(value)
        if args.check:
            if path.read_bytes() != data:
                raise SystemExit(f"Stale generated policy artifact {path.relative_to(ROOT)}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print(f"Verified rule policy schema and {len(examples)} canonical examples")


if __name__ == "__main__":
    main()
