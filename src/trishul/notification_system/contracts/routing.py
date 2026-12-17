"""Routing, recipient, and escalation contracts."""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import Field, model_validator

from trishul.contracts.types import (
    Contract,
    Identifier,
)

from .types import (
    DeliveryProvider,
    NotificationCategory,
    NotificationPriority,
    RoutingPolicy,
)

# =============================================================================
# Recipient Configuration
# =============================================================================


class RecipientConfig(Contract):
    """Recipient configuration for a specific delivery provider."""

    recipient_id: Identifier
    provider: DeliveryProvider
    address: str  # Provider-specific address (chat_id, email, webhook_url, etc.)
    account_id: Identifier | None = None  # None = global recipient
    firm_id: Identifier | None = None
    enabled: bool = True
    priority_filter: NotificationPriority | None = None  # Minimum priority
    category_filter: list[NotificationCategory] | None = None  # Allowed categories
    metadata: dict[str, str] = Field(default_factory=dict)  # Provider-specific config

    @model_validator(mode="after")
    def validate_address(self) -> Self:
        if not self.address.strip():
            raise ValueError("Recipient address cannot be empty")
        if self.provider in {"telegram", "discord", "email", "webhook"}:
            # These need specific address formats
            pass  # Validation left to provider adapters
        return self


# =============================================================================
# Account and Firm Routing Policies
# =============================================================================


class AccountRoutingPolicy(Contract):
    """Per-account notification routing policy."""

    policy_id: Identifier
    account_id: Identifier
    firm_id: Identifier | None = None
    enabled: bool = True

    # Default routing for this account
    default_providers: list[DeliveryProvider] = Field(
        default_factory=lambda: [DeliveryProvider.IN_MEMORY]
    )
    default_priority_threshold: NotificationPriority = NotificationPriority.P3

    # Per-category overrides
    category_overrides: dict[NotificationCategory, RoutingPolicy] = Field(default_factory=dict)

    # Recipients specific to this account
    recipients: list[Identifier] = Field(default_factory=list)

    # Rate limiting
    max_notifications_per_minute: int | None = None
    max_notifications_per_hour: int | None = None

    # Escalation
    escalation_rules: list[Identifier] = Field(default_factory=list)

    # Quiet hours (UTC)
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_priority_override: NotificationPriority = (
        NotificationPriority.P1
    )  # P0+P1 bypass quiet hours

    @model_validator(mode="after")
    def validate_quiet_hours(self) -> Self:
        if (self.quiet_hours_start is None) != (self.quiet_hours_end is None):
            raise ValueError("Both quiet_hours_start and quiet_hours_end must be set together")
        return self


class FirmRoutingPolicy(Contract):
    """Firm-level notification routing policy (applies to all accounts in firm)."""

    policy_id: Identifier
    firm_id: Identifier
    enabled: bool = True

    # Firm-wide defaults
    default_providers: list[DeliveryProvider] = Field(
        default_factory=lambda: [DeliveryProvider.IN_MEMORY]
    )
    default_priority_threshold: NotificationPriority = NotificationPriority.P3

    # Account group policies
    account_groups: dict[str, list[Identifier]] = Field(
        default_factory=dict
    )  # group_name -> account_ids

    # Cross-account report recipients
    cross_account_recipients: list[Identifier] = Field(default_factory=list)
    cross_account_categories: list[NotificationCategory] = Field(default_factory=list)

    # Global rate limits
    firm_max_per_minute: int | None = None
    firm_max_per_hour: int | None = None

    # Escalation
    escalation_rules: list[Identifier] = Field(default_factory=list)


# =============================================================================
# Escalation Rules
# =============================================================================


class EscalationRule(Contract):
    """Escalation rule for undelivered or high-priority notifications."""

    schema_version: Literal[1] = 1
    rule_id: Identifier
    name: str
    trigger: Literal[
        "delivery_failed",
        "delivery_timeout",
        "priority_threshold",
        "retry_exhausted",
        "provider_unavailable",
    ]
    condition: dict[str, Any] = Field(
        default_factory=dict
    )  # e.g., {"priority": ["P0", "P1"], "attempts": 3}

    # Escalation action
    escalate_to_providers: list[DeliveryProvider] = Field(default_factory=list)
    escalate_to_recipients: list[Identifier] = Field(default_factory=list)
    escalate_priority: NotificationPriority | None = None  # Upgrade priority
    delay_seconds: int = 0  # Delay before escalation

    # Limits
    max_escalations: int = 3
    cooldown_seconds: int = 3600  # Minimum time between escalations for same notification

    enabled: bool = True


# =============================================================================
# Routing Resolution Result
# =============================================================================


class RoutingResolution(Contract):
    """Resolved routing for a notification."""

    schema_version: Literal[1] = 1
    notification_id: Identifier
    matched_policies: list[Identifier] = Field(default_factory=list)
    resolved_providers: list[DeliveryProvider]
    resolved_recipients: list[Identifier]
    priority: NotificationPriority
    escalation_rules: list[Identifier] = Field(default_factory=list)
    rate_limit_key: str | None = None
    deduplication_key: str | None = None
    suppressed: bool = False
    suppression_reason: str | None = None
