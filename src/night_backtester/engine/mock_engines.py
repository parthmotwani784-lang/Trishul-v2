"""Deterministic mock engines for offline testing and CI.

These provide fully functional in-process implementations of all engine
interfaces using only synthetic data. They are used when:
- The Codex V10 prototype bridge is unavailable
- Running in CI / tests without external dependencies
- Local offline development (default mode)

All mock engines are deterministic given a seed and produce no network
I/O, no file I/O beyond checkpointing, and no cloud calls.
"""

from __future__ import annotations

import hashlib
import json
import random
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..contracts.research import (
    Eligibility,
    ResearchDataset,
    ResearchOutcome,
    ResearchStrategy,
    ValidationEvidence,
    ValidationStageResult,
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


@dataclass(frozen=True, slots=True)
class _MockFeatureColumn:
    name: str
    period: int
    values: tuple[Decimal | None, ...]


class MockSharedFeatureFactory(BaseSharedFeatureFactory):
    """Deterministic shared feature factory with cached columns."""

    def __init__(self, seed: int = 42):
        self.seed = seed
        self._rng = random.Random(seed)
        self._registered: dict[tuple[str, str, str, int], _MockFeatureColumn] = {}
        self._computed: dict[str, tuple[Decimal | None, ...]] = {}

    def register_features(
        self, strategies: tuple[ResearchStrategy, ...], dataset: ResearchDataset
    ) -> None:
        for strategy in strategies:
            for spec_name in strategy.required_features:
                # Parse spec: "sma:14" or "rsi:14"
                parts = spec_name.split(":")
                name = parts[0]
                period = int(parts[1]) if len(parts) > 1 else 14
                key = (dataset.instrument, dataset.timeframe, name, period)
                if key not in self._registered:
                    self._registered[key] = _MockFeatureColumn(name=name, period=period, values=())

    def compute_features(self, dataset: ResearchDataset) -> dict[str, tuple[Decimal | None, ...]]:
        n_bars = len(dataset.bars)
        for key in self._registered:
            instrument, timeframe, name, period = key
            # Generate deterministic pseudo-features
            values: list[Decimal | None] = []
            for i in range(n_bars):
                if i < period:
                    values.append(None)
                else:
                    # Deterministic pseudo-random values based on seed + position
                    val = self._rng.uniform(-1, 1)
                    values.append(Decimal(str(round(val, 6))))
            self._computed[f"{instrument}:{timeframe}:{name}:{period}"] = tuple(values)
        return self._computed

    def get_feature(
        self, name: str, period: int, instrument: str, timeframe: str
    ) -> tuple[Decimal | None, ...]:
        key = f"{instrument}:{timeframe}:{name}:{period}"
        return self._computed.get(key, tuple([None] * 100))


class MockStrategyGenerator(BaseStrategyGenerator):
    """Deterministic strategy generator using Sobol-like sequences."""

    def __init__(self, seed: int = 42):
        self.seed = seed
        self._rng = random.Random(seed)

    def generate_batch(self, context: GenerationContext, memory: Any) -> Iterator[ResearchStrategy]:
        self._rng = random.Random(context.rng_seed)
        fingerprint_set = set()

        for i in range(context.target_count):
            # Generate deterministic fingerprint
            fp_input = f"{context.rng_seed}:{i}:{context.regime_context}"
            fingerprint = hashlib.sha256(fp_input.encode()).hexdigest()[:16]

            if memory is not None and memory.fingerprint_exists(fingerprint):
                continue

            fingerprint_set.add(fingerprint)

            # Generate deterministic strategy parameters
            stop = Decimal(str(round(self._rng.uniform(5, 50), 1)))
            take = Decimal(str(round(self._rng.uniform(float(stop) + 5, 100), 1)))
            qty = Decimal(str(round(self._rng.uniform(0.01, 1.0), 2)))

            # Components as tuple of (indicator_name, param_set) pairs - must be sorted
            components = (
                ("rsi", "period=14"),
                ("sma", "period=14,fast=12,slow=26"),
            )

            strategy = ResearchStrategy(
                name=f"mock_strat_{context.rng_seed}_{i}",
                version=1,
                instrument=context.regime_context[:6] or "EURUSD",
                timeframe="M15",
                components=components,
                indicators=("rsi", "sma"),
                regime_filters=(),
                risk_configuration=f"stop={stop},take={take},qty={qty}",
                lineage=f"mock:{context.regime_context}",
                generator="rule",
                required_features=("rsi:14", "sma:14"),
                resolution="bar",
            )
            yield strategy


class MockScreeningEngine(BaseScreeningEngine):
    """Deterministic screening: rejects ~70% on exact no-entry predicate."""

    def __init__(self, rejection_rate: float = 0.7, seed: int = 42):
        self.rejection_rate = rejection_rate
        self.seed = seed

    def screen_batch(
        self,
        candidates: tuple[ResearchStrategy, ...],
        dataset: ResearchDataset,
        feature_factory: Any,
        checkpoint_path: Path | None = None,
    ) -> Iterator[ScreeningResult]:
        rng = random.Random(self.seed)

        # If checkpoint exists, resume from it
        completed = set()
        if checkpoint_path and checkpoint_path.exists():
            conn = sqlite3.connect(str(checkpoint_path))
            try:
                cursor = conn.execute("SELECT fingerprint FROM outcome")
                for row in cursor:
                    completed.add(row[0])
            finally:
                conn.close()

        for _i, candidate in enumerate(candidates):
            fingerprint = candidate.fingerprint
            resumed = fingerprint in completed

            if resumed:
                yield ScreeningResult(
                    candidate_id=fingerprint,
                    fingerprint=fingerprint,
                    status=Eligibility.REJECTED,
                    matched_bars=0,
                    reasons=("duplicate_candidate",),
                    engine="deduplication",
                    resumed=True,
                )
                continue

            # Deterministic screening decision
            rng.seed(f"{self.seed}:{fingerprint}")
            matched = rng.randint(0, 100)
            status = (
                Eligibility.REJECTED if rng.random() < self.rejection_rate else Eligibility.SCREENED
            )
            reasons = ("no_entry_predicate",) if status == Eligibility.REJECTED else ()

            result = ScreeningResult(
                candidate_id=fingerprint,
                fingerprint=fingerprint,
                status=status,
                matched_bars=matched if status == Eligibility.SCREENED else None,
                reasons=reasons,
                engine="arrow_decimal_exact",
                resumed=False,
            )

            # Write checkpoint
            if checkpoint_path:
                checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(checkpoint_path))
                try:
                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS outcome
                           (fingerprint TEXT PRIMARY KEY, payload TEXT)"""
                    )
                    conn.execute(
                        "INSERT OR REPLACE INTO outcome VALUES (?, ?)",
                        (
                            fingerprint,
                            json.dumps(
                                {
                                    "candidate": fingerprint,
                                    "fingerprint": fingerprint,
                                    "status": status.value,
                                    "matched_bars": matched,
                                    "reasons": list(reasons),
                                    "engine": "arrow_decimal_exact",
                                    "resumed": False,
                                }
                            ),
                        ),
                    )
                    conn.commit()
                finally:
                    conn.close()

            yield result


class MockBacktestingEngine(BaseBacktestingEngine):
    """Deterministic economic replay with synthetic P&L."""

    def __init__(self, seed: int = 42):
        self.seed = seed

    def backtest(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        screening_result: ScreeningResult,
        feature_factory: Any,
    ) -> BacktestResult:
        rng = random.Random(self.seed)
        rng.seed(f"{self.seed}:{candidate.fingerprint}")

        # Deterministic P&L generation
        net_profit = Decimal(str(round(rng.uniform(-500, 2000), 2)))
        max_drawdown = Decimal(str(round(rng.uniform(0, 300), 2)))
        total_trades = rng.randint(5, 50)
        profit_factor = Decimal(str(round(rng.uniform(0.5, 3.0), 2))) if total_trades > 0 else None
        sharpe = Decimal(str(round(rng.uniform(-1, 2.5), 2))) if total_trades > 10 else None

        # Eligibility based on synthetic criteria
        if (
            net_profit <= 0
            or max_drawdown > Decimal("200")
            or (profit_factor and profit_factor < Decimal("1"))
        ):
            status = Eligibility.REJECTED
        else:
            status = Eligibility.VALIDATED

        equity_hash = hashlib.sha256(f"equity:{candidate.fingerprint}".encode()).hexdigest()[:16]
        trades_hash = hashlib.sha256(f"trades:{candidate.fingerprint}".encode()).hexdigest()[:16]

        return BacktestResult(
            candidate_id=candidate.fingerprint,
            status=status,
            net_profit=net_profit,
            max_drawdown=max_drawdown,
            profit_factor=profit_factor,
            sharpe=sharpe,
            total_trades=total_trades,
            equity_curve_hash=equity_hash,
            trades_hash=trades_hash,
            compute_seconds=rng.uniform(0.1, 2.0),
        )


class MockValidationEngine(BaseValidationEngine):
    """Deterministic walk-forward + Monte Carlo + stress validation."""

    def __init__(self, seed: int = 42, pass_rate: float = 0.3):
        self.seed = seed
        self.pass_rate = pass_rate

    def validate(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        backtest_result: BacktestResult,
        feature_factory: Any,
    ) -> ValidationEvidence:
        rng = random.Random(self.seed)
        rng.seed(f"{self.seed}:{candidate.fingerprint}")

        # Walk-forward folds (8 max)
        folds = []
        for fold_idx in range(min(8, len(dataset.bars) // 50)):
            train_net = Decimal(str(round(rng.uniform(-200, 500), 2)))
            test_net = Decimal(str(round(rng.uniform(-200, 500), 2)))
            dd = Decimal(str(round(rng.uniform(0, 150), 2)))
            trades = rng.randint(1, 20)
            folds.append(
                {
                    "fold": fold_idx,
                    "train_net": str(train_net),
                    "test_net": str(test_net),
                    "max_drawdown": str(dd),
                    "trades": trades,
                }
            )

        # Monte Carlo bootstrap
        mc_samples = 16
        mc_results = [Decimal(str(round(rng.uniform(-1000, 1000), 2))) for _ in range(mc_samples)]

        # Parameter sensitivity
        sensitivity = [
            {
                "param": "stop",
                "value": str(rng.randint(5, 50)),
                "net": str(Decimal(str(round(rng.uniform(-200, 500), 2)))),
            }
            for _ in range(4)
        ]

        # Execution stress (wider spreads)
        stress = [
            {"spread_mult": 1.0, "net": str(backtest_result.net_profit)},
            {"spread_mult": 2.0, "net": str(Decimal(str(round(rng.uniform(-500, 1000), 2))))},
            {"spread_mult": 3.0, "net": str(Decimal(str(round(rng.uniform(-800, 500), 2))))},
        ]

        passed = rng.random() < self.pass_rate
        rejection_reasons = [] if passed else ["walk_forward_degraded", "monte_carlo_negative"]
        now = datetime.now(UTC)

        # Create ValidationStageResult objects
        stages = (
            ValidationStageResult(
                stage=1,
                name="walk_forward",
                passed=passed,
                details={"folds": folds},
                timestamp=now,
            ),
            ValidationStageResult(
                stage=2,
                name="monte_carlo",
                passed=passed,
                details={"samples": [str(s) for s in mc_results]},
                timestamp=now,
            ),
            ValidationStageResult(
                stage=3,
                name="sensitivity",
                passed=passed,
                details={"variants": sensitivity},
                timestamp=now,
            ),
            ValidationStageResult(
                stage=4,
                name="execution_stress",
                passed=passed,
                details={"stresses": stress},
                timestamp=now,
            ),
        )

        return ValidationEvidence(
            strategy_fingerprint=candidate.fingerprint,
            dataset_hash=dataset.manifest_hash,
            stages=stages,
            started_at=now,
            completed_at=now if passed else None,
            rejected_at_stage=None if passed else 1,
            rejection_reason="; ".join(rejection_reasons) if rejection_reasons else None,
        )


class MockOptimizationEngine(BaseOptimizationEngine):
    """Deterministic parameter optimization with bounded search."""

    def __init__(self, seed: int = 42):
        self.seed = seed

    def optimize(
        self,
        candidate: ResearchStrategy,
        dataset: ResearchDataset,
        feature_factory: Any,
        budget: int,
    ) -> OptimizationResult:
        rng = random.Random(self.seed)
        rng.seed(f"{self.seed}:opt:{candidate.fingerprint}")

        configs = []
        for i in range(min(budget, 16)):
            stop = Decimal(str(round(rng.uniform(5, 50), 1)))
            take = Decimal(str(round(rng.uniform(float(stop) + 5, 100), 1)))
            qty = Decimal(str(round(rng.uniform(0.01, 1.0), 2)))

            # Create variant strategy with valid fields
            variant = ResearchStrategy(
                name=f"{candidate.name}_opt_{i}",
                version=candidate.version + 1,
                instrument=candidate.instrument,
                timeframe=candidate.timeframe,
                components=candidate.components,
                indicators=candidate.indicators,
                regime_filters=candidate.regime_filters,
                risk_configuration=f"stop={stop},take={take},qty={qty}",
                lineage=f"opt:{candidate.lineage}",
                generator=candidate.generator,
                required_features=candidate.required_features,
                resolution=candidate.resolution,
            )
            configs.append(variant)

        return OptimizationResult(
            base_fingerprint=candidate.fingerprint,
            pareto_configs=tuple(configs),
            best_sharpe=Decimal(str(round(rng.uniform(0.5, 2.5), 2))),
            best_drawdown=Decimal(str(round(rng.uniform(50, 200), 2))),
            evaluations=len(configs),
        )


class MockRankingEngine(BaseRankingEngine):
    """Deterministic ranking by composite score."""

    def rank(
        self,
        outcomes: tuple[ResearchOutcome, ...],
        memory: Any,
    ) -> tuple[ResearchOutcome, ...]:
        validated = [o for o in outcomes if o.status == Eligibility.VALIDATED]
        rejected = [o for o in outcomes if o.status != Eligibility.VALIDATED]

        def composite_score(outcome: ResearchOutcome) -> float:
            # Get sharpe from backtest_metrics if available
            sharpe = (
                float(outcome.backtest_metrics.sharpe)
                if outcome.backtest_metrics and outcome.backtest_metrics.sharpe
                else 0
            )
            # Get drawdown from backtest_metrics
            drawdown = (
                float(outcome.backtest_metrics.max_equity_drawdown)
                if outcome.backtest_metrics
                else 1000
            )
            return sharpe * 100 - drawdown

        ranked = sorted(validated, key=composite_score, reverse=True)
        return tuple(ranked) + tuple(rejected)
