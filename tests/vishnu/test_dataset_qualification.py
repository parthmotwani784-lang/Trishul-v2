"""V1 — Dataset qualification tests.

Synthetic datasets only. No historical archive access.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from validation_registry import ValidationRegistry

from research_factory import Bar
from vishnu.dataset_qualification import DatasetQualifier
from vishnu.fixtures.synthetic import make_synthetic_bars


def _bars_in_interval(base: datetime, end: datetime, timeframe: str = "M1") -> tuple[Bar, ...]:
    """Generate strictly ordered synthetic bars that exactly fill [base, end)."""
    duration = {"M1": 1, "M5": 5, "M15": 15, "H1": 60}[timeframe]
    count = int((end - base).total_seconds() // (60 * duration))
    return make_synthetic_bars(start=base, count=count, timeframe=timeframe)


def _qualify(qualifier, bars, **overrides):
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    end = base + timedelta(minutes=20)
    kwargs = dict(
        version="v",
        instrument="SYNTH",
        timeframe="M1",
        partition="research",
        start=base,
        end=end,
        availability_cutoff=end + timedelta(minutes=1),
        lineage="synthetic",
    )
    kwargs.update(overrides)
    return qualifier.qualify(bars, **kwargs)


def test_qualifies_valid_synthetic_dataset(tmp_path):
    registry = ValidationRegistry(tmp_path / "reg.sqlite")
    qualifier = DatasetQualifier(registry)
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    bars = _bars_in_interval(base, base + timedelta(minutes=20))
    result = _qualify(qualifier, bars)
    assert result.state.value == "qualified", result.rejection_reason
    assert result.identity.row_count == len(bars)
    assert len(result.identity.manifest_hash) == 64


def test_rejects_empty_dataset(tmp_path):
    registry = ValidationRegistry(tmp_path / "reg.sqlite")
    qualifier = DatasetQualifier(registry)
    result = _qualify(qualifier, ())
    assert result.state.value == "rejected"
    assert result.rejection_reason == "empty_dataset"


def test_rejects_duplicate_or_unordered_bar(tmp_path):
    registry = ValidationRegistry(tmp_path / "reg.sqlite")
    qualifier = DatasetQualifier(registry)
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    bars = tuple(
        Bar(
            event_at=base + timedelta(minutes=i),
            available_at=base + timedelta(minutes=i, seconds=30),
            open=Decimal("100"),
            high=Decimal("101"),
            low=Decimal("99"),
            close=Decimal("100"),
        )
        for i in range(5)
    )
    bars = bars + (bars[-1],)
    result = _qualify(qualifier, bars)
    assert result.state.value == "rejected"
    assert result.rejection_reason == "duplicate_or_unordered_bar"


def test_rejects_bar_outside_dataset_interval(tmp_path):
    registry = ValidationRegistry(tmp_path / "reg.sqlite")
    qualifier = DatasetQualifier(registry)
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    # Bars start at 00:00 but declared interval starts at 00:10.
    bars = _bars_in_interval(base, base + timedelta(minutes=20))
    result = _qualify(
        qualifier,
        bars,
        start=base + timedelta(minutes=10),
        end=base + timedelta(minutes=30),
        availability_cutoff=base + timedelta(minutes=31),
    )
    assert result.state.value == "rejected"
    assert result.rejection_reason == "bar_outside_dataset_interval"


def test_chronology_partitions_strict_boundaries():
    qualifier = DatasetQualifier(ValidationRegistry.__new__(ValidationRegistry))
    parts = qualifier.chronology_parts(
        [
            (datetime(2026, 1, 1, 0, i, tzinfo=UTC), datetime(2026, 1, 1, 0, i + 1, tzinfo=UTC))
            for i in range(10)
        ],
        train_end=datetime(2026, 1, 1, 0, 4, tzinfo=UTC),
        validation_end=datetime(2026, 1, 1, 0, 7, tzinfo=UTC),
        test_start=datetime(2026, 1, 1, 0, 9, tzinfo=UTC),
    )
    assert parts["train"] and parts["validation"] and parts["test"]
    assert "purged" in parts


def test_chronology_partitions_rejects_nonchronological():
    qualifier = DatasetQualifier(ValidationRegistry.__new__(ValidationRegistry))
    with pytest.raises(ValueError):
        qualifier.chronology_parts(
            [],
            train_end=datetime(2026, 1, 1, 0, 7, tzinfo=UTC),
            validation_end=datetime(2026, 1, 1, 0, 4, tzinfo=UTC),
            test_start=datetime(2026, 1, 1, 0, 9, tzinfo=UTC),
        )
