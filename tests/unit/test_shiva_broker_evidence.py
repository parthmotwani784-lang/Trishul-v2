"""Behavioral tests for broker evidence correlation and operation identity."""

from __future__ import annotations

import pytest

from trishul.contracts.execution import ExecutionReport
from trishul.shiva.broker_evidence import (
    OperationIdentity,
    broker_event_key,
    classify_evidence,
    is_ambiguous_correlation,
    operation_identity_digest,
    proven_no_dispatch,
    same_intent_scope,
    uncertain_dispatch,
)

from _phase1_common import FIXED_AT, accepted, make_account, make_intent, unknown_report


def _mutated(report: ExecutionReport, **fields) -> ExecutionReport:
    return ExecutionReport.model_validate(report.model_dump(mode="json") | fields)


def test_operation_identity_binds_account_intent_kind_target():
    account = make_account()
    ident = OperationIdentity(
        kind="submit",
        account=account,
        session_id="sess-1",
        intent_id="intent-1",
        target="ticket-1",
        parameters_digest="p" * 64,
        authorization_digest="a" * 64,
    )
    assert ident.dedup_key == (
        OperationIdentity(account=account, session_id="sess-1", intent_id="intent-1",
                          target="ticket-1", kind="submit",
                          parameters_digest="p" * 64, authorization_digest="a" * 64).account_key,
        "intent-1",
        "submit",
        "ticket-1",
    )
    assert operation_identity_digest(ident) == operation_identity_digest(ident)


def test_operation_identity_conflicting_params_produce_different_digest():
    account = make_account()
    a = OperationIdentity(
        kind="submit", account=account, session_id="sess-1", intent_id="intent-1",
        target="ticket-1", parameters_digest="p" * 64, authorization_digest="a" * 64,
    )
    b = OperationIdentity(
        kind="submit", account=account, session_id="sess-1", intent_id="intent-1",
        target="ticket-1", parameters_digest="q" * 64, authorization_digest="a" * 64,
    )
    assert operation_identity_digest(a) != operation_identity_digest(b)


def test_same_intent_scope_matches_validated_fields():
    intent = make_intent()
    report = accepted(intent, at=FIXED_AT)
    assert same_intent_scope(report, intent) is True
    other = make_intent(intent_id="intent-2")
    assert same_intent_scope(report, other) is False


def test_broker_event_key_is_account_scoped():
    intent = make_intent()
    report = accepted(intent, at=FIXED_AT)
    assert broker_event_key(report) == (report.session.account, "evt-1")
    assert broker_event_key(unknown_report(intent, at=FIXED_AT)) is None


def test_classify_evidence_duplicate_is_authoritative():
    intent = make_intent()
    report = accepted(intent, at=FIXED_AT)
    assert classify_evidence(report, report) == "authoritative"


def test_classify_evidence_conflicting_stays_unresolved():
    intent = make_intent()
    report = accepted(intent, at=FIXED_AT)
    conflicting = _mutated(report, status="rejected")
    assert classify_evidence(report, conflicting) == "conflicting"


def test_classify_evidence_absent_is_unavailable_not_proven_no_dispatch():
    assert classify_evidence(None, accepted(make_intent(), at=FIXED_AT)) == "unavailable"


def test_multiple_matches_are_ambiguous_and_not_auto_resolved():
    intent = make_intent()
    reports = [accepted(intent, at=FIXED_AT), accepted(intent, at=FIXED_AT)]
    assert is_ambiguous_correlation(reports) is True
    assert is_ambiguous_correlation([reports[0]]) is False


def test_proven_no_dispatch_requires_both_absences():
    assert proven_no_dispatch([], []) is True
    assert proven_no_dispatch([accepted(make_intent(), at=FIXED_AT)], []) is False
    assert proven_no_dispatch([], ["ticket-1"]) is False


def test_uncertain_dispatch_when_any_evidence_exists():
    assert uncertain_dispatch([], []) is False
    assert uncertain_dispatch([accepted(make_intent(), at=FIXED_AT)], []) is True
    assert uncertain_dispatch([], ["ticket-1"]) is True
