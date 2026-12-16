from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from fractions import Fraction as F

import pytest
from pipeline_v6 import screen_composed, simulate_composed, validate_composed
from strategy_v5 import Approval, digest
from strategy_v6 import (
    BarEvent,
    Component,
    ComposedStrategy,
    ExecutionFeedback,
    Expr,
    Runtime,
    executable_combinations,
    leaf,
)
from test_economic_v3 import account, instrument
from test_v5 import bars
from validation_registry import ValidationRegistry


def strategy(name="composed"):
    components = (
        Component("above", "indicator", "close_above_mean"),
        Component("below", "indicator", "close_below_mean"),
        Component("up", "momentum", "up_close"),
    )
    return ComposedStrategy(
        name, 1, "XAUUSD", "M1", components,
        Expr("and", (leaf("above"), leaf("up"))), leaf("below"),
        leaf("below"), leaf("above"), D(10), D(20), D("0.1"), "synthetic",
    )


def approved(item):
    return Approval(item.identity, item.configuration_digest, "synthetic_reviewer",
                    digest("synthetic evidence"), "active")


def runtime(item=None, accounts=("a", "b", "c"), **kwargs):
    item = item or strategy()
    return Runtime((item,), (approved(item),), accounts, **kwargs)


def event(index):
    return BarEvent(index + 1, "XAUUSD", "M1", bars()[index])


def feed(rt, account, kind, sequence, signal=None, *, intent=None, fill=F(0),
         after=None, event_id=None, authorized=None, order_expires=None):
    signal = signal or rt.states[strategy().identity, account].outstanding
    if kind == "order_authorized":
        authorized = authorized if authorized is not None else signal.quantity_proposal
        order_expires = order_expires or signal.expires_at + timedelta(minutes=2)
    if kind in {"cancellation", "order_expired"}:
        fill = rt.states[strategy().identity, account].cumulative_fill
    row = ExecutionFeedback(event_id or f"{account}-{sequence}", sequence, kind,
                            account, strategy().identity, signal.id if signal else None,
                            intent, fill, after, authorized, order_expires)
    rt.on_feedback(row, at=signal.available_at if signal is not None else None)
    return row


def test_three_accounts_fill_reject_partial_and_no_assumed_position():
    item = strategy()
    rt = runtime(item)
    assert rt.on_market(event(0), now=bars()[0].available_at) == ()
    signals = rt.on_market(event(1), now=bars()[1].available_at)
    assert len(signals) == 3 and {s.action for s in signals} == {"buy"}
    assert all(rt.states[item.identity, account].actual == 0 for account in ("a", "b", "c"))
    for account_id in ("a", "b", "c"):
        feed(rt, account_id, "signal_accepted", 1)
    feed(rt, "a", "order_authorized", 2, intent="a-intent")
    feed(rt, "a", "order_submitted", 3, intent="a-intent")
    feed(rt, "a", "complete_fill", 4, intent="a-intent", fill=F(1, 10))
    feed(rt, "b", "order_rejected", 2)
    feed(rt, "c", "order_authorized", 2, intent="c-intent")
    feed(rt, "c", "order_submitted", 3, intent="c-intent")
    partial = feed(rt, "c", "partial_fill", 4, intent="c-intent", fill=F(1, 20))
    rt.on_feedback(partial)
    assert tuple(rt.states[item.identity, who].actual for who in ("a", "b", "c")) == (
        F(1, 10), F(0), F(1, 20))
    assert rt.states[item.identity, "c"].pending == F(1, 20)
    next_signals = rt.on_market(event(2), now=bars()[2].available_at)
    assert {s.account for s in next_signals} == {"b"}
    feed(rt, "c", "cancellation", 5, intent="c-intent")
    assert rt.states[item.identity, "c"].actual == F(1, 20)
    assert rt.states[item.identity, "c"].pending == 0
    rt.interrupt_feed("XAUUSD", "M1")
    feed(rt, "a", "stop_loss_execution", 5, after=F(0), event_id="a-stop")
    assert rt.states[item.identity, "a"].reconciled == 0
    feed(rt, "c", "take_profit_execution", 6, after=F(0), event_id="c-take")
    assert rt.states[item.identity, "c"].reconciled == 0


def test_conflicting_feedback_quarantine_and_reviewed_reconciliation():
    item = strategy()
    rt = runtime(item, ("a",))
    rt.on_market(event(0), now=bars()[0].available_at)
    rt.on_market(event(1), now=bars()[1].available_at)
    original = feed(rt, "a", "signal_accepted", 1)
    rt.on_feedback(original)
    with pytest.raises(ValueError):
        rt.on_feedback(replace(original, kind="signal_rejected"))
    assert rt.states[item.identity, "a"].quarantined
    with pytest.raises(ValueError):
        feed(rt, "a", "order_authorized", 2, intent="unsafe")
    rt.reviewed_reconcile(item.identity, "a", position=F(0), review_id="synthetic-review",
                          terminal_confirmed=True)
    assert not rt.states[item.identity, "a"].quarantined
    rt.on_market(event(2), now=bars()[2].available_at)
    assert rt.states[item.identity, "a"].outstanding is not None


def test_component_logic_identity_and_historical_live_feedback_parity():
    item = strategy()
    variant = replace(item, name="different", buy_when=Expr("or", (
        leaf("below"), Expr("not", (leaf("up"),)))))
    assert item.identity != variant.identity
    assert leaf("above").evaluate({"above": True})
    assert not Expr("not", (leaf("above"),)).evaluate({"above": True})
    with pytest.raises(ValueError):
        Component("bad", "regime", "unimplemented")
    generated = tuple(executable_combinations(
        name="generated", instrument="XAUUSD", timeframe="M1",
        variants=(item.components[:2], item.components)))
    assert generated[0].identity != generated[1].identity
    historical, live = runtime(item, ("a",)), runtime(item, ("a",))
    for i in range(4):
        one = historical.on_market(event(i), now=bars()[i].available_at)
        two = live.on_market(event(i), now=bars()[i].available_at)
        assert [(s.id, s.action, s.feature_digest) for s in one] == [
            (s.id, s.action, s.feature_digest) for s in two]
        if i == 1:
            for rt in (historical, live):
                feed(rt, "a", "signal_accepted", 1)
                feed(rt, "a", "order_authorized", 2, intent="intent")
                feed(rt, "a", "order_submitted", 3, intent="intent")
                feed(rt, "a", "complete_fill", 4, intent="intent", fill=F(1, 10))
    assert historical.states[item.identity, "a"].actual == live.states[item.identity, "a"].actual


def test_stale_gap_recovery_queue_capacity_and_bounded_retention():
    item = strategy()
    audited = []
    rt = runtime(item, ("a",), signal_retention=1, dedup_retention=1,
                 queue_capacity=1, max_event_age=timedelta(minutes=1), audit=audited.append)
    rt.enqueue(event(0))
    with pytest.raises(OverflowError):
        rt.enqueue(event(1))
    assert ("XAUUSD", "M1") in rt.market_blocked
    with pytest.raises(ValueError):
        rt.drain_one(now=bars()[0].available_at)
    rt.recover_feed("XAUUSD", "M1", next_sequence=1)
    rt.on_market(event(0), now=bars()[0].available_at)
    rt.on_market(event(1), now=bars()[1].available_at)
    feed(rt, "a", "signal_rejected", 1)
    rt.on_market(event(2), now=bars()[2].available_at)
    feed(rt, "a", "signal_rejected", 2)
    assert len(rt.signals) == 1 and len(rt.states[item.identity, "a"].recent_feedback) == 1
    assert len(audited) >= 4
    with pytest.raises(ValueError):
        rt.on_feedback(ExecutionFeedback("a-1", 1, "signal_rejected", "a",
                                         item.identity, "old-signal"))
    assert rt.states[item.identity, "a"].quarantined
    rt.reviewed_reconcile(item.identity, "a", position=F(0), review_id="synthetic-review",
                          terminal_confirmed=True)
    with pytest.raises(ValueError):
        rt.on_market(event(4), now=bars()[4].available_at)
    assert ("XAUUSD", "M1") in rt.market_blocked
    rt.recover_feed("XAUUSD", "M1", next_sequence=4)
    assert rt.on_market(event(3), now=bars()[3].available_at) == ()  # warm-up reset
    with pytest.raises(ValueError):
        rt.on_market(event(4), now=bars()[4].available_at + timedelta(minutes=2))


def test_feature_exception_blocks_new_risk_and_protective_feedback_still_applies(monkeypatch):
    item = strategy()
    rt = runtime(item, ("a",))
    rt.on_market(event(0), now=bars()[0].available_at)
    feature = rt.features["XAUUSD", "M1", 2]

    def broken(_bar):
        raise ArithmeticError("synthetic invalid feature state")

    with monkeypatch.context() as context:
        context.setattr(feature, "update", broken)
        with pytest.raises(ArithmeticError):
            rt.on_market(event(1), now=bars()[1].available_at)
    assert ("XAUUSD", "M1") in rt.market_blocked
    rt.recover_feed("XAUUSD", "M1", next_sequence=2)
    assert rt.on_market(event(1), now=bars()[1].available_at) == ()
    signal = rt.on_market(event(2), now=bars()[2].available_at)[0]
    feed(rt, "a", "signal_accepted", 1, signal=signal)
    feed(rt, "a", "order_authorized", 2, signal=signal, intent="intent")
    feed(rt, "a", "order_submitted", 3, signal=signal, intent="intent")
    feed(rt, "a", "complete_fill", 4, signal=signal, intent="intent", fill=F(1, 10))
    rt.interrupt_feed("XAUUSD", "M1")
    feed(rt, "a", "external_position_closure", 5, after=F(0))
    assert rt.states[item.identity, "a"].actual == 0


def test_audit_sink_failure_quarantines_feedback_state():
    item = strategy()

    def fail_on_feedback(value):
        if isinstance(value, ExecutionFeedback):
            raise OSError("synthetic audit sink unavailable")

    rt = runtime(item, ("a",), audit=fail_on_feedback)
    rt.on_market(event(0), now=bars()[0].available_at)
    signal = rt.on_market(event(1), now=bars()[1].available_at)[0]
    row = ExecutionFeedback("audit-fault", 1, "signal_accepted", "a",
                            item.identity, signal.id)
    with pytest.raises(OSError):
        rt.on_feedback(row, at=signal.available_at)
    assert rt.states[item.identity, "a"].quarantined
    assert rt.states[item.identity, "a"].feedback_sequence == 1


def test_holdout_requires_canonical_verified_source(tmp_path):
    registry = ValidationRegistry(tmp_path / "v6.sqlite")
    source = b"bounded synthetic holdout"
    manifest = registry.holdout_manifest("fixture", "synthetic", source)
    with pytest.raises(ValueError):
        registry.register_dataset(manifest, "holdout")
    with pytest.raises(ValueError):
        registry.register_dataset(manifest, "holdout", source_bytes=b"changed")
    one = registry.register_dataset(manifest, "holdout", source_bytes=source)
    changed_name = registry.register_dataset(
        registry.holdout_manifest("renamed", "synthetic", source),
        "holdout", source_bytes=source)
    sid = registry.register_strategy(b"synthetic strategy")
    registry.begin_holdout(one, sid)
    with pytest.raises(PermissionError):
        ValidationRegistry(registry.path).begin_holdout(changed_name, sid)


def test_expired_acceptance_and_uncertain_submitted_rejection_fail_closed():
    item = strategy()
    rt = runtime(item, ("a",))
    rt.on_market(event(0), now=bars()[0].available_at)
    signal = rt.on_market(event(1), now=bars()[1].available_at)[0]
    late = ExecutionFeedback("late", 1, "signal_accepted", "a", item.identity, signal.id)
    with pytest.raises(ValueError):
        rt.on_feedback(late, at=signal.expires_at)
    assert rt.states[item.identity, "a"].quarantined
    rt.reviewed_reconcile(item.identity, "a", position=F(0), review_id="synthetic-review",
                          terminal_confirmed=True)
    new_signal = rt.on_market(event(2), now=bars()[2].available_at)[0]
    feed(rt, "a", "signal_accepted", 1, signal=new_signal)
    feed(rt, "a", "order_authorized", 2, signal=new_signal, intent="intent")
    feed(rt, "a", "order_submitted", 3, signal=new_signal, intent="intent")
    with pytest.raises(ValueError):
        feed(rt, "a", "order_rejected", 4, signal=new_signal, intent="intent")
    assert rt.states[item.identity, "a"].quarantined


def test_composed_candidates_have_distinct_economic_histories_and_validation():
    first = strategy()
    second = replace(first, name="opposite", buy_when=leaf("below"),
                     sell_when=leaf("above"), exit_buy_when=leaf("above"),
                     exit_sell_when=leaf("below"))
    data = bars()
    results = screen_composed((first, second), data, instrument("XAUUSD"),
                              account("a"), spread=D("0.1"),
                              max_fill=D("0.1"), portfolio_limit=D(1000))
    assert {row["strategy"] for row in results} == {first.identity, second.identity}
    assert results[0]["closed_net"] != results[1]["closed_net"]
    histories = []
    for candidate in (first, second):
        sim, rt, signals = simulate_composed(candidate, data, instrument("XAUUSD"),
                                             (account("a"), account("b")),
                                             spread=D("0.1"), max_fill=D("0.1"),
                                             portfolio_limit=D(1000))
        assert signals and sim.accounts["a"].trades
        assert all(rt.states[candidate.identity, a].actual ==
                   sum((lot.quantity * (1 if lot.side == "buy" else -1)
                        for lot in sim.accounts[a].lots), F(0)) for a in ("a", "b"))
        histories.append(tuple(sim.accounts["a"].trades))
    assert histories[0] != histories[1]
    report, report_digest = validate_composed(
        first, data[:6], data[6:], instrument("XAUUSD"), account("a"),
        spread=D("0.1"), max_fill=D("0.1"), portfolio_limit=D(1000))
    assert len(report_digest) == 64 and '"validation"' in report
