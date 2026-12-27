"""Behavioral tests for DM-S06 and DM-S07 credential authority corrections.

DM-S06: revoke_credential requires independently issued, fresh, operation-bound
authoritative protection evidence. Caller-created revocation evidence is rejected.

DM-S07: confirm_rotation requires trusted evidence for permissions, consumer
handover, exact versions and preservation of protective obligations. Fabricated
handover evidence is rejected.
"""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime, timedelta

from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialOperationCapability,
    CredentialPurpose,
    CredentialRef,
    CredentialRevocationEvidence,
    RotationHandoverEvidence,
    new_credential_ref,
    parse_credential_ref,
)
from trishul.credentials.synthetic import (
    SyntheticAuthorizationVerifier,
    SyntheticCredentialProvider,
    SyntheticCredentialService,
    SyntheticProtectionAuthority,
)


def _make_service(path: str | None = None) -> SyntheticCredentialService:
    if path is None:
        path = tempfile.mktemp(suffix=".db", prefix="trishul-cred-dm-s-test-")
    provider = SyntheticCredentialProvider()
    return SyntheticCredentialService(provider=provider)


def _issue_context(
    verifier: SyntheticAuthorizationVerifier,
    *,
    module: str = "shiva",
    account_key: str = "account-A",
    purpose: CredentialPurpose = "trading_password",
    operation: str = "write_trading_password",
    is_execution: bool = False,
    unresolved_protection: bool = False,
    fencing_token: int = 1,
    ttl_seconds: int = 300,
) -> CredentialAuthorizationContext:
    capability = CredentialOperationCapability(
        schema_version=1,
        module=module,
        operation=operation,
        is_execution=is_execution,
    )
    return verifier.issue_context(
        module=module,
        operation=capability,
        account_key=account_key,
        purpose=purpose,
        fencing_token=fencing_token,
        ttl_seconds=ttl_seconds,
        unresolved_protection=unresolved_protection,
    )


def _make_ref(version: int = 1) -> CredentialRef:
    return new_credential_ref(credential_version=version)


# ---------------------------------------------------------------------------
# DM-S06: Fabricated credential revocation evidence accepted
# ---------------------------------------------------------------------------


def test_dm_s06_fabricated_revocation_evidence_rejected():
    """A caller-created CredentialRevocationEvidence with matching fields but
    never issued by a trusted protection authority must be rejected."""
    service = _make_service()
    verifier = service._verifier
    write_context = _issue_context(verifier, purpose="trading_password", fencing_token=1)
    revoke_context = _issue_context(
        verifier, purpose="trading_password", operation="revoke_trading_password", fencing_token=2
    )

    # Write credential first so metadata exists
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="secret-123",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    ref = write_result.ref
    credential_id, _ = parse_credential_ref(ref)

    # Attacker: fabricate revocation evidence with matching fields
    fabricated = CredentialRevocationEvidence(
        schema_version=1,
        evidence_id="fabricated-revocation-000000000001",
        authority="dashboard-management-protection-authority",
        operation_id=f"revoke-{credential_id}",
        ref=ref,
        account_key="account-A",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verified_at=datetime.now(UTC) - timedelta(days=365),  # ONE YEAR OLD
        verifier_module="shiva",
    )

    result = service.revoke_credential(
        ref=ref,
        account_key="account-A",
        authorization_context=revoke_context,
        revocation_evidence=fabricated,
    )
    assert result.outcome == "rejected", (
        f"fabricated revocation evidence was accepted: {result.reason}"
    )


def test_dm_s06_revocation_with_unresolved_protection_without_evidence_rejected():
    """Revocation with unresolved_protection=True and no evidence must be rejected."""
    service = _make_service()
    verifier = service._verifier
    write_context = _issue_context(
        verifier, purpose="trading_password", unresolved_protection=True, fencing_token=1
    )
    revoke_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="revoke_trading_password",
        unresolved_protection=True,
        fencing_token=2,
    )

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="secret-123",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    ref = write_result.ref

    # No revocation evidence supplied despite unresolved_protection
    result = service.revoke_credential(
        ref=ref,
        account_key="account-A",
        authorization_context=revoke_context,
        revocation_evidence=None,
    )
    assert result.outcome == "rejected"
    assert "protection evidence required" in result.reason.lower()


def test_dm_s06_revocation_preserves_credential_when_protection_unresolved():
    """When protection cannot be established, the old credential must be retained."""
    service = _make_service()
    verifier = service._verifier
    write_context = _issue_context(
        verifier, purpose="trading_password", unresolved_protection=True, fencing_token=1
    )
    revoke_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="revoke_trading_password",
        unresolved_protection=True,
        fencing_token=2,
    )
    resolve_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="resolve_trading_password",
        unresolved_protection=True,
        fencing_token=3,
    )

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="secret-123",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    ref = write_result.ref
    credential_id, _ = parse_credential_ref(ref)

    # Fabricated evidence claims obligations resolved but was not genuinely issued
    fabricated = CredentialRevocationEvidence(
        schema_version=1,
        evidence_id="fabricated-revocation-000000000002",
        authority="dashboard-management-protection-authority",
        operation_id=f"revoke-{credential_id}",
        ref=ref,
        account_key="account-A",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verified_at=datetime.now(UTC),
        verifier_module="shiva",
    )

    result = service.revoke_credential(
        ref=ref,
        account_key="account-A",
        authorization_context=revoke_context,
        revocation_evidence=fabricated,
    )
    assert result.outcome == "rejected"

    # Credential must still be readable
    read_result = service.resolve_secret(
        ref=ref,
        account_key="account-A",
        purpose="trading_password",
        authorization_context=resolve_context,
    )
    assert read_result.outcome == "success"


def test_dm_s06_revocation_evidence_stale_rejected():
    """Revocation evidence one year old must be rejected as stale."""
    service = _make_service()
    verifier = service._verifier
    write_context = _issue_context(verifier, purpose="trading_password", fencing_token=1)
    revoke_context = _issue_context(
        verifier, purpose="trading_password", operation="revoke_trading_password", fencing_token=2
    )

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="secret-123",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    ref = write_result.ref
    credential_id, _ = parse_credential_ref(ref)

    fabricated = CredentialRevocationEvidence(
        schema_version=1,
        evidence_id="fabricated-revocation-000000000003",
        authority="dashboard-management-protection-authority",
        operation_id=f"revoke-{credential_id}",
        ref=ref,
        account_key="account-A",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verified_at=datetime.now(UTC) - timedelta(days=365),  # STALE
        verifier_module="shiva",
    )

    result = service.revoke_credential(
        ref=ref,
        account_key="account-A",
        authorization_context=revoke_context,
        revocation_evidence=fabricated,
    )
    assert result.outcome == "rejected"


# ---------------------------------------------------------------------------
# DM-S07: Fabricated credential handover evidence accepted
# ---------------------------------------------------------------------------


def test_dm_s07_fabricated_handover_evidence_rejected():
    """A caller-created RotationHandoverEvidence claiming all checks pass but
    never issued by a trusted rotation verifier must be rejected."""
    service = _make_service()
    verifier = service._verifier
    write_context = _issue_context(verifier, purpose="trading_password", fencing_token=1)
    rotate_context = _issue_context(
        verifier, purpose="trading_password", operation="rotate_trading_password", fencing_token=2
    )
    confirm_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="confirm_rotate_trading_password",
        fencing_token=3,
    )

    # Write old credential
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="old-secret",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    old_ref = write_result.ref

    # Stage a rotation
    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="account-A",
        new_secret="new-secret",
        authorization_context=rotate_context,
    )
    assert rotate_result.outcome == "success"
    new_ref = rotate_result.ref

    # Attacker: fabricate handover evidence with all flags true
    fabricated = RotationHandoverEvidence(
        schema_version=1,
        evidence_id="fabricated-handover-000000000001",
        authority="dashboard-management-protection-authority",
        operation_id=rotate_result.operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="account-A",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verified_at=datetime.now(UTC) - timedelta(days=365),  # ONE YEAR OLD / STALE
        verifier_module="shiva",
    )

    result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="account-A",
        authorization_context=confirm_context,
        handover_evidence=fabricated,
    )
    assert result.outcome == "rejected", (
        f"fabricated handover evidence was accepted: {result.reason}"
    )


def test_dm_s07_handover_evidence_stale_rejected():
    """Handover evidence one year old must be rejected as stale."""
    service = _make_service()
    verifier = service._verifier
    write_context = _issue_context(verifier, purpose="trading_password", fencing_token=1)
    rotate_context = _issue_context(
        verifier, purpose="trading_password", operation="rotate_trading_password", fencing_token=2
    )
    confirm_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="confirm_rotate_trading_password",
        fencing_token=3,
    )

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="old-secret",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    old_ref = write_result.ref

    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="account-A",
        new_secret="new-secret",
        authorization_context=rotate_context,
    )
    assert rotate_result.outcome == "success"
    new_ref = rotate_result.ref

    fabricated = RotationHandoverEvidence(
        schema_version=1,
        evidence_id="fabricated-handover-000000000002",
        authority="dashboard-management-protection-authority",
        operation_id=rotate_result.operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="account-A",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verified_at=datetime.now(UTC) - timedelta(days=365),  # STALE
        verifier_module="shiva",
    )

    result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="account-A",
        authorization_context=confirm_context,
        handover_evidence=fabricated,
    )
    assert result.outcome == "rejected"


def test_dm_s07_old_credential_preserved_when_handover_unsafe():
    """When handover cannot be established, the old credential must be retained."""
    service = _make_service()
    verifier = service._verifier
    write_context = _issue_context(verifier, purpose="trading_password", fencing_token=1)
    rotate_context = _issue_context(
        verifier, purpose="trading_password", operation="rotate_trading_password", fencing_token=2
    )
    confirm_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="confirm_rotate_trading_password",
        fencing_token=3,
    )
    resolve_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="resolve_trading_password",
        fencing_token=4,
    )

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="old-secret",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    old_ref = write_result.ref

    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="account-A",
        new_secret="new-secret",
        authorization_context=rotate_context,
    )
    assert rotate_result.outcome == "success"
    new_ref = rotate_result.ref

    # Fabricated evidence with consumer_handover_confirmed=False
    fabricated = RotationHandoverEvidence(
        schema_version=1,
        evidence_id="fabricated-handover-000000000003",
        authority="dashboard-management-protection-authority",
        operation_id=rotate_result.operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="account-A",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=False,  # HANDOVER NOT CONFIRMED
        protective_obligations_preserved=True,
        credential_version_match=True,
        verified_at=datetime.now(UTC),
        verifier_module="shiva",
    )

    result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="account-A",
        authorization_context=confirm_context,
        handover_evidence=fabricated,
    )
    assert result.outcome == "rejected"

    # Old credential must still be readable
    read_result = service.resolve_secret(
        ref=old_ref,
        account_key="account-A",
        purpose="trading_password",
        authorization_context=resolve_context,
    )
    assert read_result.outcome == "success"


def test_dm_s07_legitimate_confirmation_still_works():
    """Positive control: legitimate handover evidence with replacement available
    in provider succeeds."""
    service = _make_service()
    protection = SyntheticProtectionAuthority()
    service._protection_authority = protection
    verifier = service._verifier
    write_context = _issue_context(verifier, purpose="trading_password", fencing_token=1)
    rotate_context = _issue_context(
        verifier, purpose="trading_password", operation="rotate_trading_password", fencing_token=2
    )
    confirm_context = _issue_context(
        verifier,
        purpose="trading_password",
        operation="confirm_rotate_trading_password",
        fencing_token=3,
    )

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account-A",
        secret="old-secret",
        authorization_context=write_context,
        version=1,
    )
    assert write_result.outcome == "success"
    old_ref = write_result.ref
    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="account-A",
        new_secret="new-secret",
        authorization_context=rotate_context,
    )
    assert rotate_result.outcome == "success"
    new_ref = rotate_result.ref

    new_credential_id, _ = parse_credential_ref(new_ref)
    # Replacement is already in provider from rotate_credential

    # Legitimate handover evidence issued by the protection authority
    evidence = protection.issue_handover_evidence(
        operation_id=rotate_result.operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="account-A",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verifier_module="shiva",
    )

    result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="account-A",
        authorization_context=confirm_context,
        handover_evidence=evidence,
    )
    assert result.outcome == "success"
