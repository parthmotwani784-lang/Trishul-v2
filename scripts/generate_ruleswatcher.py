"""Generate and check the versioned RulesWatcher schema and fixture records."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from pydantic.json_schema import models_json_schema

from trishul.contracts.rule_evidence import Interval, record_digest
from trishul.contracts.ruleswatcher import (
    Budget,
    CaptureRecord,
    ChangeSet,
    Destination,
    DiscoveryProposal,
    Extraction,
    ResearchSeed,
    Scope,
    Source,
    SourceHealth,
    UnsupportedFinding,
    WatchDecision,
    WatchReview,
)
from trishul.contracts.types import Contract, canonical_bytes, decode_contract
from trishul.ruleswatcher.content import Document, checked_extraction
from trishul.ruleswatcher.store import DEFAULT_BUDGET, review_payload

ROOT = Path(__file__).resolve().parents[1]
MODELS: tuple[type[Contract], ...] = (
    Budget,
    Source,
    ResearchSeed,
    CaptureRecord,
    SourceHealth,
    Extraction,
    UnsupportedFinding,
    DiscoveryProposal,
    ChangeSet,
    WatchReview,
    WatchDecision,
)


def fixtures() -> tuple[Contract, ...]:
    at = datetime(2026, 12, 13, tzinfo=UTC)
    digest = "a" * 64
    scope = Scope(
        schema_version=1,
        issuer="Fixture Firm",
        policy_scope=digest,
        locale="en",
        rights_id="fixture-rights",
    )
    source = Source(
        schema_version=1,
        source_id="example-source",
        revision=1,
        predecessor=None,
        scope=scope,
        url="https://issuer.fixture.test/terms",
        format="text",
        destinations=(
            Destination(
                schema_version=1,
                host="issuer.fixture.test",
                path="/terms",
                allow_descendants=False,
                query_keys=(),
            ),
        ),
        role="terms",
        effective=Interval(schema_version=1, start=at, end=None),
        rights="synthetic_bytes",
        priority="active_mandatory",
        enabled=True,
        fresh_seconds=21600,
        authored_by="fixture-author",
    )
    content = b"RULE daily_drawdown.amount = 50.00\n"
    extracted = checked_extraction(Document(content))
    capture = CaptureRecord(
        schema_version=1,
        kind="watch_capture",
        source_digest=record_digest(source),
        slot_key=digest,
        observed_at=at,
        result="changed",
        status_code=200,
        final_url=source.url,
        format="text",
        raw_sha256=sha256(content).hexdigest(),
        semantic_sha256=extracted.semantic_digest,
        previous_capture=None,
        retained=True,
        reason="canonical_semantics",
    )
    change = ChangeSet(
        schema_version=1,
        source_digest=record_digest(source),
        capture_digest=record_digest(capture),
        previous_capture=None,
        semantic_digest=extracted.semantic_digest,
        extracted=extracted.claims,
        impact=(),
        hold_recommended=True,
        authorizes_new_risk=False,
    )
    request = WatchReview(
        schema_version=1,
        operation="example-review",
        subject=record_digest(change),
        scope=scope.policy_scope,
        proposer="fixture-author",
        reviewer="fixture-reviewer",
        request_digest="0" * 64,
        predecessor=None,
        action="approve",
        rollback_target=None,
        issued_at=at,
        expires_at=at + timedelta(hours=1),
    )
    reviewed = request.model_copy(update={"request_digest": review_payload(request)})
    decision = WatchDecision(
        schema_version=1, review=reviewed, decided_at=at, authorizes_new_risk=False
    )
    return DEFAULT_BUDGET, source, capture, extracted.claims, change, reviewed, decision


def encoded(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode("ascii")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    refs, definitions = models_json_schema([(kind, "validation") for kind in MODELS])
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:trishul-v2:ruleswatcher:v1",
        "title": "TRISHUL V2 offline RulesWatcher",
        "oneOf": [refs[kind, "validation"] for kind in MODELS],
        **definitions,
    }
    examples = {}
    for item in fixtures():
        payload = canonical_bytes(item)
        decoded = decode_contract(type(item), payload)
        if canonical_bytes(decoded) != payload:
            raise ValueError("Fixture is not canonical")
        examples[type(item).__name__] = decoded.model_dump(mode="json")
    for path, data in (
        (ROOT / "schemas/ruleswatcher/v1/watcher.schema.json", schema),
        (ROOT / "tests/fixtures/ruleswatcher/v1/examples.json", examples),
    ):
        wire = encoded(data)
        if args.check:
            if path.read_bytes() != wire:
                raise SystemExit(f"Stale watcher artifact: {path.relative_to(ROOT)}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(wire)
    print(f"Verified RulesWatcher schema and {len(examples)} canonical examples")


if __name__ == "__main__":
    main()
