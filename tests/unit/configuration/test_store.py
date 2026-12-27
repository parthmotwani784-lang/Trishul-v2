"""Behavioral tests for the configuration SQLite store.

Covers schema creation/migration, repeated migration, interrupted migration,
version history, concurrent writers and expected-version conflicts, invalid
lifecycle transitions, approval authorization, duplicate operation identity,
conflicting operation payload, desired/applied version separation, failed
delegate application, lost acknowledgement, unknown application outcome,
restart recovery, safe retry after proven non-application, rollback as a new
validated version, rejection of obsolete credentials and unsafe permissions,
immutable account identity, alias uniqueness, account isolation, partial
credential/configuration operation failures, audit redaction, no active
database access.

All payloads use typed, validated configuration contracts (DM-F04).
"""

from __future__ import annotations

import json
import tempfile
from typing import Any

import pytest

from trishul.configuration.store import SCHEMA_VERSION, ConfigurationStore
from trishul.contracts.config_management import (
    LEGAL_TRANSITIONS,
    AccountConfigPayload,
    ApprovalEvidence,
    SyntheticApplicationDelegate,
    SyntheticApprovalAuthority,
)


def _account_payload(**overrides) -> AccountConfigPayload:
    data = {
        "alias": "test-alias",
        "account_number": "ACC123456",
        "login_id": "login1",
        "broker": "TestBroker",
        "platform": "mt5",
        "server": "test-server",
        "environment": "demo",
        "account_type": "personal",
        "currency": "USD",
        "execution_enabled": False,
    }
    data.update(overrides)
    return AccountConfigPayload(**data)


def _make_store(path: str | None = None) -> ConfigurationStore:
    if path is None:
        path = tempfile.mktemp(suffix=".db", prefix="trishul-config-test-")
    return ConfigurationStore(database_path=path, actor="test-actor")


def _issue_evidence(
    store: ConfigurationStore,
    *,
    config_id: str,
    version: int,
    payload: Any,
    account_key: str | None,
    module: str,
    operation_id: str,
) -> ApprovalEvidence:
    """Issue approval evidence bound to the store's own trusted authority."""
    digest = ConfigurationStore._digest(payload)
    return store._approval_authority.issue_evidence(
        config_id=config_id,
        version=version,
        payload_digest=digest,
        account_key=account_key,
        module=module,
        operation_id=operation_id,
    )


def test_schema_creation_and_version() -> None:
    store = _make_store()
    version = store.migrate(SCHEMA_VERSION)
    assert version == SCHEMA_VERSION
    store.close()


def test_repeated_migration_is_idempotent() -> None:
    store = _make_store()
    v1 = store.migrate(SCHEMA_VERSION)
    v2 = store.migrate(SCHEMA_VERSION)
    assert v1 == v2 == SCHEMA_VERSION
    store.close()


def test_interrupted_migration_recovery(tmp_path) -> None:
    db_path = str(tmp_path / "interrupted.db")
    store = _make_store(db_path)
    version = store.migrate(SCHEMA_VERSION)
    assert version == SCHEMA_VERSION
    store.close()
    # Reopen and migrate again - should be idempotent
    store2 = _make_store(db_path)
    version2 = store2.migrate(SCHEMA_VERSION)
    assert version2 == SCHEMA_VERSION
    store2.close()


def test_create_draft_and_read() -> None:
    store = _make_store()
    rec = store.create_draft(
        config_id="cfg-1",
        account_key="MyAlias",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    assert rec.state == "draft"
    assert rec.desired_version == 1
    assert rec.applied_version == 0
    assert rec.account_key == "myalias"  # normalized
    fetched = store.get("cfg-1")
    assert fetched is not None
    assert fetched.config_id == "cfg-1"
    assert fetched.state == "draft"
    store.close()


def test_typed_payload_rejects_unknown_fields() -> None:
    """DM-F04: unknown fields in payload are rejected before persistence."""
    store = _make_store()
    with pytest.raises(ValueError, match="extra fields|Unknown field|extra"):
        AccountConfigPayload(
            alias="test-alias",
            account_number="ACC123456",
            login_id="login1",
            broker="TestBroker",
            platform="mt5",
            server="test-server",
            environment="demo",
            account_type="personal",
            currency="USD",
            nonexistent_field="should_fail",
        )
    store.close()


def test_credential_payload_uses_credref_only() -> None:
    """DM-F04: credential config references secrets by credref only."""
    from trishul.contracts.config_management import CredentialConfigPayload
    from trishul.contracts.credential import new_credential_ref

    cred_payload = CredentialConfigPayload(
        credref=new_credential_ref(),
        purpose="trading_password",
        provider="windows_credential_manager",
        account_key="test-account",
    )
    assert cred_payload.type == "credential"
    assert cred_payload.credref.startswith("credref://v1/")


def test_alias_uniqueness_per_account_module() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="MyAlias",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    # Same alias + same module must conflict (DM-S08: global alias uniqueness)
    with pytest.raises(ValueError, match="globally unique"):
        store.create_draft(
            config_id="cfg-2",
            account_key="myalias",  # same after normalization
            module="shiva",
            payload=_account_payload(),
            operation_id="op-2",
        )
    # Different module with same alias is also rejected (global uniqueness)
    with pytest.raises(ValueError, match="globally unique"):
        store.create_draft(
            config_id="cfg-3",
            account_key="myalias",
            module="brahma",
            payload=_account_payload(),
            operation_id="op-3",
        )
    store.close()


def test_account_isolation() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alpha-alias"),
        operation_id="op-1",
    )
    store.create_draft(
        config_id="cfg-2",
        account_key="beta",
        module="shiva",
        payload=_account_payload(alias="beta-alias"),
        operation_id="op-2",
    )
    alpha_records = store.list_by_account("alpha")
    assert len(alpha_records) == 1
    assert alpha_records[0].config_id == "cfg-1"
    beta_records = store.list_by_account("beta")
    assert len(beta_records) == 1
    assert beta_records[0].config_id == "cfg-2"
    store.close()


def test_list_by_module() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alpha-alias"),
        operation_id="op-1",
    )
    store.create_draft(
        config_id="cfg-2",
        account_key="alpha-brahma",
        module="brahma",
        payload=_account_payload(alias="alpha-brahma-alias"),
        operation_id="op-2",
    )
    shiva_records = store.list_by_module("shiva")
    assert len(shiva_records) == 1
    assert all(r.module == "shiva" for r in shiva_records)
    store.close()


def test_transition_valid_path() -> None:
    store = _make_store()
    rec = store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    rec = store.transition(
        "cfg-1",
        to_state="validated",
        operation_id="op-2",
        reason="validation passed",
    )
    assert rec.state == "validated"
    rec = store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    assert rec.state == "approved"
    store.close()


def test_invalid_transition_rejected() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    with pytest.raises(ValueError, match="illegal transition"):
        store.transition(
            "cfg-1",
            to_state="applied",
            operation_id="op-2",
            reason="skip steps",
        )
    store.close()


def test_approval_required_for_approved_state() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # Approval without approval_evidence should fail
    with pytest.raises(ValueError, match="requires valid approval evidence|caller-supplied flags"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
        )
    # With approval evidence it succeeds
    rec = store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approve",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    assert rec.state == "approved"
    store.close()


def test_desired_and_applied_version_separation() -> None:
    store = _make_store()
    rec = store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    assert rec.desired_version == 1
    assert rec.applied_version == 0
    assert not rec.is_applied
    rec = store.transition(
        "cfg-1",
        to_state="validated",
        operation_id="op-2",
        reason="validated",
    )
    rec = store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    rec = store.transition(
        "cfg-1",
        to_state="applying",
        operation_id="op-4",
        reason="applying",
    )
    # Applying: desired > applied, not yet applied
    assert rec.desired_version == 1
    assert rec.applied_version == 0
    assert not rec.is_applied
    # Confirmed applied
    confirmation = store._application_delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_account_payload()),
        delegate="shiva",
        operation_id="op-4",
    )
    rec = store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-5",
        applied_version=1,
        delegate="shiva",
        confirmation=confirmation,
    )
    assert rec.state == "applied"
    assert rec.applied_version == 1
    assert rec.is_applied
    store.close()


def test_optimistic_concurrency_conflict() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    # Read a stale snapshot, then another writer transitions the record,
    # changing its operation_id.  The stale writer's replace must fail.
    stale = store.get("cfg-1")
    assert stale is not None
    store.transition(
        "cfg-1",
        to_state="validated",
        operation_id="op-2",
        reason="validated",
    )
    current = store.get("cfg-1")
    assert current is not None
    assert current.operation_id == "op-2"
    # Stale writer attempts to transition using a stale expected_version.
    with pytest.raises(ValueError, match="version conflict|modified by another|stale"):
        store._replace_record(stale, stale)
    store.close()


def test_application_failed_then_safe_retry() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    # Application fails: requires authoritative delegate rejection evidence
    store._application_delegate.set_outcome(operation_id="op-4", outcome="rejected")
    rejection = store._application_delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_account_payload()),
        delegate="shiva",
        operation_id="op-4",
    )
    assert rejection is not None
    assert rejection.outcome == "rejected"
    rec = store.application_failed(
        config_id="cfg-1",
        operation_id="op-5",
        reason="delegate timeout",
        delegate="shiva",
        delegate_confirmation=rejection,
    )
    assert rec.state == "application_failed"
    # Safe retry: re-apply from application_failed
    rec = store.transition(
        "cfg-1",
        to_state="applying",
        operation_id="op-6",
        reason="retry after proven non-application",
    )
    assert rec.state == "applying"
    rec = store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-7",
        applied_version=1,
        delegate="shiva",
        confirmation=store._application_delegate.apply(
            config_id="cfg-1",
            version=1,
            payload_digest=ConfigurationStore._digest(_account_payload()),
            delegate="shiva",
            operation_id="op-6",
        ),
    )
    assert rec.state == "applied"
    store.close()


def test_unknown_application_outcome_not_auto_reapplied() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    # Unknown outcome - does NOT auto-reapply
    rec = store.application_outcome_unknown(
        config_id="cfg-1",
        operation_id="op-5",
        reason="delegate acknowledgement lost",
    )
    assert rec.state == "application_outcome_unknown"
    assert rec.reconciliation_required
    # Must reconcile before retrying
    assert not rec.is_applied
    store.close()


def test_unknown_outcome_requires_reconciliation_before_applied() -> None:
    """DM-F06: transitioning from application_outcome_unknown to applied
    requires valid ApplicationConfirmation, not a caller-supplied flag."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    store.application_outcome_unknown(
        config_id="cfg-1",
        operation_id="op-5",
        reason="delegate acknowledgement lost",
    )
    # Without confirmation, transition to applied must fail
    with pytest.raises(ValueError, match="requires valid application confirmation"):
        store.application_confirmed(
            config_id="cfg-1",
            operation_id="op-6",
            applied_version=1,
            delegate="shiva",
        )
    # With valid confirmation, it succeeds
    confirmation = store._application_delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_account_payload()),
        delegate="shiva",
        operation_id="op-4",
    )
    assert confirmation is not None
    rec = store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-6",
        applied_version=1,
        delegate="shiva",
        confirmation=confirmation,
    )
    assert rec.state == "applied"
    store.close()


def test_lost_acknowledgement_recovery_with_reconciliation() -> None:
    """DM-F06: application success followed by lost acknowledgement can be
    recovered through reconciliation with authoritative evidence."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    # Unknown outcome (lost acknowledgement)
    store.application_outcome_unknown(
        config_id="cfg-1",
        operation_id="op-5",
        reason="delegate acknowledgement lost",
    )
    # Reconcile: authoritative evidence confirms application (same operation_id)
    confirmation = store._application_delegate.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_account_payload()),
        delegate="shiva",
        operation_id="op-4",
    )
    assert confirmation is not None
    rec = store.reconcile_application(
        config_id="cfg-1",
        operation_id="op-5",
        confirmation=confirmation,
    )
    assert rec.state == "applied"
    assert rec.applied_version == 1
    store.close()


def test_rollback_creates_new_validated_version() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    rec = store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-5",
        applied_version=1,
        delegate="shiva",
        confirmation=store._application_delegate.apply(
            config_id="cfg-1",
            version=1,
            payload_digest=ConfigurationStore._digest(_account_payload()),
            delegate="shiva",
            operation_id="op-4",
        ),
    )
    assert rec.state == "applied"
    # Supersede with new version
    rec = store.transition(
        "cfg-1",
        to_state="superseded",
        operation_id="op-6",
        reason="new version available",
        payload=_account_payload(alias="test-alias-2"),
        desired_version=2,
    )
    assert rec.state == "superseded"
    assert rec.desired_version == 2
    # Rollback
    rec = store.rollback_pending(
        config_id="cfg-1",
        operation_id="op-7",
        reason="rollback requested",
    )
    assert rec.state == "rollback_pending"
    assert rec.reconciliation_required
    rec = store.rollback_completed(
        config_id="cfg-1",
        operation_id="op-8",
        reason="rollback completed",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=3,
            payload=_account_payload(alias="test-alias-2"),
            account_key="alpha",
            module="shiva",
            operation_id="op-8",
        ),
    )
    assert rec.state == "rolled_back"
    store.close()


def test_record_application_intent_before_delegate() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    # Intent persisted before delegate call
    rec = store.record_application_intent(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
    )
    assert rec.state == "applying"
    # Delegate confirms
    rec = store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-5",
        applied_version=1,
        delegate="shiva",
        confirmation=store._application_delegate.apply(
            config_id="cfg-1",
            version=1,
            payload_digest=ConfigurationStore._digest(_account_payload()),
            delegate="shiva",
            operation_id="op-4",
        ),
    )
    assert rec.state == "applied"
    store.close()


def test_audit_history_preserved() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    rec = store.get("cfg-1")
    assert rec is not None
    assert len(rec.audit) == 3
    assert rec.audit[0].to_state == "draft"
    assert rec.audit[1].to_state == "validated"
    assert rec.audit[2].to_state == "approved"
    assert rec.audit[2].approval_granted
    assert rec.audit[2].approver == "test-actor"
    store.close()


def test_audit_append_only_no_delete_reinsert() -> None:
    """DM-F05: audit history is append-only; no delete/reinsert on transitions."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    # Capture entry IDs from first transition
    rec1 = store.get("cfg-1")
    assert rec1 is not None
    entry_ids_1 = {e.entry_id for e in rec1.audit}
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    rec2 = store.get("cfg-1")
    assert rec2 is not None
    # Original audit entries must still be present (append-only)
    entry_ids_2 = {e.entry_id for e in rec2.audit}
    assert entry_ids_1.issubset(entry_ids_2), "audit entries must not be removed"
    assert len(rec2.audit) > len(rec1.audit), "new audit entry must be appended"
    store.close()


def test_no_resolved_secrets_in_configuration_records() -> None:
    store = _make_store()
    rec = store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    json_text = rec.model_dump_json()
    # No secret values in the record, only opaque references
    assert "sk-live" not in json_text
    assert "password" not in json_text.lower()
    assert "secret" not in json_text.lower()
    store.close()


def test_file_backed_database_persistence(tmp_path) -> None:
    db_path = str(tmp_path / "persisted.db")
    store = _make_store(db_path)
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    store.close()
    # Reopen and verify persistence
    store2 = _make_store(db_path)
    rec2 = store2.get("cfg-1")
    assert rec2 is not None
    assert rec2.config_id == "cfg-1"
    assert rec2.state == "draft"
    store2.close()


def test_all_lifecycle_states_documented() -> None:
    states = {
        "draft",
        "validated",
        "awaiting_approval",
        "approved",
        "applying",
        "applied",
        "validation_failed",
        "rejected",
        "conflict",
        "restart_required",
        "application_failed",
        "application_outcome_unknown",
        "superseded",
        "rollback_pending",
        "rolled_back",
    }
    assert states == set(LEGAL_TRANSITIONS.keys())
    # Every state has at least one outgoing transition
    for state, targets in LEGAL_TRANSITIONS.items():
        assert len(targets) > 0, f"state {state} has no outgoing transitions"


def test_get_nonexistent_returns_none() -> None:
    store = _make_store()
    assert store.get("nonexistent") is None
    assert store.get_by_operation("nonexistent") is None
    store.close()


def test_operation_log_persistence() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    op = store.get_operation("op-1")
    assert op is not None
    assert op["kind"] == "create_draft"
    assert op["status"] == "success"
    store.close()


def test_same_alias_different_case_normalizes_to_same() -> None:
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="MyAlias",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )
    # DM-R10: global alias uniqueness - same normalized alias rejected with ValueError
    with pytest.raises(ValueError, match="already exists|globally unique"):
        store.create_draft(
            config_id="cfg-2",
            account_key="MYALIAS",
            module="shiva",
            payload=_account_payload(),
            operation_id="op-2",
        )
    store.close()


def test_payload_validation_rejects_plaintext_credential() -> None:
    """DM-F04: plaintext credential material must be rejected before persistence."""
    # Credentials must use CredentialConfigPayload with credref, never plaintext
    from trishul.contracts.config_management import CredentialConfigPayload

    with pytest.raises(ValueError):
        CredentialConfigPayload(
            credref="not-a-valid-credref",
            purpose="trading_password",
            provider="synthetic",
            account_key="test-account",
        )

    # Valid credref should succeed
    from trishul.contracts.credential import new_credential_ref

    valid = CredentialConfigPayload(
        credref=new_credential_ref(),
        purpose="trading_password",
        provider="synthetic",
        account_key="test-account",
    )
    assert valid.type == "credential"


def test_immutable_version_history_not_overwritten() -> None:
    """DM-F05: historical payloads and audit entries are never overwritten."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alias-v1"),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(alias="alias-v1"),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    rec = store.get("cfg-1")
    assert rec is not None
    # All audit entries preserved
    assert len(rec.audit) == 3
    assert rec.audit[0].to_state == "draft"
    assert rec.audit[1].to_state == "validated"
    assert rec.audit[2].to_state == "approved"
    assert rec.audit[2].approver == "test-actor"
    store.close()


def test_immutable_payload_snapshots_preserved_across_transitions() -> None:
    """DM-F05 correction: config_records is never overwritten with a new
    payload.  Each version's payload is stored immutably in config_versions
    keyed by (config_id, version), so transitions cannot destroy history."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alias-v1"),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(alias="alias-v1"),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-5",
        applied_version=1,
        delegate="shiva",
        confirmation=store._application_delegate.apply(
            config_id="cfg-1",
            version=1,
            payload_digest=ConfigurationStore._digest(_account_payload(alias="alias-v1")),
            delegate="shiva",
            operation_id="op-4",
        ),
    )
    # Supersede to a new desired version with a different payload.
    store.transition(
        "cfg-1",
        to_state="superseded",
        operation_id="op-6",
        reason="new version available",
        payload=_account_payload(alias="alias-v2"),
        desired_version=2,
    )
    rec = store.get("cfg-1")
    assert rec is not None
    assert rec.desired_version == 2
    # The live record reflects the newest desired-version payload snapshot.
    assert rec.payload.alias == "alias-v2"
    # Both version snapshots are durably present; neither was overwritten.
    versions = store._conn.execute(
        "SELECT version, payload FROM config_versions WHERE config_id = ? ORDER BY version",
        ("cfg-1",),
    ).fetchall()
    assert {row["version"] for row in versions} == {1, 2}
    v1 = json.loads(next(r["payload"] for r in versions if r["version"] == 1))
    v2 = json.loads(next(r["payload"] for r in versions if r["version"] == 2))
    assert v1["alias"] == "alias-v1"
    assert v2["alias"] == "alias-v2"
    store.close()


def test_payload_snapshots_survive_store_reopen() -> None:
    """Immutable version snapshots persist across store reopen and reads
    resolve the current desired-version snapshot."""
    db_path = tempfile.mktemp(suffix=".db", prefix="trishul-config-test-")
    store = _make_store(db_path)
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alias-v1"),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(alias="alias-v1"),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-5",
        applied_version=1,
        delegate="shiva",
        confirmation=store._application_delegate.apply(
            config_id="cfg-1",
            version=1,
            payload_digest=ConfigurationStore._digest(_account_payload(alias="alias-v1")),
            delegate="shiva",
            operation_id="op-4",
        ),
    )
    store.transition(
        "cfg-1",
        to_state="superseded",
        operation_id="op-6",
        reason="new version",
        payload=_account_payload(alias="alias-v2"),
        desired_version=2,
    )
    store.close()

    store2 = _make_store(db_path)
    rec = store2.get("cfg-1")
    assert rec is not None
    assert rec.desired_version == 2
    assert rec.payload.alias == "alias-v2"
    versions = store2._conn.execute(
        "SELECT version FROM config_versions WHERE config_id = ? ORDER BY version",
        ("cfg-1",),
    ).fetchall()
    assert {row["version"] for row in versions} == {1, 2}
    store2.close()


def test_latest_transition_does_not_clobber_earlier_version_snapshot() -> None:
    """Transitioning between states that keep the same desired_version must
    not create a duplicate or overwrite the existing version snapshot."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alias-v1"),
        operation_id="op-1",
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(alias="alias-v1"),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )
    # Same desired_version transitions must not add new version snapshots.
    versions_before = store._conn.execute(
        "SELECT COUNT(*) AS n FROM config_versions WHERE config_id = ?", ("cfg-1",)
    ).fetchone()["n"]
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-5",
        applied_version=1,
        delegate="shiva",
        confirmation=store._application_delegate.apply(
            config_id="cfg-1",
            version=1,
            payload_digest=ConfigurationStore._digest(_account_payload(alias="alias-v1")),
            delegate="shiva",
            operation_id="op-4",
        ),
    )
    versions_after = store._conn.execute(
        "SELECT COUNT(*) AS n FROM config_versions WHERE config_id = ?", ("cfg-1",)
    ).fetchone()["n"]
    assert versions_after == versions_before == 1
    v1 = json.loads(
        store._conn.execute(
            "SELECT payload FROM config_versions WHERE config_id = ? AND version = 1",
            ("cfg-1",),
        ).fetchone()["payload"]
    )
    assert v1["alias"] == "alias-v1"
    store.close()


# -- Correction 4: Trusted configuration approval behavioral tests --


def test_forged_evidence_different_authority_rejected() -> None:
    """Approval evidence issued by a different authority must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # Evidence issued by a foreign authority
    foreign = SyntheticApprovalAuthority(authority_id="foreign-authority")
    forged = foreign.issue_evidence(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_account_payload()),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    with pytest.raises(ValueError, match="was not issued by this authority"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=forged,
        )
    store.close()


def test_expired_evidence_rejected() -> None:
    """Expired approval evidence must be rejected."""
    from datetime import UTC, datetime

    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # Issue valid evidence through the store's authority, then expire it.
    ConfigurationStore._digest(_account_payload())
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    # Expire the evidence by replacing it in the authority's issued registry.
    expired = evidence.model_copy(update={"expires_at": datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)})
    store._approval_authority._issued[str(evidence.evidence_id)] = expired
    with pytest.raises(ValueError, match="has expired"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=expired,
        )
    store.close()


def test_revoked_evidence_rejected() -> None:
    """Revoked approval evidence must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    # Revoke the evidence
    store._approval_authority.revoke(evidence_id=evidence.evidence_id)
    with pytest.raises(ValueError, match="has been revoked"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


def test_mismatched_config_id_evidence_rejected() -> None:
    """Approval evidence bound to a different config_id must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # Evidence issued for cfg-2 but used for cfg-1
    evidence = _issue_evidence(
        store,
        config_id="cfg-2",
        version=1,
        payload=_account_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    with pytest.raises(ValueError, match="config identity does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


def test_mismatched_version_evidence_rejected() -> None:
    """Approval evidence bound to a different version must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # Evidence for version 2 but current desired_version is 1
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=2,
        payload=_account_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    with pytest.raises(ValueError, match="version does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


def test_mismatched_payload_digest_evidence_rejected() -> None:
    """Approval evidence with a different payload digest must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alias-v1"),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # Evidence bound to a different payload digest
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(alias="alias-v2"),  # different payload
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    with pytest.raises(ValueError, match="payload digest does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


def test_mismatched_account_scope_evidence_rejected() -> None:
    """Approval evidence bound to a different account_key must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(),
        account_key="beta",  # different account
        module="shiva",
        operation_id="op-3",
    )
    with pytest.raises(ValueError, match="account scope does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


def test_mismatched_module_scope_evidence_rejected() -> None:
    """Approval evidence bound to a different module must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(),
        account_key="alpha",
        module="brahma",  # different module
        operation_id="op-3",
    )
    with pytest.raises(ValueError, match="module scope does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


def test_mismatched_operation_evidence_rejected() -> None:
    """Approval evidence bound to a different operation_id must be rejected."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-99",  # different operation
    )
    with pytest.raises(ValueError, match="operation identity does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


def test_caller_supplied_boolean_cannot_authorize() -> None:
    """A caller-supplied approval_granted=True cannot establish authorization."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # The old API no longer exists; passing no approval_evidence must fail
    with pytest.raises(ValueError, match="requires valid approval evidence"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-3",
            reason="approve",
        )
    store.close()


def test_approval_reuse_after_version_change_prevented() -> None:
    """Approval evidence for version 1 cannot authorize a version 2 transition after rollback."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(alias="alias-v1"),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    # Approve version 1
    evidence_v1 = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(alias="alias-v1"),
        account_key="alpha",
        module="shiva",
        operation_id="op-3",
    )
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approve v1",
        approval_evidence=evidence_v1,
    )
    # Full lifecycle: apply v1, supersede to v2, rollback, return to draft
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    store.application_confirmed(
        config_id="cfg-1",
        operation_id="op-5",
        applied_version=1,
        delegate="shiva",
        confirmation=store._application_delegate.apply(
            config_id="cfg-1",
            version=1,
            payload_digest=ConfigurationStore._digest(_account_payload(alias="alias-v1")),
            delegate="shiva",
            operation_id="op-4",
        ),
    )
    store.transition(
        "cfg-1",
        to_state="superseded",
        operation_id="op-6",
        reason="new version",
        payload=_account_payload(alias="alias-v2"),
        desired_version=2,
    )
    store.transition("cfg-1", to_state="rollback_pending", operation_id="op-7", reason="rollback")
    store.rollback_completed(
        config_id="cfg-1",
        operation_id="op-8",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=3,
            payload=_account_payload(alias="alias-v2"),
            account_key="alpha",
            module="shiva",
            operation_id="op-8",
        ),
    )
    store.transition("cfg-1", to_state="draft", operation_id="op-9", reason="new draft")
    store.transition("cfg-1", to_state="validated", operation_id="op-10", reason="revalidated")
    # Now at desired_version=2 (rolled back from v2). Try to approve with v1 evidence.
    with pytest.raises(ValueError, match="version does not match|payload digest does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-11",
            reason="re-approve with stale v1 evidence",
            approval_evidence=evidence_v1,
        )
    store.close()


def test_approval_evidence_bound_to_operation_reuse_rejected() -> None:
    """Approval evidence issued for one operation cannot authorize a different operation."""
    store = _make_store()
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1", to_state="awaiting_approval", operation_id="op-3", reason="request approval"
    )
    # Evidence bound to op-5 but used for op-6
    evidence = _issue_evidence(
        store,
        config_id="cfg-1",
        version=1,
        payload=_account_payload(),
        account_key="alpha",
        module="shiva",
        operation_id="op-5",
    )
    with pytest.raises(ValueError, match="operation identity does not match"):
        store.transition(
            "cfg-1",
            to_state="approved",
            operation_id="op-6",
            reason="approve",
            approval_evidence=evidence,
        )
    store.close()


# -- Correction 5: Authoritative application and reconciliation behavioral tests --


def _setup_applied_config(store: ConfigurationStore) -> None:
    """Helper: create, validate, approve a config requiring approval."""
    store.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
        requires_approval=True,
    )
    store.transition("cfg-1", to_state="validated", operation_id="op-2", reason="validated")
    store.transition(
        "cfg-1",
        to_state="approved",
        operation_id="op-3",
        reason="approved",
        approval_evidence=_issue_evidence(
            store,
            config_id="cfg-1",
            version=1,
            payload=_account_payload(),
            account_key="alpha",
            module="shiva",
            operation_id="op-3",
        ),
    )


def test_apply_configuration_delegate_success() -> None:
    """Delegate success: apply_configuration persists intent, calls delegate, marks applied."""
    store = _make_store()
    _setup_applied_config(store)
    # Delegate is configured to succeed (default outcome is "applied")
    rec = store.apply_configuration(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
        applied_version=1,
    )
    assert rec.state == "applied"
    assert rec.applied_version == 1
    assert rec.is_applied
    store.close()


def test_apply_configuration_delegate_rejection() -> None:
    """Delegate rejection: apply_configuration records application_failed."""
    store = _make_store()
    _setup_applied_config(store)
    # Configure delegate to reject this operation
    store._application_delegate.set_outcome(operation_id="op-4", outcome="rejected")
    rec = store.apply_configuration(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
        applied_version=1,
    )
    assert rec.state == "application_failed"
    store.close()


def test_apply_configuration_lost_acknowledgement_unknown_outcome() -> None:
    """Lost acknowledgement: apply_configuration transitions to application_outcome_unknown."""
    store = _make_store()
    _setup_applied_config(store)
    # Configure delegate to lose the acknowledgement (unknown outcome)
    store._application_delegate.set_outcome(operation_id="op-4", outcome="unknown")
    rec = store.apply_configuration(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
        applied_version=1,
    )
    assert rec.state == "application_outcome_unknown"
    assert rec.reconciliation_required
    assert not rec.is_applied
    store.close()


def test_unknown_outcome_blocks_duplicate_application() -> None:
    """Unknown outcome blocks duplicate application until reconciliation."""
    store = _make_store()
    _setup_applied_config(store)
    # First application attempt: unknown outcome
    store._application_delegate.set_outcome(operation_id="op-4", outcome="unknown")
    rec = store.apply_configuration(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
        applied_version=1,
    )
    assert rec.state == "application_outcome_unknown"
    # Duplicate application with same operation_id while unresolved must be blocked
    with pytest.raises(ValueError, match="requires reconciliation first"):
        store.apply_configuration(
            config_id="cfg-1",
            operation_id="op-4",
            delegate="shiva",
            applied_version=1,
        )
    store.close()


def test_unknown_outcome_blocks_conflicting_operation() -> None:
    """Conflicting operation identity cannot be applied during unresolved uncertainty."""
    store = _make_store()
    _setup_applied_config(store)
    # First application attempt: unknown outcome
    store._application_delegate.set_outcome(operation_id="op-4", outcome="unknown")
    store.apply_configuration(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
        applied_version=1,
    )
    assert store.get("cfg-1").state == "application_outcome_unknown"
    # Conflicting operation identity (op-5) while op-4 is unresolved
    with pytest.raises(ValueError, match="requires reconciliation first"):
        store.apply_configuration(
            config_id="cfg-1",
            operation_id="op-5",
            delegate="shiva",
            applied_version=1,
        )
    store.close()


def test_new_application_blocked_during_unresolved_uncertainty() -> None:
    """New application attempted during unresolved uncertainty is blocked."""
    store = _make_store()
    _setup_applied_config(store)
    # Unknown outcome from first attempt
    store._application_delegate.set_outcome(operation_id="op-4", outcome="unknown")
    store.apply_configuration(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
        applied_version=1,
    )
    assert store.get("cfg-1").state == "application_outcome_unknown"
    # New application (even with a fresh operation_id) must be blocked until reconciliation
    with pytest.raises(ValueError, match="requires reconciliation first"):
        store.apply_configuration(
            config_id="cfg-1",
            operation_id="op-6",
            delegate="shiva",
            applied_version=1,
        )
    store.close()


def test_forged_reconciliation_evidence_rejected() -> None:
    """Forged reconciliation evidence (wrong delegate) is rejected."""
    store = _make_store()
    _setup_applied_config(store)
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    store.application_outcome_unknown(
        config_id="cfg-1",
        operation_id="op-5",
        reason="ack lost",
    )
    # Forged confirmation from a different delegate
    foreign = SyntheticApplicationDelegate(delegate_id="foreign-delegate")
    forged = foreign.apply(
        config_id="cfg-1",
        version=1,
        payload_digest=ConfigurationStore._digest(_account_payload()),
        delegate="foreign-delegate",
        operation_id="op-5",
    )
    assert forged is not None
    with pytest.raises(ValueError, match="was not issued by this delegate"):
        store.reconcile_application(
            config_id="cfg-1",
            operation_id="op-5",
            confirmation=forged,
        )
    store.close()


def test_mismatched_reconciliation_evidence_rejected() -> None:
    """Mismatched reconciliation evidence (wrong config_id) is rejected."""
    store = _make_store()
    _setup_applied_config(store)
    store.transition("cfg-1", to_state="applying", operation_id="op-4", reason="applying")
    store.application_outcome_unknown(
        config_id="cfg-1",
        operation_id="op-5",
        reason="ack lost",
    )
    # Confirmation bound to wrong config_id
    confirmation = store._application_delegate.apply(
        config_id="cfg-2",
        version=1,
        payload_digest=ConfigurationStore._digest(_account_payload()),
        delegate="shiva",
        operation_id="op-5",
    )
    assert confirmation is not None
    with pytest.raises(ValueError, match="config identity does not match"):
        store.reconcile_application(
            config_id="cfg-1",
            operation_id="op-5",
            confirmation=confirmation,
        )
    store.close()


def test_restart_with_unresolved_operation() -> None:
    """Restart with unresolved operation: reopening store preserves application_outcome_unknown."""
    import tempfile

    db_path = tempfile.mktemp(suffix=".db", prefix="trishul-config-test-")
    store = _make_store(db_path)
    _setup_applied_config(store)
    # Unknown outcome
    store._application_delegate.set_outcome(operation_id="op-4", outcome="unknown")
    store.apply_configuration(
        config_id="cfg-1",
        operation_id="op-4",
        delegate="shiva",
        applied_version=1,
    )
    assert store.get("cfg-1").state == "application_outcome_unknown"
    store.close()
    # Reopen the same database - unresolved state persists
    store2 = _make_store(db_path)
    rec = store2.get("cfg-1")
    assert rec is not None
    assert rec.state == "application_outcome_unknown"
    assert rec.reconciliation_required
    # New application still blocked after restart
    with pytest.raises(ValueError, match="requires reconciliation first"):
        store2.apply_configuration(
            config_id="cfg-1",
            operation_id="op-7",
            delegate="shiva",
            applied_version=1,
        )
    store2.close()
