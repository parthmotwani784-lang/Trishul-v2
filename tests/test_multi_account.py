"""Tests for multi-account scenarios."""

from __future__ import annotations

from decimal import Decimal
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trishul.simulator.multi_account import (
    STANDARD_PROFILES,
    AccountProfile,
    create_account_binding,
    create_challenge_config,
    create_firm_rule_from_profile,
    create_simulator_config_from_scenario,
    create_standard_scenarios,
    filter_accounts_by_stage,
    filter_accounts_by_firm,
)
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    ChallengeType,
    ExecutionScenarioType,
)
from trishul.contracts.types import Identifier


class TestAccountProfiles:
    def test_standard_profiles_exist(self):
        assert "one_step_10k" in STANDARD_PROFILES
        assert "two_step_25k" in STANDARD_PROFILES
        assert "instant_50k" in STANDARD_PROFILES
        assert "aggressive_100k" in STANDARD_PROFILES

    def test_profile_attributes(self):
        profile = STANDARD_PROFILES["one_step_10k"]
        assert profile.name == "One-Step 10K"
        assert profile.challenge_type == ChallengeType.ONE_STEP
        assert profile.account_size == Decimal(10000)
        assert profile.currency == "USD"

    def test_custom_profile(self):
        profile = AccountProfile(
            name="Custom 50K",
            challenge_type=ChallengeType.TWO_STEP,
            account_size=Decimal(50000),
            profit_target_pct=Decimal(12),
            max_daily_drawdown_pct=Decimal(4),
            max_overall_drawdown_pct=Decimal(8),
        )
        assert profile.name == "Custom 50K"
        assert profile.profit_target_pct == Decimal(12)


class TestFirmRuleCreation:
    def test_create_firm_rule_one_step(self):
        profile = STANDARD_PROFILES["one_step_10k"]
        rule = create_firm_rule_from_profile(profile, phase=0)

        assert rule.scope.phase_id == "phase_0"
        assert rule.daily is not None
        assert rule.overall is not None
        assert rule.daily.high_water == "intraday_trailing"
        assert rule.overall.high_water == "intraday_trailing"

    def test_create_firm_rule_two_step(self):
        profile = STANDARD_PROFILES["two_step_25k"]
        rule0 = create_firm_rule_from_profile(profile, phase=0)
        rule1 = create_firm_rule_from_profile(profile, phase=1)

        assert rule0.scope.phase_id == "phase_0"
        assert rule1.scope.phase_id == "phase_1"
        # Both phases have same limits for two-step
        assert rule0.daily.threshold == rule1.daily.threshold


class TestChallengeConfigCreation:
    def test_one_step_config(self):
        profile = STANDARD_PROFILES["one_step_10k"]
        config = create_challenge_config(profile)

        assert config.challenge_type == ChallengeType.ONE_STEP
        assert config.account_size == Decimal(10000)
        assert len(config.phases) == 1
        assert config.fee_schedule.challenge_fee == Decimal(100)

    def test_two_step_config(self):
        profile = STANDARD_PROFILES["two_step_25k"]
        config = create_challenge_config(profile)

        assert config.challenge_type == ChallengeType.TWO_STEP
        assert len(config.phases) == 2

    def test_instant_funded_config(self):
        profile = STANDARD_PROFILES["instant_50k"]
        config = create_challenge_config(profile)

        assert config.challenge_type == ChallengeType.INSTANT_FUNDED
        assert len(config.phases) == 0
        assert config.fee_schedule.monthly_subscription == Decimal(100)


class TestAccountBinding:
    def test_create_binding_one_step(self):
        profile = STANDARD_PROFILES["one_step_10k"]
        binding = create_account_binding("test_001", profile, Identifier("acc_001"))

        assert binding.account.account_id == Identifier("acc_001")
        assert binding.lifecycle_stage == AccountLifecycleStage.CHALLENGE_PURCHASED
        assert binding.current_phase == 0
        assert binding.is_active

    def test_create_binding_instant_funded(self):
        profile = STANDARD_PROFILES["instant_50k"]
        binding = create_account_binding("test_001", profile, Identifier("acc_001"))

        assert binding.lifecycle_stage == AccountLifecycleStage.FUNDED_ACTIVATED
        assert binding.current_phase == -1  # No phases for instant funded


class TestStandardScenarios:
    def test_scenarios_exist(self):
        scenarios = create_standard_scenarios()
        assert "single_one_step_10k" in scenarios
        assert "mixed_5" in scenarios
        assert "mixed_10" in scenarios
        assert "mixed_25" in scenarios
        assert "mixed_50" in scenarios
        assert "mixed_100" in scenarios

    def test_scenario_account_counts(self):
        scenarios = create_standard_scenarios()
        assert len(scenarios["mixed_5"].accounts) == 5
        assert len(scenarios["mixed_10"].accounts) == 8  # 4 profiles * 2 each
        assert len(scenarios["mixed_25"].accounts) == 25
        assert len(scenarios["mixed_50"].accounts) == 50
        assert len(scenarios["mixed_100"].accounts) == 100

    def test_scenario_unique_accounts(self):
        scenarios = create_standard_scenarios()
        for name, scenario in scenarios.items():
            aliases = [str(a.account.account_id) for a in scenario.accounts]
            assert len(aliases) == len(set(aliases)), f"Duplicate aliases in {name}"

    def test_scenario_instruments(self):
        scenarios = create_standard_scenarios()
        # Larger scenarios have more instruments
        assert len(scenarios["mixed_5"].instruments) >= 4
        assert len(scenarios["mixed_100"].instruments) >= 8


class TestFiltering:
    def test_filter_by_stage(self):
        scenarios = create_standard_scenarios()
        scenario = scenarios["mixed_10"]

        purchased = filter_accounts_by_stage(scenario, AccountLifecycleStage.CHALLENGE_PURCHASED)
        # All non-instant accounts start at CHALLENGE_PURCHASED
        assert len(purchased) > 0

        funded = filter_accounts_by_stage(scenario, AccountLifecycleStage.FUNDED_ACTIVATED)
        # Only instant funded start at FUNDED_ACTIVATED
        assert len(funded) == 2  # 2 instant_50k accounts

    def test_filter_by_firm(self):
        scenarios = create_standard_scenarios()
        scenario = scenarios["mixed_10"]

        firm_accounts = filter_accounts_by_firm(scenario, Identifier("firm_001"))
        assert len(firm_accounts) == 8  # 8 accounts in mixed_10


class TestSimulatorConfigCreation:
    def test_create_config_from_scenario(self):
        scenarios = create_standard_scenarios()
        scenario = scenarios["mixed_5"]

        config = create_simulator_config_from_scenario(
            scenario,
            Identifier("sim_test"),
            Path("./data"),
            Path("./output"),
            seed=42,
        )

        assert config.simulator_id == "sim_test"
        assert config.seed == 42
        assert len(config.accounts) == 5
        assert config.instruments == scenario.instruments
        assert config.execution_scenario == ExecutionScenarioType.NOMINAL