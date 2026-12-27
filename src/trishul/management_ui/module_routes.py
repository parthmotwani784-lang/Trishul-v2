"""Offline module views and pure validation through existing management sessions."""

import json
from pathlib import Path

from pydantic import ValidationError

from trishul.management_api.commands import Dispatcher
from trishul.management_api.domain import Configurations, Credentials
from trishul.management_api.errors import Denied
from trishul.management_api.routes import Request, Response, Routes, _cookies
from trishul.management_api.sessions import SESSION_COOKIE, Sessions
from trishul.notification_system.contracts.routing import AccountRoutingPolicy

from .modules import MODULES
from .registry_routes import REGISTRY, RegistryRoutes

PREFIX = "/workspace/modules"


class ModuleRoutes(RegistryRoutes):
    def _handle(self, request: Request) -> Response:
        if request.path != PREFIX and not request.path.startswith(PREFIX + "/"):
            return super()._handle(request)
        token = _cookies(request.headers.get("cookie", "")).get(SESSION_COOKIE, "")
        csrf = request.headers.get("x-trishul-csrf", "") if request.method == "POST" else None
        principal = self._session(token, csrf=csrf).principal
        Dispatcher.authorize(principal, REGISTRY, "registry:read")

        def allows(slug: str, scope: str, account: str = "") -> bool:
            return principal.permits(account=account, module=slug, purpose="", scope=scope)

        if request.path == PREFIX and request.method == "GET":
            return Response(
                200,
                {
                    "modules": [
                        {"id": slug, "title": module.title, "scope": module.scope}
                        for slug, module in MODULES.items()
                        if allows(slug, "module:read")
                        or (
                            module.scope == "account"
                            and any(
                                grant.account
                                and grant.module == slug
                                and not grant.purpose
                                and "module:read" in grant.scopes
                                for grant in principal.grants
                            )
                        )
                    ]
                },
            )
        parts = request.path.removeprefix(PREFIX + "/").split("/")
        if len(parts) not in {2, 3} or parts[0] not in MODULES:
            raise Denied(404, "resource_not_found")
        slug, handle = parts[:2]
        module = MODULES[slug]
        account = None
        if module.scope == "account":
            account = self.registry.owned(principal.identifier, handle)
        elif handle != "system":
            raise Denied(404, "resource_not_found")
        key = account.key if account else ""
        if not (allows(slug, "module:read", key) or allows(slug, "module:read")):
            raise Denied(404, "resource_not_found")
        may_preview = module.preview is not None and (
            allows(slug, "module:preview", key) or allows(slug, "module:preview")
        )
        if parts[2:] == ["preview"] and request.method == "POST" and may_preview:
            assert module.preview is not None
            try:
                result = module.preview.model_validate_json(json.dumps(request.body))
                if slug == "notifications":
                    AccountRoutingPolicy(
                        schema_version=1,
                        account_id="fixture",
                        policy_id="preview",
                        **result.model_dump(),
                    )
            except ValidationError as error:
                return Response(
                    422,
                    {
                        "code": "invalid_preview",
                        "fields": [
                            str(issue["loc"][0])
                            for issue in error.errors(
                                include_input=False, include_context=False, include_url=False
                            )
                            if issue["loc"] and issue["loc"][0] in module.preview.model_fields
                        ],
                    },
                )
            return Response(
                200,
                {
                    "status": "preview_only",
                    "persisted": False,
                    "values": result.model_dump(mode="json", exclude={"schema_version"}),
                },
            )
        if parts[2:] == ["audit"] and request.method == "GET" and slug == "mam" and account:
            record = self._config.account_record(account.key)
            resource = (
                self._dispatcher.journal.resource_for(
                    account=account.key, kind="configuration", domain=record.config_id
                )
                if record
                else None
            )
            if resource is None:
                raise Denied(503, "capability_unavailable")
            return super()._handle(
                Request(
                    "GET",
                    f"/management/v1/configurations/{resource.handle}/audit",
                    request.headers,
                    {},
                )
            )
        if len(parts) != 2 or request.method != "GET":
            raise Denied(404, "resource_not_found")
        evidence = None
        summary: dict[str, object] = {}
        if account and slug == "mam":
            summary = {
                "Alias": account.alias,
                "Execution": "Disabled",
                "Currency": account.payload.currency,
            }
            record = self._config.account_record(account.key)
            if record:
                evidence = {
                    "desired": record.desired_version,
                    "applied": record.applied_version,
                    "state": record.state,
                    "hold": record.reconciliation_required,
                }
        return Response(
            200,
            {
                "title": module.title,
                "summary": summary,
                "observations": module.observations,
                "limitation": module.limitation,
                "evidence": evidence,
                "audit": slug == "mam" and evidence is not None,
                "schema": module.preview.model_json_schema()
                if module.preview and may_preview
                else None,
            },
        )


def module_route_factory(
    root: Path,
    sessions: Sessions,
    dispatcher: Dispatcher,
    configs: Configurations,
    credentials: Credentials,
    accounts: dict[str, str],
) -> Routes:
    return ModuleRoutes(root, sessions, dispatcher, configs, credentials, accounts)
