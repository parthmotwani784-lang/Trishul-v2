"""Focused reproductions for V10 research chronology and provenance defects."""

from datetime import timedelta
from decimal import Decimal as D
from fractions import Fraction as F

import pytest
from pipeline_v6 import simulate_composed
from research_factory import Bar, Dataset, ParquetResearchView
from shared_features import FeatureSpec, SharedFeatureFactory
from strategy_v5 import Approval, digest
from strategy_v6 import BarEvent, Component, ComposedStrategy, Runtime, feature_combinations, leaf
from test_economic_v3 import account, instrument
from test_v5 import bars
from test_v6 import strategy
from validation_v8 import validate_actual, walk_forward_select


def test_validation_rejects_train_evidence_received_after_test_source_start():
    rows = list(bars())
    rows[5] = rows[5].model_copy(update={"available_at": rows[5].event_at + timedelta(minutes=5)})
    with pytest.raises(ValueError, match="chronolog"):
        walk_forward_select(
            (strategy(),),
            tuple(rows),
            instrument("XAUUSD"),
            account("a"),
            partition="research",
            spread=D("0.1"),
            max_fill=D("0.1"),
            portfolio_limit=D(500),
            train=6,
            test=3,
            step=3,
            max_open_liability=F(500),
        )


def test_validation_test_slices_do_not_overlap_when_step_is_shorter_than_test():
    result = validate_actual(
        strategy(),
        bars(),
        instrument("XAUUSD"),
        account("a"),
        partition="research",
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        train=4,
        test=3,
        step=1,
    )
    bounds = [fold["bounds"] for fold in result["folds"]]
    assert all(left[2] <= right[1] for left, right in zip(bounds, bounds[1:], strict=False))


def test_primary_mixed_timeframe_batch_is_rejected():
    with pytest.raises(ValueError, match="timeframe"):
        simulate_composed(
            strategy(),
            bars()[::5][:3],
            instrument("XAUUSD"),
            (account("a"),),
            spread=D("0.1"),
            max_fill=D("0.1"),
            portfolio_limit=D(500),
        )


def test_long_period_test_partition_uses_prior_feature_warmup():
    item = tuple(
        feature_combinations(
            name="long",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", period=200),),
            thresholds=(D(150),),
        )
    )[0]
    start = bars()[0].event_at
    rows = tuple(
        Bar(
            event_at=start + timedelta(minutes=i),
            available_at=start + timedelta(minutes=i),
            open=D(100 + i),
            high=D(100 + i),
            low=D(100 + i),
            close=D(100 + i),
        )
        for i in range(203)
    )
    _sim, runtime, signals = simulate_composed(
        item,
        rows[200:],
        instrument("XAUUSD"),
        (account("a"),),
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
        warmup_bars=rows[:200],
    )
    assert (
        signals
        and runtime.feature_factory.value("XAUUSD", "M1", FeatureSpec("sma", period=200))
        is not None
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
        train=200,
        test=3,
        step=3,
    )
    assert report["folds"][0]["test"]["signals"] >= 1


def test_volume_kind_change_is_rejected_before_feature_mutation():
    factory = SharedFeatureFactory()
    stream = factory.register("XAUUSD", "M1", FeatureSpec("vwap", period=2))
    first = bars()[0].model_copy(update={"volume": D(10), "volume_kind": "real"})
    second = bars()[1].model_copy(update={"volume": D(10), "volume_kind": "tick"})
    factory.update("XAUUSD", "M1", first)
    with pytest.raises(ValueError, match="volume provenance"):
        factory.update("XAUUSD", "M1", second)
    assert stream.updates == 1


def test_parquet_projection_rejects_mixed_volume_across_batches(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    data = list(bars()[:3])
    data[0] = data[0].model_copy(update={"volume": D(10), "volume_kind": "real", "timeframe": "M1"})
    data[1] = data[1].model_copy(update={"volume": D(10), "volume_kind": "tick", "timeframe": "M1"})
    data[2] = data[2].model_copy(update={"volume": D(10), "volume_kind": "tick", "timeframe": "M1"})
    path = tmp_path / "mixed_volume.parquet"
    pq.write_table(pa.Table.from_pylist([row.model_dump() for row in data]), path)
    dataset = Dataset(
        version="synthetic",
        instrument="XAUUSD",
        timeframe="M1",
        partition="research",
        start=data[0].event_at,
        end=data[-1].event_at + timedelta(minutes=1),
        availability_cutoff=data[-1].available_at,
        lineage="synthetic",
    )
    with pytest.raises(ValueError, match="volume provenance"):
        tuple(ParquetResearchView(path).bars(dataset, batch_size=1))


def test_parquet_projection_rejects_mislabeled_timeframe_cadence(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    data = (bars()[0], bars()[5], bars()[10])
    path = tmp_path / "mixed_timeframe.parquet"
    pq.write_table(pa.Table.from_pylist([row.model_dump() for row in data]), path)
    dataset = Dataset(
        version="synthetic",
        instrument="XAUUSD",
        timeframe="M1",
        partition="research",
        start=data[0].event_at,
        end=data[-1].event_at + timedelta(minutes=1),
        availability_cutoff=data[-1].available_at,
        lineage="synthetic",
    )
    with pytest.raises(ValueError, match="timeframe"):
        tuple(ParquetResearchView(path).bars(dataset, batch_size=1))


def test_prewarmed_higher_timeframe_crossover_cannot_fire_in_test_partition():
    spec = FeatureSpec("sma", 2)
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
        "warmup_edge",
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
    approval = Approval(
        item.identity, item.configuration_digest, "fixture", digest("synthetic"), "active"
    )
    rt = Runtime((item,), (approval,), ("a",))
    origin = bars()[0].event_at
    for sequence, (minute, price) in enumerate(((0, 100), (5, 102), (10, 104)), 1):
        row = Bar(
            event_at=origin + timedelta(minutes=minute),
            available_at=origin + timedelta(minutes=minute),
            open=D(price),
            high=D(price),
            low=D(price),
            close=D(price),
            timeframe="M5",
        )
        rt.prewarm_market(BarEvent(sequence, "XAUUSD", "M5", row), now=row.available_at)
    primary = Bar(
        event_at=origin + timedelta(minutes=11),
        available_at=origin + timedelta(minutes=11),
        open=D(104),
        high=D(104),
        low=D(104),
        close=D(104),
        timeframe="M1",
    )
    assert rt.on_market(BarEvent(1, "XAUUSD", "M1", primary), now=primary.available_at) == ()
