"""Focused synthetic regressions for V7 feedback, liability and causal components."""

from dataclasses import replace
from datetime import time, timedelta
from decimal import Decimal as D
from fractions import Fraction as F

import pytest
from economic_simulator import Simulation
from pipeline_v6 import screen_composed, simulate_composed
from strategy_v5 import Approval, digest
from strategy_v6 import (
    BarEvent,
    Component,
    ExecutionFeedback,
    Expr,
    Runtime,
    leaf,
)
from test_economic_v3 import account, instrument, order, quote
from test_v5 import bars
from test_v6 import event, strategy
from trade_analytics import lifecycle_summary


def prepared(accounts=("a",)):
    item = strategy()
    approval = Approval(item.identity, item.configuration_digest, "synthetic_review",
                        digest("synthetic evidence"), "active")
    rt = Runtime((item,), (approval,), accounts)
    rt.on_market(event(0), now=bars()[0].available_at)
    signals = rt.on_market(event(1), now=bars()[1].available_at)
    return item, rt, {signal.account: signal for signal in signals}


def report(rt, item, account_id, kind, *, signal=None, intent=None, cumulative=F(0),
           position=None, authorized=None, expiry=None, event_id=None, at=None):
    state = rt.states[item.identity, account_id]
    signal = signal or state.outstanding
    row = ExecutionFeedback(event_id or f"{account_id}:{state.feedback_sequence + 1}:{kind}",
                            state.feedback_sequence + 1, kind, account_id, item.identity,
                            signal.id if signal else None, intent, cumulative, position,
                            authorized, expiry)
    rt.on_feedback(row, at=at)
    return row


def submit(rt, item, signal, *, quantity=F(1, 10), intent="intent"):
    now = signal.available_at
    report(rt, item, signal.account, "signal_accepted", at=now)
    report(rt, item, signal.account, "order_authorized", intent=intent,
           authorized=quantity, expiry=signal.expires_at + timedelta(minutes=5), at=now)
    report(rt, item, signal.account, "order_submitted", intent=intent, at=now)


def test_protective_close_preserves_pending_and_quarantine_allows_terminal_feedback():
    item, rt, signals = prepared(("a", "b"))
    submit(rt, item, signals["a"], quantity=F(2, 25))
    report(rt, item, "a", "partial_fill", intent="intent", cumulative=F(1, 25),
           position=F(1, 25))
    report(rt, item, "a", "stop_loss_execution", position=F(0))
    state = rt.states[item.identity, "a"]
    assert state.quarantined and state.outstanding is not None
    assert state.authorized == F(2, 25) and state.pending == F(1, 25)
    assert state.actual == 0
    assert not rt.states[item.identity, "b"].quarantined
    assert rt.on_market(event(2), now=bars()[2].available_at) == ()
    with pytest.raises(ValueError):
        rt.reviewed_reconcile(item.identity, "a", position=F(0), review_id="review")
    report(rt, item, "a", "cancellation", intent="intent", cumulative=F(1, 25))
    assert state.pending == 0 and state.actual == 0 and state.quarantined
    rt.reviewed_reconcile(item.identity, "a", position=F(0), review_id="review")
    assert not state.quarantined


def test_signal_expiry_does_not_expire_submitted_order_or_release_liability():
    item, rt, signals = prepared()
    submit(rt, item, signals["a"], quantity=F(1, 20))
    state = rt.states[item.identity, "a"]
    with pytest.raises(ValueError):
        report(rt, item, "a", "signal_expired")
    assert state.quarantined and state.pending == F(1, 20)
    report(rt, item, "a", "order_expired", intent="intent", cumulative=F(0))
    assert state.pending == 0 and state.quarantined
    rt.reviewed_reconcile(item.identity, "a", position=F(0), review_id="review")
    item2, rt2, _ = prepared()
    report(rt2, item2, "a", "signal_expired")
    assert rt2.states[item2.identity, "a"].outstanding is None
    item3, rt3, signals3 = prepared()
    report(rt3, item3, "a", "signal_accepted", at=signals3["a"].available_at)
    with pytest.raises(ValueError):
        report(rt3, item3, "a", "signal_expired")
    assert rt3.states[item3.identity, "a"].quarantined


def test_account_specific_authorized_quantity_and_duplicate_submission():
    item, rt, signals = prepared()
    submit(rt, item, signals["a"], quantity=F(1, 20))
    state = rt.states[item.identity, "a"]
    assert state.authorized == state.pending == F(1, 20)
    with pytest.raises(ValueError):
        report(rt, item, "a", "order_submitted", intent="intent", at=signals["a"].available_at)
    assert state.quarantined and state.pending == F(1, 20)
    report(rt, item, "a", "complete_fill", intent="intent", cumulative=F(1, 20),
           position=F(1, 20))
    assert state.actual == F(1, 20) and state.pending == 0 and state.quarantined


def test_late_fill_and_contradictory_terminal_preserve_ambiguous_capacity():
    item, rt, signals = prepared()
    submit(rt, item, signals["a"], quantity=F(1, 20))
    report(rt, item, "a", "cancellation", intent="intent", cumulative=F(0))
    state = rt.states[item.identity, "a"]
    assert state.pending == 0
    with pytest.raises(ValueError):
        report(rt, item, "a", "partial_fill", intent="intent", cumulative=F(1, 100),
               position=F(1, 100))
    assert state.quarantined and state.pending >= F(1, 20)
    with pytest.raises(ValueError):
        report(rt, item, "a", "order_expired", intent="intent")
    assert state.pending >= F(1, 20)


def test_queue_overflow_blocks_scope_until_explicit_recovery_and_warmup():
    item = strategy()
    approval = Approval(item.identity, item.configuration_digest, "synthetic_review",
                        digest("evidence"), "active")
    rt = Runtime((item,), (approval,), ("a",), queue_capacity=1)
    rt.enqueue(event(0))
    with pytest.raises(OverflowError):
        rt.enqueue(event(1))
    assert ("XAUUSD", "M1") in rt.market_blocked
    with pytest.raises(ValueError):
        rt.on_market(event(1), now=bars()[1].available_at)
    rt.recover_feed("XAUUSD", "M1", next_sequence=1)
    assert rt.on_market(event(0), now=bars()[0].available_at) == ()
    assert rt.on_market(event(1), now=bars()[1].available_at)


def test_simulator_emits_explicit_fill_and_protection_events_with_atomic_rollback(monkeypatch):
    sim = Simulation((instrument(),), (account("a"),), D(500), lambda *_: "allow")
    first = quote("EURUSD", 0, "1.1000", "1.1002")
    sim.on_quote(first, max_fill=D("0.05"))
    sim.offer(order("entry", "a", "EURUSD", first.available_at, qty="0.10"))
    original = tuple(sim.lifecycle)
    original_mark = sim._mark

    def fault(account_state):
        if len(sim.lifecycle) > len(original):
            raise RuntimeError("fault after lifecycle emission")
        return original_mark(account_state)

    with monkeypatch.context() as context:
        context.setattr(sim, "_mark", fault)
        with pytest.raises(RuntimeError):
            sim.on_quote(quote("EURUSD", 1, "1.1000", "1.1002"), max_fill=D("0.05"))
    assert tuple(sim.lifecycle) == original
    sim.on_quote(quote("EURUSD", 1, "1.1000", "1.1002"), max_fill=D("0.05"))
    sim.on_quote(quote("EURUSD", 2, "1.1000", "1.1002"), max_fill=D("0.05"))
    assert [row.kind for row in sim.lifecycle if row.order_id == "entry"][-2:] == [
        "partial_fill", "complete_fill"]
    sim.on_quote(quote("EURUSD", 3, "1.0890", "1.0892"), max_fill=D("0.1"))
    assert any(row.kind == "stop_loss_execution" for row in sim.lifecycle)


def test_partial_exit_fragments_group_into_one_complete_trade_and_marked_equity():
    sim = Simulation((instrument(),), (account("a"),), D(500), lambda *_: "allow")
    q = quote("EURUSD", 0, "1.1000", "1.1002")
    sim.on_quote(q, max_fill=D("0.05"))
    sim.offer(order("entry", "a", "EURUSD", q.available_at, qty="0.10"))
    sim.on_quote(quote("EURUSD", 1, "1.1000", "1.1002"), max_fill=D("0.05"))
    sim.on_quote(quote("EURUSD", 2, "1.1000", "1.1002"), max_fill=D("0.05"))
    sim.offer(order("exit", "a", "EURUSD", quote("EURUSD", 2, "1.1000", "1.1002").available_at,
                    side="sell", kind="close", qty="0.10", risk="0"))
    sim.on_quote(quote("EURUSD", 3, "1.1010", "1.1012"), max_fill=D("0.05"))
    partial = lifecycle_summary(sim.accounts["a"])
    assert len(sim.accounts["a"].close_records) == 1
    assert partial["complete_trade_count"] == 0 and len(partial["partial_lifecycles"]) == 1
    sim.on_quote(quote("EURUSD", 4, "1.1010", "1.1012"), max_fill=D("0.05"))
    complete = lifecycle_summary(sim.accounts["a"])
    assert len(sim.accounts["a"].close_records) == 2
    assert complete["complete_trade_count"] == 1
    assert complete["complete_trades"][0]["fragments"] == 2
    assert complete["open_lifecycles"] == 0 and sim.liabilities(sim.accounts["a"]) == 0
    assert complete["equity"] == complete["balance"]


def test_screening_reports_complete_trades_marked_drawdown_and_open_liability():
    first = strategy()
    second = replace(first, name="opposite", buy_when=leaf("below"),
                     sell_when=leaf("above"), exit_buy_when=leaf("above"),
                     exit_sell_when=leaf("below"))
    rows = screen_composed((first, second), bars(), instrument("XAUUSD"), account("a"),
                           spread=D("0.1"), max_fill=D("0.05"), portfolio_limit=D(1000))
    assert all("complete_trades" in row and "marked_equity" in row and
               "max_equity_drawdown" in row and "open_liability" in row for row in rows)
    assert all(row["complete_trades"] <= row["fragments"] for row in rows)
    assert any(row["open_liability"] > 0 for row in rows)


def test_explicit_bridge_uses_account_specific_authorized_volume():
    item = strategy()
    sim, rt, signals = simulate_composed(
        item, bars(), instrument("XAUUSD"), (account("a"), account("b")),
        spread=D("0.1"), max_fill=D("0.05"), portfolio_limit=D(1000),
        authorized_quantities={"a": F(1, 20), "b": F(1, 10)},
    )
    assert signals and all(row.symbol == "XAUUSD" for row in sim.lifecycle)
    accepted = {row.account: row for row in sim.lifecycle if row.kind == "order_accepted"}
    assert accepted["a"].account == "a" and accepted["b"].account == "b"
    assert all(abs(rt.states[item.identity, name].actual) <= cap for name, cap in
               (("a", F(1, 20)), ("b", F(1, 10))))
    assert any(row.kind == "partial_fill" for row in sim.lifecycle if row.account == "b")


def test_causal_trend_momentum_volatility_session_and_higher_timeframe():
    from research_factory import Bar

    base = strategy("v7-components")
    added = (
        Component("range", "volatility", "range_below", threshold=D("0.5")),
        Component("return", "momentum", "return_above", threshold=D("0.0001")),
        Component("session", "session", "utc_session", session_start=time(12),
                  session_end=time(13)),
        Component("trend", "trend", "mean_rising"),
    )
    components = tuple(sorted((*base.components, *added), key=lambda c: c.key))
    buy = leaf("above")
    for key in ("range", "return", "session", "trend"):
        buy = Expr("and", (buy, leaf(key)))
    item = replace(base, components=components, buy_when=buy)
    approval = Approval(item.identity, item.configuration_digest, "review",
                        digest("fixture"), "active")
    rt = Runtime((item,), (approval,), ("a",))
    assert rt.on_market(event(0), now=bars()[0].available_at) == ()
    assert rt.on_market(event(1), now=bars()[1].available_at) == ()
    assert rt.on_market(event(2), now=bars()[2].available_at)[0].action == "buy"
    higher = Component("higher", "indicator", "higher_mean_above", source_timeframe="M5")
    multi = replace(base, name="multi", components=tuple(sorted((*base.components, higher),
                                                               key=lambda c: c.key)),
                    buy_when=Expr("and", (leaf("above"), leaf("higher"))))
    approval2 = Approval(multi.identity, multi.configuration_digest, "review",
                         digest("fixture"), "active")
    mixed = Runtime((multi,), (approval2,), ("a",))
    at = bars()[0].available_at
    def makebar(minute, close):
        moment = at + timedelta(minutes=minute)
        return Bar(event_at=moment, available_at=moment, open=D(close),
                   high=D(close), low=D(close), close=D(close))
    assert mixed.on_market(BarEvent(1, "XAUUSD", "M5", makebar(0, 1998)), now=at) == ()
    assert mixed.on_market(BarEvent(1, "XAUUSD", "M1", makebar(1, 2000)),
                           now=at + timedelta(minutes=1)) == ()
    assert mixed.on_market(BarEvent(2, "XAUUSD", "M5", makebar(5, 1999)),
                           now=at + timedelta(minutes=5)) == ()
    assert mixed.on_market(BarEvent(2, "XAUUSD", "M1", makebar(6, 2000)),
                           now=at + timedelta(minutes=6)) == ()
    signals = mixed.on_market(BarEvent(3, "XAUUSD", "M1", makebar(7, 2002)),
                              now=at + timedelta(minutes=7))
    assert len(signals) == 1 and signals[0].action == "buy"
    replay = Runtime((multi,), (approval2,), ("a",))
    ordered = (
        BarEvent(1, "XAUUSD", "M5", makebar(0, 1998)),
        BarEvent(1, "XAUUSD", "M1", makebar(1, 2000)),
        BarEvent(2, "XAUUSD", "M5", makebar(5, 1999)),
        BarEvent(2, "XAUUSD", "M1", makebar(6, 2000)),
        BarEvent(3, "XAUUSD", "M1", makebar(7, 2002)),
    )
    replayed = tuple(signal for market in ordered for signal in replay.on_market(
        market, now=market.bar.available_at))
    assert [(s.id, s.action, s.feature_digest) for s in replayed] == [
        (s.id, s.action, s.feature_digest) for s in signals]
    with pytest.raises(ValueError):
        Component("bad", "indicator", "higher_mean_above", source_timeframe=None)
    with pytest.raises(ValueError):
        replace(multi, timeframe="M5")
    misaligned = Runtime((multi,), (approval2,), ("a",))
    with pytest.raises(ValueError):
        misaligned.on_market(BarEvent(1, "XAUUSD", "M5", makebar(3, 1999)),
                             now=at + timedelta(minutes=3))
    assert ("XAUUSD", "M5") in misaligned.market_blocked
