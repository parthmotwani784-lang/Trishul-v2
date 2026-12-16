"""Serial bounded regressions for shared features and V7 residual safety issues."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from fractions import Fraction as F

import pytest
from pipeline_v6 import screen_composed, simulate_composed
from shared_features import CompletedBarAggregator, FeatureSpec, SharedFeatureFactory, Tick
from strategy_v5 import Approval, digest
from strategy_v6 import BarEvent, Component, Runtime, feature_combinations
from test_economic_v3 import account, instrument
from test_v5 import bars
from test_v6 import strategy
from test_v7 import prepared, report, submit
from validation_v8 import validate_actual


def test_shared_stream_reuse_warmup_and_volume_provenance():
    factory = SharedFeatureFactory()
    spec = FeatureSpec("sma", 2)
    first = factory.register("XAUUSD", "M1", spec)
    assert first is factory.register("XAUUSD", "M1", spec)
    rows = bars()
    factory.update("XAUUSD", "M1", rows[0])
    factory.update("XAUUSD", "M1", rows[0])
    assert first.updates == 1 and first.value is None
    factory.update("XAUUSD", "M1", rows[1])
    assert first.value == (rows[0].close + rows[1].close) / 2
    volume = factory.register("XAUUSD", "M1", FeatureSpec("vwap", 2))
    with pytest.raises(ValueError, match="volume provenance"):
        volume.update(rows[0])
    assert volume.updates == 0


@pytest.mark.parametrize(
    "name",
    [
        "sma",
        "ema",
        "wma",
        "macd",
        "rsi",
        "stochastic",
        "stoch_rsi",
        "cci",
        "williams_r",
        "roc",
        "atr",
        "bb_upper",
        "bb_lower",
        "keltner_upper",
        "keltner_lower",
        "donchian_upper",
        "donchian_lower",
        "stddev",
        "vwap",
        "obv",
        "mfi",
        "tick_volume",
        "range",
        "bullish",
        "breakout_high",
        "breakout_low",
        "support",
        "resistance",
        "trend_regime",
        "utc_hour",
        "adx",
        "supertrend",
        "ichimoku_conversion",
        "ichimoku_base",
        "ichimoku_span_a",
        "ichimoku_span_b",
    ],
)
def test_registered_indicators_are_causal_and_reach_warmup(name):
    factory = SharedFeatureFactory()
    spec = FeatureSpec(name, 2, fast=2, slow=3)
    stream = factory.register("XAUUSD", "M1", spec)
    origin = bars()[0].event_at
    for index in range(82):
        price = D(100) + D(index % 7) / 10
        row = bars()[0].model_copy(
            update=dict(
                event_at=origin + timedelta(minutes=index),
                available_at=origin + timedelta(minutes=index),
                open=price,
                high=price + D(1),
                low=price - D(1),
                close=price,
                volume=D(10),
                volume_kind="tick",
            )
        )
        factory.update("XAUUSD", "M1", row)
    assert stream.value is not None and stream.value.is_finite()
    assert stream.updates == 82


def test_tick_aggregation_waits_for_successor_and_preserves_source_time():
    start = bars()[0].event_at
    aggregate = CompletedBarAggregator(1)
    assert aggregate.push(Tick(start, start, D(100), D(1))) is None
    assert (
        aggregate.push(
            Tick(start + timedelta(seconds=30), start + timedelta(seconds=30), D(101), D(2))
        )
        is None
    )
    completed = aggregate.push(
        Tick(start + timedelta(minutes=1), start + timedelta(minutes=1), D(102), D(1))
    )
    assert completed.event_at == completed.available_at == start + timedelta(minutes=1)
    assert (completed.open, completed.high, completed.low, completed.close, completed.volume) == (
        D(100),
        D(101),
        D(100),
        D(101),
        D(3),
    )
    bounded = CompletedBarAggregator(1, max_ticks_per_bar=1)
    bounded.push(Tick(start, start, D(100), D(0)))
    with pytest.raises(OverflowError, match="capacity"):
        bounded.push(Tick(start + timedelta(seconds=1), start + timedelta(seconds=1), D(101), D(0)))


def test_source_freshness_blocks_republished_old_bar():
    item = strategy()
    approval = Approval(
        item.identity, item.configuration_digest, "synthetic_review", digest("fixture"), "active"
    )
    rt = Runtime((item,), (approval,), ("a",))
    stale = bars()[0].model_copy(update={"available_at": bars()[0].event_at + timedelta(minutes=3)})
    with pytest.raises(ValueError, match="stale market"):
        rt.on_market(BarEvent(1, item.instrument, item.timeframe, stale), now=stale.available_at)
    assert (item.instrument, item.timeframe) in rt.market_blocked


def test_older_intent_terminal_remains_fenced_after_newer_intent():
    item, rt, signals = prepared()
    submit(rt, item, signals["a"], quantity=F(1, 20), intent="old")
    report(rt, item, "a", "cancellation", intent="old")
    state = rt.states[item.identity, "a"]
    assert "old" in state.terminal_history
    # An unrelated newer terminal must not replace the old intent's fence.
    state.terminal_history["new"] = ("cancellation", F(0), F(1, 20))
    with pytest.raises(ValueError, match="contradictory terminal"):
        report(rt, item, "a", "partial_fill", intent="old", cumulative=F(1, 100))
    assert state.quarantined and state.pending >= F(1, 20)


def test_quarantine_accepts_protective_observation_without_releasing_liability():
    item, rt, signals = prepared()
    submit(rt, item, signals["a"], quantity=F(1, 20))
    state = rt.states[item.identity, "a"]
    state.quarantined = True
    report(rt, item, "a", "stop_loss_execution", position=F(0))
    assert state.protective_observation == 0
    assert state.pending == F(1, 20) and state.actual == 0 and state.quarantined


def test_feature_vishnu_and_multi_timeframe_replay():
    item = tuple(
        feature_combinations(
            name="v8",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 2),),
            thresholds=(D(100),),
        )
    )[0]
    assert len(item.components) == 2
    rows = bars()[:5]
    higher_component = Component(
        "higher", "indicator", "higher_mean_above", period=2, source_timeframe="M5"
    )
    changed = replace(
        strategy(),
        components=tuple(sorted((*strategy().components, higher_component), key=lambda c: c.key)),
    )
    with pytest.raises(ValueError, match="streams"):
        simulate_composed(
            changed,
            rows,
            instrument("XAUUSD"),
            (account("a"),),
            spread=D("0.1"),
            max_fill=D("0.1"),
            portfolio_limit=D(500),
        )
    data = bars()
    higher = (data[0], data[5], data[10])
    sim, rt, _signals = simulate_composed(
        changed,
        data,
        instrument("XAUUSD"),
        (account("a"),),
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        higher_bars={"M5": higher},
    )
    assert rt.last_market["XAUUSD", "M5"].sequence == 3
    assert sim.liabilities(sim.accounts["a"]) <= sim.limit


def test_shared_feature_historical_live_decisions_match():
    item = tuple(
        feature_combinations(
            name="parity",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 2),),
            thresholds=(D(2000),),
        )
    )[0]
    approval = Approval(
        item.identity, item.configuration_digest, "synthetic_review", digest("fixture"), "active"
    )
    replay = Runtime((item,), (approval,), ("a",))
    stream = Runtime((item,), (approval,), ("a",))
    decisions = []
    for runtime in (replay, stream):
        decisions.append(
            tuple(
                (signal.action, signal.feature_digest, signal.quantity_proposal)
                for i, bar in enumerate(bars())
                for signal in runtime.on_market(
                    BarEvent(i + 1, "XAUUSD", "M1", bar), now=bar.available_at
                )
            )
        )
    assert decisions[0] == decisions[1]
    assert replay.feature_factory.streams.keys() == stream.feature_factory.streams.keys()


def test_screening_thresholds_and_actual_validation_reject_holdout():
    item = strategy()
    rows = bars()[:8]
    screened = screen_composed(
        (item,),
        rows,
        instrument("XAUUSD"),
        account("a"),
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        max_open_liability=F(0),
        max_equity_drawdown=F(0),
    )
    assert screened[0]["status"] in {"screened", "rejected"}
    with pytest.raises(ValueError, match="unsealed"):
        validate_actual(
            item,
            rows,
            instrument("XAUUSD"),
            account("a"),
            partition="holdout",
            spread=D("0.1"),
            max_fill=D("0.1"),
            portfolio_limit=D(500),
            train=4,
            test=3,
            step=1,
        )
    report = validate_actual(
        item,
        rows,
        instrument("XAUUSD"),
        account("a"),
        partition="research",
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        train=4,
        test=3,
        step=1,
        stress_spreads=(D("0.2"),),
    )
    assert report["folds"] and len(report["execution_stress"]) == 1
