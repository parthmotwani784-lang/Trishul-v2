import json
import runpy
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import pytest

from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import SyntheticApplicationDelegate
from trishul.credentials.providers import SyntheticCredentialProvider
from trishul.management_api.domain import Credentials
from trishul.management_api.errors import Denied
from trishul.management_api.principals import Grant, Principal
from trishul.management_api.sessions import LoginRecord
from trishul.management_api.workspace import create_workspace
from trishul.management_ui import registry
from trishul.management_ui.registry import RegistrationInput, Registry

_existing = runpy.run_path(str(Path(__file__).with_name("test_workspace.py")))
Client = _existing["BrowserClient"]
host = _existing["host"]
issue_tls = _existing["issue_tls"]
API = "/management/v1"
ENTRY = {
    "alias": "Fixture-0042",
    "platform": "fixture-terminal",
    "broker": "fixture-broker",
    "server": "fixture-server",
    "account_type": "evaluation",
    "account_number": "000042",
    "login_id": "fixture-login",
    "currency": "USD",
}


@pytest.fixture
def tls(tmp_path):
    return issue_tls(tmp_path)


def register(client, values=None, *, key=None):
    return client.send("/workspace/registration", ENTRY | (values or {}), key=key)


def use_registry_grants(entries, name, *scopes):
    old = entries[name]
    entries[name] = LoginRecord(
        Principal(name, old.principal.epoch + 1, (Grant("", "shiva", "", frozenset(scopes)),)),
        old.verifier,
    )


def test_registry_read_cannot_reach_credential_effect(tls, monkeypatch):
    cert, key = tls
    entered = []

    def observe_boundary(self, *args, **kwargs):
        entered.append(True)
        raise RuntimeError("provider invocation disabled in this test")

    monkeypatch.setattr(Credentials, "write", observe_boundary)
    with host(cert, key, cert, registered=True) as (port, entries):
        client = Client(port, cert)
        client.login()
        account = register(client)[2]["account_handle"]
        use_registry_grants(entries, "operator", "registry:read")
        assert client.send("/workspace/context")[0] == 401
        fresh = Client(port, cert)
        fresh.login()
        assert fresh.send("/workspace/directory")[2]["items"][0]["handle"] == account
        status, _, _ = fresh.send(
            f"{API}/accounts/{account}/credentials",
            {"purpose": "trading_password", "secret": "synthetic-fixture"},
        )
        assert entered == []
        assert status == 404


def test_registry_permissions_are_independent_and_recovery_rechecks_grants(tls, monkeypatch):
    cert, key = tls
    with host(cert, key, cert, registered=True) as (port, entries):
        initial = Client(port, cert)
        initial.login()
        registration_key = str(uuid4())
        account = register(initial, key=registration_key)[2]["account_handle"]
        target = f"{API}/accounts/{account}"
        context = initial.send("/workspace/accounts/" + account)[2]
        body = {
            "module": "shiva",
            "payload": context["configuration"] | {"alias": context["alias"]},
        }

        def fresh(*scopes):
            use_registry_grants(entries, "operator", "registry:read", *scopes)
            browser = Client(port, cert)
            browser.login()
            return browser

        registrar = fresh("registry:register")
        assert registrar.send("/workspace/registration/" + registration_key)[0] == 200
        assert registrar.send(target + "/configurations", body)[0] == 404
        editor = fresh("registry:configure")
        assert editor.send("/workspace/registration/" + registration_key)[0] == 404
        assert register(editor, {"account_number": "00051", "alias": "independent"})[0] == 404
        status, _, record = editor.send(target + "/configurations", body)
        assert status == 200
        draft = record["result"]
        path = f"{API}/configurations/{draft['handle']}"
        current = editor.send(
            path + "/validation-requests", {"desired_version": 1}, etag=draft["etag"]
        )[2]["result"]
        current = editor.send(
            path + "/approval-requests", {"desired_version": 1}, etag=current["etag"]
        )[2]["result"]
        decision = {"desired_version": 1, "decision": "approve"}
        assert editor.send(path + "/approvals", decision, etag=current["etag"])[0] == 404
        approver = fresh("registry:approve")
        assert (
            approver.send(
                path + "/revision-requests",
                {"alias": "changed", "desired_version": 1},
                etag=current["etag"],
            )[0]
            == 404
        )
        approved = approver.send(path + "/approvals", decision, etag=current["etag"])[2]["result"]
        assert (
            approver.send(
                path + "/application-requests", {"desired_version": 1}, etag=approved["etag"]
            )[0]
            == 404
        )
        credentials = fresh("registry:credentials")

        def unconfirmed(self, **kwargs):
            raise OSError("synthetic acknowledgement unavailable")

        monkeypatch.setattr(SyntheticCredentialProvider, "write", unconfirmed)
        status, _, held = credentials.send(
            target + "/credentials", {"purpose": "trading_password", "secret": "fixture"}
        )
        assert status == 202 and held["phase"] == "unknown"
        receipt = f"{API}/operations/{held['identifier']}"
        assert credentials.send(receipt)[0] == 200
        assert credentials.send(receipt + "/recovery-inspections", {})[0] == 404
        recovery_only = fresh("registry:recover")
        assert credentials.send(receipt)[0] == 401
        assert recovery_only.send(receipt)[0] == 404
        assert recovery_only.send(receipt + "/recovery-inspections", {})[0] == 404
        recovery_owner = fresh("registry:credentials", "registry:recover", "registry:lifecycle")
        assert recovery_owner.send(receipt + "/recovery-inspections", {})[2] == held
        assert recovery_owner.send(target + "/pause", {})[0] in {404, 405}
        other = Client(port, cert)
        other.login("reviewer")
        assert other.send(receipt)[0] == 404
        assert other.send(receipt + "/recovery-inspections", {})[0] == 404


def test_registration_receipt_directory_and_principal_isolation(tls):
    cert, key = tls
    with host(cert, key, cert, registered=True) as (port, _):
        a = Client(port, cert)
        a.login()
        b = Client(port, cert)
        b.login("reviewer")
        assert a.send("/workspace/context")[2] == {"registry": True, "can_register": True}
        assert a.send("/workspace/directory")[2] == {"items": [], "next": None}
        request_key = str(uuid4())
        status, _, receipt = register(a, key=request_key)
        assert status == 200 and receipt["registration"] == "registered"
        assert receipt["execution_enabled"] is False
        assert register(a, key=request_key)[2] == receipt
        assert register(a, {"alias": "changed"}, key=request_key)[0] == 409
        assert register(b, {"alias": "Foreign"})[0] == 409
        assert register(b, {"alias": "fixture-0042", "account_number": "42"})[0] == 409
        second = register(a, {"alias": "Fixture-42", "account_number": "42"})[2]
        assert second["account_handle"] != receipt["account_handle"]
        assert b.send("/workspace/directory")[2]["items"] == []
        assert b.send("/workspace/registration/" + request_key)[0] == 404
        account = receipt["account_handle"]
        detail = a.send("/workspace/accounts/" + account)[2]
        assert detail["configuration"]["account_number"] == "000042"
        assert "current" not in detail
        assert b.send("/workspace/accounts/" + account)[0] == 404
        page = a.send("/workspace/directory", {"limit": 1, "search": "fixture"})[2]
        assert len(page["items"]) == 1 and page["next"]
        next_page = a.send(
            "/workspace/directory", {"limit": 1, "search": "fixture", "after": page["next"]}
        )[2]
        assert len(next_page["items"]) == 1 and next_page["next"] is None
        assert next_page["items"][0] != page["items"][0]
        assert b.send("/workspace/directory", {"after": page["next"]})[0] == 404


def test_exact_association_and_versioned_alias_edit(tls):
    cert, key = tls
    with host(cert, key, cert, registered=True) as (port, _):
        client = Client(port, cert)
        client.login()
        account = register(client)[2]["account_handle"]
        other = register(client, {"alias": "reserved-name", "account_number": "00099"})[2][
            "account_handle"
        ]
        detail = client.send("/workspace/accounts/" + account)[2]
        payload = detail["configuration"] | {"alias": detail["alias"]}
        target = f"{API}/accounts/{account}"
        draft = client.send(target + "/configurations", {"module": "shiva", "payload": payload})[2][
            "result"
        ]
        config = f"{API}/configurations/{draft['handle']}"
        body = {"purpose": "trading_password", "secret": "synthetic-test-value"}
        handle = client.send(target + "/credentials", body)[2]["result"]["handle"]
        foreign = client.send(f"{API}/accounts/{other}/credentials", body)[2]["result"]["handle"]
        assoc = {
            "desired_version": 1,
            "credential_handle": handle,
            "purpose": "trading_password",
            "credential_version": 1,
        }
        for changes in (
            {"credential_handle": foreign},
            {"credential_version": 2},
            {"purpose": "investor_password"},
        ):
            assert (
                client.send(
                    config + "/credential-associations", assoc | changes, etag=draft["etag"]
                )[0]
                == 409
            )
        assert (
            client.send(config + "/credential-associations", assoc, etag=draft["etag"])[2][
                "result"
            ]["association"]
            == "recorded"
        )
        criteria = {"desired_version": 1}
        view = draft
        for action in (
            "validation-requests",
            "approval-requests",
            "approvals",
            "application-requests",
        ):
            outgoing = criteria | ({"decision": "approve"} if action == "approvals" else {})
            status, _, receipt = client.send(config + "/" + action, outgoing, etag=view["etag"])
            assert status == 200, receipt
            view = receipt["result"]
        assert view["applied_version"] == 1
        edit = {"desired_version": 1, "alias": "reserved-name", "account_group": "ops"}
        assert client.send(config + "/revision-requests", edit, etag=view["etag"])[0] == 409
        assert (
            client.send(
                config + "/revision-requests", edit | {"alias": "new-name"}, etag='"stale"'
            )[0]
            == 412
        )
        revised = client.send(
            config + "/revision-requests", edit | {"alias": "new-name"}, etag=view["etag"]
        )[2]["result"]
        assert (
            revised["state"] == "superseded"
            and revised["desired_version"] == 2
            and revised["applied_version"] == 1
        )
        current = client.send("/workspace/accounts/" + account)[2]
        assert current["alias"] == "new-name" and current["execution_enabled"] is False
        assert current["associations"] == []
        assert register(client, {"alias": "fixture-0042", "account_number": "123"})[0] == 409
        assert (
            client.send(
                config + "/credential-associations",
                assoc | {"desired_version": 2},
                etag=revised["etag"],
            )[0]
            == 200
        )
        for action in (
            "validation-requests",
            "approval-requests",
            "approvals",
            "application-requests",
        ):
            outgoing = {"desired_version": 2} | (
                {"decision": "approve"} if action == "approvals" else {}
            )
            status, _, receipt = client.send(config + "/" + action, outgoing, etag=revised["etag"])
            assert status == 200, receipt
            revised = receipt["result"]
        assert revised["applied_version"] == 2
        assert client.send(config + "/audit")[0] == 200


@pytest.mark.parametrize("same_identity", [False, True])
def test_concurrent_registration_and_transactional_schema(tmp_path, monkeypatch, same_identity):
    path = tmp_path / "configuration.db"
    with closing(ConfigurationStore(database_path=str(path))):
        pass
    with monkeypatch.context() as m:
        m.setattr(registry, "_SCHEMA", (*registry._SCHEMA, "INVALID MIGRATION SQL"))
        with pytest.raises(sqlite3.OperationalError):
            Registry(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='dm4_schema'").fetchone() is None
    one, two = Registry(path), Registry(path)

    def attempt(service, number):
        try:
            service.register(
                "owner",
                str(uuid4()),
                RegistrationInput.model_validate(
                    ENTRY
                    | {
                        "account_number": "01" if same_identity else number,
                        "alias": f"same-{number}"
                        if same_identity
                        else ("Same-alias" if number == "01" else "same-ALIAS"),
                    }
                ),
            )
            return "registered"
        except Denied as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, (one, two), ("01", "02"))) == [
            "account_identity_or_alias_conflict",
            "registered",
        ]
    assert len(two.directory("owner", "same", None, 10)["items"]) == 1


@pytest.mark.parametrize("before_commit", [False, True])
def test_registration_receipt_recovers_after_process_exit(tmp_path, before_commit):
    path = tmp_path / "configuration.db"
    with closing(ConfigurationStore(database_path=str(path))):
        pass
    request_key = str(uuid4())
    child = """
import json, os, sys
from pathlib import Path
from trishul.management_ui.registry import RegistrationInput, Registry
ledger = Registry(Path(sys.argv[1]))
if sys.argv[4] == 'True':
    original = Registry._lookup
    def interrupted(db, owner, key):
        found = original(db, owner, key)
        if found is not None:
            os._exit(73)
        return found
    Registry._lookup = staticmethod(interrupted)
ledger.register('operator',sys.argv[2],RegistrationInput.model_validate_json(sys.argv[3]))
os._exit(73)
"""
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            child,
            str(path),
            request_key,
            json.dumps(ENTRY),
            str(before_commit),
        ],
        check=False,
        capture_output=True,
        timeout=15,
    )
    assert completed.returncode == 73, completed.stderr
    reopened = Registry(path)
    if before_commit:
        with pytest.raises(Denied):
            reopened.lookup("operator", request_key)
        assert reopened.directory("operator", "", None, 10)["items"] == []
        reopened.register("operator", request_key, RegistrationInput.model_validate(ENTRY))
    receipt = reopened.lookup("operator", request_key)
    assert receipt["registration"] == "registered"
    assert reopened.owned("operator", receipt["account_handle"]).payload.account_number == "000042"
    assert len(reopened.directory("operator", "", None, 10)["items"]) == 1
    with pytest.raises(Denied):
        reopened.lookup("reviewer", request_key)


def test_registered_configuration_and_credential_holds_resolve_independently(tls, monkeypatch):
    cert, key = tls
    genuine_apply = SyntheticApplicationDelegate.apply
    outcome = {}

    def lose_application_ack(self, **fields):
        outcome[fields["operation_id"]] = genuine_apply(self, **fields)
        return None

    monkeypatch.setattr(SyntheticApplicationDelegate, "apply", lose_application_ack)
    with host(
        cert, key, cert, registered=True, lookup=lambda intent: outcome.get(intent.operation_id)
    ) as (port, _):
        client = Client(port, cert)
        client.login()
        account = register(client)[2]["account_handle"]
        ctx = client.send("/workspace/accounts/" + account)[2]
        target = f"{API}/accounts/{account}"
        payload = ctx["configuration"] | {"alias": ctx["alias"]}
        view = client.send(target + "/configurations", {"module": "shiva", "payload": payload})[2][
            "result"
        ]
        config = f"{API}/configurations/{view['handle']}"
        credential = client.send(
            target + "/credentials", {"purpose": "trading_password", "secret": "fixture"}
        )[2]["result"]["handle"]
        assert (
            client.send(
                config + "/credential-associations",
                {
                    "desired_version": 1,
                    "purpose": "trading_password",
                    "credential_handle": credential,
                    "credential_version": 1,
                },
                etag=view["etag"],
            )[0]
            == 200
        )
        for action in ("validation-requests", "approval-requests", "approvals"):
            body = {"desired_version": 1} | (
                {"decision": "approve"} if action == "approvals" else {}
            )
            view = client.send(config + "/" + action, body, etag=view["etag"])[2]["result"]
        status, _, app = client.send(
            config + "/application-requests", {"desired_version": 1}, etag=view["etag"]
        )
        assert status == 202 and app["result"]["state"] == "application_outcome_unknown"
        genuine_write = SyntheticCredentialProvider.write

        def lose_provider_ack(self, **kwargs):
            genuine_write(self, **kwargs)
            raise OSError("fixture acknowledgement lost")

        monkeypatch.setattr(SyntheticCredentialProvider, "write", lose_provider_ack)
        status, _, cred = client.send(
            target + "/credentials", {"purpose": "investor_password", "secret": "fixture"}
        )
        assert status == 202
        revised = client.send(
            config + "/revision-requests",
            {"desired_version": 1, "alias": "new-test"},
            etag=app["result"]["etag"],
        )
        assert revised[0] == 409
        result = client.send(
            config + "/reconciliation-requests", {"desired_version": 1}, etag=app["result"]["etag"]
        )
        assert result[2]["result"]["state"] == "applied"
        assert client.send(f"{API}/operations/{app['identifier']}")[2]["phase"] == "recorded"
        assert client.send(f"{API}/operations/{cred['identifier']}")[2]["phase"] == "unknown"
        assert (
            client.send(f"{API}/operations/{cred['identifier']}/recovery-inspections", {})[0] == 202
        )


def test_registered_workspace_reopen_restores_grants_and_receipts(tls, tmp_path, monkeypatch):
    cert, key = tls
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    ownership = bytes(range(32))
    name = create_workspace((), ownership)
    original = str(uuid4())
    opts = {"registered": True, "workspace_id": name, "workspace_key": ownership}
    with host(cert, key, cert, **opts) as (port, _):
        client = Client(port, cert)
        client.login()
        receipt = register(client, key=original)[2]
    with host(cert, key, cert, **opts) as (port, _):
        client = Client(port, cert)
        client.login()
        assert client.send("/workspace/registration/" + original)[2] == receipt
        detail = client.send("/workspace/accounts/" + receipt["account_handle"])[2]
        payload = detail["configuration"] | {"alias": detail["alias"]}
        path = f"{API}/accounts/{receipt['account_handle']}/configurations"
        assert (
            client.send(path, {"module": "shiva", "payload": payload})[2]["result"]["state"]
            == "draft"
        )
