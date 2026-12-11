"""Instrument evidence and market observations without adapter or sizing behavior."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .identity import AccountIdentity
from .types import (
    Contract,
    Currency,
    Environment,
    ExactDecimal,
    Freshness,
    Identifier,
    PositiveDecimal,
    UtcTime,
    classify_window,
)


class InstrumentSpec(Contract):
    instrument_id: Identifier
    canonical_symbol: Identifier
    valuation_account: AccountIdentity | None
    observed_at: UtcTime
    expires_at: UtcTime
    quote_currency: Currency | None
    tick_size: PositiveDecimal | None
    point_size: PositiveDecimal | None
    tick_value: PositiveDecimal | None
    tick_value_currency: Currency | None
    quantity_step: PositiveDecimal | None
    minimum_quantity: PositiveDecimal | None
    display_pip: PositiveDecimal | None

    @model_validator(mode="after")
    def coherent_specification(self) -> Self:
        if self.expires_at <= self.observed_at:
            raise ValueError("Instrument expiry must be after its observation time")
        if (self.tick_value is None) != (self.tick_value_currency is None):
            raise ValueError("Tick value and its currency must be provided together")
        if self.canonical_symbol == "XAUUSD" and self.display_pip != Decimal("0.10"):
            raise ValueError("XAUUSD display pip is 0.10 and is independent of broker tick size")
        return self

    def freshness_at(self, at: datetime) -> Freshness:
        freshness = classify_window(self.observed_at, self.expires_at, at)
        required = (
            self.valuation_account,
            self.quote_currency,
            self.tick_size,
            self.point_size,
            self.tick_value,
            self.tick_value_currency,
            self.quantity_step,
            self.minimum_quantity,
        )
        return "unknown" if None in required else freshness


class Quote(Contract):
    kind: Literal["quote"]
    bid: ExactDecimal
    ask: ExactDecimal

    @model_validator(mode="after")
    def ordered_quote(self) -> Self:
        if self.bid > self.ask:
            raise ValueError("Quote bid cannot exceed ask")
        return self


class MarketTrade(Contract):
    kind: Literal["trade"]
    price: ExactDecimal
    quantity: PositiveDecimal


class ClosedBar(Contract):
    kind: Literal["bar"]
    opens_at: UtcTime
    open: ExactDecimal
    high: ExactDecimal
    low: ExactDecimal
    close: ExactDecimal

    @model_validator(mode="after")
    def bounded_prices(self) -> Self:
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("Bar open and close must be within low and high")
        return self


MarketData = Annotated[Quote | MarketTrade | ClosedBar, Field(discriminator="kind")]


class MarketEvent(Contract):
    kind: Literal["market_event"]
    market_event_id: Identifier
    environment: Environment
    instrument_id: Identifier
    event_at: UtcTime
    received_at: UtcTime
    data: MarketData

    @model_validator(mode="after")
    def causal_timestamp(self) -> Self:
        if self.received_at < self.event_at:
            raise ValueError("Receipt must not precede the market event")
        if isinstance(self.data, ClosedBar) and self.data.opens_at >= self.event_at:
            raise ValueError("Bar opening time must precede its closing event")
        return self
