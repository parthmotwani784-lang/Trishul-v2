"""Notification routing service - resolves delivery routes from policies."""

from datetime import datetime

from trishul.contracts.types import Identifier, UtcTime

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import (
    AccountRoutingPolicy,
    EscalationRule,
    FirmRoutingPolicy,
    RecipientConfig,
    RoutingResolution,
)
from ..contracts.types import (
    DeliveryProvider,
    NotificationCategory,
    NotificationPriority,
)
from ..ports.routing import NotificationRoutingPort

# Priority order for comparison (lower = more urgent)
PRIORITY_ORDER = {
    "P0": 0,
    "P1": 1,
    "P2": 2,
    "P3": 3,
    "P4": 4,
}

# Reverse mapping for key to enum
_KEY_TO_PRIORITY = {v: k for k, v in PRIORITY_ORDER.items()}


def _priority_key(p: NotificationPriority | str) -> int:
    """Get priority order key for enum or string."""
    key = p.value if isinstance(p, NotificationPriority) else p
    return PRIORITY_ORDER[key]


def _more_urgent(
    p1: NotificationPriority | str, p2: NotificationPriority | str
) -> NotificationPriority:
    """Return the more urgent (lower key) priority as NotificationPriority enum."""
    k1 = _priority_key(p1)
    k2 = _priority_key(p2)
    more_urgent_key = min(k1, k2)
    return NotificationPriority(_KEY_TO_PRIORITY[more_urgent_key])


class NotificationRoutingService(NotificationRoutingPort):
    """Service for resolving notification routing from policies."""

    def __init__(self) -> None:
        """Initialize the routing service."""
        self._account_policies: dict[Identifier, AccountRoutingPolicy] = {}
        self._firm_policies: dict[Identifier, FirmRoutingPolicy] = {}
        self._recipients: dict[Identifier, RecipientConfig] = {}
        self._escalation_rules: dict[Identifier, EscalationRule] = {}
        self._rate_limit_windows: dict[str, list[datetime]] = {}

    # Policy management
    async def get_account_policy(
        self,
        account_id: Identifier,
    ) -> AccountRoutingPolicy | None:
        return self._account_policies.get(account_id)

    async def get_firm_policy(
        self,
        firm_id: Identifier,
    ) -> FirmRoutingPolicy | None:
        return self._firm_policies.get(firm_id)

    async def set_account_policy(self, policy: AccountRoutingPolicy) -> None:
        self._account_policies[policy.account_id] = policy

    async def set_firm_policy(self, policy: FirmRoutingPolicy) -> None:
        self._firm_policies[policy.firm_id] = policy

    # Recipient management
    async def get_recipient(self, recipient_id: Identifier) -> RecipientConfig | None:
        return self._recipients.get(recipient_id)

    async def get_recipients_for_account(
        self,
        account_id: Identifier,
        *,
        provider: str | None = None,
        category: str | None = None,
        min_priority: str | None = None,
    ) -> list[RecipientConfig]:
        results = []
        for recipient in self._recipients.values():
            if recipient.account_id != account_id and recipient.account_id is not None:
                continue
            if not recipient.enabled:
                continue
            if provider and recipient.provider.value != provider:
                continue
            if category and recipient.category_filter:
                if NotificationCategory(category) not in recipient.category_filter:
                    continue
            if min_priority and recipient.priority_filter:
                if PRIORITY_ORDER[min_priority] > PRIORITY_ORDER[recipient.priority_filter.value]:
                    continue
            results.append(recipient)
        return results

    async def get_global_recipients(
        self,
        *,
        provider: str | None = None,
        category: str | None = None,
        min_priority: str | None = None,
    ) -> list[RecipientConfig]:
        results = []
        for recipient in self._recipients.values():
            if recipient.account_id is not None:
                continue
            if not recipient.enabled:
                continue
            if provider and recipient.provider.value != provider:
                continue
            if category and recipient.category_filter:
                if NotificationCategory(category) not in recipient.category_filter:
                    continue
            if min_priority and recipient.priority_filter:
                if PRIORITY_ORDER[min_priority] > PRIORITY_ORDER[recipient.priority_filter.value]:
                    continue
            results.append(recipient)
        return results

    async def set_recipient(self, recipient: RecipientConfig) -> None:
        self._recipients[recipient.recipient_id] = recipient

    # Escalation rules
    async def get_escalation_rule(self, rule_id: Identifier) -> EscalationRule | None:
        return self._escalation_rules.get(rule_id)

    async def get_escalation_rules(
        self,
        rule_ids: list[Identifier],
    ) -> list[EscalationRule]:
        return [self._escalation_rules[rid] for rid in rule_ids if rid in self._escalation_rules]

    async def set_escalation_rule(self, rule: EscalationRule) -> None:
        self._escalation_rules[rule.rule_id] = rule

    # Resolution
    async def resolve_routing(
        self,
        envelope: NotificationEnvelope,
        *,
        now: UtcTime,
    ) -> RoutingResolution:
        """Resolve complete routing for a notification."""
        payload = envelope.payload
        notification_id = envelope.notification_id

        # Start with global defaults
        providers: list[DeliveryProvider] = [DeliveryProvider.IN_MEMORY]
        recipients: list[Identifier] = []
        escalation_rules: list[Identifier] = []
        matched_policies: list[Identifier] = []
        priority = payload.priority

        # Check account policy
        account_policy = None
        if payload.account_id:
            account_policy = await self.get_account_policy(payload.account_id)
            if account_policy and account_policy.enabled:
                matched_policies.append(account_policy.policy_id)
                providers = account_policy.default_providers
                priority = _more_urgent(priority, account_policy.default_priority_threshold)
                recipients.extend(account_policy.recipients)
                escalation_rules.extend(account_policy.escalation_rules)

                # Check category override
                cat_override = account_policy.category_overrides.get(payload.event_category)
                if cat_override:
                    providers = cat_override.enabled_providers
                    priority = _more_urgent(priority, cat_override.priority_threshold)
                    if cat_override.recipients:
                        recipients = cat_override.recipients

        # Check firm policy
        firm_policy = None
        if payload.firm_id:
            firm_policy = await self.get_firm_policy(payload.firm_id)
            if firm_policy and firm_policy.enabled:
                matched_policies.append(firm_policy.policy_id)
                # Firm policy supplements account policy
                if not account_policy:
                    providers = firm_policy.default_providers
                    priority = _more_urgent(priority, firm_policy.default_priority_threshold)
                recipients.extend(firm_policy.cross_account_recipients)
                escalation_rules.extend(firm_policy.escalation_rules)

        # Add global recipients
        global_recipients = await self.get_global_recipients(
            provider=None,
            category=payload.event_category.value,
            min_priority=priority.value,
        )
        recipients.extend([r.recipient_id for r in global_recipients])

        # Add account-specific recipients
        if payload.account_id:
            account_recipients = await self.get_recipients_for_account(
                payload.account_id,
                provider=None,
                category=payload.event_category.value,
                min_priority=priority.value,
            )
            recipients.extend([r.recipient_id for r in account_recipients])

        # Deduplicate recipients
        recipients = list(dict.fromkeys(recipients))

        # Build rate limit key
        rate_limit_key = None
        if payload.account_id:
            rate_limit_key = f"account:{payload.account_id}"
        elif payload.firm_id:
            rate_limit_key = f"firm:{payload.firm_id}"
        else:
            rate_limit_key = "global"

        # Build deduplication key
        dedup_key = None
        if payload.deduplication_key:
            dedup_key = payload.deduplication_key.to_string()

        # Check suppression
        suppressed, suppression_reason = await self.check_suppression(envelope, now=now)

        return RoutingResolution(
            notification_id=notification_id,
            matched_policies=matched_policies,
            resolved_providers=providers,
            resolved_recipients=recipients,
            priority=priority,
            escalation_rules=escalation_rules,
            rate_limit_key=rate_limit_key,
            deduplication_key=dedup_key,
            suppressed=suppressed,
            suppression_reason=suppression_reason,
        )

    async def check_suppression(
        self,
        envelope: NotificationEnvelope,
        *,
        now: UtcTime,
    ) -> tuple[bool, str | None]:
        """Check if notification should be suppressed.

        P0 (critical) notifications bypass suppression entirely.
        """
        payload = envelope.payload

        # P0 bypasses suppression
        if payload.priority == NotificationPriority.P0:
            return False, None

        # Check account quiet hours
        if payload.account_id:
            account_policy = await self.get_account_policy(payload.account_id)
            if account_policy and account_policy.enabled:
                if account_policy.quiet_hours_start is not None:
                    hour = now.hour
                    start: int = account_policy.quiet_hours_start
                    end: int = account_policy.quiet_hours_end or 0
                    in_quiet = False
                    if start <= end:
                        in_quiet = start <= hour < end
                    else:  # Overnight quiet hours
                        in_quiet = hour >= start or hour < end

                    if in_quiet:
                        # Check priority override
                        override_priority = account_policy.quiet_hours_priority_override
                        if (
                            PRIORITY_ORDER[payload.priority.value]
                            > PRIORITY_ORDER[override_priority.value]
                        ):
                            return True, "quiet_hours"

        return False, None

    async def check_rate_limit(
        self,
        envelope: NotificationEnvelope,
        *,
        now: UtcTime,
    ) -> tuple[bool, str | None]:
        """Check if notification exceeds rate limits.

        P0 (critical) notifications bypass rate limiting entirely.
        """
        payload = envelope.payload

        # P0 bypasses rate limiting
        if payload.priority == NotificationPriority.P0:
            return False, None

        limit_key = None

        # Determine rate limit from policies
        max_per_minute = None
        if payload.account_id:
            account_policy = await self.get_account_policy(payload.account_id)
            if account_policy:
                max_per_minute = account_policy.max_notifications_per_minute
                limit_key = f"account:{payload.account_id}:minute"
        elif payload.firm_id:
            firm_policy = await self.get_firm_policy(payload.firm_id)
            if firm_policy:
                max_per_minute = firm_policy.firm_max_per_minute
                limit_key = f"firm:{payload.firm_id}:minute"

        if max_per_minute is None:
            return False, None

        # Check sliding window
        window_key = f"{limit_key}:{now.minute}"
        if window_key not in self._rate_limit_windows:
            self._rate_limit_windows[window_key] = []

        # Clean old entries
        cutoff = now.timestamp() - 60
        self._rate_limit_windows[window_key] = [
            ts for ts in self._rate_limit_windows[window_key] if ts.timestamp() > cutoff
        ]

        if len(self._rate_limit_windows[window_key]) >= max_per_minute:
            return True, limit_key

        self._rate_limit_windows[window_key].append(now)
        return False, limit_key
