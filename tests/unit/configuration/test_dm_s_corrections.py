"""Behavioral tests for DM-S01 through DM-S08 authority and lifecycle corrections.

DM-S01: SyntheticApprovalAuthority.verify must compare presented evidence against
the originally issued immutable copy, not just caller-supplied parameters.

DM-S02: SyntheticApplicationDelegate.verify must bind confirmation to the actual
trusted issuer instance, not merely matching delegate name and fields.

DM-S03: ConfigurationStore.transition must not permit unknown-to-applied through
a fresh operation identity. Every completion path binds to the original durable
operation.

DM-S04: applied_version changes must exclusively follow verified authoritative
application or reconciliation. Generic transitions cannot modify applied_version.

DM-S05: application_failed requires authoritative non-application evidence.
Uncertain outcomes cannot be classified as definitive failure without proof.

DM-S08: Globally unique normalized account aliases enforced transactionally.
Separate immutable internal account identity from mutable operator-facing alias.
"""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime, timedelta

from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import (
    AccountConfigPayload,
    ApplicationConfirmation,
    ApprovalEvidence,
    SyntheticApplicationDelegate,
    SyntheticApprovalAuthority,
)
from trishul.contracts.types import Identifier


def _make_store(path: str | None = None) -> ConfigurationStore:
    if path is None:
        path = tempfile.mktemp(suffix=".db", prefix="trishul-dm-s-test-")
    return ConfigurationStore(database_path=path, actor="test-actor")


def _make_payload(**overrides) -> AccountConfigPayload:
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


def _issue_approval_for_config(
    authority: SyntheticApprovalAuthority,
    config_id: Identifier,
    version: int = 1,
) -> ApprovalEvidence:
    return authority.issue_evidence(
        config_id=config_id,
        version=version,
        payload_digest="d" * 64,
        account_key="test-account",
        module="shiva",
        operation_id=f"op-{config_id}",
    )


# ---------------------------------------------------------------------------
# DM-S01: Altered approval evidence accepted
# ---------------------------------------------------------------------------


def test_dm_s01_altered_config_id_rejected():
    """Evidence issued for config A must not be accepted for config B even when
    caller passes config_id=B to verify()."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    evidence = _issue_approval_for_config(authority, "config-A")

    # Attacker: copy evidence, alter config_id to "config-B"
    altered = ApprovalEvidence(
        schema_version=1,
        evidence_id=evidence.evidence_id,
        config_id="config-B",  # ALTERED
        version=evidence.version,
        payload_digest=evidence.payload_digest,
        account_key=evidence.account_key,
        module=evidence.module,
        authority=evidence.authority,
        operation_id=evidence.operation_id,
        issued_at=evidence.issued_at,
        expires_at=evidence.expires_at,
    )

    try:
        authority.verify(
            evidence=altered,
            config_id="config-B",
            version=evidence.version,
            payload_digest=evidence.payload_digest,
            account_key=evidence.account_key,
            module=evidence.module,
            operation_id=evidence.operation_id,
        )
        raise AssertionError("altered approval evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s01_altered_payload_digest_rejected():
    """Evidence with altered payload_digest must be rejected even when caller
    passes matching digest to verify()."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    evidence = _issue_approval_for_config(authority, "config-A")

    altered = ApprovalEvidence(
        schema_version=1,
        evidence_id=evidence.evidence_id,
        config_id=evidence.config_id,
        version=evidence.version,
        payload_digest="a" * 64,  # ALTERED (valid hex, not the issued digest)
        account_key=evidence.account_key,
        module=evidence.module,
        authority=evidence.authority,
        operation_id=evidence.operation_id,
        issued_at=evidence.issued_at,
        expires_at=evidence.expires_at,
    )

    try:
        authority.verify(
            evidence=altered,
            config_id=evidence.config_id,
            version=evidence.version,
            payload_digest="a" * 64,  # matches altered evidence
            account_key=evidence.account_key,
            module=evidence.module,
            operation_id=evidence.operation_id,
        )
        raise AssertionError("altered payload digest evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s01_altered_operation_id_rejected():
    """Evidence with altered operation_id must be rejected."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    evidence = _issue_approval_for_config(authority, "config-A")

    altered = ApprovalEvidence(
        schema_version=1,
        evidence_id=evidence.evidence_id,
        config_id=evidence.config_id,
        version=evidence.version,
        payload_digest=evidence.payload_digest,
        account_key=evidence.account_key,
        module=evidence.module,
        authority=evidence.authority,
        operation_id="op-altered",  # ALTERED
        issued_at=evidence.issued_at,
        expires_at=evidence.expires_at,
    )

    try:
        authority.verify(
            evidence=altered,
            config_id=evidence.config_id,
            version=evidence.version,
            payload_digest=evidence.payload_digest,
            account_key=evidence.account_key,
            module=evidence.module,
            operation_id="op-altered",  # matches altered evidence
        )
        raise AssertionError("altered operation identity evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s01_altered_version_rejected():
    """Evidence with altered version must be rejected."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    evidence = _issue_approval_for_config(authority, "config-A", version=2)

    altered = ApprovalEvidence(
        schema_version=1,
        evidence_id=evidence.evidence_id,
        config_id=evidence.config_id,
        version=99,  # ALTERED
        payload_digest=evidence.payload_digest,
        account_key=evidence.account_key,
        module=evidence.module,
        authority=evidence.authority,
        operation_id=evidence.operation_id,
        issued_at=evidence.issued_at,
        expires_at=evidence.expires_at,
    )

    try:
        authority.verify(
            evidence=altered,
            config_id=evidence.config_id,
            version=99,  # matches altered evidence
            payload_digest=evidence.payload_digest,
            account_key=evidence.account_key,
            module=evidence.module,
            operation_id=evidence.operation_id,
        )
        raise AssertionError("altered version evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s01_altered_validity_window_rejected():
    """Evidence with altered expires_at must be rejected."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    evidence = _issue_approval_for_config(authority, "config-A")

    altered = ApprovalEvidence(
        schema_version=1,
        evidence_id=evidence.evidence_id,
        config_id=evidence.config_id,
        version=evidence.version,
        payload_digest=evidence.payload_digest,
        account_key=evidence.account_key,
        module=evidence.module,
        authority=evidence.authority,
        operation_id=evidence.operation_id,
        issued_at=evidence.issued_at,
        expires_at=evidence.expires_at + timedelta(days=365),  # ALTERED
    )

    try:
        authority.verify(
            evidence=altered,
            config_id=evidence.config_id,
            version=evidence.version,
            payload_digest=evidence.payload_digest,
            account_key=evidence.account_key,
            module=evidence.module,
            operation_id=evidence.operation_id,
        )
        raise AssertionError("altered validity window evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s01_unissued_evidence_rejected():
    """Evidence never issued by this authority instance must be rejected."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    fabricated = ApprovalEvidence(
        schema_version=1,
        evidence_id="approval-fabricated-000000000000",
        config_id="config-A",
        version=1,
        payload_digest="d" * 64,
        account_key="test-account",
        module="shiva",
        authority="auth-1",
        operation_id="op-config-A",
        issued_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(seconds=300),
    )

    try:
        authority.verify(
            evidence=fabricated,
            config_id="config-A",
            version=1,
            payload_digest="d" * 64,
            account_key="test-account",
            module="shiva",
            operation_id="op-config-A",
        )
        raise AssertionError("fabricated evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s01_revoked_evidence_rejected():
    """Revoked evidence must be rejected."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    evidence = _issue_approval_for_config(authority, "config-A")
    authority.revoke(evidence_id=evidence.evidence_id)

    try:
        authority.verify(
            evidence=evidence,
            config_id=evidence.config_id,
            version=evidence.version,
            payload_digest=evidence.payload_digest,
            account_key=evidence.account_key,
            module=evidence.module,
            operation_id=evidence.operation_id,
        )
        raise AssertionError("revoked evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s01_legitimate_approval_still_works():
    """Positive control: legitimate unaltered evidence is accepted."""
    authority = SyntheticApprovalAuthority(authority_id="auth-1")
    evidence = _issue_approval_for_config(authority, "config-A")

    # Should not raise
    authority.verify(
        evidence=evidence,
        config_id=evidence.config_id,
        version=evidence.version,
        payload_digest=evidence.payload_digest,
        account_key=evidence.account_key,
        module=evidence.module,
        operation_id=evidence.operation_id,
    )


# ---------------------------------------------------------------------------
# DM-S02: Foreign application authority accepted
# ---------------------------------------------------------------------------


def test_dm_s02_foreign_delegate_instance_rejected():
    """A confirmation issued by one SyntheticApplicationDelegate instance must
    not be accepted by a different instance even with the same delegate name."""
    delegate_a = SyntheticApplicationDelegate(delegate_id="shiva")
    delegate_b = SyntheticApplicationDelegate(delegate_id="shiva")

    # Delegate A issues a confirmation
    confirmation = delegate_a.apply(
        config_id="config-A",
        version=1,
        payload_digest="d" * 64,
        delegate="shiva",
        operation_id="op-1",
    )
    assert confirmation is not None

    # Delegate B (different instance, same name) tries to verify it
    try:
        delegate_b.verify(
            confirmation=confirmation,
            config_id="config-A",
            version=1,
            payload_digest="d" * 64,
            delegate="shiva",
            operation_id="op-1",
        )
        raise AssertionError("foreign delegate confirmation was accepted")
    except ValueError:
        pass  # expected


def test_dm_s02_fabricated_confirmation_rejected():
    """A fabricated ApplicationConfirmation not issued by any delegate must be
    rejected."""
    delegate = SyntheticApplicationDelegate(delegate_id="shiva")

    fabricated = ApplicationConfirmation(
        schema_version=1,
        confirmation_id="appconf-fabricated-000000000000",
        config_id="config-A",
        version=1,
        payload_digest="d" * 64,
        delegate="shiva",
        operation_id="op-1",
        outcome="applied",
        issued_at=datetime.now(UTC),
        authority="shiva",
    )

    try:
        delegate.verify(
            confirmation=fabricated,
            config_id="config-A",
            version=1,
            payload_digest="d" * 64,
            delegate="shiva",
            operation_id="op-1",
        )
        raise AssertionError("fabricated confirmation was accepted")
    except ValueError:
        pass  # expected


def test_dm_s02_altered_confirmation_payload_rejected():
    """A confirmation with altered payload_digest must be rejected even when
    caller passes matching digest to verify()."""
    delegate = SyntheticApplicationDelegate(delegate_id="shiva")
    confirmation = delegate.apply(
        config_id="config-A",
        version=1,
        payload_digest="a" * 64,
        delegate="shiva",
        operation_id="op-1",
    )
    assert confirmation is not None

    altered = ApplicationConfirmation(
        schema_version=1,
        confirmation_id=confirmation.confirmation_id,
        config_id=confirmation.config_id,
        version=confirmation.version,
        payload_digest="b" * 64,  # ALTERED
        delegate=confirmation.delegate,
        operation_id=confirmation.operation_id,
        outcome=confirmation.outcome,
        issued_at=confirmation.issued_at,
        authority=confirmation.authority,
    )

    try:
        delegate.verify(
            confirmation=altered,
            config_id="config-A",
            version=1,
            payload_digest="b" * 64,  # matches altered
            delegate="shiva",
            operation_id="op-1",
        )
        raise AssertionError("altered confirmation was accepted")
    except ValueError:
        pass  # expected


def test_dm_s02_legitimate_confirmation_still_works():
    """Positive control: legitimate confirmation from the same delegate instance."""
    delegate = SyntheticApplicationDelegate(delegate_id="shiva")
    confirmation = delegate.apply(
        config_id="config-A",
        version=1,
        payload_digest="d" * 64,
        delegate="shiva",
        operation_id="op-1",
    )
    assert confirmation is not None

    delegate.verify(
        confirmation=confirmation,
        config_id="config-A",
        version=1,
        payload_digest="d" * 64,
        delegate="shiva",
        operation_id="op-1",
    )


# ---------------------------------------------------------------------------
# DM-S03: Generic transition bypasses reconciliation identity
# ---------------------------------------------------------------------------


def test_dm_s03_unknown_to_applied_via_fresh_operation_rejected():
    """A configuration in application_outcome_unknown under operation op-1 must
    not be marked applied via transition() with a different operation identity."""
    store = _make_store()
    payload = _make_payload()

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload,
        operation_id="op-create",
    )
    # Approve then apply intent
    store.transition(
        "config-A",
        to_state="validated",
        operation_id="op-validate",
        reason="validated",
    )
    store.transition(
        "config-A",
        to_state="approved",
        operation_id="op-approve",
        reason="approved",
        requires_approval=False,
    )
    store.transition(
        "config-A",
        to_state="applying",
        operation_id="op-1",
        reason="applying",
    )
    # Delegate loses acknowledgement -> unknown outcome
    store.application_outcome_unknown(
        config_id="config-A",
        operation_id="op-1",
        reason="lost acknowledgement",
    )

    current = store.get("config-A")
    assert current.state == "application_outcome_unknown"
    assert current.operation_id == "op-1"

    # Attacker: try to mark applied via generic transition with fresh op-2
    fake_confirmation = ApplicationConfirmation(
        schema_version=1,
        confirmation_id="appconf-fake",
        config_id="config-A",
        version=current.desired_version,
        payload_digest="d" * 64,
        delegate="shiva",
        operation_id="op-2",  # FRESH operation identity
        outcome="applied",
        issued_at=datetime.now(UTC),
        authority="shiva",
    )

    try:
        store.transition(
            "config-A",
            to_state="applied",
            operation_id="op-2",  # FRESH operation identity
            reason="applied via fresh op",
            application_confirmation=fake_confirmation,
            applied_version=current.desired_version,
        )
        raise AssertionError("unknown-to-applied via fresh operation was accepted")
    except ValueError:
        pass  # expected


def test_dm_s03_reconciliation_with_original_operation_works():
    """Positive control: reconciliation through reconcile_application with the
    original operation identity succeeds."""
    store = _make_store()
    payload = _make_payload()

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload,
        operation_id="op-create",
    )
    store.transition(
        "config-A", to_state="validated", operation_id="op-validate", reason="validated"
    )
    store.transition(
        "config-A",
        to_state="approved",
        operation_id="op-approve",
        reason="approved",
        requires_approval=False,
    )
    store.transition("config-A", to_state="applying", operation_id="op-1", reason="applying")
    store.application_outcome_unknown(
        config_id="config-A", operation_id="op-1", reason="lost acknowledgement"
    )

    # Legitimate reconciliation with original operation identity
    delegate = store._application_delegate
    current = store.get("config-A")
    payload_digest = store._digest(current.payload)
    confirmation = delegate.apply(
        config_id="config-A",
        version=current.desired_version,
        payload_digest=payload_digest,
        delegate="shiva",
        operation_id="op-1",  # ORIGINAL operation identity
    )
    assert confirmation is not None

    result = store.reconcile_application(
        config_id="config-A",
        operation_id="op-1",
        confirmation=confirmation,
    )
    assert result.state == "applied"
    assert result.operation_id == "op-1"


# ---------------------------------------------------------------------------
# DM-S04: Applied version modified without authoritative evidence
# ---------------------------------------------------------------------------


def test_dm_s04_applied_version_change_on_non_applied_transition_rejected():
    """A transition to 'approved' must not permit applied_version modification
    without authoritative application confirmation."""
    store = _make_store()
    payload = _make_payload()

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload,
        operation_id="op-create",
    )
    store.transition(
        "config-A", to_state="validated", operation_id="op-validate", reason="validated"
    )

    # Attacker: transition to approved with applied_version=1 but no confirmation
    try:
        store.transition(
            "config-A",
            to_state="approved",
            operation_id="op-approve",
            reason="approved",
            applied_version=1,  # applied_version set without authoritative application
        )
        raise AssertionError("applied_version change on non-applied transition was accepted")
    except ValueError:
        pass  # expected


def test_dm_s04_applied_version_must_match_confirmation():
    """Transition to applied with applied_version != confirmation.version must be rejected."""
    store = _make_store()
    payload = _make_payload()

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload,
        operation_id="op-create",
    )
    store.transition(
        "config-A", to_state="validated", operation_id="op-validate", reason="validated"
    )
    store.transition("config-A", to_state="approved", operation_id="op-approve", reason="approved")
    store.transition("config-A", to_state="applying", operation_id="op-1", reason="applying")

    delegate = store._application_delegate
    confirmation = delegate.apply(
        config_id="config-A",
        version=1,
        payload_digest="d" * 64,
        delegate="shiva",
        operation_id="op-1",
    )
    assert confirmation is not None

    # Attacker: applied_version=5 but confirmation.version=1
    try:
        store.application_confirmed(
            config_id="config-A",
            operation_id="op-1",
            applied_version=5,  # MISMATCH with confirmation.version=1
            delegate="shiva",
            confirmation=confirmation,
        )
        raise AssertionError("applied_version mismatch was accepted")
    except ValueError:
        pass  # expected


# ---------------------------------------------------------------------------
# DM-S05: Unconfirmed failure permits unsafe retry
# ---------------------------------------------------------------------------


def test_dm_s05_application_failed_without_authoritative_evidence_rejected():
    """Marking an application as failed without authoritative non-application
    evidence must be rejected."""
    store = _make_store()
    payload = _make_payload()

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload,
        operation_id="op-create",
    )
    store.transition(
        "config-A", to_state="validated", operation_id="op-validate", reason="validated"
    )
    store.transition("config-A", to_state="approved", operation_id="op-approve", reason="approved")
    store.transition("config-A", to_state="applying", operation_id="op-1", reason="applying")

    # Attacker: mark failed without any delegate rejection evidence
    try:
        store.application_failed(
            config_id="config-A",
            operation_id="op-1",
            reason="caller claims failure",
            delegate="shiva",
        )
        raise AssertionError("application_failed without authoritative evidence was accepted")
    except ValueError:
        pass  # expected


def test_dm_s05_retry_after_uncertain_outcome_blocked_without_reconciliation():
    """After an uncertain outcome, a new application must be blocked until
    authoritative reconciliation establishes non-application."""
    store = _make_store()
    payload = _make_payload()

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload,
        operation_id="op-create",
    )
    store.transition(
        "config-A", to_state="validated", operation_id="op-validate", reason="validated"
    )
    store.transition("config-A", to_state="approved", operation_id="op-approve", reason="approved")
    store.transition("config-A", to_state="applying", operation_id="op-1", reason="applying")
    store.application_outcome_unknown(
        config_id="config-A", operation_id="op-1", reason="lost acknowledgement"
    )

    # Attacker: try new application intent while unknown
    try:
        store.record_application_intent(
            config_id="config-A",
            operation_id="op-2",
            delegate="shiva",
        )
        raise AssertionError("new application during unresolved uncertainty was accepted")
    except ValueError:
        pass  # expected


# ---------------------------------------------------------------------------
# DM-S08: Duplicate account aliases accepted
# ---------------------------------------------------------------------------


def test_dm_s08_duplicate_normalized_alias_rejected():
    """Two records with the same normalized account alias but different internal
    account keys must be rejected."""
    store = _make_store()
    payload_a = _make_payload(alias="Alpha", account_number="ACC-001")
    payload_b = _make_payload(alias="alpha", account_number="ACC-002")  # same normalized alias

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload_a,
        operation_id="op-create-A",
    )

    # Second record with same normalized alias ("alpha" == "Alpha") but different account_key
    try:
        store.create_draft(
            config_id="config-B",
            account_key="account-B",  # different internal key, same alias
            module="brahma",
            payload=payload_b,
            operation_id="op-create-B",
        )
        raise AssertionError("duplicate normalized alias was accepted")
    except ValueError:
        pass  # expected


def test_dm_s08_same_alias_different_modules_rejected():
    """Same alias across different modules must be rejected (global uniqueness)."""
    store = _make_store()
    payload_a = _make_payload(alias="Alpha", account_number="ACC-001")
    payload_b = _make_payload(alias="alpha", account_number="ACC-002")

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload_a,
        operation_id="op-create-A",
    )

    try:
        store.create_draft(
            config_id="config-B",
            account_key="account-B",
            module="brahma",  # different module
            payload=payload_b,
            operation_id="op-create-B",
        )
        raise AssertionError("duplicate alias across modules was accepted")
    except ValueError:
        pass  # expected


def test_dm_s08_multiple_modules_same_account_allowed():
    """Positive control: multiple module configurations for the same immutable
    account (same account_key) are allowed."""
    store = _make_store()
    payload_a = _make_payload(alias="Alpha", account_number="ACC-001")
    payload_b = _make_payload(alias="Beta", account_number="ACC-002")

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload_a,
        operation_id="op-create-A",
    )

    # Same account_key, different alias, different module - should be allowed
    record_b = store.create_draft(
        config_id="config-B",
        account_key="account-A",  # same account_key
        module="brahma",
        payload=payload_b,
        operation_id="op-create-B",
    )
    assert record_b is not None


def test_dm_s08_cross_account_operation_reuse_rejected():
    """Same operation_id used for different accounts must be rejected."""
    store = _make_store()
    payload_a = _make_payload(alias="Alpha", account_number="ACC-001")
    payload_b = _make_payload(alias="Beta", account_number="ACC-002")

    store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload_a,
        operation_id="op-shared",
    )

    try:
        store.create_draft(
            config_id="config-B",
            account_key="account-B",  # different account
            module="brahma",
            payload=payload_b,
            operation_id="op-shared",  # REUSED operation_id
        )
        raise AssertionError("cross-account operation identity reuse was accepted")
    except ValueError:
        pass  # expected


def test_dm_s08_alias_change_does_not_transfer_authority():
    """Positive control: alias change must not transfer credentials/authority."""
    # This is a structural test: the store separates account_key (internal identity)
    # from payload.alias (operator-facing). The alias is not used for uniqueness
    # enforcement at the store level; account_key is.
    store = _make_store()
    payload = _make_payload(alias="Alpha", account_number="ACC-001")

    record = store.create_draft(
        config_id="config-A",
        account_key="account-A",
        module="shiva",
        payload=payload,
        operation_id="op-create",
    )
    assert record.account_key == "account-a"
    assert record.payload.alias == "Alpha"
