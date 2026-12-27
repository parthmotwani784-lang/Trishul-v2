"""Opt-in account registry routes inside the existing DM-3 authorization boundary."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from trishul.contracts.credential import parse_credential_ref
from trishul.management_api.commands import Dispatcher, Outcome, Target
from trishul.management_api.contracts import DTO, AccountInput, DraftInput
from trishul.management_api.domain import Configurations, Credentials, config_view
from trishul.management_api.errors import Denied
from trishul.management_api.principals import Principal
from trishul.management_api.receipts import Resource
from trishul.management_api.routes import Request, Response, Routes, _cookies
from trishul.management_api.sessions import SESSION_COOKIE, Session, Sessions

from .registry import AssociationInput, RegistrationInput, Registry, RevisionInput
from .workspace import CONTEXT

REGISTRY = Target("", "shiva", "", "", "")


class DirectoryInput(DTO):
    search: str = ""
    after: str | None = None
    limit: int = 20


class RegistryRoutes(Routes):
    def __init__(
        self,
        root: Path,
        sessions: Sessions,
        dispatcher: Dispatcher,
        configs: Configurations,
        credentials: Credentials,
        accounts: dict[str, str],
    ) -> None:
        if accounts:
            raise ValueError("registered workspace excludes preprovisioned account aliases")
        super().__init__(sessions, dispatcher, configs, credentials, accounts, "shiva")
        self.registry = Registry(root / "configuration.db")

    def _account_key(self, handle: str) -> str | None:
        return self.registry.resolve(handle)

    def _session(self, token: str, *, csrf: str | None = None, recent: bool = False) -> Session:
        session = super()._session(token, csrf=csrf, recent=recent)
        principal = session.principal
        if not principal.permits(account="", module="shiva", purpose="", scope="registry:read"):
            return session
        return replace(
            session,
            principal=replace(
                principal,
                grants=principal.grants + self.registry.grants(principal),
            ),
        )

    def _handle(self, request: Request) -> Response:
        if not request.path.startswith("/workspace/"):
            return super()._handle(request)
        token = _cookies(request.headers.get("cookie", "")).get(SESSION_COOKIE, "")
        csrf = request.headers.get("x-trishul-csrf", "") if request.method == "POST" else None
        principal = self._session(token, csrf=csrf).principal
        Dispatcher.authorize(principal, REGISTRY, "registry:read")
        owner = principal.identifier
        path = request.path
        if path == CONTEXT and request.method == "GET":
            return Response(
                200,
                {
                    "registry": True,
                    "can_register": principal.permits(
                        account="", module="shiva", purpose="", scope="registry:register"
                    ),
                },
            )
        if path == "/workspace/directory" and request.method in {"GET", "POST"}:
            query = DirectoryInput.model_validate(request.body if request.method == "POST" else {})
            return Response(
                200, self.registry.directory(owner, query.search, query.after, query.limit)
            )
        if path == "/workspace/registration" and request.method == "POST":
            Dispatcher.authorize(
                self._session(token, csrf=csrf, recent=True).principal,
                REGISTRY,
                "registry:register",
            )
            entry = RegistrationInput.model_validate(request.body)
            key = request.headers.get("idempotency-key", "")
            return Response(200, self.registry.register(owner, key, entry))
        if request.method == "GET" and path.startswith("/workspace/registration/"):
            Dispatcher.authorize(principal, REGISTRY, "registry:register")
            return Response(
                200, self.registry.lookup(owner, path.removeprefix("/workspace/registration/"))
            )
        if request.method == "GET" and path.startswith("/workspace/accounts/"):
            account = self.registry.owned(owner, path.removeprefix("/workspace/accounts/"))
            detail = account.summary()
            payload = account.payload
            detail["configuration"] = {
                key: value
                for key, value in payload.model_dump(exclude={"alias"}).items()
                if key in AccountInput.model_fields
            }
            detail["catalog"] = {
                "platforms": ["fixture-terminal", "fixture-api"],
                "bound_platform": payload.platform,
                "purposes": list(account.purposes),
                "requires_login": payload.login_id is not None,
            }
            detail["scopes"] = sorted(
                {
                    scope
                    for grant in principal.grants
                    if grant.account == account.key
                    and grant.module == "shiva"
                    and not grant.purpose
                    for scope in grant.scopes
                }
            )
            detail["credential_scopes"] = {
                purpose: sorted(
                    {
                        scope
                        for grant in principal.grants
                        if grant.account == account.key
                        and grant.module == "shiva"
                        and grant.purpose == purpose
                        for scope in grant.scopes
                    }
                )
                for purpose in account.purposes
            }
            detail["compatibility"] = {"status": "unknown"}
            detail["rules"] = {"mode": "manual", "retain_manual_limits": True}
            record = self._config.account_record(account.key)
            if record is not None:
                resource = self._dispatcher.journal.resource_for(
                    account=account.key, kind="configuration", domain=record.config_id
                )
                if resource:
                    detail["current"] = config_view(record, resource.handle)
                    detail["associations"] = [
                        {
                            "handle": row["handle"],
                            "purpose": row["purpose"],
                            "version": row["credential_version"],
                        }
                        for row in self.registry.bindings(account.key, record.desired_version)
                    ]
            return Response(200, detail)
        raise Denied(404, "resource_not_found")

    def _account(
        self, request: Request, handle: str, action: str, token: str, csrf: str
    ) -> Response:
        if request.method == "POST" and action == "configurations":
            owner = self._session(token, csrf=csrf).principal.identifier
            account = self.registry.owned(owner, handle)
            draft = DraftInput.model_validate(request.body)
            expected = account.payload.model_copy(update={"alias": account.alias})
            if (
                draft.module != "shiva"
                or not isinstance(draft.payload, AccountInput)
                or AccountInput.model_validate(
                    expected.model_dump(include=set(AccountInput.model_fields))
                )
                != draft.payload
            ):
                raise Denied(409, "registered_identity_mismatch")
        return super()._account(request, handle, action, token, csrf)

    def _object(
        self, request: Request, item: Resource, action: str, token: str, csrf: str
    ) -> Response:
        if (
            request.method != "POST"
            or item.kind != "configuration"
            or action
            not in {
                "revision-requests",
                "credential-associations",
            }
        ):
            return super()._object(request, item, action, token, csrf)
        target = self._target(item)
        if action == "revision-requests":
            revision = RevisionInput.model_validate(request.body)
            scope = "config:revise"

            def invoke(operation: str) -> Outcome:
                return self._config.revise_account(
                    item,
                    version=revision.desired_version,
                    alias=revision.alias,
                    group=revision.account_group,
                    operation=operation,
                )
        else:
            association = AssociationInput.model_validate(request.body)
            scope = "credential:associate"

            def invoke(operation: str) -> Outcome:
                principal = self._session(token, csrf=csrf, recent=True).principal
                return self._associate(item, association, operation, principal)

        response = self._submit(
            request,
            token,
            csrf,
            target,
            action,
            scope,
            True,
            lambda: str(self._read(item)["etag"]),
            invoke,
        )
        result = (response.body or {}).get("result")
        if isinstance(result, dict) and result.get("code"):
            return Response(409, response.body)
        return response

    def _associate(
        self,
        item: Resource,
        entry: AssociationInput,
        operation: str,
        principal: Principal,
    ) -> Outcome:
        current = self._config.read(item)
        if current.desired_version != entry.desired_version:
            return Outcome({"code": "stale_version"})
        if current.state not in {"draft", "superseded", "validated"}:
            return Outcome({"code": "credential_binding_held"})
        try:
            credential = self._resource(entry.credential_handle, "credential")
            if (
                credential.account != item.account
                or credential.module != item.module
                or credential.purpose != entry.purpose
            ):
                return Outcome({"code": "credential_reference_unusable"})
            Dispatcher.authorize(principal, self._target(credential), "credential:metadata:read")
            reference = self._credentials.reference(credential)
            if (
                parse_credential_ref(reference.credref)[1] != entry.credential_version
                or self._dispatcher.journal.lane_held(f"credentials:{item.account}")
                or not self._credentials.valid_reference(reference, credential.module)
            ):
                return Outcome({"code": "credential_reference_unusable"})
            self.registry.bind(item.account, entry, reference.credref, operation)
        except Denied as exc:
            return Outcome({"code": exc.code})
        return Outcome(
            {
                "association": "recorded",
                "purpose": entry.purpose,
                "credential_version": entry.credential_version,
                "desired_version": entry.desired_version,
            }
        )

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
        def checked(operation: str) -> Outcome:
            if kind == "application-requests":
                item = self._resource(target.handle, "configuration")
                version = self._config.read(item).desired_version
                bindings = self.registry.bindings(item.account, version)
                if not bindings or self._dispatcher.journal.lane_held(
                    f"credentials:{item.account}"
                ):
                    return Outcome({"code": "credential_reference_unusable"})
                for binding in bindings:
                    try:
                        credential = self._resource(binding["handle"], "credential")
                        reference = self._credentials.reference(credential)
                    except Denied:
                        return Outcome({"code": "credential_reference_unusable"})
                    if (
                        credential.account != item.account
                        or credential.module != item.module
                        or reference.purpose != binding["purpose"]
                        or reference.credref != binding["ref"]
                        or parse_credential_ref(reference.credref)[1]
                        != binding["credential_version"]
                        or not self._credentials.valid_reference(reference, credential.module)
                    ):
                        return Outcome({"code": "credential_reference_unusable"})
            return invoke(operation)

        return super()._submit(request, token, csrf, target, kind, scope, recent, etag, checked)


def registry_route_factory(
    root: Path,
    sessions: Sessions,
    dispatcher: Dispatcher,
    configs: Configurations,
    credentials: Credentials,
    accounts: dict[str, str],
) -> Routes:
    return RegistryRoutes(root, sessions, dispatcher, configs, credentials, accounts)
