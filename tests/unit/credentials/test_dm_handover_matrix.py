"""Substantive handover verdicts, competing mutations and interrupted effects."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import product
from threading import Barrier

import pytest

from trishul.contracts.credential import parse_credential_ref
from trishul.credentials.persistence import SQLiteCredentialMetadataStore
from trishul.credentials.synthetic import SyntheticAuthorizationVerifier, SyntheticCredentialService

CONDITIONS = [
    "new_credential_available",
    "required_permissions_verified",
    "consumer_handover_confirmed",
    "protective_obligations_preserved",
    "credential_version_match",
]


def auth(verifier, operation):
    from trishul.contracts.credential import CredentialOperationCapability

    return verifier.issue_context(
        module="fixture",
        operation=CredentialOperationCapability(
            module="fixture", operation=f"{operation}_trading_password", is_execution=False
        ),
        account_key="account",
        purpose="trading_password",
        fencing_token=1,
        unresolved_protection=True,
    )


def setup(tmp_path):
    verifier = SyntheticAuthorizationVerifier()
    store = SQLiteCredentialMetadataStore(database_path=str(tmp_path / "credentials.sqlite"))
    service = SyntheticCredentialService(verifier=verifier, metadata_store=store)
    written = service.write_credential(
        purpose="trading_password",
        provider="synthetic",
        account_key="account",
        secret="synthetic-old",
        authorization_context=auth(verifier, "write"),
    )
    return service, verifier, written.ref


def stage(service, verifier, ref, entry="rotate_credential"):
    return getattr(service, entry)(
        ref=ref,
        account_key="account",
        new_secret="synthetic-new",
        authorization_context=auth(
            verifier, "replace" if entry == "replace_credential" else "rotate"
        ),
    )


def evidence(service, ref, staged, **changes):
    values = dict.fromkeys(CONDITIONS, True)
    values.update(changes)
    return service._protection_authority.issue_handover_evidence(
        operation_id=staged.operation_id,
        old_ref=ref,
        new_ref=staged.ref,
        account_key="account",
        verifier_module="fixture",
        **values,
    )


def original(service, ref):
    identifier, _ = parse_credential_ref(ref)
    return service._provider.read(target=f"trishul:account:{identifier}")


@pytest.mark.parametrize("conditions", list(product([False, True], repeat=5)))
@pytest.mark.parametrize("entry", ["replace_credential", "rotate_credential"])
def test_all_mandatory_handover_conditions(tmp_path, conditions, entry):
    service, verifier, ref = setup(tmp_path)
    staged = stage(service, verifier, ref, entry)
    assert staged.is_success
    result = service.confirm_rotation(
        operation_id=staged.operation_id,
        account_key="account",
        authorization_context=auth(verifier, "confirm_rotate"),
        handover_evidence=evidence(
            service, ref, staged, **dict(zip(CONDITIONS, conditions, strict=True))
        ),
    )
    if all(conditions):
        assert result.is_success
        assert original(service, ref) is None
        assert service.read_metadata(ref=ref, account_key="account").metadata.is_revoked
    else:
        assert result.outcome == "rejected"
        assert original(service, ref)[0] == "synthetic-old"
        assert not service.read_metadata(ref=ref, account_key="account").metadata.is_revoked
        assert (
            service._metadata.get_operation(operation_id=staged.operation_id).rotation_phase
            == "staged"
        )


@pytest.mark.parametrize("attack", ["stale", "future", "revoked", "foreign-ref", "altered"])
def test_rejected_evidence_retains_both_credentials(tmp_path, monkeypatch, attack):
    import trishul.contracts.credential as contracts

    service, verifier, ref = setup(tmp_path)
    staged = stage(service, verifier, ref)
    if attack in {"stale", "future"}:
        # The fixture issuer uses datetime imported locally. Patching datetime's
        # module binding controls issuance, without changing the issued object.
        import datetime as datetime_module

        base_time = datetime.now(UTC)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return base_time + timedelta(seconds=-301 if attack == "stale" else 301)

        with monkeypatch.context() as scoped:
            scoped.setattr(datetime_module, "datetime", Clock)
            proof = evidence(service, ref, staged)
    else:
        proof = evidence(service, ref, staged)
    if attack == "revoked":
        service._protection_authority.revoke(evidence_id=proof.evidence_id)
    elif attack == "foreign-ref":
        proof = service._protection_authority.issue_handover_evidence(
            operation_id=staged.operation_id,
            old_ref=contracts.new_credential_ref(),
            new_ref=staged.ref,
            account_key="account",
            verifier_module="fixture",
            **dict.fromkeys(CONDITIONS, True),
        )
    elif attack == "altered":
        proof = proof.model_copy(update={"consumer_handover_confirmed": False})
    result = service.confirm_rotation(
        operation_id=staged.operation_id,
        account_key="account",
        authorization_context=auth(verifier, "confirm_rotate"),
        handover_evidence=proof,
    )
    assert result.outcome == "rejected"
    assert original(service, ref)[0] == "synthetic-old"
    assert original(service, staged.ref)[0] == "synthetic-new"


@pytest.mark.parametrize("entry", ["replace_credential", "rotate_credential"])
@pytest.mark.parametrize("failure", ["before-write", "after-write", "metadata"])
def test_failed_staging_retains_original_and_blocks_blind_retry(
    tmp_path, monkeypatch, entry, failure
):
    service, verifier, ref = setup(tmp_path)
    write = service._provider.write
    put = service._metadata.put

    def failing_write(**kwargs):
        if failure == "after-write":
            write(**kwargs)
        raise OSError("synthetic failure")

    def failing_put(**kwargs):
        raise OSError("synthetic persistence failure")

    with monkeypatch.context() as scoped:
        if failure == "metadata":
            scoped.setattr(service._metadata, "put", failing_put)
        else:
            scoped.setattr(service._provider, "write", failing_write)
        result = stage(service, verifier, ref, entry)
    assert result.is_uncertain
    assert original(service, ref)[0] == "synthetic-old"
    assert not service.read_metadata(ref=ref, account_key="account").metadata.is_revoked
    assert stage(service, verifier, ref, entry).outcome == "conflict"
    assert put is not None


def test_competing_replacements_share_durable_claim(tmp_path):
    service, verifier, ref = setup(tmp_path)
    other = SyntheticCredentialService(
        provider=service._provider,
        verifier=verifier,
        metadata_store=SQLiteCredentialMetadataStore(
            database_path=str(tmp_path / "credentials.sqlite")
        ),
    )
    barrier = Barrier(2)
    authorization = auth(verifier, "replace")

    def replace(current):
        barrier.wait()
        return current.replace_credential(
            ref=ref,
            account_key="account",
            new_secret="synthetic-new",
            authorization_context=authorization,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(replace, current) for current in (service, other)]
        results = [job.result() for job in jobs]
    assert sorted(r.outcome for r in results) == ["conflict", "success"]
    assert original(service, ref)[0] == "synthetic-old"
    assert len(service._metadata.list_operations(kind="rotate")) == 1


@pytest.mark.parametrize("target", ["old", "new"])
def test_direct_revocation_cannot_delete_pending_rotation_credentials(tmp_path, target):
    service, verifier, ref = setup(tmp_path)
    staged = stage(service, verifier, ref)
    target_ref = ref if target == "old" else staged.ref
    identifier, _ = parse_credential_ref(target_ref)
    proof = service._protection_authority.issue_revocation_evidence(
        operation_id=f"revoke-{identifier}",
        ref=target_ref,
        account_key="account",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verifier_module="fixture",
    )
    result = service.revoke_credential(
        ref=target_ref,
        account_key="account",
        authorization_context=auth(verifier, "revoke"),
        revocation_evidence=proof,
    )
    assert result.outcome == "conflict"
    assert original(service, ref) is not None
    assert original(service, staged.ref) is not None


def test_replacement_recovery_requires_new_positive_handover(tmp_path):
    service, verifier, ref = setup(tmp_path)
    staged = stage(service, verifier, ref, "replace_credential")
    provider = service._provider
    authority = service._protection_authority
    service.close()
    restarted = SyntheticCredentialService(
        provider=provider,
        verifier=verifier,
        protection_authority=authority,
        metadata_store=SQLiteCredentialMetadataStore(
            database_path=str(tmp_path / "credentials.sqlite")
        ),
    )
    assert restarted.reconcile_interrupted_rotation(
        operation_id=staged.operation_id, account_key="account"
    ).is_uncertain
    proof = evidence(restarted, ref, staged)
    assert restarted.confirm_rotation(
        operation_id=staged.operation_id,
        account_key="account",
        authorization_context=auth(verifier, "confirm_rotate"),
        handover_evidence=proof,
    ).is_success
    assert original(restarted, ref) is None


def test_interrupted_retirement_is_not_blindly_repeated(tmp_path, monkeypatch):
    service, verifier, ref = setup(tmp_path)
    staged = stage(service, verifier, ref)
    proof = evidence(service, ref, staged)

    def fail_delete(**kwargs):
        raise OSError("synthetic interrupted delete")

    with monkeypatch.context() as scoped:
        scoped.setattr(service._provider, "delete", fail_delete)
        result = service.confirm_rotation(
            operation_id=staged.operation_id,
            account_key="account",
            authorization_context=auth(verifier, "confirm_rotate"),
            handover_evidence=proof,
        )
    assert result.is_uncertain
    assert original(service, ref) is not None
    repeated = service.confirm_rotation(
        operation_id=staged.operation_id,
        account_key="account",
        authorization_context=auth(verifier, "confirm_rotate"),
        handover_evidence=evidence(service, ref, staged),
    )
    assert repeated.is_uncertain
    assert original(service, ref) is not None
    assert (
        service._metadata.get_operation(operation_id=staged.operation_id).rotation_phase
        == "confirming"
    )


def test_revocation_requires_authorized_consumer_scope(tmp_path):
    service, verifier, ref = setup(tmp_path)
    identifier, _ = parse_credential_ref(ref)
    proof = service._protection_authority.issue_revocation_evidence(
        operation_id=f"revoke-{identifier}",
        ref=ref,
        account_key="account",
        purpose="trading_password",
        protective_obligations_resolved=True,
        verifier_module="foreign",
    )
    result = service.revoke_credential(
        ref=ref,
        account_key="account",
        authorization_context=auth(verifier, "revoke"),
        revocation_evidence=proof,
    )
    assert result.outcome == "rejected"
    assert original(service, ref)[0] == "synthetic-old"


def test_revoked_original_cannot_be_replaced(tmp_path):
    service, verifier, ref = setup(tmp_path)
    staged = stage(service, verifier, ref)
    assert service.confirm_rotation(
        operation_id=staged.operation_id,
        account_key="account",
        authorization_context=auth(verifier, "confirm_rotate"),
        handover_evidence=evidence(service, ref, staged),
    ).is_success
    assert stage(service, verifier, ref, "replace_credential").outcome == "rejected"


def test_credential_v3_migration_failure_is_atomic(tmp_path, monkeypatch):
    import sqlite3

    path = str(tmp_path / "v2.sqlite")
    conn = sqlite3.connect(path)
    for _, sql in SQLiteCredentialMetadataStore._MIGRATIONS[:2]:
        for statement in sql.split(";"):
            if statement.strip():
                conn.execute(statement)
    conn.execute("INSERT INTO credential_schema_meta VALUES ('schema_version', '2')")
    conn.commit()
    conn.close()
    migrations = [
        *SQLiteCredentialMetadataStore._MIGRATIONS[:2],
        (
            3,
            "CREATE TABLE credential_mutation_claims (ref TEXT PRIMARY KEY, operation_id TEXT); INVALID SQL;",
        ),
    ]
    with monkeypatch.context() as scoped:
        scoped.setattr(SQLiteCredentialMetadataStore, "_MIGRATIONS", migrations)
        with pytest.raises(sqlite3.OperationalError):
            SQLiteCredentialMetadataStore(database_path=path)
    conn = sqlite3.connect(path)
    assert (
        conn.execute(
            "SELECT value FROM credential_schema_meta WHERE key='schema_version'"
        ).fetchone()[0]
        == "2"
    )
    assert (
        conn.execute(
            "SELECT name FROM sqlite_master WHERE name='credential_mutation_claims'"
        ).fetchone()
        is None
    )
    conn.close()
    reopened = SQLiteCredentialMetadataStore(database_path=path)
    assert reopened.migrate() == 3
