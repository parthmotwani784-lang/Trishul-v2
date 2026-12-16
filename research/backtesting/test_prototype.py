from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from prototype import Cancel, Config, Order, chronological_split, metrics, simulate

from trishul.contracts.market import ClosedBar, MarketEvent, Quote

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def event(index, bid, ask=None, bar=False):
    value = D(bid)
    data = (
        ClosedBar(
            schema_version=1,
            kind="bar",
            opens_at=NOW,
            open=value,
            high=value,
            low=value,
            close=value,
        )
        if bar
        else Quote(schema_version=1, kind="quote", bid=value, ask=D(ask or bid))
    )
    return MarketEvent(
        schema_version=1,
        kind="market_event",
        market_event_id=f"e{index}",
        environment="offline",
        instrument_id="XAUUSD",
        event_at=NOW + timedelta(seconds=index),
        received_at=NOW + timedelta(seconds=index),
        data=data,
    )


def test_partial_spread_slippage_fee_latency_and_stop():
    events = [
        event(1, "100", "101"),
        event(2, "100", "101"),
        event(3, "99", "100"),
        event(4, "95", "96"),
        event(5, "95", "96"),
    ]

    def strategy(e):
        return [Order("entry", "buy", D("2"), stop=D("98"))] if e.market_event_id == "e1" else []

    result = simulate(
        events,
        strategy,
        Config(
            D("1000"),
            latency=timedelta(seconds=1),
            slippage=D("0.5"),
            commission_per_unit=D("1"),
            max_fill=D("1"),
        ),
    )
    assert [row[3] for row in result.fills] == [D("1"), D("1"), D("1"), D("1")]
    assert result.position == 0
    assert result.cash == D("983.0")
    assert metrics(result)["net_profit"] == D("-17.0")
    assert result.costs == D("6.0")


def test_limits_rejections_bars_and_determinism():
    events = [event(1, "100"), event(2, "102"), event(3, "99", bar=True)]

    def strategy(e):
        return (
            [Order("limit", "buy", D(1), kind="limit", limit=D(100)), Order("no", "buy", D(1))]
            if e.market_event_id == "e1"
            else []
        )

    config = Config(D(1000), reject_ids=frozenset({"no"}))
    one = simulate(events, strategy, config)
    assert one == simulate(events, strategy, config)
    assert one.fills[0][0] == events[2].received_at
    assert one.events == [(events[0].received_at, "no", "rejected")]
    with pytest.raises(ValueError):
        simulate(list(reversed(events)), strategy, config)


def test_split_embargo_uses_receipt_time():
    events = [event(i, "100") for i in range(1, 5)]
    train, holdout = chronological_split(
        events, NOW + timedelta(seconds=2), NOW + timedelta(seconds=4)
    )
    assert train == events[:1]
    assert holdout == events[3:]
    with pytest.raises(ValueError):
        chronological_split(events, NOW, NOW)


def test_explicit_mock_risk_adapter_denies_without_fill():
    events = [event(1, "100"), event(2, "101")]

    def strategy(e):
        return [Order("blocked", "buy", D(1))] if e.market_event_id == "e1" else []

    result = simulate(events, strategy, Config(D(1000)), risk_adapter=lambda e, o: False)
    assert result.fills == []
    assert result.events == [(events[0].received_at, "blocked", "risk_denied")]


def test_stop_gap_and_pending_cancellation():
    events = [event(1, "100", "101"), event(2, "102", "103"), event(3, "110", "111")]

    def strategy(e):
        if e.market_event_id == "e1":
            return [
                Order("stop", "buy", D(1), kind="stop", limit=D(105)),
                Order("limit", "buy", D(1), kind="limit", limit=D(90)),
            ]
        if e.market_event_id == "e2":
            return [Cancel("limit")]
        return []

    result = simulate(events, strategy, Config(D(1000)))
    assert result.fills[0][1:5] == ("stop", "buy", D(1), D(111))
    assert result.events == [(events[1].received_at, "limit", "canceled")]
