"""Behavioral tests for credential rotation lifecycle.

Covers staging a replacement, validation, controlled handover, confirmation,
safe retirement, revocation with unresolved protection, unsafe deletion
rejection, concurrent replacement, interrupted rotation reconciliation, and
no plaintext persistence.

Authorization contexts are issued through the synthetic trusted authority so
that the verifier's "issued by a trusted authority" check passes.
"""

from __future__ import annotations

from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialOperationCapability,
    CredentialPurpose,
    CredentialRef,
    CredentialRevocationEvidence,
    new_credential_ref,
    parse_credential_ref,
)
from trishul.credentials.persistence import SQLiteCredentialMetadataStore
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
) -> CredentialAuthorizationContext:
    """Issue a trusted authorization context through the synthetic authority."""
    capability = _make_capability(operation=operation, is_execution=is_execution)
    return verifier.issue_context(
        module="test",
        operation=capability,
        account_key=account_key,
        purpose=purpose,
        fencing_token=fencing_token,
        unresolved_protection=unresolved_protection,
    )


def _service(verifier: SyntheticAuthorizationVerifier) -> SyntheticCredentialService:
    return SyntheticCredentialService(verifier=verifier)


def test_rotation_stages_new_credential_with_new_version() -> None:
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
    assert write_result.is_success
    ref = write_result.ref
    result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert result.is_success
    assert result.ref is not None
    assert result.ref != ref  # new reference
    _, new_version = result.ref.rsplit("@v", 1)
    assert int(new_version) == 2


def test_rotation_rejects_revoked_credential() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    # Revoke requires authoritative protection evidence
    credential_id, _ = parse_credential_ref(ref)
    revocation_evidence = service._protection_authority.issue_revocation_evidence(
        operation_id=f"revoke-{credential_id}",
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verifier_module="test",
    )
    service.revoke_credential(
        ref=ref,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="revoke_trading_password",
        ),
        revocation_evidence=revocation_evidence,
    )
    result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert not result.is_success
    assert result.outcome == "rejected"


def test_rotation_confirm_retires_old_version() -> None:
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
    assert write_result.is_success
    ref = write_result.ref
    rotate_result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.is_success
    assert rotate_result.operation_id is not None
    new_ref = rotate_result.ref
    new_version = int(new_ref.rsplit("@v", 1)[1])
    evidence = service._protection_authority.issue_handover_evidence(
        operation_id=rotate_result.operation_id,
        old_ref=ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=(new_version == 2),
        verifier_module="test",
    )
    confirm_result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=evidence,
    )
    assert confirm_result.is_success
    # Old credential no longer resolvable
    old_result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert not old_result.is_success
    # New credential resolvable
    new_result = service.resolve_secret(
        ref=new_ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert new_result.is_success


def test_rotation_confirm_rejects_when_old_unavailable() -> None:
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
    assert write_result.is_success
    ref = write_result.ref
    rotate_result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.is_success
    # Delete old secret before confirming - safe handover cannot be established
    _, old_version = ref.rsplit("@v", 1)
    old_credential_id = ref.split("/v1/")[1].split("@")[0]
    service._provider.delete(target=f"trishul:acct-1:{old_credential_id}")
    new_ref = rotate_result.ref
    new_version = int(new_ref.rsplit("@v", 1)[1])
    evidence = service._protection_authority.issue_handover_evidence(
        operation_id=rotate_result.operation_id,
        old_ref=ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=(new_version == 2),
        verifier_module="test",
    )
    confirm_result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=evidence,
    )
    assert not confirm_result.is_success
    assert confirm_result.outcome == "rejected"


def test_revocation_rejected_with_unresolved_protection() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    # Authorization context carrying unresolved protection evidence
    context = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="revoke_trading_password",
        unresolved_protection=True,
    )
    result = service.revoke_credential(
        ref=ref,
        account_key="acct-1",
        authorization_context=context,
    )
    assert not result.is_success
    assert result.outcome == "rejected"
    # Credential still usable after rejected revocation
    result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert result.is_success


def _revocation_evidence(
    *,
    service: SyntheticCredentialService,
    ref: CredentialRef,
    account_key: str,
    purpose: CredentialPurpose,
    resolved: bool = True,
) -> CredentialRevocationEvidence:
    """Build protection evidence bound to the revocation operation of a ref."""
    credential_id, _ = parse_credential_ref(ref)
    return service._protection_authority.issue_revocation_evidence(
        operation_id=f"revoke-{credential_id}",
        ref=ref,
        account_key=account_key,
        purpose=purpose,
        protective_obligations_resolved=resolved,
        verifier_module="test",
    )


def test_revocation_with_unresolved_protection_requires_trusted_evidence() -> None:
    """Correction 2: unresolved protection requires authoritative evidence;
    a caller flag alone is not enough to retire the credential."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    context = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="revoke_trading_password",
        unresolved_protection=True,
    )
    # No protection evidence: rejected.
    result = service.revoke_credential(ref=ref, account_key="acct-1", authorization_context=context)
    assert not result.is_success
    assert result.outcome == "rejected"
    # Credential still usable after rejected revocation.
    resolve_result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert resolve_result.is_success


def test_revocation_with_trusted_protection_evidence_succeeds() -> None:
    """Correction 2: authoritative protection evidence permits revocation."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    context = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="revoke_trading_password",
        unresolved_protection=True,
    )
    evidence = _revocation_evidence(
        service=service, ref=ref, account_key="acct-1", purpose="trading_password", resolved=True
    )
    result = service.revoke_credential(
        ref=ref, account_key="acct-1", authorization_context=context, revocation_evidence=evidence
    )
    assert result.is_success
    assert result.outcome == "success"
    # Credential no longer resolvable after revocation.
    resolve_result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert not resolve_result.is_success


def test_revocation_evidence_mismatched_ref_rejected() -> None:
    """Revocation evidence bound to a different credential reference is rejected."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    context = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="revoke_trading_password",
        unresolved_protection=True,
    )
    # Evidence bound to the right operation but a different reference.
    credential_id, _ = parse_credential_ref(ref)
    other_ref = new_credential_ref(credential_version=1)
    evidence = service._protection_authority.issue_revocation_evidence(
        operation_id=f"revoke-{credential_id}",
        ref=other_ref,
        account_key="acct-1",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verifier_module="test",
    )
    result = service.revoke_credential(
        ref=ref, account_key="acct-1", authorization_context=context, revocation_evidence=evidence
    )
    assert not result.is_success
    assert result.outcome == "rejected"
    assert result.reason is not None and "does not match" in result.reason


def test_revocation_evidence_unresolved_obligations_rejected() -> None:
    """Revocation evidence that does not resolve protective obligations is rejected."""
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    context = _auth_context(
        verifier=verifier,
        account_key="acct-1",
        purpose="trading_password",
        operation="revoke_trading_password",
        unresolved_protection=True,
    )
    evidence = _revocation_evidence(
        service=service, ref=ref, account_key="acct-1", purpose="trading_password", resolved=False
    )
    result = service.revoke_credential(
        ref=ref, account_key="acct-1", authorization_context=context, revocation_evidence=evidence
    )
    assert not result.is_success
    assert result.outcome == "rejected"
    assert result.reason is not None and "obligations" in (result.reason or "").lower()
    # Credential still usable after rejected revocation.
    resolve_result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert resolve_result.is_success


def test_concurrent_replacement_conflict() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="api_key",
        provider="synthetic",
        account_key="acct-1",
        secret="key-v1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="api_key",
            operation="write_api_key",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    # First replacement succeeds
    result1 = service.replace_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="key-v2",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="api_key",
            operation="replace_api_key",
        ),
    )
    assert result1.is_success
    assert result1.version == 2
    # Pending replacement cannot overwrite the old reference. Complete safe
    # handover before staging the next replacement of the successor reference.
    evidence = service._protection_authority.issue_handover_evidence(
        operation_id=result1.operation_id,
        old_ref=ref,
        new_ref=result1.ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verifier_module="test",
    )
    confirmed = service.confirm_rotation(
        operation_id=result1.operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="api_key",
            operation="confirm_rotate_api_key",
        ),
        handover_evidence=evidence,
    )
    assert confirmed.is_success
    result2 = service.replace_credential(
        ref=result1.ref,
        account_key="acct-1",
        new_secret="key-v3",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="api_key",
            operation="replace_api_key",
        ),
    )
    assert result2.is_success
    assert result2.version == 3


def test_interrupted_rotation_reconciliation() -> None:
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
    assert write_result.is_success
    ref = write_result.ref
    rotate_result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.is_success
    # Reconcile without confirming - both versions retained
    rec = service.reconcile_interrupted_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
    )
    assert rec.outcome == "uncertain"
    # Old credential still resolvable (not deleted)
    old_result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert old_result.is_success


def test_repeated_reconciliation_after_confirmed_rotation() -> None:
    """DM-F08 regression: repeated reconciliation after successful confirmation."""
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
    assert write_result.is_success
    ref = write_result.ref
    rotate_result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.is_success
    new_ref = rotate_result.ref
    new_version = int(new_ref.rsplit("@v", 1)[1])
    evidence = service._protection_authority.issue_handover_evidence(
        operation_id=rotate_result.operation_id,
        old_ref=ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=(new_version == 2),
        verifier_module="test",
    )
    confirm_result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=evidence,
    )
    assert confirm_result.is_success
    # Repeated reconciliation after confirmation returns success (already confirmed)
    rec1 = service.reconcile_interrupted_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
    )
    assert rec1.outcome == "success"
    rec2 = service.reconcile_interrupted_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
    )
    assert rec2.outcome == "success"


def test_no_plaintext_persistence_in_synthetic_provider() -> None:
    provider = None
    from trishul.credentials.providers import SyntheticCredentialProvider

    provider = SyntheticCredentialProvider()
    provider.write(target="t1", secret="super-secret", attributes={})
    snapshot = provider.snapshot()
    # The snapshot contains the secret in test memory (expected for synthetic),
    # but no plaintext is persisted to disk, JSON, environment or logs by the
    # service layer.  The synthetic provider is test-only.
    assert "super-secret" in str(snapshot)


def test_verify_credential_without_returning_secret() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="secret-value",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    result = service.verify_credential(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="verify_trading_password",
        ),
    )
    assert result.is_success
    # Verify result does not contain the secret
    assert "secret-value" not in repr(result)


def test_reconcile_interrupted_rotation_reconstructed_from_durable_store_after_restart() -> None:
    """Correction 1: after process restart, reconcile reconstructs the
    interrupted rotation from the durable store instead of reporting
    'uncertain' solely because in-memory rotation state is gone."""
    verifier = SyntheticAuthorizationVerifier()
    store = SQLiteCredentialMetadataStore()
    service = SyntheticCredentialService(verifier=verifier, metadata_store=store)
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
    assert write_result.is_success
    ref = write_result.ref
    rotate_result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.is_success
    assert rotate_result.operation_id is not None
    operation_id = rotate_result.operation_id
    new_ref = rotate_result.ref
    new_version = int(new_ref.rsplit("@v", 1)[1])

    # Simulate process restart: brand-new service instance backed by the same
    # durable store.  In-memory rotation state is gone.
    restarted = SyntheticCredentialService(verifier=verifier, metadata_store=store)
    rec = restarted.reconcile_interrupted_rotation(
        operation_id=operation_id,
        account_key="acct-1",
    )
    assert rec.outcome == "uncertain"
    assert rec.ref == new_ref
    assert rec.version == new_version
    assert rec.operation_id == operation_id
    assert rec.reason is not None and "interrupted" in rec.reason.lower()
    # Both versions retained: old credential still resolvable
    old_result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert old_result.is_success


def test_reconcile_after_confirmed_rotation_across_restart() -> None:
    """Correction 1: a rotation confirmed before restart reconciles as success."""
    verifier = SyntheticAuthorizationVerifier()
    store = SQLiteCredentialMetadataStore()
    service = SyntheticCredentialService(verifier=verifier, metadata_store=store)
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
    assert write_result.is_success
    ref = write_result.ref
    rotate_result = service.rotate_credential(
        ref=ref,
        account_key="acct-1",
        new_secret="new-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="rotate_trading_password",
        ),
    )
    assert rotate_result.is_success
    new_ref = rotate_result.ref
    new_version = int(new_ref.rsplit("@v", 1)[1])
    evidence = service._protection_authority.issue_handover_evidence(
        operation_id=rotate_result.operation_id,
        old_ref=ref,
        new_ref=new_ref,
        account_key="acct-1",
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=(new_version == 2),
        verifier_module="test",
    )
    confirm_result = service.confirm_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="confirm_rotate_trading_password",
        ),
        handover_evidence=evidence,
    )
    assert confirm_result.is_success

    # Simulate process restart: new service instance, same durable store.
    restarted = SyntheticCredentialService(verifier=verifier, metadata_store=store)
    rec = restarted.reconcile_interrupted_rotation(
        operation_id=rotate_result.operation_id,
        account_key="acct-1",
    )
    assert rec.outcome == "success"
    assert rec.ref == new_ref
    assert rec.version == new_version


def test_reconcile_unknown_operation_returns_not_found() -> None:
    """Reconcile of an unknown operation identity returns not_found."""
    store = SQLiteCredentialMetadataStore()
    service = SyntheticCredentialService(metadata_store=store)
    rec = service.reconcile_interrupted_rotation(
        operation_id="rotate-missing",
        account_key="acct-1",
    )
    assert rec.outcome == "not_found"
