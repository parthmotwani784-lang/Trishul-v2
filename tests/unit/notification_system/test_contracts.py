"""Unit tests for Notification System contracts."""

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from trishul.contracts.types import Identifier, UtcTime
from trishul.notification_system.contracts import (
    NotificationPriority,
    NotificationCategory,
    NotificationStatus,
    DeliveryProvider,
    RoutingPolicy,
    ExpirationPolicy,
    RetryPolicy,
    DeduplicationKey,
    NotificationEvent,
    NotificationEnvelope,
    NotificationPayload,
    DeliveryAttempt,
    NotificationOutbox,
    AccountRoutingPolicy,
    FirmRoutingPolicy,
    RecipientConfig,
    EscalationRule,
    ReportTemplate,
    ReportSchedule,
    ReportSection,
    ReportPayload,
    AggregatedReport,
)

FIXTURE_UTC = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
FIXTURE_ACCOUNT = "fixture-account"
FIXTURE_FIRM = "fixture-firm"
FIXTURE_STRATEGY = "fixture-strategy"
FIXTURE_INSTRUMENT = "fixture-gold"


class TestNotificationTypes:
    """Tests for notification type enums."""

    def test_priority_values(self):
        assert NotificationPriority.P0 == "P0"
        assert NotificationPriority.P1 == "P1"
        assert NotificationPriority.P2 == "P2"
        assert NotificationPriority.P3 == "P3"
        assert NotificationPriority.P4 == "P4"

    def test_category_values(self):
        # Risk categories
        assert NotificationCategory.DRAWDOWN_BREACH == "drawdown_breach"
        assert NotificationCategory.KILL_SWITCH_ACTIVATION == "kill_switch_activation"
        # Execution categories
        assert NotificationCategory.ORDER_REJECTION == "order_rejection"
        assert NotificationCategory.BROKER_DISCONNECTION == "broker_disconnection"
        # Research categories
        assert NotificationCategory.RESEARCH_JOB_COMPLETED == "research_job_completed"
        assert NotificationCategory.MORNING_RESEARCH_REPORT == "morning_research_report"
        # Infrastructure categories
        assert NotificationCategory.STALE_MARKET_DATA == "stale_market_data"
        assert NotificationCategory.DATABASE_FAILURE == "database_failure"
        # Strategy categories
        assert NotificationCategory.CANDIDATE_REGISTRATION == "candidate_registration"
        assert NotificationCategory.STRATEGY_APPROVAL == "strategy_approval"

    def test_status_values(self):
        assert NotificationStatus.PENDING == "pending"
        assert NotificationStatus.DELIVERED == "delivered"
        assert NotificationStatus.FAILED == "failed"
        assert NotificationStatus.DEAD_LETTER == "dead_letter"
        assert NotificationStatus.DEDUPLICATED == "deduplicated"

    def test_delivery_provider_values(self):
        assert DeliveryProvider.IN_MEMORY == "in_memory"
        assert DeliveryProvider.LOCAL_DURABLE == "local_durable"
        assert DeliveryProvider.TELEGRAM == "telegram"
        assert DeliveryProvider.EMAIL == "email"
        assert DeliveryProvider.CONTROL_PLANE == "control_plane"
        assert DeliveryProvider.FAILURE_INJECTION == "failure_injection"


class TestRoutingPolicy:
    """Tests for RoutingPolicy contract."""

    def test_valid_policy(self):
        policy = RoutingPolicy(
            schema_version=1,
            policy_id="test-policy",
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            enabled_providers=[DeliveryProvider.IN_MEMORY, DeliveryProvider.CONTROL_PLANE],
            priority_threshold=NotificationPriority.P2,
            categories=[NotificationCategory.DRAWDOWN_BREACH],
            recipients=["recipient-1"],
            rate_limit_per_minute=100,
            deduplication_window_seconds=300,
            escalation_rules=["esc-1"],
        )
        assert policy.policy_id == "test-policy"
        assert policy.priority_threshold == NotificationPriority.P2
        assert len(policy.enabled_providers) == 2

    def test_invalid_provider_rejected(self):
        with pytest.raises(ValidationError, match="Unknown delivery provider"):
            RoutingPolicy(
                schema_version=1,
                policy_id="test",
                enabled_providers=["invalid_provider"],
            )

    def test_defaults(self):
        policy = RoutingPolicy(schema_version=1, policy_id="test")
        assert policy.priority_threshold == NotificationPriority.P3
        assert policy.categories is None
        assert policy.recipients == []
        assert policy.rate_limit_per_minute is None
        assert policy.deduplication_window_seconds == 300
        assert policy.enabled_providers == [DeliveryProvider.IN_MEMORY]


class TestExpirationPolicy:
    """Tests for ExpirationPolicy contract."""

    def test_valid_policy(self):
        policy = ExpirationPolicy(
            schema_version=1,
            ttl_seconds=3600,
            max_retries=3,
            expires_at=FIXTURE_UTC,
        )
        assert policy.ttl_seconds == 3600
        assert policy.max_retries == 3

    def test_ttl_validation(self):
        with pytest.raises(ValidationError, match="TTL must be positive"):
            ExpirationPolicy(schema_version=1, ttl_seconds=0)
        with pytest.raises(ValidationError, match="TTL must be positive"):
            ExpirationPolicy(schema_version=1, ttl_seconds=-1)
        with pytest.raises(ValidationError, match="cannot exceed 7 days"):
            ExpirationPolicy(schema_version=1, ttl_seconds=604801)


class TestRetryPolicy:
    """Tests for RetryPolicy contract."""

    def test_valid_policy(self):
        policy = RetryPolicy(
            schema_version=1,
            max_attempts=5,
            base_delay_seconds=2.0,
            max_delay_seconds=600.0,
            exponential_base=3.0,
            jitter_factor=0.2,
        )
        assert policy.max_attempts == 5

    def test_attempts_validation(self):
        with pytest.raises(ValidationError, match="At least one attempt"):
            RetryPolicy(schema_version=1, max_attempts=0)
        with pytest.raises(ValidationError, match="cannot exceed 10"):
            RetryPolicy(schema_version=1, max_attempts=11)

    def test_jitter_validation(self):
        with pytest.raises(ValidationError, match="between 0 and 1"):
            RetryPolicy(schema_version=1, jitter_factor=-0.1)
        with pytest.raises(ValidationError, match="between 0 and 1"):
            RetryPolicy(schema_version=1, jitter_factor=1.1)

    def test_compute_delay(self):
        policy = RetryPolicy(
            schema_version=1,
            max_attempts=3,
            base_delay_seconds=1.0,
            max_delay_seconds=10.0,
            exponential_base=2.0,
            jitter_factor=0.0,  # No jitter for deterministic test
        )
        # Attempt 0: 1 * 2^0 = 1
        assert policy.compute_delay(0) == 1.0
        # Attempt 1: 1 * 2^1 = 2
        assert policy.compute_delay(1) == 2.0
        # Attempt 2: 1 * 2^2 = 4
        assert policy.compute_delay(2) == 4.0

    def test_max_delay_cap(self):
        policy = RetryPolicy(
            schema_version=1,
            base_delay_seconds=100.0,
            max_delay_seconds=10.0,
            exponential_base=2.0,
            jitter_factor=0.0,
        )
        # Should be capped at max_delay_seconds
        assert policy.compute_delay(0) == 10.0


class TestDeduplicationKey:
    """Tests for DeduplicationKey contract."""

    def test_to_string(self):
        key = DeduplicationKey(
            schema_version=1,
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            strategy_id=FIXTURE_STRATEGY,
            instrument_id=FIXTURE_INSTRUMENT,
            custom_key="custom-123",
        )
        result = key.to_string()
        expected = "risk-authority|drawdown_breach|fixture-account|fixture-firm|fixture-strategy|fixture-gold|custom-123"
        assert result == expected

    def test_to_string_with_none(self):
        key = DeduplicationKey(
            schema_version=1,
            source_module="monitoring",
            event_category=NotificationCategory.DATABASE_FAILURE,
            account_id=None,
            firm_id=None,
            strategy_id=None,
            instrument_id=None,
            custom_key=None,
        )
        result = key.to_string()
        expected = "monitoring|database_failure|global|global|none|none|none"
        assert result == expected


class TestNotificationEvent:
    """Tests for NotificationEvent intake contract."""

    def test_minimal_event(self):
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            priority=NotificationPriority.P0,
            title="Drawdown Breach",
            message="Account drawdown exceeded limit",
        )
        assert event.source_module == "risk-authority"
        assert event.priority == NotificationPriority.P0
        assert event.event_timestamp is None

    def test_full_event(self):
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module="shiva",
            event_category=NotificationCategory.ORDER_REJECTION,
            priority=NotificationPriority.P1,
            title="Order Rejected",
            message="Order rejected by broker",
            source_event_id="evt-123",
            correlation_id="corr-456",
            causation_id="cause-789",
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            strategy_id=FIXTURE_STRATEGY,
            instrument_id=FIXTURE_INSTRUMENT,
            structured_payload={"order_id": "ord-123", "reason": "insufficient_margin"},
            deduplication_key="order-rejection-ord-123",
            event_timestamp=FIXTURE_UTC,
        )
        assert event.source_event_id == "evt-123"
        assert event.structured_payload["order_id"] == "ord-123"

    def test_to_payload(self):
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module="vishnu",
            event_category=NotificationCategory.RESEARCH_JOB_COMPLETED,
            priority=NotificationPriority.P3,
            title="Research Complete",
            message="Job finished successfully",
            account_id=FIXTURE_ACCOUNT,
        )
        payload = event.to_payload("notif-123", FIXTURE_UTC)
        assert payload.notification_id == "notif-123"
        assert payload.source_module == "vishnu"
        assert payload.event_category == NotificationCategory.RESEARCH_JOB_COMPLETED
        assert payload.priority == NotificationPriority.P3
        assert payload.account_id == FIXTURE_ACCOUNT
        assert payload.deduplication_key is not None


class TestNotificationPayload:
    """Tests for NotificationPayload contract."""

    def test_valid_payload(self):
        payload = NotificationPayload(
            schema_version=1,
            kind="notification_payload",
            notification_id="notif-1",
            source_event_id="evt-1",
            correlation_id="corr-1",
            causation_id=None,
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            priority=NotificationPriority.P0,
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            event_timestamp=FIXTURE_UTC,
            created_at=FIXTURE_UTC,
            title="Test",
            message="Test message",
        )
        assert payload.notification_id == "notif-1"
        assert payload.delivery_status == NotificationStatus.PENDING

    def test_created_before_event_rejected(self):
        with pytest.raises(ValidationError, match="Created timestamp must not precede event timestamp"):
            NotificationPayload(
                schema_version=1,
                kind="notification_payload",
                notification_id="notif-1",
                source_event_id="evt-1",
                correlation_id="corr-1",
                causation_id=None,
                source_module="risk-authority",
                event_category=NotificationCategory.DRAWDOWN_BREACH,
                priority=NotificationPriority.P0,
                event_timestamp=FIXTURE_UTC,
                created_at=datetime(2025, 1, 1, tzinfo=UTC),  # Before event
                title="Test",
                message="Test",
            )

    def test_expiration_before_creation_rejected(self):
        with pytest.raises(ValidationError, match="Expiration must be after creation"):
            NotificationPayload(
                schema_version=1,
                kind="notification_payload",
                notification_id="notif-1",
                source_event_id="evt-1",
                correlation_id="corr-1",
                causation_id=None,
                source_module="risk-authority",
                event_category=NotificationCategory.DRAWDOWN_BREACH,
                priority=NotificationPriority.P0,
                event_timestamp=FIXTURE_UTC,
                created_at=FIXTURE_UTC,
                title="Test",
                message="Test",
                expiration_policy=ExpirationPolicy(schema_version=1, expires_at=datetime(2025, 1, 1, tzinfo=UTC)),
            )


class TestNotificationEnvelope:
    """Tests for NotificationEnvelope contract."""

    def test_valid_envelope(self):
        payload = NotificationPayload(
            schema_version=1,
            kind="notification_payload",
            notification_id="notif-1",
            source_event_id="evt-1",
            correlation_id="corr-1",
            causation_id=None,
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            priority=NotificationPriority.P0,
            event_timestamp=FIXTURE_UTC,
            created_at=FIXTURE_UTC,
            title="Test",
            message="Test",
        )
        envelope = NotificationEnvelope(
            schema_version=1,
            kind="notification_envelope",
            environment="offline",
            producer_id="risk-authority",
            notification_id="notif-1",
            correlation_id="corr-1",
            causation_id=None,
            event_at=FIXTURE_UTC,
            received_at=FIXTURE_UTC,
            payload=payload,
        )
        assert envelope.identity == ("offline", "risk-authority", "notif-1")

    def test_received_before_event_rejected(self):
        payload = NotificationPayload(
            schema_version=1,
            kind="notification_payload",
            notification_id="notif-1",
            source_event_id="evt-1",
            correlation_id="corr-1",
            causation_id=None,
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            priority=NotificationPriority.P0,
            event_timestamp=FIXTURE_UTC,
            created_at=FIXTURE_UTC,
            title="Test",
            message="Test",
        )
        with pytest.raises(ValidationError, match="Envelope receipt must not precede the event"):
            NotificationEnvelope(
                schema_version=1,
                kind="notification_envelope",
                environment="offline",
                producer_id="risk-authority",
                notification_id="notif-1",
                correlation_id="corr-1",
                causation_id=None,
                event_at=FIXTURE_UTC,
                received_at=datetime(2025, 1, 1, tzinfo=UTC),  # Before event
                payload=payload,
            )

    def test_self_causation_rejected(self):
        payload = NotificationPayload(
            schema_version=1,
            kind="notification_payload",
            notification_id="notif-1",
            source_event_id="evt-1",
            correlation_id="corr-1",
            causation_id=None,
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            priority=NotificationPriority.P0,
            event_timestamp=FIXTURE_UTC,
            created_at=FIXTURE_UTC,
            title="Test",
            message="Test",
        )
        with pytest.raises(ValidationError, match="A notification cannot cause itself"):
            NotificationEnvelope(
                schema_version=1,
                kind="notification_envelope",
                environment="offline",
                producer_id="risk-authority",
                notification_id="notif-1",
                correlation_id="corr-1",
                causation_id="notif-1",  # Same as notification_id
                event_at=FIXTURE_UTC,
                received_at=FIXTURE_UTC,
                payload=payload,
            )

    def test_content_digest(self):
        payload = NotificationPayload(
            schema_version=1,
            kind="notification_payload",
            notification_id="notif-1",
            source_event_id="evt-1",
            correlation_id="corr-1",
            causation_id=None,
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            priority=NotificationPriority.P0,
            event_timestamp=FIXTURE_UTC,
            created_at=FIXTURE_UTC,
            title="Test",
            message="Test",
        )
        envelope = NotificationEnvelope(
            schema_version=1,
            kind="notification_envelope",
            environment="offline",
            producer_id="risk-authority",
            notification_id="notif-1",
            correlation_id="corr-1",
            causation_id=None,
            event_at=FIXTURE_UTC,
            received_at=FIXTURE_UTC,
            processing_duration_ns=1000,
            payload=payload,
        )
        digest1 = envelope.content_digest()

        # Change received_at and processing_duration_ns - digest should be same
        envelope2 = envelope.model_copy(update={
            "received_at": datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC),
            "processing_duration_ns": 2000,
        })
        digest2 = envelope2.content_digest()

        assert digest1 == digest2  # Digest excludes variable fields


class TestDeliveryAttempt:
    """Tests for DeliveryAttempt contract."""

    def test_valid_attempt(self):
        attempt = DeliveryAttempt(
            schema_version=1,
            attempt_id="attempt-1",
            notification_id="notif-1",
            provider=DeliveryProvider.IN_MEMORY,
            recipient="recipient-1",
            attempted_at=FIXTURE_UTC,
            completed_at=FIXTURE_UTC,
            status="success",
            latency_ms=5,
        )
        assert attempt.status == "success"
        assert attempt.latency_ms == 5

    def test_failed_attempt(self):
        attempt = DeliveryAttempt(
            schema_version=1,
            attempt_id="attempt-1",
            notification_id="notif-1",
            provider=DeliveryProvider.TELEGRAM,
            recipient="recipient-1",
            attempted_at=FIXTURE_UTC,
            completed_at=FIXTURE_UTC,
            status="failed",
            error_message="Connection timeout",
        )
        assert attempt.status == "failed"
        assert attempt.error_message == "Connection timeout"


class TestRoutingContracts:
    """Tests for routing contracts."""

    def test_account_routing_policy(self):
        policy = AccountRoutingPolicy(
            schema_version=1,
            policy_id="pol-1",
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            enabled=True,
            default_providers=[DeliveryProvider.IN_MEMORY],
            default_priority_threshold=NotificationPriority.P2,
            recipients=["recip-1"],
            max_notifications_per_minute=100,
            quiet_hours_start=22,
            quiet_hours_end=6,
            quiet_hours_priority_override=NotificationPriority.P1,
        )
        assert policy.quiet_hours_start == 22
        assert policy.quiet_hours_end == 6

    def test_quiet_hours_validation(self):
        with pytest.raises(ValidationError, match="Both quiet_hours_start and quiet_hours_end"):
            AccountRoutingPolicy(
                schema_version=1,
                policy_id="pol-1",
                account_id=FIXTURE_ACCOUNT,
                quiet_hours_start=22,
                # Missing quiet_hours_end
            )

    def test_firm_routing_policy(self):
        policy = FirmRoutingPolicy(
            schema_version=1,
            policy_id="firm-pol-1",
            firm_id=FIXTURE_FIRM,
            enabled=True,
            default_providers=[DeliveryProvider.IN_MEMORY],
            account_groups={"group1": [FIXTURE_ACCOUNT]},
            cross_account_recipients=["admin"],
            cross_account_categories=[NotificationCategory.MORNING_RESEARCH_REPORT],
        )
        assert "group1" in policy.account_groups
        assert FIXTURE_ACCOUNT in policy.account_groups["group1"]

    def test_recipient_config(self):
        recipient = RecipientConfig(
            schema_version=1,
            recipient_id="recip-1",
            provider=DeliveryProvider.TELEGRAM,
            address="@testchannel",
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            enabled=True,
            priority_filter=NotificationPriority.P1,
            category_filter=[NotificationCategory.DRAWDOWN_BREACH],
            metadata={"chat_id": "12345"},
        )
        assert recipient.address == "@testchannel"
        assert recipient.priority_filter == NotificationPriority.P1

    def test_escalation_rule(self):
        rule = EscalationRule(
            schema_version=1,
            rule_id="esc-1",
            name="Critical Escalation",
            trigger="priority_threshold",
            condition={"priority": ["P0"], "attempts": 1},
            escalate_to_providers=[DeliveryProvider.CONTROL_PLANE, DeliveryProvider.EMAIL],
            escalate_to_recipients=["oncall"],
            escalate_priority=NotificationPriority.P0,
            delay_seconds=30,
            max_escalations=3,
            cooldown_seconds=3600,
        )
        assert rule.trigger == "priority_threshold"
        assert rule.delay_seconds == 30


class TestReportContracts:
    """Tests for report contracts."""

    def test_report_template(self):
        template = ReportTemplate(
            schema_version=1,
            template_id="tmpl-1",
            name="Daily Summary",
            description="Daily trading summary",
            category=NotificationCategory.MORNING_RESEARCH_REPORT,
            sections=[
                ReportSection(
                    schema_version=1,
                    section_id="sec-1",
                    title="Overview",
                    content_template="Total: {{ count }}",
                    order=0,
                ),
            ],
            format="markdown",
            version=1,
        )
        assert len(template.sections) == 1
        assert template.format == "markdown"

    def test_report_schedule(self):
        schedule = ReportSchedule(
            schema_version=1,
            schedule_id="sched-1",
            template_id="tmpl-1",
            name="Morning Report",
            cron_expression="0 6 * * *",
            timezone="UTC",
            recipients=["recip-1"],
            account_ids=[FIXTURE_ACCOUNT],
            min_priority=NotificationPriority.P3,
            providers=["in_memory", "control_plane"],
        )
        assert schedule.cron_expression == "0 6 * * *"
        assert schedule.timezone == "UTC"

    def test_report_payload(self):
        payload = ReportPayload(
            schema_version=1,
            kind="report_payload",
            report_id="rpt-1",
            template_id="tmpl-1",
            schedule_id="sched-1",
            generated_at=FIXTURE_UTC,
            generation_duration_ms=150,
            period_start=datetime(2026, 1, 1, tzinfo=UTC),
            period_end=FIXTURE_UTC,
            title="Daily Summary",
            summary="10 notifications processed",
            sections=[],
            source_notification_ids=["notif-1", "notif-2"],
            account_ids=[FIXTURE_ACCOUNT],
            verified_results=True,
            experimental_results=False,
            format="markdown",
        )
        assert payload.verified_results is True
        assert payload.experimental_results is False

    def test_aggregated_report(self):
        report = AggregatedReport(
            schema_version=1,
            kind="aggregated_report",
            report_id="agg-1",
            name="Weekly Aggregated",
            generated_at=FIXTURE_UTC,
            period_start=datetime(2025, 12, 25, tzinfo=UTC),
            period_end=FIXTURE_UTC,
            account_ids=[FIXTURE_ACCOUNT],
            firm_ids=[FIXTURE_FIRM],
            total_notifications=100,
            by_priority={NotificationPriority.P0: 5, NotificationPriority.P3: 95},
            by_category={NotificationCategory.DRAWDOWN_BREACH: 10},
            by_account={FIXTURE_ACCOUNT: 100},
            by_provider={"in_memory": 100},
            delivered_count=95,
            failed_count=3,
            dead_letter_count=2,
            deduplicated_count=5,
            suppressed_count=0,
        )
        assert report.total_notifications == 100
        assert report.delivered_count == 95