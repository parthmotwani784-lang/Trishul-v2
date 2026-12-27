"""Opt-in local HTTPS composition for monitoring, management and Launcher."""

import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread
from typing import Annotated, cast

from pydantic import Field

from trishul.dashboard.service import ALL_SCOPES, DashboardService
from trishul.dashboard.service import Principal as MonitorPrincipal
from trishul.dashboard.synthetic import SyntheticSource
from trishul.dashboard.terminal import SCRIPT_HASH, render_dashboard
from trishul.management_api.commands import Dispatcher, Outcome, Target
from trishul.management_api.contracts import DTO
from trishul.management_api.domain import Configurations, Credentials
from trishul.management_api.errors import Denied
from trishul.management_api.principals import Principal
from trishul.management_api.routes import PageResponse, Request, Response, _cookies
from trishul.management_api.service import OfflineHTTPS, disposable_routes
from trishul.management_api.sessions import SESSION_COOKIE, LoginRecord, Sessions
from trishul.offline.launcher_fixture import Action, FixtureLauncher

from .client import JS
from .delegate_routes import DelegateRoutes
from .launcher_client import LAUNCHER_JS
from .module_client import MODULE_JS
from .page import CSS, HTML

_LAUNCHER = "/workspace/launcher"
_TARGET = Target("offline", "launcher", "", "offline", "launcher:offline")
_RECEIPT = re.compile(r"/receipts/(start|stop)/([0-9a-f-]{36})")
_OPERATIONS = {"launcher:start": "start", "launcher:stop": "stop"}
_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "frame-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
_MONITOR_CSP = (
    f"default-src 'none'; script-src 'sha256-{SCRIPT_HASH}'; style-src 'unsafe-inline'; "
    "frame-ancestors 'self'; base-uri 'none'; form-action 'none'; sandbox allow-scripts"
)
_SHELL = (
    HTML.replace(
        '<div id="workspace" hidden>',
        '<nav id="shell-nav" aria-label="Dashboard sections" hidden></nav>'
        '<section id="shell-panel" class="card" hidden></section><div id="workspace" hidden>',
    )
    .replace("<title>Account management", "<title>Control terminal")
    .replace("<small>Account management", "<small>Control terminal")
)
_CSS = (
    CSS
    + """
.shell-hide-management>.overview,.shell-hide-management>.tabs,
.shell-hide-management>#setup,.shell-hide-management>#detail,
.shell-hide-management>#directory,.shell-hide-management>section:not(#reauth){
  display:none!important
}
main:has(#shell-nav){max-width:1680px}
body:has(#shell-panel iframe){display:flex;flex-direction:column;height:100dvh}
main:has(#shell-panel iframe){display:flex;flex:1;flex-direction:column;width:100%;
min-height:0;margin:0 auto;padding-bottom:12px}
#shell-panel:has(iframe){display:flex;flex:1;min-height:340px;padding:0;overflow:hidden}
#shell-panel iframe{display:block;width:100%;border:0}
#shell-nav{display:flex;flex-wrap:wrap;gap:6px;border-bottom:1px solid var(--edge);
padding-bottom:8px;margin:0 0 12px}
#shell-nav [aria-pressed=true]{border-color:var(--accent);background:var(--selection);color:var(--accent)}
#shell-panel>button{margin:0 6px 6px 0}
"""
)
_ASSETS = {
    "/workspace": PageResponse(_SHELL.encode(), "text/html; charset=utf-8", _CSP),
    "/workspace/theme": PageResponse(_CSS.encode(), "text/css; charset=utf-8", _CSP),
    "/workspace/client": PageResponse(
        (JS + MODULE_JS + LAUNCHER_JS).encode(), "text/javascript; charset=utf-8", _CSP
    ),
}


class Generation(DTO):
    generation: Annotated[int, Field(ge=0, le=2**63 - 1)]


class Recovery(DTO):
    operation: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class UnifiedRoutes(DelegateRoutes):
    def __init__(
        self,
        root: Path,
        sessions: Sessions,
        dispatcher: Dispatcher,
        configs: Configurations,
        credentials: Credentials,
        accounts: dict[str, str],
    ) -> None:
        super().__init__(root, sessions, dispatcher, configs, credentials, accounts)
        self.launcher = FixtureLauncher(root)
        self.monitor = DashboardService(SyntheticSource())

    def presentation(self, request: Request) -> Response | PageResponse | None:
        if request.path not in _ASSETS and request.path != "/workspace/monitor":
            return None
        if request.method != "GET":
            return Response(405, {"code": "method_not_allowed"})
        if request.path in _ASSETS:
            return _ASSETS[request.path]
        try:
            principal = self._principal(request)
            scopes = frozenset(
                scope
                for scope in ALL_SCOPES
                if principal.permits(
                    account="", module="dashboard", purpose="", scope=f"monitor:{scope}"
                )
            )
            if not scopes:
                raise Denied(404, "resource_not_found")
            accounts = frozenset(
                grant.account
                for grant in principal.grants
                if grant.account in {"synthetic-alpha", "synthetic-beta"}
                and grant.module == "dashboard"
                and grant.purpose == ""
                and "monitor:account" in grant.scopes
            )
            snapshot = self.monitor.view(
                MonitorPrincipal(principal.identifier, scopes, accounts), at=datetime.now(UTC)
            )
        except Denied as error:
            return Response(error.status, {"code": error.code})
        return PageResponse(
            render_dashboard(snapshot, embedded=True).encode(),
            "text/html; charset=utf-8",
            _MONITOR_CSP,
        )

    def _principal(self, request: Request, *, command: bool = False) -> Principal:
        token = _cookies(request.headers.get("cookie", "")).get(SESSION_COOKIE, "")
        csrf = request.headers.get("x-trishul-csrf", "") if command else None
        return self._sessions.require(token, csrf=csrf, recent=command).principal

    def _handle(self, request: Request) -> Response:
        if request.path != _LAUNCHER and not request.path.startswith(_LAUNCHER + "/"):
            return super()._handle(request)
        part = request.path.removeprefix(_LAUNCHER)
        command = request.method == "POST"
        principal = self._principal(request, command=command)
        journal = self._dispatcher.journal
        if request.method == "GET":
            Dispatcher.authorize(principal, _TARGET, "launcher:read")
            if not part:
                view = self.launcher.view()
                held = journal.lane_held(_TARGET.lane)

                def allowed(scope: str) -> bool:
                    return principal.permits(
                        account=_TARGET.account, module=_TARGET.module, purpose="", scope=scope
                    )

                return Response(
                    200,
                    {
                        **view,
                        "held": held,
                        "can_diagnose": allowed("launcher:diagnose"),
                        "can_recover": allowed("launcher:recover"),
                        "can_start": not held
                        and view["state"] == "stopped"
                        and allowed("launcher:start"),
                        "can_stop": not held
                        and view["state"] == "running"
                        and allowed("launcher:stop"),
                    },
                )
            if part == "/diagnostics":
                Dispatcher.authorize(principal, _TARGET, "launcher:diagnose")
                return Response(200, self.launcher.diagnostics())
            if part == "/original":
                row = journal.pending_launcher(principal.identifier)
                if row is None or row[3] not in _OPERATIONS:
                    raise Denied(404, "resource_not_found")
                Dispatcher.authorize(principal, _TARGET, row[3])
                return Response(202, asdict(row[4]))
            if match := _RECEIPT.fullmatch(part):
                action, key = match.groups()
                Dispatcher.authorize(principal, _TARGET, "launcher:" + action)
                row = journal.status_by_key(
                    key, principal.identifier, _TARGET.account, "launcher-" + action
                )
                if row is None or row[:4] != (
                    _TARGET.account,
                    _TARGET.module,
                    "",
                    "launcher:" + action,
                ):
                    raise Denied(404, "resource_not_found")
                return Response(200 if row[4].phase == "recorded" else 202, asdict(row[4]))
        if command and part in {"/start", "/stop"}:
            action_typed = cast(Action, part[1:])
            generation = Generation.model_validate(request.body).generation

            def invoke(operation: str) -> Outcome:
                result = self.launcher.perform(
                    operation, principal.identifier, action_typed, generation
                )
                return Outcome(result or {"code": "effect_unknown"}, uncertain=result is None)

            receipt = self._dispatcher.submit(
                authenticate=lambda: self._principal(request, command=True),
                target=_TARGET,
                kind="launcher-" + action_typed,
                scope="launcher:" + action_typed,
                key=request.headers.get("idempotency-key", ""),
                precondition=None,
                canonical_input={"generation": generation},
                current_etag=None,
                invoke=invoke,
            )
            return Response(200 if receipt.phase == "recorded" else 202, asdict(receipt))
        if command and part == "/recovery":
            Dispatcher.authorize(principal, _TARGET, "launcher:recover")
            original = Recovery.model_validate(request.body).operation
            row = journal.status(original, principal.identifier)
            if (
                row is None
                or row[:3] != (_TARGET.account, _TARGET.module, "")
                or row[3] not in _OPERATIONS
            ):
                raise Denied(404, "resource_not_found")
            Dispatcher.authorize(principal, _TARGET, row[3])
            receipt = row[4]
            if receipt.phase == "unknown":
                result = self.launcher.lookup(
                    original, principal.identifier, cast(Action, _OPERATIONS[row[3]])
                )
                if result is not None:
                    if self._principal(request, command=True) != principal:
                        raise Denied(401, "authentication_required")
                    receipt = journal.complete_launcher(receipt, principal.identifier, result)
            return Response(200 if receipt.phase == "recorded" else 202, asdict(receipt))
        raise Denied(404, "resource_not_found")


@contextmanager
def unified_https(
    principals: Mapping[str, LoginRecord],
    *,
    port: int,
    monitoring_port: int,
    cert: Path,
    key: Path,
    ca: Path,
    workspace_id: str | None = None,
    workspace_key: bytes | None = None,
) -> Iterator[OfflineHTTPS]:
    """Compose the existing TLS server with fixed built-in assets and fixture routes."""
    with disposable_routes(
        principals,
        (),
        workspace_id=workspace_id,
        workspace_key=workspace_key,
        route_factory=UnifiedRoutes,
    ) as (routes, _):
        assert isinstance(routes, UnifiedRoutes)
        try:
            host = OfflineHTTPS(
                port, monitoring_port, cert, key, ca, routes, presentation=routes.presentation
            )
            thread = Thread(target=host.run, name="dm7-offline-https")
            thread.start()
            try:
                yield host
            finally:
                host.stop()
                thread.join()
        finally:
            routes.launcher.close()
