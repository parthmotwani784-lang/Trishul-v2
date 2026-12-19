"""Multi-Account Scenario Configuration for Prop Firm Simulator.

Defines deterministic scenarios involving multiple accounts with different firms,
challenge stages, drawdown limits, strategies, and execution conditions.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

from trishul.contracts.firm import DrawdownLimit, FirmRule, FirmScope, ResetSchedule, RuleSource
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.types import Currency, Identifier, utc_datetime
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    ChallengeConfig,
    ChallengeType,
    ExecutionScenario,
    ExecutionScenarioType,
    FeeSchedule,
    FirmAccountBinding,
    PayoutPolicy,
    SimulatorConfig,
)


@dataclass(frozen=True, slots=True)
class AccountProfile:
    """Template for creating similar accounts."""

    name: str
    challenge_type: ChallengeType
    account_size: Decimal
    currency: Currency = "USD"
    firm_id: Identifier = "firm_001"
    program_id: Identifier = "standard"
    profit_target_pct: Decimal = Decimal(10)
    max_daily_drawdown_pct: Decimal = Decimal(5)
    max_overall_drawdown_pct: Decimal = Decimal(10)
    min_trading_days: int = 0
    min_profitable_days: int = 0
    fee_schedule: FeeSchedule | None = None
    payout_policy: PayoutPolicy | None = None
    execution_scenario: ExecutionScenarioType = ExecutionScenarioType.NOMINAL


# Predefined account profiles
STANDARD_PROFILES = {
    "one_step_10k": AccountProfile(
        name="One-Step 10K",
        challenge_type=ChallengeType.ONE_STEP,
        account_size=Decimal(10000),
        profit_target_pct=Decimal(10),
        max_daily_drawdown_pct=Decimal(5),
        max_overall_drawdown_pct=Decimal(10),
        fee_schedule=FeeSchedule(challenge_fee=Decimal(100), profit_share_pct=Decimal(80)),
    ),
    "two_step_25k": AccountProfile(
        name="Two-Step 25K",
        challenge_type=ChallengeType.TWO_STEP,
        account_size=Decimal(25000),
        profit_target_pct=Decimal(8),
        max_daily_drawdown_pct=Decimal(4),
        max_overall_drawdown_pct=Decimal(8),
        min_trading_days=5,
        fee_schedule=FeeSchedule(challenge_fee=Decimal(200), profit_share_pct=Decimal(85)),
    ),
    "instant_50k": AccountProfile(
        name="Instant Funded 50K",
        challenge_type=ChallengeType.INSTANT_FUNDED,
        account_size=Decimal(50000),
        profit_target_pct=Decimal(0),  # No challenge
        max_daily_drawdown_pct=Decimal(3),
        max_overall_drawdown_pct=Decimal(6),
        fee_schedule=FeeSchedule(
            challenge_fee=Decimal(500),
            monthly_subscription=Decimal(100),
            profit_share_pct=Decimal(90),
        ),
    ),
    "aggressive_100k": AccountProfile(
        name="Aggressive 100K",
        challenge_type=ChallengeType.TWO_STEP,
        account_size=Decimal(100000),
        profit_target_pct=Decimal(10),
        max_daily_drawdown_pct=Decimal(5),
        max_overall_drawdown_pct=Decimal(10),
        fee_schedule=FeeSchedule(challenge_fee=Decimal(1000), profit_share_pct=Decimal(75)),
    ),
}


def create_firm_rule_from_profile(profile: AccountProfile, phase: int = 0) -> FirmRule:
    """Create a FirmRule from an account profile for a specific phase."""
    now = utc_datetime(datetime.now(UTC))
    scope = FirmScope(
        schema_version=1,
        firm_id=profile.firm_id,
        program_id=profile.program_id,
        phase_id=Identifier(f"phase_{phase}"),
    )

    # Daily drawdown
    daily = DrawdownLimit(
        schema_version=1,
        basis="equity",
        high_water="intraday_trailing",
        unit="fraction",
        threshold=profile.max_daily_drawdown_pct / 100,
        equality="breach_on_equal",
    )

    # Overall drawdown
    overall = DrawdownLimit(
        schema_version=1,
        basis="equity",
        high_water="intraday_trailing",
        unit="fraction",
        threshold=profile.max_overall_drawdown_pct / 100,
        equality="breach_on_equal",
    )

    # Reset schedule (daily at 17:00 ET)
    reset = ResetSchedule(
        schema_version=1,
        zone="America/New_York",
        tzdata_version="2024a",
        hour=17,
        minute=0,
        fold="first",
        gap="reject",
    )

    rule_digest = sha256(f"{profile.name} phase {phase}".encode()).hexdigest()
    rule = FirmRule(
        schema_version=1,
        scope=scope,
        revision=Identifier(f"v{phase + 1}"),
        source=RuleSource(
            schema_version=1,
            reference=f"{profile.name} phase {phase}",
            digest=rule_digest,
            verification="synthetic",
        ),
        effective_from=now,
        effective_until=None,
        currency=profile.currency,
        daily=daily,
        overall=overall,
        reset=reset,
        cash_flows="include",
        fees="net",
        max_age_seconds=86400 * 7,  # 1 week
    )
    return rule


def create_challenge_config(profile: AccountProfile) -> ChallengeConfig:
    """Create ChallengeConfig from profile."""
    # Create firm rules for each phase
    num_phases = 1 if profile.challenge_type == ChallengeType.ONE_STEP else 2
    if profile.challenge_type == ChallengeType.INSTANT_FUNDED:
        num_phases = 0

    phases = tuple(create_firm_rule_from_profile(profile, i) for i in range(num_phases))

    return ChallengeConfig(
        schema_version=1,
        challenge_type=profile.challenge_type,
        account_size=profile.account_size,
        currency=profile.currency,
        phases=phases,
        fee_schedule=profile.fee_schedule
        or FeeSchedule(schema_version=1, challenge_fee=Decimal(100)),
        profit_target_pct=profile.profit_target_pct,
        max_daily_drawdown_pct=profile.max_daily_drawdown_pct,
        max_overall_drawdown_pct=profile.max_overall_drawdown_pct,
        min_trading_days=profile.min_trading_days,
        min_profitable_days=profile.min_profitable_days,
    )


def create_account_binding(
    alias: str,
    profile: AccountProfile,
    account_id: Identifier,
    started_at: datetime | None = None,
) -> FirmAccountBinding:
    """Create a FirmAccountBinding from a profile."""
    challenge_config = create_challenge_config(profile)
    started = utc_datetime(started_at or datetime.now(UTC))

    # Determine initial stage
    if profile.challenge_type == ChallengeType.INSTANT_FUNDED:
        initial_stage = AccountLifecycleStage.FUNDED_ACTIVATED
        current_phase = -1  # No phases for instant funded
    else:
        initial_stage = AccountLifecycleStage.CHALLENGE_PURCHASED
        current_phase = 0

    account = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id=Identifier("simulator"),
        server_id=Identifier("simulator"),
        account_id=account_id,
    )

    binding = FirmAccountBinding(
        schema_version=1,
        account=account,
        account_alias=alias,
        challenge_config=challenge_config,
        firm_rule=challenge_config.phases[0]
        if challenge_config.phases
        else create_firm_rule_from_profile(profile),
        lifecycle_stage=initial_stage,
        opened_at=started,
        current_phase=current_phase,
        phase_started_at=started
        if initial_stage == AccountLifecycleStage.EVALUATION_ACTIVE
        else None,
        challenge_purchased_at=started,
        is_active=True,
    )
    return binding


@dataclass(frozen=True, slots=True)
class MultiAccountScenario:
    """Complete multi-account scenario definition."""

    scenario_id: Identifier
    name: str
    description: str
    accounts: tuple[FirmAccountBinding, ...]
    instruments: tuple[str, ...]
    start_date: datetime
    end_date: datetime
    execution_scenario: ExecutionScenario = field(default_factory=ExecutionScenario.nominal)
    config_overrides: dict[str, Any] = field(default_factory=dict)


def create_standard_scenarios() -> dict[str, MultiAccountScenario]:
    """Create a set of standard multi-account scenarios."""
    scenarios = {}

    # Single account scenarios (baseline)
    for profile_key, profile in STANDARD_PROFILES.items():
        binding = create_account_binding(
            f"{profile_key}_001", profile, Identifier(f"acc_{profile_key}_001")
        )
        scenarios[f"single_{profile_key}"] = MultiAccountScenario(
            scenario_id=Identifier(f"single_{profile_key}"),
            name=f"Single Account: {profile.name}",
            description=f"Baseline single account with {profile.name} profile",
            accounts=(binding,),
            instruments=("XAUUSD", "EURUSD", "GBPUSD"),
            start_date=datetime(2024, 1, 1, tzinfo=UTC),
            end_date=datetime(2024, 12, 31, tzinfo=UTC),
        )

    # 5 accounts - mixed profiles
    bindings_5 = [
        create_account_binding(
            "conservative_001", STANDARD_PROFILES["one_step_10k"], Identifier("acc_c_001")
        ),
        create_account_binding(
            "moderate_001", STANDARD_PROFILES["two_step_25k"], Identifier("acc_m_001")
        ),
        create_account_binding(
            "aggressive_001", STANDARD_PROFILES["aggressive_100k"], Identifier("acc_a_001")
        ),
        create_account_binding(
            "instant_001", STANDARD_PROFILES["instant_50k"], Identifier("acc_i_001")
        ),
        create_account_binding(
            "conservative_002", STANDARD_PROFILES["one_step_10k"], Identifier("acc_c_002")
        ),
    ]
    scenarios["mixed_5"] = MultiAccountScenario(
        scenario_id=Identifier("mixed_5"),
        name="Mixed 5 Accounts",
        description="5 accounts with different challenge profiles",
        accounts=tuple(bindings_5),
        instruments=("XAUUSD", "EURUSD", "GBPUSD", "USDJPY"),
        start_date=datetime(2024, 1, 1, tzinfo=UTC),
        end_date=datetime(2024, 12, 31, tzinfo=UTC),
    )

    # 10 accounts - 2 of each profile
    bindings_10 = []
    for _i, (profile_key, profile) in enumerate(STANDARD_PROFILES.items()):
        for j in range(2):
            alias = f"{profile_key}_{j + 1:03d}"
            bindings_10.append(
                create_account_binding(alias, profile, Identifier(f"acc_{profile_key}_{j + 1}"))
            )
    scenarios["mixed_10"] = MultiAccountScenario(
        scenario_id=Identifier("mixed_10"),
        name="Mixed 10 Accounts",
        description="10 accounts (2 per profile)",
        accounts=tuple(bindings_10),
        instruments=("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD"),
        start_date=datetime(2024, 1, 1, tzinfo=UTC),
        end_date=datetime(2024, 12, 31, tzinfo=UTC),
    )

    # 25 accounts - stress test
    bindings_25 = []
    for i in range(25):
        profile_key = list(STANDARD_PROFILES.keys())[i % len(STANDARD_PROFILES)]
        profile = STANDARD_PROFILES[profile_key]
        alias = f"{profile_key}_{i + 1:03d}"
        bindings_25.append(
            create_account_binding(alias, profile, Identifier(f"acc_{profile_key}_{i + 1}"))
        )
    scenarios["mixed_25"] = MultiAccountScenario(
        scenario_id=Identifier("mixed_25"),
        name="Mixed 25 Accounts",
        description="25 accounts for stress testing",
        accounts=tuple(bindings_25),
        instruments=("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD"),
        start_date=datetime(2024, 1, 1, tzinfo=UTC),
        end_date=datetime(2024, 12, 31, tzinfo=UTC),
    )

    # 50 accounts - large scale
    bindings_50 = []
    for i in range(50):
        profile_key = list(STANDARD_PROFILES.keys())[i % len(STANDARD_PROFILES)]
        profile = STANDARD_PROFILES[profile_key]
        alias = f"{profile_key}_{i + 1:03d}"
        bindings_50.append(
            create_account_binding(alias, profile, Identifier(f"acc_{profile_key}_{i + 1}"))
        )
    scenarios["mixed_50"] = MultiAccountScenario(
        scenario_id=Identifier("mixed_50"),
        name="Mixed 50 Accounts",
        description="50 accounts for large-scale testing",
        accounts=tuple(bindings_50),
        instruments=("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD"),
        start_date=datetime(2024, 1, 1, tzinfo=UTC),
        end_date=datetime(2024, 12, 31, tzinfo=UTC),
    )

    # 100 accounts - maximum scale
    bindings_100 = []
    for i in range(100):
        profile_key = list(STANDARD_PROFILES.keys())[i % len(STANDARD_PROFILES)]
        profile = STANDARD_PROFILES[profile_key]
        alias = f"{profile_key}_{i + 1:03d}"
        bindings_100.append(
            create_account_binding(alias, profile, Identifier(f"acc_{profile_key}_{i + 1}"))
        )
    scenarios["mixed_100"] = MultiAccountScenario(
        scenario_id=Identifier("mixed_100"),
        name="Mixed 100 Accounts",
        description="100 accounts for maximum scale testing",
        accounts=tuple(bindings_100),
        instruments=(
            "XAUUSD",
            "EURUSD",
            "GBPUSD",
            "USDJPY",
            "AUDUSD",
            "USDCAD",
            "NZDUSD",
            "EURJPY",
        ),
        start_date=datetime(2024, 1, 1, tzinfo=UTC),
        end_date=datetime(2024, 12, 31, tzinfo=UTC),
    )

    return scenarios


def create_simulator_config_from_scenario(
    scenario: MultiAccountScenario,
    simulator_id: Identifier,
    data_root: Path,
    output_root: Path,
    seed: int = 0,
) -> SimulatorConfig:
    """Create SimulatorConfig from a MultiAccountScenario."""
    return SimulatorConfig(
        simulator_id=simulator_id,
        name=scenario.name,
        description=scenario.description,
        seed=seed,
        start_date=scenario.start_date.date(),
        end_date=scenario.end_date.date(),
        instruments=scenario.instruments,
        timeframes=("M1", "H1"),
        accounts=scenario.accounts,
        data_root=data_root,
        output_root=output_root,
        execution_scenario=scenario.execution_scenario.scenario_type,
        **scenario.config_overrides,
    )


def iterate_scenario_accounts(scenario: MultiAccountScenario) -> Iterator[FirmAccountBinding]:
    """Iterate over accounts in a scenario."""
    yield from scenario.accounts


def filter_accounts_by_stage(
    scenario: MultiAccountScenario,
    stage: AccountLifecycleStage,
) -> tuple[FirmAccountBinding, ...]:
    """Filter accounts by lifecycle stage."""
    return tuple(a for a in scenario.accounts if a.lifecycle_stage == stage)


def filter_accounts_by_firm(
    scenario: MultiAccountScenario,
    firm_id: Identifier,
) -> tuple[FirmAccountBinding, ...]:
    """Filter accounts by firm."""

    def get_firm_id(binding: FirmAccountBinding) -> Identifier | None:
        if binding.challenge_config.phases:
            return binding.challenge_config.phases[0].scope.firm_id
        # For instant funded, use the firm_rule's scope
        return binding.firm_rule.scope.firm_id

    return tuple(a for a in scenario.accounts if get_firm_id(a) == firm_id)
