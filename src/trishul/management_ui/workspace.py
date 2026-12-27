"""Server-owned scopes and catalog for the offline onboarding fixture."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from typing import Literal

from pydantic import ValidationError

from trishul.contracts.config_management import AccountConfigPayload
from trishul.contracts.credential import CredentialPurpose
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.policy_integration import CompatibilityResult
from trishul.contracts.ruleswatcher import Impact
from trishul.management_api.contracts import AccountInput, CredentialInput, DraftInput
from trishul.management_api.principals import Principal
from trishul.management_api.routes import Request, Response

API = "/management/v1"
CONTEXT = "/workspace/context"


@dataclass(frozen=True, slots=True)
class AccountFixture:
    key: str
    identity: AccountIdentity
    platform: Literal["fixture-terminal", "fixture-api"]
    account_type: Literal["evaluation", "investor", "personal"]
    login_id: str | None
    currency: str
    purposes: tuple[CredentialPurpose, ...]

    def __post_init__(self) -> None:
        if self.identity.environment != "demo":
            raise ValueError("fixture identity must use the offline API demo namespace")
        if self.account_type == "investor" and self.purposes != ("investor_password",):
            raise ValueError("investor fixture must use only investor credentials")

    def view(self, handle: str, principal: Principal) -> dict[str, object]:
        allowed = [
            purpose
            for purpose in self.purposes
            if principal.permits(
                account=self.key, module="shiva", purpose=purpose, scope="credential:write"
            )
        ]
        compatibility = CompatibilityResult(
            schema_version=1,
            outcome="unknown",
            reason="strategy_not_assigned",
            selected_profile=None,
            quantity=None,
            stressed_drawdown=None,
            current_headroom=Decimal(0),
            per_order_stop_risk=None,
            expires_at=None,
            authorizes_dispatch=False,
        )
        preview = Impact(
            schema_version=1,
            account_scope=sha256(self.identity.model_dump_json().encode()).hexdigest(),
            mode="manual",
            retain_manual_limits=True,
            hold_recommended=True,
        )
        return {
            "handle": handle,
            "configuration": {
                "type": "account",
                "account_number": self.identity.account_id,
                "login_id": self.login_id,
                "broker": self.identity.broker_id,
                "server": self.identity.server_id,
                "platform": self.platform,
                "environment": self.identity.environment,
                "account_type": self.account_type,
                "currency": self.currency,
                "investor_read_only": self.account_type == "investor",
                "execution_enabled": False,
            },
            "catalog": {
                "platforms": ["fixture-terminal", "fixture-api"],
                "bound_platform": self.platform,
                "purposes": allowed,
                "requires_login": self.login_id is not None,
            },
            "compatibility": {"status": compatibility.outcome, "reason": compatibility.reason},
            "rules": {"mode": preview.mode, "retain_manual_limits": preview.retain_manual_limits},
        }


class Workspace:
    """Guard only the fixture binding, delegating authentication and commands to DM-3."""

    def __init__(
        self,
        dispatch: Callable[[Request], Response],
        fixture: AccountFixture,
        handle: str,
        principals: Mapping[str, Principal],
    ) -> None:
        self._dispatch = dispatch
        self._fixture = fixture
        self._handle = handle
        self._principals = principals
        self._account = f"{API}/accounts/{handle}"

    def handle(self, request: Request) -> Response:
        if request.path != CONTEXT and not (
            request.method == "POST" and request.path.startswith(f"{API}/accounts/")
        ):
            return self._dispatch(request)
        session = self._dispatch(Request("GET", f"{API}/session", request.headers, {}))
        if session.status != 200 or session.body is None:
            return session
        principal = self._principals.get(str(session.body["principal"]))
        if principal is None or not principal.permits(
            account=self._fixture.key, module="shiva", purpose="", scope="config:create"
        ):
            return Response(404, {"code": "resource_not_found"})
        view = self._fixture.view(self._handle, principal)
        if request.path == CONTEXT:
            return Response(200, view) if request.method == "GET" else Response(405)
        try:
            if request.path == f"{self._account}/configurations":
                draft = DraftInput.model_validate(request.body)
                if draft.module != "shiva" or not isinstance(draft.payload, AccountInput):
                    return Response(422, {"code": "invalid_input"})
                submitted = draft.payload.model_dump(exclude={"alias"})
                if submitted != view["configuration"]:
                    return Response(409, {"code": "fixture_identity_mismatch"})
                AccountConfigPayload.model_validate(draft.payload.model_dump())
            elif request.path == f"{self._account}/credentials":
                credential = CredentialInput.model_validate(request.body)
                if credential.purpose not in self._fixture.purposes:
                    return Response(404, {"code": "resource_not_found"})
            else:
                return Response(404, {"code": "resource_not_found"})
        except ValidationError:
            return Response(422, {"code": "invalid_input"})
        return self._dispatch(request)
