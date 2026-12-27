import json
import os
import runpy
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest

from trishul.contracts.credential import CredentialOperationCapability, SyntheticProtectionAuthority
from trishul.credentials.correlation import CredentialCorrelation
from trishul.credentials.persistence import SQLiteCredentialMetadataStore
from trishul.credentials.providers import SyntheticCredentialProvider
from trishul.credentials.synthetic import SyntheticAuthorizationVerifier, SyntheticCredentialService
from trishul.management_api.principals import Grant
from trishul.management_api.receipts import Journal
from trishul.management_api.service import disposable_routes
from trishul.management_api.workspace import create_workspace

_fixtures = runpy.run_path(str(Path(__file__).with_name("test_review_remediation.py")))
client = _fixtures["client"]
https = _fixtures["https"]
protection_fixture = _fixtures["protection_fixture"]
records = _fixtures["records"]

ACCOUNTS = ("a", "b")
KEY = b"credential correlation fixture".ljust(32, b"!")
SECRET = "synthetic-correlation-secret-never-on-disk"
DECLARATION = {"purpose": "trading_password", "secret": SECRET}


def principals():
    entries = records()
    grant = entries["operator"].principal.grants[1]
    grant = replace(grant, scopes=grant.scopes | {"credential:replace", "credential:handover"})
    main = entries["operator"]
    entries["operator"] = replace(
        main,
        principal=replace(
            main.principal, grants=(grant, Grant("b", grant.module, grant.purpose, grant.scopes))
        ),
    )
    return entries


def workspace(identifier, **kwargs):
    return disposable_routes(
        principals(), ACCOUNTS, workspace_id=identifier, workspace_key=KEY, **kwargs
    )


def handover(authority, operation):
    return authority.issue_handover_evidence(
        operation_id=operation.operation_id,
        old_ref=operation.ref,
        new_ref=operation.new_ref,
        account_key=operation.account_key,
        new_credential_available=True,
        required_permissions_verified=True,
        consumer_handover_confirmed=True,
        protective_obligations_preserved=True,
        credential_version_match=True,
        verifier_module="shiva",
    )


def _fixture_exit(identifier, action, stage, state_path):
    """Run one original command and terminate without unwinding any resource."""
    marker = Path(state_path)
    protection = protection_fixture()
    authority = protection["protection"]
    with workspace(identifier, **protection, handover=lambda op: handover(authority, op)) as (
        api,
        accounts,
    ):
        request = client(api)
        entry = f"accounts/{next(iter(accounts))}/credentials"
        path, payload, etag = entry, DECLARATION, None
        if action != "write":
            created = request(entry, DECLARATION)
            item = "credentials/" + created.body["result"]["handle"]
            if action == "confirm_rotate":
                staged = request(
                    item + "/rotation-requests",
                    {"new_secret": SECRET},
                    etag=request(item).body["etag"],
                )
                item = "credential-operations/" + staged.body["result"]["handle"]
            command = {
                "rotate": "rotation-requests",
                "replace": "replacement-requests",
                "revoke": "revocation-requests",
                "confirm_rotate": "handover-requests",
            }[action]
            path, etag = f"{item}/{command}", request(item).body["etag"]
            payload = {"new_secret": SECRET} if action in {"replace", "rotate"} else {}
        key = str(uuid4())
        execute = CredentialCorrelation.execute

        def identify(self, identity, *args, **kwargs):
            marker.write_text(json.dumps({"id": identity, "key": key, "path": path, "etag": etag}))
            if stage == "before_reservation":
                os._exit(73)
            return execute(self, identity, *args, **kwargs)

        CredentialCorrelation.execute = identify

        def fault(cls, name, after, *, provider=False):
            original = getattr(cls, name)

            def interrupted(self, *args, **kwargs):
                if not after:
                    os._exit(73)
                result = original(self, *args, **kwargs)
                if provider:
                    # The fixture commits only the observed provider verdict and target.
                    # It stores no credential bytes or reconstruction material.
                    with closing(sqlite3.connect(marker.with_suffix(".db"))) as db, db:
                        db.execute(
                            "CREATE TABLE effect (operation TEXT, target TEXT, accepted INTEGER)"
                        )
                        db.execute(
                            "INSERT INTO effect VALUES (?,?,?)", (name, kwargs["target"], result)
                        )
                os._exit(73)

            setattr(cls, name, interrupted)

        if stage == "reserved":
            fault(CredentialCorrelation, "_reserve", True)
        elif stage in {"provider_before", "provider_after"}:
            effect = "delete" if action in {"revoke", "confirm_rotate"} else "write"
            fault(SyntheticCredentialProvider, effect, stage == "provider_after", provider=True)
        elif stage in {"metadata_before", "metadata_after"}:
            fault(SQLiteCredentialMetadataStore, "put", stage == "metadata_after")
        elif stage == "protection":
            method = (
                "verify_handover_evidence"
                if action == "confirm_rotate"
                else "verify_revocation_evidence"
            )
            fault(SyntheticProtectionAuthority, method, True)
        elif stage == "confirmation_fence":
            fault(SQLiteCredentialMetadataStore, "claim_correlated_confirmation", True)
        elif stage == "domain_complete":
            fault(CredentialCorrelation, "_complete", False)
        elif stage == "shared_complete":
            fault(CredentialCorrelation, "_complete", True)
        response = request(path, payload, etag=etag, key=key)
        raise RuntimeError(f"fixture did not interrupt, status={response.status}")


def _fixture_recovery_exit(identifier, receipt):
    def interrupt(*args, **kwargs):
        os._exit(73)

    Journal.complete_credential = interrupt
    with workspace(identifier) as (api, _):
        client(api)(f"operations/{receipt}/recovery-inspections", {})
    raise RuntimeError("fixture did not reach journal completion")


def child(function, *args):
    bootstrap = """
import runpy, sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]).parent))
module = runpy.run_path(sys.argv[1])
module[sys.argv[2]](*sys.argv[3:])
"""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", bootstrap, __file__, function, *map(str, args)],
        check=False,
        timeout=15,
        capture_output=True,
    )
    assert result.returncode == 73, result.stderr.decode(errors="replace")


@pytest.mark.parametrize(
    ("action", "stage", "resolved"),
    [
        ("write", "before_reservation", False),
        ("write", "reserved", False),
        ("write", "provider_before", False),
        ("write", "provider_after", False),
        ("write", "metadata_before", False),
        ("write", "metadata_after", False),
        ("write", "domain_complete", True),
        ("write", "shared_complete", True),
        ("rotate", "provider_after", False),
        ("rotate", "metadata_after", True),
        ("replace", "domain_complete", True),
        ("revoke", "protection", False),
        ("revoke", "provider_after", False),
        ("revoke", "metadata_after", False),
        ("revoke", "domain_complete", True),
        ("confirm_rotate", "protection", False),
        ("confirm_rotate", "confirmation_fence", False),
        ("confirm_rotate", "provider_after", False),
        ("confirm_rotate", "metadata_after", False),
        ("confirm_rotate", "domain_complete", True),
    ],
)
def test_abrupt_exit_at_credential_boundary(tmp_path, action, stage, resolved, monkeypatch):
    # The project-owned workspace is placed under the pytest disposable directory.
    monkeypatch.setenv("TEMP", str(tmp_path))
    monkeypatch.setenv("TMP", str(tmp_path))
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    identifier = create_workspace(ACCOUNTS, KEY)
    marker = tmp_path / "fixture.json"
    child("_fixture_exit", identifier, action, stage, marker)
    original = json.loads(marker.read_text())
    status = f"operations/{original['id']}"
    inspection = status + "/recovery-inspections"
    payload = {
        "write": DECLARATION,
        "rotate": {"new_secret": SECRET},
        "replace": {"new_secret": SECRET},
        "revoke": {},
        "confirm_rotate": {},
    }[action]
    if stage == "provider_after":
        with closing(sqlite3.connect(marker.with_suffix(".db"))) as db:
            assert db.execute("SELECT accepted FROM effect").fetchone() == (1,)
    if action == "write" and stage == "domain_complete":
        child("_fixture_recovery_exit", identifier, original["id"])

    def forbidden(*args, **kwargs):
        pytest.fail("recovery called the credential provider")

    for method in ("read", "write", "delete"):
        monkeypatch.setattr(SyntheticCredentialProvider, method, forbidden)
    with workspace(identifier) as (api, accounts):
        request = client(api)
        before = request(status)
        assert before.body["phase"] == "unknown"
        assert client(api, "reviewer")(inspection, {}).status == 404
        path, etag, key = original["path"], original["etag"], original["key"]
        assert request(path, payload, etag=etag, key=key).body == before.body
        if action == "write":
            assert request(path, payload).body == {"code": "operation_held"}
            assert client(api, "reviewer")(path, payload).body == {"code": "operation_held"}
        if action == "write" and stage == "domain_complete":
            with https(api, tmp_path) as (send, *_):
                recovered = client(api, transport=send)(inspection, {})
        else:
            recovered = request(inspection, {})
        assert recovered.status == (200 if resolved else 202)
        assert recovered.body["identifier"] == original["id"]
        assert recovered.body["phase"] == ("recorded" if resolved else "unknown")
        if resolved:
            assert recovered.body["result"]["status"] == "success"
        assert request(inspection, {}) == recovered
        assert request(path, payload, etag=etag, key=key).body == recovered.body
        assert SECRET not in repr(recovered)
    for path in tmp_path.rglob("*.db*"):
        assert SECRET.encode() not in path.read_bytes()


def test_shared_identity_conflicts_and_lookup_scope(tmp_path):
    path = tmp_path / "correlation.db"
    with closing(
        SQLiteCredentialMetadataStore(database_path=str(tmp_path / "credentials.db"))
    ) as db:
        verifier = SyntheticAuthorizationVerifier()
        service = SyntheticCredentialService(metadata_store=db, verifier=verifier)
        shared = CredentialCorrelation(path, db, verifier, service)
        purpose = "trading_password"

        def authorize(account, fence, *, issuer="shiva"):
            return verifier.issue_context(
                module=issuer,
                account_key=account,
                purpose=purpose,
                fencing_token=fence,
                operation=CredentialOperationCapability(
                    module=issuer,
                    operation=f"write_{purpose}",
                    is_execution=False,
                ),
            )

        operation = uuid4().hex
        initial = authorize("a", 1)
        successful = shared.execute(operation, initial, "write", secret=SECRET)
        assert successful.is_success
        assert shared.execute(operation, initial, "write", secret=SECRET).is_uncertain
        assert (
            shared.execute(operation, authorize("b", 2), "write", secret=SECRET).outcome
            == "conflict"
        )
        assert (
            shared.execute(
                operation,
                authorize("a", 3, issuer="brahma"),
                "write",
                secret=SECRET,
            ).outcome
            == "conflict"
        )
        assert (
            shared.lookup(operation, issuer="shiva", account="b", purpose=purpose, action="write")
            is None
        )
        assert (
            shared.lookup(
                operation,
                issuer="shiva",
                account="a",
                purpose="investor_password",
                action="write",
            )
            is None
        )
        assert (
            shared.lookup(
                operation,
                issuer="shiva",
                account="a",
                purpose=purpose,
                action="revoke",
            )
            is None
        )
        assert len(db.all_for_account(account_key="a")) == 1
        assert db.all_for_account(account_key="b") == []
        assert (
            shared.lookup(
                operation,
                issuer="shiva",
                account="a",
                purpose=purpose,
                action="write",
            ).ref
            == successful.ref
        )
        verifier.revoke_fence(fencing_token=initial.fencing_token)
        with pytest.raises(ValueError):
            shared.execute(uuid4().hex, initial, "write", secret=SECRET)


def test_recovery_requires_current_entitlement_and_legacy_hold_stays(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    identifier = create_workspace(ACCOUNTS, KEY)
    entries = principals()
    with disposable_routes(entries, ACCOUNTS, workspace_id=identifier, workspace_key=KEY) as (
        api,
        accounts,
    ):
        with monkeypatch.context() as fault:

            def missing(*args, **kwargs):
                raise OSError("lost before original shared identity")

            fault.setattr(CredentialCorrelation, "execute", missing)
            request = client(api)
            receipt = request(f"accounts/{next(iter(accounts))}/credentials", DECLARATION)
        assert receipt.status == 202
        path = f"operations/{receipt.body['identifier']}/recovery-inspections"
        assert request(path, {}) == receipt
        main = entries["operator"]
        grant = replace(main.principal.grants[0], account="b")
        entries["operator"] = replace(main, principal=replace(main.principal, grants=(grant,)))
        assert request(path, {}).status == 401
        unentitled = client(api)
        assert unentitled(path, {}).status == 404
        assert unentitled(f"accounts/{list(accounts)[1]}/credentials", DECLARATION).status == 200


def test_competing_shared_reservations_execute_only_one_provider_effect(tmp_path, monkeypatch):
    with closing(SQLiteCredentialMetadataStore(database_path=str(tmp_path / "metadata.db"))) as db:
        verifier = SyntheticAuthorizationVerifier()
        shared = CredentialCorrelation(
            tmp_path / "correlation.db",
            db,
            verifier,
            SyntheticCredentialService(metadata_store=db, verifier=verifier),
        )
        original = CredentialCorrelation._reserve
        barrier = Barrier(2)

        def simultaneous(self, binding):
            barrier.wait(timeout=5)
            return original(self, binding)

        monkeypatch.setattr(CredentialCorrelation, "_reserve", simultaneous)
        operation = uuid4().hex

        def attempt(account, fence):
            context = verifier.issue_context(
                module="shiva",
                account_key=account,
                purpose="trading_password",
                fencing_token=fence,
                operation=CredentialOperationCapability(
                    module="shiva",
                    operation="write_trading_password",
                    is_execution=False,
                ),
            )
            return shared.execute(operation, context, "write", secret=SECRET).outcome

        with ThreadPoolExecutor(2) as pool:
            commands = (pool.submit(attempt, "a", 1), pool.submit(attempt, "b", 2))
            assert sorted(future.result(timeout=8) for future in commands) == [
                "conflict",
                "success",
            ]
        assert sum(len(db.all_for_account(account_key=account)) for account in ACCOUNTS) == 1


def test_foreign_protection_authority_cannot_retire_credential():
    foreign = protection_fixture()
    trusted = SyntheticProtectionAuthority()
    with disposable_routes(
        principals(),
        ACCOUNTS,
        protection=trusted,
        revocation=foreign["revocation"],
    ) as (api, accounts):
        request = client(api)
        created = request(f"accounts/{next(iter(accounts))}/credentials", DECLARATION)
        item = "credentials/" + created.body["result"]["handle"]
        original = request(item).body
        denied = request(item + "/revocation-requests", {}, etag=original["etag"])
        assert denied.body["result"]["status"] == "rejected"
        assert request(item).body == original
