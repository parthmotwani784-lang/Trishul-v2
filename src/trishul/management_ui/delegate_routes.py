"""Explicit opt-in HTTPS routes for the synthetic RulesWatcher source delegate."""

import re
import sqlite3
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from trishul.configuration.module_store import ModuleConflict
from trishul.configuration.ruleswatcher_delegate import RulesWatcherModules
from trishul.contracts.module_configuration import Version
from trishul.contracts.types import Digest
from trishul.management_api.commands import Dispatcher
from trishul.management_api.contracts import DTO
from trishul.management_api.domain import Configurations, Credentials
from trishul.management_api.errors import Denied
from trishul.management_api.routes import Request, Response, Routes, _cookies
from trishul.management_api.sessions import SESSION_COOKIE, Sessions

from .module_routes import ModuleRoutes
from .registry_routes import REGISTRY

MODULE_PATH = "/workspace/modules/ruleswatcher/system"
SOURCE_PATH = MODULE_PATH + "/source"
_VERSION_PATH = re.compile(r"/versions/([1-9][0-9]{0,18})")
_COMMANDS = {
    "/proposals": "source:propose",
    "/reviews": "source:review",
    "/applications": "source:apply",
    "/recovery": "source:recover",
}


class Proposal(DTO):
    expected_desired: Annotated[int, Field(ge=0, le=2**63 - 1)]
    fresh_seconds: Annotated[int, Field(gt=0, le=604800)]


class Selection(DTO):
    version: Version
    digest: Digest


class Review(Selection):
    decision: Literal["approve", "reject"]


class Recovery(Selection):
    operation: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class DelegateRoutes(ModuleRoutes):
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

        def epoch(actor: str, scope: str) -> int | None:
            principal = sessions.current_principal(actor)
            if principal is None or not principal.permits(
                account="", module="shiva", purpose="", scope="registry:read"
            ):
                return None
            return (
                principal.epoch
                if principal.permits(account="", module="ruleswatcher", purpose="", scope=scope)
                else None
            )

        self._sources = RulesWatcherModules(root, epoch)

    def _handle(self, request: Request) -> Response:
        if request.path != SOURCE_PATH and not request.path.startswith(SOURCE_PATH + "/"):
            response = super()._handle(request)
            if request.method == "GET" and request.path == MODULE_PATH and response.status == 200:
                try:
                    source = self._source_request(Request("GET", SOURCE_PATH, request.headers, {}))
                except Denied, ValueError, sqlite3.Error, OSError:
                    return response
                assert response.body is not None
                return Response(200, {**response.body, "source_registration": source.body})
            return response
        try:
            return self._source_request(request)
        except ModuleConflict as error:
            raise Denied(409, "source_conflict") from error
        except sqlite3.Error as error:
            raise Denied(503, "source_evidence_unavailable") from error

    def _source_request(self, request: Request) -> Response:
        token = _cookies(request.headers.get("cookie", "")).get(SESSION_COOKIE, "")
        mutation = request.method == "POST"
        csrf = request.headers.get("x-trishul-csrf", "") if mutation else None
        path = request.path.removeprefix(SOURCE_PATH)
        principal = self._session(token, csrf=csrf, recent=mutation).principal
        Dispatcher.authorize(principal, REGISTRY, "registry:read")

        def require(scope: str) -> None:
            if not principal.permits(account="", module="ruleswatcher", purpose="", scope=scope):
                raise Denied(403, "scope_required")

        actor = principal.identifier
        if request.method == "GET":
            require("source:read")
            match = _VERSION_PATH.fullmatch(path)
            if not path:
                return Response(200, self._sources.projection(actor))
            if match and (version := int(match[1])) <= 2**63 - 1:
                return Response(200, self._sources.projection(actor, version))
        if not mutation or path not in _COMMANDS:
            raise Denied(404, "resource_not_found")
        require(_COMMANDS[path])
        if path == "/proposals":
            proposal = Proposal.model_validate(request.body)
            version_record = self._sources.propose(
                actor, proposal.expected_desired, proposal.fresh_seconds
            )
            return Response(
                201, {"version": version_record.version, "digest": version_record.digest}
            )
        if path == "/reviews":
            review = Review.model_validate(request.body)
            outcome = self._sources.approve(actor, review.version, review.digest, review.decision)
            return Response(200, {"version": outcome.version, "decision": outcome.decision})
        if path == "/applications":
            selection = Selection.model_validate(request.body)
            result = self._sources.apply(actor, selection.version, selection.digest)
        else:
            selection_recovery = Recovery.model_validate(request.body)
            result = self._sources.recover(
                actor,
                selection_recovery.version,
                selection_recovery.digest,
                selection_recovery.operation,
            )
        return Response(200 if result["status"] == "applied" else 202, result)


def delegate_route_factory(
    root: Path,
    sessions: Sessions,
    dispatcher: Dispatcher,
    configs: Configurations,
    credentials: Credentials,
    accounts: dict[str, str],
) -> Routes:
    return DelegateRoutes(root, sessions, dispatcher, configs, credentials, accounts)
