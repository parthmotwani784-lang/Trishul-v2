"""Night Backtester research contracts — no execution authority."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal, Self
from uuid import uuid7

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Partition(StrEnum):
    RESEARCH = "research"
    VALIDATION = "validation"
    HOLDOUT = "holdout"


class ComputeProvider(StrEnum):
    LOCAL = "local"
    KAGGLE_CPU = "kaggle_cpu"
    KAGGLE_GPU = "kaggle_gpu"
    VPS = "vps"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RECOVERED = "recovered"


class Eligibility(StrEnum):
    SCREENED = "screened"
    REJECTED = "rejected"
    DEFERRED = "deferred"
    AWAITING_REVIEW = "awaiting_independent_review"
    VALIDATED = "validated"


@dataclass(frozen=True, slots=True)
class ResearchBar:
    """Single market bar with causal ordering guarantees."""

    event_at: datetime
    available_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    timeframe: str
    volume: Decimal | None = None
    volume_kind: Literal["real", "tick"] | None = None


@dataclass(frozen=True, slots=True)
class SessionGap:
    """Declared closed-market span between consecutive bars."""

    previous_at: datetime
    next_at: datetime
    reason: str


class ResearchDataset(BaseModel):
    """Immutable research dataset descriptor."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(min_length=1)
    instrument: str = Field(min_length=1)
    timeframe: str = Field(min_length=1)
    partition: Partition
    start: datetime
    end: datetime
    availability_cutoff: datetime
    lineage: str = Field(min_length=1)
    manifest_hash: str = Field(min_length=64, max_length=64)
    bars: tuple[ResearchBar, ...] = ()
    session_gaps: tuple[SessionGap, ...] = ()
    decision_start: int = 0

    @model_validator(mode="after")
    def validate_dataset(self) -> Self:
        if any(
            t.utcoffset() != timedelta(0) for t in (self.start, self.end, self.availability_cutoff)
        ):
            raise ValueError("UTC required")
        if self.start >= self.end:
            raise ValueError("invalid dataset interval")
        if self.availability_cutoff < self.end:
            raise ValueError("availability cutoff must be after dataset end")
        if len(self.manifest_hash) != 64 or any(
            c not in "0123456789abcdef" for c in self.manifest_hash
        ):
            raise ValueError("manifest_hash must be SHA-256 hex")
        if self.bars and not (0 <= self.decision_start < len(self.bars)):
            raise ValueError("decision_start must be within bars range")
        return self


class ResearchStrategy(BaseModel):
    """Immutable strategy specification with content-addressed identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    instrument: str = Field(min_length=1)
    timeframe: str = Field(min_length=1)
    components: tuple[tuple[str, str], ...]  # (indicator_name, param_set) pairs
    indicators: tuple[str, ...] = ()
    regime_filters: tuple[str, ...] = ()
    risk_configuration: str = Field(min_length=1)
    lineage: str = Field(min_length=1)
    generator: Literal["rule", "data"] = "rule"
    required_features: tuple[str, ...] = ()
    resolution: Literal["bar", "tick"] = "bar"

    @model_validator(mode="after")
    def canonical(self) -> Self:
        if (
            not self.instrument
            or not self.timeframe
            or not self.risk_configuration
            or not self.lineage
        ):
            raise ValueError("canonical fields required")
        if tuple(sorted(set(self.components))) != self.components:
            raise ValueError("components must be sorted unique")
        if tuple(sorted(set(self.required_features))) != self.required_features:
            raise ValueError("required_features must be sorted unique")
        return self

    @property
    def fingerprint(self) -> str:
        """Content-addressed SHA-256 of executable logic + parameters."""
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return sha256(payload.encode()).hexdigest()

    @property
    def identity(self) -> str:
        """Time-ordered unique identity including fingerprint."""
        return f"{uuid7()}-{self.fingerprint[:16]}"


class ResearchJob(BaseModel):
    """Single research job specification — idempotent by design."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: str = Field(min_length=1)  # Deterministic: sha256(strategy + dataset + config)
    strategy: ResearchStrategy
    dataset: ResearchDataset
    config_hash: str = Field(min_length=64, max_length=64)
    priority: int = Field(default=0, ge=0)
    max_retries: int = Field(default=2, ge=0)
    timeout_seconds: int = Field(default=3600, gt=0)
    provider: ComputeProvider = ComputeProvider.LOCAL

    @model_validator(mode="after")
    def validate_job_id(self) -> Self:
        if len(self.job_id) != 64 or any(c not in "0123456789abcdef" for c in self.job_id):
            raise ValueError("job_id must be SHA-256 hex")
        # Verify job_id is deterministic
        expected = sha256(
            json.dumps(
                {
                    "strategy": self.strategy.model_dump(mode="json"),
                    "dataset": self.dataset.model_dump(mode="json"),
                    "config": self.config_hash,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        if self.job_id != expected:
            raise ValueError("job_id must be deterministic hash of strategy+dataset+config")
        return self


@dataclass(frozen=True, slots=True)
class BacktestMetrics:
    """Core backtest metrics — no P&L claims without validation."""

    net_profit: Decimal
    max_equity_drawdown: Decimal
    profit_factor: Decimal | None
    win_rate: Decimal | None
    expectancy: Decimal | None
    sharpe: Decimal | None
    sortino: Decimal | None
    total_trades: int
    max_consecutive_wins: int
    max_consecutive_losses: int
    recovery_factor: Decimal | None
    market_exposure: Decimal | None


@dataclass(frozen=True, slots=True)
class ValidationStageResult:
    stage: int
    name: str
    passed: bool
    details: Mapping[str, object]
    timestamp: datetime


@dataclass(frozen=True, slots=True)
class ValidationEvidence:
    """Accumulated validation evidence across stages."""

    strategy_fingerprint: str
    dataset_hash: str
    stages: tuple[ValidationStageResult, ...]
    started_at: datetime
    completed_at: datetime | None = None
    rejected_at_stage: int | None = None
    rejection_reason: str | None = None

    @property
    def passed(self) -> bool:
        return all(s.passed for s in self.stages) and self.rejected_at_stage is None


@dataclass(frozen=True, slots=True)
class ResearchOutcome:
    """Outcome of a single research job — no promotion."""

    job_id: str
    strategy_fingerprint: str
    dataset_hash: str
    status: Eligibility
    strategy: ResearchStrategy | None = None  # Optional strategy for reporting
    backtest_metrics: BacktestMetrics | None = None
    validation: ValidationEvidence | None = None
    screening_result: Mapping[str, object] | None = None
    economic_replay: Mapping[str, object] | None = None
    compute_seconds: float = 0.0
    provider: ComputeProvider = ComputeProvider.LOCAL
    checkpoint_hash: str | None = None
    completed_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    reasons: tuple[str, ...] = ()
    resumed: bool = False


class ProviderCapacity(BaseModel):
    """Compute provider capacity report."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: ComputeProvider
    cpu_cores: int
    ram_gb: float
    max_session_hours: float
    available: bool
    estimated_combos_per_hour: int


@dataclass(frozen=True, slots=True)
class ScreeningResult:
    """Result of vectorized screening pass."""

    candidate_id: str
    fingerprint: str
    status: Eligibility
    matched_bars: int | None
    reasons: tuple[str, ...]
    engine: str
    resumed: bool = False


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """Result of detailed economic replay."""

    candidate_id: str
    status: Eligibility
    net_profit: Decimal
    max_drawdown: Decimal
    profit_factor: Decimal | None
    sharpe: Decimal | None
    total_trades: int
    equity_curve_hash: str | None
    trades_hash: str | None
    compute_seconds: float


@dataclass(frozen=True, slots=True)
class OptimizationResult:
    """Result of parameter optimization."""

    base_fingerprint: str
    pareto_configs: tuple[ResearchStrategy, ...]
    best_sharpe: Decimal
    best_drawdown: Decimal
    evaluations: int


class MorningReport(BaseModel):
    """Morning intelligence report — zero candidates is valid."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    report_id: str = Field(min_length=1)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    period_start: datetime
    period_end: datetime
    candidates_generated: int
    candidates_tested: int
    duplicates_avoided: int
    best_candidates: tuple[ResearchOutcome, ...] = ()
    all_outcomes: tuple[ResearchOutcome, ...] = ()
    total_compute_seconds: float
    stage_durations: Mapping[str, float]
    rejection_summary: Mapping[str, int]
    compute_provider: str
    kaggle_quota_remaining: float | None
    next_cycle_suggested: bool

    @property
    def has_candidates(self) -> bool:
        return len(self.best_candidates) > 0

    @property
    def validated(self) -> int:
        return sum(1 for o in self.all_outcomes if o.status == Eligibility.VALIDATED)
