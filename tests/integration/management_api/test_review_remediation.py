import hashlib
import http.client
import json
import shutil
import socket
import sqlite3
import ssl
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import pytest

from trishul.contracts.config_management import SyntheticApplicationDelegate
from trishul.contracts.credential import SyntheticProtectionAuthority, parse_credential_ref
from trishul.management_api import http as management_http
from trishul.management_api import service
from trishul.management_api.errors import Denied
from trishul.management_api.principals import Grant, Principal
from trishul.management_api.receipts import Journal, RequestIdentity, Resource
from trishul.management_api.routes import Request, Response
from trishul.management_api.service import OfflineHTTPS, disposable_routes
from trishul.management_api.sessions import LoginRecord, Sessions

SECRET = "A" * 43
BASE = "/management/v1/"
STEPS = ("validation-requests", "approval-requests", "approvals", "application-requests")
ACCOUNT = {
    "type": "account",
    "alias": "fixture",
    "account_number": "fixture",
    "broker": "fixture",
    "platform": "mt5",
    "server": "fixture",
    "environment": "demo",
    "account_type": "fixture",
    "currency": "USD",
}


def test_journal_capacity_preserves_holds_and_exact_replay(tmp_path):
    path = tmp_path / "journal.sqlite"
    comparison_key = bytes(32)
    journal = Journal(path, comparison_key)
    identity = RequestIdentity("operator", "a", "apply", "key", "config", None)
    tag = journal.tag(identity, {})
    receipt, claimed = journal.claim(identity, tag, "configuration:config")
    assert claimed
    held = journal.record(receipt, {}, uncertain=True)
    journal.close()
    with sqlite3.connect(path, autocommit=False) as db:
        db.executemany(
            """INSERT INTO receipt VALUES (?, 'fixture', 'a', 'apply', ?, X'00',
            'other', 'recorded', '{}', '', '', '')""",
            ((f"fixture-{i}", str(i)) for i in range(9999)),
        )
    journal = Journal(path, comparison_key)
    try:
        assert journal.claim(identity, tag, "configuration:config") == (held, False)
        assert journal.lane_held("configuration:config")
        new = RequestIdentity("operator", "a", "apply", "new-key", "other", None)
        with pytest.raises(Denied, match="journal_capacity"):
            journal.claim(new, journal.tag(new, {}), "other")
    finally:
        journal.close()


def test_journal_corruption_refuses_startup(tmp_path):
    path = tmp_path / "journal.sqlite"
    before = b"invalid SQLite journal"
    path.write_bytes(before)
    with pytest.raises(sqlite3.DatabaseError):
        Journal(path, bytes(32))
    assert path.read_bytes() == before


def test_journal_interrupted_completion_rolls_back_resource_and_restores_hold(tmp_path):
    path = tmp_path / "journal.sqlite"
    comparison_key = bytes(32)
    journal = Journal(path, comparison_key)
    identity = RequestIdentity("operator", "a", "create", "key", "config", None)
    tag = journal.tag(identity, {})
    receipt, _ = journal.claim(identity, tag, "configuration:config")
    with sqlite3.connect(path, autocommit=False) as db:
        db.execute(
            """CREATE TRIGGER reject_completion BEFORE UPDATE OF phase ON receipt
            WHEN NEW.phase='recorded' BEGIN SELECT RAISE(ABORT,'fixture interruption'); END"""
        )
    resource = Resource("handle", "a", "shiva", "", "configuration", "config")
    try:
        with pytest.raises(sqlite3.IntegrityError, match="fixture interruption"):
            journal.record(receipt, {}, resource=resource)
        assert journal.resource(resource.handle) is None
        assert journal.lane_held("configuration:config")
    finally:
        journal.close()
    journal = Journal(path, comparison_key)
    try:
        restored = journal.replay(identity, tag)
        assert restored is not None and restored.phase == "unknown"
        assert restored.identifier == receipt.identifier
        assert journal.resource(resource.handle) is None
    finally:
        journal.close()


def records():
    config = frozenset(
        {
            "config:create",
            "config:read",
            "config:validate",
            "config:request_approval",
            "config:approve",
            "config:apply",
            "config:reconcile",
            "operations:read",
        }
    )
    cred = frozenset(
        {
            "credential:write",
            "credential:metadata:read",
            "credential:revoke",
            "credential:rotate",
            "credential:recover",
            "operations:read",
        }
    )
    grants = (Grant("a", "shiva", "", config), Grant("a", "shiva", "trading_password", cred))
    return {
        n: LoginRecord(Principal(n, 1, grants), hashlib.sha256(SECRET.encode()).digest())
        for n in ("operator", "reviewer")
    }


def client(api, name="operator", transport=None):
    send = transport or api.handle
    boot = send(Request("GET", BASE + "bootstrap", {}, None))
    login = send(
        Request(
            "POST",
            BASE + "sessions",
            {"cookie": boot.cookies[0].split(";")[0], "x-trishul-csrf": boot.body["csrf_token"]},
            {"principal_name": name, "login_secret": SECRET},
        )
    )
    assert login.status == 201

    def request(path, body=None, *, etag=None, key=None):
        headers = {
            "cookie": login.cookies[0].split(";")[0],
            "x-trishul-csrf": login.body["csrf_token"],
            "idempotency-key": key or str(uuid4()),
        }
        if etag is not None:
            headers["if-match"] = etag
        return send(Request("GET" if body is None else "POST", BASE + path, headers, body))

    return request


def draft(request, account, payload):
    response = request(
        f"accounts/{account}/configurations", {"module": "shiva", "payload": payload}
    )
    assert response.status == 200
    row = response.body["result"]
    return f"configurations/{row['handle']}", row


def step(request, path, row, name, **kwargs):
    body = {"desired_version": 1}
    if name == "approvals":
        body["decision"] = "approve"
    return request(f"{path}/{name}", body, etag=row["etag"], **kwargs)


def protection_fixture():
    authority = SyntheticProtectionAuthority()

    def evidence(resource):
        identifier, _ = parse_credential_ref(resource.domain_id)
        return authority.issue_revocation_evidence(
            operation_id=f"revoke-{identifier}",
            ref=resource.domain_id,
            account_key="a",
            purpose="trading_password",
            protective_obligations_resolved=True,
            verifier_module="shiva",
        )

    return {"protection": authority, "revocation": evidence}


@contextmanager
def https(api, temporary):
    openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
    cert, key = temporary / "leaf.pem", temporary / "leaf.key"
    subprocess.run(
        [
            openssl,
            "req",
            "-new",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=DM3 disposable fixture",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-addext",
            "extendedKeyUsage=serverAuth",
            "-out",
            str(cert),
            "-keyout",
            str(key),
        ],
        check=True,
        capture_output=True,
        timeout=20,
    )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = OfflineHTTPS(port, 0, cert, key, cert, api)
    worker = Thread(target=server.run)
    worker.start()
    context = ssl.create_default_context(cafile=str(cert))

    def send(request):
        conn = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=4)
        try:
            headers = request.headers | {
                "Origin": f"https://127.0.0.1:{port}",
                "Content-Type": "application/json",
            }
            body = json.dumps(request.body) if request.method == "POST" else None
            conn.request(request.method, request.path, body, headers)
            response = conn.getresponse()
            response_body = response.read()
            return Response(
                response.status,
                json.loads(response_body) if response_body else None,
                tuple(
                    value for name, value in response.getheaders() if name.lower() == "set-cookie"
                ),
            )
        finally:
            conn.close()

    try:
        yield send, port, context, worker, server
    finally:
        server.stop()
        worker.join(6)
        assert not worker.is_alive()


@pytest.mark.parametrize("boundary", [0, 2, 3])
def test_revoked_reference_cannot_reach_application(boundary):
    with disposable_routes(records(), ("a",), **protection_fixture()) as (api, accounts):
        account = next(iter(accounts))
        request = client(api)
        created = request(
            f"accounts/{account}/credentials", {"purpose": "trading_password", "secret": "fixture"}
        )
        handle = created.body["result"]["handle"]
        path, row = draft(request, account, {"type": "credential", "credential_handle": handle})
        for name in STEPS[:boundary]:
            earlier = step(request, path, row, name)
            assert earlier.status == 200
            row = earlier.body["result"]
        credential = f"credentials/{handle}"
        revoked = request(
            credential + "/revocation-requests", {}, etag=request(credential).body["etag"]
        )
        assert revoked.body["result"]["status"] == "success"
        response = step(request, path, row, STEPS[boundary])
        assert response.status == 409
        assert response.body["result"]["code"] == "credential_reference_unusable"
        assert request(path).body["state"] == row["state"]


def test_missing_application_acknowledgement_holds_original_receipt(monkeypatch):
    monkeypatch.setattr(SyntheticApplicationDelegate, "apply", lambda *args, **kwargs: None)
    with disposable_routes(records(), ("a",)) as (api, accounts):
        request = client(api)
        path, row = draft(request, next(iter(accounts)), ACCOUNT)
        for name in STEPS[:-1]:
            row = step(request, path, row, name).body["result"]
        key = str(uuid4())
        first = step(request, path, row, STEPS[-1], key=key)
        assert first.body["result"]["state"] == "application_outcome_unknown"
        assert first.status == 202 and first.body["phase"] == "unknown"
        assert step(request, path, row, STEPS[-1], key=key) == first
        assert step(client(api, "reviewer"), path, first.body["result"], STEPS[-1]).status == 409


def test_replacement_verifier_invalidates_session_even_with_same_epoch():
    repository = records()
    sessions = Sessions(repository)
    challenge, csrf = sessions.bootstrap()
    token, _ = sessions.login(challenge, csrf, "operator", SECRET)
    repository["operator"] = LoginRecord(
        repository["operator"].principal, hashlib.sha256(b"B" * 43).digest()
    )
    with pytest.raises(Denied, match="authentication_required"):
        sessions.require(token)


@pytest.mark.parametrize("outcome", ["applied", "rejected", "not_applied"])
def test_only_original_authoritative_reconciliation_releases_hold(monkeypatch, outcome, tmp_path):
    genuine_apply = SyntheticApplicationDelegate.apply
    proofs = {}

    def apply_then_lose_ack(self, **fields):
        self.set_outcome(operation_id=fields["operation_id"], outcome=outcome)
        proofs[fields["operation_id"]] = genuine_apply(self, **fields)
        return None

    monkeypatch.setattr(SyntheticApplicationDelegate, "apply", apply_then_lose_ack)
    evidence = "missing"

    def lookup(intent):
        if evidence == "missing":
            return None
        proof = proofs[intent.operation_id]
        if evidence == "invalid":
            return proof.model_copy(update={"operation_id": "foreign"})
        return proof

    with (
        disposable_routes(
            records(),
            ("a",),
            lookup=lookup,
        ) as (api, accounts),
        https(api, tmp_path) as (send, *_),
    ):
        request = client(api, transport=send)
        path, row = draft(request, next(iter(accounts)), ACCOUNT)
        for name in STEPS[:-1]:
            row = step(request, path, row, name).body["result"]
        key = str(uuid4())
        lost = step(request, path, row, STEPS[-1], key=key)
        current = lost.body["result"]
        missing = step(request, path, current, "reconciliation-requests")
        assert missing.body["result"]["code"] == "original_evidence_unavailable"
        assert request(f"operations/{lost.body['identifier']}").body["phase"] == "unknown"
        evidence = "invalid"
        invalid = step(request, path, current, "reconciliation-requests")
        assert invalid.body["result"]["code"] == "original_evidence_invalid"
        assert request(f"operations/{lost.body['identifier']}").body["phase"] == "unknown"
        evidence = "original"
        reconciled = step(client(api, "reviewer", send), path, current, "reconciliation-requests")
        expected = "applied" if outcome == "applied" else "application_failed"
        assert reconciled.body["result"]["state"] == expected
        replay = step(request, path, row, STEPS[-1], key=key)
        assert replay.body["identifier"] == lost.body["identifier"]
        assert replay.body["phase"] == "recorded"
        assert replay.body["result"]["state"] == expected
        assert len(proofs) == 1


def test_https_revocation_and_rotation_inspection(tmp_path: Path):
    with (
        disposable_routes(records(), ("a",), **protection_fixture()) as (api, accounts),
        https(
            api,
            tmp_path,
        ) as (send, *_),
    ):
        request = client(api, transport=send)
        account = next(iter(accounts))
        created = request(
            f"accounts/{account}/credentials", {"purpose": "trading_password", "secret": "fixture"}
        )
        credential = "credentials/" + created.body["result"]["handle"]
        result = request(
            credential + "/revocation-requests", {}, etag=request(credential).body["etag"]
        )
        assert result.body["result"]["status"] == "success"
        assert request(credential).body["revoked"] is True
        created = request(
            f"accounts/{account}/credentials", {"purpose": "trading_password", "secret": "fixture"}
        )
        credential = "credentials/" + created.body["result"]["handle"]
        staged = request(
            credential + "/rotation-requests",
            {"new_secret": "replacement"},
            etag=request(credential).body["etag"],
        )
        rotation = "credential-operations/" + staged.body["result"]["handle"]
        status = request(rotation)
        assert status.status == 200
        planned = request(rotation + "/recovery-inspections", {}, etag=status.body["etag"])
        assert planned.body["result"]["status"] == "uncertain"
        assert request(credential).body["revoked"] is False
        assert "replacement" not in repr(planned.body)


def test_https_negative_approval_leaves_configuration_rejected(tmp_path: Path):
    with (
        disposable_routes(records(), ("a",)) as (api, accounts),
        https(api, tmp_path) as (send, *_),
    ):
        request = client(api, transport=send)
        path, row = draft(request, next(iter(accounts)), ACCOUNT)
        for name in STEPS[:2]:
            row = step(request, path, row, name).body["result"]
        rejected = request(
            path + "/approvals", {"desired_version": 1, "decision": "reject"}, etag=row["etag"]
        )
        assert rejected.body["result"]["state"] == "rejected"
        assert request(path).body["applied_version"] == 0


def test_logout_and_concurrent_login_are_bound_to_one_challenge():
    sessions = Sessions(records())
    challenge, csrf = sessions.bootstrap()

    def login():
        try:
            return sessions.login(challenge, csrf, "operator", SECRET)
        except Denied:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: login(), range(2)))
    [(token, session)] = [result for result in results if result]
    sessions.revoke(token, session.csrf)
    with pytest.raises(Denied, match="authentication_required"):
        sessions.require(token)


def test_https_worker_saturation_and_shutdown_wait_for_quiescence(tmp_path, monkeypatch):
    entered = [Event(), Event()]
    release = Event()
    original = OfflineHTTPS.run
    stopped = Event()

    def run(self):
        try:
            original(self)
        finally:
            stopped.set()

    monkeypatch.setattr(OfflineHTTPS, "run", run)
    with disposable_routes(records(), ("a",)) as (api, _):
        positions = iter(entered)

        def blocking(request):
            next(positions).set()
            assert release.wait(5)
            return Response(200, {"fixture": "done"})

        monkeypatch.setattr(api, "handle", blocking)
        with https(api, tmp_path) as (send, _, _, worker, server), ThreadPoolExecutor(2) as pool:
            req = Request("GET", BASE + "bootstrap", {}, None)
            try:
                first = pool.submit(send, req)
                assert entered[0].wait(2)
                second = pool.submit(send, req)
                assert entered[1].wait(2)
                assert send(req).status == 503
                for future in (first, second):
                    assert future.result(timeout=3).body == {"code": "request_outcome_unknown"}
                assert send(req).body == {"code": "service_busy"}
                server.stop()
                assert worker.is_alive() and not stopped.is_set()
            finally:
                release.set()
            assert stopped.wait(3)


def test_https_timeout_cancels_queued_command_and_returns_slot(tmp_path, monkeypatch):
    pending = Future()

    class PausedExecutor(ThreadPoolExecutor):
        def submit(self, fn, *args, **kwargs):
            if not pending.done():
                return pending
            return super().submit(fn, *args, **kwargs)

    def executor(max_workers):
        return (PausedExecutor if max_workers == 2 else ThreadPoolExecutor)(max_workers)

    monkeypatch.setattr(service, "ThreadPoolExecutor", executor)
    with disposable_routes(records(), ("a",)) as (api, _), https(api, tmp_path) as (send, *_):
        req = Request("GET", BASE + "bootstrap", {}, None)
        assert send(req).body == {"code": "request_cancelled"}
        assert pending.cancelled()
        assert send(req).status == 200


def test_https_lost_response_replays_durable_draft(tmp_path, monkeypatch):
    original = management_http._send
    dropped = []

    def drop_first_draft(sock, response):
        body = response.body or {}
        if body.get("result", {}).get("state") == "draft" and not dropped:
            dropped.append(body)
            return
        original(sock, response)

    monkeypatch.setattr(management_http, "_send", drop_first_draft)
    with (
        disposable_routes(records(), ("a",)) as (api, accounts),
        https(api, tmp_path) as (send, *_),
    ):
        request = client(api, transport=send)
        path = f"accounts/{next(iter(accounts))}/configurations"
        payload = {"module": "shiva", "payload": ACCOUNT}
        key = str(uuid4())
        with pytest.raises(http.client.RemoteDisconnected):
            request(path, payload, key=key)
        assert request(path, payload, key=key).body == dropped[0]


def test_https_connection_limit_rejects_ninth_connection(tmp_path, monkeypatch):
    arrived = Event()
    release = Event()
    admitted = []
    original = OfflineHTTPS._connection

    def block(self, peer):
        admitted.append(peer)
        if len(admitted) == 8:
            arrived.set()
        release.wait(5)
        original(self, peer)

    monkeypatch.setattr(OfflineHTTPS, "_connection", block)
    with disposable_routes(records(), ("a",)) as (api, _), https(api, tmp_path) as (_, port, *_):
        peers = []
        try:
            for _ in range(8):
                peers.append(socket.create_connection(("127.0.0.1", port), timeout=2))
            assert arrived.wait(2)
            with socket.create_connection(("127.0.0.1", port), timeout=2) as excess:
                try:
                    assert excess.recv(1) == b""
                except ConnectionResetError:
                    pass
            assert len(admitted) == 8
        finally:
            for peer in peers:
                peer.close()
            release.set()


def test_https_disconnect_before_complete_body_never_dispatches(tmp_path, monkeypatch):
    with disposable_routes(records(), ("a",)) as (api, _):
        received = []
        original = api.handle

        def observe(request):
            received.append(request.path)
            return original(request)

        monkeypatch.setattr(api, "handle", observe)
        with https(api, tmp_path) as (send, port, context, *_):
            with socket.create_connection(("127.0.0.1", port), timeout=2) as peer:
                with context.wrap_socket(peer, server_hostname="127.0.0.1") as tls:
                    tls.sendall(
                        (
                            f"POST {BASE}sessions HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                            f"Origin: https://127.0.0.1:{port}\r\n"
                            "Content-Type: application/json\r\nContent-Length: 12\r\n\r\n{"
                        ).encode()
                    )
            assert send(Request("GET", BASE + "bootstrap", {}, None)).status == 200
        assert received == [BASE + "bootstrap"]


def test_handshake_saturation_releases_slots(tmp_path, monkeypatch):
    import trishul.management_api.service as service

    original = service.verify_assets
    entered = [Event(), Event()]
    positions = iter(entered)
    release = Event()

    def hold(server, client_context):
        # Only the per-connection checks run through this binding.
        next(positions).set()
        assert release.wait(5)
        original(server, client_context)

    monkeypatch.setattr(service, "verify_assets", hold)
    with (
        disposable_routes(records(), ("a",)) as (api, _),
        https(api, tmp_path) as (
            _,
            port,
            context,
            worker,
            server,
        ),
    ):
        peers = []
        try:
            for signal in entered:
                peers.append(socket.create_connection(("127.0.0.1", port), timeout=2))
                assert signal.wait(2)
            with socket.create_connection(("127.0.0.1", port), timeout=2) as excess:
                with pytest.raises(OSError):
                    context.wrap_socket(excess, server_hostname="127.0.0.1")
            assert worker.is_alive()
        finally:
            server.stop()
            release.set()
            for peer in peers:
                peer.close()
