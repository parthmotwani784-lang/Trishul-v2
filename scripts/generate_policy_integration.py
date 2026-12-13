"""Generate the versioned offline integration schema and portable examples."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from pydantic.json_schema import models_json_schema

from trishul.contracts.identity import AccountIdentity, SessionIdentity
from trishul.contracts.policy_integration import (
    AdmissionProof,
    Checkpoint,
    CompatibilityResult,
    Enrollment,
    EquityEvent,
    EvidenceFrame,
    ExposureFeed,
    HoldReset,
    IntegrationTrust,
    PolicyAdmission,
    ProtectiveRequest,
    RejectionArchive,
    RejectionEntry,
    StrategyProfile,
)
from trishul.contracts.types import Contract, canonical_bytes, decode_contract

ROOT = Path(__file__).resolve().parents[1]
MODELS: tuple[type[Contract], ...] = (
    IntegrationTrust,
    Enrollment,
    EquityEvent,
    Checkpoint,
    ExposureFeed,
    StrategyProfile,
    EvidenceFrame,
    PolicyAdmission,
    AdmissionProof,
    CompatibilityResult,
    HoldReset,
    ProtectiveRequest,
    RejectionArchive,
)


def examples() -> tuple[Contract, ...]:
    at = datetime(2026, 12, 13, 8, tzinfo=UTC)
    expires = at + timedelta(minutes=5)
    account = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="fixture-broker",
        server_id="fixture-server",
        account_id="fixture-account",
    )
    session = SessionIdentity(
        schema_version=1,
        account=account,
        session_id="fixture-session",
        fencing_token=1,
    )
    proof = AdmissionProof(
        schema_version=1,
        request_digest="0" * 64,
        policy="1" * 64,
        policy_approval="2" * 64,
        legacy_approval="3" * 64,
        checkpoint="4" * 64,
        equity_event="5" * 64,
        registry="6" * 64,
        reconciliation="7" * 64,
        frame="8" * 64,
        assessment="9" * 64,
        selected_profile="a" * 64,
        session=session,
        expires_at=expires,
        authorizes_dispatch=False,
    )
    compat = CompatibilityResult(
        schema_version=1,
        outcome="resize",
        reason="validated_discrete_profile",
        selected_profile=proof.selected_profile,
        quantity=Decimal("0.125"),
        stressed_drawdown=Decimal("200.00"),
        current_headroom=Decimal("350.25"),
        per_order_stop_risk=Decimal("54.00"),
        expires_at=expires,
        authorizes_dispatch=False,
    )
    reset = HoldReset(
        schema_version=1,
        enrollment_digest="b" * 64,
        checkpoint_digest=proof.checkpoint,
        previous_hold_digest="c" * 64,
        reason="fixture-review",
    )
    protective = ProtectiveRequest(
        schema_version=1,
        session=session,
        enrollment_digest=reset.enrollment_digest,
        registry_digest=proof.registry,
        reconciliation_digest=proof.reconciliation,
        obligation="fixture-position",
        action="reduce",
        reduce_by=Decimal("0.125"),
        request_id="fixture-protective",
    )
    archive = RejectionArchive(
        schema_version=1,
        scope="e" * 64,
        predecessor=None,
        exported_at=at,
        redacted=True,
        entries=(
            RejectionEntry(
                schema_version=1,
                reason="invalid_policy_review",
                fingerprint="f" * 64,
                at=at,
            ),
        ),
    )
    return proof, compat, reset, protective, archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    refs, definitions = models_json_schema([(kind, "validation") for kind in MODELS])
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:trishul-v2:policy-integration:v1",
        "title": "TRISHUL V2 offline policy integration",
        "oneOf": [refs[kind, "validation"] for kind in MODELS],
        **definitions,
    }
    fixtures = {}
    for sample in examples():
        payload = canonical_bytes(sample)
        restored = decode_contract(type(sample), payload)
        if canonical_bytes(restored) != payload:
            raise ValueError("Integration example lost canonical representation")
        fixtures[type(sample).__name__] = restored.model_dump(mode="json")
    for path, document in (
        (ROOT / "schemas/policy_integration/v1/integration.schema.json", schema),
        (ROOT / "tests/fixtures/policy_integration/v1/examples.json", fixtures),
    ):
        rendered = (
            json.dumps(document, ensure_ascii=True, sort_keys=True, indent=2) + "\n"
        ).encode("ascii")
        if args.check:
            if path.read_bytes() != rendered:
                raise SystemExit(f"Stale integration artifact {path.relative_to(ROOT)}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(rendered)
    print(f"Verified policy integration schema and {len(fixtures)} canonical examples")


if __name__ == "__main__":
    main()
