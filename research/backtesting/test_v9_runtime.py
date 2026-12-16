"""Focused V9 causal condition, search and selection controls."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from fractions import Fraction as F

import pytest
from shared_features import FeatureSpec, SharedFeatureFactory
from strategy_v5 import Approval, digest
from strategy_v6 import BarEvent, Component, Runtime, parameter_search
from test_economic_v3 import account, instrument
from test_v5 import bars
from test_v6 import strategy
from validation_v8 import validate_actual, walk_forward_select


def runtime_for(item):
    approval = Approval(
        item.identity,
        item.configuration_digest,
        "synthetic_reviewer",
        digest("v9 fixture"),
        "active",
    )
    return Runtime((item,), (approval,), ("a",))


def test_crossover_and_sequential_conditions_are_causal():
    item = tuple(
        parameter_search(
            name="cross",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 2),),
            thresholds=(D("100.5"),),
            modes=("cross",),
            stops=(D(10),),
            takes=(D(20),),
        )
    )[0]
    rt = runtime_for(item)
    origin = bars()[0].event_at
    actions = []
    for index, price in enumerate((100, 101, 102)):
        row = bars()[0].model_copy(
            update={
                "event_at": origin + timedelta(minutes=index),
                "available_at": origin + timedelta(minutes=index),
                "open": D(price),
                "high": D(price),
                "low": D(price),
                "close": D(price),
            }
        )
        actions.extend(rt.on_market(BarEvent(index + 1, "XAUUSD", "M1", row), now=row.available_at))
    assert [signal.action for signal in actions] == ["buy"]
    sequential = tuple(
        parameter_search(
            name="seq",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 2),),
            thresholds=(D("100.5"),),
            modes=("sequential",),
            stops=(D(10),),
            takes=(D(20),),
            sequence_length=2,
        )
    )[0]
    rt2 = runtime_for(sequential)
    for index, price in enumerate((100, 101, 102)):
        row = bars()[0].model_copy(
            update={
                "event_at": origin + timedelta(minutes=index),
                "available_at": origin + timedelta(minutes=index),
                "open": D(price),
                "high": D(price),
                "low": D(price),
                "close": D(price),
            }
        )
        signals = rt2.on_market(BarEvent(index + 1, "XAUUSD", "M1", row), now=row.available_at)
        assert signals == ()
    fourth = bars()[0].model_copy(
        update={
            "event_at": origin + timedelta(minutes=3),
            "available_at": origin + timedelta(minutes=3),
            "open": D(103),
            "high": D(103),
            "low": D(103),
            "close": D(103),
        }
    )
    assert [
        s.action
        for s in rt2.on_market(BarEvent(4, "XAUUSD", "M1", fourth), now=fourth.available_at)
    ] == ["buy"]


def test_cross_indicator_slope_and_divergence_conditions():
    item = tuple(
        parameter_search(
            name="two",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 2),),
            thresholds=(D(0),),
            modes=("cross",),
            stops=(D(10),),
            takes=(D(20),),
            other_feature=FeatureSpec("sma", 3),
        )
    )[0]
    rt = runtime_for(item)
    origin = bars()[0].event_at
    actions = []
    for i, price in enumerate((100, 100, 90, 110, 120)):
        row = bars()[0].model_copy(
            update={
                "event_at": origin + timedelta(minutes=i),
                "available_at": origin + timedelta(minutes=i),
                "open": D(price),
                "high": D(price),
                "low": D(price),
                "close": D(price),
            }
        )
        actions.extend(rt.on_market(BarEvent(i + 1, "XAUUSD", "M1", row), now=row.available_at))
    assert [s.action for s in actions] == ["buy"]
    divergence = tuple(
        parameter_search(
            name="div",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("rsi", 3),),
            thresholds=(D(0),),
            modes=("divergence",),
            stops=(D(10),),
            takes=(D(20),),
            lookback=2,
        )
    )[0]
    rt2 = runtime_for(divergence)
    rows = []
    for i, price in enumerate((100, 110, 90, 95, 92, 94)):
        row = bars()[0].model_copy(
            update={
                "event_at": origin + timedelta(minutes=i),
                "available_at": origin + timedelta(minutes=i),
                "open": D(price),
                "high": D(price),
                "low": D(price),
                "close": D(price),
            }
        )
        rows.append(row)
        rt2.on_market(BarEvent(i + 1, "XAUUSD", "M1", row), now=row.available_at)
    values = rt2._conditions(divergence, BarEvent(6, "XAUUSD", "M1", rows[-1]), {})
    assert values["buy_1"] is True
    slope = tuple(
        parameter_search(
            name="slope",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 3),),
            thresholds=(D("0.5"),),
            modes=("slope",),
            stops=(D(10),),
            takes=(D(20),),
        )
    )[0]
    rt3 = runtime_for(slope)
    for i, price in enumerate((100, 101, 102, 103)):
        row = bars()[0].model_copy(
            update={
                "event_at": origin + timedelta(minutes=i),
                "available_at": origin + timedelta(minutes=i),
                "open": D(price),
                "high": D(price),
                "low": D(price),
                "close": D(price),
            }
        )
        rt3.on_market(BarEvent(i + 1, "XAUUSD", "M1", row), now=row.available_at)
    assert rt3._conditions(slope, BarEvent(4, "XAUUSD", "M1", row), {})["buy_1"]


def test_higher_timeframe_crossover_is_one_shot_per_completed_source_bar():
    spec = FeatureSpec("sma", 2)
    from strategy_v6 import ComposedStrategy, leaf

    above = Component(
        "above",
        "indicator",
        "feature_cross_above",
        feature=spec,
        threshold=D(102),
        source_timeframe="M5",
    )
    below = Component(
        "below",
        "indicator",
        "feature_cross_below",
        feature=spec,
        threshold=D(102),
        source_timeframe="M5",
    )
    item = ComposedStrategy(
        "higher_edge",
        1,
        "XAUUSD",
        "M1",
        (above, below),
        leaf("above"),
        leaf("below"),
        leaf("below"),
        leaf("above"),
        D(10),
        D(20),
        D("0.1"),
        "synthetic",
    )
    rt = runtime_for(item)
    origin = bars()[0].event_at
    for sequence, (minute, price) in enumerate(((0, 100), (5, 102), (10, 104)), 1):
        row = bars()[0].model_copy(
            update={
                "event_at": origin + timedelta(minutes=minute),
                "available_at": origin + timedelta(minutes=minute),
                "open": D(price),
                "high": D(price),
                "low": D(price),
                "close": D(price),
            }
        )
        rt.on_market(BarEvent(sequence, "XAUUSD", "M5", row), now=row.available_at)
    primary = bars()[0].model_copy(
        update={
            "event_at": origin + timedelta(minutes=10),
            "available_at": origin + timedelta(minutes=10),
            "open": D(104),
            "high": D(104),
            "low": D(104),
            "close": D(104),
        }
    )
    assert [
        s.action
        for s in rt.on_market(BarEvent(1, "XAUUSD", "M1", primary), now=primary.available_at)
    ] == ["buy"]
    rt.reviewed_reconcile(
        item.identity, "a", position=F(0), review_id="synthetic_review", terminal_confirmed=True
    )
    later = primary.model_copy(
        update={
            "event_at": origin + timedelta(minutes=11),
            "available_at": origin + timedelta(minutes=11),
        }
    )
    assert rt.on_market(BarEvent(2, "XAUUSD", "M1", later), now=later.available_at) == ()


def test_parameter_search_bound_and_compatibility():
    specs = (FeatureSpec("sma", 100), FeatureSpec("ema", 200))
    rows = tuple(
        parameter_search(
            name="grid",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=specs,
            thresholds=(D(100), D(200)),
            modes=("level", "slope"),
            stops=(D(10),),
            takes=(D(20),),
            limit=8,
        )
    )
    assert len(rows) == 8 and len({r.identity for r in rows}) == 8
    with pytest.raises(ValueError, match="unbounded"):
        tuple(
            parameter_search(
                name="grid",
                instrument="XAUUSD",
                timeframe="M1",
                specifications=specs,
                thresholds=(D(100), D(200)),
                modes=("level", "slope"),
                stops=(D(10),),
                takes=(D(20),),
                limit=7,
            )
        )
    with pytest.raises(ValueError, match="unsupported"):
        tuple(
            parameter_search(
                name="bad",
                instrument="XAUUSD",
                timeframe="M1",
                specifications=(FeatureSpec("sma", 2),),
                thresholds=(D(0),),
                modes=("divergence",),
                stops=(D(10),),
                takes=(D(20),),
            )
        )
    with pytest.raises(ValueError, match="incompatible"):
        Component(
            "bad",
            "indicator",
            "feature_cross_above",
            feature=FeatureSpec("sma", 2),
            other_feature=FeatureSpec("sma", 2),
        )


def test_feature_registry_reuses_stream_and_enforces_capacity():
    factory = SharedFeatureFactory(max_streams=1)
    first = factory.register("XAUUSD", "M1", FeatureSpec("ema", 100))
    assert first is factory.register("XAUUSD", "M1", FeatureSpec("ema", 100))
    with pytest.raises(ValueError, match="capacity"):
        factory.register("XAUUSD", "M1", FeatureSpec("sma", 100))


def test_higher_timeframe_passes_through_validation_and_selection():
    base = strategy()
    higher = Component("higher", "indicator", "higher_mean_above", period=2, source_timeframe="M5")
    item = replace(base, components=tuple(sorted((*base.components, higher), key=lambda c: c.key)))
    data = bars()
    high = {"M5": (data[0], data[5], data[10])}
    report = validate_actual(
        item,
        data,
        instrument("XAUUSD"),
        account("a"),
        partition="research",
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        train=6,
        test=3,
        step=3,
        higher_bars=high,
        stress_spreads=(D("0.2"),),
        sensitivity=(item,),
    )
    assert report["folds"] and report["execution_stress"]
    selected = walk_forward_select(
        (item,),
        data,
        instrument("XAUUSD"),
        account("a"),
        partition="research",
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        train=6,
        test=3,
        step=3,
        higher_bars=high,
        max_open_liability=F(500),
    )
    assert selected["candidate_identities"] == (item.configuration_digest,)
    assert selected["test_used_for_selection"] is False


def test_walk_forward_no_test_evaluation_without_training_eligibility(monkeypatch):
    item = strategy()
    from validation_v8 import _replay

    calls = []

    def observed(candidate, rows, *args):
        calls.append(len(rows))
        return _replay(candidate, rows, *args)

    monkeypatch.setattr("validation_v8._replay", observed)
    result = walk_forward_select(
        (item,),
        bars(),
        instrument("XAUUSD"),
        account("a"),
        partition="research",
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        train=6,
        test=3,
        step=3,
        minimum_complete_trades=100,
    )
    assert all(fold["selected"] is None and fold["test"] is None for fold in result["folds"])
    assert calls and all(length == 6 for length in calls)


def test_walk_forward_freezes_training_winner_before_untouched_test(monkeypatch):
    first, second = strategy("first"), strategy("second")
    calls = []

    def fixture(candidate, rows, *args):
        phase = "train" if len(rows) == 6 else "test"
        calls.append((candidate.name, phase))
        score = (
            (D(10) if candidate.name == "first" else D(5))
            if phase == "train"
            else (D(-5) if candidate.name == "first" else D(100))
        )
        return {
            "marked_net": F(score),
            "max_equity_drawdown": F(0),
            "complete_trades": 1,
            "complete_trade_net": F(score),
            "open_liability": F(0),
            "signals": 1,
            "trade_profits": (F(score),),
        }

    monkeypatch.setattr("validation_v8._replay", fixture)
    result = walk_forward_select(
        (first, second),
        bars(),
        instrument("XAUUSD"),
        account("a"),
        partition="research",
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        train=6,
        test=3,
        step=3,
    )
    assert all(
        f["selected"] == first.configuration_digest and f["test"]["marked_net"] == F(-5)
        for f in result["folds"]
    )
    assert ("second", "test") not in calls
    assert result["test_used_for_selection"] is False
