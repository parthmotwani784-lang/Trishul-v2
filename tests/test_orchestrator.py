"""Tests for Night Backtester orchestrator and components."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from night_backtester.orchestrator import create_orchestrator
from night_backtester.reporter import MorningReporter
from night_backtester.engine.mock_engines import (
    MockStrategyGenerator,
    MockScreeningEngine,
    MockBacktestingEngine,
    MockValidationEngine,
    MockOptimizationEngine,
    MockRankingEngine,
    MockSharedFeatureFactory,
)
from night_backtester.engine.interfaces import GenerationContext
from night_backtester.ports.compute import LocalProvider, MockKaggleProvider
from night_backtester.ports.persistence_impl import DuckDBResearchMemory, SQLiteCheckpointStore, SQLiteJobQueue
from night_backtester.contracts.research import ResearchDataset, ResearchBar, SessionGap, Eligibility, Partition


def _make_synthetic_dataset(bars: int = 100) -> ResearchDataset:
    """Create a minimal synthetic dataset for testing."""
    rng_seed = 42
    import random
    from hashlib import sha256
    rng = random.Random(rng_seed)
    base_price = Decimal("1.1000")
    bar_list = []

    for i in range(bars):
        change = Decimal(str(rng.uniform(-0.001, 0.001)))
        base_price = max(Decimal("0.5"), base_price + change)
        spread = Decimal("0.0001")
        high = base_price + Decimal(str(rng.uniform(0, 0.0005)))
        low = base_price - Decimal(str(rng.uniform(0, 0.0005)))
        open_ = base_price + Decimal(str(rng.uniform(-0.0003, 0.0003)))
        close = base_price + Decimal(str(rng.uniform(-0.0003, 0.0003)))
        high = max(high, open_, close)
        low = min(low, open_, close)

        from datetime import timedelta
        event_at = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i * 15)
        available_at = event_at + timedelta(seconds=1)

        bar_list.append(ResearchBar(
            event_at=event_at,
            available_at=available_at,
            open=open_,
            high=high,
            low=low,
            close=close,
            timeframe="M15",
            volume=Decimal(str(rng.randint(100, 10000))),
            volume_kind="tick",
        ))

    # Compute manifest hash from bars
    manifest_payload = "".join(f"{b.event_at.isoformat()}{b.open}{b.high}{b.low}{b.close}" for b in bar_list)
    manifest_hash = sha256(manifest_payload.encode()).hexdigest()

    # decision_start must be within bars range (0 <= decision_start < len(bars))
    decision_start = min(10, max(0, bars - 1))

    return ResearchDataset(
        version=f"test_dataset_{bars}",
        instrument="EURUSD",
        timeframe="M15",
        partition=Partition.RESEARCH,
        start=bar_list[0].event_at,
        end=bar_list[-1].event_at,
        availability_cutoff=bar_list[-1].available_at,
        lineage="synthetic",
        manifest_hash=manifest_hash,
        bars=tuple(bar_list),
        session_gaps=(),
        decision_start=decision_start,
    )


class TestMockEngines:
    """Test mock engine implementations."""

    def test_strategy_generator(self):
        gen = MockStrategyGenerator(seed=42)
        from night_backtester.engine.interfaces import GenerationContext
        context = GenerationContext(
            rng_seed=42,
            timestamp=datetime.now(timezone.utc),
            parent_job_id=None,
            regime_context="EURUSD",
            target_count=10,
        )
        candidates = list(gen.generate_batch(context, None))
        assert len(candidates) == 10
        # Deterministic: same seed produces same fingerprints
        gen2 = MockStrategyGenerator(seed=42)
        candidates2 = list(gen2.generate_batch(context, None))
        assert [c.fingerprint for c in candidates] == [c.fingerprint for c in candidates2]

    def test_screening_engine(self):
        screening = MockScreeningEngine(seed=42)
        dataset = _make_synthetic_dataset(50)
        factory = MockSharedFeatureFactory(seed=42)

        # Generate candidates first
        gen = MockStrategyGenerator(seed=42)
        context = GenerationContext(
            rng_seed=42,
            timestamp=datetime.now(timezone.utc),
            parent_job_id=None,
            regime_context="EURUSD",
            target_count=20,
        )
        candidates = list(gen.generate_batch(context, None))

        results = list(screening.screen_batch(tuple(candidates), dataset, factory))
        assert len(results) == 20
        # Some should be rejected, some screened
        statuses = [r.status for r in results]
        assert Eligibility.REJECTED in statuses or Eligibility.SCREENED in statuses

    def test_backtesting_engine(self):
        backtest = MockBacktestingEngine(seed=42)
        dataset = _make_synthetic_dataset(50)
        factory = MockSharedFeatureFactory(seed=42)

        gen = MockStrategyGenerator(seed=42)
        context = GenerationContext(
            rng_seed=42,
            timestamp=datetime.now(timezone.utc),
            parent_job_id=None,
            regime_context="EURUSD",
            target_count=5,
        )
        candidates = list(gen.generate_batch(context, None))
        candidate = candidates[0]

        # Create a screening result
        from night_backtester.contracts.research import ScreeningResult
        screen_result = ScreeningResult(
            candidate_id=candidate.identity,
            fingerprint=candidate.fingerprint,
            status=Eligibility.SCREENED,
            matched_bars=10,
            reasons=(),
            engine="mock",
        )

        result = backtest.backtest(candidate, dataset, screen_result, factory)
        assert result.candidate_id == candidate.fingerprint
        assert result.status in {Eligibility.REJECTED, Eligibility.VALIDATED}
        assert result.total_trades >= 0

    def test_validation_engine(self):
        validation = MockValidationEngine(seed=42, pass_rate=0.5)
        dataset = _make_synthetic_dataset(50)
        factory = MockSharedFeatureFactory(seed=42)

        from night_backtester.contracts.research import BacktestResult
        bt_result = BacktestResult(
            candidate_id="test",
            status=Eligibility.VALIDATED,
            net_profit=Decimal("100"),
            max_drawdown=Decimal("50"),
            profit_factor=Decimal("1.5"),
            sharpe=Decimal("1.2"),
            total_trades=10,
            equity_curve_hash="abc",
            trades_hash="def",
            compute_seconds=1.0,
        )

        gen = MockStrategyGenerator(seed=42)
        context = GenerationContext(
            rng_seed=42,
            timestamp=datetime.now(timezone.utc),
            parent_job_id=None,
            regime_context="EURUSD",
            target_count=1,
        )
        candidates = list(gen.generate_batch(context, None))
        candidate = candidates[0]

        evidence = validation.validate(candidate, dataset, bt_result, factory)
        assert evidence.strategy_fingerprint == candidate.fingerprint
        assert evidence.passed in {True, False}

    def test_optimization_engine(self):
        opt = MockOptimizationEngine(seed=42)
        dataset = _make_synthetic_dataset(50)
        factory = MockSharedFeatureFactory(seed=42)

        gen = MockStrategyGenerator(seed=42)
        context = GenerationContext(
            rng_seed=42,
            timestamp=datetime.now(timezone.utc),
            parent_job_id=None,
            regime_context="EURUSD",
            target_count=1,
        )
        candidates = list(gen.generate_batch(context, None))
        candidate = candidates[0]

        result = opt.optimize(candidate, dataset, factory, budget=8)
        assert result.base_fingerprint == candidate.fingerprint
        assert len(result.pareto_configs) == 8
        assert result.evaluations == 8

    def test_ranking_engine(self):
        rank = MockRankingEngine()
        dataset = _make_synthetic_dataset(50)
        factory = MockSharedFeatureFactory(seed=42)

        # Create mock outcomes
        from night_backtester.contracts.research import ResearchOutcome, ScreeningResult, BacktestResult, ValidationEvidence, ValidationStageResult, BacktestMetrics
        outcomes = []
        for i in range(5):
            gen = MockStrategyGenerator(seed=42 + i)
            context = GenerationContext(
                rng_seed=42 + i,
                timestamp=datetime.now(timezone.utc),
                parent_job_id=None,
                regime_context="EURUSD",
                target_count=1,
            )
            candidates = list(gen.generate_batch(context, None))
            candidate = candidates[0]

            now = datetime.now(timezone.utc)
            outcome = ResearchOutcome(
                job_id=f"job_{i}",
                strategy_fingerprint=candidate.fingerprint,
                dataset_hash="test_dataset_hash",
                status=Eligibility.VALIDATED,
                screening_result={
                    "candidate_id": candidate.fingerprint,
                    "fingerprint": candidate.fingerprint,
                    "status": Eligibility.SCREENED.value,
                    "matched_bars": 10,
                    "reasons": [],
                    "engine": "mock",
                },
                backtest_metrics=BacktestMetrics(
                    net_profit=Decimal(str(100 * (i + 1))),
                    max_equity_drawdown=Decimal(str(20 * (5 - i))),
                    profit_factor=Decimal("1.5"),
                    win_rate=Decimal("0.6"),
                    expectancy=Decimal("0.5"),
                    sharpe=Decimal(str(1.0 + i * 0.3)),
                    sortino=Decimal("1.2"),
                    total_trades=10,
                    max_consecutive_wins=3,
                    max_consecutive_losses=2,
                    recovery_factor=Decimal("2.0"),
                    market_exposure=Decimal("0.5"),
                ),
                validation=ValidationEvidence(
                    strategy_fingerprint=candidate.fingerprint,
                    dataset_hash="test_dataset_hash",
                    stages=(
                        ValidationStageResult(
                            stage=1,
                            name="walk_forward",
                            passed=True,
                            details={},
                            timestamp=now,
                        ),
                    ),
                    started_at=now,
                    completed_at=now,
                ),
                compute_seconds=1.0,
                completed_at=now,
            )
            outcomes.append(outcome)

        ranked = rank.rank(tuple(outcomes), None)
        assert len(ranked) == 5
        # Should be sorted by composite score (sharpe * 100 - drawdown), descending
        prev_score = float('inf')
        for outcome in ranked:
            sharpe = float(outcome.backtest_metrics.sharpe) if outcome.backtest_metrics and outcome.backtest_metrics.sharpe else 0
            drawdown = float(outcome.backtest_metrics.max_equity_drawdown) if outcome.backtest_metrics else 1000
            score = sharpe * 100 - drawdown
            assert score <= prev_score  # Non-increasing order
            prev_score = score


class TestPersistence:
    """Test persistence implementations."""

    def test_duckdb_memory(self, tmp_path: Path):
        memory = DuckDBResearchMemory(tmp_path / "test.duckdb")
        try:
            # Test fingerprint
            fp = "a" * 64
            assert not memory.fingerprint_exists(fp)

            from night_backtester.ports.persistence import FingerprintRecord
            record = FingerprintRecord(
                fingerprint_hash=fp,
                strategy_json='{"test": "data"}',
                first_seen=datetime.now(timezone.utc),
                times_tested=0,
                best_result_hash=None,
                status="active",
            )
            memory.add_fingerprint(record)
            assert memory.fingerprint_exists(fp)

            retrieved = memory.get_fingerprint(fp)
            assert retrieved is not None
            assert retrieved.fingerprint_hash == fp

            # Test rejection patterns
            from night_backtester.ports.persistence import RejectionLogEntry
            memory.add_rejection(RejectionLogEntry(
                fingerprint_hash=fp,
                stage=1,
                reason_code="test_reason",
                reason_detail="Test detail",
                timestamp=datetime.now(timezone.utc),
            ))
            patterns = memory.get_rejection_patterns()
            assert "test_reason" in patterns
            assert patterns["test_reason"] == 1

            # Test dataset registration
            dataset = _make_synthetic_dataset(10)
            memory.register_dataset(dataset)
            retrieved_ds = memory.get_dataset(dataset.version, dataset.instrument, dataset.timeframe)
            assert retrieved_ds is not None
            assert retrieved_ds.version == dataset.version

        finally:
            memory.close()

    def test_sqlite_checkpoint_store(self, tmp_path: Path):
        store = SQLiteCheckpointStore(tmp_path / "checkpoints.sqlite")
        try:
            from night_backtester.contracts.checkpoint import (
                PipelineCheckpoint, PipelinePhase, JobQueueSnapshot, GeneratorState
            )
            from night_backtester.contracts.research import ComputeProvider
            from datetime import datetime, UTC

            checkpoint = PipelineCheckpoint(
                timestamp=datetime.now(UTC),
                phase=PipelinePhase.SCREENING,
                job_queue=JobQueueSnapshot(
                    pending_job_ids=("job1", "job2"),
                    completed_job_ids=("job3",),
                    failed_job_ids=(),
                    running_job_id=None,
                ),
                generator_state=GeneratorState(
                    rng_seed=42,
                    explored_space_hash="abc123",
                    regime_context="EURUSD",
                    templates_used=("trend_following",),
                ),
                memory_snapshot_hash="mem_hash_64_chars_" + "a" * 44,
                completed_count=10,
                failed_count=0,
                compute_time_seconds=5.0,
                provider=ComputeProvider.LOCAL,
                config_hash="config_hash_64_chars_" + "b" * 44,
            )

            hash_ = store.save(checkpoint)
            assert len(hash_) == 64

            loaded = store.load(hash_)
            assert loaded is not None
            assert loaded.phase == PipelinePhase.SCREENING
            assert loaded.completed_count == 10

            latest = store.load_latest()
            assert latest is not None
            assert latest.phase == PipelinePhase.SCREENING

            assert store.verify_integrity(checkpoint)

            checkpoints = store.list_checkpoints()
            assert len(checkpoints) == 1
            assert checkpoints[0].checkpoint_hash == hash_

        finally:
            store.close()

    def test_sqlite_job_queue(self, tmp_path: Path):
        queue = SQLiteJobQueue(tmp_path / "jobs.sqlite")
        try:
            dataset = _make_synthetic_dataset(10)

            from night_backtester.contracts.research import ResearchJob, ResearchStrategy, ComputeProvider
            from hashlib import sha256

            # Create a minimal strategy for testing
            strategy = ResearchStrategy(
                name="test_strategy",
                version=1,
                instrument="EURUSD",
                timeframe="M15",
                components=(("rsi", "period=14"),),
                indicators=("rsi",),
                regime_filters=(),
                risk_configuration="stop=10,take=20,qty=0.1",
                lineage="test",
                generator="rule",
                required_features=("rsi:14",),
                resolution="bar",
            )

            # Create deterministic job_id and config_hash matching validator
            config_hash = sha256(b"test_config").hexdigest()
            job_id = sha256(
                json.dumps(
                    {
                        "strategy": strategy.model_dump(mode="json"),
                        "dataset": dataset.model_dump(mode="json"),
                        "config": config_hash,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            ).hexdigest()

            job = ResearchJob(
                job_id=job_id,
                strategy=strategy,
                dataset=dataset,
                config_hash=config_hash,
                max_retries=3,
                priority=10,
            )

            queue.enqueue(job)
            assert queue.size() == 1

            dequeued = queue.dequeue(1)
            assert len(dequeued) == 1
            assert dequeued[0].job_id == job_id

            queue.mark_completed(job_id)
            completed = queue.get_completed()
            assert job_id in completed

            queue.mark_failed(job_id, "test error")
            failed = queue.get_failed()
            assert (job_id, "test error") in failed

        finally:
            queue.close()


class TestComputeProviders:
    """Test compute provider implementations."""

    def test_local_provider(self):
        provider = LocalProvider(max_concurrent=1)
        dataset = _make_synthetic_dataset(10)

        from night_backtester.contracts.research import ResearchJob, ResearchStrategy, ComputeProvider
        from hashlib import sha256

        # Create a minimal strategy for testing
        strategy = ResearchStrategy(
            name="test_strategy",
            version=1,
            instrument="EURUSD",
            timeframe="M15",
            components=(("rsi", "period=14"),),
            indicators=("rsi",),
            regime_filters=(),
            risk_configuration="stop=10,take=20,qty=0.1",
            lineage="test",
            generator="rule",
            required_features=("rsi:14",),
            resolution="bar",
        )

        # Create deterministic job_id and config_hash matching validator
        config_hash = sha256(b"test_config").hexdigest()
        job_id = sha256(
            json.dumps(
                {
                    "strategy": strategy.model_dump(mode="json"),
                    "dataset": dataset.model_dump(mode="json"),
                    "config": config_hash,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()

        job = ResearchJob(
            job_id=job_id,
            strategy=strategy,
            dataset=dataset,
            config_hash=config_hash,
            max_retries=3,
            priority=0,
        )

        prepared = provider.prepare(job)
        assert prepared.job_id == job_id
        assert prepared.resource_request.cpu_cores == 1

        handle = provider.submit(prepared)
        assert handle.provider_id == "local"
        assert handle.status in {"running", "queued"}

        results = provider.wait(handle)
        assert results.job_id == job_id
        assert results.status == "completed"

        provider.cancel(handle)  # Should no-op after completion

    def test_mock_kaggle_provider(self):
        provider = MockKaggleProvider(seed=42)
        dataset = _make_synthetic_dataset(10)

        from night_backtester.contracts.research import ResearchJob, ResearchStrategy, ComputeProvider
        from hashlib import sha256
        import json

        # Create a minimal strategy for testing
        strategy = ResearchStrategy(
            name="test_strategy",
            version=1,
            instrument="EURUSD",
            timeframe="M15",
            components=(("rsi", "period=14"),),
            indicators=("rsi",),
            regime_filters=(),
            risk_configuration="stop=10,take=20,qty=0.1",
            lineage="test",
            generator="rule",
            required_features=("rsi:14",),
            resolution="bar",
        )

        # Create deterministic job_id and config_hash matching validator
        config_hash = sha256(b"test_config").hexdigest()
        job_id = sha256(
            json.dumps(
                {
                    "strategy": strategy.model_dump(mode="json"),
                    "dataset": dataset.model_dump(mode="json"),
                    "config": config_hash,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()

        job = ResearchJob(
            job_id=job_id,
            strategy=strategy,
            dataset=dataset,
            config_hash=config_hash,
            max_retries=3,
            priority=0,
        )

        prepared = provider.prepare(job)
        assert prepared.resource_request.cpu_cores == 4  # Kaggle limit
        assert prepared.resource_request.memory_gb == 30  # Kaggle limit

        handle = provider.submit(prepared)
        assert handle.provider_id == "mock-kaggle"
        assert handle.external_id is not None
        assert handle.external_id.startswith("kaggle-")

        results = provider.wait(handle)
        assert results.job_id == job_id
        assert results.provider_metadata["provider"] == "mock-kaggle"
        assert results.provider_metadata["simulated"] is True

        # Check call log
        log = provider.get_call_log()
        assert len(log) == 3  # prepare, submit, wait
        assert log[0]["op"] == "prepare"
        assert log[1]["op"] == "submit"
        assert log[2]["op"] == "wait"


class TestOrchestrator:
    """Test full orchestrator pipeline."""

    def test_orchestrator_smoke(self, tmp_path: Path):
        """Smoke test: run a minimal cycle."""
        dataset = _make_synthetic_dataset(50)

        orchestrator = create_orchestrator(
            dataset=dataset,
            target_candidates=20,
            use_mock_engines=True,
            use_mock_kaggle=False,
            rng_seed=42,
            work_dir=tmp_path,
        )

        report = orchestrator.run_cycle()

        assert report.candidates_generated == 20
        assert report.candidates_tested <= 20
        assert report.validated >= 0
        assert report.total_compute_seconds > 0
        assert len(report.all_outcomes) > 0
        assert report.report_id.startswith("report_")

    def test_reporter_generation(self, tmp_path: Path):
        """Test HTML and JSON report generation."""
        from night_backtester.contracts.research import MorningReport, ResearchOutcome, Eligibility

        report = MorningReport(
            report_id="test_report_001",
            generated_at=datetime.now(timezone.utc),
            period_start=datetime.now(timezone.utc),
            period_end=datetime.now(timezone.utc),
            candidates_generated=100,
            candidates_tested=80,
            duplicates_avoided=20,
            best_candidates=[],
            all_outcomes=[],
            total_compute_seconds=120.5,
            stage_durations={"generation": 1.0, "screening": 5.0, "backtesting": 50.0},
            rejection_summary={"no_entry_predicate": 50, "insufficient_feature_warmup": 10},
            compute_provider="local",
            kaggle_quota_remaining=None,
            next_cycle_suggested=True,
        )

        reporter = MorningReporter(tmp_path / "reports")
        json_path, html_path = reporter.generate(report)

        assert json_path.exists()
        assert html_path.exists()

        # Verify JSON is valid
        import json
        with json_path.open() as f:
            data = json.load(f)
        assert data["report_id"] == "test_report_001"
        assert data["candidates_generated"] == 100

        # Verify HTML contains key elements
        html_content = html_path.read_text()
        assert "Night Backtester" in html_content
        assert "100" in html_content  # candidates generated
        assert "test_report_001" in html_content


if __name__ == "__main__":
    pytest.main([__file__, "-v"])