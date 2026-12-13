"""Deterministic in-memory protective adapter. No transport or dispatch credentials."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from threading import Lock

from ..contracts.guardian import GuardianProtectiveIntent, GuardianReceipt, ProtectiveKind
from ..contracts.identity import SessionIdentity
from ..contracts.policy_integration import PositionSide
from ..contracts.rule_evidence import record_digest


@dataclass(frozen=True, slots=True)
class FixtureTarget:
    session: SessionIdentity
    target_id: str
    action: ProtectiveKind
    side: PositionSide
    quantity: Decimal


class FakeProtectiveAdapter:
    def __init__(
        self,
        targets: tuple[FixtureTarget, ...],
        *,
        maximum_reduction: Decimal | None = None,
        lose_ack: bool = False,
    ) -> None:
        self._targets = {(record_digest(x.session), x.target_id): x for x in targets}
        if len(self._targets) != len(targets) or any(x.quantity <= 0 for x in targets):
            raise ValueError("Expected distinct positive fixture targets")
        if maximum_reduction is not None and maximum_reduction <= 0:
            raise ValueError("Expected a positive partial-fill bound")
        self._maximum_reduction = maximum_reduction
        self._lose_ack = lose_ack
        self._receipts: dict[str, GuardianReceipt] = {}
        self._gate = Lock()

    def lookup(self, intent: str) -> GuardianReceipt | None:
        """Retrieve known fake evidence without taking another action."""
        with self._gate:
            return self._receipts.get(intent)

    def apply(self, intent: GuardianProtectiveIntent, at: datetime) -> GuardianReceipt:
        action = intent.request
        digest = record_digest(intent)
        unknown = GuardianReceipt(
            schema_version=1,
            intent=digest,
            session=action.session,
            target_id=action.target_id,
            outcome="unknown",
            reduced_by=Decimal(0),
            canceled=False,
            at=at,
        )
        with self._gate:
            prior = self._receipts.get(digest)
            if prior is not None:
                return unknown if self._lose_ack else prior
            key = record_digest(action.session), action.target_id
            target = self._targets.get(key)
            if (
                target is None
                or target.session.account.environment != "offline"
                or not intent.authorized_at <= at < intent.expires_at
                or (target.action, target.side, target.quantity)
                != (action.action, action.side, intent.opening_quantity)
                or action.reduce_by > target.quantity
            ):
                return unknown
            if action.action == "cancel":
                del self._targets[key]
                actual = unknown.model_copy(update={"outcome": "applied", "canceled": True})
            else:
                amount = min(action.reduce_by, self._maximum_reduction or action.reduce_by)
                left = target.quantity - amount
                if left:
                    self._targets[key] = replace(target, quantity=left)
                else:
                    del self._targets[key]
                actual = unknown.model_copy(
                    update={
                        "outcome": "applied" if amount == action.reduce_by else "partial",
                        "reduced_by": amount,
                    }
                )
            self._receipts[digest] = actual
            return unknown if self._lose_ack else actual
