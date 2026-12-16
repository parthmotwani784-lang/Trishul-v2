"""Contract records for reservations, order intent and observed execution."""

from typing import Literal, Self

from pydantic import model_validator

from .identity import AccountIdentity, SessionIdentity, StrategyIdentity
from .types import (
    Contract,
    Currency,
    Digest,
    ExactDecimal,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    Side,
    UtcTime,
)


class RiskReservation(Contract):
    kind: Literal["risk_reservation"]
    reservation_id: Identifier
    decision_id: Identifier
    session: SessionIdentity
    portfolio_id: Identifier
    portfolio_revision: Identifier
    account_revision: Identifier
    currency: Currency
    reserved_amount: PositiveDecimal
    created_at: UtcTime
    expires_at: UtcTime

    @model_validator(mode="after")
    def ordered_times(self) -> Self:
        if self.expires_at <= self.created_at:
            raise ValueError("Reservation expiry must follow creation")
        return self


class OrderIntent(Contract):
    kind: Literal["order_intent"]
    intent_id: Identifier
    session: SessionIdentity
    strategy: StrategyIdentity
    rule_digest: Digest
    signal_id: Identifier
    instrument_id: Identifier
    side: Side
    quantity: PositiveDecimal
    order_type: Literal["market", "limit"]
    limit_price: ExactDecimal | None
    purpose: Literal["new_risk", "protective"]
    risk_decision_id: Identifier | None
    reservation_id: Identifier | None
    protective_authorization_id: Identifier | None
    created_at: UtcTime
    expires_at: UtcTime

    @property
    def idempotency_key(self) -> tuple[AccountIdentity, str]:
        return self.session.account, self.intent_id

    @model_validator(mode="after")
    def coherent_intent(self) -> Self:
        if self.expires_at <= self.created_at:
            raise ValueError("Order intent expiry must follow creation")
        if (self.order_type == "limit") != (self.limit_price is not None):
            raise ValueError("Limit price is required exactly for limit orders")
        if self.purpose == "new_risk":
            if (
                self.reservation_id is None
                or self.risk_decision_id is None
                or self.protective_authorization_id is not None
            ):
                raise ValueError("New risk requires decision and reservation identities only")
        elif (
            self.protective_authorization_id is None
            or self.reservation_id is not None
            or self.risk_decision_id is not None
        ):
            raise ValueError("Protective intent requires its separate authorization identity only")
        return self


class ExecutionReport(Contract):
    kind: Literal["execution_report"]
    report_id: Identifier
    intent_id: Identifier
    session: SessionIdentity
    instrument_id: Identifier
    side: Side
    broker_order_id: Identifier | None
    broker_event_id: Identifier | None
    status: Literal["accepted", "partial_fill", "filled", "canceled", "rejected", "unknown"]
    requested_quantity: PositiveDecimal
    fill_quantity: PositiveDecimal | None
    fill_price: ExactDecimal | None
    cumulative_quantity: NonnegativeDecimal | None
    event_at: UtcTime | None
    received_at: UtcTime

    @model_validator(mode="after")
    def coherent_execution(self) -> Self:
        if self.event_at is not None and self.event_at > self.received_at:
            raise ValueError("Execution receipt must not precede its event")
        if (
            self.cumulative_quantity is not None
            and self.cumulative_quantity > self.requested_quantity
        ):
            raise ValueError("Cumulative filled quantity cannot exceed requested quantity")
        if self.status in {"partial_fill", "filled"}:
            if (
                self.fill_quantity is None
                or self.fill_price is None
                or self.cumulative_quantity is None
                or self.broker_event_id is None
                or self.event_at is None
            ):
                raise ValueError("Fill requires identity, event time, price and quantities")
            if self.fill_quantity > self.cumulative_quantity:
                raise ValueError("Fill increment cannot exceed the cumulative fill")
            if (self.status == "filled") != (self.cumulative_quantity == self.requested_quantity):
                raise ValueError("Fill status conflicts with requested and cumulative quantity")
        elif self.fill_quantity is not None or self.fill_price is not None:
            raise ValueError("A non-fill report cannot carry a fill increment")
        if self.status == "unknown" and self.cumulative_quantity is not None:
            raise ValueError("Unknown acknowledgement cannot confirm a cumulative fill")
        return self

    @property
    def broker_event_key(self) -> tuple[AccountIdentity, str] | None:
        if self.broker_event_id is None:
            return None
        return self.session.account, self.broker_event_id

    def validate_for(self, intent: OrderIntent) -> None:
        """Validate a report from the originating fenced session."""
        expected = (
            intent.intent_id,
            intent.session,
            intent.instrument_id,
            intent.side,
            intent.quantity,
        )
        actual = (
            self.intent_id,
            self.session,
            self.instrument_id,
            self.side,
            self.requested_quantity,
        )
        if actual != expected:
            raise ValueError("Execution report does not match the intent and fenced account")


class TerminalExposureReview(Contract):
    """F1: Reviewed final exposure after terminal execution evidence."""
    kind: Literal["terminal_exposure_review"]
    review_id: Identifier
    account: AccountIdentity
    portfolio_id: Identifier
    portfolio_revision: Identifier
    account_revision: Identifier
    session: SessionIdentity
    strategy: StrategyIdentity
    signal_id: Identifier
    original_intent_id: Identifier
    original_broker_order_id: Identifier | None
    terminal_broker_order_id: Identifier | None
    terminal_broker_event_id: Identifier | None
    terminal_cumulative_quantity: NonnegativeDecimal
    terminal_fill_price: ExactDecimal | None
    terminal_event_at: UtcTime
    reviewed_at: UtcTime
    reviewed_by: str
    liability_delta: ExactDecimal
    exposure_before: ExactDecimal
    exposure_after: ExactDecimal

    @model_validator(mode="after")
    def coherent_review(self) -> Self:
        if self.reviewed_at < self.terminal_event_at:
            raise ValueError("Review time must not precede terminal event")
        if self.terminal_cumulative_quantity > 0 and self.terminal_fill_price is None:
            raise ValueError("Terminal fill requires a price")
        if self.terminal_fill_price is not None and self.terminal_cumulative_quantity == 0:
            raise ValueError("Terminal fill price requires a cumulative quantity")
        return self


class BrokerOrderReplacement(Contract):
    """F2: Broker order replacement for ownership tracking."""
    kind: Literal["broker_order_replacement"]
    replacement_id: Identifier
    account: AccountIdentity
    original_broker_order_id: Identifier
    replacement_broker_order_id: Identifier
    original_broker_event_id: Identifier | None
    replacement_reason: Literal["retry", "modify", "cancel_replace", "unknown"]
    session: SessionIdentity
    strategy: StrategyIdentity
    signal_id: Identifier
    created_at: UtcTime
    approved_at: UtcTime | None
    approved_by: str | None

    @model_validator(mode="after")
    def coherent_replacement(self) -> Self:
        if self.approved_at is not None and self.approved_at < self.created_at:
            raise ValueError("Approval time must not precede creation")
        return self
