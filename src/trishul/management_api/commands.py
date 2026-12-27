"""Authorization and durable admission around fixed shared-service commands."""

from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock
from uuid import UUID

from .errors import Denied
from .principals import Principal
from .receipts import Journal, Receipt, RequestIdentity, Resource


@dataclass(frozen=True, slots=True)
class Target:
    account: str
    module: str
    purpose: str
    handle: str
    lane: str


@dataclass(frozen=True, slots=True)
class Outcome:
    view: dict[str, object]
    resource: Resource | None = None
    uncertain: bool = False
    resolved_application: tuple[str, str] | None = None


class Dispatcher:
    """The composition root owns this dispatcher and every disposable domain writer."""

    def __init__(self, journal: Journal, writable: Callable[[], bool]) -> None:
        self.journal = journal
        self._writable = writable
        # A single bounded writer serializes preconditions through effect completion.
        self._writer = RLock()

    @staticmethod
    def authorize(principal: Principal, target: Target, scope: str) -> None:
        if not principal.permits(
            account=target.account,
            module=target.module,
            purpose=target.purpose,
            scope=scope,
        ):
            raise Denied(404, "resource_not_found")

    def recover_credential(
        self,
        identifier: str,
        authenticate: Callable[[], Principal],
        lookup: Callable[[str, str, str, str, str], Outcome | None],
    ) -> Receipt:
        with self._writer:
            principal = authenticate()
            row = self.journal.credential_hold(identifier, principal.identifier)
            if row is None:
                raise Denied(404, "resource_not_found")
            account, module, purpose, scope, receipt, kind = row
            target = Target(account, module, purpose, "", "")
            for required in ("operations:read", "credential:recover", scope):
                self.authorize(principal, target, required)
            if receipt.phase != "unknown":
                return receipt
            if not self._writable():
                raise Denied(503, "writer_unavailable")
            outcome = lookup(identifier, account, module, purpose, kind)
            if authenticate() != principal:
                raise Denied(401, "authentication_required")
            if outcome is None or outcome.uncertain:
                return receipt
            return self.journal.complete_credential(
                receipt, principal.identifier, outcome.view, outcome.resource
            )

    def submit(
        self,
        *,
        authenticate: Callable[[], Principal],
        target: Target,
        kind: str,
        scope: str,
        key: str,
        precondition: str | None,
        canonical_input: object,
        current_etag: Callable[[], str] | None,
        invoke: Callable[[str], Outcome],
    ) -> Receipt:
        try:
            parsed = UUID(key)
        except ValueError:
            raise Denied(400, "invalid_request_key") from None
        if parsed.version != 4 or str(parsed) != key:
            raise Denied(400, "invalid_request_key")
        principal = authenticate()
        self.authorize(principal, target, scope)
        identity = RequestIdentity(
            principal.identifier,
            target.account,
            kind,
            key,
            target.handle,
            precondition,
        )
        tag = self.journal.tag(identity, canonical_input)
        with self._writer:
            refreshed = authenticate()
            if refreshed != principal:
                raise Denied(401, "authentication_required")
            self.authorize(refreshed, target, scope)
            replay = self.journal.replay(identity, tag)
            if replay is not None:
                return replay
            if not self._writable():
                raise Denied(503, "writer_unavailable")
            if current_etag is not None:
                if precondition is None:
                    raise Denied(428, "precondition_required")
                if current_etag() != precondition:
                    raise Denied(412, "stale_resource")
            receipt, claimed = self.journal.claim(
                identity,
                tag,
                target.lane,
                module=target.module,
                purpose=target.purpose,
                scope=scope,
            )
            if not claimed:
                return receipt
            try:
                refreshed = authenticate()
                if refreshed != principal:
                    raise Denied(401, "authentication_required")
                self.authorize(refreshed, target, scope)
            except Denied as error:
                self.journal.record(receipt, {"code": error.code})
                raise
            try:
                outcome = invoke(receipt.identifier)
            except Exception:
                # A raised exception does not establish whether the shared call took effect.
                return self.journal.record(receipt, {"code": "effect_unknown"}, uncertain=True)
            return self.journal.record(
                receipt,
                outcome.view,
                uncertain=outcome.uncertain,
                resource=outcome.resource,
                resolved_application=outcome.resolved_application,
            )
