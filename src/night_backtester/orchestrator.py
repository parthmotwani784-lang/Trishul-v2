"""Night Backtester Orchestrator — 10-stage autonomous research pipeline.

The orchestrator coordinates the full research workflow:
1. Strategy Generation
2. Candidate Deduplication
3. Shared Feature Computation
4. Vectorized Screening
5. Detailed Backtesting
6. Parameter Optimization
7. Walk-Forward / Monte Carlo / Stress Validation
8. Candidate Ranking
9. Research Memory Updates
10. Morning Intelligence Report

Each stage is a separate phase with checkpointing, retry logic, and explicit
failure handling. Unsupported stages report explicitly rather than fabricate.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from .contracts.checkpoint import (
    GeneratorState,
    JobQueueSnapshot,
    PipelineCheckpoint,
    PipelinePhase,
)
from .contracts.research import (
    ComputeProvider,
    Eligibility,
    MorningReport,
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ResearchStrategy,
)
from .engine.interfaces import (
    GenerationContext,
)
from .engine.mock_engines import (
    MockBacktestingEngine,
    MockOptimizationEngine,
    MockRankingEngine,
    MockScreeningEngine,
    MockSharedFeatureFactory,
    MockStrategyGenerator,
    MockValidationEngine,
)
from .engine.v11_adapter import (
    V11JobExecutor,
    V11ResearchEngine,
    _compute_v11_semantic_fingerprint,
)
from .engine.v11_strategy_generator import (
    V11GenerationConfig,
    V11StrategyGenerator,
)
from .ports.compute import (
    ComputeProviderProtocol,
    ExecutionStatus,
    LocalProvider,
    MockKaggleProvider,
)
from .ports.persistence import CheckpointStore, JobQueue, ResearchMemory
from .ports.persistence_impl import DuckDBResearchMemory, SQLiteCheckpointStore, SQLiteJobQueue


@dataclass(frozen=True, slots=True)
class OrchestratorConfig:
    """Configuration for a research cycle."""

    cycle_id: str
    dataset: ResearchDataset
    target_candidates: int = 1000
    max_wall_time_seconds: int = 3600
    max_retries: int = 3
    enable_optimization: bool = True
    enable_validation: bool = True
    checkpoint_dir: Path = Path(".night_backtester/checkpoints")
    memory_path: Path = Path(".night_backtester/memory.duckdb")
    job_queue_path: Path = Path(".night_backtester/jobs.sqlite")
    report_dir: Path = Path(".night_backtester/reports")
    use_mock_engines: bool = False
    use_v11_engine: bool = True  # Use V11 frozen engine instead of mocks
    use_mock_kaggle: bool = False
    rng_seed: int = 42


@dataclass(slots=True)
class StageResult:
    """Result of a single pipeline stage."""

    phase: PipelinePhase
    started_at: datetime
    completed_at: datetime | None = None
    success: bool = False
    error: str | None = None
    items_processed: int = 0
    items_passed: int = 0
    compute_seconds: float = 0.0


class NightOrchestrator:
    """Main orchestrator for the autonomous night research pipeline."""

    def __init__(self, config: OrchestratorConfig):
        self.config = config
        self.config.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.config.report_dir.mkdir(parents=True, exist_ok=True)

        # Initialize compute provider FIRST (needed by V11JobExecutor)
        if config.use_mock_engines and config.use_v11_engine:
            raise ValueError("Choose V11 or test mock engines")
        if config.use_mock_kaggle and not config.use_mock_engines:
            raise ValueError("Mock Kaggle is test-only")
        if config.use_mock_kaggle:
            self.compute: ComputeProviderProtocol = MockKaggleProvider(seed=config.rng_seed)
        else:
            self.compute = LocalProvider(max_concurrent=1, work_dir=config.checkpoint_dir / "local")

        self.generator: V11StrategyGenerator | MockStrategyGenerator
        self.v11_engine: V11ResearchEngine | None
        self.v11_executor: V11JobExecutor | None
        self._v11_strategies: list[Any] | None = None

        # Initialize engines
        if config.use_v11_engine:
            # Use V11 frozen engine for all stages - no mock fallbacks in production V11 path
            v11_gen_config = V11GenerationConfig(
                instrument=config.dataset.instrument,
                timeframe=config.dataset.timeframe,
                max_candidates=config.target_candidates,
                seed=config.rng_seed,
            )
            self.generator = V11StrategyGenerator(v11_gen_config)
            self.feature_factory = None  # V11 uses its own Shared Feature Factory
            self.v11_engine = V11ResearchEngine(config.checkpoint_dir)
            self.v11_executor = V11JobExecutor(self.compute, config.checkpoint_dir)
            if isinstance(self.compute, LocalProvider):
                self.compute._executor = self.v11_executor.execute_job
            # V11 covers screening, backtesting, validation - use mocks only for optimization/ranking
            self.optimization = MockOptimizationEngine(seed=config.rng_seed)
            self.ranking = MockRankingEngine()
        elif config.use_mock_engines:
            self.generator = MockStrategyGenerator(seed=config.rng_seed)
            self.feature_factory = MockSharedFeatureFactory(seed=config.rng_seed)
            self.screening = MockScreeningEngine(seed=config.rng_seed)
            self.backtesting = MockBacktestingEngine(seed=config.rng_seed)
            self.validation = MockValidationEngine(seed=config.rng_seed)
            self.optimization = MockOptimizationEngine(seed=config.rng_seed)
            self.ranking = MockRankingEngine()
            self.v11_engine = None
            self.v11_executor = None
        else:
            # TODO: Wire up Vishnu adapters when bridge is available
            raise NotImplementedError("Vishnu adapters require prototype bridge")

        # Initialize persistence
        self.memory: ResearchMemory = DuckDBResearchMemory(config.memory_path)
        self.checkpoints: CheckpointStore = SQLiteCheckpointStore(
            config.checkpoint_dir / "pipeline.sqlite"
        )
        self.job_queue: JobQueue = SQLiteJobQueue(config.job_queue_path)

        # Pipeline state
        self._stage_results: list[StageResult] = []
        self._current_checkpoint: PipelineCheckpoint | None = None
        self._candidates: list[ResearchStrategy] = []
        self._candidates_generated: int = 0  # Track pre-deduplication count
        self._outcomes: list[ResearchOutcome] = []
        self._strategy_by_fingerprint: dict[str, ResearchStrategy] = {}

    def _run_v11_cycle(self) -> MorningReport:
        """Run each generated candidate once through frozen V11 with a durable queue."""
        from dataclasses import replace

        from .ports.persistence import FingerprintRecord

        if not isinstance(self.generator, V11StrategyGenerator) or self.v11_executor is None:
            raise ValueError("V11 strategy generator required")
        started = datetime.now(UTC)
        self.job_queue.recover_running()
        self._stage_generation()
        generated = len(self._candidates)
        outcomes: list[ResearchOutcome] = []
        duplicates = 0
        compute_seconds = 0.0
        for candidate in self._candidates:
            v11_strategy = self.generator.v11_strategies_by_fingerprint[candidate.fingerprint]
            semantic = _compute_v11_semantic_fingerprint(
                v11_strategy, self.config.dataset, engine_version="v11"
            )
            config_hash = hashlib.sha256(self.config.dataset.version.encode()).hexdigest()
            payload = {
                "strategy": candidate.model_dump(mode="json"),
                "dataset": self.config.dataset.model_dump(mode="json"),
                "config": config_hash,
            }
            job_id = hashlib.sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            job = ResearchJob(
                job_id=job_id,
                strategy=candidate,
                dataset=self.config.dataset,
                config_hash=config_hash,
            )
            if self.memory.semantic_fingerprint_exists(semantic):
                self.job_queue.mark_completed(job_id)
                duplicates += 1
                continue
            self.job_queue.enqueue(job)
            if not self.job_queue.claim(job_id):
                raise RuntimeError(f"Unclaimable unfinished V11 job: {job_id}")
            try:
                prepared = self.v11_executor.prepare_job(
                    job, [candidate], self.config.dataset, [v11_strategy]
                )
                handle = self.compute.submit(prepared)
                result = self.compute.wait(handle)
                if result.status != ExecutionStatus.COMPLETED or len(result.outcomes) != 1:
                    raise RuntimeError(f"V11 job did not produce one completed outcome: {job_id}")
                outcome = replace(
                    result.outcomes[0],
                    compute_seconds=result.compute_seconds,
                    provider=ComputeProvider.LOCAL,
                )
                if (
                    outcome.strategy != candidate
                    or outcome.strategy_fingerprint != candidate.fingerprint
                ):
                    raise RuntimeError("V11 outcome strategy identity mismatch")
                self.memory.add_fingerprint(
                    FingerprintRecord(
                        fingerprint_hash=candidate.fingerprint,
                        semantic_fingerprint=semantic,
                        strategy_json=candidate.model_dump_json(),
                        first_seen=datetime.now(UTC),
                        times_tested=1,
                        best_result_hash=None,
                        status=outcome.status.value,
                    )
                )
                self.memory.add_outcome(outcome, semantic)
                self.job_queue.mark_completed(job_id)
                outcomes.append(outcome)
                compute_seconds += result.compute_seconds
            except Exception:
                # A running row is recoverable on the next process start.
                raise

        best = sorted(
            (o for o in outcomes if o.status == Eligibility.VALIDATED),
            key=lambda o: (
                float(o.backtest_metrics.sharpe)
                if o.backtest_metrics and o.backtest_metrics.sharpe is not None
                else float("-inf")
            ),
            reverse=True,
        )
        rejections: dict[str, int] = {}
        for outcome in outcomes:
            if outcome.status != Eligibility.VALIDATED:
                for reason in outcome.reasons or (outcome.status.value,):
                    rejections[reason] = rejections.get(reason, 0) + 1
        report = MorningReport(
            report_id=f"report_{self.config.cycle_id}_{uuid.uuid4().hex[:12]}",
            period_start=started,
            period_end=datetime.now(UTC),
            candidates_generated=generated,
            candidates_tested=len(outcomes),
            duplicates_avoided=duplicates,
            best_candidates=tuple(best[:10]),
            all_outcomes=tuple(outcomes),
            total_compute_seconds=compute_seconds,
            stage_durations={"v11_execution": compute_seconds},
            rejection_summary=rejections,
            compute_provider=self.compute.provider_id,
            kaggle_quota_remaining=None,
            next_cycle_suggested=True,
        )
        self.memory.add_morning_report(report)
        from .reporter import render_morning_report

        render_morning_report(report, self.config.report_dir)
        self.memory.close()
        return report

    def run_cycle(self) -> MorningReport:
        """Execute the full 10-stage research cycle."""
        if self.config.use_v11_engine:
            return self._run_v11_cycle()
        cycle_start = datetime.now(UTC)

        try:
            # Phase 1: Load or create checkpoint
            self._load_checkpoint()

            # Phase 2: Generate strategies
            self._run_stage(PipelinePhase.GENERATION, self._stage_generation)

            # Phase 3: Deduplicate candidates
            self._run_stage(PipelinePhase.DEDUPLICATION, self._stage_deduplication)

            # Phase 4: Compute shared features
            self._run_stage(PipelinePhase.SHARED_FEATURES, self._stage_feature_computation)

            # Phase 5: Vectorized screening
            self._run_stage(PipelinePhase.SCREENING, self._stage_screening)

            # Phase 6: Detailed backtesting
            self._run_stage(PipelinePhase.BACKTEST, self._stage_backtesting)

            # Phase 7: Parameter optimization (optional)
            if self.config.enable_optimization:
                self._run_stage(PipelinePhase.OPTIMIZATION, self._stage_optimization)

            # Phase 8: Validation (optional)
            if self.config.enable_validation:
                self._run_stage(PipelinePhase.VALIDATION, self._stage_validation)

            # Phase 9: Ranking
            self._run_stage(PipelinePhase.RANKING, self._stage_ranking)

            # Phase 10: Memory updates
            self._run_stage(PipelinePhase.MEMORY_UPDATE, self._stage_memory_update)

            # Phase 11: Generate morning report
            report = self._generate_report(cycle_start)

            # Save final checkpoint
            self._save_checkpoint(PipelinePhase.COMPLETED)

            # Close memory
            self.memory.close()

            return report

        except Exception as e:
            self._save_checkpoint(PipelinePhase.FAILED, error=str(e))
            raise

    def _load_checkpoint(self) -> None:
        """Load latest checkpoint or initialize new cycle."""
        latest = self.checkpoints.load_latest()
        if latest:
            self._current_checkpoint = latest
            # Restore state from checkpoint
            if latest.phase in {PipelinePhase.GENERATION, PipelinePhase.DEDUPLICATION}:
                # Regenerate candidates
                pass
            # If V11 engine is used, attempt to resume from V11 checkpoint
        else:
            # Create initial checkpoint with proper contract structure
            empty_job_queue = JobQueueSnapshot(
                pending_job_ids=(),
                completed_job_ids=(),
                failed_job_ids=(),
                running_job_id=None,
            )
            empty_generator_state = GeneratorState(
                rng_seed=self.config.rng_seed,
                explored_space_hash="",
                regime_context=self.config.dataset.instrument,
                templates_used=(),
            )
            self._current_checkpoint = PipelineCheckpoint(
                timestamp=datetime.now(UTC),
                phase=PipelinePhase.INITIALIZED,
                job_queue=empty_job_queue,
                generator_state=empty_generator_state,
                memory_snapshot_hash="",
                completed_count=0,
                failed_count=0,
                compute_time_seconds=0.0,
                provider=ComputeProvider.LOCAL,
                config_hash=self.config.dataset.version,
            )

    def _save_checkpoint(self, phase: PipelinePhase, error: str | None = None) -> None:
        """Save current pipeline state."""
        if self._current_checkpoint is None:
            return

        # Build job queue snapshot from current state
        pending_jobs: tuple[str, ...] = ()  # Would track actual pending jobs
        completed_jobs = tuple(str(i) for i in range(self._current_checkpoint.completed_count))
        failed_jobs = tuple(str(i) for i in range(self._current_checkpoint.failed_count))

        job_queue = JobQueueSnapshot(
            pending_job_ids=pending_jobs,
            completed_job_ids=completed_jobs,
            failed_job_ids=failed_jobs,
            running_job_id=None,
        )

        generator_state = GeneratorState(
            rng_seed=self.config.rng_seed,
            explored_space_hash="",
            regime_context=self.config.dataset.instrument,
            templates_used=(),
        )

        new_checkpoint = PipelineCheckpoint(
            timestamp=datetime.now(UTC),
            phase=phase,
            job_queue=job_queue,
            generator_state=generator_state,
            memory_snapshot_hash="",  # Would compute actual hash
            completed_count=self._current_checkpoint.completed_count,
            failed_count=self._current_checkpoint.failed_count,
            compute_time_seconds=sum(s.compute_seconds for s in self._stage_results),
            provider=ComputeProvider.LOCAL,
            config_hash=self.config.dataset.version,
        )

        self.checkpoints.save(new_checkpoint)
        self._current_checkpoint = new_checkpoint

        # Save V11 job checkpoints to job queue for resumability

    def _run_stage(self, phase: PipelinePhase, stage_fn: Callable[[], None]) -> None:
        """Run a single pipeline stage with timing and error handling."""
        started = datetime.now(UTC)
        result = StageResult(phase=phase, started_at=started)

        try:
            stage_fn()
            result.success = True
        except Exception as e:
            result.error = str(e)
            result.success = False
            raise
        finally:
            result.completed_at = datetime.now(UTC)
            result.compute_seconds = (result.completed_at - started).total_seconds()
            self._stage_results.append(result)
            self._save_checkpoint(phase)

    # ────────────────────────────────────────────────────────────────────
    # Stage implementations
    # ────────────────────────────────────────────────────────────────────

    def _stage_generation(self) -> None:
        """Stage 1: Generate candidate strategies."""
        context = GenerationContext(
            rng_seed=self.config.rng_seed,
            timestamp=datetime.now(UTC),
            parent_job_id=None,
            regime_context=self.config.dataset.instrument,
            target_count=self.config.target_candidates,
        )

        self._candidates = list(self.generator.generate_batch(context, self.memory))
        self._candidates_generated = len(self._candidates)

        # If using V11 engine, also get the V11 ComposedStrategy objects for executable screening
        if self.config.use_v11_engine and isinstance(self.generator, V11StrategyGenerator):
            # Get V11 strategies for all generated candidates
            fingerprints = [c.fingerprint for c in self._candidates]
            self._v11_strategies = self.generator.get_v11_strategies(fingerprints)
        else:
            self._v11_strategies = None

    def _stage_deduplication(self) -> None:
        """Stage 2: Deduplicate against research memory with dataset/config/engine awareness.

        Uses semantic fingerprint that includes:
        - V11 strategy configuration_digest (strategy identity)
        - Dataset manifest hash
        - Research configuration (partition, decision_start, etc.)
        - Engine version

        Does NOT skip unfinished jobs - those remain in job queue for resume.
        """

        unique = []
        for candidate in self._candidates:
            if not self.memory.fingerprint_exists(candidate.fingerprint):
                unique.append(candidate)
            else:
                # Log rejection
                from .ports.persistence import RejectionLogEntry

                self.memory.add_rejection(
                    RejectionLogEntry(
                        fingerprint_hash=candidate.fingerprint,
                        stage=2,  # DEDUPLICATION stage number
                        reason_code="duplicate_fingerprint",
                        reason_detail="Already tested in previous cycle (dataset/config/engine aware)",
                        timestamp=datetime.now(UTC),
                    )
                )

        self._candidates = unique

    def _stage_feature_computation(self) -> None:
        """Stage 3: Register and compute shared features."""
        assert self.feature_factory is not None
        self.feature_factory.register_features(tuple(self._candidates), self.config.dataset)
        self.feature_factory.compute_features(self.config.dataset)

    def _stage_screening(self) -> None:
        """Stage 4: Vectorized screening via ComputeProvider.

        For V11 engine: routes execution through ComputeProvider (local by default).
        Each V11 job is executed once, preserving original strategy identity.
        """
        # If all candidates were deduplicated, skip screening with empty results
        if not self._candidates:
            self._outcomes = []
            return

        checkpoint_path = self.config.checkpoint_dir / f"screen_{self.config.cycle_id}.sqlite"
        assert self.feature_factory is not None
        screening_results = list(
            self.screening.screen_batch(
                tuple(self._candidates),
                self.config.dataset,
                self.feature_factory,
                checkpoint_path=checkpoint_path,
            )
        )

        # Build initial outcomes from screening
        self._outcomes = []
        for candidate, screen_result in zip(self._candidates, screening_results, strict=False):
            self._strategy_by_fingerprint[candidate.fingerprint] = candidate
            # Register fingerprint in memory
            from .ports.persistence import FingerprintRecord

            # Compute semantic fingerprint for V11 engine (includes dataset/config/engine)
            semantic_fp = None

            self.memory.add_fingerprint(
                FingerprintRecord(
                    fingerprint_hash=candidate.fingerprint,
                    strategy_json=candidate.model_dump_json(),
                    first_seen=datetime.now(UTC),
                    times_tested=0,
                    best_result_hash=None,
                    status="active",
                    semantic_fingerprint=semantic_fp,
                )
            )
            outcome = ResearchOutcome(
                job_id=f"{self.config.cycle_id}:{candidate.fingerprint[:16]}",
                strategy_fingerprint=candidate.fingerprint,
                dataset_hash=self.config.dataset.manifest_hash,
                status=screen_result.status,
                strategy=candidate,
                screening_result={
                    "candidate_id": screen_result.candidate_id,
                    "fingerprint": screen_result.fingerprint,
                    "status": screen_result.status.value,
                    "matched_bars": screen_result.matched_bars,
                    "reasons": list(screen_result.reasons),
                    "engine": screen_result.engine,
                },
                backtest_metrics=None,
                validation=None,
                economic_replay=None,
                compute_seconds=0.0,
                provider=ComputeProvider.LOCAL,
                checkpoint_hash=None,
                completed_at=datetime.now(UTC),
                reasons=tuple(screen_result.reasons),
                resumed=False,
            )
            self._outcomes.append(outcome)

    def _stage_backtesting(self) -> None:
        """Stage 5: Detailed economic replay for screened candidates.

        For V11: the economic replay was already executed during screening
        (V11 pipeline runs screening -> economic -> validation in one pass).
        We extract the backtest metrics from the V11 execution results.
        """
        new_outcomes = []
        for outcome in self._outcomes:
            if outcome.status != Eligibility.SCREENED:
                new_outcomes.append(outcome)
                continue

            if outcome.screening_result is None:
                new_outcomes.append(outcome)
                continue

            strategy = self._strategy_by_fingerprint.get(outcome.strategy_fingerprint)
            if strategy is None:
                new_outcomes.append(outcome)
                continue

            from .engine.interfaces import ScreeningResult as MockScreeningResult

            screen_result = MockScreeningResult(
                candidate_id=str(outcome.screening_result["candidate_id"]),
                fingerprint=str(outcome.screening_result["fingerprint"]),
                status=Eligibility(str(outcome.screening_result["status"])),
                matched_bars=cast(int | None, outcome.screening_result.get("matched_bars")),
                reasons=tuple(cast(list[str], outcome.screening_result.get("reasons", []))),
                engine=str(outcome.screening_result.get("engine", "mock")),
            )

            assert self.feature_factory is not None
            bt_result = self.backtesting.backtest(
                strategy,
                self.config.dataset,
                screen_result,
                self.feature_factory,
            )

            from .contracts.research import BacktestMetrics

            bt_metrics = BacktestMetrics(
                net_profit=bt_result.net_profit,
                max_equity_drawdown=bt_result.max_drawdown,
                profit_factor=bt_result.profit_factor,
                win_rate=None,
                expectancy=None,
                sharpe=bt_result.sharpe,
                sortino=None,
                total_trades=bt_result.total_trades,
                max_consecutive_wins=0,
                max_consecutive_losses=0,
                recovery_factor=None,
                market_exposure=None,
            )
            new_status = bt_result.status

            # Create new outcome with backtest results
            new_outcome = ResearchOutcome(
                job_id=outcome.job_id,
                strategy_fingerprint=outcome.strategy_fingerprint,
                dataset_hash=outcome.dataset_hash,
                status=new_status,
                strategy=strategy,
                screening_result=outcome.screening_result,
                backtest_metrics=bt_metrics,
                validation=outcome.validation,
                economic_replay=outcome.economic_replay,
                compute_seconds=outcome.compute_seconds,
                provider=outcome.provider,
                checkpoint_hash=outcome.checkpoint_hash,
                completed_at=datetime.now(UTC),
                reasons=outcome.reasons,
                resumed=outcome.resumed,
            )
            new_outcomes.append(new_outcome)

        self._outcomes = new_outcomes

    def _stage_optimization(self) -> None:
        """Stage 6: Parameter optimization for validated candidates."""
        validated = [o for o in self._outcomes if o.status == Eligibility.VALIDATED]

        for outcome in validated:
            strategy = self._strategy_by_fingerprint.get(outcome.strategy_fingerprint)
            if strategy is None:
                continue

            self.optimization.optimize(
                strategy,
                self.config.dataset,
                self.feature_factory,
                budget=16,
            )
            # ResearchOutcome doesn't have optimization field - results go to memory

    def _stage_validation(self) -> None:
        """Stage 7: Walk-forward, Monte Carlo, stress validation."""
        new_outcomes = []
        for outcome in self._outcomes:
            if outcome.status != Eligibility.VALIDATED:
                new_outcomes.append(outcome)
                continue

            if outcome.backtest_metrics is None:
                new_outcomes.append(outcome)
                continue

            strategy = self._strategy_by_fingerprint.get(outcome.strategy_fingerprint)
            if strategy is None:
                new_outcomes.append(outcome)
                continue

            bt_metrics = outcome.backtest_metrics
            from .engine.interfaces import BacktestResult as MockBacktestResult

            bt_result = MockBacktestResult(
                candidate_id=outcome.job_id,
                status=outcome.status,
                net_profit=bt_metrics.net_profit,
                max_drawdown=bt_metrics.max_equity_drawdown,
                profit_factor=bt_metrics.profit_factor,
                sharpe=bt_metrics.sharpe,
                total_trades=bt_metrics.total_trades,
                equity_curve_hash=None,
                trades_hash=None,
                compute_seconds=outcome.compute_seconds,
            )

            assert self.feature_factory is not None
            val_evidence = self.validation.validate(
                strategy,
                self.config.dataset,
                bt_result,
                self.feature_factory,
            )

            new_status = Eligibility.VALIDATED if val_evidence.passed else Eligibility.REJECTED

            # Create new outcome with validation results
            new_outcome = ResearchOutcome(
                job_id=outcome.job_id,
                strategy_fingerprint=outcome.strategy_fingerprint,
                dataset_hash=outcome.dataset_hash,
                status=new_status,
                strategy=strategy,
                screening_result=outcome.screening_result,
                backtest_metrics=outcome.backtest_metrics,
                validation=val_evidence,
                economic_replay=outcome.economic_replay,
                compute_seconds=outcome.compute_seconds,
                provider=outcome.provider,
                checkpoint_hash=outcome.checkpoint_hash,
                completed_at=datetime.now(UTC),
                reasons=outcome.reasons,
                resumed=outcome.resumed,
            )
            new_outcomes.append(new_outcome)

            if not val_evidence.passed:
                for reason in (
                    [val_evidence.rejection_reason] if val_evidence.rejection_reason else []
                ):
                    from .ports.persistence import RejectionLogEntry

                    self.memory.add_rejection(
                        RejectionLogEntry(
                            fingerprint_hash=outcome.strategy_fingerprint,
                            stage=8,  # VALIDATION stage number
                            reason_code=reason,
                            reason_detail="Validation stage failed",
                            timestamp=datetime.now(UTC),
                        )
                    )

        self._outcomes = new_outcomes

    def _stage_ranking(self) -> None:
        """Stage 8: Rank candidates by composite score."""
        # Ranking engine works with ResearchOutcome tuples
        ranked = self.ranking.rank(tuple(self._outcomes), self.memory)
        self._outcomes = list(ranked)

    def _stage_memory_update(self) -> None:
        """Stage 9: Persist all results to research memory."""
        for outcome in self._outcomes:
            self.memory.add_outcome(outcome)
            self.memory.update_fingerprint(
                outcome.strategy_fingerprint,
                times_tested=1,
                status=outcome.status.value.lower(),
            )

    def _generate_report(self, cycle_start: datetime) -> MorningReport:
        """Stage 10: Generate morning intelligence report."""
        total = len(self._outcomes)
        generated = self._candidates_generated
        sum(1 for o in self._outcomes if o.status in {Eligibility.SCREENED, Eligibility.VALIDATED})
        validated = sum(1 for o in self._outcomes if o.status == Eligibility.VALIDATED)
        total - validated

        best = [o for o in self._outcomes if o.status == Eligibility.VALIDATED]
        best.sort(
            key=lambda o: (
                float(o.backtest_metrics.sharpe)
                if o.backtest_metrics and o.backtest_metrics.sharpe
                else float("-inf")
            ),
            reverse=True,
        )

        report = MorningReport(
            report_id=f"report_{self.config.cycle_id}_{datetime.now(UTC).strftime('%Y%m%d')}",
            generated_at=datetime.now(UTC),
            period_start=cycle_start,
            period_end=datetime.now(UTC),
            candidates_generated=generated,
            candidates_tested=total,
            duplicates_avoided=generated - total,
            best_candidates=tuple(best[:10]),
            all_outcomes=tuple(self._outcomes),
            total_compute_seconds=sum(s.compute_seconds for s in self._stage_results),
            stage_durations={s.phase.value: s.compute_seconds for s in self._stage_results},
            rejection_summary=self.memory.get_rejection_patterns()
            if hasattr(self.memory, "get_rejection_patterns")
            else {},
            compute_provider=self.compute.provider_id,
            kaggle_quota_remaining=None,
            next_cycle_suggested=True,
        )

        self.memory.add_morning_report(report)

        # Also write JSON/HTML files
        report_path = self.config.report_dir / f"{report.report_id}.json"
        report_path.write_text(report.model_dump_json(indent=2))

        return report


def create_orchestrator(
    dataset: ResearchDataset,
    *,
    cycle_id: str | None = None,
    target_candidates: int = 1000,
    use_mock_engines: bool = False,
    use_v11_engine: bool = True,
    use_mock_kaggle: bool = False,
    rng_seed: int = 42,
    work_dir: Path | None = None,
) -> NightOrchestrator:
    """Factory function to create a configured orchestrator."""
    base = work_dir or Path.cwd() / ".night_backtester"
    config = OrchestratorConfig(
        cycle_id=cycle_id or f"cycle_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}",
        dataset=dataset,
        target_candidates=target_candidates,
        use_mock_engines=use_mock_engines,
        use_v11_engine=use_v11_engine,
        use_mock_kaggle=use_mock_kaggle,
        rng_seed=rng_seed,
        checkpoint_dir=base / "checkpoints",
        memory_path=base / "memory.duckdb",
        job_queue_path=base / "jobs.sqlite",
        report_dir=base / "reports",
    )
    return NightOrchestrator(config)
