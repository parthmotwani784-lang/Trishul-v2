"""Test fixtures for Notification System."""

from datetime import UTC, datetime
from decimal import Decimal

from trishul.contracts.types import Identifier, UtcTime
from trishul.notification_system.contracts import (
    NotificationEvent,
    NotificationEnvelope,
    NotificationPayload,
    NotificationPriority,
    NotificationCategory,
    NotificationStatus,
    DeliveryProvider,
    RoutingPolicy,
    ExpirationPolicy,
    RetryPolicy,
    DeduplicationKey,
    AccountRoutingPolicy,
    FirmRoutingPolicy,
    RecipientConfig,
    EscalationRule,
    ReportTemplate,
    ReportSchedule,
    ReportSection,
)
from trishul.contracts.identity import AccountIdentity, SessionIdentity, StrategyIdentity


FIXTURE_UTC = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
FIXTURE_ACCOUNT_ID = "fixture-account"
FIXTURE_FIRM_ID = "fixture-firm"
FIXTURE_STRATEGY_ID = "fixture-strategy"
FIXTURE_INSTRUMENT_ID = "fixture-gold"


def make_account_identity() -> AccountIdentity:
    return AccountIdentity(
        environment="offline",
        broker_id="fixture-broker",
        server_id="fixture-server",
        account_id=FIXTURE_ACCOUNT_ID,
    )


def make_session_identity() -> SessionIdentity:
    return SessionIdentity(
        account=make_account_identity(),
        session_id="fixture-session",
        fencing_token=3,
    )


def make_strategy_identity() -> StrategyIdentity:
    return StrategyIdentity(
        strategy_id=FIXTURE_STRATEGY_ID,
        revision="fixture-revision",
        artifact_digest="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    )


def make_notification_event(
    *,
    category: NotificationCategory = "drawdown_breach",
    priority: NotificationPriority = "P0",
    account_id: Identifier | None = FIXTURE_ACCOUNT_ID,
    **kwargs,
) -> NotificationEvent:
    return NotificationEvent(
        source_module="risk-authority",
        event_category=category,
        priority=priority,
        title=f"Test {category}",
        message=f"Test message for {category}",
        account_id=account_id,
        firm_id=FIXTURE_FIRM_ID,
        strategy_id=FIXTURE_STRATEGY_ID,
        instrument_id=FIXTURE_INSTRUMENT_ID,
        event_timestamp=FIXTURE_UTC,
        **kwargs,
    )


def make_notification_payload(
    *,
    notification_id: Identifier = "fixture-notification",
    category: NotificationCategory = "drawdown_breach",
    priority: NotificationPriority = "P0",
    account_id: Identifier | None = FIXTURE_ACCOUNT_ID,
    **kwargs,
) -> NotificationPayload:
    return NotificationPayload(
        notification_id=notification_id,
        source_event_id="fixture-source-event",
        correlation_id="fixture-correlation",
        causation_id=None,
        source_module="risk-authority",
        event_category=category,
        priority=priority,
        routing_policy_id=None,
        account_id=account_id,
        firm_id=FIXTURE_FIRM_ID,
        strategy_id=FIXTURE_STRATEGY_ID,
        instrument_id=FIXTURE_INSTRUMENT_ID,
        event_timestamp=FIXTURE_UTC,
        created_at=FIXTURE_UTC,
        title=f"Test {category}",
        message=f"Test message for {category}",
        structured_payload={},
        deduplication_key=DeduplicationKey(
            source_module="risk-authority",
            event_category=category,
            account_id=account_id,
            firm_id=FIXTURE_FIRM_ID,
            strategy_id=FIXTURE_STRATEGY_ID,
            instrument_id=FIXTURE_INSTRUMENT_ID,
        ),
        expiration_policy=ExpirationPolicy(),
        retry_policy=RetryPolicy(),
        **kwargs,
    )


def make_notification_envelope(
    *,
    notification_id: Identifier = "fixture-notification",
    producer_id: Identifier = "fixture-producer",
    payload: NotificationPayload | None = None,
    **kwargs,
) -> NotificationEnvelope:
    if payload is None:
        payload = make_notification_payload(notification_id=notification_id)

    return NotificationEnvelope(
        environment="offline",
        producer_id=producer_id,
        notification_id=notification_id,
        correlation_id=payload.correlation_id,
        causation_id=payload.causation_id,
        event_at=payload.event_timestamp,
        received_at=FIXTURE_UTC,
        processing_duration_ns=1000,
        payload=payload,
        **kwargs,
    )


def make_account_routing_policy(
    *,
    account_id: Identifier = FIXTURE_ACCOUNT_ID,
    **kwargs,
) -> AccountRoutingPolicy:
    return AccountRoutingPolicy(
        policy_id=f"policy-{account_id}",
        account_id=account_id,
        firm_id=FIXTURE_FIRM_ID,
        enabled=True,
        default_providers=[DeliveryProvider("in_memory")],
        default_priority_threshold=NotificationPriority("P3"),
        **kwargs,
    )


def make_firm_routing_policy(
    *,
    firm_id: Identifier = FIXTURE_FIRM_ID,
    **kwargs,
) -> FirmRoutingPolicy:
    return FirmRoutingPolicy(
        policy_id=f"firm-policy-{firm_id}",
        firm_id=firm_id,
        enabled=True,
        default_providers=[DeliveryProvider("in_memory")],
        default_priority_threshold=NotificationPriority("P3"),
        **kwargs,
    )


def make_recipient_config(
    *,
    recipient_id: Identifier = "fixture-recipient",
    provider: DeliveryProvider = "in_memory",
    account_id: Identifier | None = FIXTURE_ACCOUNT_ID,
    **kwargs,
) -> RecipientConfig:
    return RecipientConfig(
        recipient_id=recipient_id,
        provider=provider,
        address="test-address",
        account_id=account_id,
        firm_id=FIXTURE_FIRM_ID,
        enabled=True,
        **kwargs,
    )


def make_escalation_rule(
    *,
    rule_id: Identifier = "fixture-escalation",
    **kwargs,
) -> EscalationRule:
    return EscalationRule(
        rule_id=rule_id,
        name="Test Escalation",
        trigger="delivery_failed",
        condition={"priority": ["P0", "P1"], "attempts": 3},
        escalate_to_providers=[DeliveryProvider("control_plane")],
        escalate_to_recipients=["admin"],
        delay_seconds=60,
        **kwargs,
    )


def make_report_template(
    *,
    template_id: Identifier = "fixture-template",
    **kwargs,
) -> ReportTemplate:
    return ReportTemplate(
        template_id=template_id,
        name="Test Report",
        description="Test report template",
        category="morning_research_report",
        sections=[
            ReportSection(
                section_id="summary",
                title="Summary",
                content_template="Total: {{ count }}",
                order=0,
            ),
        ],
        **kwargs,
    )


def make_report_schedule(
    *,
    schedule_id: Identifier = "fixture-schedule",
    template_id: Identifier = "fixture-template",
    **kwargs,
) -> ReportSchedule:
    return ReportSchedule(
        schedule_id=schedule_id,
        template_id=template_id,
        name="Daily Morning Report",
        cron_expression="0 6 * * *",
        timezone="UTC",
        **kwargs,
    )