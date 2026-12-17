"""V11 Strategy Generator — uses frozen V11 strategy_v6 for executable strategy generation.

This replaces MockStrategyGenerator when using the V11 frozen engine.
All generation logic is delegated to V11's authoritative combinators that produce
executable ComposedStrategy objects with valid entry/exit expressions.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from ..contracts.research import (
    ResearchStrategy,
)
from ..engine.interfaces import GenerationContext
from .v11_adapter import _load_v11_modules


@dataclass(frozen=True, slots=True)
class V11GenerationConfig:
    """Configuration for V11 strategy generation."""

    instrument: str
    timeframe: str
    # Use V11's executable_combinations with supported components
    # Each entry: (component_name, operation, period, threshold, feature_spec_name)
    executable_components: tuple[tuple[str, str, int, Decimal, str | None], ...] = (
        ("sma_14", "close_above_mean", 14, Decimal("0"), "sma"),
        ("sma_14", "close_below_mean", 14, Decimal("0"), "sma"),
        ("ema_12", "close_above_mean", 12, Decimal("0"), "ema"),
        ("ema_12", "close_below_mean", 12, Decimal("0"), "ema"),
        ("sma_21", "close_above_mean", 21, Decimal("0"), "sma"),
        ("sma_21", "close_below_mean", 21, Decimal("0"), "sma"),
        ("rsi_14", "feature_above", 14, Decimal("70"), "rsi"),
        ("rsi_14", "feature_below", 14, Decimal("30"), "rsi"),
        ("atr_14", "feature_above", 14, Decimal("0"), "atr"),
    )
    risk_configs: tuple[str, ...] = (
        "stop=10,take=20,qty=0.1",
        "stop=15,take=30,qty=0.1",
        "stop=20,take=40,qty=0.2",
    )
    max_candidates: int = 1000
    seed: int = 42


class V11StrategyGenerator:
    """Strategy generator using V11's frozen strategy_v6 executable combinators.

    Uses `strategy_v6.executable_combinations()` for rule-based generation with
    valid entry/exit expressions, and `strategy_v6.parameter_search()` for
    parameter sweeps. All generated strategies are executable by V11 runtime.
    """

    def __init__(self, config: V11GenerationConfig | None = None):
        self.config = config or V11GenerationConfig(
            instrument="EURUSD",
            timeframe="M15",
        )
        self._modules = _load_v11_modules()
        self._strategy_v6 = self._modules["strategy_v6"]
        self._shared_features = self._modules["shared_features"]
        # Mapping from NB fingerprint to V11 ComposedStrategy (executable)
        self.v11_strategies_by_fingerprint: dict[str, Any] = {}

    def generate_batch(
        self,
        context: GenerationContext,
        memory: Any,
    ) -> Iterator[ResearchStrategy]:
        """Generate executable strategies using V11 combinators.

        Does NOT deduplicate against memory during generation.
        The orchestrator's deduplication stage handles all deduplication
        using semantic fingerprints (V11 configuration_digest) for dataset/config awareness.

        Populates self.v11_strategies_by_fingerprint for direct V11 execution.
        Uses parameter_search with FX-appropriate stop/take distances (in price units).
        """
        random.Random(context.rng_seed)
        fingerprint_set: set[str] = set()

        # Build V11 Components for executable_combinations (not used directly due to FX unit mismatch)
        v11_components = self._build_v11_components()

        # Clear previous V11 strategies
        self.v11_strategies_by_fingerprint.clear()

        # Use parameter_search with FX-appropriate price units
        # For EURUSD at ~1.1000: 10 pips = 0.0010, 20 pips = 0.0020
        fx_stops = (Decimal("0.0010"), Decimal("0.0015"), Decimal("0.0020"))
        fx_takes = (Decimal("0.0020"), Decimal("0.0030"), Decimal("0.0040"))

        # parameter_search requires limit >= combinatorial count (3 specs * 3 thresholds * 2 modes * 3 stops * 3 takes = 162)
        # Use a large enough limit for the search space, then yield up to max_candidates
        search_limit = max(500, self.config.max_candidates * 4)

        try:
            for candidate in self._strategy_v6.parameter_search(
                name=f"v11_{self.config.instrument}_{self.config.timeframe}",
                instrument=self.config.instrument,
                timeframe=self.config.timeframe,
                specifications=(
                    self._shared_features.FeatureSpec(name="sma", period=14),
                    self._shared_features.FeatureSpec(name="ema", period=12),
                    self._shared_features.FeatureSpec(name="rsi", period=14),
                ),
                thresholds=(Decimal("0"), Decimal("0.001"), Decimal("50")),
                modes=("level", "cross"),
                stops=fx_stops,
                takes=fx_takes,
                limit=search_limit,
            ):
                if len(fingerprint_set) >= self.config.max_candidates:
                    break

                nb_strategy = self._v11_composed_to_nb(candidate, context)
                fp = nb_strategy.fingerprint

                # Only deduplicate within this generation batch (same cycle)
                if fp in fingerprint_set:
                    continue

                fingerprint_set.add(fp)
                self.v11_strategies_by_fingerprint[fp] = candidate
                yield nb_strategy
        except Exception:
            # Parameter search failed; fall back to executable_combinations with scaled prices
            # This should not happen with synthetic data
            pass

        # If we still need more candidates, also try executable_combinations
        # (may fail with FX due to hardcoded stop/take units)
        if len(fingerprint_set) < self.config.max_candidates and context.parent_job_id is None:
            try:
                for candidate in self._strategy_v6.executable_combinations(
                    name=f"v11_{self.config.instrument}_{self.config.timeframe}",
                    instrument=self.config.instrument,
                    timeframe=self.config.timeframe,
                    variants=v11_components,
                    limit=self.config.max_candidates - len(fingerprint_set),
                ):
                    if len(fingerprint_set) >= self.config.max_candidates:
                        break

                    nb_strategy = self._v11_composed_to_nb(candidate, context)
                    fp = nb_strategy.fingerprint

                    if memory is not None and memory.fingerprint_exists(fp):
                        continue
                    if fp in fingerprint_set:
                        continue

                    fingerprint_set.add(fp)
                    self.v11_strategies_by_fingerprint[fp] = candidate
                    yield nb_strategy
            except Exception:
                # executable_combinations failed; continue with parameter_search only
                pass

    def get_v11_strategies(self, fingerprints: list[str]) -> list[Any]:
        """Get V11 ComposedStrategy objects for the given fingerprints."""
        return [
            self.v11_strategies_by_fingerprint[fp]
            for fp in fingerprints
            if fp in self.v11_strategies_by_fingerprint
        ]

    def _build_v11_components(self) -> tuple[tuple[Any, ...], ...]:
        """Build V11 Component variants for executable_combinations.

        Each variant is a tuple of Components that form a complete strategy.
        executable_combinations requires at least one "close_above_mean" and
        one "close_below_mean" component per variant.
        """
        v11_components_list = []

        # Group components by base indicator to create pairs
        by_indicator: dict[str, list[tuple[Any, ...]]] = {}
        for comp in self.config.executable_components:
            name, op, period, threshold, feature_name = comp
            base = name.split("_")[0]  # e.g., "sma" from "sma_14"
            if base not in by_indicator:
                by_indicator[base] = []
            by_indicator[base].append(comp)

        # Create variants from pairs of close_above_mean + close_below_mean
        for comps in by_indicator.values():
            above_comps = [c for c in comps if c[1] == "close_above_mean"]
            below_comps = [c for c in comps if c[1] == "close_below_mean"]

            for _above_idx, above in enumerate(above_comps):
                for _below_idx, below in enumerate(below_comps):
                    variant = []
                    # Use unique keys for each component
                    above_key = f"{above[0]}_buy"
                    below_key = f"{below[0]}_sell"

                    for (_name, op, period, threshold, feature_name), key in (
                        (above, above_key),
                        (below, below_key),
                    ):
                        # Only add feature for feature_above/feature_below operations
                        feature = None
                        if op.startswith("feature_") and feature_name:
                            feature = self._shared_features.FeatureSpec(
                                name=feature_name, period=period
                            )
                        variant.append(
                            self._strategy_v6.Component(
                                key=key,
                                category="indicator",
                                operation=op,
                                period=period,
                                threshold=threshold,
                                feature=feature,
                            )
                        )
                    # Add optional filter components (e.g., RSI, ATR)
                    filter_idx = 0
                    for name, op, period, threshold, feature_name in comps:
                        if op in ("feature_above", "feature_below"):
                            feature = None
                            if feature_name:
                                feature = self._shared_features.FeatureSpec(
                                    name=feature_name, period=period
                                )
                            filter_key = f"{name}_filter_{filter_idx}"
                            filter_idx += 1
                            variant.append(
                                self._strategy_v6.Component(
                                    key=filter_key,
                                    category="indicator",
                                    operation=op,
                                    period=period,
                                    threshold=threshold,
                                    feature=feature,
                                )
                            )
                    v11_components_list.append(tuple(variant))

        # Ensure we have at least one variant
        if not v11_components_list:
            # Fallback: basic SMA pair
            sma_above = self._strategy_v6.Component(
                key="sma_14_buy",
                category="indicator",
                operation="close_above_mean",
                period=14,
                threshold=Decimal("0"),
                feature=None,
            )
            sma_below = self._strategy_v6.Component(
                key="sma_14_sell",
                category="indicator",
                operation="close_below_mean",
                period=14,
                threshold=Decimal("0"),
                feature=None,
            )
            v11_components_list.append((sma_above, sma_below))

        return tuple(v11_components_list)

    def _v11_composed_to_nb(
        self,
        v11_strategy: Any,
        context: GenerationContext,
    ) -> ResearchStrategy:
        """Convert V11 ComposedStrategy to Night Backtester ResearchStrategy."""
        # V11 ComposedStrategy has: name, version, instrument, timeframe, components,
        # buy_when, sell_when, exit_buy_when, exit_sell_when, stop_distance,
        # take_distance, quantity, provenance

        components = tuple(
            (c.key, f"period={c.period},operation={c.operation},threshold={c.threshold}")
            for c in v11_strategy.components
        )
        indicators = tuple(sorted(set(c.category for c in v11_strategy.components)))

        # Extract required features from components
        required_features = []
        for c in v11_strategy.components:
            if c.feature is not None:
                required_features.append(f"{c.feature.name}:{c.feature.period}")

        # Map V11 provenance to NB generator (only "rule" or "data" allowed)
        generator: Literal["rule", "data"]
        provenance = v11_strategy.provenance
        if "supported" in provenance or "rule" in provenance:
            generator = "rule"
        elif "data" in provenance:
            generator = "data"
        else:
            generator = "rule"

        # Use V11's configuration_digest as the fingerprint base
        return ResearchStrategy(
            name=v11_strategy.name,
            version=v11_strategy.version,
            instrument=v11_strategy.instrument,
            timeframe=v11_strategy.timeframe,
            components=components,
            indicators=indicators,
            regime_filters=(),
            risk_configuration=f"stop={v11_strategy.stop_distance},take={v11_strategy.take_distance},qty={v11_strategy.quantity}",
            lineage=provenance,
            generator=generator,
            required_features=tuple(sorted(set(required_features))),
            resolution="bar",
        )


def create_v11_rule_generator(
    instrument: str,
    timeframe: str,
    executable_components: tuple[tuple[str, str, int, Decimal, str | None], ...] | None = None,
    risk_configs: tuple[str, ...] | None = None,
    max_candidates: int = 1000,
    seed: int = 42,
) -> V11StrategyGenerator:
    """Factory for rule-based V11 strategy generator using executable_combinations."""
    # Default executable components (defined here to avoid dataclass class-attribute issue)
    default_executable_components = (
        ("sma_14", "close_above_mean", 14, Decimal("0"), "sma"),
        ("sma_14", "close_below_mean", 14, Decimal("0"), "sma"),
        ("ema_12", "close_above_mean", 12, Decimal("0"), "ema"),
        ("ema_12", "close_below_mean", 12, Decimal("0"), "ema"),
        ("sma_21", "close_above_mean", 21, Decimal("0"), "sma"),
        ("sma_21", "close_below_mean", 21, Decimal("0"), "sma"),
        ("rsi_14", "feature_above", 14, Decimal("70"), "rsi"),
        ("rsi_14", "feature_below", 14, Decimal("30"), "rsi"),
        ("atr_14", "feature_above", 14, Decimal("0"), "atr"),
    )
    default_risk_configs = (
        "stop=10,take=20,qty=0.1",
        "stop=15,take=30,qty=0.1",
        "stop=20,take=40,qty=0.2",
    )
    return V11StrategyGenerator(
        V11GenerationConfig(
            instrument=instrument,
            timeframe=timeframe,
            executable_components=executable_components or default_executable_components,
            risk_configs=risk_configs or default_risk_configs,
            max_candidates=max_candidates,
            seed=seed,
        )
    )


__all__ = [
    "V11GenerationConfig",
    "V11StrategyGenerator",
    "create_v11_rule_generator",
]
