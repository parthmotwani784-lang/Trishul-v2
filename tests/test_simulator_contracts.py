"""Tests for simulator contracts."""

from __future__ import annotations

from decimal import Decimal
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trishul.simulator.contracts import (
    AccountLifecycleStage,
    CashFlowEvent,
    CashFlowType,
    ChallengeConfig,
    ChallengeType,
    ExecutionScenario,
    ExecutionScenarioType,
    FeeSchedule,
    FirmAccountBinding,
    PayoutPolicy,
    SimulatorConfig,
    SimulatorFault,
    SimulatorFaultType,
)


class TestFeeSchedule:
    def test_default_values(self):
        fs = FeeSchedule(challenge_fee=Decimal(100))
        assert fs.challenge_fee == Decimal(100)
        assert fs.reset_fee == Decimal(0)
        assert fs.profit_share_pct == Decimal(80)

    def test_profit_share_validation(self):
        with pytest.raises(ValueError):
            FeeSchedule(challenge_fee=Decimal(100), profit_share_pct=Decimal(150))


class TestChallengeConfig:
    def test_one_step_config(self):
        config = ChallengeConfig(
            challenge_type=ChallengeType.ONE_STEP,
            account_size=Decimal(10000),
            currency="USD",
            phases=(),
            fee_schedule=FeeSchedule(challenge_fee=Decimal(100)),
        )
        assert config.challenge_type == ChallengeType.ONE_STEP
        assert config.account_size == Decimal(10000)

    def test_date_validation(self):
        with pytest.raises(ValueError):
            ChallengeConfig(
                challenge_type=ChallengeType.ONE_STEP,
                account_size=Decimal(10000),
                currency="USD",
                phases=(),
                fee_schedule=FeeSchedule(challenge_fee=Decimal(100)),
                start_date=datetime(2024, 12, 31, tzinfo=UTC).date(),
                end_date=datetime(2024, 1, 1, tzinfo=UTC).date(),
            )


class TestExecutionScenario:
    def test_nominal_scenario(self):
        scenario = ExecutionScenario.nominal()
        assert scenario.scenario_type == ExecutionScenarioType.NOMINAL
        assert scenario.spread_multiplier == Decimal(1)

    def test_stress_scenario(self):
        scenario = ExecutionScenario.stress()
        assert scenario.scenario_type == ExecutionScenarioType.VARIABLE_SPREAD
        assert scenario.spread_multiplier == Decimal(3)
        assert scenario.base_slippage_ticks == 2


class TestSimulatorFault:
    def test_fault_creation(self):
        fault = SimulatorFault(
            fault_type=SimulatorFaultType.STALE_MARKET_DATA,
            parameters={"stale_seconds": 60},
        )
        assert fault.fault_type == SimulatorFaultType.STALE_MARKET_DATA
        assert fault.parameters["stale_seconds"] == 60
        assert fault.severity == "warning"

    def test_fault_with_trigger(self):
        fault = SimulatorFault(
            fault_type=SimulatorFaultType.MARKET_GAP,
            trigger_at=datetime.now(UTC),
            trigger_condition="news_event",
            duration_seconds=300,
        )
        assert fault.trigger_at is not None
        assert fault.trigger_condition == "news_event"
        assert fault.duration_seconds == 300


class TestSimulatorConfig:
    def test_minimal_config(self):
        from trishul.simulator.multi_account import create_account_binding, STANDARD_PROFILES
        from trishul.contracts.types import Identifier

        profile = STANDARD_PROFILES["one_step_10k"]
        binding = create_account_binding("test_001", profile, Identifier("acc_test"))

        config = SimulatorConfig(
            simulator_id=Identifier("sim_test"),
            name="Test Sim",
            start_date=datetime(2024, 1, 1, tzinfo=UTC).date(),
            end_date=datetime(2024, 12, 31, tzinfo=UTC).date(),
            instruments=("XAUUSD",),
            accounts=(binding,),
            data_root=Path("./data"),
            output_root=Path("./output"),
        )
        assert config.simulator_id == "sim_test"
        assert len(config.accounts) == 1

    def test_account_limit_validation(self):
        from trishul.simulator.multi_account import create_account_binding, STANDARD_PROFILES
        from trishul.contracts.types import Identifier

        profile = STANDARD_PROFILES["one_step_10k"]
        bindings = tuple(
            create_account_binding(f"test_{i:03d}", profile, Identifier(f"acc_{i}"))
            for i in range(101)
        )

        with pytest.raises(ValueError):
            SimulatorConfig(
                simulator_id=Identifier("sim_test"),
                name="Test Sim",
                start_date=datetime(2024, 1, 1, tzinfo=UTC).date(),
                end_date=datetime(2024, 12, 31, tzinfo=UTC).date(),
                instruments=("XAUUSD",),
                accounts=bindings,
                data_root=Path("./data"),
                output_root=Path("./output"),
                max_concurrent_accounts=100,
            )


class TestCashFlowEvent:
    def test_cash_flow_creation(self):
        event = CashFlowEvent(
            event_id="test-001",
            account_alias="test_account",
            timestamp=datetime.now(UTC),
            flow_type=CashFlowType.CHALLENGE_FEE,
            amount=Decimal(-100),
            currency="USD",
            description="Challenge fee",
        )
        assert event.flow_type == CashFlowType.CHALLENGE_FEE
        assert event.amount == Decimal(-100)