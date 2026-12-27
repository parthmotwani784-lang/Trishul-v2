"""Behavioral tests for DM-R01 and DM-R02 credential safety corrections.

DM-R01: Trusted credential authorization — verify complete issued authorization
context, not merely operation and fencing-token key. Reject altered protection
flags, account identity, purpose, validity windows and capabilities.

DM-R02: Safe credential retirement — verify actual replacement availability and
authoritative handover evidence before deleting the old credential. Reject
fabricated, stale and untrusted handover evidence. Preserve credentials
required by unresolved protection.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialOperationCapability,
    CredentialPurpose,
    parse_credential_ref,
)
from trishul.credentials.synthetic import (
    SyntheticAuthorizationVerifier,
    SyntheticCredentialService,
)


def _make_capability(
    *, operation: str, is_execution: bool = False
) -> CredentialOperationCapability:
    return CredentialOperationCapability(
        schema_version=1,
        module="test",
        operation=operation,
        is_execution=is_execution,
    )


def _auth_context(
    *,
    verifier: SyntheticAuthorizationVerifier,
    account_key: str,
    purpose: CredentialPurpose,
    operation: str,
    is_execution: bool = False,
    fencing_token: int = 1,
    unresolved_protection: bool = False,
    ttl_seconds: int = 300,
) -> CredentialAuthorizationContext:
    """Issue a trusted authorization context through the synthetic authority."""
    capability = _make_capability(operation=operation, is_execution=is_execution)
    return verifier.issue_context(
        module="test",
        operation=capability,
        account_key=account_key,
        purpose=purpose,
        fencing_token=fencing_token,
        ttl_seconds=ttl_seconds,
        unresolved_protection=unresolved_protection,
    )


def _service(verifier: SyntheticAuthorizationVerifier) -> SyntheticCredentialService:
    return SyntheticCredentialService(verifier=verifier)


# ---------------------------------------------------------------------------
# DM-R01: Trusted credential authorization
# ---------------------------------------------------------------------------


def test_dm_r01_verify_rejects_mutated_account_key() -> None:
    """Presented context with altered account_key must be rejected even when
    the caller-supplied requested account_key matches the mutated value."""
    verifier = SyntheticAuthorizationVerifier()
    issued = _auth_context(
        verifier=verifier,
        account_key="acct-original",
        purpose="trading_password",
        operation="resolve_trading_password",
    )
    # Mutate the presented context's account_key but pass matching requested params.
    mutated = CredentialAuthorizationContext(
        schema_version=issued.schema_version,
        module=issued.module,
        operation=issued.operation,
        account_key="acct-mutated",
        purpose=issued.purpose,
        issued_at=issued.issued_at,
        expires_at=issued.expires_at,
        fencing_token=issued.fencing_token,
        unresolved_protection=issued.unresolved_protection,
    )
    try:
        verifier.verify(
            context=mutated,
            account_key="acct-mutated",
            purpose="trading_password",
            capability=_make_capability(operation="resolve_trading_password"),
        )
        raise AssertionError("verify should reject mutated account_key")
    except ValueError as exc:
        assert "account" in str(exc).lower()


def test_dm_r01_verify_rejects_mutated_purpose() -> None:
    """Presented context with altered purpose must be rejected."""
    verifier = SyntheticAuthorizationVerifier()
    issued = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="resolve_trading_password",
    )
    mutated = CredentialAuthorizationContext(
        schema_version=issued.schema_version,
        module=issued.module,
        operation=issued.operation,
        account_key=issued.account_key,
        purpose="investor_password",
        issued_at=issued.issued_at,
        expires_at=issued.expires_at,
        fencing_token=issued.fencing_token,
        unresolved_protection=issued.unresolved_protection,
    )
    try:
        verifier.verify(
            context=mutated,
            account_key="acct-1",
            purpose="investor_password",
            capability=_make_capability(operation="resolve_investor_password"),
        )
        raise AssertionError("verify should reject mutated purpose")
    except ValueError as exc:
        assert "purpose" in str(exc).lower()


def test_dm_r01_verify_rejects_mutated_unresolved_protection() -> None:
    """Presented context with altered unresolved_protection flag must be rejected."""
    verifier = SyntheticAuthorizationVerifier()
    issued = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="resolve_trading_password",
        unresolved_protection=False,
    )
    mutated = CredentialAuthorizationContext(
        schema_version=issued.schema_version,
        module=issued.module,
        operation=issued.operation,
        account_key=issued.account_key,
        purpose=issued.purpose,
        issued_at=issued.issued_at,
        expires_at=issued.expires_at,
        fencing_token=issued.fencing_token,
        unresolved_protection=True,
    )
    try:
        verifier.verify(
            context=mutated,
            account_key="acct-1",
            purpose="trading_password",
            capability=_make_capability(operation="resolve_trading_password"),
        )
        raise AssertionError("verify should reject mutated unresolved_protection")
    except ValueError as exc:
        assert "unresolved_protection" in str(exc).lower()


def test_dm_r01_verify_rejects_mutated_validity_window() -> None:
    """Presented context with altered expires_at must be rejected."""
    verifier = SyntheticAuthorizationVerifier()
    now = datetime.now(UTC)
    issued = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="resolve_trading_password",
        ttl_seconds=300,
    )
    mutated = CredentialAuthorizationContext(
        schema_version=issued.schema_version,
        module=issued.module,
        operation=issued.operation,
        account_key=issued.account_key,
        purpose=issued.purpose,
        issued_at=issued.issued_at,
        expires_at=now + timedelta(seconds=99999),
        fencing_token=issued.fencing_token,
        unresolved_protection=issued.unresolved_protection,
    )
    try:
        verifier.verify(
            context=mutated,
            account_key="acct-1",
            purpose="trading_password",
            capability=_make_capability(operation="resolve_trading_password"),
        )
        raise AssertionError("verify should reject mutated expires_at")
    except ValueError:
        pass  # expected


def test_dm_r01_verify_rejects_mutated_capability_is_execution() -> None:
    """Presented context with altered is_execution flag must be rejected."""
    verifier = SyntheticAuthorizationVerifier()
    issued = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="resolve_trading_password",
        is_execution=False,
    )
    mutated = CredentialAuthorizationContext(
        schema_version=issued.schema_version,
        module=issued.module,
        operation=CredentialOperationCapability(
            schema_version=1,
            module="test",
            operation="resolve_trading_password",
            is_execution=True,
        ),
        account_key=issued.account_key,
        purpose=issued.purpose,
        issued_at=issued.issued_at,
        expires_at=issued.expires_at,
        fencing_token=issued.fencing_token,
        unresolved_protection=issued.unresolved_protection,
    )
    try:
        verifier.verify(
            context=mutated,
            account_key="acct-1",
            purpose="trading_password",
            capability=_make_capability(operation="resolve_trading_password", is_execution=True),
        )
        raise AssertionError("verify should reject mutated is_execution")
    except ValueError as exc:
        assert "execution" in str(exc).lower()


def test_dm_r01_verify_accepts_unmutated_context() -> None:
    """An unmutated issued context must pass verification."""
    verifier = SyntheticAuthorizationVerifier()
    issued = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="resolve_trading_password",
    )
    verifier.verify(
        context=issued,
        account_key="acct-1",
        purpose="trading_password",
        capability=_make_capability(operation="resolve_trading_password"),
    )


# ---------------------------------------------------------------------------
# DM-R02: Safe credential retirement
# ---------------------------------------------------------------------------


def test_dm_r02_confirm_rotation_rejects_fabricated_replacement_availability() -> None:
    """confirm_rotation must reject new_credential_available=True when the
    replacement secret was never written to the provider."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)

    # Write the original credential.
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="old-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    old_ref = write_result.ref

    # Rotate: stage a replacement (new secret written to provider).
    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.outcome == "success"
    operation_id = rotate_result.operation_id
    new_ref = rotate_result.ref

    # Now delete the new secret from the provider so it's no longer available.
    new_credential_id, _ = parse_credential_ref(new_ref)
    new_target = f"trishul:acct-1:{new_credential_id}"
    service._provider.delete(target=new_target)

    # Attempt confirmation with fabricated new_credential_available=True.
    handover = service._protection_authority.issue_handover_evidence(
        operation_id=operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verifier_module="test",
    )
    result = service.confirm_rotation(
        operation_id=operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=handover,
    )
    assert result.outcome == "rejected"
    assert "not resolvable" in result.reason.lower() or "not present" in result.reason.lower()


def test_dm_r02_confirm_rotation_succeeds_with_actual_replacement() -> None:
    """confirm_rotation must succeed when the replacement secret is actually
    present in the provider."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="old-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    old_ref = write_result.ref

    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.outcome == "success"
    operation_id = rotate_result.operation_id
    new_ref = rotate_result.ref

    # New secret is present in provider (written during rotate_credential).
    handover = service._protection_authority.issue_handover_evidence(
        operation_id=operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verifier_module="test",
    )
    result = service.confirm_rotation(
        operation_id=operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=handover,
    )
    assert result.outcome == "success"


def test_dm_r02_confirm_rotation_rejects_wrong_verifier_module() -> None:
    """confirm_rotation must reject handover evidence from a different module."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="old-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    old_ref = write_result.ref

    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.outcome == "success"
    operation_id = rotate_result.operation_id
    new_ref = rotate_result.ref

    # Handover evidence with verifier_module that doesn't match auth context module.
    handover = service._protection_authority.issue_handover_evidence(
        operation_id=operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verifier_module="other-module",
    )
    result = service.confirm_rotation(
        operation_id=operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=handover,
    )
    assert result.outcome == "rejected"
    assert "verifier module" in result.reason.lower()


def test_dm_r02_old_credential_preserved_when_handover_unsafe() -> None:
    """Old credential must remain available when safe handover cannot be
    established (replacement not resolvable from provider)."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)

    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="old-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    old_ref = write_result.ref

    rotate_result = service.rotate_credential(
        ref=old_ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.outcome == "success"
    operation_id = rotate_result.operation_id
    new_ref = rotate_result.ref

    # Delete the new secret from provider.
    new_credential_id, _ = parse_credential_ref(new_ref)
    new_target = f"trishul:acct-1:{new_credential_id}"
    service._provider.delete(target=new_target)

    # Attempt confirmation — must be rejected, old credential retained.
    handover = service._protection_authority.issue_handover_evidence(
        operation_id=operation_id,
        old_ref=old_ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verifier_module="test",
    )
    result = service.confirm_rotation(
        operation_id=operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=handover,
    )
    assert result.outcome == "rejected"

    # Old credential must still be resolvable.
    read_result = service.read_metadata(ref=old_ref, account_key="acct-1")
    assert read_result.outcome == "success"
    assert not read_result.metadata.is_revoked
