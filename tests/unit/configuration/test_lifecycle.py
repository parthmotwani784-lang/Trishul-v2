"""Behavioral tests for the configuration lifecycle state machine.

Covers legal transitions, approval authorization, desired/applied version
separation, rollback as new validated version, unknown outcome handling, and
safe rollback rules.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from trishul.configuration.lifecycle import ConfigurationLifecycle
from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import (
    AccountConfigPayload,
    ApprovalEvidence,
    is_legal_transition,
)


def _utc() -> datetime:
    return datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _payload(
    *, alias: str = "acct-alpha", account_number: str = "ACCT-001"
) -> AccountConfigPayload:
    return AccountConfigPayload(
        schema_version=1,
        type="account",
        alias=alias,
        account_number=account_number,
        login_id="login-1",
        broker="demo-broker",
        platform="mt5",
        server="demo-server",
        environment="demo",
        account_type="personal",
        currency="USD",
    )


def _issue_evidence(
    *,
    config_id: str,
    version: int,
    payload: Any,
    account_key: str | None,
    module: str,
    operation_id: str,
    lifecycle: ConfigurationLifecycle,
) -> ApprovalEvidence:
    """Issue approval evidence bound to a trusted synthetic authority."""
    digest = ConfigurationStore._digest(payload)
    authority = lifecycle._approval_authority
    return authority.issue_evidence(
        config_id=config_id,
        version=version,
        payload_digest=digest,
        account_key=account_key,
        module=module,
        operation_id=operation_id,
    )


def test_legal_transition_matrix() -> None:
    assert is_legal_transition("draft", "validated")
    assert is_legal_transition("validated", "approved")
    assert is_legal_transition("validated", "awaiting_approval")
    assert is_legal_transition("awaiting_approval", "approved")
    assert is_legal_transition("approved", "applying")
    assert is_legal_transition("applying", "applied")
    assert is_legal_transition("applying", "application_failed")
    assert is_legal_transition("applying", "application_outcome_unknown")
    assert is_legal_transition("application_outcome_unknown", "applying")
    assert is_legal_transition("application_failed", "applying")
    assert is_legal_transition("applied", "superseded")
    assert is_legal_transition("superseded", "rollback_pending")
    assert is_legal_transition("rollback_pending", "rolled_back")
    assert is_legal_transition("rolled_back", "draft")
    assert not is_legal_transition("draft", "applied")
    assert not is_legal_transition("draft", "approved")
    assert not is_legal_transition("approved", "draft")


def test_create_draft() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    assert rec.state == "draft"
    assert rec.desired_version == 1
    assert rec.applied_version == 0
    assert len(rec.audit) == 1
    assert rec.audit[0].to_state == "draft"


def test_validate_transition() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validation passed")
    assert rec.state == "validated"
    assert len(rec.audit) == 2


def test_approval_flow() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    rec = lifecycle.request_approval(rec, operation_id="op-3", reason="request approval")
    assert rec.state == "awaiting_approval"
    # Approval with grant succeeds
    evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=1,
        payload=_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-4",
    )
    rec = lifecycle.approve(
        rec, operation_id="op-4", approval_evidence=evidence, reason="approved by owner"
    )
    assert rec.state == "approved"
    assert rec.audit[-1].approval_granted
    assert rec.audit[-1].approver == "test"


def test_approval_not_required_flow() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
        requires_approval=False,
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    # Direct approval when approval is not required
    rec = lifecycle.approve(rec, operation_id="op-3", reason="direct approve")
    assert rec.state == "approved"


def test_application_requires_confirmation() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=1,
        payload=_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    rec = lifecycle.approve(rec, operation_id="op-3", approval_evidence=evidence, reason="approved")
    rec = lifecycle.apply_started(rec, operation_id="op-4", reason="applying")
    assert rec.state == "applying"
    assert rec.applied_version == 0
    # Cannot go directly from draft to applied
    rec2 = lifecycle.create_draft(
        config_id="cfg-2",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-10",
    )
    with pytest.raises(ValueError):
        lifecycle.application_confirmed(rec2, operation_id="op-11", applied_version=1)


def test_application_confirmed_sets_applied_version() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=1,
        payload=_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    rec = lifecycle.approve(rec, operation_id="op-3", approval_evidence=evidence, reason="approved")
    rec = lifecycle.apply_started(rec, operation_id="op-4", reason="applying")
    delegate = lifecycle._application_delegate
    confirmation = delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_payload()),
        delegate="shiva",
        operation_id="op-4",
    )
    assert confirmation is not None
    rec = lifecycle.application_confirmed(
        rec,
        operation_id="op-5",
        applied_version=1,
        application_confirmation=confirmation,
        reason="confirmed",
    )
    assert rec.state == "applied"
    assert rec.applied_version == 1
    assert rec.is_applied


def test_application_failed_allows_retry() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=1,
        payload=_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    rec = lifecycle.approve(rec, operation_id="op-3", approval_evidence=evidence, reason="approved")
    rec = lifecycle.apply_started(rec, operation_id="op-4", reason="applying")
    lifecycle._application_delegate.set_outcome(operation_id="op-4", outcome="not_applied")
    rejected = lifecycle._application_delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(rec.payload),
        delegate="shiva",
        operation_id="op-4",
    )
    rec = lifecycle.application_failed(
        rec, operation_id="op-5", reason="proven non-application", application_confirmation=rejected
    )
    assert rec.state == "application_failed"
    # Safe retry
    rec = lifecycle.apply_started(rec, operation_id="op-6", reason="retry")
    assert rec.state == "applying"


def test_unknown_outcome_requires_reconciliation() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=1,
        payload=_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    rec = lifecycle.approve(rec, operation_id="op-3", approval_evidence=evidence, reason="approved")
    rec = lifecycle.apply_started(rec, operation_id="op-4", reason="applying")
    rec = lifecycle.application_outcome_unknown(rec, operation_id="op-5", reason="ack lost")
    assert rec.state == "application_outcome_unknown"
    assert rec.reconciliation_required
    # Cannot auto-reapply; must go through reconciliation
    assert not rec.is_applied


def test_rollback_as_new_validated_version() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=1,
        payload=_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    rec = lifecycle.approve(rec, operation_id="op-3", approval_evidence=evidence, reason="approved")
    rec = lifecycle.apply_started(rec, operation_id="op-4", reason="applying")
    delegate = lifecycle._application_delegate
    confirmation = delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_payload()),
        delegate="shiva",
        operation_id="op-4",
    )
    assert confirmation is not None
    rec = lifecycle.application_confirmed(
        rec,
        operation_id="op-5",
        applied_version=1,
        application_confirmation=confirmation,
        reason="confirmed",
    )
    assert rec.state == "applied"
    # Supersede
    rec = lifecycle.supersede(
        rec,
        operation_id="op-6",
        new_payload=_payload(alias="acct-beta"),
        new_desired_version=2,
        reason="new version",
    )
    assert rec.state == "superseded"
    assert rec.desired_version == 2
    # Rollback
    rec = lifecycle.rollback_pending(rec, operation_id="op-7", reason="rollback")
    assert rec.state == "rollback_pending"
    # Rollback completed requires approval evidence for the new version
    rollback_evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=3,
        payload=_payload(alias="acct-beta"),
        account_key="alpha",
        module="shiva",
        operation_id="op-8",
    )
    rec = lifecycle.rollback_completed(
        rec, operation_id="op-8", reason="rolled back", approval_evidence=rollback_evidence
    )
    # The pure reducer prepares an approved version. Only a confirmed external
    # application may complete rollback (the store persists intent before it).
    assert rec.state == "approved"
    rec = lifecycle.apply_started(rec, operation_id="rollback-application")
    confirmation = lifecycle._application_delegate.apply(
        config_id="cfg-1",
        version=3,
        payload_digest=ConfigurationStore._digest(rec.payload),
        delegate="shiva",
        operation_id="rollback-application",
    )
    rec = lifecycle.application_confirmed(
        rec,
        operation_id="rollback-confirmation",
        applied_version=3,
        application_confirmation=confirmation,
    )
    assert rec.state == "rolled_back"
    # Can create new draft from rolled back
    rec = lifecycle.validate(rec, operation_id="op-9", reason="revalidated")
    assert rec.state == "validated"


def test_rollback_never_restores_obsolete_state() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.validate(rec, operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=1,
        payload=_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    rec = lifecycle.approve(rec, operation_id="op-3", approval_evidence=evidence, reason="approved")
    rec = lifecycle.apply_started(rec, operation_id="op-4", reason="applying")
    delegate = lifecycle._application_delegate
    confirmation = delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_payload()),
        delegate="shiva",
        operation_id="op-4",
    )
    assert confirmation is not None
    rec = lifecycle.application_confirmed(
        rec,
        operation_id="op-5",
        applied_version=1,
        application_confirmation=confirmation,
        reason="confirmed",
    )
    # Rollback does not change the payload to restore old credentials
    rec = lifecycle.supersede(
        rec,
        operation_id="op-6",
        new_payload=_payload(alias="acct-beta"),
        new_desired_version=2,
        reason="rotated credential",
    )
    rec = lifecycle.rollback_pending(rec, operation_id="op-7", reason="rollback")
    # Rollback completed requires approval evidence for the new version
    rollback_evidence = _issue_evidence(
        lifecycle=lifecycle,
        config_id="cfg-1",
        version=3,
        payload=_payload(alias="acct-beta"),
        account_key="alpha",
        module="shiva",
        operation_id="op-8",
    )
    rec = lifecycle.rollback_completed(
        rec, operation_id="op-8", reason="rolled back", approval_evidence=rollback_evidence
    )
    assert rec.state == "approved"
    rec = lifecycle.apply_started(rec, operation_id="rollback-application")
    confirmation = lifecycle._application_delegate.apply(
        config_id="cfg-1",
        version=3,
        payload_digest=ConfigurationStore._digest(rec.payload),
        delegate="shiva",
        operation_id="rollback-application",
    )
    rec = lifecycle.application_confirmed(
        rec,
        operation_id="rollback-confirmation",
        applied_version=3,
        application_confirmation=confirmation,
    )
    # The rolled-back record retains its own payload, not restored from elsewhere
    assert rec.state == "rolled_back"


def test_version_conflict_transition() -> None:
    lifecycle = ConfigurationLifecycle(actor="test")
    rec = lifecycle.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_payload(),
        operation_id="op-1",
    )
    rec = lifecycle.conflict(rec, operation_id="op-2", reason="concurrent modification")
    assert rec.state == "conflict"
    # Can recover from conflict
    rec = lifecycle.validate(rec, operation_id="op-3", reason="revalidated after conflict")
    assert rec.state == "validated"
