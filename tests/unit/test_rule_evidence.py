import csv
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import pytest

from trishul.contracts.rule_evidence import (
    ActorScope,
    Capture,
    ResearchObservation,
    ReviewApproval,
    RevisionRequest,
    RuleDefinition,
    RuleProposal,
    RuleRevision,
    SourceRevision,
    StrategyCompatibility,
    UnsupportedRule,
    record_digest,
)
from trishul.contracts.types import canonical_bytes, decode_contract
from trishul.rule_evidence import store as storage
from trishul.rule_evidence.research import research_observations
from trishul.rule_evidence.store import EvidenceStore

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)
DAY = timedelta(days=1)
EXAMPLES = json.loads(
    (ROOT / "tests/fixtures/rule_evidence/v1/examples.json").read_text(encoding="utf-8")
)


class FixedClock:
    def __init__(self):
        self.at = NOW

    def now_utc(self):
        return self.at

    def monotonic_ns(self):
        return 0


def example(model, name=None):
    return decode_contract(model, json.dumps(EXAMPLES[name or model.__name__]))


def actor(name, role, scope):
    return ActorScope(
        schema_version=1,
        actor=name,
        role=role,
        scopes=(record_digest(scope),),
        synthetic_only=True,
    )


def repository(path, clock=None):
    clock = clock or FixedClock()
    scope = example(RevisionRequest).binding.scope
    roles = (
        actor("fixture-proposer", "proposer", scope),
        actor("fixture-reviewer", "reviewer", scope),
    )
    return EvidenceStore(path, clock, roles, busy_ms=30)


def seeded(path, clock=None):
    db = repository(path, clock)
    db.initialize()
    for model in (SourceRevision, Capture, RuleProposal):
        assert db.append(example(model)).status == "committed"
    return db


def approved(request, key="fixture-approval", at=NOW):
    return example(ReviewApproval).model_copy(
        update={
            "approval_id": key,
            "request_digest": record_digest(request),
            "issued_at": at,
            "expires_at": at + timedelta(hours=1),
        }
    )


def follow(request, predecessor, start, *, key="fixture-op-2", end=None, **update):
    return request.model_copy(
        update={
            "operation_id": key,
            "predecessor": predecessor,
            "interval": request.interval.model_copy(update={"start": start, "end": end}),
            **update,
        }
    )


def test_exact_wire_values_and_duplicate_member_rejection():
    proposal = example(RuleProposal)
    payload = canonical_bytes(proposal)
    assert b'"100.2500"' in payload
    assert canonical_bytes(decode_contract(RuleProposal, payload)) == payload
    with pytest.raises(ValueError, match="Duplicate JSON"):
        decode_contract(RuleProposal, b'{"schema_version":1,"schema_version":1}')
    rule = proposal.rules[0]
    with pytest.raises(ValueError):
        RuleDefinition.model_validate(
            rule.model_copy(
                update={
                    "parameters": rule.parameters.model_copy(update={"amount": 100.25}),
                }
            )
        )
    with pytest.raises(ValueError, match="bind the exact"):
        RuleDefinition.model_validate(
            rule.model_copy(
                update={
                    "parameters": rule.parameters.model_copy(update={"amount": Decimal("100.26")}),
                }
            )
        )
    with pytest.raises(ValueError):
        proposal.rules = ()


def test_revision_requires_prospective_and_matching_action():
    revision = example(RuleRevision)
    with pytest.raises(ValueError, match="before it was known"):
        RuleRevision.model_validate(
            revision.model_copy(update={"known_at": revision.request.interval.start + DAY})
        )
    with pytest.raises(ValueError, match="resolve the requested action"):
        RuleRevision.model_validate(revision.model_copy(update={"resolved_proposal": None}))


def test_fail_closed_schema_variants_and_compatibility():
    rule = example(RuleProposal).rules[0]
    with pytest.raises(ValueError, match="outside the family"):
        RuleDefinition.model_validate(rule.model_copy(update={"family": "strategy_continuity"}))
    with pytest.raises(ValueError, match="clock evidence"):
        RuleDefinition.model_validate(
            rule.model_copy(update={"observation_clock": "session_reset"})
        )
    assert not example(StrategyCompatibility).authorizes_new_risk
    with pytest.raises(ValueError, match="validated discrete"):
        StrategyCompatibility.model_validate(
            example(StrategyCompatibility).model_copy(update={"outcome": "resize"})
        )


@pytest.mark.parametrize("state", ["unknown", "conflict", "historical"])
def test_incomplete_mandatory_rule_is_preserved_but_denied(tmp_path, state):
    db = seeded(tmp_path / "rules.sqlite")
    base = example(RuleProposal)
    rule = base.rules[0].model_copy(update={"status": state, "parameters": None})
    uncertain = base.model_copy(update={"proposal_id": f"fixture-{state}", "rules": (rule,)})
    result = db.append(uncertain)
    assert result.status == "committed"
    request = example(RevisionRequest).model_copy(update={"proposal_digest": result.digest})
    assert db.revise(request, approved(request)).reason == "proposal_not_eligible"
    assert db.read(result.digest, RuleProposal).rules[0].status == state


@pytest.mark.parametrize("state", ["disabled", "not_applicable"])
def test_explicit_absence_is_distinct_from_unknown(state):
    base = example(RuleProposal).rules[0]
    with pytest.raises(ValueError, match="exact status"):
        RuleDefinition.model_validate(
            base.model_copy(
                update={"status": state, "parameters": None, "provider_consequence": "none"}
            )
        )
    status_evidence = base.evidence[0].model_copy(
        update={"field": "status", "assertion_digest": sha256(state.encode("ascii")).hexdigest()}
    )
    value = RuleDefinition.model_validate(
        base.model_copy(
            update={
                "status": state,
                "parameters": None,
                "provider_consequence": "none",
                "evidence": (status_evidence,),
            }
        )
    )
    assert not value.blocks_new_risk()
    with pytest.raises(ValueError, match="requires evidence"):
        RuleDefinition.model_validate(value.model_copy(update={"evidence": ()}))


def test_unsupported_registry_links_scope_and_provenance(tmp_path):
    db = seeded(tmp_path / "rules.sqlite")
    proposal = example(RuleProposal, "UnsupportedProposal")
    record = example(UnsupportedRule)
    assert db.append(record).reason == "unsupported_scope_mismatch"
    result = db.append(proposal)
    assert result.status == "committed"
    assert (
        db.append(record.model_copy(update={"family": "automation"})).reason
        == "unsupported_rule_not_in_proposal"
    )
    archived = db.append(record)
    assert archived.status == "committed"
    assert db.read(archived.digest, UnsupportedRule) == record
    request = example(RevisionRequest).model_copy(update={"proposal_digest": result.digest})
    assert db.revise(request, approved(request)).reason == "proposal_not_eligible"


def test_research_csv_preserves_raw_unknowns_and_cannot_publish(tmp_path):
    path = ROOT / "docs/research/PROP_FIRM_MASTER_RULES.csv"
    records = research_observations(path.read_bytes())
    assert len(records) == 146
    with path.open(encoding="utf-8", newline="") as stream:
        original = list(csv.DictReader(stream))
    assert [{item.column: item.value for item in r.cells} for r in records] == original
    assert all(not r.approved for r in records)
    assert any(cell.value == "unknown" for r in records for cell in r.cells)
    assert any(
        cell.column == "verification_status" and cell.value == "conflict"
        for r in records
        for cell in r.cells
    )
    db = seeded(tmp_path / "rules.sqlite")
    result = db.append(records[0])
    assert result.status == "committed"
    assert db.read(result.digest, ResearchObservation) == records[0]
    request = example(RevisionRequest).model_copy(update={"proposal_digest": result.digest})
    assert db.revise(request, approved(request)).reason == "proposal_not_eligible"


def test_source_cas_retransmission_and_capture_constraints(tmp_path):
    db = seeded(tmp_path / "rules.sqlite")
    source, capture = example(SourceRevision), example(Capture)
    assert db.append(source).status == "replayed"
    assert db.append(source.model_copy(update={"locale": "de"})).status == "conflict"
    assert db.append(capture.model_copy(update={"content_digest": "1" * 64})).status == "conflict"
    next_source = source.model_copy(update={"revision": 2, "predecessor": record_digest(source)})
    assert (
        db.append(next_source.model_copy(update={"predecessor": "0" * 64})).reason
        == "source_predecessor_mismatch"
    )
    assert db.append(next_source).status == "committed"
    assert (
        db.append(
            capture.model_copy(
                update={
                    "capture_id": "fixture-a",
                    "source_digest": record_digest(next_source),
                    "previous_capture": record_digest(capture),
                }
            )
        ).reason
        == "capture_predecessor_mismatch"
    )
    assert (
        db.append(
            capture.model_copy(
                update={
                    "capture_id": "fixture-b",
                    "received_at": NOW + DAY,
                }
            )
        ).reason
        == "capture_provenance_invalid"
    )


def test_source_authorization_and_field_capture_scope(tmp_path):
    db = seeded(tmp_path / "rules.sqlite")
    proposal = example(RuleProposal)
    assert (
        db.append(
            proposal.model_copy(update={"proposal_id": "foreign", "proposer": "unauthorized"})
        ).reason
        == "proposal_actor_or_time_invalid"
    )
    rule = proposal.rules[0]
    broken = tuple(ref.model_copy(update={"capture_digest": "0" * 64}) for ref in rule.evidence)
    assert (
        db.append(
            proposal.model_copy(
                update={
                    "proposal_id": "missing",
                    "rules": (rule.model_copy(update={"evidence": broken}),),
                }
            )
        ).reason
        == "missing_field_capture"
    )


@pytest.mark.parametrize("change", ["self", "stale", "early", "scope", "mismatch", "actor"])
def test_stale_unauthorized_or_mismatched_approval_denied(tmp_path, change):
    db = seeded(tmp_path / "rules.sqlite")
    request = example(RevisionRequest)
    approval = approved(request)
    fields = {
        "self": {"reviewer": request.proposer},
        "stale": {"issued_at": NOW - DAY, "expires_at": NOW},
        "early": {"issued_at": NOW + DAY, "expires_at": NOW + 2 * DAY},
        "scope": {"scope_digest": "0" * 64},
        "mismatch": {"request_digest": "0" * 64},
        "actor": {"reviewer": "unknown-reviewer"},
    }
    result = db.revise(request, approval.model_copy(update=fields[change]))
    assert (result.status, result.reason) == ("denied", "invalid_review_authority")
    assert len(db.audit_history()) == 3


def test_cohort_boundary_and_provider_effective_coverage(tmp_path):
    db = seeded(tmp_path / "rules.sqlite")
    original = example(RuleProposal)
    purchased = original.cohort.purchased.model_copy(update={"end": NOW})
    closes = original.provider_effective.model_copy(update={"end": NOW + DAY})
    proposal = original.model_copy(
        update={
            "proposal_id": "bounded",
            "cohort": original.cohort.model_copy(update={"purchased": purchased}),
            "provider_effective": closes,
        }
    )
    assert db.append(proposal).status == "committed"
    request = example(RevisionRequest)
    cutoff = request.model_copy(
        update={
            "binding": request.binding.model_copy(update={"purchased_at": NOW}),
            "proposal_digest": record_digest(proposal),
        }
    )
    assert db.revise(cutoff, approved(cutoff)).reason == "proposal_not_eligible"
    outside = request.model_copy(update={"proposal_digest": record_digest(proposal)})
    assert db.revise(outside, approved(outside)).reason == "proposal_not_eligible"
    covers = request.interval.model_copy(update={"start": NOW, "end": NOW + DAY})
    valid = outside.model_copy(update={"interval": covers})
    assert db.revise(valid, approved(valid)).status == "committed"


def test_cas_adjacent_intervals_immutable_history_and_replay(tmp_path):
    path = tmp_path / "rules.sqlite"
    clock = FixedClock()
    db = seeded(path, clock)
    request = example(RevisionRequest)
    first = db.revise(request, approved(request))
    assert first.status == "committed"
    assert db.read(first.digest, RuleRevision) == example(RuleRevision)
    assert (
        db.revise(request.model_copy(update={"rationale": "changed"}), approved(request)).status
        == "conflict"
    )
    overlap = follow(request, first.digest, NOW + DAY)
    assert db.revise(overlap, approved(overlap, "next")).reason == "effective_interval_overlap"
    wrong = follow(request, "0" * 64, NOW + 2 * DAY)
    assert db.revise(wrong, approved(wrong, "next")).reason == "predecessor_mismatch"
    adjacent = follow(request, first.digest, NOW + 2 * DAY)
    second = db.revise(adjacent, approved(adjacent, "next"))
    assert second.status == "committed"
    clock.at += DAY
    restarted = repository(path, clock)
    assert restarted.revise(request, approved(request)).status == "replayed"
    account = request.binding.account
    assert (
        restarted.historical(account, effective_at=NOW + DAY, known_at=NOW - DAY).status == "absent"
    )
    assert (
        restarted.historical(account, effective_at=NOW + DAY, known_at=NOW).revision.request
        == request
    )
    assert (
        restarted.historical(account, effective_at=NOW + 2 * DAY, known_at=NOW).revision.request
        == adjacent
    )
    assert [x.event for x in restarted.audit_history()][-2:] == ["publish", "publish"]


def test_synthetic_rollback_and_revocation_keep_original_record(tmp_path):
    clock = FixedClock()
    db = seeded(tmp_path / "rules.sqlite", clock)
    request = example(RevisionRequest)
    one = db.revise(request, approved(request))
    two_request = follow(request, one.digest, NOW + 2 * DAY)
    two = db.revise(two_request, approved(two_request, "a2"))
    assert two.status == "committed"
    clock.at = NOW + 3 * DAY
    rollback = follow(
        request,
        two.digest,
        clock.at,
        key="rollback",
        action="rollback",
        rollback_target=one.digest,
        proposal_digest=None,
    )
    three = db.revise(rollback, approved(rollback, "a3", clock.at))
    assert three.status == "committed"
    assert db.read(three.digest, RuleRevision).resolved_proposal == request.proposal_digest
    clock.at += DAY
    revoke = follow(
        request, three.digest, clock.at, key="revoke", action="revoke", proposal_digest=None
    )
    four = db.revise(revoke, approved(revoke, "a4", clock.at))
    assert four.status == "committed"
    account = request.binding.account
    assert db.historical(account, effective_at=clock.at, known_at=clock.at).status == "revoked"
    prior = db.historical(account, effective_at=clock.at, known_at=clock.at - DAY)
    assert prior.status == "recorded" and prior.revision.request.action == "rollback"
    assert not db.read(one.digest, RuleRevision).authorizes_new_risk


def test_revocation_can_cancel_pending_schedule_without_rewriting_history(tmp_path):
    db = seeded(tmp_path / "rules.sqlite")
    request = example(RevisionRequest)
    first = db.revise(request, approved(request))
    revoke = follow(request, first.digest, NOW, key="revoke", action="revoke", proposal_digest=None)
    assert db.revise(revoke, approved(revoke, "a2")).status == "committed"
    lookup = db.historical(request.binding.account, effective_at=NOW + DAY, known_at=NOW)
    assert lookup.status == "revoked"
    assert db.read(first.digest, RuleRevision).request == request


@pytest.mark.parametrize("table", ["records", "revisions", "audit"])
def test_atomic_failure_no_partial_authority(tmp_path, table):
    path = tmp_path / "rules.sqlite"
    db = seeded(path)
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        connection.execute(
            f"CREATE TRIGGER fixture_fail BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT, 'fixture'); END"
        )
    request = example(RevisionRequest)
    assert db.revise(request, approved(request)).status == "unknown"
    restarted = repository(path)
    assert (
        restarted.historical(request.binding.account, effective_at=NOW + DAY, known_at=NOW).status
        == "absent"
    )
    assert restarted.read(record_digest(approved(request)), ReviewApproval) is None
    assert len(restarted.audit_history()) == 3


def test_busy_and_version_unknown_fail_closed(tmp_path):
    path = tmp_path / "rules.sqlite"
    db = seeded(path)
    request = example(RevisionRequest)
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        assert db.revise(request, approved(request)).status == "busy"
        connection.execute("ROLLBACK")
        connection.execute("PRAGMA user_version=2")
    assert db.revise(request, approved(request)).status == "unknown"
    assert (
        db.historical(request.binding.account, effective_at=NOW + DAY, known_at=NOW).status
        == "unavailable"
    )


@pytest.mark.parametrize("when, status", [("before", "absent"), ("after", "recorded")])
def test_process_restart_commit_boundary(tmp_path, when, status):
    path = tmp_path / "rules.sqlite"
    seeded(path)
    outcome = subprocess.run(
        [sys.executable, "-I", "-B", __file__, "--exit-fixture", when, str(path)],
        capture_output=True,
        check=False,
        timeout=25,
    )
    assert outcome.returncode == 77, outcome.stderr
    request = example(RevisionRequest)
    db = repository(path)
    assert (
        db.historical(request.binding.account, effective_at=NOW + DAY, known_at=NOW).status
        == status
    )
    assert len(db.audit_history()) == (4 if when == "after" else 3)


def exit_before_or_after_commit(when, path):
    normal = storage._commit

    def stop(connection):
        if when == "after":
            normal(connection)
        os._exit(77)

    storage._commit = stop
    req = example(RevisionRequest)
    repository(path).revise(req, approved(req))
    raise RuntimeError("Fixture did not reach the commit boundary")


if __name__ == "__main__":
    if sys.argv[1:2] != ["--exit-fixture"]:
        raise SystemExit("Test fixtures only")
    exit_before_or_after_commit(sys.argv[2], Path(sys.argv[3]))
