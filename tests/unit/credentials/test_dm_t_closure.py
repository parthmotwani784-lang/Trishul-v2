"""DM-T07--T08: genuine authorization must preserve protection."""

from trishul.contracts.credential import CredentialOperationCapability, parse_credential_ref
from trishul.credentials.synthetic import SyntheticAuthorizationVerifier, SyntheticCredentialService


def context(verifier, operation, unresolved=False):
    return verifier.issue_context(
        module="fixture",
        operation=CredentialOperationCapability(
            module="fixture", operation=operation, is_execution=False
        ),
        account_key="account",
        purpose="trading_password",
        fencing_token=1,
        unresolved_protection=unresolved,
    )


def credential():
    verifier = SyntheticAuthorizationVerifier()
    service = SyntheticCredentialService(verifier=verifier)
    written = service.write_credential(
        account_key="account",
        purpose="trading_password",
        provider="synthetic",
        secret="synthetic-original",
        authorization_context=context(verifier, "write_trading_password"),
    )
    return service, verifier, written.ref


def read_original(service, ref):
    identifier, _ = parse_credential_ref(ref)
    entry = service._provider.read(target=f"trishul:account:{identifier}")
    return entry[0] if entry is not None else None


def test_dm_t07_replacement_preserves_original_with_unresolved_protection():
    service, verifier, ref = credential()
    service.replace_credential(
        ref=ref,
        account_key="account",
        new_secret="synthetic-replacement",
        authorization_context=context(verifier, "replace_trading_password", True),
    )
    assert read_original(service, ref) == "synthetic-original"
    assert service.read_metadata(ref=ref, account_key="account").metadata.version == 1


def test_dm_t08_authentic_negative_handover_retains_original():
    service, verifier, ref = credential()
    staged = service.rotate_credential(
        ref=ref,
        account_key="account",
        new_secret="synthetic-new",
        authorization_context=context(verifier, "rotate_trading_password", True),
    )
    evidence = service._protection_authority.issue_handover_evidence(
        operation_id=staged.operation_id,
        old_ref=ref,
        new_ref=staged.ref,
        account_key="account",
        new_credential_available=True,
        required_permissions_verified=False,
        consumer_handover_confirmed=False,
        protective_obligations_preserved=False,
        credential_version_match=False,
        verifier_module="fixture",
    )
    result = service.confirm_rotation(
        operation_id=staged.operation_id,
        account_key="account",
        authorization_context=context(verifier, "confirm_rotate_trading_password", True),
        handover_evidence=evidence,
    )
    assert result.outcome == "rejected"
    assert read_original(service, ref) == "synthetic-original"
