"""Simulator-specific contracts extending TRISHUL V2 core contracts.

These contracts define the simulator's configuration, account lifecycle, execution
scenarios, fault injection, and reporting structures. They extend (not replace)
the core contracts from trishul.contracts.*.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, model_validator

from trishul.contracts.firm import FirmBinding, FirmRule
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.types import (
    Contract,
    Currency,
    Digest,
    ExactDecimal,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
    canonical_bytes,
)

# =============================================================================
# Enumerations
# =============================================================================


class AccountLifecycleStage(StrEnum):
    """Prop firm account lifecycle stages."""

    CHALLENGE_PURCHASED = "challenge_purchased"
    EVALUATION_ACTIVE = "evaluation_active"
    VERIFICATION_PHASE = "verification_phase"
    CHALLENGE_PASSED = "challenge_passed"
    CHALLENGE_FAILED = "challenge_failed"
    FUNDED_ACTIVATED = "funded_activated"
    PAYOUT_ELIGIBLE = "payout_eligible"
    PAYOUT_REQUESTED = "payout_requested"
    PAYOUT_APPROVED = "payout_approved"
    PAYOUT_DENIED = "payout_denied"
    PAYOUT_RECEIVED = "payout_received"
    ACCOUNT_SCALING = "account_scaling"
    ACCOUNT_RESET = "account_reset"
    ACCOUNT_SUSPENDED = "account_suspended"
    ACCOUNT_TERMINATED = "account_terminated"


class ChallengeType(StrEnum):
    """Prop firm challenge profile types."""

    ONE_STEP = "one_step"
    TWO_STEP = "two_step"
    MULTI_STEP = "multi_step"
    INSTANT_FUNDED = "instant_funded"


class CashFlowType(StrEnum):
    """Cash flow event types for payout accounting."""

    CHALLENGE_FEE = "challenge_fee"
    RESET_FEE = "reset_fee"
    ACTIVATION_FEE = "activation_fee"
    SUBSCRIPTION_COST = "subscription_cost"
    TRADING_PNL = "trading_pnl"
    TRADING_PNL_UNREALIZED = "trading_pnl_unrealized"
    COMMISSION = "commission"
    SWAP = "swap"
    PROFIT_SHARE = "profit_share"
    PAYOUT_RECEIVED = "payout_received"
    WITHDRAWAL = "withdrawal"
    SCALING_FEE = "scaling_fee"


class SimulatorFaultType(StrEnum):
    """Deterministic fault injection types."""

    STALE_MARKET_DATA = "stale_market_data"
    MISSING_MARKET_DATA = "missing_market_data"
    DUPLICATE_EVENTS = "duplicate_events"
    OUT_OF_ORDER_EVENTS = "out_of_order_events"
    SPREAD_EXPANSION = "spread_expansion"
    MARKET_GAP = "market_gap"
    DATABASE_CONTENTION = "database_contention"
    PROCESS_CRASH = "process_crash"
    INTERRUPTED_REPLAY = "interrupted_replay"
    LOST_ACK = "lost_ack"
    UNRECONCILED_POSITION = "unreconciled_position"
    DST_BOUNDARY = "dst_boundary"
    DRAWDOWN_BREACH_INTRABAR = "drawdown_breach_intrabar"
    INCORRECT_BASELINE_RESTART = "incorrect_baseline_restart"
    CONCURRENT_RESEARCH = "concurrent_research"
    CONNECTION_FAILURE = "connection_failure"


class ExecutionScenarioType(StrEnum):
    """Execution scenario types for SHIVA broker."""

    NOMINAL = "nominal"
    VARIABLE_SPREAD = "variable_spread"
    HIGH_SLIPPAGE = "high_slippage"
    EXECUTION_LATENCY = "execution_latency"
    PARTIAL_FILLS = "partial_fills"
    ORDER_REJECTION = "order_rejection"
    PRICE_GAPS = "price_gaps"
    LOST_ACKNOWLEDGEMENT = "lost_acknowledgement"
    MARKET_CLOSURE = "market_closure"
    CONNECTION_FAILURE = "connection_failure"
    LIQUIDITY_CONSTRAINT = "liquidity_constraint"
    STOP_LOSS_SLIPPAGE = "stop_loss_slippage"
    TAKE_PROFIT_SLIPPAGE = "take_profit_slippage"


class ScenarioOutcome(StrEnum):
    """Scenario execution outcomes."""

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    INCOMPLETE = "incomplete"


# =============================================================================
# Configuration Contracts
# =============================================================================


class FeeSchedule(Contract):
    """Prop firm fee schedule for a challenge or funded account."""

    schema_version: Literal[1] = 1
    challenge_fee: NonnegativeDecimal
    reset_fee: NonnegativeDecimal = Decimal(0)
    activation_fee: NonnegativeDecimal = Decimal(0)
    monthly_subscription: NonnegativeDecimal = Decimal(0)
    profit_share_pct: Annotated[Decimal, Field(ge=0, le=100)] = Decimal(80)
    minimum_payout: NonnegativeDecimal = Decimal(0)
    withdrawal_fee: NonnegativeDecimal = Decimal(0)
    scaling_fee: NonnegativeDecimal = Decimal(0)

    @model_validator(mode="after")
    def validate_profit_share(self) -> FeeSchedule:
        if self.profit_share_pct > 100:
            raise ValueError("Profit share percentage cannot exceed 100")
        return self


class ChallengeConfig(Contract):
    """Complete challenge configuration including all phases."""

    schema_version: Literal[1] = 1
    challenge_type: ChallengeType
    account_size: PositiveDecimal
    currency: Currency
    phases: tuple[FirmRule, ...]  # One FirmRule per phase
    fee_schedule: FeeSchedule
    profit_target_pct: Annotated[Decimal, Field(ge=0, le=100)] = Decimal(10)
    max_daily_drawdown_pct: Annotated[Decimal, Field(gt=0, le=100)] = Decimal(5)
    max_overall_drawdown_pct: Annotated[Decimal, Field(gt=0, le=100)] = Decimal(10)
    min_trading_days: Annotated[int, Field(ge=0)] = 0
    min_profitable_days: Annotated[int, Field(ge=0)] = 0
    max_position_size_pct: Annotated[Decimal, Field(gt=0, le=100)] = Decimal(100)
    news_restriction: bool = False
    overnight_allowed: bool = True
    weekend_allowed: bool = True
    inactivity_days: Annotated[int, Field(ge=0)] = 30
    account_expiry_days: Annotated[int, Field(ge=1)] = 365
    copy_trading_allowed: bool = False
    max_capital_allocation: PositiveDecimal | None = None


class PayoutPolicy(Contract):
    """Payout eligibility and processing rules."""

    schema_version: Literal[1] = 1
    min_profit_pct: Annotated[Decimal, Field(ge=0)] = Decimal(0)
    min_days_since_last_payout: Annotated[int, Field(ge=0)] = 14
    max_payout_frequency_per_month: Annotated[int, Field(ge=1)] = 2
    profit_split_tiers: tuple[tuple[Decimal, Decimal], ...] = (
        (Decimal(0), Decimal(80)),
        (Decimal(5000), Decimal(85)),
        (Decimal(25000), Decimal(90)),
    )
    withdrawal_restrictions: tuple[str, ...] = ()
    equity_buffer_pct: Annotated[Decimal, Field(ge=0, le=100)] = Decimal(0)
    scaling_requirements: tuple[str, ...] = ()


class FirmAccountBinding(Contract):
    """Binds a TRISHUL account to a prop firm challenge configuration."""

    schema_version: Literal[1] = 1
    account: AccountIdentity
    account_alias: str = ""
    challenge_config: ChallengeConfig
    firm_rule: FirmRule  # Current active phase rule
    lifecycle_stage: AccountLifecycleStage = AccountLifecycleStage.CHALLENGE_PURCHASED
    opened_at: UtcTime
    current_phase: Annotated[int, Field(ge=-1)] = 0
    phase_started_at: UtcTime | None = None
    challenge_purchased_at: UtcTime
    verification_started_at: UtcTime | None = None
    funded_activated_at: UtcTime | None = None
    last_payout_at: UtcTime | None = None
    consecutive_losses: Annotated[int, Field(ge=0)] = 0
    total_resets: Annotated[int, Field(ge=0)] = 0
    is_active: bool = True

    @model_validator(mode="after")
    def validate_binding(self) -> FirmAccountBinding:
        if self.account.environment != "offline":
            raise ValueError("Simulator only supports offline accounts")
        if self.current_phase >= 0 and self.current_phase >= len(self.challenge_config.phases):
            raise ValueError("Current phase index exceeds configured phases")
        return self

    def to_firm_binding(self) -> FirmBinding:
        """Convert to core FirmBinding for firm intelligence evaluation."""
        current_rule = self.firm_rule
        # Use the same digest computation as firm_intelligence
        import hashlib

        from trishul.contracts.types import canonical_bytes

        rule_digest = hashlib.sha256(canonical_bytes(current_rule)).hexdigest()
        return FirmBinding(
            schema_version=1,
            account=self.account,
            scope=current_rule.scope,
            currency=self.challenge_config.currency,
            rule_digest=rule_digest,
            opened_at=self.opened_at,
        )


class SimulatorConfig(Contract):
    """Root simulator configuration."""

    schema_version: Literal[1] = 1
    simulator_id: Identifier
    name: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    description: str = ""
    seed: Annotated[int, Field(ge=0)] = 0
    start_date: date
    end_date: date
    instruments: tuple[str, ...]
    timeframes: tuple[str, ...] = ("M1",)
    accounts: tuple[FirmAccountBinding, ...]
    data_root: Path
    output_root: Path
    authority_settings: Path | None = None
    checkpoint_interval: Annotated[int, Field(ge=1)] = 1000  # Events between checkpoints
    max_memory_mb: Annotated[int, Field(ge=100)] = 4096
    max_concurrent_accounts: Annotated[int, Field(ge=1, le=100)] = 100
    replay_batch_size: Annotated[int, Field(ge=1, le=10000)] = 10000
    virtual_time_acceleration: Annotated[Decimal, Field(gt=0)] = Decimal(
        1000
    )  # Simulated seconds per real second
    enabled_faults: tuple[SimulatorFaultType, ...] = ()
    execution_scenario: ExecutionScenarioType = ExecutionScenarioType.NOMINAL
    enable_dashboard_export: bool = True
    enable_detailed_logging: bool = False

    @model_validator(mode="after")
    def validate_config(self) -> SimulatorConfig:
        if self.end_date <= self.start_date:
            raise ValueError("End date must be after start date")
        if not self.instruments:
            raise ValueError("At least one instrument required")
        if not self.accounts:
            raise ValueError("At least one account required")
        if len(self.accounts) > self.max_concurrent_accounts:
            raise ValueError("Account count exceeds max_concurrent_accounts")
        # Verify all accounts use instruments in the config
        for _account in self.accounts:
            # FirmRule scope includes instrument via program/phase
            pass
        return self


# =============================================================================
# Execution Scenario Contracts
# =============================================================================


class ExecutionScenario(Contract):
    """Configurable execution scenario for SHIVA simulated broker."""

    schema_version: Literal[1] = 1
    scenario_type: ExecutionScenarioType
    # Variable spread parameters
    spread_multiplier: Annotated[Decimal, Field(ge=0)] = Decimal(1)
    spread_volatility_pct: Annotated[Decimal, Field(ge=0)] = Decimal(0)
    # Slippage parameters
    base_slippage_ticks: Annotated[int, Field(ge=0)] = 0
    slippage_volatility_ticks: Annotated[int, Field(ge=0)] = 0
    # Latency parameters (microseconds)
    base_latency_us: Annotated[int, Field(ge=0)] = 0
    latency_jitter_us: Annotated[int, Field(ge=0)] = 0
    # Partial fill parameters
    partial_fill_probability: Annotated[Decimal, Field(ge=0, le=1)] = Decimal(0)
    min_fill_ratio: Annotated[Decimal, Field(gt=0, le=1)] = Decimal(0.1)
    # Rejection parameters
    rejection_probability: Annotated[Decimal, Field(ge=0, le=1)] = Decimal(0)
    rejection_reasons: tuple[str, ...] = ("liquidity", "price_moved", "margin")
    # Gap parameters
    gap_probability: Annotated[Decimal, Field(ge=0, le=1)] = Decimal(0)
    max_gap_ticks: Annotated[int, Field(ge=0)] = 100
    # Lost ACK parameters
    lost_ack_probability: Annotated[Decimal, Field(ge=0, le=1)] = Decimal(0)
    # Market closure
    closure_probability: Annotated[Decimal, Field(ge=0, le=1)] = Decimal(0)
    closure_duration_min: Annotated[int, Field(ge=1)] = 5
    # Connection failure
    connection_failure_probability: Annotated[Decimal, Field(ge=0, le=1)] = Decimal(0)
    connection_recovery_time_s: Annotated[int, Field(ge=1)] = 30
    # Liquidity constraint
    max_lot_size: Decimal | None = None
    # Stop/TP slippage
    stop_slippage_ticks: Annotated[int, Field(ge=0)] = 0
    tp_slippage_ticks: Annotated[int, Field(ge=0)] = 0

    @classmethod
    def nominal(cls) -> ExecutionScenario:
        return cls(scenario_type=ExecutionScenarioType.NOMINAL)

    @classmethod
    def stress(cls) -> ExecutionScenario:
        return cls(
            scenario_type=ExecutionScenarioType.VARIABLE_SPREAD,
            spread_multiplier=Decimal(3),
            spread_volatility_pct=Decimal(50),
            base_slippage_ticks=2,
            slippage_volatility_ticks=3,
            base_latency_us=5000,
            latency_jitter_us=10000,
            partial_fill_probability=Decimal(0.1),
            rejection_probability=Decimal(0.02),
            gap_probability=Decimal(0.001),
            lost_ack_probability=Decimal(0.005),
        )


# =============================================================================
# Fault Injection Contracts
# =============================================================================


class SimulatorFault(Contract):
    """Single fault injection specification."""

    schema_version: Literal[1] = 1
    fault_type: SimulatorFaultType
    target_account: str | None = None  # None = all accounts
    target_instrument: str | None = None  # None = all instruments
    target_injection_point: FaultInjectionPoint | None = None  # None = any point
    trigger_at: UtcTime | None = None  # None = random within simulation
    trigger_condition: str = ""  # Expression evaluated at runtime
    parameters: dict[str, Any] = Field(default_factory=dict)
    duration_seconds: Annotated[int, Field(ge=0)] = 0  # 0 = permanent
    severity: Literal["warning", "degraded", "critical"] = "warning"


class FaultInjectionPoint(StrEnum):
    """Points in the simulation pipeline where faults can be injected."""

    DATA_READ = "data_read"
    DATA_NORMALIZE = "data_normalize"
    REPLAY_MERGE = "replay_merge"
    VIRTUAL_CLOCK = "virtual_clock"
    FEATURE_CALC = "feature_calc"
    STRATEGY_EVAL = "strategy_eval"
    DECISION_ENGINE = "decision_engine"
    RISK_SIZING = "risk_sizing"
    RESERVATION = "reservation"
    GUARDIAN_CHECK = "guardian_check"
    ORDER_SUBMIT = "order_submit"
    BROKER_PROCESS = "broker_process"
    BROKER_TRANSITION = "broker_transition"
    RECONCILIATION = "reconciliation"
    CHECKPOINT_WRITE = "checkpoint_write"
    CHECKPOINT_READ = "checkpoint_read"


# =============================================================================
# Checkpoint Contracts
# =============================================================================


class SimulatorCheckpoint(Contract):
    """Simulator state checkpoint for pause/resume/recovery."""

    schema_version: Literal[1] = 1
    checkpoint_id: Digest
    simulator_id: Identifier
    created_at: UtcTime
    virtual_time: UtcTime
    event_sequence: int
    accounts: tuple[FirmAccountBinding, ...]
    replay_positions: dict[str, int]  # partition_key -> sequence
    feature_cache_state: Digest | None = None
    guardian_ledger_digest: Digest | None = None
    risk_ledger_digest: Digest | None = None
    shiva_broker_state: Digest | None = None
    random_state: bytes = b""  # Legacy checkpoint field
    dataset_versions: dict[str, Digest] = Field(default_factory=dict)
    simulator_state: str | None = None
    registry_digest: Digest | None = None
    replay_catalog: Digest | None = None
    replay_finished: int | None = None
    replay_last_day: date | None = None
    replay_last_receipt: UtcTime | None = None
    config_digest: Digest

    @model_validator(mode="after")
    def validate_checkpoint(self) -> SimulatorCheckpoint:
        if self.event_sequence < 0:
            raise ValueError("Event sequence cannot be negative")
        return self


# =============================================================================
# Reporting Contracts
# =============================================================================


class TradingPerformance(Contract):
    """Trading performance metrics."""

    schema_version: Literal[1] = 1
    net_pnl: ExactDecimal
    gross_pnl: ExactDecimal
    total_slippage: NonnegativeDecimal = Decimal(0)
    win_rate: Annotated[Decimal, Field(ge=0, le=1)]
    profit_factor: Decimal | None = None
    max_drawdown: NonnegativeDecimal
    expectancy: ExactDecimal
    total_trades: Annotated[int, Field(ge=0)]
    winning_trades: Annotated[int, Field(ge=0)]
    losing_trades: Annotated[int, Field(ge=0)]
    avg_win: ExactDecimal
    avg_loss: ExactDecimal
    largest_win: ExactDecimal
    largest_loss: ExactDecimal
    equity_curve_digest: Digest  # Hash of equity curve data


class PropFirmPerformance(Contract):
    """Prop firm specific performance metrics."""

    schema_version: Literal[1] = 1
    challenge_pass_rate: Annotated[Decimal, Field(ge=0, le=1)]
    avg_time_to_pass_days: Decimal | None = None
    failure_reasons: dict[str, int] = Field(default_factory=dict)
    funded_account_survival_rate: Annotated[Decimal, Field(ge=0, le=1)]
    rule_breaches: dict[str, int] = Field(default_factory=dict)
    payout_frequency: Decimal | None = None
    scaling_outcomes: dict[str, int] = Field(default_factory=dict)
    accounts_evaluated: Annotated[int, Field(ge=0)]
    accounts_funded: Annotated[int, Field(ge=0)]
    accounts_terminated: Annotated[int, Field(ge=0)]


class BusinessPerformance(Contract):
    """Business/economic performance metrics."""

    schema_version: Literal[1] = 1
    total_fees_spent: NonnegativeDecimal
    total_payouts_received: NonnegativeDecimal
    net_cash_flow: ExactDecimal
    return_on_fees: Decimal | None = None  # net_cash_flow / total_fees_spent
    cost_recovery_period_days: Decimal | None = None
    challenge_fees: NonnegativeDecimal
    reset_fees: NonnegativeDecimal
    activation_fees: NonnegativeDecimal
    subscription_costs: NonnegativeDecimal
    commissions_paid: NonnegativeDecimal
    swaps_paid: NonnegativeDecimal
    nominal_funded_capital: NonnegativeDecimal
    realized_trading_profits: ExactDecimal
    actual_cash_received: NonnegativeDecimal


class SystemPerformance(Contract):
    """System resource and performance metrics."""

    schema_version: Literal[1] = 1
    replay_throughput_events_per_sec: Decimal
    cpu_usage_pct: Annotated[Decimal, Field(ge=0, le=100)]
    memory_usage_mb: Annotated[int, Field(ge=0)]
    disk_io_mb: Annotated[int, Field(ge=0)]
    execution_latency_p50_us: Annotated[int, Field(ge=0)]
    execution_latency_p95_us: Annotated[int, Field(ge=0)]
    execution_latency_p99_us: Annotated[int, Field(ge=0)]
    account_execution_skew_us: Annotated[int, Field(ge=0)]
    recovery_outcomes: dict[str, int] = Field(default_factory=dict)
    duplicate_processing_avoided: Annotated[int, Field(ge=0)] = 0
    checkpoint_count: Annotated[int, Field(ge=0)] = 0
    fault_injections: Annotated[int, Field(ge=0)] = 0


class SimulatorReport(Contract):
    """Complete machine-readable simulation report."""

    account_drawdown: dict[str, NonnegativeDecimal] = Field(default_factory=dict)
    account_stages: dict[str, AccountLifecycleStage] = Field(default_factory=dict)
    open_positions: dict[str, PositiveDecimal] = Field(default_factory=dict)
    balances: dict[str, ExactDecimal] = Field(default_factory=dict)
    schema_version: Literal[1] = 1
    report_id: Digest
    simulator_id: Identifier
    config_digest: Digest
    generated_at: UtcTime
    simulation_start: UtcTime
    simulation_end: UtcTime
    virtual_duration_seconds: int
    real_duration_seconds: int
    trading: TradingPerformance
    prop_firm: PropFirmPerformance
    business: BusinessPerformance
    system: SystemPerformance
    scenario_results: tuple[ScenarioResult, ...] = ()
    faults_injected: tuple[SimulatorFault, ...] = ()
    warnings: tuple[str, ...] = ()


# =============================================================================
# Scenario Contracts
# =============================================================================


class ScenarioDefinition(Contract):
    """Statistical/system-level scenario definition."""

    schema_version: Literal[1] = 1
    scenario_id: Identifier
    name: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    description: str
    config_overrides: dict[str, Any] = Field(default_factory=dict)
    fault_injections: tuple[SimulatorFault, ...] = ()
    execution_scenario: ExecutionScenario | None = None
    num_runs: Annotated[int, Field(ge=1)] = 1
    random_seeds: tuple[int, ...] = ()
    success_criteria: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    """Result of a single scenario run."""

    scenario_id: Identifier
    run_id: int
    seed: int
    outcome: ScenarioOutcome
    report: SimulatorReport | None = None
    error: str | None = None
    duration_seconds: float = 0.0


# =============================================================================
# Cash Flow Contracts
# =============================================================================


@dataclass(frozen=True, slots=True)
class CashFlowEvent:
    """Single cash flow event for payout accounting."""

    event_id: str
    account_alias: str
    timestamp: datetime
    flow_type: CashFlowType
    amount: Decimal
    currency: Currency
    description: str
    related_trade_id: str | None = None
    related_payout_id: str | None = None


class PayoutEligibility(Contract):
    """Payout eligibility assessment."""

    schema_version: Literal[1] = 1
    account_alias: str
    eligible: bool
    reasons: tuple[str, ...] = ()
    available_profit: ExactDecimal
    equity_buffer: NonnegativeDecimal
    min_profit_met: bool
    min_days_met: bool
    frequency_met: bool
    profit_split_pct: Annotated[Decimal, Field(ge=0, le=100)]
    estimated_payout: NonnegativeDecimal


# =============================================================================
# Helper Functions
# =============================================================================


def config_digest(config: SimulatorConfig) -> Digest:
    """Compute deterministic digest of simulator configuration."""
    return Digest(sha256(canonical_bytes(config)).hexdigest())


def checkpoint_digest(checkpoint: SimulatorCheckpoint) -> Digest:
    """Compute deterministic digest of checkpoint (excluding checkpoint_id itself to avoid circularity)."""
    data = checkpoint.model_dump(mode="json")
    data.pop("checkpoint_id", None)
    # Older checkpoints predate the cross-batch receipt predecessor.
    for optional in ("replay_catalog", "replay_finished", "replay_last_day", "replay_last_receipt"):
        if data[optional] is None:
            del data[optional]
    return Digest(
        sha256(
            json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
        ).hexdigest()
    )


def report_digest(report: SimulatorReport) -> Digest:
    """Compute deterministic digest of report."""
    return Digest(sha256(canonical_bytes(report)).hexdigest())
