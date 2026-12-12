"""Exact quote records, source symbol mappings, and quality checks."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Literal

from ..contracts.types import utc_datetime

Source = Literal["dukascopy", "histdata", "mt5", "synthetic"]
SizeBasis = Literal["provider_quote_size", "unavailable"]
Availability = Literal["observed_receipt", "event_time_proxy"]
PriceBasis = Literal["bid", "ask"]


@dataclass(frozen=True, slots=True)
class Instrument:
    symbol: str
    kind: Literal["fx", "spot_metal", "index_cfd"]
    quote_currency: str
    display_pip: Decimal | None = None


@dataclass(frozen=True, slots=True)
class SymbolMapping:
    source: Source
    symbol: str
    instrument: Instrument
    encoded_price_digits: int | None
    tick_size: Decimal | None = None
    point_size: Decimal | None = None
    costs_reference: str | None = None

    def __post_init__(self) -> None:
        if not self.symbol or self.source not in {"dukascopy", "histdata", "mt5", "synthetic"}:
            raise ValueError("Explicit source symbol required")
        digits = self.encoded_price_digits
        if digits is not None and (type(digits) is not int or not 0 <= digits <= 18):
            raise ValueError("Invalid source price scale")
        for step in (self.tick_size, self.point_size):
            if step is not None and (
                not isinstance(step, Decimal) or not step.is_finite() or step <= 0
            ):
                raise ValueError("Tick and point sizes require finite positive decimals")
        if self.costs_reference is not None and not self.costs_reference.strip():
            raise ValueError("A known cost source requires a reference")


GOLD = Instrument("XAUUSD", "spot_metal", "USD", Decimal("0.10"))
EURUSD = Instrument("EURUSD", "fx", "USD")
GBPUSD = Instrument("GBPUSD", "fx", "USD")
USDJPY = Instrument("USDJPY", "fx", "JPY")
PRIORITY = (GOLD.symbol, EURUSD.symbol, GBPUSD.symbol, USDJPY.symbol)
DUKASCOPY = (
    SymbolMapping("dukascopy", GOLD.symbol, GOLD, None),
    SymbolMapping("dukascopy", EURUSD.symbol, EURUSD, 5),
    SymbolMapping("dukascopy", GBPUSD.symbol, GBPUSD, 5),
    SymbolMapping("dukascopy", USDJPY.symbol, USDJPY, 3),
)


def resolve_symbol(mappings: Iterable[SymbolMapping], source: Source, symbol: str) -> SymbolMapping:
    matches = [entry for entry in mappings if (entry.source, entry.symbol) == (source, symbol)]
    if len(matches) != 1:
        raise ValueError("Source symbol needs exactly one explicit mapping")
    return matches[0]


def price_increment(value: int, digits: int) -> Decimal:
    if type(value) is not int or type(digits) is not int or not 0 <= digits <= 18:
        raise ValueError("Price encoding requires an integer and a verified scale in 0..18")
    parts = Decimal(value).as_tuple()
    return Decimal((parts.sign, parts.digits, -digits))


def exact_difference(left: Decimal, right: Decimal) -> Decimal:
    # Arrow prices have at most 38 significant digits and a fixed scale.
    with localcontext() as context:
        context.prec = 80
        return left - right


@dataclass(frozen=True, slots=True)
class Tick:
    source: Source
    instrument: str
    source_symbol: str
    tick_id: str
    sequence: int
    event_at: datetime
    available_at: datetime
    availability: Availability
    bid: Decimal
    ask: Decimal
    bid_size: Decimal | None = None
    ask_size: Decimal | None = None
    size_basis: SizeBasis = "unavailable"

    def __post_init__(self) -> None:
        event = utc_datetime(self.event_at)
        available = utc_datetime(self.available_at)
        if self.source not in {"dukascopy", "histdata", "mt5", "synthetic"}:
            raise ValueError("Unknown quote source")
        if self.availability not in {"observed_receipt", "event_time_proxy"}:
            raise ValueError("Unknown availability basis")
        if self.size_basis not in {"provider_quote_size", "unavailable"}:
            raise ValueError("Unknown quote size semantics")
        if available < event or (self.availability == "event_time_proxy" and available != event):
            raise ValueError("Invalid quote availability")
        if not all((self.instrument, self.source_symbol, self.tick_id)):
            raise ValueError("Quote lineage is required")
        if type(self.sequence) is not int or not 0 <= self.sequence < 2**63:
            raise ValueError("Invalid quote sequence")
        for price in (self.bid, self.ask):
            if not isinstance(price, Decimal) or not price.is_finite():
                raise ValueError("Prices must be finite Decimal values")
            # Match the local Parquet DECIMAL(38,18) representation without rounding.
            exponent = price.as_tuple().exponent
            if not isinstance(exponent, int) or exponent < -18 or price.adjusted() >= 20:
                raise ValueError("Price is outside the exact Parquet decimal range")
        if self.bid > self.ask:
            raise ValueError("Crossed quote")
        for size in (self.bid_size, self.ask_size):
            if size is not None and (
                not isinstance(size, Decimal) or not size.is_finite() or size < 0
            ):
                raise ValueError("Invalid provider quote size")
        if self.size_basis == "unavailable" and (
            self.bid_size is not None or self.ask_size is not None
        ):
            raise ValueError("Provider quote size needs explicit semantics")
        object.__setattr__(self, "event_at", event)
        object.__setattr__(self, "available_at", available)

    def price(self, basis: PriceBasis) -> Decimal:
        if basis == "bid":
            return self.bid
        if basis == "ask":
            return self.ask
        raise ValueError("Explicit bid or ask basis required")

    @property
    def spread(self) -> Decimal:
        return exact_difference(self.ask, self.bid)


def tick_order(tick: Tick) -> tuple[datetime, int, str]:
    return tick.event_at, tick.sequence, tick.tick_id


def normalize_quotes(ticks: Iterable[Tick]) -> tuple[Tick, ...]:
    """Collapse exact identity replays, preserving distinct quotes at one timestamp."""
    unique: dict[tuple[Source, str, str, str], Tick] = {}
    for tick in ticks:
        key = (tick.source, tick.instrument, tick.source_symbol, tick.tick_id)
        previous = unique.get(key)
        if previous is not None and previous != tick:
            raise ValueError("Conflicting quote identity")
        unique[key] = tick
    return tuple(sorted(unique.values(), key=tick_order))
