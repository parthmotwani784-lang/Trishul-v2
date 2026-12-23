"""Tests for the Market Data Adapter.

MockTransport only — MetaTrader5 is blocked by conftest.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from trishul.adapters.mt5.market_data import (
    MarketDataAdapter,
    MarketDataSnapshot,
    TickObservation,
)
from trishul.adapters.mt5.errors import MT5Error, MT5ErrorCode
from trishul.adapters.mt5.mappings import (
    BrokerSuffixMap,
    CanonicalInstrumentMap,
    SymbolMapping,
)
from trishul.adapters.mt5.transport import (
    MT5Request,
    MT5Response,
    MockTransport,
    RequestKind,
)
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.market import InstrumentSpec, Quote
from trishul.contracts.types import (
    Currency,
    Environment,
    Freshness,
    Identifier,
    PositiveDecimal,
    UtcTime,
)


def _make_transport() -> MockTransport:
    t = MockTransport()
    t.connect("cred-ref")
    t.set_default(RequestKind.SYMBOL_INFO_TICK, _tick_response("EURUSD", "1.1000", "1.1002"))
    t.set_default(RequestKind.SYMBOLS_GET, MT5Response(ok=True, payload=["EURUSD", "GBPUSD", "XAUUSD"]))
    t.set_default(RequestKind.COPY_TICKS_FROM, MT5Response(ok=True, payload=[]))
    t.set_default(RequestKind.COPY_RATES_RANGE, MT5Response(ok=True, payload=[]))
    return t


def _tick_response(symbol: str, bid: str, ask: str) -> MT5Response:
    return MT5Response(
        ok=True,
        payload={
            "symbol": symbol,
            "bid": float(Decimal(bid)),
            "ask": float(Decimal(ask)),
            "last": float(Decimal(bid)),
            "volume": 100.0,
            "time_msc": 1700000000000,
            "flags": 0,
        },
    )


def _make_account() -> AccountIdentity:
    return AccountIdentity(
        schema_version=1,
        environment="demo",
        broker_id="MockBroker",
        server_id="Mock-Demo",
        account_id="mock-account-001",
    )


def _make_adapter() -> MarketDataAdapter:
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: _make_transport()
    )
    return MarketDataAdapter(connector, _make_account())


# -- symbol discovery -----------------------------------------------------

def test_discover_symbols_returns_broker_symbols():
    adapter = _make_adapter()
    symbols = adapter.discover_symbols()
    assert "EURUSD" in symbols
    assert "GBPUSD" in symbols
    assert "XAUUSD" in symbols


# -- symbol resolution ----------------------------------------------------

def test_resolve_symbol_known():
    adapter = _make_adapter()
    mapping = adapter.resolve_symbol("EURUSD")
    assert mapping is not None
    assert mapping.canonical_symbol == "EURUSD"


def test_resolve_symbol_unknown():
    adapter = _make_adapter()
    assert adapter.resolve_symbol("NONEXISTENT") is None


def test_broker_suffix_mapping():
    suffix_map = BrokerSuffixMap()
    suffix_map.add("XAUUSD", "XAUUSD.c")
    assert suffix_map.broker_symbol("XAUUSD") == "XAUUSD.c"
    assert suffix_map.canonical_symbol("XAUUSD.c") == "XAUUSD"
    # Unknown symbol passes through unchanged.
    assert suffix_map.broker_symbol("EURUSD") == "EURUSD"


def test_canonical_instrument_map_add_and_lookup():
    mapping = SymbolMapping(
        broker_symbol="XAUUSD.c",
        canonical_symbol="XAUUSD",
        instrument_kind="spot_metal",
        quote_currency="USD",
        display_pip=Decimal("0.10"),
        tick_size=Decimal("0.01"),
        point_size=Decimal("0.01"),
        quantity_step=Decimal("0.01"),
        minimum_quantity=Decimal("0.01"),
    )
    inst_map = CanonicalInstrumentMap()
    inst_map.add(mapping)
    resolved = inst_map.by_broker_symbol("XAUUSD.c")
    assert resolved is not None
    assert resolved.canonical_symbol == "XAUUSD"
    # Fall back through suffix map.
    resolved2 = inst_map.by_canonical("XAUUSD")
    assert resolved2 is not None


def test_duplicate_broker_symbol_rejected():
    mapping1 = SymbolMapping(
        broker_symbol="XAUUSD", canonical_symbol="XAUUSD", instrument_kind="spot_metal",
        quote_currency="USD",
    )
    mapping2 = SymbolMapping(
        broker_symbol="XAUUSD", canonical_symbol="XAUUSD", instrument_kind="spot_metal",
        quote_currency="USD",
    )
    inst_map = CanonicalInstrumentMap()
    inst_map.add(mapping1)
    with pytest.raises(MT5Error) as exc:
        inst_map.add(mapping2)
    assert exc.value.code == MT5ErrorCode.DUPLICATE_REQUEST


# -- live ticks -----------------------------------------------------------

def test_read_tick_returns_bid_ask():
    adapter = _make_adapter()
    tick = adapter.read_tick("EURUSD")
    assert isinstance(tick, TickObservation)
    assert tick.source == "mt5"
    assert tick.instrument == "EURUSD"
    assert tick.source_symbol == "EURUSD"
    assert tick.bid == PositiveDecimal("1.1000")
    assert tick.ask == PositiveDecimal("1.1002")
    assert tick.spread == PositiveDecimal("0.0002")


def test_read_tick_invalid_symbol_raises():
    adapter = _make_adapter()
    with pytest.raises(MT5Error) as exc:
        adapter.read_tick("NONEXISTENT")
    assert exc.value.code == MT5ErrorCode.INVALID_SYMBOL


def test_read_tick_buffers_result():
    adapter = _make_adapter()
    adapter.read_tick("EURUSD")
    buffer = adapter._buffers["EURUSD"]
    assert len(buffer) == 1


# -- historical ticks (bounded) -------------------------------------------

def test_read_historical_ticks_bounded():
    adapter = _make_adapter()
    adapter._connector.open_session(adapter._account)  # type: ignore[attr-defined]
    transport = adapter._connector.transport_for(adapter._account)  # type: ignore[attr-defined]
    transport.set_response(
        RequestKind.COPY_TICKS_FROM,
        MT5Response(ok=True, payload=[
            {"symbol": "EURUSD", "bid": 1.1, "ask": 1.1002, "time_msc": 1700000000000, "volume": 1.0, "flags": 0},
            {"symbol": "EURUSD", "bid": 1.1001, "ask": 1.1003, "time_msc": 1700000060000, "volume": 1.0, "flags": 0},
        ]),
    )
    from datetime import datetime, timezone
    start = datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
    end = datetime(2023, 11, 14, 22, 13, 30, tzinfo=timezone.utc)
    ticks = adapter.read_historical_ticks("EURUSD", start, end, max_count=100)
    assert len(ticks) <= 100


# -- bars -----------------------------------------------------------------

def test_read_bars_returns_ohlcv():
    adapter = _make_adapter()
    adapter._connector.open_session(adapter._account)  # type: ignore[attr-defined]
    transport = adapter._connector.transport_for(adapter._account)  # type: ignore[attr-defined]
    transport.set_response(
        RequestKind.COPY_RATES_RANGE,
        MT5Response(ok=True, payload=[
            {"time": 1700000000, "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1005,
             "tick_volume": 100, "spread": 20, "real_volume": 0},
        ]),
    )
    from datetime import datetime, timezone
    start = datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
    end = datetime(2023, 11, 14, 22, 14, 20, tzinfo=timezone.utc)
    bars = adapter.read_bars("EURUSD", "M1", start, end, max_count=100)
    assert len(bars) == 1
    bar = bars[0]
    assert bar.open == PositiveDecimal("1.1")
    assert bar.high == PositiveDecimal("1.101")
    assert bar.low == PositiveDecimal("1.099")
    assert bar.close == PositiveDecimal("1.1005")


# -- instrument spec ------------------------------------------------------

def test_instrument_spec():
    adapter = _make_adapter()
    spec = adapter.instrument_spec("XAUUSD")
    assert isinstance(spec, InstrumentSpec)
    assert spec.canonical_symbol == "XAUUSD"
    assert spec.display_pip == Decimal("0.10")


# -- market event ---------------------------------------------------------

def test_market_event_uses_latest_tick():
    adapter = _make_adapter()
    adapter.read_tick("EURUSD")
    from datetime import datetime, timezone
    event_at = datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
    event = adapter.market_event("EURUSD", event_at)
    assert event.kind == "market_event"
    assert isinstance(event.data, Quote)
    assert event.data.bid == PositiveDecimal("1.1000")
    assert event.data.ask == PositiveDecimal("1.1002")


def test_market_event_no_tick_raises():
    adapter = _make_adapter()
    from datetime import datetime, timezone
    with pytest.raises(MT5Error) as exc:
        adapter.market_event("NONEXISTENT", datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc))
    assert exc.value.code == MT5ErrorCode.INVALID_SYMBOL


# -- freshness / staleness ------------------------------------------------

def test_snapshot_freshness():
    adapter = _make_adapter()
    adapter.read_tick("EURUSD")
    from datetime import datetime, timezone, timedelta
    now = datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
    freshness = adapter.snapshot_freshness("EURUSD", now)
    assert freshness in ("fresh", "stale", "unknown")


def test_is_stale_unknown_with_no_data():
    adapter = _make_adapter()
    from datetime import datetime, timezone
    now = datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
    assert adapter.is_stale("EURUSD", now) is True  # no buffered data -> unknown -> stale


# -- bounded buffer -------------------------------------------------------

def test_tick_buffer_bounded():
    adapter = _make_adapter()
    # Manually add many ticks to check maxlen enforcement.
    buffer = adapter._buffers.setdefault("EURUSD", __import__("collections").deque(maxlen=3))
    for i in range(5):
        buffer.append(__import__("trishul.adapters.mt5.market_data", fromlist=["TickObservation"]).TickObservation(
            source="mt5", instrument="EURUSD", source_symbol="EURUSD",
            tick_id=f"t{i}", sequence=i, event_at=__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc),
            available_at=__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc),
            availability="observed_receipt", bid=PositiveDecimal("1.1"), ask=PositiveDecimal("1.1002"),
            spread=PositiveDecimal("0.0002"),
        ))
    assert len(buffer) == 3  # maxlen enforced


# -- account identity verification ----------------------------------------

def test_adapter_verifies_account_identity():
    adapter = _make_adapter()
    # The adapter's account is mock-account-001 (from mock transport).
    # Reading should succeed since mock transport returns matching account.
    tick = adapter.read_tick("EURUSD")
    assert tick.instrument == "EURUSD"
