"""Explicit route registry and scoped command dispatch."""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass

from pydantic import ValidationError

from .commands import Dispatcher, Outcome, Target
from .contracts import (
    DTO,
    AccountInput,
    ApprovalInput,
    CredentialInput,
    DraftInput,
    Empty,
    Login,
    NewSecret,
    Reauth,
    VersionInput,
)
from .domain import Configurations, Credentials, config_view
from .errors import Denied
from .principals import Principal
from .receipts import Resource
from .sessions import PREAUTH_COOKIE, SESSION_COOKIE, Session, Sessions

_BASE = "/management/v1/"
_CONFIG: dict[str, tuple[str, type[DTO], bool]] = {
    "validation-requests": ("config:validate", VersionInput, False),
    "approval-requests": ("config:request_approval", VersionInput, False),
    "approvals": ("config:approve", ApprovalInput, True),
    "application-requests": ("config:apply", VersionInput, True),
    "reconciliation-requests": ("config:reconcile", VersionInput, True),
    "rollback-plans": ("config:rollback:plan", VersionInput, False),
}
_CREDENTIAL: dict[str, tuple[str, type[DTO], bool]] = {
    "verification-requests": ("credential:verify", Empty, False),
    "rotation-requests": ("credential:rotate", NewSecret, True),
    "replacement-requests": ("credential:replace", NewSecret, True),
    "revocation-requests": ("credential:revoke", Empty, True),
}
_ROTATION: dict[str, tuple[str, type[DTO], bool]] = {
    "handover-requests": ("credential:handover", Empty, True),
    "recovery-inspections": ("credential:recover", Empty, False),
}
_HANDLE = re.compile(r"[a-f0-9]{32}")


@dataclass(frozen=True, slots=True)
class Request:
    method: str
    path: str
    headers: dict[str, str]
    body: object
    query: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    body: dict[str, object] | None = None
    cookies: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PageResponse:
    """In-process HTML or asset supplied by an approved fixed route."""

    body: bytes
    content_type: str
    csp: str


def _cookie(name: str, value: str, *, expire: bool = False) -> str:
    return f"{name}={value}; Secure; HttpOnly; SameSite=Strict; Path=/" + (
        "; Max-Age=0" if expire else ""
    )


def _cookies(header: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in header.split(";"):
        key, sep, value = part.strip().partition("=")
        if not sep:
            continue
        if key in result:
            raise Denied(400, "duplicate_cookie")
        result[key] = value
    return result


class Routes:
    def __init__(
        self,
        sessions: Sessions,
        dispatcher: Dispatcher,
        configurations: Configurations,
        credentials: Credentials,
        accounts: dict[str, str],
        credential_module: str,
    ) -> None:
        self._sessions = sessions
        self._dispatcher = dispatcher
        self._config = configurations
        self._credentials = credentials
        self._accounts = accounts.copy()
        self._credential_module = credential_module

    def _account_key(self, handle: str) -> str | None:
        return self._accounts.get(handle)

    def _session(self, token: str, *, csrf: str | None = None, recent: bool = False) -> Session:
        return self._sessions.require(token, csrf=csrf, recent=recent)

    def _resource(self, handle: str, kind: str) -> Resource:
        item = self._dispatcher.journal.resource(handle) if _HANDLE.fullmatch(handle) else None
        if item is None or item.kind != kind:
            raise Denied(404, "resource_not_found")
        return item

    @staticmethod
    def _target(item: Resource) -> Target:
        lane = (
            f"configuration:{item.domain_id}"
            if item.kind == "configuration"
            else f"credentials:{item.account}"
        )
        return Target(item.account, item.module, item.purpose, item.handle, lane)

    def handle(self, request: Request) -> Response:
        try:
            return self._handle(request)
        except Denied as exc:
            return Response(exc.status, {"code": exc.code})
        except ValidationError:
            return Response(422, {"code": "invalid_input"})

    def _handle(self, request: Request) -> Response:
        if not request.path.startswith(_BASE):
            raise Denied(404, "resource_not_found")
        parts = request.path.removeprefix(_BASE).split("/")
        cookies = _cookies(request.headers.get("cookie", ""))
        csrf = request.headers.get("x-trishul-csrf", "")
        token = cookies.get(SESSION_COOKIE, "")
        if parts == ["bootstrap"] and request.method == "GET":
            key, proof = self._sessions.bootstrap()
            return Response(200, {"csrf_token": proof}, (_cookie(PREAUTH_COOKIE, key),))
        if parts == ["sessions"] and request.method == "POST":
            login = Login.model_validate(request.body)
            key, session = self._sessions.login(
                cookies.get(PREAUTH_COOKIE, ""),
                csrf,
                login.principal_name,
                login.login_secret.get_secret_value(),
            )
            return Response(
                201,
                {"csrf_token": session.csrf},
                (_cookie(SESSION_COOKIE, key), _cookie(PREAUTH_COOKIE, "", expire=True)),
            )
        session = self._session(token, csrf=csrf if request.method == "POST" else None)
        if (
            request.method == "POST"
            and len(parts) == 3
            and parts[0] == "operations"
            and parts[2] == "recovery-inspections"
            and _HANDLE.fullmatch(parts[1])
        ):
            Empty.model_validate(request.body)
            receipt = self._dispatcher.recover_credential(
                parts[1],
                lambda: self._session(token, csrf=csrf).principal,
                self._credentials.recover,
            )
            return Response(200 if receipt.phase == "recorded" else 202, asdict(receipt))
        if (
            request.method == "GET"
            and len(parts) == 2
            and parts[0] in {"operations", "request-receipts"}
        ):
            journal = self._dispatcher.journal
            if parts[0] == "operations":
                row = journal.status(parts[1], session.principal.identifier)
            else:
                query = request.query or {}
                account = self._account_key(query.get("account_handle", ""))
                if account is None or not any(
                    g.account == account and "operations:read" in g.scopes
                    for g in session.principal.grants
                ):
                    raise Denied(404, "resource_not_found")
                row = journal.status_by_key(
                    parts[1], session.principal.identifier, account, query.get("command_kind", "")
                )
            if row is None:
                raise Denied(404, "resource_not_found")
            account, module, purpose, scope, receipt = row
            access = Target(account, module, purpose, "", "")
            self._dispatcher.authorize(session.principal, access, "operations:read")
            self._dispatcher.authorize(session.principal, access, scope)
            return Response(200, asdict(receipt))
        if parts == ["session"] and request.method == "GET":
            return Response(
                200, {"csrf_token": session.csrf, "principal": session.principal.identifier}
            )
        if parts == ["session", "reauthenticate"] and request.method == "POST":
            dto = Reauth.model_validate(request.body)
            key, renewed = self._sessions.reauthenticate(
                token, csrf, dto.login_secret.get_secret_value()
            )
            return Response(200, {"csrf_token": renewed.csrf}, (_cookie(SESSION_COOKIE, key),))
        if parts in (["session", "logout"], ["session", "revoke-all"]) and request.method == "POST":
            Empty.model_validate(request.body)
            self._sessions.revoke(token, csrf, all_sessions=parts[-1] == "revoke-all")
            return Response(204, cookies=(_cookie(SESSION_COOKIE, "", expire=True),))
        if parts in (["readiness"], ["capabilities"]) and request.method == "GET":
            scope = "diagnostics:read" if parts == ["readiness"] else "system:read"
            self._dispatcher.authorize(session.principal, Target("", "", "", "", ""), scope)
            return Response(
                200,
                {
                    "mode": "offline",
                    "collections": "unavailable",
                    "historical_versions": "unavailable",
                    "rollback_execution": "unavailable",
                },
            )
        if len(parts) == 3 and parts[0] == "accounts":
            return self._account(request, parts[1], parts[2], token, csrf)
        kinds = {
            "configurations": "configuration",
            "credentials": "credential",
            "credential-operations": "credential-operation",
        }
        if (
            request.method == "GET"
            and len(parts) == 4
            and parts[0] == "configurations"
            and parts[2] == "versions"
        ):
            item = self._resource(parts[1], "configuration")
            self._dispatcher.authorize(session.principal, self._target(item), "config:history:read")
            view = self._read(item)
            if parts[3] != str(view["desired_version"]):
                raise Denied(503, "capability_unavailable")
            return Response(200, view)
        if len(parts) in (2, 3) and parts[0] in kinds:
            item = self._resource(parts[1], kinds[parts[0]])
            return self._object(request, item, parts[2] if len(parts) == 3 else "", token, csrf)
        raise Denied(404, "resource_not_found")

    def _account(
        self, request: Request, handle: str, action: str, token: str, csrf: str
    ) -> Response:
        account = self._account_key(handle)
        if account is None:
            raise Denied(404, "resource_not_found")
        session = self._session(token)
        if request.method == "GET" and action in {"configurations", "operations", "audit"}:
            scope = {
                "configurations": "config:read",
                "operations": "operations:read",
                "audit": "audit:read",
            }[action]
            if not any(
                g.account == account and scope in g.scopes for g in session.principal.grants
            ):
                raise Denied(404, "resource_not_found")
            raise Denied(503, "capability_unavailable")
        if request.method != "POST":
            raise Denied(405, "method_not_allowed")
        if action == "configurations":
            draft = DraftInput.model_validate(request.body)
            target = Target(
                account, draft.module, "", handle, f"configuration-create:{account}:{draft.module}"
            )
            self._dispatcher.authorize(session.principal, target, "config:create")

            def create(operation: str) -> Outcome:
                payload = draft.payload
                if not isinstance(payload, AccountInput):
                    item = self._resource(payload.credential_handle, "credential")
                    if item.account != account:
                        raise Denied(404, "resource_not_found")
                    self._dispatcher.authorize(
                        session.principal, self._target(item), "credential:metadata:read"
                    )
                    return self._config.draft(
                        account, draft.module, self._credentials.reference(item), operation
                    )
                return self._config.draft(account, draft.module, payload, operation)

            # Reference permissions also apply when the original receipt is replayed.
            if not isinstance(draft.payload, AccountInput):
                item = self._resource(draft.payload.credential_handle, "credential")
                if item.account != account:
                    raise Denied(404, "resource_not_found")
                self._dispatcher.authorize(
                    session.principal, self._target(item), "credential:metadata:read"
                )
            return self._submit(
                request, token, csrf, target, action, "config:create", False, None, create
            )
        if action == "credentials":
            entry = CredentialInput.model_validate(request.body)
            target = Target(
                account, self._credential_module, entry.purpose, handle, f"credentials:{account}"
            )
            return self._submit(
                request,
                token,
                csrf,
                target,
                action,
                "credential:write",
                True,
                None,
                lambda operation: self._credentials.write(
                    account, self._credential_module, entry, operation
                ),
            )
        raise Denied(404, "resource_not_found")

    def _object(
        self,
        request: Request,
        item: Resource,
        action: str,
        token: str,
        csrf: str,
    ) -> Response:
        principal = self._session(token).principal
        target = self._target(item)
        is_config = item.kind == "configuration"
        if request.method == "GET":
            scope = "config:read" if is_config else "credential:metadata:read"
            if is_config and action == "audit":
                scope = "audit:read"
            self._dispatcher.authorize(principal, target, scope)
            if action == "application" or item.kind == "credential-operation":
                self._dispatcher.authorize(principal, target, "operations:read")
            if is_config and action == "audit":
                audit = self._config.read(item).audit
                if len(audit) > 50:
                    raise Denied(503, "capability_unavailable")
                return Response(
                    200, {"items": [{"state": e.to_state, "at": e.at.isoformat()} for e in audit]}
                )
            if action not in ({"", "application"} if is_config else {""}):
                raise Denied(404, "resource_not_found")
            return Response(200, self._read(item))
        matrix = (
            _CONFIG
            if is_config
            else _ROTATION
            if item.kind == "credential-operation"
            else _CREDENTIAL
        )
        if action not in matrix:
            reserved = {
                "rollback-preparation-requests": "config:rollback:prepare",
                "rollback-execution-requests": "config:rollback:execute",
                "revision-requests": "config:revise",
            }
            if is_config and action in reserved:
                self._dispatcher.authorize(principal, target, reserved[action])
                raise Denied(503, "capability_unavailable")
            raise Denied(404, "resource_not_found")
        scope, model, recent = matrix[action]
        self._dispatcher.authorize(principal, target, scope)
        dto = model.model_validate(request.body)
        if action in {"reconciliation-requests", "recovery-inspections"}:
            target = Target(
                target.account,
                target.module,
                target.purpose,
                target.handle,
                "inspection:" + target.lane,
            )
        return self._submit(
            request,
            token,
            csrf,
            target,
            action,
            scope,
            recent,
            lambda: str(self._read(item)["etag"]),
            lambda operation: (
                self._config.command(item, action, dto, operation)
                if is_config
                else self._credentials.command(item, action, dto, operation)
            ),
        )

    def _read(self, item: Resource) -> dict[str, object]:
        if item.kind == "configuration":
            return config_view(self._config.read(item), item.handle)
        return self._credentials.read(item)

    def _submit(
        self,
        request: Request,
        token: str,
        csrf: str,
        target: Target,
        kind: str,
        scope: str,
        recent: bool,
        etag: Callable[[], str] | None,
        invoke: Callable[[str], Outcome],
    ) -> Response:
        def authenticate() -> Principal:
            return self._session(token, csrf=csrf, recent=recent).principal

        receipt = self._dispatcher.submit(
            authenticate=authenticate,
            target=target,
            kind=kind,
            scope=scope,
            key=request.headers.get("idempotency-key", ""),
            precondition=request.headers.get("if-match"),
            canonical_input=request.body,
            current_etag=etag,
            invoke=invoke,
        )
        self._dispatcher.authorize(authenticate(), target, scope)
        status = 202 if receipt.phase != "recorded" else 200
        if receipt.result and receipt.result.get("code") == "capability_unavailable":
            status = 503
        if receipt.result and receipt.result.get("code") == "credential_reference_unusable":
            status = 409
        return Response(status, asdict(receipt))
