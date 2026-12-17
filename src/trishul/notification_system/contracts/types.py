"""Scalar wire rules and enums for Notification System contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import (
    Field,
    field_validator,
)

from trishul.contracts.types import (
    Contract,
    Identifier,
    UtcTime,
)

# Local definitions to avoid circular imports
PersistResult = Literal[
    "stored", "updated", "duplicate", "conflict", "not_found", "backpressure", "not_attempted"
]
CommitResult = Literal["committed", "replayed", "conflict", "denied", "unknown"]


# =============================================================================
# Notification Enums (using StrEnum for Python 3.11+)
# =============================================================================


class NotificationPriority(StrEnum):
    """Notification priority levels.

    P0 — Critical (bypass digest, noncritical suppression)
    P1 — High
    P2 — Warning
    P3 — Informational
    P4 — Reports (digestible, batched)
    """

    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class NotificationCategory(StrEnum):
    """Notification categories organized by domain."""

    # Risk and account safety
    DRAWDOWN_APPROACHING = "drawdown_approaching"
    DRAWDOWN_BREACH = "drawdown_breach"
    DAILY_LOSS_BREACH = "daily_loss_breach"
    EXPOSURE_LIMIT_BREACH = "exposure_limit_breach"
    MARGIN_WARNING = "margin_warning"
    RISK_AUTHORIZATION_REJECTION = "risk_authorization_rejection"
    ACCOUNT_HOLD = "account_hold"
    GUARDIAN_VETO = "guardian_veto"
    KILL_SWITCH_ACTIVATION = "kill_switch_activation"
    RECONCILIATION_MISMATCH = "reconciliation_mismatch"
    ACCOUNT_STATE_DISCREPANCY = "account_state_discrepancy"

    # Execution
    EXECUTION_RECONCILED = "execution_reconciled"
    ORDER_REJECTION = "order_rejection"
    EXECUTION_TIMEOUT = "execution_timeout"
    EXECUTION_FAILURE = "execution_failure"
    PARTIAL_FILL_ANOMALY = "partial_fill_anomaly"
    EXCESSIVE_SLIPPAGE = "excessive_slippage"
    BROKER_DISCONNECTION = "broker_disconnection"
    UNEXPECTED_EXECUTION_STATE = "unexpected_execution_state"

    # Research and validation
    RESEARCH_JOB_STARTED = "research_job_started"
    RESEARCH_JOB_COMPLETED = "research_job_completed"
    RESEARCH_JOB_FAILED = "research_job_failed"
    STRATEGY_CANDIDATE_DISCOVERED = "strategy_candidate_discovered"
    VALIDATION_PASSED = "validation_passed"
    VALIDATION_FAILED = "validation_failed"
    WALK_FORWARD_RESULTS = "walk_forward_results"
    MONTE_CARLO_RESULTS = "monte_carlo_results"
    NIGHT_BACKTESTER_COMPLETION = "night_backtester_completion"
    MORNING_RESEARCH_REPORT = "morning_research_report"

    # Data and infrastructure
    STALE_MARKET_DATA = "stale_market_data"
    MISSING_HISTORICAL_DATA = "missing_historical_data"
    DATA_CORRUPTION = "data_corruption"
    DATA_INGESTION_FAILURE = "data_ingestion_failure"
    DATABASE_FAILURE = "database_failure"
    SERVICE_HEALTH_DEGRADATION = "service_health_degradation"
    UNEXPECTED_PROCESS_TERMINATION = "unexpected_process_termination"
    RESOURCE_EXHAUSTION = "resource_exhaustion"
    SECURITY_FAILURE = "security_failure"
    CONFIGURATION_FAILURE = "configuration_failure"

    # Strategy lifecycle
    CANDIDATE_REGISTRATION = "candidate_registration"
    STRATEGY_APPROVAL = "strategy_approval"
    STRATEGY_SUSPENSION = "strategy_suspension"
    STRATEGY_RETIREMENT = "strategy_retirement"
    STRATEGY_PERFORMANCE_DEGRADATION = "strategy_performance_degradation"


class NotificationStatus(StrEnum):
    """Notification delivery status lifecycle."""

    PENDING = "pending"
    QUEUED = "queued"
    DISPATCHING = "dispatching"
    DELIVERED = "delivered"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"
    EXPIRED = "expired"
    DEDUPLICATED = "deduplicated"
    SUPPRESSED = "suppressed"


class DeliveryProvider(StrEnum):
    """Delivery provider types. External providers disabled by default."""

    IN_MEMORY = "in_memory"
    LOCAL_DURABLE = "local_durable"
    TELEGRAM = "telegram"
    EMAIL = "email"
    DISCORD = "discord"
    DESKTOP = "desktop"
    CONTROL_PLANE = "control_plane"
    WEBHOOK = "webhook"
    FAILURE_INJECTION = "failure_injection"


# Type aliases for use in field annotations
PriorityLiteral = Literal["P0", "P1", "P2", "P3", "P4"]
CategoryLiteral = Literal[
    "drawdown_approaching",
    "drawdown_breach",
    "daily_loss_breach",
    "exposure_limit_breach",
    "margin_warning",
    "risk_authorization_rejection",
    "account_hold",
    "guardian_veto",
    "kill_switch_activation",
    "reconciliation_mismatch",
    "account_state_discrepancy",
    "order_rejection",
    "execution_timeout",
    "execution_failure",
    "partial_fill_anomaly",
    "excessive_slippage",
    "broker_disconnection",
    "unexpected_execution_state",
    "research_job_started",
    "research_job_completed",
    "research_job_failed",
    "strategy_candidate_discovered",
    "validation_passed",
    "validation_failed",
    "walk_forward_results",
    "monte_carlo_results",
    "night_backtester_completion",
    "morning_research_report",
    "stale_market_data",
    "missing_historical_data",
    "data_corruption",
    "data_ingestion_failure",
    "database_failure",
    "service_health_degradation",
    "unexpected_process_termination",
    "resource_exhaustion",
    "security_failure",
    "configuration_failure",
    "candidate_registration",
    "strategy_approval",
    "strategy_suspension",
    "strategy_retirement",
    "strategy_performance_degradation",
]
StatusLiteral = Literal[
    "pending",
    "queued",
    "dispatching",
    "delivered",
    "failed",
    "dead_letter",
    "expired",
    "deduplicated",
    "suppressed",
]
ProviderLiteral = Literal[
    "in_memory",
    "local_durable",
    "telegram",
    "email",
    "discord",
    "desktop",
    "control_plane",
    "webhook",
    "failure_injection",
]


# =============================================================================
# Policy Types
# =============================================================================


class RoutingPolicy(Contract):
    """Account-aware routing configuration."""

    policy_id: Identifier
    account_id: Identifier | None = None  # None = global/default
    firm_id: Identifier | None = None
    enabled_providers: list[DeliveryProvider] = Field(
        default_factory=lambda: [DeliveryProvider.IN_MEMORY]
    )
    priority_threshold: PriorityLiteral = "P3"
    categories: list[CategoryLiteral] | None = None  # None = all
    recipients: list[Identifier] = Field(default_factory=list)
    rate_limit_per_minute: int | None = None
    deduplication_window_seconds: int = 300
    escalation_rules: list[Identifier] = Field(default_factory=list)

    @field_validator("enabled_providers", mode="before")
    @classmethod
    def validate_providers(cls, value: list[str | DeliveryProvider]) -> list[DeliveryProvider]:
        allowed = {p.value for p in DeliveryProvider}
        for v in value:
            if isinstance(v, str) and v not in allowed:
                raise ValueError(f"Unknown delivery provider: {v}")
        return [DeliveryProvider(v) if isinstance(v, str) else v for v in value]


class ExpirationPolicy(Contract):
    """Notification expiration and TTL configuration."""

    schema_version: Literal[1] = 1
    ttl_seconds: int = 86400  # 24 hours default
    max_retries: int = 3
    expires_at: UtcTime | None = None

    @field_validator("ttl_seconds")
    @classmethod
    def validate_ttl(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("TTL must be positive")
        if value > 604800:  # 7 days max
            raise ValueError("TTL cannot exceed 7 days")
        return value


class RetryPolicy(Contract):
    """Retry configuration with exponential backoff and jitter."""

    schema_version: Literal[1] = 1
    max_attempts: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 300.0
    exponential_base: float = 2.0
    jitter_factor: float = 0.1

    @field_validator("max_attempts")
    @classmethod
    def validate_attempts(cls, value: int) -> int:
        if value < 1:
            raise ValueError("At least one attempt required")
        if value > 10:
            raise ValueError("Max attempts cannot exceed 10")
        return value

    @field_validator("jitter_factor")
    @classmethod
    def validate_jitter(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("Jitter factor must be between 0 and 1")
        return value

    def compute_delay(self, attempt: int) -> float:
        """Compute delay for given attempt number (0-indexed)."""
        import random

        delay = min(
            self.base_delay_seconds * (self.exponential_base**attempt), self.max_delay_seconds
        )
        jitter = delay * self.jitter_factor * random.uniform(-1, 1)
        return max(0, delay + jitter)


class DeduplicationKey(Contract):
    """Structured deduplication key for notification identity."""

    schema_version: Literal[1] = 1
    source_module: Identifier
    event_category: NotificationCategory
    account_id: Identifier | None = None
    firm_id: Identifier | None = None
    strategy_id: Identifier | None = None
    instrument_id: Identifier | None = None
    custom_key: str | None = None

    def to_string(self) -> str:
        """Generate canonical string representation for deduplication."""
        parts = [
            self.source_module,
            self.event_category,
            self.account_id or "global",
            self.firm_id or "global",
            self.strategy_id or "none",
            self.instrument_id or "none",
            self.custom_key or "none",
        ]
        return "|".join(parts)


# =============================================================================
# Delivery Tracking
# =============================================================================


class DeliveryAttempt(Contract):
    """Record of a single delivery attempt."""

    schema_version: Literal[1] = 1
    attempt_id: Identifier
    notification_id: Identifier
    provider: DeliveryProvider
    recipient: Identifier
    attempted_at: UtcTime
    completed_at: UtcTime | None = None
    status: Literal["pending", "success", "failed", "timeout"] = "pending"
    error_message: str | None = None
    response_data: dict[str, Any] | None = None
    latency_ms: int | None = None
    retryable: bool = True
