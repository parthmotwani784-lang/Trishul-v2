"""Generate the Phase 7 Guardian contract schema and canonical offline examples."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from pydantic.json_schema import models_json_schema

from trishul.contracts.guardian import (
    GuardianControl,
    GuardianObservation,
    GuardianPolicy,
    GuardianProtection,
    GuardianProtectiveIntent,
    GuardianQuote,
    GuardianReceipt,
    GuardianResolution,
    GuardianState,
)
from trishul.contracts.identity import AccountIdentity, SessionIdentity
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.types import Contract, canonical_bytes, decode_contract

ROOT = Path(__file__).resolve().parents[1]
MODELS: tuple[type[Contract], ...] = (
    GuardianPolicy,
    GuardianObservation,
    GuardianState,
    GuardianControl,
    GuardianProtection,
    GuardianProtectiveIntent,
    GuardianReceipt,
    GuardianResolution,
)


def examples() -> tuple[Contract, ...]:
    at = datetime(2026, 12, 13, 8, tzinfo=UTC)
    expires = at + timedelta(seconds=20)
    session = SessionIdentity(
        schema_version=1,
        account=AccountIdentity(
            schema_version=1,
            environment="offline",
            broker_id="fixture-broker",
            server_id="fixture-server",
            account_id="fixture-account",
        ),
        session_id="fixture-session",
        fencing_token=1,
    )
    quote = GuardianQuote(
        schema_version=1,
        instrument="fixture-instrument",
        observed_at=at,
        expires_at=expires,
        bid=Decimal("99"),
        ask=Decimal("100"),
    )
    seen = GuardianObservation(
        schema_version=1,
        session=session,
        feed="fixture-health",
        sequence=1,
        predecessor=None,
        event_at=at,
        received_at=at,
        expires_at=expires,
        checkpoint="1" * 64,
        registry="2" * 64,
        reconciliation="3" * 64,
        connected=True,
        available_margin=Decimal("1000"),
        quotes=(quote,),
    )
    state = GuardianState(
        schema_version=1,
        session=session,
        revision=1,
        predecessor=None,
        policy="4" * 64,
        observation=record_digest(seen),
        at=at,
        valid_until=expires,
        shared_until=expires,
        mode="healthy",
        reason="verified_observation",
        evidence=record_digest(seen),
        latch=None,
        latched_at=None,
    )
    control = GuardianControl(
        schema_version=1,
        session=session,
        expected_state=record_digest(state),
        action="kill",
        reason="fixture-operator-stop",
    )
    reduce = GuardianProtection(
        schema_version=1,
        session=session,
        policy=state.policy,
        registry=seen.registry,
        reconciliation=seen.reconciliation,
        request_id="fixture-reduction",
        obligation="fixture-position",
        target_id="fixture-position",
        side="long",
        action="reduce",
        reduce_by=Decimal("1"),
        expires_at=expires,
    )
    intent = GuardianProtectiveIntent(
        schema_version=1,
        request=reduce,
        opening_quantity=Decimal("2"),
        quote_instrument=quote.instrument,
        approval="5" * 64,
        authorized_at=at,
        expires_at=expires,
        adapter="synthetic_fixture",
    )
    receipt = GuardianReceipt(
        schema_version=1,
        intent=record_digest(intent),
        session=session,
        target_id=reduce.target_id,
        outcome="partial",
        reduced_by=Decimal("0.5"),
        canceled=False,
        at=at + timedelta(seconds=1),
    )
    resolution = GuardianResolution(
        schema_version=1,
        intent=receipt.intent,
        receipt=receipt,
        registry="6" * 64,
        reconciliation="7" * 64,
    )
    return seen, state, control, reduce, intent, receipt, resolution


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    refs, definitions = models_json_schema([(kind, "validation") for kind in MODELS])
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:trishul-v2:guardian:v1",
        "title": "TRISHUL V2 offline Guardian",
        "anyOf": [refs[kind, "validation"] for kind in MODELS],
        **definitions,
    }
    samples = {}
    for item in examples():
        payload = canonical_bytes(item)
        rebuilt = decode_contract(type(item), payload)
        if canonical_bytes(rebuilt) != payload:
            raise ValueError("Guardian example failed canonical round-trip")
        samples[type(item).__name__] = rebuilt.model_dump(mode="json")
    for name, document in (
        ("schemas/guardian/v1/guardian.schema.json", schema),
        ("tests/fixtures/guardian/v1/examples.json", samples),
    ):
        path = ROOT / name
        rendered = (
            json.dumps(document, ensure_ascii=True, sort_keys=True, indent=2) + "\n"
        ).encode("ascii")
        if args.check:
            if path.read_bytes() != rendered:
                raise SystemExit(f"Stale Guardian artifact {name}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(rendered)
    print(f"Verified Guardian schema and {len(samples)} canonical examples")


if __name__ == "__main__":
    main()
