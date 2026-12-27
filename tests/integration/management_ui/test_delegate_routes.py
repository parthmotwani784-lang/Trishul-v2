import runpy
from dataclasses import replace
from pathlib import Path

from trishul.management_api.principals import Grant
from trishul.management_api.workspace import create_workspace
from trishul.management_ui.delegate_routes import MODULE_PATH, SOURCE_PATH

helpers = runpy.run_path(str(Path(__file__).with_name("test_workspace.py")))


def test_source_routes_bind_scope_version_and_review(tmp_path):
    cert, key = helpers["issue_tls"](tmp_path)
    with helpers["host"](cert, key, cert, registered=True, modules=True, delegates=True) as (
        port,
        records,
    ):
        operator, reviewer, foreign = (helpers["BrowserClient"](port, cert) for _ in range(3))
        assert operator.send(SOURCE_PATH)[0] == 401
        operator.login()
        reviewer.login("reviewer")
        foreign.login("unscoped")
        assert foreign.send(SOURCE_PATH)[0] == 404
        assert operator.send(SOURCE_PATH.replace("/system/", "/another/"))[0] == 404
        assert (
            operator.send(
                SOURCE_PATH + "/proposals",
                {
                    "expected_desired": 0,
                    "fresh_seconds": 5,
                    "enabled": True,
                },
            )[0]
            == 422
        )
        assert (
            operator.send(
                SOURCE_PATH + "/proposals",
                {
                    "expected_desired": 0,
                    "fresh_seconds": 720,
                },
                headers={"X-Trishul-CSRF": "invalid"},
            )[0]
            == 403
        )
        assert (
            reviewer.send(
                SOURCE_PATH + "/proposals",
                {
                    "expected_desired": 0,
                    "fresh_seconds": 720,
                },
            )[0]
            == 403
        )
        status, _, proposal = operator.send(
            SOURCE_PATH + "/proposals",
            {
                "expected_desired": 0,
                "fresh_seconds": 720,
            },
        )
        assert status == 201
        assert operator.send(SOURCE_PATH + "/applications", proposal)[0] == 409
        decision = proposal | {"decision": "approve"}
        assert operator.send(SOURCE_PATH + "/reviews", decision)[0] == 403
        assert reviewer.send(SOURCE_PATH + "/reviews", decision)[0] == 200
        entry = records["reviewer"]
        grants = tuple(grant for grant in entry.principal.grants if grant.module != "ruleswatcher")
        records["reviewer"] = replace(
            entry,
            principal=replace(
                entry.principal,
                epoch=2,
                grants=grants
                + (Grant("another", "ruleswatcher", "", frozenset({"source:review"})),),
            ),
        )
        assert reviewer.send(SOURCE_PATH)[0] == 401
        assert operator.send(SOURCE_PATH + "/applications", proposal)[0] == 409
        assert operator.send(SOURCE_PATH)[2]["applied"] == 0
        assert operator.send(MODULE_PATH)[2]["source_registration"]["desired"] == 1


def test_original_receipt_and_projection_survive_workspace_reopen(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "trishul.management_api.workspace.tempfile.gettempdir", lambda: str(tmp_path)
    )
    cert, key = helpers["issue_tls"](tmp_path)
    workspace_key = b"x" * 32
    workspace_id = create_workspace((), workspace_key)

    def open_host():
        return helpers["host"](
            cert,
            key,
            cert,
            registered=True,
            modules=True,
            delegates=True,
            workspace_id=workspace_id,
            workspace_key=workspace_key,
        )

    with open_host() as (port, _):
        operator, reviewer = (helpers["BrowserClient"](port, cert) for _ in range(2))
        operator.login()
        reviewer.login("reviewer")
        _, _, version = operator.send(
            SOURCE_PATH + "/proposals", {"expected_desired": 0, "fresh_seconds": 300}
        )
        assert reviewer.send(SOURCE_PATH + "/reviews", version | {"decision": "approve"})[0] == 200
        status, _, applied = operator.send(SOURCE_PATH + "/applications", version)
        assert status == 200 and applied["status"] == "applied"
        assert reviewer.send(SOURCE_PATH)[2]["receipt"] is None
    with open_host() as (port, _):
        operator = helpers["BrowserClient"](port, cert)
        operator.login()
        assert operator.send(SOURCE_PATH + "/applications", version)[2] == applied
        assert operator.send(SOURCE_PATH + "/recovery", version | {"operation": "0" * 32})[0] == 409
        assert (
            operator.send(
                SOURCE_PATH + "/recovery",
                version
                | {
                    "operation": applied["operation"],
                },
            )[2]
            == applied
        )
        projection = operator.send(SOURCE_PATH + "/versions/1")[2]
        assert projection["registry"] == "verified"
        assert projection["enabled"] is False
        assert projection["desired"] == projection["applied"] == 1
        assert (
            operator.send(
                MODULE_PATH + "/preview",
                {
                    "attempts_per_day": 10,
                    "extracts_per_day": 3,
                    "tokens_per_day": 0,
                    "currency_microunits_per_day": 0,
                },
            )[2]["persisted"]
            is False
        )
        assert operator.send(MODULE_PATH + "/source/budget", {})[0] == 404
