"""Market Data Adapter — supplies broker market information to BRAHMA.

Produces V2 contract instances (``Quote``, ``ClosedBar``, ``InstrumentSpec``,
``MarketEvent``) from MT5 terminal data. Reuses Data Factory normalization
logic (``Tick``, ``normalize_quotes`` from ``src/trishul/data_factory/ticks.py``)
without creating a competing Data Factory.

All reads go through the shared :class:`MT5Connector`, which provides
account-affine transport. Strict account identity is verified on every read.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final

from ...contracts.identity import AccountIdentity
from ...contracts.market import (
    ClosedBar,
    InstrumentSpec,
    MarketEvent,
    MarketData,
    Quote,
)
from ...contracts.types import (
    Currency,
    Freshness,
    Identifier,
    PositiveDecimal,
    UtcTime,
    classify_window,
    utc_datetime,
)
from .connector import MT5Connector, SessionHandle
from .errors import MT5Error, MT5ErrorCode, ok, vendor_error
from .mappings import (
    CanonicalInstrumentMap,
    SymbolMapping,
    instrument_spec_from_mapping,
)
from .transport import RequestKind, MT5Response

try:  # pragma: no cover - data_factory reuse is optional at import time
    from trishul.data_factory.ticks import Tick as DFTick, normalize_quotes as df_normalize_quotes
except Exception:  # pragma: no cover - data_factory may not be importable in all contexts
    DFTick = None  # type: ignore[assignment]
    df_normalize_quotes = None  # type: ignore[assignment]


@dataclass(frozen=True, slots=True)
class TickObservation:
    """Normalized tick observation produced by the adapter."""

    source: str
    instrument: str
    source_symbol: str
    tick_id: str
    sequence: int
    event_at: UtcTime
    available_at: UtcTime
    availability: str
    bid: PositiveDecimal
    ask: PositiveDecimal
    spread: PositiveDecimal


@dataclass(frozen=True, slots=True)
class MarketDataSnapshot:
    """A bounded market data snapshot for one instrument."""

    symbol: str
    ticks: tuple[TickObservation, ...]
    latest_tick: TickObservation | None
    spec: InstrumentSpec | None
    freshness: Freshness


class MarketDataAdapter:
    """Market data adapter for BRAHMA.

    Parameters
    ----------
    connector:
        Shared :class:`MT5Connector` providing account-affine transport.
    account:
        Account identity used for all reads; verified on every call.
    instrument_map:
        Canonical instrument mapping. Defaults to a small predefined set.
    tick_buffer_size:
        Maximum ticks retained per symbol in the bounded buffer.
    stale_seconds:
        Ticks older than this are considered stale.
    """

    def __init__(
        self,
        connector: MT5Connector,
        account: AccountIdentity,
        *,
        instrument_map: CanonicalInstrumentMap | None = None,
        tick_buffer_size: int = 10_000,
        stale_seconds: float = 60.0,
    ) -> None:
        if account.environment != "demo":
            raise vendor_error(MT5ErrorCode.REAL_ACCOUNT_REJECTED, "market data adapter is demo-only")
        self._connector = connector
        self._account = account
        self._instrument_map = instrument_map or CanonicalInstrumentMap(
            mappings=tuple(__import__("trishul.adapters.mt5.mappings", fromlist=["PREDEFINED"]).PREDEFINED)
        )
        self._tick_buffer_size = tick_buffer_size
        self._stale_seconds = stale_seconds
        self._buffers: dict[str, deque[TickObservation]] = {}
        self._session: SessionHandle | None = None

    # -- session -----------------------------------------------------------

    def _ensure_session(self) -> SessionHandle:
        if self._session is None or not self._session.connected:
            self._session = self._connector.route(self._account)
        return self._session

    # -- symbol discovery --------------------------------------------------

    def discover_symbols(self) -> tuple[str, ...]:
        """Return all broker symbols known to the terminal."""
        session = self._ensure_session()
        self._verify_account(session.account)
        transport = self._connector.transport_for(self._account)
        if transport is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no transport for session")
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=RequestKind.SYMBOLS_GET, account_id=self._account.account_id, payload={}
        ))
        if not response.ok:
            raise vendor_error(
                MT5ErrorCode.CONNECTION_FAILED,
                response.error.message if response.error else "symbol discovery failed",
                vendor_code=response.error.vendor_code if response.error else None,
            )
        symbols = tuple(str(s) for s in (response.payload or []))
        return symbols

    def resolve_symbol(self, broker_symbol: str) -> SymbolMapping | None:
        """Resolve a broker symbol to its canonical mapping."""
        return self._instrument_map.by_broker_symbol(broker_symbol)

    # -- live ticks --------------------------------------------------------

    def read_tick(self, broker_symbol: str) -> TickObservation:
        """Read one live bid/ask tick for a broker symbol.

        Raises :class:`MT5Error` on connection failure, invalid symbol, or
        account mismatch.
        """
        session = self._ensure_session()
        self._verify_account(session.account)
        mapping = self._instrument_map.by_broker_symbol(broker_symbol)
        if mapping is None:
            raise vendor_error(MT5ErrorCode.INVALID_SYMBOL, f"unknown broker symbol {broker_symbol}")
        transport = self._connector.transport_for(self._account)
        if transport is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no transport for session")
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=RequestKind.SYMBOL_INFO_TICK,
            account_id=self._account.account_id,
            payload={"symbol": broker_symbol},
        ))
        if not response.ok or response.payload is None:
            raise vendor_error(
                MT5ErrorCode.CONNECTION_FAILED,
                response.error.message if response.error else f"tick read failed for {broker_symbol}",
                vendor_code=response.error.vendor_code if response.error else None,
            )
        payload = response.payload
        event_at = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
        tick = TickObservation(
            source="mt5",
            instrument=mapping.canonical_symbol,
            source_symbol=broker_symbol,
            tick_id=f"{broker_symbol}:{int(event_at.timestamp() * 1000)}",
            sequence=0,
            event_at=event_at,
            available_at=event_at,
            availability="observed_receipt",
            bid=PositiveDecimal(str(payload["bid"])),
            ask=PositiveDecimal(str(payload["ask"])),
            spread=PositiveDecimal(str(payload["ask"]) ) if False else PositiveDecimal(str(__import__("decimal").Decimal(str(payload["ask"])) - __import__("decimal").Decimal(str(payload["bid"])))),
        )
        self._buffer_tick(broker_symbol, tick)
        return tick

    # -- historical ticks / bars ------------------------------------------

    def read_historical_ticks(
        self,
        broker_symbol: str,
        start: UtcTime,
        end: UtcTime,
        *,
        max_count: int = 1000,
    ) -> tuple[TickObservation, ...]:
        """Read bounded historical ticks for a symbol within [start, end).

        Bounded by ``max_count`` to prevent unbounded historical downloads.
        """
        session = self._ensure_session()
        self._verify_account(session.account)
        transport = self._connector.transport_for(self._account)
        if transport is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no transport for session")
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=RequestKind.COPY_TICKS_FROM,
            account_id=self._account.account_id,
            payload={
                "symbol": broker_symbol,
                "date_from": start,
                "count": max_count,
                "flags": 0,
            },
        ))
        if not response.ok:
            raise vendor_error(
                MT5ErrorCode.CONNECTION_FAILED,
                response.error.message if response.error else "historical tick read failed",
                vendor_code=response.error.vendor_code if response.error else None,
            )
        ticks = tuple(self._normalize_tick_payload(broker_symbol, p) for p in (response.payload or []))
        filtered = tuple(t for t in ticks if start <= t.event_at < end)
        for t in filtered:
            self._buffer_tick(broker_symbol, t)
        return filtered

    def read_bars(
        self,
        broker_symbol: str,
        timeframe: str,
        start: UtcTime,
        end: UtcTime,
        *,
        max_count: int = 1000,
    ) -> tuple[ClosedBar, ...]:
        """Read bounded OHLCV bars for a symbol within [start, end)."""
        session = self._ensure_session()
        self._verify_account(session.account)
        transport = self._connector.transport_for(self._account)
        if transport is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no transport for session")
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=RequestKind.COPY_RATES_RANGE,
            account_id=self._account.account_id,
            payload={
                "symbol": broker_symbol,
                "timeframe": timeframe,
                "date_from": start,
                "date_to": end,
            },
        ))
        if not response.ok:
            raise vendor_error(
                MT5ErrorCode.CONNECTION_FAILED,
                response.error.message if response.error else "bar read failed",
                vendor_code=response.error.vendor_code if response.error else None,
            )
        bars = tuple(self._normalize_bar_payload(broker_symbol, p) for p in (response.payload or []))
        filtered = tuple(b for b in bars if start <= b.opens_at < end)
        return filtered

    # -- contract specifications ------------------------------------------

    def instrument_spec(self, broker_symbol: str) -> InstrumentSpec:
        """Return the instrument specification for a broker symbol."""
        mapping = self._instrument_map.by_broker_symbol(broker_symbol)
        if mapping is None:
            raise vendor_error(MT5ErrorCode.INVALID_SYMBOL, f"no mapping for {broker_symbol}")
        return instrument_spec_from_mapping(mapping, account=self._account)

    # -- market event envelope --------------------------------------------

    def market_event(self, broker_symbol: str, event_at: UtcTime) -> MarketEvent:
        """Build a :class:`MarketEvent` from the latest tick for a symbol."""
        ticks = self._buffers.get(broker_symbol)
        if not ticks:
            raise vendor_error(MT5ErrorCode.INVALID_SYMBOL, f"No buffered tick for {broker_symbol}")
        latest = ticks[-1]
        data: MarketData = Quote(
            schema_version=1,
            kind="quote",
            bid=latest.bid,
            ask=latest.ask,
        )
        return MarketEvent(
            schema_version=1,
            kind="market_event",
            market_event_id=Identifier(f"evt-{broker_symbol}-{int(event_at.timestamp() * 1000)}"),
            environment=self._account.environment,
            instrument_id=Identifier(latest.instrument),
            event_at=event_at,
            received_at=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc)),
            data=data,
        )

    # -- freshness / staleness --------------------------------------------

    def snapshot_freshness(self, broker_symbol: str, at: UtcTime) -> Freshness:
        """Return freshness of the latest buffered tick for a symbol."""
        ticks = self._buffers.get(broker_symbol)
        if not ticks:
            return "unknown"
        latest = ticks[-1]
        expires = latest.available_at + timedelta(seconds=self._stale_seconds)
        return classify_window(latest.event_at, expires, at)

    def is_stale(self, broker_symbol: str, at: UtcTime) -> bool:
        """Return True if the latest tick for a symbol is stale at ``at``."""
        return self.snapshot_freshness(broker_symbol, at) in ("stale", "unknown")

    # -- internal ----------------------------------------------------------

    def _verify_account(self, account: AccountIdentity) -> None:
        if account != self._account:
            raise vendor_error(MT5ErrorCode.ACCOUNT_MISMATCH, f"account {account.account_id} != expected {self._account.account_id}")

    def _buffer_tick(self, broker_symbol: str, tick: TickObservation) -> None:
        buf = self._buffers.setdefault(broker_symbol, deque(maxlen=self._tick_buffer_size))
        buf.append(tick)

    @staticmethod
    def _normalize_tick_payload(broker_symbol: str, payload: dict) -> TickObservation:
        from decimal import Decimal

        at = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.fromtimestamp(int(payload.get("time_msc", 0)) / 1000, __import__("datetime", fromlist=["timezone"]).timezone.utc))
        bid = Decimal(str(payload.get("bid", 0)))
        ask = Decimal(str(payload.get("ask", 0)))
        return TickObservation(
            source="mt5",
            instrument=broker_symbol,
            source_symbol=broker_symbol,
            tick_id=f"{broker_symbol}:{int(at.timestamp() * 1000)}",
            sequence=0,
            event_at=at,
            available_at=at,
            availability="observed_receipt",
            bid=PositiveDecimal(str(bid)),
            ask=PositiveDecimal(str(ask)),
            spread=PositiveDecimal(str(ask - bid)) if ask > bid else PositiveDecimal("0"),
        )

    @staticmethod
    def _normalize_bar_payload(broker_symbol: str, payload: dict) -> ClosedBar:
        at = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.fromtimestamp(int(payload.get("time", 0)), __import__("datetime", fromlist=["timezone"]).timezone.utc))
        return ClosedBar(
            schema_version=1,
            kind="bar",
            opens_at=at,
            open=PositiveDecimal(str(payload.get("open", 0))),
            high=PositiveDecimal(str(payload.get("high", 0))),
            low=PositiveDecimal(str(payload.get("low", 0))),
            close=PositiveDecimal(str(payload.get("close", 0))),
        )
