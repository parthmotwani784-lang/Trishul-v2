import hashlib
import runpy
import socket
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from trishul.management_api.principals import Grant, Principal
from trishul.management_api.receipts import Journal
from trishul.management_api.sessions import LoginRecord
from trishul.management_api.workspace import create_workspace
from trishul.management_ui.unified import unified_https

helpers = runpy.run_path(str(Path(__file__).with_name("test_workspace.py")))
LOGIN = helpers["LOGIN"]
BASE = "/workspace/launcher"


@contextmanager
def unified_host(cert, key, ca, *, workspace_id=None, workspace_key=None, extra_grants=None):
    grants = (
        Grant("", "shiva", "", frozenset({"registry:read"})),
        Grant("", "ruleswatcher", "", frozenset({"module:read", "module:preview"})),
        Grant("", "dashboard", "", frozenset({"monitor:overview", "monitor:accounts"})),
        Grant("synthetic-alpha", "dashboard", "", frozenset({"monitor:account"})),
    )
    read = {"launcher:read", "launcher:diagnose"}
    commands = {"launcher:start", "launcher:stop", "launcher:recover"}
    entries = {
        name: LoginRecord(
            Principal(
                name,
                1,
                grants
                + (Grant("offline", "launcher", "", frozenset(read | rights)),)
                + (extra_grants or {}).get(name, ()),
            ),
            hashlib.sha256(LOGIN.encode()).digest(),
        )
        for name, rights in (
            ("operator", commands),
            ("viewer", set()),
            ("foreign", commands),
        )
    }
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with unified_https(
        entries,
        port=port,
        monitoring_port=1,
        cert=cert,
        key=key,
        ca=ca,
        workspace_id=workspace_id,
        workspace_key=workspace_key,
    ):
        yield port, entries


def test_unified_https_preserves_monitor_scopes_and_launcher_authority(tmp_path):
    cert, key = helpers["issue_tls"](tmp_path)
    with unified_host(cert, key, cert) as (port, _):
        operator, viewer = (helpers["BrowserClient"](port, cert) for _ in range(2))
        assert operator.send("/workspace/monitor")[0] == 401
        assert operator.send("/workspace")[0] == 200
        operator.login()
        assert operator.send("/workspace/etc/passwd")[0] == 404
        viewer.login("viewer")
        status, headers, page = operator.send("/workspace/monitor")
        assert status == 200 and "sha256-" in headers["Content-Security-Policy"]
        assert b"synthetic-alpha" in page and b"synthetic-beta" not in page
        assert operator.send("/workspace/monitor", {})[0] == 405
        assert operator.send("/workspace/context")[2]["registry"] is True
        assert viewer.send(BASE + "/diagnostics")[2]["state"] == "ready"
        assert viewer.send(BASE + "/start", {"generation": 0})[0] == 404
        assert (
            operator.send(
                BASE,
                headers={
                    "Origin": "https://elsewhere.invalid",
                },
            )[0]
            == 403
        )
        assert (
            operator.send(
                BASE + "/start",
                {"generation": 0},
                headers={"X-Trishul-CSRF": "wrong"},
            )[0]
            == 403
        )
        start_key = str(uuid4())
        _, _, started = operator.send(BASE + "/start", {"generation": 0}, key=start_key)
        assert started["result"] == {"code": "running", "generation": 1}
        assert operator.send(BASE + "/start", {"generation": 0}, key=start_key)[2] == started
        assert operator.send(BASE + "/start", {"generation": 1}, key=start_key)[0] == 409
        assert (
            operator.send(BASE + "/stop", {"generation": 0})[2]["result"]["code"]
            == "stale_instance"
        )
        assert viewer.send(BASE)[2]["can_stop"] is False
        assert operator.send(BASE + "/stop", {"generation": 1})[2]["result"]["code"] == "stopped"
        assert operator.send(BASE)[2]["state"] == "stopped"


def test_original_owner_receipt_recovers_after_ack_loss(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "trishul.management_api.workspace.tempfile.gettempdir", lambda: str(tmp_path)
    )
    cert, key = helpers["issue_tls"](tmp_path)
    workspace_key = b"x" * 32
    workspace_id = create_workspace((), workspace_key)
    record = Journal.record

    def lost(self, receipt, result, **kwargs):
        if result.get("code") == "stopped":
            raise OSError("Synthetic lost acknowledgement")
        return record(self, receipt, result, **kwargs)

    monkeypatch.setattr(Journal, "record", lost)
    stop_key = str(uuid4())
    with unified_host(cert, key, cert, workspace_id=workspace_id, workspace_key=workspace_key) as (
        port,
        _,
    ):
        client = helpers["BrowserClient"](port, cert)
        client.login()
        assert client.send(BASE + "/start", {"generation": 0})[0] == 200
        assert client.send(BASE + "/stop", {"generation": 1}, key=stop_key)[0] == 503
    with unified_host(cert, key, cert, workspace_id=workspace_id, workspace_key=workspace_key) as (
        port,
        _,
    ):
        client, other = (helpers["BrowserClient"](port, cert) for _ in range(2))
        client.login()
        other.login("foreign")
        status, _, pending = client.send(BASE + "/original")
        assert status == 202
        assert other.send(BASE + "/recovery", {"operation": pending["identifier"]})[0] == 404
        assert client.send(BASE + "/start", {"generation": 1})[0] == 409
        assert client.send(BASE + "/recovery", {"operation": pending["identifier"]})[2][
            "result"
        ] == {
            "code": "stopped",
            "generation": 1,
        }
        assert client.send(BASE + "/receipts/stop/" + stop_key)[0] == 200
        assert client.send(BASE)[2]["can_start"]
