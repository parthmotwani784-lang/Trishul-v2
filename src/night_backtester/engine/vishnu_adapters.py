"""Adapters wrapping Codex V10 research prototypes behind Night Backtester interfaces.

These adapters are thin: they translate Night Backtester contracts to the
Vishnu research prototypes (research_factory, strategy_v6, shared_features,
scalable_screen, validation_v8, research_job) without duplicating any engine
logic. The prototypes remain the single source of research semantics; a real
V10.1 unified research-job interface can replace these adapters without
touching the orchestrator.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..contracts.checkpoint import PipelinePhase
from ..contracts.research import (
    Eligibility,
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ResearchStrategy,
    ValidationEvidence,
    Eligibility as _Eligibility,
)
from .interfaces import (
    BacktestResult,
    BaseBacktestingEngine,
    BaseOptimizationEngine,
    BaseRankingEngine,
    BaseScreeningEngine,
    BaseSharedFeatureFactory,
    BaseStrategyGenerator,
    BaseValidationEngine,
    GenerationContext,
    OptimizationResult,
    ScreeningResult,
)
from .vishnu_bridge import (
    VishnuBacktester,
    VishnuFeatureFactory,
    VishnuScreen,
    VishnuStrategyGenerator,
    VishnuValidator,
)

# The Codex V10 prototypes live in a separate research worktree and are NOT
# installed as a dependency. This adapter module imports them lazily through
# vishnu_bridge, which resolves the prototype directory at runtime (read-only,
# no writes to the Codex worktree). If the bridge cannot locate the prototypes,
# every adapter raises BridgeUnavailable and the orchestrator falls back to
# mock engines so research remains fully functional offline.


class BridgeUnavailable(RuntimeError):
    """Codex V10 prototype bridge not available at the configured path."""


def _resolve_bridge() -> Any:
    from .vishnu_bridge import get_bridge

    return get_bridge()


class VishnuStrategyGeneratorAdapter(BaseStrategyGenerator):
    """Generates bounded rule/feature candidates via Vishnu strategy_v6 generators."""

    def __init__(self, *, name: str = "vishnu", limit: int = 64):
        self.name = name
        self.limit = limit

    def generate_batch(
        self, context: GenerationContext, memory: Any
    ) -> Iterator[ResearchStrategy]:
        bridge = _resolve_bridge()
        for strategy in bridge.generate_candidates(
            seed=context.rng_seed, count=context.target_count, generator=self.name
        ):
            fingerprint = strategy.fingerprint
            if memory is not None and memory.fingerprint_exists(fingerprint):
                continue  # deduplicate against research memory
            yield strategy


class VishnuFeatureFactoryAdapter(BaseSharedFeatureFactory):
    """Wraps Vishnu SharedFeatureFactory — bounded causal feature streams."""

    def __init__(self):
        self._bridge = None
        self._factory: Any = None

    def _ensure(self) -> Any:
        if self._factory is None:
            self._bridge = _resolve_bridge()
            self._factory = self._bridge.make_feature_factory()
        return self._factory

    def register_features(
        self, strategies: tuple[ResearchStrategy, ...], dataset: ResearchDataset
    ) -> None:
        factory = self._ensure()
        for strategy in strategies:
            for spec in strategy.required_features:
                factory.register(dataset.instrument, dataset.timeframe, spec)

    def compute_features(
        self, dataset: ResearchDataset
    ) -> dict[str, tuple[Decimal | None, ...]]:
        return {}

    def get_feature(
        self, name: str, period: int, instrument: str, timeframe: str
    ) -> tuple[Decimal | None, ...]:
        factory = self._ensure()
        return factory.get_column(instrument, timeframe, name, period)


class VishnuScreeningAdapter(BaseScreeningEngine):
    """Wraps Vishnu scalable_screen (Arrow exact no-entry rejection)."""

    def __init__(self, *, batch_size: int = 32):
        self.batch_size = batch_size

    def screen_batch(
        self,
        candidates: tuple[ResearchStrategy, ...],
        dataset: ResearchDataset,
        feature_factory: Any,
        checkpoint_path: Path | None = None,
    ) -> Iterator[ScreeningResult]:
        bridge = _resolve_bridge()
        for row in bridge.screen(
            candidates, dataset, checkpoint_path=checkpoint_path, batch_size=self.batch_size
        ):
            yield ScreeningResult(
                candidate_id=row["candidate"],
                fingerprint=row["fingerprint"],
                status=Eligibility(row["status"]),
                matched_bars=row.get("matched_bars"),
                reasons=tuple(row.get("reasons", ())),
                engine=row.get("engine", "arrow_decimal_exact"),
                resumed=bool(row.get("resumed", False)),
            )


class VishnuBacktestAdapter(BaseBacktestingEngine):
    """Wraps Vishnu pipeline_v6.simulate_composed economic replay."""

    def backtest(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        screening_result: ScreeningResult,
        feature_factory: Any,
    ) -> BacktestResult:
        bridge = _resolve_bridge()
        result = bridge.backtest(candidate, dataset, screening_result)
        return BacktestResult(
            candidate_id=candidate.job_fingerprint,
            status=Eligibility(result["eligibility"]),
            net_profit=result["net_profit"],
            max_drawdown=result["max_drawdown"],
            profit_factor=result.get("profit_factor"),
            sharpe=result.get("sharpe"),
            total_trades=result.get("total_trades", 0),
            equity_curve_hash=result.get("equity_hash"),
            trades_hash=result.get("trades_hash"),
            compute_seconds=result.get("compute_seconds", 0.0),
        )


class VishnuValidationAdapter(BaseValidationEngine):
    """Wraps Vishnu validation_v8 walk-forward + Monte Carlo + stress."""

    def validate(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        backtest_result: BacktestResult,
        feature_factory: Any,
    ) -> ValidationEvidence:
        bridge = _resolve_bridge()
        evidence = bridge.validate(candidate, dataset, backtest_result)
        return ValidationEvidence(
            candidate_id=candidate.job_fingerprint,
            stages=evidence["stages"],
            passed=evidence["passed"],
            rejection_reasons=tuple(evidence.get("rejection_reasons", ())),
            evidence_hash=evidence["evidence_hash"],
            completed_at=evidence["completed_at"],
        )


class VishnuOptimizationAdapter(BaseOptimizationEngine):
    """Wraps Vishnu parameter_search bounded predeclared optimization."""

    def optimize(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        feature_factory: Any,
        budget: int,
    ) -> OptimizationResult:
        bridge = _resolve_bridge()
        result = bridge.optimize(candidate, dataset, budget)
        return OptimizationResult(
            base_fingerprint=candidate.fingerprint,
            pareto_configs=result["configs"],
            best_sharpe=result["best_sharpe"],
            best_drawdown=result["best_drawdown"],
            evaluations=result["evaluations"],
        )


class VishnuRankingAdapter(BaseRankingEngine):
    """Ranks validated candidates on composite score (Sharpe, drawdown, stability)."""

    def rank(
        self,
        outcomes: tuple[ResearchOutcome, ...],
        memory: Any,
    ) -> tuple[ResearchOutcome, ...]:
        validated = [o for o in outcomes if o.eligibility == Eligibility.VALIDATED]
        rejected = [o for o in outcomes if o.eligibility != Eligibility.VALIDATED]

        def composite(outcome: ResearchOutcome) -> tuple[float, str]:
            sharpe = outcome.validation.sharpe if outcome.validation else None
            drawdown = outcome.backtest.max_drawdown if outcome.backtest else None
            stability = outcome.validation.stability_score if outcome.validation else None
            sharpe_score = float(sharpe) if sharpe is not None else -1e9
            dd_penalty = float(drawdown) if drawdown is not None else 1e9
            stability_score = float(stability) if stability is not None else 0.0
            return (sharpe_score - dd_penalty + stability_score, outcome.strategy.fingerprint)

        ranked = sorted(validated, key=composite, reverse=True)
        return tuple(ranked) + tuple(rejected)
