"""Research-only executable bar strategies and an offline continuous runtime.

No approval, authorization, broker or financial authority is implied by a signal.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from research_factory import Bar, Dataset


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


@dataclass(frozen=True)
class ExecutableStrategy:
    name: str
    version: int
    instrument: str
    timeframe: str
    mode: Literal["momentum", "mean_reversion"]
    period: int
    threshold: Decimal
    stop_distance: Decimal
    take_distance: Decimal
    quantity: Decimal
    provenance: str

    def __post_init__(self):
        if not self.name or not self.instrument or not self.timeframe or not self.provenance:
            raise ValueError("strategy identity and provenance required")
        if self.version < 1 or not 2 <= self.period <= 64:
            raise ValueError("unsupported version or warm-up")
        if self.mode not in {"momentum", "mean_reversion"}:
            raise ValueError("unsupported strategy component")
        if (
            any(
                not isinstance(v, Decimal) or not v.is_finite() or v <= 0
                for v in (self.stop_distance, self.take_distance, self.quantity)
            )
            or not self.threshold.is_finite()
            or self.threshold < 0
        ):
            raise ValueError("invalid strategy financial proposal")

    @property
    def configuration_digest(self) -> str:
        return digest(self.__dict__)

    @property
    def identity(self) -> str:
        return digest((self.name, self.version, self.configuration_digest))


@dataclass(frozen=True)
class Signal:
    id: str
    strategy_id: str
    strategy_version: int
    instrument: str
    action: Literal["buy", "sell", "close"]
    event_id: str
    event_at: datetime
    generated_at: datetime
    reference_price: Decimal
    stop: Decimal | None
    take: Decimal | None
    quantity_proposal: Decimal | None
    expires_at: datetime
    feature_state: str
    reason: str


@dataclass(frozen=True)
class Approval:
    strategy_id: str
    configuration_digest: str
    reviewer: str
    evidence_digest: str
    deployment: Literal["shadow", "active", "suspended"]

    def __post_init__(self):
        if not all(
            (self.strategy_id, self.configuration_digest, self.reviewer, self.evidence_digest)
        ):
            raise ValueError("independent approval evidence required")


class CandidateRegistry:
    """In-memory research records; feedback cannot contain sealed holdout results."""

    def __init__(self):
        self.records: dict[str, ExecutableStrategy] = {}
        self.feedback: list[tuple[str, str]] = []

    def add(self, strategy: ExecutableStrategy):
        prior = self.records.get(strategy.identity)
        if prior is not None and prior != strategy:
            raise ValueError("candidate identity conflict")
        self.records[strategy.identity] = strategy
        return strategy.identity

    def reject(self, strategy_id: str, reason: str):
        if strategy_id not in self.records or not reason or "holdout" in reason.lower():
            raise ValueError("invalid research feedback")
        self.feedback.append((strategy_id, reason))


class FeatureStream:
    """One bounded causal rolling mean per instrument/timeframe/period."""

    def __init__(self, period: int):
        if not 2 <= period <= 4096:
            raise ValueError("unsupported period")
        self.period = period
        self.values: deque[Decimal] = deque(maxlen=period)
        self.total = Decimal(0)
        self.last_key: tuple[datetime, datetime] | None = None
        self.last_bar: Bar | None = None

    def update(self, bar: Bar):
        key = (bar.available_at, bar.event_at)
        if self.last_key is not None:
            if key == self.last_key and bar == self.last_bar:
                return self.mean
            if key <= self.last_key:
                raise ValueError("out-of-order or conflicting market event")
        if len(self.values) == self.period:
            self.total -= self.values[0]
        self.values.append(bar.close)
        self.total += bar.close
        self.last_key, self.last_bar = key, bar
        return self.mean

    @property
    def mean(self) -> Decimal | None:
        return self.total / self.period if len(self.values) == self.period else None


class StrategyRuntime:
    """Preloaded offline evaluator. It never queries research or validation services."""

    def __init__(self, strategies: tuple[ExecutableStrategy, ...], approvals: tuple[Approval, ...]):
        approved = {a.strategy_id: a for a in approvals}
        if len(approved) != len(approvals) or len({s.identity for s in strategies}) != len(
            strategies
        ):
            raise ValueError("duplicate deployment identity")
        self.strategies = {}
        for strategy in strategies:
            record = approved.get(strategy.identity)
            if record is None or record.configuration_digest != strategy.configuration_digest:
                raise PermissionError("unapproved or changed strategy")
            self.strategies[strategy.identity] = (strategy, record)
        self.features: dict[tuple[str, str, int], FeatureStream] = {}
        self.positions: dict[str, str] = {}
        self.signals: list[Signal] = []
        self.last_event: dict[tuple[str, str], tuple[datetime, datetime, Bar]] = {}

    def on_bar(self, instrument: str, timeframe: str, bar: Bar) -> tuple[Signal, ...]:
        scope = (instrument, timeframe)
        prior = self.last_event.get(scope)
        key = (bar.available_at, bar.event_at)
        if prior is not None:
            if key == prior[:2] and bar == prior[2]:
                return ()
            if key <= prior[:2]:
                raise ValueError("stale or conflicting market event")
        if bar.available_at < bar.event_at:
            raise ValueError("forming candle is not a completed event")
        staged = []
        means = {}
        for strategy, record in self.strategies.values():
            if (
                strategy.instrument,
                strategy.timeframe,
            ) != scope or record.deployment == "suspended":
                continue
            feature_key = (instrument, timeframe, strategy.period)
            if feature_key not in means:
                stream = self.features.setdefault(feature_key, FeatureStream(strategy.period))
                means[feature_key] = stream.update(bar)
            mean = means[feature_key]
            if mean is None:
                continue
            difference = bar.close - mean
            desired = (
                "buy"
                if difference > strategy.threshold
                else "sell"
                if difference < -strategy.threshold
                else None
            )
            if strategy.mode == "mean_reversion":
                desired = "sell" if desired == "buy" else "buy" if desired == "sell" else None
            prior_side = self.positions.get(strategy.identity)
            action = None
            if prior_side and desired != prior_side:
                action = "close"
            elif desired and not prior_side:
                action = desired
            if action is None:
                continue
            event_id = digest((scope, key, bar.model_dump(mode="json")))
            state_id = digest((feature_key, tuple(self.features[feature_key].values), key))
            stop = (
                bar.close - strategy.stop_distance
                if action == "buy"
                else bar.close + strategy.stop_distance
                if action == "sell"
                else None
            )
            take = (
                bar.close + strategy.take_distance
                if action == "buy"
                else bar.close - strategy.take_distance
                if action == "sell"
                else None
            )
            signal = Signal(
                digest((strategy.identity, event_id, action)),
                strategy.identity,
                strategy.version,
                instrument,
                action,
                event_id,
                bar.event_at,
                bar.available_at,
                bar.close,
                stop,
                take,
                strategy.quantity if action != "close" else None,
                bar.available_at + timedelta(minutes=3),
                state_id,
                f"completed_bar_{strategy.mode}",
            )
            staged.append((signal, record))
            self.positions[strategy.identity] = desired if action != "close" else ""
        self.last_event[scope] = (*key, bar)
        emitted = tuple(signal for signal, record in staged if record.deployment == "active")
        self.signals.extend(emitted)
        return emitted


def rule_candidates(*, name: str, instrument: str, timeframe: str, modes, periods, limit: int = 32):
    """Bounded generation requires no historical-data service."""
    if not 1 <= limit <= 128:
        raise ValueError("invalid search limit")
    count = 0
    for mode in modes:
        for period in periods:
            count += 1
            if count > limit:
                raise ValueError("search limit exceeded")
            yield ExecutableStrategy(
                name,
                1,
                instrument,
                timeframe,
                mode,
                period,
                Decimal("0.05"),
                Decimal("10"),
                Decimal("20"),
                Decimal("0.1"),
                "synthetic_rule",
            )


def calibrated_candidate(dataset: Dataset, bars: tuple[Bar, ...], *, name: str):
    """Synthetic discovery from authorized research bars only; no holdout access."""
    if dataset.partition != "research" or not 3 <= len(bars) <= 128:
        raise PermissionError("bounded research partition required")
    if any(
        not dataset.start <= b.event_at < dataset.end
        or b.available_at > dataset.availability_cutoff
        for b in bars
    ):
        raise ValueError("bar outside authorized research interval")
    changes = tuple(abs(bars[i].close - bars[i - 1].close) for i in range(1, len(bars)))
    threshold = sum(changes, Decimal(0)) / len(changes) / 2
    return ExecutableStrategy(
        name,
        1,
        dataset.instrument,
        dataset.timeframe,
        "momentum",
        2,
        threshold,
        Decimal("10"),
        Decimal("20"),
        Decimal("0.1"),
        f"synthetic_calibration:{dataset.version}:{dataset.lineage}",
    )
