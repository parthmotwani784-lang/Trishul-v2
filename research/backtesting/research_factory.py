"""Offline synthetic research primitives. No promotion or execution authority."""

from __future__ import annotations

import hashlib
import itertools
import json
import random
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Boundary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Dataset(Boundary):
    version: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    timeframe: str = Field(min_length=1)
    partition: Literal["research", "validation", "holdout"]
    start: datetime
    end: datetime
    availability_cutoff: datetime
    lineage: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid(self):
        if any(
            t.utcoffset() != timedelta(0) for t in (self.start, self.end, self.availability_cutoff)
        ):
            raise ValueError("UTC required")
        if self.start >= self.end:
            raise ValueError("invalid dataset interval")
        return self


class Bar(Boundary):
    event_at: datetime
    available_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    timeframe: str | None = None
    volume: Decimal | None = None
    volume_kind: Literal["real", "tick"] | None = None

    @model_validator(mode="after")
    def valid(self):
        if any(t.utcoffset() != timedelta(0) for t in (self.event_at, self.available_at)):
            raise ValueError("UTC required")
        if (
            self.available_at < self.event_at
            or not all(
                x.is_finite() and x > 0 for x in (self.open, self.high, self.low, self.close)
            )
            or not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high
            or (self.volume is None) != (self.volume_kind is None)
            or (self.volume is not None and (not self.volume.is_finite() or self.volume < 0))
            or (self.timeframe is not None and self.timeframe not in {"M1", "M5", "M15", "H1"})
        ):
            raise ValueError("invalid bar")
        return self


@dataclass(frozen=True)
class SessionGap:
    """Declared closed-market span between two consecutive source bar opens."""

    previous_at: datetime
    next_at: datetime
    reason: str

    def __post_init__(self):
        if (
            self.previous_at.utcoffset() != timedelta(0)
            or self.next_at.utcoffset() != timedelta(0)
            or self.previous_at >= self.next_at
            or self.reason != "market_closed"
        ):
            raise ValueError("invalid explicit market-session gap")


class DataView(Protocol):
    def bars(
        self, dataset: Dataset, *, batch_size: int, session_gaps: tuple[SessionGap, ...] = ()
    ) -> Iterator[tuple[Bar, ...]]: ...


class ParquetResearchView:
    """Read one explicitly supplied synthetic research file in bounded Arrow batches."""

    def __init__(self, path, *, max_rows: int = 10000):
        self.path = path
        self.max_rows = max_rows

    def bars(
        self, dataset: Dataset, *, batch_size: int, session_gaps: tuple[SessionGap, ...] = ()
    ) -> Iterator[tuple[Bar, ...]]:
        if dataset.partition != "research":
            raise PermissionError("Vishnu research view is research-only")
        if not 1 <= batch_size <= 4096:
            raise ValueError("invalid batch size")
        import pyarrow.parquet as pq

        parquet = pq.ParquetFile(self.path)
        if parquet.metadata.num_rows > self.max_rows:
            raise ValueError("synthetic fixture exceeds row bound")
        names = set(parquet.schema_arrow.names)
        if ("volume" in names) != ("volume_kind" in names):
            raise ValueError("volume provenance columns must be paired")
        columns = ["event_at", "available_at", "open", "high", "low", "close"]
        if "timeframe" in names:
            columns.append("timeframe")
        if "volume" in names:
            columns.extend(("volume", "volume_kind"))
        last = None
        unset_volume_kind = object()
        source_volume_kind = unset_volume_kind
        last_selected_event = None
        duration_minutes = {"M1": 1, "M5": 5, "M15": 15, "H1": 60}.get(dataset.timeframe)
        gaps = {(gap.previous_at, gap.next_at) for gap in session_gaps}
        if len(gaps) != len(session_gaps) or len(gaps) > 64:
            raise ValueError("duplicate or unbounded market-session gaps")
        for batch in parquet.iter_batches(
            batch_size=batch_size,
            columns=columns,
        ):
            selected = []
            for row in batch.to_pylist():
                bar = Bar.model_validate(row)
                if bar.timeframe is not None and bar.timeframe != dataset.timeframe:
                    raise ValueError("bar timeframe disagrees with dataset")
                key = (bar.available_at, bar.event_at)
                if last is not None and key <= last:
                    raise ValueError("bar order must be strict")
                last = key
                if (
                    dataset.start <= bar.event_at < dataset.end
                    and bar.available_at <= dataset.availability_cutoff
                ):
                    if source_volume_kind is unset_volume_kind:
                        source_volume_kind = bar.volume_kind
                    elif bar.volume_kind != source_volume_kind:
                        raise ValueError("mixed volume provenance in dataset")
                    if (
                        duration_minutes is not None
                        and last_selected_event is not None
                        and bar.event_at - last_selected_event
                        != timedelta(minutes=duration_minutes)
                        and (
                            bar.event_at - last_selected_event
                            <= timedelta(minutes=duration_minutes)
                            or (bar.event_at - last_selected_event)
                            % timedelta(minutes=duration_minutes)
                            != timedelta(0)
                            or (last_selected_event, bar.event_at) not in gaps
                        )
                    ):
                        raise ValueError("missing or mixed dataset timeframe interval")
                    last_selected_event = bar.event_at
                    selected.append(bar)
            if selected:
                yield tuple(selected)


class Strategy(Boundary):
    version: int = 1
    generator: Literal["rule", "data"]
    components: tuple[tuple[str, str], ...]
    instrument: str
    timeframe: str
    required_features: tuple[str, ...] = ()
    resolution: Literal["bar", "tick"] = "bar"
    risk_configuration: str
    lineage: str

    @model_validator(mode="after")
    def canonical(self):
        if (
            not self.instrument
            or not self.timeframe
            or not self.risk_configuration
            or not self.lineage
            or tuple(sorted(set(self.components))) != self.components
            or tuple(sorted(set(self.required_features))) != self.required_features
        ):
            raise ValueError("canonical sorted unique strategy fields required")
        return self

    @property
    def id(self):
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode()).hexdigest()


def combinations(
    options: Mapping[str, tuple[str, ...]], *, instrument: str, timeframe: str, compatible
) -> Iterator[Strategy]:
    """Lazily enumerate a rule-only configuration without opening a dataset."""
    names = tuple(sorted(options))
    if not names or any(not options[name] for name in names):
        raise ValueError("nonempty options required")
    for values in itertools.product(*(tuple(dict.fromkeys(options[name])) for name in names)):
        components = tuple(zip(names, values, strict=True))
        candidate = Strategy(
            generator="rule",
            components=components,
            instrument=instrument,
            timeframe=timeframe,
            risk_configuration="synthetic",
            lineage="rule",
        )
        if compatible(candidate):
            yield candidate


@dataclass(frozen=True)
class FeatureKey:
    instrument: str
    timeframe: str
    dataset_version: str
    lineage: str
    partition: str
    implementation: str
    parameters: tuple[tuple[str, str], ...]
    start: datetime
    end: datetime
    availability_cutoff: datetime


def feature_key(dataset: Dataset, implementation: str, parameters: Mapping[str, str]) -> FeatureKey:
    return FeatureKey(
        dataset.instrument,
        dataset.timeframe,
        dataset.version,
        dataset.lineage,
        dataset.partition,
        implementation,
        tuple(sorted(parameters.items())),
        dataset.start,
        dataset.end,
        dataset.availability_cutoff,
    )


def features(bars: Iterable[Bar], *, period: int) -> Iterator[dict]:
    """Causal close return, rolling mean and mean absolute change."""
    if not 2 <= period <= 256:
        raise ValueError("bounded period required")
    window: list[Decimal] = []
    previous = None
    last_time = None
    with localcontext() as context:
        context.prec = 80
        for bar in bars:
            bar = Bar.model_validate(bar)
            key = (bar.available_at, bar.event_at)
            if last_time is not None and key <= last_time:
                raise ValueError("features require strictly ordered available bars")
            last_time = key
            change = None if previous is None else bar.close - previous
            rate = None if previous is None else change / previous
            window.append(bar.close)
            if len(window) > period:
                window.pop(0)
            average = sum(window, Decimal(0)) / period if len(window) == period else None
            volatility = (
                (
                    sum((abs(window[i] - window[i - 1]) for i in range(1, period)), Decimal(0))
                    / (period - 1)
                )
                if len(window) == period
                else None
            )
            yield {
                "available_at": bar.available_at,
                "return": rate,
                "mean": average,
                "mean_absolute_change": volatility,
            }
            previous = bar.close


class Registry:
    """Research-only in-memory registry. A reviewed durable registry is a separate gate."""

    def __init__(self):
        self.records = {}

    def add(self, strategy: Strategy, dataset: Dataset):
        if dataset.partition != "research":
            raise PermissionError("candidate generation cannot read holdout")
        if (strategy.instrument, strategy.timeframe) != (dataset.instrument, dataset.timeframe):
            raise ValueError("dataset scope mismatch")
        record = (strategy, dataset)
        old = self.records.get(strategy.id)
        if old is not None and old != record:
            raise ValueError("identity already associated with different lineage")
        self.records[strategy.id] = record
        return strategy.id


def screen(
    strategy: Strategy,
    closes: tuple[Decimal, ...],
    *,
    cost: Decimal,
    minimum_return: Decimal,
    minimum_trades: int,
) -> dict:
    """Synthetic buy-and-hold proxy for compatible bar candidates only."""
    if (
        strategy.resolution == "tick"
        or strategy.required_features
        or ("screen_model", "buy_hold") not in strategy.components
    ):
        return {"status": "deferred", "reason": "screening_model_unsupported"}
    if len(closes) < 2 or cost < 0 or any(not x.is_finite() or x <= 0 for x in closes):
        return {"status": "deferred", "reason": "insufficient_or_invalid_data"}
    with localcontext() as context:
        context.prec = 80
        returns = tuple((x / closes[0] - 1) - cost for x in closes)
        peak = returns[0]
        dd = Decimal(0)
        for value in returns:
            peak = max(peak, value)
            dd = max(dd, peak - value)
        score = returns[-1]
    reasons = []
    if score < minimum_return:
        reasons.append("return_below_threshold")
    if 1 < minimum_trades:
        reasons.append("frequency_below_threshold")
    return {
        "status": "rejected" if reasons else "screened",
        "score": score,
        "drawdown": dd,
        "trades": 1,
        "reasons": reasons,
    }


def partitions(
    samples: Iterable[tuple[datetime, datetime]],
    train_end: datetime,
    validation_end: datetime,
    test_start: datetime,
):
    """Purge observations crossing boundaries and embargo until test_start."""
    if not train_end < validation_end < test_start:
        raise ValueError("strict chronological boundaries required")
    out = {"train": [], "validation": [], "test": [], "purged": []}
    for start, end in samples:
        if end <= start:
            raise ValueError("invalid observation interval")
        bucket = (
            "train"
            if end <= train_end
            else "validation"
            if start >= train_end and end <= validation_end
            else "test"
            if start >= test_start
            else "purged"
        )
        out[bucket].append((start, end))
    return out


def walk_forward(count: int, *, train: int, test: int, step: int, anchored: bool):
    if min(count, train, test, step) <= 0:
        raise ValueError("positive windows required")
    end = train
    while end + test <= count:
        yield (0 if anchored else end - train, end, end + test)
        end += step


def bootstrap_blocks(values: tuple[Decimal, ...], *, block: int, samples: int, seed: int):
    if not values or not 1 <= block <= len(values) or not 1 <= samples <= 100:
        raise ValueError("bounded synthetic bootstrap required")
    rng = random.Random(seed)
    out = []
    for _ in range(samples):
        result = []
        while len(result) < len(values):
            start = rng.randrange(len(values) - block + 1)
            result.extend(values[start : start + block])
        out.append(tuple(result[: len(values)]))
    return tuple(out)


def trade_metrics(profits: tuple[Decimal, ...]):
    wins = [p for p in profits if p > 0]
    losses = [p for p in profits if p < 0]
    gross_profit = sum(wins, Decimal(0))
    gross_loss = -sum(losses, Decimal(0))
    with localcontext() as context:
        context.prec = 80
        return {
            "gross_profit": gross_profit,
            "gross_loss": gross_loss,
            "profit_factor": gross_profit / gross_loss if gross_loss else None,
            "win_rate": Decimal(len(wins)) / len(profits) if profits else None,
            "expectancy": sum(profits, Decimal(0)) / len(profits) if profits else None,
            "average_win": gross_profit / len(wins) if wins else None,
            "average_loss": gross_loss / len(losses) if losses else None,
        }


def screen_batch(candidates, closes, *, cost, minimum_return, minimum_trades, batch_limit=32):
    """Evaluate a bounded batch and rank only supported preliminary results."""
    if not 1 <= batch_limit <= 128:
        raise ValueError("bounded batch required")
    batch = tuple(itertools.islice(iter(candidates), batch_limit + 1))
    if len(batch) > batch_limit:
        raise ValueError("candidate batch exceeds limit")
    results = [
        (
            candidate.id,
            screen(
                candidate,
                closes,
                cost=cost,
                minimum_return=minimum_return,
                minimum_trades=minimum_trades,
            ),
        )
        for candidate in batch
    ]
    return sorted(
        results,
        key=lambda row: (row[1]["status"] != "screened", -row[1].get("score", Decimal(0)), row[0]),
    )


def sensitivity(configurations, evaluate, *, limit=32):
    """Run a predeclared bounded synthetic parameter set and preserve every result."""
    if not 1 <= limit <= 128:
        raise ValueError("invalid bound")
    items = tuple(itertools.islice(iter(configurations), limit + 1))
    if len(items) > limit:
        raise ValueError("configuration bound exceeded")
    return tuple((item, evaluate(item)) for item in items)


def return_ratios(returns: tuple[Decimal, ...], *, periods_per_year: int, target=Decimal(0)):
    """Sample Sharpe and target downside Sortino; undefined samples yield None."""
    if len(returns) < 2 or periods_per_year <= 0:
        return {"sharpe": None, "sortino": None}
    with localcontext() as context:
        context.prec = 80
        excess = [r - target for r in returns]
        mean = sum(excess, Decimal(0)) / len(excess)
        variance = sum(((x - mean) ** 2 for x in excess), Decimal(0)) / (len(excess) - 1)
        downside = sum((min(Decimal(0), x) ** 2 for x in excess), Decimal(0)) / len(excess)
        annual = Decimal(periods_per_year).sqrt()
        return {
            "sharpe": mean / variance.sqrt() * annual if variance else None,
            "sortino": mean / downside.sqrt() * annual if downside else None,
        }


def discover_mock(dataset: Dataset, bars: Iterable[Bar]) -> Strategy:
    """Deterministic synthetic discovery marker; does not infer tradable rules."""
    if dataset.partition != "research":
        raise PermissionError("discovery is restricted to research")
    count = 0
    for bar in bars:
        if (
            not dataset.start <= bar.event_at < dataset.end
            or bar.available_at > dataset.availability_cutoff
        ):
            raise ValueError("bar is outside the authorized research view")
        count += 1
        if count > 10000:
            raise ValueError("discovery fixture bound exceeded")
    if not count:
        raise ValueError("discovery needs input")
    return Strategy(
        generator="data",
        components=(("mock", "observation_only"),),
        instrument=dataset.instrument,
        timeframe=dataset.timeframe,
        resolution="bar",
        risk_configuration="synthetic",
        lineage=dataset.version + ":" + dataset.lineage,
    )
