"""Test-only, exact-path TLS host for browser and HTTP qualification."""

import hashlib
import socket
import ssl
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from socketserver import BaseRequestHandler, TCPServer
from threading import Thread

from trishul.contracts.config_management import ApplicationConfirmation, ApplicationIntent
from trishul.contracts.identity import AccountIdentity
from trishul.management_api.errors import Denied
from trishul.management_api.http import _request, _send
from trishul.management_api.principals import Grant, Principal
from trishul.management_api.routes import Response
from trishul.management_api.service import disposable_routes
from trishul.management_api.sessions import LoginRecord
from trishul.management_api.tls import contexts, verify_assets
from trishul.management_ui.client import JS
from trishul.management_ui.delegate_routes import delegate_route_factory
from trishul.management_ui.module_client import MODULE_JS
from trishul.management_ui.module_routes import module_route_factory
from trishul.management_ui.modules import MODULES
from trishul.management_ui.page import CSS, HTML
from trishul.management_ui.registry_routes import registry_route_factory
from trishul.management_ui.workspace import API, CONTEXT, AccountFixture, Workspace

LOGIN = "A" * 43
CONFIG_SCOPES = frozenset(
    {
        "config:create",
        "config:read",
        "config:validate",
        "config:request_approval",
        "config:approve",
        "config:apply",
        "config:reconcile",
        "audit:read",
        "operations:read",
    }
)
CREDENTIAL_SCOPES = frozenset(
    {
        "credential:write",
        "credential:metadata:read",
        "credential:verify",
        "credential:rotate",
        "credential:replace",
        "credential:revoke",
        "credential:handover",
        "credential:recover",
        "operations:read",
    }
)
ASSETS = {
    "/workspace": ("text/html; charset=utf-8", HTML.encode()),
    "/workspace/theme": ("text/css; charset=utf-8", CSS.encode()),
    "/workspace/client": ("text/javascript; charset=utf-8", JS.encode()),
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


def account(investor: bool = False) -> AccountFixture:
    return AccountFixture(
        key="fixture-a",
        identity=AccountIdentity(
            schema_version=1,
            environment="demo",
            broker_id="fixture-broker",
            server_id="fixture-server",
            account_id="000042",
        ),
        platform="fixture-api" if investor else "fixture-terminal",
        account_type="investor" if investor else "evaluation",
        login_id=None if investor else "fixture-login",
        currency="USD",
        purposes=("investor_password",) if investor else ("trading_password", "investor_password"),
    )


def records(fixture: AccountFixture) -> dict[str, LoginRecord]:
    grants = (Grant(fixture.key, "shiva", "", CONFIG_SCOPES),) + tuple(
        Grant(fixture.key, "shiva", purpose, CREDENTIAL_SCOPES) for purpose in fixture.purposes
    )
    return {
        name: LoginRecord(
            Principal(name, 1, grants if name != "unscoped" else ()),
            hashlib.sha256(LOGIN.encode()).digest(),
        )
        for name in ("operator", "reviewer", "unscoped")
    }


class FixtureServer(TCPServer):
    request: socket.socket

    def handle_error(self, request: socket.socket, client_address: object) -> None:
        # Keep raw inbound requests and exception reprs out of diagnostics.
        pass


@contextmanager
def host(
    cert: Path,
    key: Path,
    ca: Path,
    *,
    investor: bool = False,
    registered: bool = False,
    modules: bool = False,
    delegates: bool = False,
    workspace_id: str | None = None,
    workspace_key: bytes | None = None,
    lookup: Callable[[ApplicationIntent], ApplicationConfirmation | None] = lambda _: None,
) -> Iterator[tuple[int, dict[str, LoginRecord]]]:
    fixture = account(investor)
    entries = records(fixture)
    if registered:
        entries = {
            name: LoginRecord(
                Principal(
                    name,
                    1,
                    ()
                    if name == "unscoped"
                    else (
                        Grant(
                            "",
                            "shiva",
                            "",
                            frozenset(
                                {
                                    "registry:read",
                                    "registry:register",
                                    "registry:configure",
                                    "registry:credentials",
                                    "registry:approve",
                                    "registry:apply",
                                    "registry:recover",
                                }
                            ),
                        ),
                        *(
                            Grant("", slug, "", frozenset({"module:read", "module:preview"}))
                            for slug in MODULES
                            if modules and name == "operator"
                        ),
                        *(
                            (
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
                                        if name == "operator"
                                        else {"source:read", "source:review"}
                                    ),
                                ),
                            )
                            if delegates
                            else ()
                        ),
                    ),
                ),
                entry.verifier,
            )
            for name, entry in entries.items()
        }
    server_tls, trust = contexts(cert, key, ca)
    with disposable_routes(
        entries,
        () if registered else (fixture.key,),
        lookup=lookup,
        workspace_id=workspace_id,
        workspace_key=workspace_key,
        route_factory=delegate_route_factory
        if delegates
        else module_route_factory
        if modules
        else registry_route_factory
        if registered
        else None,
    ) as (routes, handles):
        bound = (
            routes
            if registered
            else Workspace(
                routes.handle,
                fixture,
                next(iter(handles)),
                {name: entry.principal for name, entry in entries.items()},
            )
        )

        class Handler(BaseRequestHandler):
            def handle(self) -> None:
                try:
                    verify_assets(server_tls, trust)
                    self.request.settimeout(3)
                    with server_tls.wrap_socket(self.request, server_side=True) as connection:
                        self._respond(connection)
                except OSError, EOFError:
                    return

            def _respond(self, connection: ssl.SSLSocket) -> None:
                try:
                    request = _request(connection, f"127.0.0.1:{server.server_address[1]}")
                except Denied as denied:
                    _send(connection, Response(denied.status, {"code": denied.code}))
                    return
                except ValueError, RecursionError:
                    _send(connection, Response(400, {"code": "malformed_request"}))
                    return
                asset = ASSETS.get(request.path)
                if asset is not None and request.method == "GET":
                    media, body = asset
                    if modules and request.path == "/workspace/client":
                        body += MODULE_JS.encode()
                    headers = (
                        f"HTTP/1.1 200 OK\r\nContent-Type: {media}\r\n"
                        f"Content-Length: {len(body)}\r\nContent-Security-Policy: {CSP}\r\n"
                        "Connection: close\r\nCache-Control: no-store\r\n"
                        "X-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n"
                        "Cross-Origin-Resource-Policy: same-origin\r\n\r\n"
                    )
                    connection.sendall(headers.encode("ascii") + body)
                elif (
                    request.path == CONTEXT
                    or request.path.startswith(API + "/")
                    or (registered and request.path.startswith("/workspace/"))
                ):
                    try:
                        response = bound.handle(request)
                    except Exception:
                        response = Response(503, {"code": "request_outcome_unknown"})
                    _send(connection, response)
                else:
                    _send(connection, Response(404, {"code": "resource_not_found"}))

        with FixtureServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield server.server_address[1], entries
            finally:
                server.shutdown()
                thread.join()
