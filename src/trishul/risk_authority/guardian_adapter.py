"""Deterministic in-memory protective adapter. No transport or dispatch credentials."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from threading import Lock

from ..contracts.guardian import GuardianProtectiveIntent, GuardianReceipt, ProtectiveKind
from ..contracts.identity import SessionIdentity
from ..contracts.policy_integration import PositionSide
from ..contracts.rule_evidence import record_digest
from ..contracts.types import (
    Contract,
    Currency,
    Digest,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
    canonical_bytes,
)


class FixtureCloseFill(Contract):
    """Synthetic adapter execution evidence; not a Guardian reconciliation."""

    guardian_intent: Digest
    session: SessionIdentity
    target_id: Identifier
    execution_id: Identifier
    quantity: PositiveDecimal
    remaining_quantity: NonnegativeDecimal
    price: PositiveDecimal
    commission: NonnegativeDecimal
    currency: Currency
    event_at: UtcTime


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
        execution_price: Decimal | None = None,
        commission: Decimal = Decimal(0),
        currency: str = "USD",
    ) -> None:
        self._targets = {(record_digest(x.session), x.target_id): x for x in targets}
        if len(self._targets) != len(targets) or any(x.quantity <= 0 for x in targets):
            raise ValueError("Expected distinct positive fixture targets")
        if maximum_reduction is not None and maximum_reduction <= 0:
            raise ValueError("Expected a positive partial-fill bound")
        self._maximum_reduction = maximum_reduction
        self._lose_ack = lose_ack
        if execution_price is not None and (
            not execution_price.is_finite() or execution_price <= 0
        ):
            raise ValueError("Expected a positive synthetic execution price")
        if not commission.is_finite() or commission < 0:
            raise ValueError("Expected a nonnegative synthetic commission")
        self._execution_price = execution_price
        self._commission = commission
        if (
            len(currency) != 3
            or not currency.isascii()
            or not currency.isalpha()
            or not currency.isupper()
        ):
            raise ValueError("Expected a three-letter synthetic currency")
        self._currency = currency
        self._fills: dict[str, FixtureCloseFill] = {}
        self._receipts: dict[str, GuardianReceipt] = {}
        self._gate = Lock()

    def lookup(self, intent: str) -> GuardianReceipt | None:
        """Retrieve known fake evidence without taking another action."""
        with self._gate:
            return self._receipts.get(intent)

    def lookup_fill(self, intent: str) -> FixtureCloseFill | None:
        with self._gate:
            return self._fills.get(intent)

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
            if action.action == "reduce" and self._execution_price is not None:
                execution_id = "fixture-close-" + sha256(canonical_bytes(intent)).hexdigest()
                self._fills[digest] = FixtureCloseFill(
                    schema_version=1,
                    guardian_intent=digest,
                    session=action.session,
                    target_id=action.target_id,
                    execution_id=execution_id,
                    quantity=actual.reduced_by,
                    remaining_quantity=intent.opening_quantity - actual.reduced_by,
                    price=self._execution_price,
                    commission=self._commission,
                    currency=self._currency,
                    event_at=at,
                )
            return unknown if self._lose_ack else actual
