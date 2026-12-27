import runpy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from trishul.configuration.ruleswatcher_delegate import RulesWatcherModules
from trishul.credentials.providers import SyntheticCredentialProvider
from trishul.management_api.principals import Grant
from trishul.management_api.receipts import Journal
from trishul.management_api.workspace import create_workspace
from trishul.management_ui.delegate_routes import MODULE_PATH, SOURCE_PATH

fixtures = runpy.run_path(str(Path(__file__).with_name("test_unified.py")))
registry = runpy.run_path(str(Path(__file__).with_name("test_registry.py")))
Client = fixtures["helpers"]["BrowserClient"]
issue_tls = fixtures["helpers"]["issue_tls"]
API = "/management/v1"
LAUNCHER = fixtures["BASE"]
LOGIN = fixtures["LOGIN"]


def consolidated_host(cert, key, ca, **workspace):
    return fixtures["unified_host"](
        cert,
        key,
        ca,
        **workspace,
        extra_grants={
            "operator": (
                Grant(
                    "",
                    "shiva",
                    "",
                    frozenset(
                        {
                            "registry:register",
                            "registry:configure",
                            "registry:credentials",
                            "registry:approve",
                            "registry:apply",
                            "registry:recover",
                        }
                    ),
                ),
                Grant("", "mam", "", frozenset({"module:read"})),
                Grant(
                    "",
                    "ruleswatcher",
                    "",
                    frozenset(
                        {
                            "source:read",
                            "source:propose",
                            "source:apply",
                            "source:recover",
                        }
                    ),
                ),
            ),
            "foreign": (
                Grant("", "ruleswatcher", "", frozenset({"source:read", "source:review"})),
            ),
        },
    )


def request(client, path, body=None, *, status=200, **headers):
    result = client.send(path, body, **headers)
    assert result[0] == status, (path, result[0], result[2])
    return result[2]


def register(client):
    return request(client, "/workspace/registration", registry["ENTRY"])["account_handle"]


def proposed_source(operator, reviewer):
    version = request(
        operator,
        SOURCE_PATH + "/proposals",
        {"expected_desired": 0, "fresh_seconds": 600},
        status=201,
    )
    decision = version | {"decision": "approve"}
    request(operator, SOURCE_PATH + "/reviews", decision, status=403)
    request(reviewer, SOURCE_PATH + "/reviews", decision)
    return version


def test_unified_account_to_module_and_launcher_workflow(tmp_path):
    cert, key = issue_tls(tmp_path)
    with consolidated_host(cert, key, cert) as (port, records):
        operator, reviewer, viewer = (Client(port, cert) for _ in range(3))
        operator.login()
        reviewer.login("foreign")
        viewer.login("viewer")
        account = register(operator)
        detail_path = "/workspace/accounts/" + account
        detail = request(operator, detail_path)
        assert detail["configuration"]["account_number"] == "000042"
        assert detail["execution_enabled"] is False
        request(viewer, detail_path, status=404)
        account_path = f"{API}/accounts/{account}"
        proposal = request(
            operator,
            account_path + "/configurations",
            {
                "module": "shiva",
                "payload": detail["configuration"] | {"alias": detail["alias"]},
            },
        )["result"]
        config_path = f"{API}/configurations/{proposal['handle']}"
        credential = request(
            operator,
            account_path + "/credentials",
            {
                "purpose": "trading_password",
                "secret": "dm8-synthetic-redaction-marker",
            },
        )["result"]
        credential_path = f"{API}/credentials/{credential['handle']}"
        metadata = request(operator, credential_path)
        assert "dm8-synthetic-redaction-marker" not in repr(metadata)
        assert (
            request(
                operator, credential_path + "/verification-requests", {}, etag=metadata["etag"]
            )["result"]["status"]
            == "success"
        )
        request(viewer, credential_path, status=404)
        request(
            operator,
            config_path + "/credential-associations",
            {
                "desired_version": 1,
                "credential_version": 1,
                "purpose": "trading_password",
                "credential_handle": credential["handle"],
            },
            etag=proposal["etag"],
        )
        for step in (
            "validation-requests",
            "approval-requests",
            "approvals",
            "application-requests",
        ):
            body = {"desired_version": 1} | ({"decision": "approve"} if step == "approvals" else {})
            proposal = request(operator, config_path + "/" + step, body, etag=proposal["etag"])[
                "result"
            ]
        assert proposal["applied_version"] == 1

        source = proposed_source(operator, reviewer)
        assert request(operator, SOURCE_PATH + "/applications", source)["status"] == "applied"
        request(operator, MODULE_PATH + "/source/budget", {}, status=404)
        module = request(operator, MODULE_PATH)
        assert module["source_registration"]["registry"] == "verified"
        assert module["source_registration"]["enabled"] is False
        mam = "/workspace/modules/mam/" + account
        assert request(operator, mam)["evidence"]["applied"] == 1
        request(reviewer, mam, status=404)

        assert (
            request(operator, LAUNCHER + "/start", {"generation": 0})["result"]["code"] == "running"
        )
        request(viewer, LAUNCHER + "/stop", {"generation": 1}, status=404)
        assert (
            request(operator, LAUNCHER + "/stop", {"generation": 1})["result"]["code"] == "stopped"
        )
        assert request(operator, mam)["evidence"]["applied"] == 1
        assert request(operator, SOURCE_PATH)["applied"] == 1
        assert request(operator, detail_path)["execution_enabled"] is False
        assert b"dm8-synthetic-redaction-marker" not in request(operator, "/workspace/monitor")

        old = records["operator"]
        records["operator"] = replace(old, principal=replace(old.principal, epoch=2, grants=()))
        for path in (detail_path, credential_path, SOURCE_PATH, LAUNCHER, "/workspace/monitor"):
            request(operator, path, status=401)
        operator.login()
        for path in (detail_path, credential_path, SOURCE_PATH, LAUNCHER, "/workspace/monitor"):
            request(operator, path, status=404)


def test_unified_original_recovery_keeps_unrelated_holds_after_reopen(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "trishul.management_api.workspace.tempfile.gettempdir", lambda: str(tmp_path)
    )
    cert, key = issue_tls(tmp_path)
    workspace_key = b"q" * 32
    workspace_id = create_workspace((), workspace_key)
    workspace = {"workspace_id": workspace_id, "workspace_key": workspace_key}
    record = Journal.record
    complete = RulesWatcherModules._complete
    write = SyntheticCredentialProvider.write
    effect_count = 0

    def lost_launcher(self, receipt, result, **kwargs):
        if result.get("code") == "stopped":
            raise OSError("Synthetic Launcher acknowledgement lost")
        return record(self, receipt, result, **kwargs)

    def lost_source(*_):
        raise OSError("Synthetic source acknowledgement lost")

    def lost_credential(self, **kwargs):
        nonlocal effect_count
        effect_count += 1
        write(self, **kwargs)
        raise OSError("Synthetic credential acknowledgement lost")

    monkeypatch.setattr(Journal, "record", lost_launcher)
    monkeypatch.setattr(RulesWatcherModules, "_complete", lost_source)
    monkeypatch.setattr(SyntheticCredentialProvider, "write", lost_credential)
    stop_key = str(uuid4())
    with consolidated_host(cert, key, cert, **workspace) as (port, _):
        operator, reviewer = (Client(port, cert) for _ in range(2))
        operator.login()
        reviewer.login("foreign")
        account = register(operator)
        credential_path = f"{API}/accounts/{account}/credentials"
        credential = request(
            operator,
            credential_path,
            {
                "purpose": "trading_password",
                "secret": "dm8-uncertain-fixture",
            },
            status=202,
        )
        source = proposed_source(operator, reviewer)
        pending_source = request(operator, SOURCE_PATH + "/applications", source, status=202)
        request(operator, LAUNCHER + "/start", {"generation": 0})
        request(operator, LAUNCHER + "/stop", {"generation": 1}, status=503, key=stop_key)
        assert effect_count == 1

    monkeypatch.setattr(RulesWatcherModules, "_complete", complete)
    with consolidated_host(cert, key, cert, **workspace) as (port, _):
        operator, other = (Client(port, cert) for _ in range(2))
        operator.login()
        other.login("foreign")
        pending_launcher = request(operator, LAUNCHER + "/original", status=202)
        request(
            other, LAUNCHER + "/recovery", {"operation": pending_launcher["identifier"]}, status=404
        )
        request(operator, LAUNCHER + "/recovery", {"operation": pending_launcher["identifier"]})
        assert (
            request(operator, LAUNCHER + "/receipts/stop/" + stop_key)["result"]["code"]
            == "stopped"
        )
        assert request(operator, SOURCE_PATH)["held"] is True

        source_receipt = source | {"operation": pending_source["operation"]}
        assert request(operator, SOURCE_PATH + "/recovery", source_receipt)["status"] == "applied"
        operation = f"{API}/operations/{credential['identifier']}"
        assert request(operator, operation)["phase"] == "unknown"
        request(operator, operation + "/recovery-inspections", {}, status=202)
        request(
            operator,
            credential_path,
            {
                "purpose": "investor_password",
                "secret": "dm8-blocked-fixture",
            },
            status=409,
        )
        assert effect_count == 1
        assert request(operator, SOURCE_PATH)["held"] is False
        assert request(operator, LAUNCHER)["held"] is False
