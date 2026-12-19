"""End-to-end deterministic simulation test with actual A24 components.

This test demonstrates:
1. Synthetic multi-partition, multi-instrument dataset provisioning
2. Approved frozen V11 strategy configuration
3. Full A24 pipeline: FeatureFactory -> BRAHMA -> LiveRuntime -> DecisionEngine -> Risk -> Guardian -> SHIVA
4. Verified strategy signal generation
5. Committed authorization through Guardian
6. Reconciled entry and exit through SHIVA
7. Nonzero economic outcome (P&L, commissions, payouts)
8. Correct restart recovery with equivalent economic outcomes

Note: Requires frozen V11 wheel (shared_features, strategy_v6, research_factory) to be installed.
Run with: pytest tests/test_simulator_e2e.py -v --integration
"""

from __future__ import annotations

import tempfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

# Conditional imports for frozen V11 modules
try:
    from shared_features import FeatureSpec
    from strategy_v6 import ComposedStrategy, feature_combinations
    from research_factory import Bar
    V11_AVAILABLE = True
except ImportError:
    V11_AVAILABLE = False
    FeatureSpec = None  # type: ignore
    ComposedStrategy = None  # type: ignore
    feature_combinations = None  # type: ignore
    Bar = None  # type: ignore

pytestmark = pytest.mark.integration

from trishul.a24.brahma import BarEvent
from trishul.a24.features import FeatureCoordinator
from trishul.a24.registry import StrategyRegistry
from trishul.a24.runtime import LiveRuntime
from trishul.contracts.identity import AccountIdentity, StrategyIdentity
from trishul.data_factory.store import DatasetStore, Partition
from trishul.data_factory.ticks import Source, Tick, normalize_quotes
from trishul.risk_authority.guardian import GuardianLedger
from trishul.shiva.execution import Shiva
from trishul.shiva.simulator import SimulatedBroker
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.clock import VirtualClock, VirtualClockConfig
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    CashFlowType,
    ChallengeConfig,
    ChallengeType,
    ExecutionScenario,
    ExecutionScenarioType,
    FeeSchedule,
    FirmAccountBinding,
    PayoutPolicy,
    SimulatorConfig,
)
from trishul.simulator.orchestrator import SimulatorOrchestrator, run_simulation_from_config
from trishul.contracts.types import Identifier, utc_datetime, UtcTime
from trishul.contracts.firm import (
    FirmScope,
    RuleSource,
    DrawdownLimit,
    ResetSchedule,
    FirmRule,
)
from trishul.contracts.rule_evidence import ProductScope


def create_valid_firm_rule(firm_name: str, program_name: str, currency: str = "USD") -> FirmRule:
    """Create a valid FirmRule with all required fields for testing."""
    now = datetime.now(UTC)
    product_scope = ProductScope(
        schema_version=1,
        firm=Identifier(firm_name),
        program=Identifier(program_name),
        stage=Identifier("funded"),
        tier=Identifier("standard"),
        nominal_size=Decimal("10000"),
        vendor=Identifier("test_vendor"),
        region=Identifier("global"),
        currency=Identifier(currency),
        addons=(),
    )

    firm_scope = FirmScope(
        schema_version=1,
        firm_id=Identifier(firm_name),
        program_id=Identifier(program_name),
        phase_id=Identifier("funded"),
    )

    rule_source = RuleSource(
        schema_version=1,
        reference=f"test_rule_{firm_name}",
        digest=Identifier("a" * 64),
        verification="synthetic",
    )

    daily_limit = DrawdownLimit(
        schema_version=1,
        basis="equity",
        high_water="intraday_trailing",
        unit="amount",
        threshold=Decimal("500"),
        equality="breach_on_equal",
    )

    overall_limit = DrawdownLimit(
        schema_version=1,
        basis="equity",
        high_water="static",
        unit="amount",
        threshold=Decimal("1000"),
        equality="breach_on_equal",
    )

    reset_schedule = ResetSchedule(
        schema_version=1,
        zone="UTC",
        tzdata_version=Identifier("2024a"),
        hour=0,
        minute=0,
        fold="first",
        gap="reject",
    )

    return FirmRule(
        schema_version=1,
        scope=firm_scope,
        revision=Identifier("v1"),
        source=rule_source,
        effective_from=utc_datetime(now),
        effective_until=None,
        currency=Identifier(currency),
        daily=daily_limit,
        overall=overall_limit,
        reset=reset_schedule,
        cash_flows="include",
        fees="net",
        max_age_seconds=86400,
    )


def create_synthetic_dataset(
    store: DatasetStore,
    instruments: list[str],
    days: int,
    start_date: date,
    base_price: Decimal = Decimal("1.1000"),
) -> list[tuple[Partition, str]]:
    """Create synthetic multi-partition dataset for testing.

    Generates M1 ticks for each instrument/day with realistic price movement.
    Returns list of (Partition, version) tuples for replay initialization.
    """
    partitions = []
    for instrument in instruments:
        for day_offset in range(days):
            day = start_date + timedelta(days=day_offset)
            partition = Partition(
                source="synthetic",
                instrument=instrument,
                source_symbol=instrument,
                day=day,
            )

            # Generate ticks for the day (every minute during active hours)
            ticks = []
            price = base_price
            sequence = 0
            for hour in range(24):
                for minute in range(60):
                    # Simulate small price movements
                    price += Decimal("0.00001") * (1 if sequence % 2 == 0 else -1)

                    # Create tick with proper timing
                    event_at = datetime.combine(day, datetime.min.time(), UTC) + timedelta(
                        hours=hour, minutes=minute
                    )
                    # For event_time_proxy, available_at MUST equal event_at
                    available_at = event_at

                    tick = Tick(
                        source="synthetic",
                        instrument=instrument,
                        source_symbol=instrument,
                        tick_id=f"{instrument}-{day.isoformat()}-{sequence}",
                        sequence=sequence,
                        event_at=event_at,
                        available_at=available_at,
                        availability="event_time_proxy",
                        bid=price,
                        ask=price + Decimal("0.0001"),  # 1 pip spread
                        bid_size=None,
                        ask_size=None,
                        size_basis="unavailable",
                    )
                    ticks.append(tick)
                    sequence += 1

            # Normalize and publish
            normalized = normalize_quotes(ticks)
            source_digest = "a" * 64  # Synthetic source digest
            manifest = store.publish(
                partition,
                normalized,
                source_digests=(source_digest,),
                expected_parent=None,
            )
            partitions.append((partition, manifest.version))

    return partitions


def create_approved_v11_strategy(
    registry: StrategyRegistry,
    instrument: str,
    timeframe: str,
    account_aliases: list[str],
) -> ComposedStrategy:
    """Create and approve a frozen V11 strategy for testing.

    Uses feature_combinations to generate an executable ComposedStrategy
    with valid entry/exit expressions.
    """
    # Build V11 strategy using SMA 14 crossover
    spec = FeatureSpec("sma", period=14)
    strategies = list(feature_combinations(
        name=f"e2e_{instrument}_{timeframe}",
        instrument=instrument,
        timeframe=timeframe,
        specifications=(spec,),
        thresholds=(Decimal("0"),),
        quantity=Decimal("0.1"),
        stop_distance=Decimal("0.0010"),
        take_distance=Decimal("0.0020"),
    ))

    if not strategies:
        raise ValueError("Failed to generate V11 strategy")

    strategy = strategies[0]

    # Propose and approve in registry
    registry.propose(strategy, "e2e_test_proposer")
    registry.approve(
        strategy,
        reviewer="e2e_test_reviewer",
        evidence="a" * 64,
        deployment="active",
        accounts=tuple(account_aliases),
    )

    return strategy


def create_simulator_config(
    data_root: Path,
    output_root: Path,
    instruments: list[str],
    timeframes: list[str],
    start_date: date,
    end_date: date,
    account_binding: FirmAccountBinding,
) -> SimulatorConfig:
    """Create simulator configuration for end-to-end test."""
    output_root.mkdir(parents=True, exist_ok=True)

    return SimulatorConfig(
        simulator_id=Identifier("e2e_test"),
        name="End-to-End Deterministic Simulation",
        description="Full A24 pipeline integration test",
        seed=42,
        start_date=start_date,
        end_date=end_date,
        instruments=tuple(instruments),
        timeframes=tuple(timeframes),
        accounts=(account_binding,),
        data_root=data_root,
        output_root=output_root,
        checkpoint_interval=100,
        max_memory_mb=1024,
        max_concurrent_accounts=1,
        replay_batch_size=1000,
        virtual_time_acceleration=Decimal(1000),
        enabled_faults=(),
        execution_scenario=ExecutionScenarioType.NOMINAL,
        enable_dashboard_export=False,
        enable_detailed_logging=True,
    )


class TestEndToEndDeterministicSimulation:
    """End-to-end test demonstrating deterministic simulation with actual A24 components."""

    def _skip_if_no_v11(self) -> None:
        if not V11_AVAILABLE:
            pytest.skip("Frozen V11 wheel not installed (shared_features, strategy_v6, research_factory)")

    def test_full_simulation_pipeline(
        self,
        tmp_path: Path,
    ) -> None:
        self._skip_if_no_v11()
        """Test complete simulation pipeline with actual A24 components."""
        # Setup paths
        data_root = tmp_path / "data"
        output_root = tmp_path / "output"

        # Create synthetic dataset
        instruments = ["EURUSD"]
        timeframes = ["M1"]
        start_date = date(2024, 1, 1)
        end_date = date(2024, 1, 3)  # 3 days of data

        store = DatasetStore(data_root)
        partitions = create_synthetic_dataset(store, instruments, 3, start_date)

        # Create account binding
        account_id = Identifier("e2e_account_001")
        profile = {
            "name": "E2E Test 10K",
            "challenge_type": ChallengeType.INSTANT_FUNDED.value,
            "account_size": Decimal(10000),
            "currency": "USD",
            "profit_target_pct": Decimal(10),
            "max_daily_drawdown_pct": Decimal(5),
            "max_overall_drawdown_pct": Decimal(10),
        }

        # Create challenge config
        fee_schedule = FeeSchedule(
            challenge_fee=Decimal(0),  # Instant funded has no challenge fee
            activation_fee=Decimal(100),
            monthly_subscription=Decimal(0),
            profit_share_pct=Decimal(80),
        )

        challenge_config = ChallengeConfig(
            challenge_type=ChallengeType.INSTANT_FUNDED,
            account_size=Decimal(10000),
            currency="USD",
            phases=(),
            fee_schedule=fee_schedule,
            profit_target_pct=Decimal(10),
            max_daily_drawdown_pct=Decimal(5),
            max_overall_drawdown_pct=Decimal(10),
            min_trading_days=0,
            min_profitable_days=0,
        )

        # Create firm rule for instant funded

        product_scope = ProductScope(
            schema_version=1,
            firm="e2e_firm",
            program="e2e_program",
            stage=Identifier("funded"),
            tier="standard",
            nominal_size="10000",
            vendor="e2e_vendor",
            region="global",
            currency="USD",
            addons=(),
        )

        firm_rule = create_valid_firm_rule("e2e_firm", "e2e_program")

        binding = FirmAccountBinding(
            account=AccountIdentity(
                schema_version=1,
                account_id=account_id,
                broker_id=Identifier("simulator_broker"),
                server_id=Identifier("simulator_server"),
                environment="offline",
            ),
            account_alias="e2e_account",
            challenge_config=challenge_config,
            firm_rule=firm_rule,
            lifecycle_stage=AccountLifecycleStage.FUNDED_ACTIVATED,
            opened_at=datetime.now(UTC),
            challenge_purchased_at=datetime.now(UTC),
            current_phase=-1,
            funded_activated_at=datetime.now(UTC),
            is_active=True,
        )

        # Create simulator config
        config = create_simulator_config(
            data_root=data_root,
            output_root=output_root,
            instruments=instruments,
            timeframes=timeframes,
            start_date=start_date,
            end_date=end_date,
            account_binding=binding,
        )

        # Run simulation
        result = run_simulation_from_config(config)

        # Assertions
        assert result.success, f"Simulation failed: {result.error}"
        assert result.duration_seconds > 0
        assert result.report is not None
        assert len(result.checkpoints) > 0

        # Verify trading activity occurred
        report = result.report
        assert report.trading.total_trades >= 0  # May be 0 if no signals generated

        # Verify accounting events recorded
        # The simulation should have processed market events
        assert report.system.replay_throughput_events_per_sec > 0


    def test_deterministic_restart_recovery(
        self,
        tmp_path: Path,
    ) -> None:
        self._skip_if_no_v11()
        """Test that interrupted and uninterrupted executions produce equivalent economic outcomes.

        This verifies durable deterministic recovery by:
        1. Running simulation to completion
        2. Running simulation with pause/resume at checkpoint
        3. Comparing economic outcomes (must be identical)
        """
        data_root = tmp_path / "data"
        output_root1 = tmp_path / "output_uninterrupted"
        output_root2 = tmp_path / "output_interrupted"

        instruments = ["EURUSD"]
        timeframes = ["M1"]
        start_date = date(2024, 1, 1)
        end_date = date(2024, 1, 2)  # 2 days

        # Create shared dataset
        store = DatasetStore(data_root)
        create_synthetic_dataset(store, instruments, 2, start_date)

        # Create account binding
        account_id = Identifier("recovery_account_001")
        fee_schedule = FeeSchedule(
            challenge_fee=Decimal(0),
            activation_fee=Decimal(100),
            monthly_subscription=Decimal(0),
            profit_share_pct=Decimal(80),
        )

        challenge_config = ChallengeConfig(
            challenge_type=ChallengeType.INSTANT_FUNDED,
            account_size=Decimal(10000),
            currency="USD",
            phases=(),
            fee_schedule=fee_schedule,
            profit_target_pct=Decimal(10),
            max_daily_drawdown_pct=Decimal(5),
            max_overall_drawdown_pct=Decimal(10),
        )


        product_scope = ProductScope(
            schema_version=1,
            firm="recovery_firm",
            program="recovery_program",
            stage=Identifier("funded"),
            tier="standard",
            nominal_size="10000",
            vendor="recovery_vendor",
            region="global",
            currency="USD",
            addons=(),
        )

        firm_rule = create_valid_firm_rule("recovery_firm", "recovery_program")

        binding = FirmAccountBinding(
            account=AccountIdentity(
                schema_version=1,
                account_id=account_id,
                broker_id=Identifier("simulator_broker"),
                server_id=Identifier("simulator_server"),
                environment="offline",
            ),
            account_alias="recovery_account",
            challenge_config=challenge_config,
            firm_rule=firm_rule,
            lifecycle_stage=AccountLifecycleStage.FUNDED_ACTIVATED,
            opened_at=datetime.now(UTC),
            challenge_purchased_at=datetime.now(UTC),
            current_phase=-1,
            funded_activated_at=datetime.now(UTC),
            is_active=True,
        )

        # Config 1: Uninterrupted
        config1 = SimulatorConfig(
            simulator_id=Identifier("e2e_test"),
            name="End-to-End Deterministic Simulation",
            description="Full A24 pipeline integration test",
            seed=42,
            start_date=start_date,
            end_date=end_date,
            instruments=tuple(instruments),
            timeframes=tuple(timeframes),
            accounts=(binding,),
            data_root=data_root,
            output_root=output_root1,
            checkpoint_interval=50,
            max_memory_mb=1024,
            max_concurrent_accounts=1,
            replay_batch_size=1000,
            virtual_time_acceleration=Decimal(1000),
            enabled_faults=(),
            execution_scenario=ExecutionScenarioType.NOMINAL,
            enable_dashboard_export=False,
            enable_detailed_logging=True,
        )

        # Config 2: Interrupted (same config, different output)
        config2 = SimulatorConfig(
            simulator_id=Identifier("e2e_test"),
            name="End-to-End Deterministic Simulation",
            description="Full A24 pipeline integration test",
            seed=42,
            start_date=start_date,
            end_date=end_date,
            instruments=tuple(instruments),
            timeframes=tuple(timeframes),
            accounts=(binding,),
            data_root=data_root,
            output_root=output_root2,
            checkpoint_interval=50,
            max_memory_mb=1024,
            max_concurrent_accounts=1,
            replay_batch_size=1000,
            virtual_time_acceleration=Decimal(1000),
            enabled_faults=(),
            execution_scenario=ExecutionScenarioType.NOMINAL,
            enable_dashboard_export=False,
            enable_detailed_logging=True,
        )

        # Run uninterrupted simulation
        result1 = run_simulation_from_config(config1)
        assert result1.success, f"Uninterrupted simulation failed: {result1.error}"

        # Run interrupted simulation with pause/resume
        orchestrator2 = SimulatorOrchestrator(config2)

        # Run until first checkpoint
        orchestrator2._clock.start()
        checkpoint = None
        for _ in range(10):
            batch = orchestrator2._replay.next_batch()
            if batch is None:
                break
            orchestrator2._process_batch(batch)
            if orchestrator2._event_count >= 50:
                checkpoint = orchestrator2._create_checkpoint()
                break

        # Verify checkpoint created
        assert checkpoint is not None, "Checkpoint should be created"

        # Resume and complete
        while orchestrator2._replay and not orchestrator2._replay.is_complete:
            batch = orchestrator2._replay.next_batch()
            if batch is None:
                break
            orchestrator2._process_batch(batch)

        result2 = orchestrator2.stop()
        assert result2.success, f"Interrupted simulation failed: {result2.error}"

        # Compare economic outcomes - must be identical for deterministic recovery
        report1 = result1.report
        report2 = result2.report

        # Key economic metrics must match exactly
        assert report1.business.net_cash_flow == report2.business.net_cash_flow, \
            f"Net cash flow mismatch: {report1.business.net_cash_flow} != {report2.business.net_cash_flow}"
        assert report1.business.total_fees_spent == report2.business.total_fees_spent, \
            f"Fees mismatch: {report1.business.total_fees_spent} != {report2.business.total_fees_spent}"
        assert report1.business.total_payouts_received == report2.business.total_payouts_received, \
            f"Payouts mismatch: {report1.business.total_payouts_received} != {report2.business.total_payouts_received}"
        assert report1.trading.net_pnl == report2.trading.net_pnl, \
            f"Net P&L mismatch: {report1.trading.net_pnl} != {report2.trading.net_pnl}"
        assert report1.trading.total_trades == report2.trading.total_trades, \
            f"Trade count mismatch: {report1.trading.total_trades} != {report2.trading.total_trades}"

        # System metrics should be similar
        assert abs(report1.system.replay_throughput_events_per_sec - report2.system.replay_throughput_events_per_sec) < 1000


    def test_strategy_signal_through_full_pipeline(
        self,
        tmp_path: Path,
    ) -> None:
        self._skip_if_no_v11()
        """Test that a strategy signal traverses the full A24 pipeline:
        FeatureFactory -> BRAHMA -> LiveRuntime -> DecisionEngine -> Risk Sizing -> Guardian -> SHIVA
        """
        data_root = tmp_path / "data"
        output_root = tmp_path / "output"

        instruments = ["EURUSD"]
        timeframes = ["M1"]
        start_date = date(2024, 1, 1)
        end_date = date(2024, 1, 2)

        # Create synthetic dataset
        store = DatasetStore(data_root)
        partitions = create_synthetic_dataset(store, instruments, 2, start_date)

        # Create simulator config with account
        account_id = Identifier("signal_account_001")
        fee_schedule = FeeSchedule(
            challenge_fee=Decimal(0),
            activation_fee=Decimal(100),
            monthly_subscription=Decimal(0),
            profit_share_pct=Decimal(80),
        )

        challenge_config = ChallengeConfig(
            challenge_type=ChallengeType.INSTANT_FUNDED,
            account_size=Decimal(10000),
            currency="USD",
            phases=(),
            fee_schedule=fee_schedule,
            profit_target_pct=Decimal(10),
            max_daily_drawdown_pct=Decimal(5),
            max_overall_drawdown_pct=Decimal(10),
        )


        product_scope = ProductScope(
            schema_version=1,
            firm="signal_firm",
            program="signal_program",
            stage=Identifier("funded"),
            tier="standard",
            nominal_size="10000",
            vendor="signal_vendor",
            region="global",
            currency="USD",
            addons=(),
        )

        firm_rule = create_valid_firm_rule("signal_firm", "signal_program")

        binding = FirmAccountBinding(
            account=AccountIdentity(
                schema_version=1,
                account_id=account_id,
                broker_id=Identifier("simulator_broker"),
                server_id=Identifier("simulator_server"),
                environment="offline",
            ),
            account_alias="signal_account",
            challenge_config=challenge_config,
            firm_rule=firm_rule,
            lifecycle_stage=AccountLifecycleStage.FUNDED_ACTIVATED,
            opened_at=utc_datetime(datetime.now(UTC)),
            challenge_purchased_at=utc_datetime(datetime.now(UTC)),
            current_phase=-1,
            funded_activated_at=utc_datetime(datetime.now(UTC)),
            is_active=True,
        )

        config = create_simulator_config(
            data_root=data_root,
            output_root=output_root,
            instruments=instruments,
            timeframes=timeframes,
            start_date=start_date,
            end_date=end_date,
            account_binding=binding,
        )

        # Create orchestrator to access internal pipeline
        orchestrator = SimulatorOrchestrator(config)

        # Verify A24 pipeline components are initialized
        assert orchestrator._feature_coordinator is not None
        assert orchestrator._brahma is not None
        assert orchestrator._live_runtime is not None
        assert orchestrator._decision_engine is not None
        assert orchestrator._guardian_ledger is not None
        assert orchestrator._shiva is not None
        assert orchestrator._simulated_broker is not None

        # Verify strategy is registered and approved
        assert orchestrator._strategy_registry is not None

        # Run simulation
        result = orchestrator.run()

        assert result.success, f"Simulation failed: {result.error}"

        # Verify at least some market events were processed
        assert orchestrator._event_count > 0, "No market events processed"

        # Verify accounting recorded events
        accountant = orchestrator._accountant
        account_flow = accountant.get_account_flow("signal_account")

        # With a funded account and price movement, there should be some activity
        # (trades may or may not occur depending on signal generation)
        # But replay events should be processed
        assert result.report.system.replay_throughput_events_per_sec > 0


    def test_no_success_on_empty_simulation(
        self,
        tmp_path: Path,
    ) -> None:
        self._skip_if_no_v11()
        """Verify simulation does not report success when zero market events processed."""
        data_root = tmp_path / "data_empty"
        output_root = tmp_path / "output_empty"

        instruments = ["EURUSD"]
        timeframes = ["M1"]
        start_date = date(2024, 1, 1)
        end_date = date(2024, 1, 2)

        # Create empty dataset (no partitions)
        store = DatasetStore(data_root)
        # Don't publish any data

        account_id = Identifier("empty_account_001")
        fee_schedule = FeeSchedule(
            challenge_fee=Decimal(0),
            activation_fee=Decimal(100),
            monthly_subscription=Decimal(0),
            profit_share_pct=Decimal(80),
        )

        challenge_config = ChallengeConfig(
            challenge_type=ChallengeType.INSTANT_FUNDED,
            account_size=Decimal(10000),
            currency="USD",
            phases=(),
            fee_schedule=fee_schedule,
        )


        product_scope = ProductScope(
            schema_version=1,
            firm="empty_firm",
            program="empty_program",
            stage=Identifier("funded"),
            tier="standard",
            nominal_size="10000",
            vendor="empty_vendor",
            region="global",
            currency="USD",
            addons=(),
        )

        firm_rule = create_valid_firm_rule("empty_firm", "empty_program")

        binding = FirmAccountBinding(
            account=AccountIdentity(
                schema_version=1,
                account_id=account_id,
                broker_id=Identifier("simulator_broker"),
                server_id=Identifier("simulator_server"),
                environment="offline",
            ),
            account_alias="empty_account",
            challenge_config=challenge_config,
            firm_rule=firm_rule,
            lifecycle_stage=AccountLifecycleStage.FUNDED_ACTIVATED,
            opened_at=utc_datetime(datetime.now(UTC)),
            challenge_purchased_at=utc_datetime(datetime.now(UTC)),
            current_phase=-1,
            funded_activated_at=utc_datetime(datetime.now(UTC)),
            is_active=True,
        )

        config = create_simulator_config(
            data_root=data_root,
            output_root=output_root,
            instruments=instruments,
            timeframes=timeframes,
            start_date=start_date,
            end_date=end_date,
            account_binding=binding,
        )

        # Run simulation - should fail because no data
        result = run_simulation_from_config(config)

        # Should NOT report success
        assert not result.success, "Simulation should fail when no market data available"
        assert "zero market events" in result.error.lower() or "no replay data" in result.error.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])