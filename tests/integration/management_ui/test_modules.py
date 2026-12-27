import runpy
from pathlib import Path

import pytest

from trishul.management_ui.modules import MODULES

helpers = runpy.run_path(str(Path(__file__).with_name("test_workspace.py")))


@pytest.fixture
def module_host(tmp_path):
    cert, key = helpers["issue_tls"](tmp_path)
    with helpers["host"](cert, key, cert, registered=True, modules=True) as (port, _):
        yield lambda: helpers["BrowserClient"](port, cert)


def register(client, number, alias):
    return client.send(
        "/workspace/registration",
        {
            "platform": "fixture-terminal",
            "broker": "fixture-broker",
            "server": "fixture-server",
            "account_type": "evaluation",
            "alias": alias,
            "account_number": number,
            "login_id": "offline-fixture",
            "currency": "USD",
        },
    )[2]["account_handle"]


def test_module_views_require_independent_module_grants_and_scope(module_host):
    operator, reviewer = module_host(), module_host()
    assert operator.send("/workspace/modules")[0] == 401
    operator.login()
    reviewer.login("reviewer")
    own = register(operator, "00045", "Fixture-a")
    other = register(reviewer, "00046", "Fixture-b")
    assert reviewer.send("/workspace/modules")[2]["modules"] == []
    assert reviewer.send(f"/workspace/modules/risk/{other}")[0] == 404
    assert operator.send(f"/workspace/modules/mam/{other}")[0] == 404
    assert operator.send("/workspace/modules/guardian/system")[0] == 404
    assert operator.send(f"/workspace/modules/brahma/{own}")[0] == 404
    inventory = operator.send("/workspace/modules")[2]["modules"]
    assert {module["id"] for module in inventory} == set(MODULES)
    for module in inventory:
        scope = own if module["scope"] == "account" else "system"
        status, _, body = operator.send(f"/workspace/modules/{module['id']}/{scope}")
        assert status == 200
        assert body["title"] == module["title"] and body["evidence"] is None


def test_exact_preview_shape_validates_without_mutation(module_host):
    operator = module_host()
    operator.login()
    handle = register(operator, "00046", "Fixture-a")
    path = "/workspace/modules/ruleswatcher/system"
    body = {
        "attempts_per_day": 10,
        "extracts_per_day": 3,
        "tokens_per_day": 0,
        "currency_microunits_per_day": 0,
    }
    assert operator.send(path + "/preview", body, headers={"X-Trishul-CSRF": "invalid"})[0] == 403
    assert operator.send(path + "/preview", body | {"attempts_per_day": 101})[0] == 422
    assert operator.send(path + "/preview", body | {"attempts_per_day": "10"})[0] == 422
    status, _, bare = operator.send(path + "/preview", body | {"credential": "fixture-only"})
    assert status == 422 and "fixture-only" not in repr(bare)
    assert operator.send(path + "/preview", body)[2] == {
        "status": "preview_only",
        "persisted": False,
        "values": body,
    }
    notifications = f"/workspace/modules/notifications/{handle}/preview"
    chosen = {"default_priority_threshold": "P3", "quiet_hours_start": 21, "quiet_hours_end": None}
    assert operator.send(notifications, chosen)[0] == 422
    assert operator.send(path + "/apply", body)[0] == 404
    assert operator.send(path)[2]["evidence"] is None


def test_mam_reads_existing_version_and_audit(module_host):
    operator = module_host()
    operator.login()
    handle = register(operator, "00046", "Fixture-a")
    detail = operator.send("/workspace/accounts/" + handle)[2]
    payload = detail["configuration"] | {"alias": detail["alias"]}
    response = operator.send(
        f"/management/v1/accounts/{handle}/configurations", {"module": "shiva", "payload": payload}
    )
    assert response[0] == 200
    path = f"/workspace/modules/mam/{handle}"
    projection = operator.send(path)[2]
    assert projection["summary"] == {
        "Alias": "Fixture-a",
        "Execution": "Disabled",
        "Currency": "USD",
    }
    assert projection["evidence"] == {"desired": 1, "applied": 0, "state": "draft", "hold": False}
    assert operator.send(path + "/audit")[2]["items"][0]["state"] == "draft"
