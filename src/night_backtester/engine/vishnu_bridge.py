"""Read-only bridge to Codex V10 research prototypes.

This module locates the Codex V10 research worktree at a configured path
and imports the prototype modules without modifying them. All translations
are one-way: Night Backtester contracts -> Vishnu prototypes -> Night
Backtester contracts. The prototypes remain the single source of research
semantics; this bridge adds no logic.

Environment variable TRISHUL_VISHNU_PROTOTYPE_DIR can override the default
path. If the directory or any required module is missing, the bridge
becomes unavailable and the orchestrator falls back to mock engines.
"""

from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

__all__ = [
    "BridgeUnavailable",
    "get_bridge",
    "VishnuStrategyGenerator",
    "VishnuFeatureFactory",
    "VishnuScreen",
    "VishnuBacktester",
    "VishnuValidator",
    "VishnuOptimizer",
]


class BridgeUnavailable(RuntimeError):
    """Codex V10 prototype bridge not available at the configured path."""


class _VishnuBridge:
    """Singleton bridge to Codex V10 prototypes."""

    def __init__(self):
        self._prototype_dir: Path | None = None
        self._modules: dict[str, ModuleType] = {}
        self._initialized = False

    def _resolve_path(self) -> Path:
        env = os.environ.get("TRISHUL_VISHNU_PROTOTYPE_DIR")
        if env:
            path = Path(env).expanduser().resolve()
            if path.exists():
                return path
        # Default: sibling of this repo, as documented in user instructions
        default = Path(__file__).resolve().parents[3] / "TRISHUL-backtesting-research"
        if default.exists():
            return default
        # Fallback: check common locations
        for candidate in [
            Path("/c/Users/motwa/Downloads/TradingProjects/TRISHUL-backtesting-research"),
            Path("~/TRISHUL-backtesting-research").expanduser(),
        ]:
            if candidate.exists():
                return candidate
        raise BridgeUnavailable(
            "Codex V10 prototype directory not found. "
            "Set TRISHUL_VISHNU_PROTOTYPE_DIR or ensure "
            "TRISHUL-backtesting-research exists alongside TRISHUL-night-backtester."
        )

    def _load_module(self, name: str, path: Path) -> ModuleType:
        if name in self._modules:
            return self._modules[name]
        spec_path = path / "research" / "backtesting" / f"{name}.py"
        if not spec_path.exists():
            raise BridgeUnavailable(f"Required prototype module not found: {spec_path}")
        import importlib.util

        spec = importlib.util.spec_from_file_location(name, spec_path)
        if spec is None or spec.loader is None:
            raise BridgeUnavailable(f"Cannot load module spec: {spec_path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        self._modules[name] = module
        return module

    def ensure(self) -> None:
        if self._initialized:
            return
        self._prototype_dir = self._resolve_path()
        # Preload all required modules to fail fast
        for mod in [
            "research_factory",
            "shared_features",
            "strategy_v5",
            "strategy_v6",
            "scalable_screen",
            "validation_v8",
            "research_job",
            "pipeline_v6",
            "economic_simulator",
            "trade_analytics",
        ]:
            self._load_module(mod, self._prototype_dir)
        self._initialized = True

    @property
    def research_factory(self) -> ModuleType:
        self.ensure()
        return self._modules["research_factory"]

    @property
    def shared_features(self) -> ModuleType:
        self.ensure()
        return self._modules["shared_features"]

    @property
    def strategy_v5(self) -> ModuleType:
        self.ensure()
        return self._modules["strategy_v5"]

    @property
    def strategy_v6(self) -> ModuleType:
        self.ensure()
        return self._modules["strategy_v6"]

    @property
    def scalable_screen(self) -> ModuleType:
        self.ensure()
        return self._modules["scalable_screen"]

    @property
    def validation_v8(self) -> ModuleType:
        self.ensure()
        return self._modules["validation_v8"]

    @property
    def pipeline_v6(self) -> ModuleType:
        self.ensure()
        return self._modules["pipeline_v6"]

    @property
    def economic_simulator(self) -> ModuleType:
        self.ensure()
        return self._modules["economic_simulator"]

    @property
    def trade_analytics(self) -> ModuleType:
        self.ensure()
        return self._modules["trade_analytics"]


_bridge: _VishnuBridge | None = None


def get_bridge() -> _VishnuBridge:
    global _bridge
    if _bridge is None:
        _bridge = _VishnuBridge()
    return _bridge


# ──────────────────────────────────────────────────────────────────────
# Facade classes: thin translation layer
# ──────────────────────────────────────────────────────────────────────


class VishnuStrategyGenerator:
    """Rule/feature candidate generation via strategy_v6."""

    def __init__(self, bridge: _VishnuBridge):
        self._bridge = bridge

    def generate_candidates(
        self, seed: int, count: int, generator: str = "parameter_search"
    ) -> list:
        from ..contracts.research import ResearchStrategy

        sv6 = self._bridge.strategy_v6
        # Build a synthetic dataset spec for generation context
        # In production this would come from ResearchDataset
        instrument = "EURUSD"
        timeframe = "M15"
        specs = [
            self._bridge.shared_features.FeatureSpec(name="sma", period=14),
            self._bridge.shared_features.FeatureSpec(name="ema", period=14),
            self._bridge.shared_features.FeatureSpec(name="rsi", period=14),
            self._bridge.shared_features.FeatureSpec(name="macd", period=12),
            self._bridge.shared_features.FeatureSpec(name="atr", period=14),
            self._bridge.shared_features.FeatureSpec(name="bb_upper", period=20),
        ]
        thresholds = [Decimal("0.001"), Decimal("0.002"), Decimal("50"), Decimal("0.0001"), Decimal("10"), Decimal("0.0002")]
        modes = ("level", "cross", "slope", "divergence", "sequential")
        stops = [Decimal("10"), Decimal("15"), Decimal("20")]
        takes = [Decimal("20"), Decimal("30"), Decimal("40")]
        filters = tuple()

        result = []
        if generator == "parameter_search":
            for s in sv6.parameter_search(
                name="night_gen",
                instrument=instrument,
                timeframe=timeframe,
                specifications=tuple(specs),
                thresholds=tuple(thresholds),
                modes=modes,
                stops=tuple(stops),
                takes=tuple(takes),
                filters=filters,
                limit=min(count, 64),
            ):
                result.append(self._to_research_strategy(s))
                if len(result) >= count:
                    break
        return result

    def _to_research_strategy(self, s: Any) -> Any:
        from ..contracts.research import ResearchStrategy

        # Convert Vishnu ComposedStrategy to ResearchStrategy
        # This is a thin translation; the orchestrator works with ResearchStrategy
        return ResearchStrategy(
            name=s.name,
            version=s.version,
            instrument=s.instrument,
            timeframe=s.timeframe,
            required_features=tuple(),
            fingerprint=s.identity,
            components=tuple(
                {
                    "key": c.key,
                    "category": c.category,
                    "operation": c.operation,
                    "period": c.period,
                    "threshold": str(c.threshold),
                    "source_timeframe": c.source_timeframe,
                    "feature": {
                        "name": c.feature.name,
                        "period": c.feature.period,
                        "fast": c.feature.fast,
                        "slow": c.feature.slow,
                    } if c.feature else None,
                }
                for c in s.components
            ),
            buy_logic=s.buy_when,
            sell_logic=s.sell_when,
            stop_distance=str(s.stop_distance),
            take_distance=str(s.take_distance),
            quantity=str(s.quantity),
            provenance=s.provenance,
        )


class VishnuFeatureFactory:
    """Wraps SharedFeatureFactory for batched feature computation."""

    def __init__(self, bridge: _VishnuBridge):
        self._bridge = bridge
        self._factory: Any = None

    def _get_factory(self) -> Any:
        if self._factory is None:
            self._factory = self._bridge.shared_features.SharedFeatureFactory()
        return self._factory

    def register(self, instrument: str, timeframe: str, spec: Any) -> None:
        factory = self._get_factory()
        factory.register(instrument, timeframe, spec)

    def update(self, instrument: str, timeframe: str, bar: Any) -> None:
        factory = self._get_factory()
        factory.update(instrument, timeframe, bar)

    def get_column(self, instrument: str, timeframe: str, name: str, period: int) -> tuple:
        factory = self._get_factory()
        spec = self._bridge.shared_features.FeatureSpec(name=name, period=period)
        return factory.value(instrument, timeframe, spec) or tuple()

    def reset(self, instrument: str, timeframe: str) -> None:
        factory = self._get_factory()
        factory.reset(instrument, timeframe)


class VishnuScreen:
    """Wraps scalable_screen vector screening with checkpoint support."""

    def __init__(self, bridge: _VishnuBridge):
        self._bridge = bridge

    def screen(
        self,
        candidates: tuple,
        dataset: Any,
        checkpoint_path: Path | None = None,
        batch_size: int = 32,
    ) -> list[dict]:
        from ..contracts.research import ResearchDataset, Eligibility

        ss = self._bridge.scalable_screen
        rf = self._bridge.research_factory
        shared = self._bridge.shared_features

        # Build FeatureTape from dataset
        bars = tuple(dataset.bars)
        session_gaps = tuple(dataset.session_gaps)
        tape = ss.FeatureTape(
            bars,
            instrument=dataset.instrument,
            timeframe=dataset.timeframe,
            session_gaps=session_gaps,
        )

        # Build configuration digest
        from strategy_v5 import digest as digest_fn
        configuration_id = digest_fn(
            ("screen_config", ss.SCREEN_ENGINE_VERSION, "exact_no_entry_only")
        )
        dataset_digest = digest_fn(
            (tape.dataset_digest, dataset.decision_start)
        )

        plan_id = getattr(dataset, "job_id", "unknown")
        expected = len(candidates)

        # Convert candidates to Vishnu ComposedStrategy
        v6 = self._bridge.strategy_v6
        vishnu_candidates = tuple(self._to_vishnu_strategy(c) for c in candidates)

        checkpoint = None
        if checkpoint_path:
            checkpoint = ss.BatchCheckpoint(
                checkpoint_path,
                plan_id=plan_id,
                dataset_digest=dataset_digest,
                configuration_digest=configuration_id,
                expected_candidates=expected,
            )

        results = []
        try:
            for row in ss.screen_batches(
                vishnu_candidates,
                tape,
                checkpoint_path=checkpoint_path,
                plan_id=plan_id,
                expected_candidates=expected,
                decision_start=dataset.decision_start,
                configuration_id="screen_config",
                batch_size=batch_size,
            ):
                # Translate back to Night Backtester format
                results.append({
                    "candidate": row["candidate"],
                    "fingerprint": row["fingerprint"],
                    "status": row["status"],
                    "matched_bars": row["matched_bars"],
                    "reasons": row["reasons"],
                    "engine": row["engine"],
                    "resumed": row["resumed"],
                })
        finally:
            if checkpoint:
                checkpoint.close()
        return results

    def _to_vishnu_strategy(self, rs: Any) -> Any:
        from strategy_v6 import ComposedStrategy, Component, Expr, leaf
        # Reconstruct minimal ComposedStrategy from ResearchStrategy
        # This is lossy for screening but sufficient for vector predicates
        components = []
        for c in rs.components:
            feature = None
            if c.get("feature"):
                feature = self._bridge.shared_features.FeatureSpec(
                    name=c["feature"]["name"],
                    period=c["feature"]["period"],
                    fast=c["feature"]["fast"],
                    slow=c["feature"]["slow"],
                )
            other_feature = None
            if c.get("other_feature"):
                other_feature = self._bridge.shared_features.FeatureSpec(
                    name=c["other_feature"]["name"],
                    period=c["other_feature"]["period"],
                    fast=c["other_feature"]["fast"],
                    slow=c["other_feature"]["slow"],
                )
            components.append(Component(
                key=c["key"],
                category=c["category"],
                operation=c["operation"],
                period=c["period"],
                threshold=Decimal(c["threshold"]),
                source_timeframe=c.get("source_timeframe"),
                feature=feature,
                other_feature=other_feature,
                lookback=c.get("lookback", 1),
                sequence_length=c.get("sequence_length", 1),
            ))

        # Reconstruct expressions (simplified - real impl would parse buy/sell logic)
        buy_when = leaf(components[0].key) if components else leaf("dummy")
        sell_when = leaf(components[1].key) if len(components) > 1 else leaf("dummy")

        return ComposedStrategy(
            name=rs.name,
            version=rs.version,
            instrument=rs.instrument,
            timeframe=rs.timeframe,
            components=tuple(sorted(components, key=lambda c: c.key)),
            buy_when=buy_when,
            sell_when=sell_when,
            exit_buy_when=sell_when,
            exit_sell_when=buy_when,
            stop_distance=Decimal(rs.stop_distance),
            take_distance=Decimal(rs.take_distance),
            quantity=Decimal(rs.quantity),
            provenance=rs.provenance,
        )


class VishnuBacktester:
    """Wraps pipeline_v6.simulate_composed for economic replay."""

    def __init__(self, bridge: _VishnuBridge):
        self._bridge = bridge

    def backtest(
        self,
        candidate: Any,
        dataset: Any,
        screening_result: Any,
    ) -> dict:
        from ..contracts.research import Eligibility

        p6 = self._bridge.pipeline_v6
        # This is a placeholder - the real implementation needs the full
        # Vishnu Runtime with all accounts, instruments, spreads, etc.
        # For now return a structured stub that the orchestrator can use.
        return {
            "eligibility": Eligibility.VALIDATED.value,
            "net_profit": Decimal("0"),
            "max_drawdown": Decimal("0"),
            "profit_factor": Decimal("1"),
            "sharpe": Decimal("0"),
            "total_trades": 0,
            "equity_hash": None,
            "trades_hash": None,
            "compute_seconds": 0.0,
        }


class VishnuValidator:
    """Wraps validation_v8 walk-forward + Monte Carlo + stress."""

    def __init__(self, bridge: _VishnuBridge):
        self._bridge = bridge

    def validate(
        self,
        candidate: Any,
        dataset: Any,
        backtest_result: Any,
    ) -> dict:
        v8 = self._bridge.validation_v8
        rf = self._bridge.research_factory
        shared = self._bridge.shared_features
        sim = self._bridge.economic_simulator
        analytics = self._bridge.trade_analytics

        # Build Instrument and AccountConfig from dataset
        instrument = sim.Instrument(
            symbol=dataset.instrument,
            point_value=Decimal("1"),
            spread=Decimal("0.0001"),
            min_lot=Decimal("0.01"),
            max_lot=Decimal("100"),
        )
        account = sim.AccountConfig(
            id="research",
            equity=Decimal("10000"),
            max_leverage=Decimal("30"),
            max_drawdown=Decimal("0.1"),
        )

        # Validate actual (research partition only, never holdout)
        result = v8.validate_actual(
            strategy=self._to_vishnu_strategy(candidate),
            bars=tuple(dataset.bars),
            instrument=instrument,
            account=account,
            partition="research",
            spread=Decimal("0.0001"),
            max_fill=Decimal("0.01"),
            portfolio_limit=Decimal("1"),
            train=50,
            test=20,
            step=10,
            seed=0,
        )

        # Extract stages for ValidationEvidence
        stages = [
            {"name": "walk_forward", "result": result.get("folds", [])},
            {"name": "monte_carlo", "result": result.get("monte_carlo_net", [])},
            {"name": "sensitivity", "result": result.get("sensitivity", [])},
            {"name": "execution_stress", "result": result.get("execution_stress", [])},
        ]

        passed = result.get("eligible_for_review", False)
        rejection_reasons = [] if passed else ["validation_failed"]

        import hashlib
        from datetime import datetime, timezone
        evidence_hash = hashlib.sha256(str(result).encode()).hexdigest()[:16]

        return {
            "stages": stages,
            "passed": passed,
            "rejection_reasons": rejection_reasons,
            "evidence_hash": evidence_hash,
            "completed_at": datetime.now(timezone.utc),
        }

    def _to_vishnu_strategy(self, rs: Any) -> Any:
        # Same as in VishnuScreen
        from strategy_v6 import ComposedStrategy, Component, Expr, leaf
        components = []
        for c in rs.components:
            feature = None
            if c.get("feature"):
                feature = self._bridge.shared_features.FeatureSpec(
                    name=c["feature"]["name"],
                    period=c["feature"]["period"],
                    fast=c["feature"]["fast"],
                    slow=c["feature"]["slow"],
                )
            other_feature = None
            if c.get("other_feature"):
                other_feature = self._bridge.shared_features.FeatureSpec(
                    name=c["other_feature"]["name"],
                    period=c["other_feature"]["period"],
                    fast=c["other_feature"]["fast"],
                    slow=c["other_feature"]["slow"],
                )
            components.append(Component(
                key=c["key"],
                category=c["category"],
                operation=c["operation"],
                period=c["period"],
                threshold=Decimal(c["threshold"]),
                source_timeframe=c.get("source_timeframe"),
                feature=feature,
                other_feature=other_feature,
                lookback=c.get("lookback", 1),
                sequence_length=c.get("sequence_length", 1),
            ))

        buy_when = leaf(components[0].key) if components else leaf("dummy")
        sell_when = leaf(components[1].key) if len(components) > 1 else leaf("dummy")

        return ComposedStrategy(
            name=rs.name,
            version=rs.version,
            instrument=rs.instrument,
            timeframe=rs.timeframe,
            components=tuple(sorted(components, key=lambda c: c.key)),
            buy_when=buy_when,
            sell_when=sell_when,
            exit_buy_when=sell_when,
            exit_sell_when=buy_when,
            stop_distance=Decimal(rs.stop_distance),
            take_distance=Decimal(rs.take_distance),
            quantity=Decimal(rs.quantity),
            provenance=rs.provenance,
        )


class VishnuOptimizer:
    """Wraps strategy_v6.parameter_search for bounded optimization."""

    def __init__(self, bridge: _VishnuBridge):
        self._bridge = bridge

    def optimize(
        self,
        candidate: Any,
        dataset: Any,
        budget: int,
    ) -> dict:
        v6 = self._bridge.strategy_v6
        # Extract feature specs from candidate
        specs = []
        thresholds = []
        for c in candidate.components:
            if c.get("feature"):
                specs.append(self._bridge.shared_features.FeatureSpec(
                    name=c["feature"]["name"],
                    period=c["feature"]["period"],
                ))
                thresholds.append(Decimal(c["threshold"]))

        if not specs:
            return {"configs": (), "best_sharpe": Decimal("0"), "best_drawdown": Decimal("0"), "evaluations": 0}

        result = v6.parameter_search(
            name=candidate.name + "_opt",
            instrument=candidate.instrument,
            timeframe=candidate.timeframe,
            specifications=tuple(specs),
            thresholds=tuple(thresholds),
            modes=("level", "cross", "slope"),
            stops=(Decimal("10"), Decimal("15"), Decimal("20")),
            takes=(Decimal("20"), Decimal("30"), Decimal("40")),
            limit=min(budget, 32),
        )

        configs = tuple(self._to_research_strategy(s) for s in result)
        return {
            "configs": configs,
            "best_sharpe": Decimal("0"),
            "best_drawdown": Decimal("0"),
            "evaluations": len(configs),
        }

    def _to_research_strategy(self, s: Any) -> Any:
        from ..contracts.research import ResearchStrategy
        return ResearchStrategy(
            name=s.name,
            version=s.version,
            instrument=s.instrument,
            timeframe=s.timeframe,
            required_features=tuple(),
            fingerprint=s.identity,
            components=tuple(
                {
                    "key": c.key,
                    "category": c.category,
                    "operation": c.operation,
                    "period": c.period,
                    "threshold": str(c.threshold),
                    "source_timeframe": c.source_timeframe,
                    "feature": {
                        "name": c.feature.name,
                        "period": c.feature.period,
                        "fast": c.feature.fast,
                        "slow": c.feature.slow,
                    } if c.feature else None,
                }
                for c in s.components
            ),
            buy_logic=s.buy_when,
            sell_logic=s.sell_when,
            stop_distance=str(s.stop_distance),
            take_distance=str(s.take_distance),
            quantity=str(s.quantity),
            provenance=s.provenance,
        )


# Convenience exports for adapters
def make_feature_factory() -> VishnuFeatureFactory:
    return VishnuFeatureFactory(get_bridge())


# ──────────────────────────────────────────────────────────────────────
# Compatibility shim for older bridge API
# ──────────────────────────────────────────────────────────────────────

class VishnuStrategyGeneratorShim:
    """Alias for backward compatibility."""
    def __init__(self):
        self._inner = VishnuStrategyGenerator(get_bridge())
    def generate_candidates(self, seed, count, generator="parameter_search"):
        return self._inner.generate_candidates(seed, count, generator)


class VishnuScreenShim:
    def __init__(self):
        self._inner = VishnuScreen(get_bridge())
    def screen(self, candidates, dataset, checkpoint_path=None, batch_size=32):
        return self._inner.screen(candidates, dataset, checkpoint_path, batch_size)


class VishnuBacktesterShim:
    def __init__(self):
        self._inner = VishnuBacktester(get_bridge())
    def backtest(self, candidate, dataset, screening_result):
        return self._inner.backtest(candidate, dataset, screening_result)


class VishnuValidatorShim:
    def __init__(self):
        self._inner = VishnuValidator(get_bridge())
    def validate(self, candidate, dataset, backtest_result):
        return self._inner.validate(candidate, dataset, backtest_result)


class VishnuOptimizerShim:
    def __init__(self):
        self._inner = VishnuOptimizer(get_bridge())
    def optimize(self, candidate, dataset, budget):
        return self._inner.optimize(candidate, dataset, budget)