"""Typed broker surface for SHIVA Phase 1 offline integration.

Defines ``BrokerResult`` and the ``BrokerPort`` protocol. All operations use
typed, validated parameters -- never unrestricted ``**changes`` dictionaries.
Each operation kind is separately scoped so an original entry authorization is
never reused as unrestricted authority for a subsequent broker mutation.

Phase 1 restriction: this port is only ever bound to offline substitutes.
The production MT5 transport is never imported here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol, runtime_checkable

from ...contracts.execution import ExecutionReport, OrderIntent
from ...contracts.identity import AccountIdentity
from ...contracts.types import ExactDecimal, NonnegativeDecimal, PositiveDecimal, utc_datetime

OperationKind = Literal[
    "submit",
    "modify",
    "cancel",
    "partial_close",
    "full_close",
    "protective",
]

BrokerStatus = frozenset(
    {"accepted", "rejected", "partial_fill", "filled", "canceled", "unknown"}
)


@dataclass(frozen=True, slots=True)
class BrokerResult:
    """Outcome of one broker port operation.

    ``status`` reflects the broker-verified outcome. Conventional broker
    values are ``accepted|rejected|partial_fill|filled|canceled|unknown``;
    shim-level outcomes (validation, scope mismatch) may use ``denied``.
    ``status == "unknown"`` means the submission reached an ambiguous state
    (lost acknowledgement, interrupted adapter) and is NOT permission to
    resubmit blindly. ``report`` is the broker-reported evidence, or ``None``
    when the outcome is unknown. ``reason`` is a machine-readable qualification.
    """

    kind: OperationKind
    status: str
    report: ExecutionReport | None
    reason: str


class SubmitParams:
    """Typed, validated parameters for an initial order submission."""

    __slots__ = ("intent", "at", "price")

    def __init__(
        self,
        *,
        intent: OrderIntent,
        at: datetime,
        price: ExactDecimal | None,
    ) -> None:
        self.intent = intent
        self.at = utc_datetime(at)
        if intent.order_type == "limit" and price is None:
            raise ValueError("Limit price is required for limit orders")
        if intent.order_type == "market" and price is not None:
            raise ValueError("Market orders must not carry a price")
        self.price = price


class ModifyParams:
    """Typed, validated parameters for an order modification."""

    __slots__ = ("ticket", "at", "price", "quantity")

    def __init__(
        self,
        *,
        ticket: str,
        at: datetime,
        price: ExactDecimal | None,
        quantity: PositiveDecimal | None,
    ) -> None:
        if not ticket:
            raise ValueError("ticket is required")
        self.ticket = ticket
        self.at = utc_datetime(at)
        self.price = price
        self.quantity = quantity


class CancelParams:
    """Typed, validated parameters for an order cancellation."""

    __slots__ = ("ticket", "at")

    def __init__(self, *, ticket: str, at: datetime) -> None:
        if not ticket:
            raise ValueError("ticket is required")
        self.ticket = ticket
        self.at = utc_datetime(at)


class CloseParams:
    """Typed, validated parameters for a position close.

    ``quantity is None`` means a full close; a positive value means a partial
    close of exactly that quantity.
    """

    __slots__ = ("position_id", "at", "quantity")

    def __init__(
        self,
        *,
        position_id: str,
        at: datetime,
        quantity: PositiveDecimal | None,
    ) -> None:
        if not position_id:
            raise ValueError("position_id is required")
        self.position_id = position_id
        self.at = utc_datetime(at)
        self.quantity = quantity


@runtime_checkable
class BrokerPort(Protocol):
    """SHIVA-side typed broker port.

    Implementations translate these calls into broker-specific submissions.
    The protocol is intentionally narrow: one method per operation kind, each
    bound to typed params. No method returns a boolean "success" -- the broker
    report is the only admissible evidence.
    """

    def submit_order(self, *, params: SubmitParams) -> BrokerResult: ...
    def modify_order(self, *, intent: OrderIntent, params: ModifyParams) -> BrokerResult: ...
    def cancel_order(self, *, intent: OrderIntent, params: CancelParams) -> BrokerResult: ...
    def close_position(
        self, *, intent: OrderIntent, params: CloseParams
    ) -> BrokerResult: ...


def require_offline(account: AccountIdentity) -> None:
    """Reject any dispatch attempt against a non-offline account in Phase 1."""
    if account.environment != "offline":
        raise ValueError("Phase 1 broker port is offline-only")
