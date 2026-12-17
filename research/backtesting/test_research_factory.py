from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from contracts_v2 import MockPolicy
from research_factory import (
    Bar,
    Dataset,
    ParquetResearchView,
    Registry,
    Strategy,
    bootstrap_blocks,
    combinations,
    discover_mock,
    feature_key,
    features,
    partitions,
    return_ratios,
    screen,
    screen_batch,
    sensitivity,
    trade_metrics,
    walk_forward,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def dataset(partition="research", cutoff=10):
    return Dataset(
        version="v1",
        instrument="XAUUSD",
        timeframe="M1",
        partition=partition,
        start=NOW,
        end=NOW + timedelta(minutes=10),
        availability_cutoff=NOW + timedelta(minutes=cutoff),
        lineage="fixture",
    )


def test_stream_features_and_holdout_isolation(tmp_path):
    path = tmp_path / "synthetic.parquet"
    rows = [
        dict(
            event_at=NOW + timedelta(minutes=i),
            available_at=NOW + timedelta(minutes=i + 1),
            open=D(str(100 + i)),
            high=D(str(101 + i)),
            low=D(str(99 + i)),
            close=D(str(100 + i)),
        )
        for i in range(4)
    ]
    pq.write_table(pa.Table.from_pylist(rows), path)
    view = ParquetResearchView(path)
    batches = list(view.bars(dataset(cutoff=3), batch_size=2))
    bars = tuple(x for batch in batches for x in batch)
    assert len(bars) == 3
    result = list(features(bars, period=2))
    assert result[1]["mean"] == D("100.5")
    assert result[1]["return"] == D("0.01")
    assert feature_key(dataset(), "mean-v1", {"period": "2"}) != feature_key(
        dataset("holdout"), "mean-v1", {"period": "2"}
    )
    with pytest.raises(PermissionError):
        list(view.bars(dataset("holdout"), batch_size=1))


def test_lazy_candidates_registry_and_deferred_screening():
    candidates = combinations(
        {"screen_model": ("buy_hold", "buy_hold"), "entry": ("a", "b")},
        instrument="XAUUSD",
        timeframe="M1",
        compatible=lambda x: True,
    )
    first, second = list(candidates)
    assert first.id != second.id
    registry = Registry()
    assert registry.add(first, dataset()) == registry.add(first, dataset())
    with pytest.raises(PermissionError):
        registry.add(first, dataset("holdout"))
    assert screen(first, (D(100), D(102)), cost=D("0.01"), minimum_return=D(0), minimum_trades=1)[
        "score"
    ] == D("0.01")
    tick = first.model_copy(update={"resolution": "tick"})
    assert (
        screen(tick, (D(100), D(102)), cost=D(0), minimum_return=D(0), minimum_trades=1)["status"]
        == "deferred"
    )


def test_purge_walk_forward_bootstrap_and_undefined_metrics():
    spans = [(NOW + timedelta(minutes=i), NOW + timedelta(minutes=i + 2)) for i in range(6)]
    parts = partitions(
        spans, NOW + timedelta(minutes=3), NOW + timedelta(minutes=5), NOW + timedelta(minutes=6)
    )
    assert len(parts["train"]) == 2 and len(parts["purged"]) == 3
    assert list(walk_forward(10, train=4, test=2, step=2, anchored=False)) == [
        (0, 4, 6),
        (2, 6, 8),
        (4, 8, 10),
    ]
    assert list(walk_forward(10, train=4, test=2, step=2, anchored=True))[-1] == (0, 8, 10)
    values = (D(1), D(-1), D(2))
    assert bootstrap_blocks(values, block=2, samples=3, seed=7) == bootstrap_blocks(
        values, block=2, samples=3, seed=7
    )
    assert trade_metrics((D(1),))["profit_factor"] is None
    assert trade_metrics((D(1), D(-1)))["profit_factor"] == 1


def test_mock_policy_fails_closed():
    result = MockPolicy().evaluate(account="a", instrument="XAUUSD", as_of=NOW, exposure=D(0))
    assert result.status == "unknown"


def test_bounded_ranking_sensitivity_and_ratios():
    candidate = Strategy(
        generator="rule",
        components=(("screen_model", "buy_hold"),),
        instrument="XAUUSD",
        timeframe="M1",
        risk_configuration="synthetic",
        lineage="rule",
    )
    ranked = screen_batch(
        [candidate], (D(100), D(101)), cost=D(0), minimum_return=D(0), minimum_trades=1
    )
    assert ranked[0][1]["status"] == "screened"
    assert sensitivity([1, 2], lambda x: x * 2) == ((1, 2), (2, 4))
    assert return_ratios((D(1),), periods_per_year=252)["sharpe"] is None
    assert return_ratios((D(1), D(-1)), periods_per_year=1)["sortino"] == 0
    with pytest.raises(ValueError):
        sensitivity(range(3), lambda x: x, limit=2)


def test_data_discovery_obeys_partition_and_cutoff():
    ds = dataset()
    bar = Bar(event_at=NOW, available_at=NOW, open=D(1), high=D(1), low=D(1), close=D(1))
    assert discover_mock(ds, [bar]).generator == "data"
    with pytest.raises(PermissionError):
        discover_mock(dataset("holdout"), [bar])
    late = bar.model_copy(update={"available_at": NOW + timedelta(minutes=11)})
    with pytest.raises(ValueError):
        discover_mock(ds, [late])
    with pytest.raises(ValueError):
        list(features([bar, bar], period=2))
