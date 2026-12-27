"""VISHNU synthetic research fixtures.

Only small, deterministic, disposable synthetic datasets are produced here.
No historical archive is accessed, scanned, or modified.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

from research_factory import Bar, Dataset


def utc(minute_of_day: int, *, day: int = 1, month: int = 1, year: int = 2026) -> datetime:
    """Return a deterministic UTC timestamp (second-aligned)."""
    return datetime(year, month, day, 0, minute_of_day, 0, tzinfo=UTC)


def make_synthetic_bars(
    *,
    instrument: str = "SYNTH",
    timeframe: str = "M1",
    start: datetime | None = None,
    count: int = 120,
    seed_close: Decimal = Decimal("100.00"),
    step: Decimal = Decimal("0.05"),
    volume_kind: Literal["real", "tick"] = "real",
    timestamp_basis: Literal["synthetic_event", "bar_open"] = "synthetic_event",
) -> tuple[Bar, ...]:
    """Generate a small, strictly ordered, causal synthetic bar stream.

    Default timestamps are abstract synthetic completed events, followed by a
    one-minute availability delay, preserving frozen V11's fixture convention.
    They are not market bar-open timestamps. Explicit bar_open fixtures become
    available at their close; contiguous such bars expose V11's strict
    availability-before-next-event limitation and cannot qualify through V11.
    """
    if start is None:
        start = utc(0)
    if not 1 <= count <= 10_000:
        raise ValueError("synthetic bar count must be bounded")
    duration = {"M1": 1, "M5": 5, "M15": 15, "H1": 60}[timeframe]
    bars: list[Bar] = []
    close = seed_close
    for index in range(count):
        event_at = start + timedelta(minutes=duration * index)
        if timestamp_basis not in {"synthetic_event", "bar_open"}:
            raise ValueError("explicit supported timestamp basis required")
        available_at = event_at + timedelta(
            minutes=duration if timestamp_basis == "bar_open" else 1
        )
        open_price = close
        close = close + step
        high = max(open_price, close) + Decimal("0.02")
        low = min(open_price, close) - Decimal("0.02")
        bars.append(
            Bar(
                event_at=event_at,
                available_at=available_at,
                open=open_price,
                high=high,
                low=low,
                close=close,
                timeframe=timeframe,
                volume=Decimal(1000 + index),
                volume_kind=volume_kind,
            )
        )
    return tuple(bars)


def make_synthetic_dataset(
    *,
    version: str = "synthetic-v1",
    instrument: str = "SYNTH",
    timeframe: str = "M1",
    start: datetime | None = None,
    count: int = 120,
    partition: Literal["research", "validation", "holdout"] = "research",
    lineage: str = "synthetic",
    availability_offset_minutes: int = 1,
    seed_close: Decimal = Decimal("100.00"),
    step: Decimal = Decimal("0.05"),
    volume_kind: Literal["real", "tick"] = "real",
) -> Dataset:
    """Build a :class:`research_factory.Dataset` over a synthetic bar stream.

    This is declared metadata only. DatasetQualifier binds the actual payload
    and provenance into an immutable manifest when qualification is requested.
    """
    if start is None:
        start = utc(0)
    bars = make_synthetic_bars(
        instrument=instrument,
        timeframe=timeframe,
        start=start,
        count=count,
        seed_close=seed_close,
        step=step,
        volume_kind=volume_kind,
    )
    end = start + timedelta(minutes={"M1": 1, "M5": 5, "M15": 15, "H1": 60}[timeframe] * count)
    availability_cutoff = bars[-1].available_at + timedelta(minutes=availability_offset_minutes)
    return Dataset(
        version=version,
        instrument=instrument,
        timeframe=timeframe,
        partition=partition,
        start=start,
        end=end,
        availability_cutoff=availability_cutoff,
        lineage=lineage,
    )
