"""Behavioral tests for credential redaction.

Covers redaction in repr, serialization, exceptions and logs.  Secrets must
never appear in any representation that could leak to browser storage, logs,
responses or audit records.

Authorization contexts are issued through the synthetic trusted authority so
that the verifier's "issued by a trusted authority" check passes.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from trishul.contracts.credential import (
    CredentialAuthorizationContext,
    CredentialEntry,
    CredentialMetadata,
    CredentialOperationCapability,
    CredentialPurpose,
    new_credential_ref,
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
) -> CredentialAuthorizationContext:
    """Issue a trusted authorization context through the synthetic authority."""
    capability = _make_capability(operation=operation, is_execution=is_execution)
    return verifier.issue_context(
        module="test",
        operation=capability,
        account_key=account_key,
        purpose=purpose,
        fencing_token=fencing_token,
    )


def _service(verifier: SyntheticAuthorizationVerifier) -> SyntheticCredentialService:
    return SyntheticCredentialService(verifier=verifier)


def test_resolved_secret_never_in_repr() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="super-secret-value",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    assert ref is not None

    resolution = service.resolve_secret(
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
    assert resolution.is_success
    assert resolution.resolution is not None
    # The resolution repr must not contain the secret.
    repr_text = repr(resolution.resolution)
    assert "super-secret-value" not in repr_text
    assert (
        resolution.resolution.secret.get_secret_value() == "super-secret-value"
    )  # transient in memory


def test_resolved_secret_never_in_serialization() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="super-secret-value",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    resolution = service.resolve_secret(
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
    assert resolution.is_success
    json_text = resolution.resolution.model_dump_json()
    assert "super-secret-value" not in json_text


def test_credential_entry_serialization_excludes_secret() -> None:
    ref = new_credential_ref(credential_version=1)
    metadata = CredentialMetadata(
        schema_version=1,
        ref=ref,
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        created_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        version=1,
    )
    entry = CredentialEntry(schema_version=1, ref=ref, metadata=metadata)
    json_text = entry.model_dump_json()
    # No secret field exists on CredentialEntry by design.
    assert "secret" not in json_text


def test_write_result_excludes_secret() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    result = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="acct-1",
        secret="super-secret-value",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="trading_password",
            operation="write_trading_password",
        ),
    )
    assert result.is_success
    result_repr = repr(result)
    assert "super-secret-value" not in result_repr


def test_unauthorized_resolution_rejected() -> None:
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

    # Wrong account key
    result = service.resolve_secret(
        ref=ref,
        account_key="other-acct",
        purpose="trading_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="other-acct",
            purpose="trading_password",
            operation="resolve_trading_password",
        ),
    )
    assert not result.is_success
    assert result.outcome == "rejected"

    # Wrong purpose
    result = service.resolve_secret(
        ref=ref,
        account_key="acct-1",
        purpose="investor_password",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="investor_password",
            operation="resolve_investor_password",
        ),
    )
    assert not result.is_success


def test_investor_credential_not_for_execution() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="investor_password",
        provider="synthetic",
        account_key="acct-1",
        secret="investor-secret",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="investor_password",
            operation="write_investor_password",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    # Attempt to authorize investor credential for execution operation
    with pytest.raises(ValueError, match="Investor credentials must not be authorized"):
        service.resolve_secret(
            ref=ref,
            account_key="acct-1",
            purpose="investor_password",
            authorization_context=_auth_context(
                verifier=verifier,
                account_key="acct-1",
                purpose="investor_password",
                operation="execute_trade",
                is_execution=True,  # execution operation
            ),
        )


def test_metadata_redaction_in_logs() -> None:
    verifier = SyntheticAuthorizationVerifier()
    service = _service(verifier)
    write_result = service.write_credential(
        purpose="api_secret",
        provider="synthetic",
        account_key="acct-1",
        secret="sk-live-abc123",
        authorization_context=_auth_context(
            verifier=verifier,
            account_key="acct-1",
            purpose="api_secret",
            operation="write_api_secret",
        ),
    )
    assert write_result.is_success
    ref = write_result.ref
    metadata_result = service.read_metadata(ref=ref, account_key="acct-1")
    assert metadata_result.is_success
    metadata = metadata_result.metadata
    assert metadata is not None
    # Metadata JSON must not contain any secret material
    json_text = metadata.model_dump_json()
    assert "sk-live-abc123" not in json_text


def test_revoked_credential_resolution_rejected() -> None:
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
    # Revoke: requires authoritative protection evidence
    credential_id, _ = parse_credential_ref(ref)
    revocation_evidence = service._protection_authority.issue_revocation_evidence(
        operation_id=f"revoke-{credential_id}",
        ref=ref,
        account_key="acct-1",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verifier_module="test",
    )
    revoke_result = service.revoke_credential(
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
    assert revoke_result.is_success
    # Resolution after revocation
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
    assert not result.is_success
    assert result.outcome == "rejected"
