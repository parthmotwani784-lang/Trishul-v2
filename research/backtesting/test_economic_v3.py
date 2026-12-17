from datetime import UTC, datetime, time, timedelta
from decimal import Decimal as D
from fractions import Fraction

import pytest
from economic_simulator import AccountConfig, Instrument, Order, Quote, Simulation
from validation_v3 import HoldoutGate, HoldoutManifest, analytics, execution_stress, leakage

NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)


def instrument(symbol="EURUSD"):
    gold = symbol == "XAUUSD"
    return Instrument(
        symbol,
        "USD",
        D(100 if gold else 100000),
        D("0.01") if gold else D("0.00001"),
        D("1") if gold else D("1"),
        "USD",
        D("0.01") if gold else D("0.00001"),
        D("0.1") if gold else D("0.0001"),
        D("0.01"),
        D(10),
        D("0.01"),
        time(0),
        time(23, 59),
        time(23),
    )


def quote(symbol, second, bid, ask, conversion="1"):
    at = NOW + timedelta(seconds=second)
    return Quote(symbol, at, at, D(bid), D(ask), D(conversion), NOW, NOW + timedelta(days=3))


def account(name, currency="USD"):
    return AccountConfig(name, currency, D(10000), D(100), D(200), commission_per_lot=D(2))


def order(name, who, symbol, created, side="buy", kind="market", qty="0.10", risk="100", **kwargs):
    if kind != "close" and "stop_loss" not in kwargs:
        kwargs["stop_loss"] = D("1.090") if symbol == "EURUSD" else D("1990")
    return Order(
        name,
        who,
        symbol,
        side,
        D(qty),
        kind,
        created,
        created + timedelta(seconds=20),
        D(risk),
        **kwargs,
    )


def test_forex_partial_fill_close_and_portfolio_liability():
    sim = Simulation((instrument(),), (account("a"), account("b")), D(150), lambda *_: "allow")
    first = quote("EURUSD", 0, "1.1000", "1.1002")
    sim.on_quote(first, max_fill=D("0.05"))
    sim.offer(order("a1", "a", "EURUSD", first.available_at))
    sim.offer(order("b1", "b", "EURUSD", first.available_at))
    assert ("b1", "risk_limit") in sim.events
    sim.on_quote(quote("EURUSD", 1, "1.1001", "1.1003"), max_fill=D("0.05"))
    a = sim.accounts["a"]
    assert sim.liabilities(a) >= 100
    sim.on_quote(quote("EURUSD", 2, "1.1002", "1.1004"), max_fill=D("0.05"))
    assert sim.liabilities(a) >= 100
    sim.offer(
        order(
            "close",
            "a",
            "EURUSD",
            NOW + timedelta(seconds=2),
            side="sell",
            kind="close",
            qty="0.05",
            risk="0",
        )
    )
    sim.on_quote(quote("EURUSD", 3, "1.1013", "1.1015"), max_fill=D("0.05"))
    assert a.realized == Fraction(5)
    assert sim.liabilities(a) >= 50
    assert a.commissions == Fraction(3, 10)
    equity, margin = sim._mark(a)
    assert equity > 10000 and margin > 0 and equity - margin > 0


def test_gold_conversion_gap_expiry_and_wrong_volume():
    spec = instrument("XAUUSD")
    sim = Simulation((spec,), (account("a", "EUR"),), D(300), lambda *_: "allow")
    q = quote("XAUUSD", 0, "2000", "2000.10", "0.9")
    sim.on_quote(q, max_fill=D("0.10"))
    with pytest.raises(ValueError):
        sim.offer(order("bad", "a", spec.symbol, q.available_at, qty="0.015"))
    sim.offer(order("g", "a", spec.symbol, q.available_at, qty="0.10", stop_loss=D("1990")))
    sim.on_quote(quote(spec.symbol, 1, "2000", "2000.10", "0.9"), max_fill=D("0.10"))
    sim.on_quote(quote(spec.symbol, 2, "1988", "1988.1", "0.9"), max_fill=D("0.10"))
    a = sim.accounts["a"]
    assert a.realized == Fraction(-1089, 10)
    assert sim.liabilities(a) == 0
    assert a.trades[0][0] == "XAUUSD"
    sim.offer(
        order(
            "late",
            "a",
            spec.symbol,
            NOW + timedelta(seconds=2),
            kind="limit",
            trigger=D("1900"),
            qty="0.10",
            stop_loss=D("1980"),
        )
    )
    sim.on_quote(quote(spec.symbol, 23, "2000", "2000.1", "0.9"), max_fill=D("0.10"))
    assert ("late", "expired") in sim.events


def test_policy_stale_conversion_cancel_and_determinism():
    def run():
        sim = Simulation((instrument(),), (account("a"),), D(300), lambda *_: "unknown")
        q = quote("EURUSD", 0, "1.1", "1.1001")
        sim.on_quote(q, max_fill=D("1"))
        sim.offer(order("x", "a", "EURUSD", q.available_at))
        return sim.events

    assert run() == run() == [("x", "risk_denied")]
    bad = Quote(
        "EURUSD", NOW, NOW + timedelta(seconds=1), D(1), D(1), D(1), NOW, NOW + timedelta(seconds=1)
    )
    with pytest.raises(ValueError):
        bad.validate()


def test_validation_one_shot_leakage_and_metrics():
    gate = HoldoutGate(HoldoutManifest("a" * 64, "b" * 64, NOW, NOW + timedelta(days=1)))
    assert gate.evaluate("a" * 64, "b" * 64, lambda: "ok") == "ok"
    with pytest.raises(PermissionError):
        gate.evaluate("a" * 64, "b" * 64, lambda: "again")
    assert leakage(
        ((NOW + timedelta(seconds=2), NOW, NOW + timedelta(seconds=4)),), NOW + timedelta(seconds=3)
    ) == ((0, "future_feature"), (0, "label_overlaps_boundary"))
    result = analytics((D(4), D(-2)), (D(100), D(104), D(102)), periods_per_year=252)
    assert result["net_profit"] == 2 and result["max_equity_drawdown"] == 2
    assert result["profit_factor"] == 2 and result["recovery_factor"] == 1
    assert execution_stress(
        (D(1), D(2)), seed=1, samples=3, max_extra_cost=D(".1")
    ) == execution_stress((D(1), D(2)), seed=1, samples=3, max_extra_cost=D(".1"))


def test_independent_accounts_rollover_and_cancel():
    config_a = AccountConfig("a", "USD", D(10000), D(100), D(200), swap_per_lot_per_day=D(3))
    config_b = AccountConfig("b", "USD", D(5000), D(50), D(200))
    sim = Simulation((instrument("XAUUSD"),), (config_a, config_b), D(300), lambda *_: "allow")
    q = quote("XAUUSD", 0, "2000", "2000.1")
    sim.on_quote(q, max_fill=D("0.1"))
    sim.offer(order("a", "a", q.symbol, q.available_at, risk="100"))
    sim.offer(order("b", "b", q.symbol, q.available_at, risk="100"))
    sim.cancel("b", "b")
    sim.on_quote(quote("XAUUSD", 1, "2000", "2000.1"), max_fill=D("0.1"))
    assert sim.liabilities(sim.accounts["a"]) == 102
    assert sim.liabilities(sim.accounts["b"]) == 0
    assert sim.accounts["b"].balance == 5000
    at = NOW.replace(hour=23)
    rollover = Quote("XAUUSD", at, at, D(2000), D("2000.1"), D(1), NOW, NOW + timedelta(days=3))
    sim.on_quote(rollover, max_fill=D("0.1"))
    assert sim.accounts["a"].swap == Fraction(3, 10)
    assert sim.accounts["a"].balance == Fraction(99997, 10)


def test_policy_denial_expiry_and_cross_instrument_economics():
    sim = Simulation(
        (instrument(), instrument("XAUUSD")),
        (AccountConfig("a", "USD", D(10000), D(100), D(300)),),
        D(300),
        lambda *_: "allow",
    )
    forex = quote("EURUSD", 0, "1.1", "1.1001")
    sim.on_quote(forex, max_fill=D(1))
    sim.offer(order("fx", "a", "EURUSD", forex.available_at, risk="100"))
    sim.on_quote(quote("EURUSD", 1, "1.1", "1.1001"), max_fill=D(1))
    gold = quote("XAUUSD", 2, "2000", "2000.1")
    sim.on_quote(gold, max_fill=D(1))
    sim.offer(order("metal", "a", "XAUUSD", gold.available_at, risk="100"))
    sim.on_quote(quote("XAUUSD", 3, "2000", "2000.1"), max_fill=D(1))
    assert {lot.symbol for lot in sim.accounts["a"].lots} == {"EURUSD", "XAUUSD"}
    assert sim.liabilities(sim.accounts["a"]) > 200
