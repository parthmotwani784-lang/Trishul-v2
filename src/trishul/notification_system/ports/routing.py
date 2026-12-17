"""Notification routing port - interface for resolving notification routes."""

from typing import Protocol

from trishul.contracts.types import Identifier, UtcTime

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import (
    AccountRoutingPolicy,
    EscalationRule,
    FirmRoutingPolicy,
    RecipientConfig,
    RoutingResolution,
)


class NotificationRoutingPort(Protocol):
    """Port for resolving notification routing policies.

    Implementations evaluate account/firm policies, recipient configs,
    and escalation rules to determine delivery targets.
    """

    # Policy management
    async def get_account_policy(
        self,
        account_id: Identifier,
    ) -> AccountRoutingPolicy | None:
        """Get routing policy for a specific account.

        Args:
            account_id: Account identifier

        Returns:
            AccountRoutingPolicy if configured, None for defaults
        """
        ...

    async def get_firm_policy(
        self,
        firm_id: Identifier,
    ) -> FirmRoutingPolicy | None:
        """Get routing policy for a firm.

        Args:
            firm_id: Firm identifier

        Returns:
            FirmRoutingPolicy if configured, None for defaults
        """
        ...

    async def set_account_policy(self, policy: AccountRoutingPolicy) -> None:
        """Set or update an account routing policy.

        Args:
            policy: The policy to store
        """
        ...

    async def set_firm_policy(self, policy: FirmRoutingPolicy) -> None:
        """Set or update a firm routing policy.

        Args:
            policy: The policy to store
        """
        ...

    # Recipient management
    async def get_recipient(self, recipient_id: Identifier) -> RecipientConfig | None:
        """Get recipient configuration by ID.

        Args:
            recipient_id: Recipient identifier

        Returns:
            RecipientConfig if found
        """
        ...

    async def get_recipients_for_account(
        self,
        account_id: Identifier,
        *,
        provider: str | None = None,
        category: str | None = None,
        min_priority: str | None = None,
    ) -> list[RecipientConfig]:
        """Get all recipients configured for an account.

        Args:
            account_id: Account identifier
            provider: Optional provider filter
            category: Optional category filter
            min_priority: Optional minimum priority filter

        Returns:
            List of matching recipient configs
        """
        ...

    async def get_global_recipients(
        self,
        *,
        provider: str | None = None,
        category: str | None = None,
        min_priority: str | None = None,
    ) -> list[RecipientConfig]:
        """Get global (non-account-specific) recipients.

        Args:
            provider: Optional provider filter
            category: Optional category filter
            min_priority: Optional minimum priority filter

        Returns:
            List of matching recipient configs
        """
        ...

    async def set_recipient(self, recipient: RecipientConfig) -> None:
        """Set or update a recipient configuration.

        Args:
            recipient: The recipient config to store
        """
        ...

    # Escalation rules
    async def get_escalation_rule(self, rule_id: Identifier) -> EscalationRule | None:
        """Get escalation rule by ID.

        Args:
            rule_id: Rule identifier

        Returns:
            EscalationRule if found
        """
        ...

    async def get_escalation_rules(
        self,
        rule_ids: list[Identifier],
    ) -> list[EscalationRule]:
        """Get multiple escalation rules.

        Args:
            rule_ids: List of rule identifiers

        Returns:
            List of matching escalation rules
        """
        ...

    async def set_escalation_rule(self, rule: EscalationRule) -> None:
        """Set or update an escalation rule.

        Args:
            rule: The rule to store
        """
        ...

    # Resolution
    async def resolve_routing(
        self,
        envelope: NotificationEnvelope,
        *,
        now: UtcTime,
    ) -> RoutingResolution:
        """Resolve complete routing for a notification.

        Args:
            envelope: The notification envelope
            now: Current time for policy evaluation (quiet hours, etc.)

        Returns:
            RoutingResolution with providers, recipients, and metadata
        """
        ...

    async def check_suppression(
        self,
        envelope: NotificationEnvelope,
        *,
        now: UtcTime,
    ) -> tuple[bool, str | None]:
        """Check if a notification should be suppressed.

        Args:
            envelope: The notification envelope
            now: Current time for policy evaluation

        Returns:
            Tuple of (suppressed, reason)
        """
        ...

    async def check_rate_limit(
        self,
        envelope: NotificationEnvelope,
        *,
        now: UtcTime,
    ) -> tuple[bool, str | None]:
        """Check if a notification exceeds rate limits.

        Args:
            envelope: The notification envelope
            now: Current time for window evaluation

        Returns:
            Tuple of (rate_limited, limit_key)
        """
        ...
