"""V11 Frozen Engine Adapter — thin wrapper around Codex V11 research engine.

This adapter translates Night Backtester contracts to V11 types and back,
reusing the authoritative frozen engine directly. No research logic is
duplicated here — all screening, economic replay, and validation are
delegated to V11's run_research_job().

V11 Engine: trishul_v2_v11/research/backtesting/research_job.py
Interface: trishul_v2_v11/docs/research/backtesting/V11_FROZEN_INTEGRATION_INTERFACE.md
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..contracts.research import (
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ResearchStrategy,
    ValidationEvidence,
    ValidationStageResult,
    Eligibility,
    ScreeningResult,
    BacktestResult,
    BacktestMetrics,
    ComputeProvider,
    Partition,
    ResearchBar,
    SessionGap,
)
from ..contracts.checkpoint import PipelineCheckpoint, CheckpointMetadata, PipelinePhase


# ──────────────────────────────────────────────────────────────────────
# V11 Type Imports (lazy to avoid hard dependency at import time)
# ──────────────────────────────────────────────────────────────────────

class V11Unavailable(RuntimeError):
    """V11 frozen engine not available at expected path."""


def _load_v11_modules() -> dict[str, Any]:
    """Load V11 frozen engine modules from the Codex worktree."""
    import importlib.util
    import sys

    # Try multiple possible locations
    base_dir = Path(__file__).resolve().parents[3]
    possible_paths = [
        base_dir / "trishul_v2_v11",
        base_dir / ".." / "trishul_v2_v11",
        Path("C:/Users/motwa/Downloads/TradingProjects/trishul_v2_v11"),
        Path("/c/Users/motwa/Downloads/TradingProjects/trishul_v2_v11"),
    ]

    v11_path = None
    for p in possible_paths:
        resolved = p.resolve()
        if resolved.exists():
            v11_path = resolved
            break

    if v11_path is None:
        raise V11Unavailable(
            f"V11 frozen engine not found in any of: {[str(p) for p in possible_paths]}. "
            "Ensure trishul_v2_v11 is cloned alongside TRISHUL-night-backtester."
        )

    research_path = v11_path / "research" / "backtesting"
    if not research_path.exists():
        raise V11Unavailable(f"V11 research backtesting path not found: {research_path}")

    # Add research_path to sys.path so V11 modules can import each other
    if str(research_path) not in sys.path:
        sys.path.insert(0, str(research_path))

    modules = {}
    required = [
        "research_job",
        "research_factory",
        "shared_features",
        "strategy_v5",
        "strategy_v6",
        "scalable_screen",
        "validation_v8",
        "pipeline_v6",
        "economic_simulator",
        "trade_analytics",
    ]

    for mod_name in required:
        mod_path = research_path / f"{mod_name}.py"
        if not mod_path.exists():
            raise V11Unavailable(f"Required V11 module not found: {mod_path}")
        spec = importlib.util.spec_from_file_location(mod_name, mod_path)
        if spec is None or spec.loader is None:
            raise V11Unavailable(f"Cannot load module spec: {mod_path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        spec.loader.exec_module(module)
        modules[mod_name] = module

    return modules


def _unwire(value: Any) -> Any:
    """Decode V11 tagged JSON values back to Python types.

    V11 encodes exact financial scalars as:
    - {"decimal": "value"} for Decimal
    - {"fraction": [numerator, denominator]} for Fraction
    - Arrays and objects are encoded recursively
    """
    if isinstance(value, dict):
        if set(value.keys()) == {"decimal"}:
            return Decimal(value["decimal"])
        if set(value.keys()) == {"fraction"} and isinstance(value["fraction"], list) and len(value["fraction"]) == 2:
            return Fraction(value["fraction"][0], value["fraction"][1])
        # Recursive decode for nested objects
        return {k: _unwire(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_unwire(item) for item in value]
    return value


def _decode_v11_result(result: dict) -> dict:
    """Decode a V11 result dict with tagged financial values."""
    return _unwire(result)


def _json_safe(value: Any) -> Any:
    """Keep exact V11 scalars and nested evidence stable in JSON reports and memory."""
    if isinstance(value, Fraction):
        return {"fraction": [value.numerator, value.denominator]}
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


# ──────────────────────────────────────────────────────────────────────
# Translation: Night Backtester → V11
# ──────────────────────────────────────────────────────────────────────

def _nb_bar_to_v11_bar(nb_bar: ResearchBar) -> Any:
    """Translate Night Backtester ResearchBar to V11 Bar."""
    v11_factory = _load_v11_modules()["research_factory"]
    return v11_factory.Bar(
        event_at=nb_bar.event_at,
        available_at=nb_bar.available_at,
        open=nb_bar.open,
        high=nb_bar.high,
        low=nb_bar.low,
        close=nb_bar.close,
        timeframe=nb_bar.timeframe,
        volume=nb_bar.volume,
        volume_kind=nb_bar.volume_kind,
    )


def _nb_session_gap_to_v11(nb_gap: SessionGap) -> Any:
    """Translate Night Backtester SessionGap to V11 SessionGap."""
    v11_factory = _load_v11_modules()["research_factory"]
    return v11_factory.SessionGap(
        previous_at=nb_gap.previous_at,
        next_at=nb_gap.next_at,
        reason=nb_gap.reason,
    )


def _nb_dataset_to_v11_window(dataset: ResearchDataset) -> Any:
    """Translate Night Backtester ResearchDataset to V11 ScreenWindow."""
    v11_job = _load_v11_modules()["research_job"]
    v11_factory = _load_v11_modules()["research_factory"]

    bars = tuple(_nb_bar_to_v11_bar(b) for b in dataset.bars)
    session_gaps = tuple(_nb_session_gap_to_v11(g) for g in dataset.session_gaps)

    return v11_job.ScreenWindow(
        id=f"{dataset.instrument}_{dataset.timeframe}_{dataset.version}",
        instrument=dataset.instrument,
        timeframe=dataset.timeframe,
        bars=bars,
        decision_start=dataset.decision_start,
        session_gaps=session_gaps,
    )


def _create_v11_instrument(dataset: ResearchDataset) -> Any:
    """Create V11 Instrument from dataset (synthetic defaults)."""
    v11_sim = _load_v11_modules()["economic_simulator"]
    # Synthetic FX instrument defaults
    return v11_sim.Instrument(
        symbol=dataset.instrument,
        quote_currency="USD",
        contract_size=Decimal("100000"),
        tick_size=Decimal("0.00001"),
        tick_value=Decimal("1"),
        tick_value_currency="USD",
        point_size=Decimal("0.0001"),
        pip_size=Decimal("0.0001"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        session_start=datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc).time(),
        session_end=datetime(2024, 1, 1, 23, 59, tzinfo=timezone.utc).time(),
        rollover=datetime(2024, 1, 1, 17, 0, tzinfo=timezone.utc).time(),
    )


def _create_v11_account() -> Any:
    """Create V11 AccountConfig (synthetic research account)."""
    v11_sim = _load_v11_modules()["economic_simulator"]
    return v11_sim.AccountConfig(
        id="research",
        currency="USD",
        starting_balance=Decimal("10000"),
        leverage=Decimal("30"),
        risk_limit=Decimal("0.1"),
        latency=__import__("datetime").timedelta(0),
        slippage=Decimal("0"),
        commission_per_lot=Decimal("0"),
        swap_per_lot_per_day=Decimal("0"),
        gap_stress=Decimal("0"),
    )


def _nb_strategy_to_v11_composed(strategy: ResearchStrategy) -> Any:
    """Translate Night Backtester ResearchStrategy to V11 ComposedStrategy."""
    v11_strat_v6 = _load_v11_modules()["strategy_v6"]
    v11_shared = _load_v11_modules()["shared_features"]

    components = []
    for c in strategy.components:
        # c is a tuple of (indicator_name, param_set) in NB, but V11 needs Component
        if isinstance(c, tuple) and len(c) == 2:
            # Legacy format: (name, params_string)
            name, params = c
            param_dict = {}
            for part in params.split(","):
                if "=" in part:
                    k, v = part.split("=", 1)
                    param_dict[k.strip()] = v.strip()

            feature = None
            if name in {"sma", "ema", "rsi", "macd", "atr", "bb_upper", "bb_lower"}:
                period = int(param_dict.get("period", 14))
                feature = v11_shared.FeatureSpec(name=name, period=period)

            # Determine operation based on indicator type and params
            operation = "feature_above" if "above" in params else "feature_below"
            # Default to feature_above for common indicators
            if name in {"sma", "ema"}:
                operation = "feature_above"
            elif name == "rsi":
                # RSI could be above/below threshold
                operation = "feature_above"

            components.append(v11_strat_v6.Component(
                key=f"{name}_{param_dict.get('period', '14')}",
                category="indicator",
                operation=operation,
                period=int(param_dict.get("period", 14)),
                threshold=Decimal(param_dict.get("threshold", "0")),
                feature=feature,
            ))
        elif isinstance(c, dict):
            feature = None
            if c.get("feature"):
                f = c["feature"]
                feature = v11_shared.FeatureSpec(
                    name=f["name"],
                    period=f.get("period", 14),
                    fast=f.get("fast", 12),
                    slow=f.get("slow", 26),
                )
            other_feature = None
            if c.get("other_feature"):
                of = c["other_feature"]
                other_feature = v11_shared.FeatureSpec(
                    name=of["name"],
                    period=of.get("period", 14),
                    fast=of.get("fast", 12),
                    slow=of.get("slow", 26),
                )

            components.append(v11_strat_v6.Component(
                key=c["key"],
                category=c.get("category", "indicator"),
                operation=c.get("operation", "feature_above"),
                period=c.get("period", 14),
                threshold=Decimal(str(c.get("threshold", "0"))),
                source_timeframe=c.get("source_timeframe"),
                feature=feature,
                other_feature=other_feature,
                lookback=c.get("lookback", 1),
                sequence_length=c.get("sequence_length", 1),
            ))

    # Reconstruct expressions using V11 Expr constructor directly
    # buy_when: components with feature_above operation
    # sell_when: components with feature_below operation
    buy_components = [c for c in components if c.operation == "feature_above"]
    sell_components = [c for c in components if c.operation == "feature_below"]

    def make_expr(component_list):
        if not component_list:
            return v11_strat_v6.Expr("leaf", key="dummy")
        if len(component_list) == 1:
            return v11_strat_v6.Expr("leaf", key=component_list[0].key)
        # Combine multiple with AND
        expr = v11_strat_v6.Expr("leaf", key=component_list[0].key)
        for comp in component_list[1:]:
            expr = v11_strat_v6.Expr("and", children=(expr, v11_strat_v6.Expr("leaf", key=comp.key)))
        return expr

    buy_when = make_expr(buy_components)
    sell_when = make_expr(sell_components)
    exit_buy_when = sell_when
    exit_sell_when = buy_when

    # Parse risk configuration
    risk = strategy.risk_configuration
    stop = Decimal("10")
    take = Decimal("20")
    qty = Decimal("0.1")
    for part in risk.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() == "stop":
                stop = Decimal(v.strip())
            elif k.strip() == "take":
                take = Decimal(v.strip())
            elif k.strip() == "qty":
                qty = Decimal(v.strip())

    return v11_strat_v6.ComposedStrategy(
        name=strategy.name,
        version=strategy.version,
        instrument=strategy.instrument,
        timeframe=strategy.timeframe,
        components=tuple(sorted(components, key=lambda c: c.key)),
        buy_when=buy_when,
        sell_when=sell_when,
        exit_buy_when=exit_buy_when,
        exit_sell_when=exit_sell_when,
        stop_distance=stop,
        take_distance=take,
        quantity=qty,
        provenance=strategy.lineage,
    )


def _create_v11_candidate_factory(v11_strategies: list[Any] | None = None, nb_strategies: list[ResearchStrategy] | None = None):
    """Create a lazy candidate factory for V11 ResearchJob.

    Prefers V11 ComposedStrategy objects directly (executable), falls back to
    converting NB ResearchStrategy (not executable, for testing only).
    """
    if v11_strategies is not None:
        strategies = v11_strategies
    elif nb_strategies is not None:
        strategies = [_nb_strategy_to_v11_composed(s) for s in nb_strategies]
    else:
        strategies = []

    def factory() -> Iterator:
        for s in strategies:
            yield s

    return factory


def _compute_v11_semantic_fingerprint(
    v11_strategy: Any,
    dataset: ResearchDataset,
    engine_version: str = "v11",
) -> str:
    """Compute semantic fingerprint including dataset manifest, config, and engine version.

    This ensures deduplication is aware of:
    - Strategy identity (V11 configuration_digest)
    - Dataset manifest hash
    - Research configuration (partition, decision_start, etc.)
    - Engine version
    """
    import hashlib
    from decimal import Decimal

    config_data = {
        "strategy_config_digest": v11_strategy.configuration_digest,
        "dataset_manifest": dataset.manifest_hash,
        "dataset_version": dataset.version,
        "dataset_partition": str(dataset.partition),
        "dataset_decision_start": dataset.decision_start,
        "dataset_instrument": dataset.instrument,
        "dataset_timeframe": dataset.timeframe,
        "engine_version": engine_version,
    }
    payload = json.dumps(config_data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


# ──────────────────────────────────────────────────────────────────────
# Translation: V11 → Night Backtester
# ──────────────────────────────────────────────────────────────────────

def _v11_screen_to_nb_screening_result(v11_screen: dict, candidate: ResearchStrategy) -> ScreeningResult:
    """Translate V11 screen result to Night Backtester ScreeningResult."""
    # Decode any tagged values
    screen = _decode_v11_result(v11_screen)
    status_map = {
        "rejected": Eligibility.REJECTED,
        "event_replay_required": Eligibility.DEFERRED,
        "deferred": Eligibility.DEFERRED,
        "screened": Eligibility.SCREENED,
    }
    return ScreeningResult(
        candidate_id=screen.get("candidate", candidate.fingerprint),
        fingerprint=screen.get("fingerprint", candidate.fingerprint),
        status=status_map.get(screen.get("status", "deferred"), Eligibility.DEFERRED),
        matched_bars=screen.get("matched_bars"),
        reasons=tuple(screen.get("reasons", ())),
        engine=screen.get("engine", "v11_vector"),
        resumed=screen.get("resumed", False),
    )


def _v11_economic_to_nb_backtest_result(v11_economic: dict, candidate: ResearchStrategy) -> BacktestResult:
    """Translate V11 economic result to Night Backtester BacktestResult."""
    # Decode tagged values
    economic = _decode_v11_result(v11_economic)
    return BacktestResult(
        candidate_id=economic.get("candidate", candidate.fingerprint),
        status=Eligibility.REJECTED if economic.get("status") == "rejected" else Eligibility.VALIDATED,
        net_profit=economic.get("marked_net", Decimal("0")),
        max_drawdown=economic.get("max_equity_drawdown", Decimal("0")),
        profit_factor=None,  # V11 doesn't expose directly
        sharpe=None,  # V11 doesn't expose directly
        total_trades=economic.get("complete_trades", 0),
        equity_curve_hash=None,
        trades_hash=None,
        compute_seconds=0.0,
    )


def _v11_validation_to_nb_validation_evidence(v11_validation: dict, candidate: ResearchStrategy, dataset_hash: str) -> ValidationEvidence:
    """Translate V11 validation result to Night Backtester ValidationEvidence."""
    # Decode tagged values
    validation = _decode_v11_result(v11_validation)
    stages = []
    now = datetime.now(timezone.utc)

    # Walk-forward folds
    folds = validation.get("folds", [])
    stages.append(ValidationStageResult(
        stage=1,
        name="walk_forward",
        passed=len(folds) > 0 and all(f["test"]["complete_trades"] > 0 for f in folds),
        details={"folds": folds},
        timestamp=now,
    ))

    # Monte Carlo
    mc = validation.get("monte_carlo_net", [])
    stages.append(ValidationStageResult(
        stage=2,
        name="monte_carlo",
        passed=len(mc) > 0 and all(x > 0 for x in mc),
        details={"samples": [str(x) for x in mc]},
        timestamp=now,
    ))

    # Sensitivity
    sens = validation.get("sensitivity", [])
    stages.append(ValidationStageResult(
        stage=3,
        name="sensitivity",
        passed=len(sens) > 0,
        details={"variants": sens},
        timestamp=now,
    ))

    # Execution stress
    stress = validation.get("execution_stress", [])
    stages.append(ValidationStageResult(
        stage=4,
        name="execution_stress",
        passed=len(stress) > 0,
        details={"stresses": stress},
        timestamp=now,
    ))

    passed = validation.get("eligible_for_review", False)
    rejection_reasons = [] if passed else ["validation_failed"]

    return ValidationEvidence(
        strategy_fingerprint=candidate.fingerprint,
        dataset_hash=dataset_hash,
        stages=tuple(stages),
        started_at=now,
        completed_at=now if passed else None,
        rejected_at_stage=None if passed else 1,
        rejection_reason="; ".join(rejection_reasons) if rejection_reasons else None,
    )


def _v11_eligibility_to_nb_status(v11_eligibility: str) -> Eligibility:
    """Translate V11 eligibility string to Night Backtester Eligibility."""
    mapping = {
        "rejected": Eligibility.REJECTED,
        "deferred": Eligibility.DEFERRED,
        "awaiting_independent_review": Eligibility.AWAITING_REVIEW,
    }
    return mapping.get(v11_eligibility, Eligibility.REJECTED)


# ──────────────────────────────────────────────────────────────────────
# Main Adapter Class
# ──────────────────────────────────────────────────────────────────────

@dataclass(frozen=True, slots=True)
class V11ExecutionResult:
    """Result of executing a V11 research job."""
    job_id: str
    outcomes: list[ResearchOutcome]
    checkpoint_record: dict | None  # V11 job.to_record() for resume
    compute_seconds: float
    status: str  # completed, failed, partial


class V11ResearchEngine:
    """Adapter for V11 frozen research engine.

    Wraps run_research_job() and handles translation between
    Night Backtester contracts and V11 types.
    """

    def __init__(self, checkpoint_dir: Path | None = None):
        self._modules = _load_v11_modules()
        self._research_job = self._modules["research_job"]
        self._checkpoint_dir = checkpoint_dir or Path(".night_backtester/checkpoints")

    def create_research_job(
        self,
        nb_job: ResearchJob,
        strategies: list[ResearchStrategy],
        dataset: ResearchDataset,
        v11_strategies: list[Any] | None = None,
    ) -> Any:
        """Create V11 ResearchJob from Night Backtester job and strategies.

        Computes train/test/step to satisfy V11 validation constraints:
        - train < available_bars (where available_bars = len(bars) - decision_start)
        - test <= available_bars - train
        - 1 <= step <= 32

        Args:
            v11_strategies: Optional pre-built V11 ComposedStrategy objects (executable).
                           If not provided, converts from NB ResearchStrategy.
        """
        window = _nb_dataset_to_v11_window(dataset)
        instrument = _create_v11_instrument(dataset)
        account = _create_v11_account()
        candidate_factory = _create_v11_candidate_factory(v11_strategies=v11_strategies, nb_strategies=strategies)
        checkpoint_path = self._checkpoint_dir / f"{nb_job.job_id}.sqlite"
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

        available = len(window.bars) - window.decision_start
        # Ensure valid ranges: train < available, test <= available - train, test >= 3
        max_train = max(1, available - 3)
        train = min(50, max_train)
        remaining = available - train
        test = min(20, max(3, remaining))
        step = min(10, max(1, test // 2))

        return self._research_job.ResearchJob(
            id=nb_job.job_id,
            window=window,
            candidate_factory=candidate_factory,
            expected_candidates=len(strategies),
            instrument=instrument,
            account=account,
            spread=Decimal("0.0001"),
            max_fill=Decimal("0.01"),
            portfolio_limit=Decimal("1"),
            checkpoint_path=checkpoint_path,
            train=train,
            test=test,
            step=step,
            higher_bars=None,
            max_replays=8,
            candidate_source_id="night_backtester_v11",
        )

    def execute_job(self, v11_job: Any, original_strategies: list[ResearchStrategy] | None = None,
                    dataset_hash: str | None = None) -> V11ExecutionResult:
        """Execute V11 research job and translate results.

        Propagates V11 errors directly; does not silently catch.
        """
        start_time = datetime.now(timezone.utc)
        outcomes = []

        # Get the candidate factory to map results back to NB strategies
        candidate_list = list(v11_job.candidate_factory())
        candidates_by_id = {c.identity: c for c in candidate_list}

        # Build NB strategies from V11 candidates for result mapping
        nb_strategies = {}
        for v11_cand in candidate_list:
            from ..contracts.research import ResearchStrategy
            nb_strat = ResearchStrategy(
                name=v11_cand.name,
                version=v11_cand.version,
                instrument=v11_cand.instrument,
                timeframe=v11_cand.timeframe,
                components=tuple(
                    (c.key, f"period={c.period}") for c in v11_cand.components
                ),
                indicators=tuple(c.key for c in v11_cand.components),
                regime_filters=(),
                risk_configuration=f"stop={v11_cand.stop_distance},take={v11_cand.take_distance},qty={v11_cand.quantity}",
                lineage=v11_cand.provenance,
                generator="rule",
                required_features=tuple(),
                resolution="bar",
            )
            nb_strategies[v11_cand.identity] = nb_strat

        if original_strategies is not None:
            nb_strategies = dict(zip((c.identity for c in candidate_list), original_strategies))
        dataset_hash = dataset_hash or hashlib.sha256(v11_job.window.id.encode()).hexdigest()

        # Run V11 job - errors propagate to caller for proper handling
        for result in self._research_job.run_research_job(v11_job):
            # Decode tagged values in the result
            result = _decode_v11_result(result)

            v11_candidate = candidates_by_id.get(result["candidate"])
            if v11_candidate is None:
                continue

            nb_strategy = nb_strategies.get(v11_candidate.identity)
            if nb_strategy is None:
                continue

            eligibility = _v11_eligibility_to_nb_status(result["eligibility"])

            # Build outcome incrementally as stages complete
            screening_result = None
            backtest_metrics = None
            validation_evidence = None
            economic_replay = None

            if result.get("screen"):
                screening_result = _json_safe(dataclasses.asdict(
                    _v11_screen_to_nb_screening_result(result["screen"], nb_strategy)))

            if result.get("economic"):
                economic_replay = _json_safe(result["economic"])
                bt_result = _v11_economic_to_nb_backtest_result(result["economic"], nb_strategy)
                def as_decimal(value):
                    return (Decimal(value.numerator) / Decimal(value.denominator)
                            if isinstance(value, Fraction) else Decimal(value))
                backtest_metrics = BacktestMetrics(
                    net_profit=as_decimal(bt_result.net_profit),
                    max_equity_drawdown=as_decimal(bt_result.max_drawdown),
                    profit_factor=bt_result.profit_factor,
                    win_rate=None,
                    expectancy=None,
                    sharpe=as_decimal(bt_result.sharpe) if bt_result.sharpe is not None else None,
                    sortino=None,
                    total_trades=bt_result.total_trades,
                    max_consecutive_wins=0,
                    max_consecutive_losses=0,
                    recovery_factor=None,
                    market_exposure=None,
                )

            if result.get("validation"):
                validation_evidence = _v11_validation_to_nb_validation_evidence(
                    result["validation"], nb_strategy, dataset_hash
                )
                validation_evidence = dataclasses.replace(
                    validation_evidence,
                    stages=tuple(dataclasses.replace(stage, details=_json_safe(stage.details))
                                 for stage in validation_evidence.stages),
                )

            outcome = ResearchOutcome(
                job_id=f"{result['job_id']}:{nb_strategy.fingerprint[:16]}",
                strategy_fingerprint=nb_strategy.fingerprint,
                dataset_hash=dataset_hash,
                status=eligibility,
                strategy=nb_strategy,  # Include strategy for reporting
                screening_result=screening_result,
                backtest_metrics=backtest_metrics,
                validation=validation_evidence,
                economic_replay=economic_replay,
                compute_seconds=0.0,  # V11 doesn't expose per-candidate timing
                provider=ComputeProvider.LOCAL,
                checkpoint_hash=None,
                completed_at=datetime.now(timezone.utc),
                reasons=tuple(result.get("deferred_reason", [])) if result.get("deferred_reason") else (),
                resumed=False,
            )
            outcomes.append(outcome)

        compute_seconds = (datetime.now(timezone.utc) - start_time).total_seconds()

        # Get checkpoint record for resume capability
        checkpoint_record = v11_job.to_record()

        return V11ExecutionResult(
            job_id=v11_job.id,
            outcomes=outcomes,
            checkpoint_record=checkpoint_record,
            compute_seconds=compute_seconds,
            status="completed" if outcomes else "no_candidates",
        )

    def screen_batch(
        self,
        strategies: list[ResearchStrategy],
        dataset: ResearchDataset,
        feature_factory: Any,
        v11_strategies: list[Any] | None = None,
    ) -> list[ScreeningResult]:
        """Screen a batch of strategies using V11 vectorized screening.

        Args:
            v11_strategies: Optional pre-built V11 ComposedStrategy objects (executable).
                           If not provided, converts from NB ResearchStrategy.
        """
        from ..contracts.research import ResearchJob
        import hashlib
        import json

        # Create a proper NB job with first strategy (representative)
        if not strategies:
            return []

        config_hash = hashlib.sha256(dataset.version.encode()).hexdigest()

        job_data = {
            "strategy": strategies[0].model_dump(mode="json"),
            "dataset": dataset.model_dump(mode="json"),
            "config": config_hash,
        }
        job_id = hashlib.sha256(
            json.dumps(job_data, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

        nb_job = ResearchJob(
            job_id=job_id,
            strategy=strategies[0],
            dataset=dataset,
            config_hash=config_hash,
            priority=0,
        )

        v11_job = self.create_research_job(nb_job, strategies, dataset, v11_strategies=v11_strategies)
        result = self.execute_job(v11_job)

        # Extract screening results from outcomes
        screening_results = []
        for outcome in result.outcomes:
            if outcome.screening_result:
                # Convert dict back to ScreeningResult
                screening_results.append(ScreeningResult(**outcome.screening_result))

        return screening_results

    def backtest(
        self,
        strategy: ResearchStrategy,
        dataset: ResearchDataset,
        screening_result: dict,
        feature_factory: Any,
    ) -> BacktestResult:
        """Run detailed economic replay for a single strategy using V11."""
        from ..contracts.research import ResearchJob
        import hashlib
        import json

        # Create NB job for single strategy
        config_hash = hashlib.sha256(dataset.version.encode()).hexdigest()

        job_data = {
            "strategy": strategy.model_dump(mode="json"),
            "dataset": dataset.model_dump(mode="json"),
            "config": config_hash,
        }
        job_id = hashlib.sha256(
            json.dumps(job_data, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

        nb_job = ResearchJob(
            job_id=job_id,
            strategy=strategy,
            dataset=dataset,
            config_hash=config_hash,
            priority=0,
        )

        v11_job = self.create_research_job(nb_job, [strategy], dataset)
        result = self.execute_job(v11_job)

        if result.outcomes and result.outcomes[0].backtest_metrics:
            bt = result.outcomes[0].backtest_metrics
            return BacktestResult(
                candidate_id=result.outcomes[0].job_id,
                status=result.outcomes[0].status,
                net_profit=bt.net_profit,
                max_drawdown=bt.max_equity_drawdown,
                profit_factor=bt.profit_factor,
                sharpe=bt.sharpe,
                total_trades=bt.total_trades,
                equity_curve_hash=None,
                trades_hash=None,
                compute_seconds=result.compute_seconds,
            )

        # Fallback
        return BacktestResult(
            candidate_id=job_id,
            status=Eligibility.REJECTED,
            net_profit=Decimal("0"),
            max_drawdown=Decimal("0"),
            profit_factor=None,
            sharpe=None,
            total_trades=0,
            equity_curve_hash=None,
            trades_hash=None,
            compute_seconds=result.compute_seconds,
        )

    def validate(
        self,
        strategy: ResearchStrategy,
        dataset: ResearchDataset,
        backtest_metrics: Any,
        feature_factory: Any,
    ) -> ValidationEvidence:
        """Run validation (walk-forward, Monte Carlo, stress) using V11."""
        from ..contracts.research import ResearchJob
        import hashlib
        import json

        # Create NB job for single strategy
        config_hash = hashlib.sha256(dataset.version.encode()).hexdigest()

        job_data = {
            "strategy": strategy.model_dump(mode="json"),
            "dataset": dataset.model_dump(mode="json"),
            "config": config_hash,
        }
        job_id = hashlib.sha256(
            json.dumps(job_data, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

        nb_job = ResearchJob(
            job_id=job_id,
            strategy=strategy,
            dataset=dataset,
            config_hash=config_hash,
            priority=0,
        )

        v11_job = self.create_research_job(nb_job, [strategy], dataset)
        result = self.execute_job(v11_job)

        if result.outcomes and result.outcomes[0].validation:
            return result.outcomes[0].validation

        # Fallback
        from ..contracts.research import ValidationEvidence, ValidationStageResult
        return ValidationEvidence(
            strategy_fingerprint=strategy.fingerprint,
            dataset_hash=dataset.manifest_hash,
            stages=(),
            started_at=datetime.now(timezone.utc),
            completed_at=None,
            rejected_at_stage=1,
            rejection_reason="validation_not_available",
        )

    def resume_job(
        self,
        checkpoint_record: dict,
        dataset: ResearchDataset,
        strategies: list[ResearchStrategy],
        v11_strategies: list[Any] | None = None,
    ) -> Any:
        """Resume a V11 job from checkpoint record with manifest validation.

        Uses ResearchJob.from_record() which validates:
        - Schema version (trishul.research.job.v1)
        - Candidate source ID matches
        - Economics configuration matches
        - Validation configuration matches
        - Full manifest round-trip equality (to_record() == record)
        """
        window = _nb_dataset_to_v11_window(dataset)
        instrument = _create_v11_instrument(dataset)
        account = _create_v11_account()
        checkpoint_path = self._checkpoint_dir / f"{checkpoint_record['id']}.sqlite"
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

        # Create candidate factory from strategies
        candidate_factory = _create_v11_candidate_factory(v11_strategies=v11_strategies,
                                                         nb_strategies=strategies)

        # from_record validates manifest and source consistency
        return self._research_job.ResearchJob.from_record(
            record=checkpoint_record,
            window=window,
            candidate_factory=candidate_factory,
            candidate_source_id=checkpoint_record["candidate_source_id"],
            instrument=instrument,
            account=account,
            checkpoint_path=checkpoint_path,
            higher_bars=None,
        )


def _create_v11_instrument_from_window(window: Any) -> Any:
    """Create V11 Instrument from ScreenWindow."""
    v11_sim = _load_v11_modules()["economic_simulator"]
    return v11_sim.Instrument(
        symbol=window.instrument,
        quote_currency="USD",
        contract_size=Decimal("100000"),
        tick_size=Decimal("0.00001"),
        tick_value=Decimal("1"),
        tick_value_currency="USD",
        point_size=Decimal("0.0001"),
        pip_size=Decimal("0.0001"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        session_start=datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc).time(),
        session_end=datetime(2024, 1, 1, 23, 59, tzinfo=timezone.utc).time(),
        rollover=datetime(2024, 1, 1, 17, 0, tzinfo=timezone.utc).time(),
    )


class V11JobExecutor:
    """Execute V11 research jobs via ComputeProvider.

    Ensures each V11 job is executed exactly once, preserving original
    strategy identity, evidence, and eligibility. Results are cached
    in the job's checkpoint record for durable resume.
    """

    def __init__(self, compute_provider, checkpoint_dir: Path | None = None):
        self.compute = compute_provider
        self._engine = V11ResearchEngine(checkpoint_dir)

    def prepare_job(
        self,
        nb_job: ResearchJob,
        strategies: list[ResearchStrategy],
        dataset: ResearchDataset,
        v11_strategies: list[Any] | None = None,
    ) -> PreparedJob:
        """Prepare a V11 job for execution."""
        v11_job = self._engine.create_research_job(nb_job, strategies, dataset, v11_strategies=v11_strategies)

        # Create resource request based on V11 job characteristics
        from night_backtester.ports.compute import ResourceRequest, PreparedJob
        resource_request = ResourceRequest(
            cpu_cores=1,
            memory_gb=2,
            max_duration_seconds=3600,
            gpu=False,
        )

        # Serialize V11 job for transport
        checkpoint_record = v11_job.to_record()
        payload = {
            "v11_checkpoint": checkpoint_record,
            "dataset": dataset.model_dump(mode="json"),
            "strategies": [s.model_dump(mode="json") for s in strategies],
            "v11_strategies": v11_strategies,
        }

        return PreparedJob(
            job_id=nb_job.job_id,
            payload=payload,
            input_paths=(),
            expected_output_paths=(),
            resource_request=resource_request,
            timeout_seconds=nb_job.timeout_seconds,
            max_retries=nb_job.max_retries,
        )

    def execute_job(self, prepared: PreparedJob, handle: ExecutionHandle) -> JobResults:
        """Execute a V11 job and return results.

        Reconstructs V11 job from checkpoint, executes via run_research_job(),
        and preserves original strategy identity and evidence.
        """
        # Deserialize V11 job from checkpoint
        checkpoint_record = prepared.payload["v11_checkpoint"]
        dataset = ResearchDataset(**prepared.payload["dataset"])
        strategies = [ResearchStrategy(**s) for s in prepared.payload["strategies"]]

        # Resume V11 job with manifest validation
        v11_job = self._engine.resume_job(
            checkpoint_record=checkpoint_record,
            dataset=dataset,
            strategies=strategies,
            v11_strategies=prepared.payload.get("v11_strategies"),
        )

        # Execute V11 pipeline once
        result = self._engine.execute_job(v11_job, strategies, dataset.manifest_hash)

        # Convert outcomes to job results
        from ..ports.compute import JobResults, ExecutionStatus
        return JobResults(
            job_id=prepared.job_id,
            status=ExecutionStatus.COMPLETED if result.status == "completed" else ExecutionStatus.FAILED,
            outcomes=tuple(result.outcomes),
            checkpoint=None,
            compute_seconds=result.compute_seconds,
            provider_metadata={"provider": self.compute.provider_id},
        )

    def get_checkpoint_record(self, nb_job: ResearchJob, strategies: list[ResearchStrategy], dataset: ResearchDataset, v11_strategies: list[Any] | None = None) -> dict:
        """Get V11 checkpoint record for a job without executing."""
        v11_job = self._engine.create_research_job(nb_job, strategies, dataset, v11_strategies=v11_strategies)
        return v11_job.to_record()


# ──────────────────────────────────────────────────────────────────────
# Checkpoint Integration
# ──────────────────────────────────────────────────────────────────────

def serialize_v11_job_for_checkpoint(v11_job: Any) -> dict:
    """Serialize V11 job for checkpoint storage."""
    return v11_job.to_record()


def deserialize_v11_job_from_checkpoint(record: dict, dataset: ResearchDataset, strategies: list[ResearchStrategy]) -> Any:
    """Deserialize V11 job from checkpoint record with manifest validation."""
    engine = V11ResearchEngine()
    return engine.resume_job(record, dataset, strategies)


__all__ = [
    "V11Unavailable",
    "V11ResearchEngine",
    "V11ExecutionResult",
    "serialize_v11_job_for_checkpoint",
    "deserialize_v11_job_from_checkpoint",
    "_nb_dataset_to_v11_window",
    "_nb_strategy_to_v11_composed",
    "_v11_screen_to_nb_screening_result",
    "_v11_economic_to_nb_backtest_result",
    "_v11_validation_to_nb_validation_evidence",
]
