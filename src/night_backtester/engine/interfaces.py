"""Engine interfaces — contracts for VISHNU research engine adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from ..contracts.research import (
    Eligibility,
    ResearchDataset,
    ResearchOutcome,
    ResearchStrategy,
    ValidationEvidence,
)


@dataclass(frozen=True, slots=True)
class GenerationContext:
    """Context for strategy generation."""

    rng_seed: int
    timestamp: datetime
    parent_job_id: str | None
    regime_context: str
    target_count: int


@dataclass(frozen=True, slots=True)
class ScreeningResult:
    """Result of vectorized screening."""

    candidate_id: str
    fingerprint: str
    status: Eligibility
    matched_bars: int | None
    reasons: tuple[str, ...]
    engine: str
    resumed: bool = False


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """Result of detailed backtest."""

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


class StrategyGenerator(Protocol):
    """Generate unique strategy candidates."""

    def generate_batch(
        self, context: GenerationContext, memory: ResearchMemory
    ) -> Iterator[ResearchStrategy]:
        """Yield unique strategies, deduplicated against memory."""
        ...


class SharedFeatureFactory(Protocol):
    """Compute and cache shared indicator features across candidates."""

    def register_features(
        self, strategies: tuple[ResearchStrategy, ...], dataset: ResearchDataset
    ) -> None:
        """Pre-register all features needed by strategies."""
        ...

    def compute_features(self, dataset: ResearchDataset) -> dict[str, tuple[Decimal | None, ...]]:
        """Compute all registered features for dataset."""
        ...

    def get_feature(
        self, name: str, period: int, instrument: str, timeframe: str
    ) -> tuple[Decimal | None, ...]:
        """Get computed feature column."""
        ...


class ScreeningEngine(Protocol):
    """Fast vectorized screening — reject only exact no-entry predicates."""

    def screen_batch(
        self,
        candidates: tuple[ResearchStrategy, ...],
        dataset: ResearchDataset,
        feature_factory: SharedFeatureFactory,
        checkpoint_path: Path | None = None,
    ) -> Iterator[ScreeningResult]:
        """Screen candidates, yielding results one at a time."""
        ...


class BacktestingEngine(Protocol):
    """Detailed event-driven backtest with economic replay."""

    def backtest(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        screening_result: ScreeningResult,
        feature_factory: SharedFeatureFactory,
    ) -> BacktestResult:
        """Run full backtest for a screened candidate."""
        ...


class ValidationEngine(Protocol):
    """Multi-stage validation — walk-forward, Monte Carlo, stress."""

    def validate(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        backtest_result: BacktestResult,
        feature_factory: SharedFeatureFactory,
    ) -> ValidationEvidence:
        """Run all validation stages, accumulating evidence."""
        ...


class OptimizationEngine(Protocol):
    """Parameter optimization for promising candidates."""

    def optimize(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        feature_factory: SharedFeatureFactory,
        budget: int,
    ) -> OptimizationResult:
        """Optimize parameters within budget."""
        ...


class RankingEngine(Protocol):
    """Rank validated candidates for morning report."""

    def rank(
        self,
        outcomes: tuple[ResearchOutcome, ...],
        memory: ResearchMemory,
    ) -> tuple[ResearchOutcome, ...]:
        """Return top candidates sorted by composite score."""
        ...


# Abstract base classes for implementation
class BaseStrategyGenerator(ABC):
    @abstractmethod
    def generate_batch(
        self, context: GenerationContext, memory: ResearchMemory
    ) -> Iterator[ResearchStrategy]: ...


class BaseSharedFeatureFactory(ABC):
    @abstractmethod
    def register_features(
        self, strategies: tuple[ResearchStrategy, ...], dataset: ResearchDataset
    ) -> None: ...

    @abstractmethod
    def compute_features(
        self, dataset: ResearchDataset
    ) -> dict[str, tuple[Decimal | None, ...]]: ...

    @abstractmethod
    def get_feature(
        self, name: str, period: int, instrument: str, timeframe: str
    ) -> tuple[Decimal | None, ...]: ...


class BaseScreeningEngine(ABC):
    @abstractmethod
    def screen_batch(
        self,
        candidates: tuple[ResearchStrategy, ...],
        dataset: ResearchDataset,
        feature_factory: SharedFeatureFactory,
        checkpoint_path: Path | None = None,
    ) -> Iterator[ScreeningResult]: ...


class BaseBacktestingEngine(ABC):
    @abstractmethod
    def backtest(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        screening_result: ScreeningResult,
        feature_factory: SharedFeatureFactory,
    ) -> BacktestResult: ...


class BaseValidationEngine(ABC):
    @abstractmethod
    def validate(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        backtest_result: BacktestResult,
        feature_factory: SharedFeatureFactory,
    ) -> ValidationEvidence: ...


class BaseOptimizationEngine(ABC):
    @abstractmethod
    def optimize(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        feature_factory: SharedFeatureFactory,
        budget: int,
    ) -> OptimizationResult: ...


class BaseRankingEngine(ABC):
    @abstractmethod
    def rank(
        self,
        outcomes: tuple[ResearchOutcome, ...],
        memory: ResearchMemory,
    ) -> tuple[ResearchOutcome, ...]: ...


# Forward reference for ResearchMemory protocol
class ResearchMemory(Protocol):
    def fingerprint_exists(self, fingerprint_hash: str) -> bool: ...
    def get_rejection_patterns(self, stage: int | None) -> dict[str, int]: ...
    def get_outcomes_by_fingerprint(self, fingerprint_hash: str) -> list[ResearchOutcome]: ...
