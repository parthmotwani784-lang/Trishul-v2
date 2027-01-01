"""MT5 adapter translation shim for SHIVA Phase 1.

``MT5BrokerShim`` adapts a contract-compatible broker adapter surface
(``MT5AdapterLike``) to ``BrokerPort``. It performs only translation and
validation: it never opens a connection, never imports the production MT5
transport, and never makes a broker call of its own.

Phase 1 restriction: the shim is bound only to offline substitutes. The
production MT5 adapter lives on the frozen ``feature/mt5-adapter-family``
branch (commit abb5834) and is not present in this baseline.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from ...contracts.execution import ExecutionReport, OrderIntent
from ...contracts.types import ExactDecimal, PositiveDecimal, utc_datetime
from ..ports.broker import (
    BrokerResult,
    BrokerPort,
    CancelParams,
    CloseParams,
    ModifyParams,
    OperationKind,
    SubmitParams,
    require_offline,
)


@runtime_checkable
class MT5AdapterLike(Protocol):
    """Surface SHIVA assumes of a broker adapter, without importing it.

    Each method returns the broker's truthful observation or ``None`` when the
    acknowledgement was lost / the outcome is ambiguous. None of these methods
    performs a blind retry.
    """

    def submit(self, intent: OrderIntent, at: datetime) -> ExecutionReport | None: ...
    def modify(
        self,
        intent: OrderIntent,
        ticket: str,
        at: datetime,
        *,
        price: ExactDecimal | None,
        quantity: PositiveDecimal | None,
    ) -> ExecutionReport | None: ...
    def cancel(self, intent: OrderIntent, ticket: str, at: datetime) -> ExecutionReport | None: ...
    def close(
        self,
        intent: OrderIntent,
        position_id: str,
        at: datetime,
        *,
        quantity: PositiveDecimal | None,
    ) -> ExecutionReport | None: ...


class MT5BrokerShim(BrokerPort):
    """Thin SHIVA-side translation shim over an MT5-like adapter.

    Parameters are typed and validated at the port boundary. Every operation
    kind is dispatched through its own adapter method so an original entry
    authorization is never reused as unrestricted authority for a mutation.
    """

    def __init__(self, adapter: MT5AdapterLike, account_environment: str) -> None:
        self._adapter = adapter
        self._account_environment = account_environment

    def submit_order(self, *, params: SubmitParams) -> BrokerResult:
        require_offline(params.intent.session.account)
        report = self._adapter.submit(params.intent, params.at)
        return self._map("submit", params.intent, report, "lost_acknowledgement")

    def modify_order(self, *, intent: OrderIntent, params: ModifyParams) -> BrokerResult:
        require_offline(intent.session.account)
        report = self._adapter.modify(
            intent, params.ticket, params.at, price=params.price, quantity=params.quantity
        )
        return self._map("modify", intent, report, "lost_acknowledgement")

    def cancel_order(self, *, intent: OrderIntent, params: CancelParams) -> BrokerResult:
        require_offline(intent.session.account)
        report = self._adapter.cancel(intent, params.ticket, params.at)
        return self._map("cancel", intent, report, "lost_acknowledgement")

    def close_position(self, *, intent: OrderIntent, params: CloseParams) -> BrokerResult:
        require_offline(intent.session.account)
        report = self._adapter.close(
            intent, params.position_id, params.at, quantity=params.quantity
        )
        kind: OperationKind = "full_close" if params.quantity is None else "partial_close"
        return self._map(kind, intent, report, "lost_acknowledgement")

    @staticmethod
    def _map(
        kind: OperationKind,
        intent: OrderIntent,
        report: ExecutionReport | None,
        unknown_reason: str,
    ) -> BrokerResult:
        if report is None:
            return BrokerResult(kind=kind, status="unknown", report=None, reason=unknown_reason)
        try:
            report.validate_for(intent)
        except ValueError:
            return BrokerResult(
                kind=kind,
                status="denied",
                report=None,
                reason="scope_mismatch",
            )
        utc_datetime(report.received_at)
        return BrokerResult(
            kind=kind,
            status=report.status,
            report=report,
            reason="broker_observed",
        )
