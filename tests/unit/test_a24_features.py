"""Synthetic parity and fail-closed checks against the frozen V11 implementation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import pytest

from research_factory import Bar
from shared_features import FeatureSpec, FeatureStream
from trishul.a24.brahma import BarEvent
from trishul.a24.features import FeatureCoordinator

START = datetime(2026, 1, 1, tzinfo=UTC)


def event(index: int) -> BarEvent:
    at = START + timedelta(minutes=index)
    price = Decimal(100) + Decimal(index) / 10
    return BarEvent(
        "SYNTHETIC",
        "M1",
        index,
        Bar(
            event_at=at,
            available_at=at,
            open=price,
            high=price + 1,
            low=price - 1,
            close=price,
            timeframe="M1",
        ),
    )


@pytest.mark.parametrize(
    "name", ["sma", "ema", "rsi", "stochastic", "macd", "atr", "bb_upper", "trend_regime"]
)
def test_incremental_matches_v11_and_replays_after_restart(tmp_path, name):
    spec = FeatureSpec(name, period=3, fast=3, slow=5, signal_period=3)
    subscriptions = (("SYNTHETIC", "M1", spec),)
    path = tmp_path / "events.sqlite"
    engine = FeatureCoordinator(path, subscriptions)
    reference = FeatureStream(spec)
    for index in range(1, 31):
        item = event(index)
        expected = reference.update(item.bar)
        actual = engine.ingest(item, at=item.bar.available_at)
        assert actual[0].value == expected
        assert engine.ingest(item, at=item.bar.available_at) == actual
    reopened = FeatureCoordinator(path, subscriptions)
    assert reopened.snapshot("SYNTHETIC", "M1", at=event(30).bar.available_at)[0].value == expected
    item = event(31)
    assert reopened.ingest(item, at=item.bar.available_at)[0].value == reference.update(item.bar)


def test_gaps_future_staleness_and_corruption_fail_closed(tmp_path):
    spec = FeatureSpec("sma", period=3)
    path = tmp_path / "events.sqlite"
    engine = FeatureCoordinator(path, (("SYNTHETIC", "M1", spec),))
    first = event(1)
    engine.ingest(first, at=first.bar.available_at)
    with pytest.raises(ValueError, match="stale or unavailable"):
        engine.snapshot("SYNTHETIC", "M1", at=first.bar.available_at + timedelta(minutes=3))
    with pytest.raises(ValueError, match="discontinuous"):
        engine.ingest(event(3), at=event(3).bar.available_at)
    with pytest.raises(RuntimeError, match="recovery required"):
        engine.ingest(event(2), at=event(2).bar.available_at)
    import sqlite3

    with sqlite3.connect(path) as db:
        db.execute("UPDATE feature_events SET payload='corrupt'")
    with pytest.raises(ValueError, match="integrity"):
        FeatureCoordinator(path, (("SYNTHETIC", "M1", spec),))


def test_reader_gets_published_immutable_values_without_owning_live_worker(tmp_path):
    spec = FeatureSpec("sma", period=3)
    engine = FeatureCoordinator(tmp_path / "events.sqlite", (("SYNTHETIC", "M1", spec),))
    for index in range(1, 4):
        item = event(index)
        live = engine.ingest(item, at=item.bar.available_at)
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert (
            pool.submit(engine.read_cached, "SYNTHETIC", "M1", at=item.bar.available_at).result()
            == live
        )
        assert (
            pool.submit(
                engine.read_cached,
                "SYNTHETIC",
                "M1",
                at=item.bar.available_at + timedelta(minutes=3),
            ).result()
            is None
        )
        with pytest.raises(RuntimeError, match="owning live worker"):
            pool.submit(engine.ingest, event(4), at=event(4).bar.available_at).result()


def test_frozen_feature_source_matches_reviewed_v11():
    source = Path(__file__).parents[2] / "research/backtesting"
    expected = {
        "research_factory.py": "69bcd702452fb7151dc41680b6bcba294c8023eafef6499cb368e79b141c6d00",
        "shared_features.py": "71252b7f02f54bbc183ac1b67741b9b09597afc7ff439307a371d80c7a8d25f2",
        "strategy_v5.py": "5099f1b851abcddb680a3c9a56a28240ce268615ab08f2c8a220fda52bdcca79",
        "strategy_v6.py": "c4e08e4639c61b7f628b876e33921fd6000db729b29acce01893eac81fde67bc",
    }
    assert all(
        sha256((source / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest
        for name, digest in expected.items()
    )
