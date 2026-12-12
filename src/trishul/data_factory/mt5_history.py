"""Read-only history collection through a supplied, offline Phase 3 port."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Protocol

from ..contracts.identity import SessionIdentity
from ..contracts.types import utc_datetime
from .ticks import SymbolMapping, Tick, normalize_quotes

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class HistoryQuote:
    event_id: str
    sequence: int
    epoch_millis: int
    bid: Decimal
    ask: Decimal


@dataclass(frozen=True, slots=True)
class HistoryBinding:
    terminal_id: str
    session: SessionIdentity

    def __post_init__(self) -> None:
        if not self.terminal_id.strip():
            raise ValueError("An explicit terminal identity is required")


class HistoryReader(Protocol):
    def binding(self) -> HistoryBinding: ...

    def read_quotes(
        self,
        binding: HistoryBinding,
        source_symbol: str,
        start: datetime,
        end: datetime,
    ) -> Iterable[HistoryQuote]: ...


def collect_history(
    reader: HistoryReader,
    expected: HistoryBinding,
    mapping: SymbolMapping,
    start: datetime,
    end: datetime,
) -> tuple[Tick, ...]:
    start, end = utc_datetime(start), utc_datetime(end)
    if expected.session.account.environment != "offline" or mapping.source != "mt5":
        raise ValueError("Only the offline MT5 history port is authorized")
    if start >= end:
        raise ValueError("Expected a positive history range")
    if reader.binding() != expected:
        raise ValueError("MT5 history session affinity failed before read")
    quotes = tuple(reader.read_quotes(expected, mapping.symbol, start, end))
    if reader.binding() != expected:
        raise ValueError("MT5 history session affinity failed after read")

    ticks = []
    for quote in quotes:
        if type(quote.epoch_millis) is not int:
            raise ValueError("MT5 history needs an integer UTC epoch millisecond")
        at = EPOCH + timedelta(milliseconds=quote.epoch_millis)
        if not start <= at < end:
            raise ValueError("MT5 quote lies outside the requested half-open window")
        ticks.append(
            Tick(
                "mt5",
                mapping.instrument.symbol,
                mapping.symbol,
                quote.event_id,
                quote.sequence,
                at,
                at,
                "event_time_proxy",
                quote.bid,
                quote.ask,
            )
        )
    return normalize_quotes(ticks)
