import http.client
import json
import runpy
import shutil
import socket
import ssl
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from trishul.management_api import sessions

_fixture = runpy.run_path(str(Path(__file__).with_name("fixture_host.py")))
host = _fixture["host"]
LOGIN = _fixture["LOGIN"]
API = "/management/v1"


def issue_tls(path):
    openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
    cert, key = path / "fixture.pem", path / "fixture.key"
    subprocess.run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-sha256",
            "-days",
            "1",
            "-subj",
            "/CN=DM4 fixture",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
        timeout=10,
    )
    return cert, key


class BrowserClient:
    def __init__(self, port, cert):
        self.port = port
        self.context = ssl.create_default_context(cafile=str(cert) if cert is not None else None)
        self.cookie = self.csrf = ""

    def send(self, path, data=None, *, headers=None, key=None, etag=None):
        request = {"Cookie": self.cookie, "X-Trishul-CSRF": self.csrf}
        if data is not None:
            request.update(
                {
                    "Origin": f"https://127.0.0.1:{self.port}",
                    "Content-Type": "application/json",
                    "Idempotency-Key": key or str(uuid4()),
                }
            )
        if etag:
            request["If-Match"] = etag
        request.update(headers or {})
        connection = http.client.HTTPSConnection(
            "127.0.0.1", self.port, context=self.context, timeout=5
        )
        try:
            connection.request(
                "GET" if data is None else "POST",
                path,
                json.dumps(data) if data is not None else None,
                request,
            )
            reply = connection.getresponse()
            body = reply.read()
            return (
                reply.status,
                reply.headers,
                json.loads(body) if body and "json" in reply.headers["Content-Type"] else body,
            )
        finally:
            connection.close()

    def login(self, name="operator"):
        status, headers, data = self.send(API + "/bootstrap")
        assert status == 200
        self.cookie, self.csrf = headers.get_all("Set-Cookie")[0].split(";")[0], data["csrf_token"]
        status, headers, data = self.send(
            API + "/sessions", {"principal_name": name, "login_secret": LOGIN}
        )
        assert status == 201
        self.cookie, self.csrf = headers.get_all("Set-Cookie")[0].split(";")[0], data["csrf_token"]


@pytest.fixture
def tls(tmp_path):
    return issue_tls(tmp_path)


@pytest.mark.parametrize("investor", [False, True])
def test_authorized_fixture_binding_and_separate_writes(tls, investor):
    cert, key = tls
    with host(cert, key, cert, investor=investor) as (port, _):
        browser = BrowserClient(port, cert)
        assert browser.send("/workspace/context")[0] == 401
        browser.login()
        status, _, context = browser.send("/workspace/context")
        assert status == 200 and context["configuration"]["account_number"] == "000042"
        assert context["configuration"]["execution_enabled"] is False
        assert context["catalog"]["requires_login"] is not investor
        target = f"{API}/accounts/{context['handle']}"
        candidate = context["configuration"] | {"alias": "Fixture-alias"}
        for field, value in (
            ("platform", "unbound"),
            ("broker", "another"),
            ("account_number", "42"),
            ("login_id", "another"),
        ):
            assert (
                browser.send(
                    target + "/configurations",
                    {"module": "shiva", "payload": candidate | {field: value}},
                )[0]
                == 409
            )
        assert (
            browser.send(
                target + "/configurations",
                {"module": "shiva", "payload": candidate | {"execution_enabled": True}},
            )[0]
            == 422
        )
        if investor:
            assert (
                browser.send(
                    target + "/credentials", {"purpose": "trading_password", "secret": "fixture"}
                )[0]
                == 404
            )
        purpose = context["catalog"]["purposes"][0]
        secret = "synthetic-secret-mark-for-redaction"
        assert (
            browser.send(
                target + "/credentials",
                {"purpose": purpose, "secret": secret},
                headers={"X-Trishul-CSRF": "incorrect"},
            )[0]
            == 403
        )
        status, _, stored = browser.send(
            target + "/credentials", {"purpose": purpose, "secret": secret}
        )
        assert status == 200 and secret not in repr(stored)
        credential = API + "/credentials/" + stored["result"]["handle"]
        metadata = browser.send(credential)[2]
        assert metadata["purpose"] == purpose and secret not in repr(metadata)
        assert (
            browser.send(credential + "/verification-requests", {}, etag=metadata["etag"])[2][
                "result"
            ]["status"]
            == "success"
        )
        assert browser.send(target + "/configurations")[0] == 503
        status, _, saved = browser.send(
            target + "/configurations", {"module": "shiva", "payload": candidate}
        )
        assert status == 200 and saved["result"]["state"] == "draft"
        assert saved["result"]["desired_version"] == 1 and saved["result"]["applied_version"] == 0
        forbidden = BrowserClient(port, cert)
        forbidden.login("unscoped")
        assert forbidden.send("/workspace/context")[0] == 404
        assert forbidden.send(credential)[0] == 404


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_configuration_review_and_competing_operator(tls, decision):
    cert, key = tls
    with host(cert, key, cert) as (port, _):
        first = BrowserClient(port, cert)
        first.login()
        second = BrowserClient(port, cert)
        second.login("reviewer")
        current = first.send("/workspace/context")[2]
        payload = current["configuration"] | {"alias": "fixture"}
        draft = first.send(
            f"{API}/accounts/{current['handle']}/configurations",
            {"module": "shiva", "payload": payload},
        )[2]["result"]
        path = f"{API}/configurations/{draft['handle']}"
        criteria = {"desired_version": 1}
        validated = first.send(path + "/validation-requests", criteria, etag=draft["etag"])[2][
            "result"
        ]
        assert validated["state"] == "validated"
        assert second.send(path + "/approval-requests", criteria, etag=draft["etag"])[0] == 412
        opened = second.send(path + "/approval-requests", criteria, etag=validated["etag"])[2][
            "result"
        ]
        approved = first.send(
            path + "/approvals", criteria | {"decision": decision}, etag=opened["etag"]
        )[2]["result"]
        assert approved["applied_version"] == 0
        if decision == "approve":
            applied = second.send(path + "/application-requests", criteria, etag=approved["etag"])[
                2
            ]["result"]
            assert applied["state"] == "applied" and applied["applied_version"] == 1
        else:
            assert approved["state"] == "rejected"
        status, _, audit = first.send(path + "/audit")
        assert status == 200 and 3 <= len(audit["items"]) <= 50
        assert first.send(path + "/revision-requests", criteria)[0] in (404, 503)


def test_strict_fixture_asset_origin_and_session_expiry(tls, monkeypatch):
    cert, key = tls
    clock = [10.0]
    original = sessions.Sessions.__init__

    def controlled(self, records, clock_arg=None, login_check=None):
        original(self, records, clock=lambda: clock[0], login_check=login_check)

    monkeypatch.setattr(sessions.Sessions, "__init__", controlled)
    with host(cert, key, cert) as (port, _):
        client = BrowserClient(port, cert)
        status, headers, page = client.send("/workspace")
        assert status == 200 and b"Account management" in page
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert client.send("/workspace/unknown")[0] == 404
        assert client.send("/workspace/theme", {})[0] == 404
        assert client.send("/workspace", headers={"Origin": "https://foreign.invalid"})[0] == 403
        with pytest.raises(ssl.SSLCertVerificationError):
            BrowserClient(port, None).send("/workspace")
        client.login()
        assert client.send("/workspace/context")[0] == 200
        clock[0] += 4000
        assert client.send("/workspace/context")[0] == 401


def test_interrupted_credential_request_and_original_receipt(tls, monkeypatch):
    cert, key = tls
    real_send = _fixture["_send"]
    interrupted = []

    def drop_once(sock, response):
        if response.body and response.body.get("phase") == "recorded" and not interrupted:
            interrupted.append(response.body["identifier"])
            return
        real_send(sock, response)

    monkeypatch.setitem(host.__wrapped__.__globals__, "_send", drop_once)
    with host(cert, key, cert) as (port, _):
        client = BrowserClient(port, cert)
        client.login()
        context = client.send("/workspace/context")[2]
        target = f"{API}/accounts/{context['handle']}/credentials"
        with socket.create_connection(("127.0.0.1", port), timeout=5) as peer:
            with client.context.wrap_socket(peer, server_hostname="127.0.0.1") as secured:
                secured.sendall(
                    (
                        f"POST {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: https://127.0.0.1:{port}\r\n"
                        "Content-Type: application/json\r\nContent-Length: 59\r\n\r\n{"
                    ).encode()
                )
        assert not interrupted
        identity = str(uuid4())
        with pytest.raises(http.client.RemoteDisconnected):
            client.send(
                target, {"purpose": "trading_password", "secret": "fixture-only"}, key=identity
            )
        query = f"?account_handle={context['handle']}&command_kind=credentials"
        status, _, receipt = client.send(f"{API}/request-receipts/{identity}" + query)
        assert status == 200 and receipt["identifier"] == interrupted[0]
        other = BrowserClient(port, cert)
        other.login("reviewer")
        assert other.send(f"{API}/operations/{receipt['identifier']}")[0] == 404
        recovered = client.send(
            f"{API}/operations/{receipt['identifier']}/recovery-inspections", {}
        )[2]
        assert recovered == receipt
        assert client.send(f"{API}/accounts/{context['handle']}/configurations")[0] == 503
