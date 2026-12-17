"""Unit tests for NotificationManager."""

import asyncio
from datetime import UTC, datetime

import pytest

from trishul.contracts.types import UtcTime
from trishul.notification_system import (
    AccountRoutingPolicy,
    DeliveryProvider,
    EscalationRule,
    FirmRoutingPolicy,
    NotificationCategory,
    NotificationManager,
    NotificationPriority,
    RecipientConfig,
    ReportSchedule,
    ReportSection,
    ReportTemplate,
)
from trishul.notification_system.providers import ControlPlaneProvider
from trishul.ports.clock import Clock

FIXTURE_UTC = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
FIXTURE_ACCOUNT = "fixture-account"
FIXTURE_FIRM = "fixture-firm"
FIXTURE_STRATEGY = "fixture-strategy"


class MockClock(Clock):
    def __init__(self, start_time: datetime = FIXTURE_UTC):
        self._time = start_time
        self._monotonic = 0

    def now_utc(self) -> UtcTime:
        return self._time

    def monotonic_ns(self) -> int:
        self._monotonic += 1_000_000
        return self._monotonic

    def advance(self, seconds: float):
        from datetime import timedelta

        self._time += timedelta(seconds=seconds)


@pytest.fixture
def clock():
    return MockClock()


@pytest.fixture
async def manager(clock, tmp_path):
    manager = NotificationManager(clock=clock, db_path=tmp_path / "notifications.sqlite")
    try:
        yield manager
    finally:
        await manager.stop()


class TestNotificationManager:
    """Tests for NotificationManager."""

    async def test_manager_lifecycle(self, manager):
        await manager.start()
        assert manager._running is True
        await manager.stop()
        assert manager._running is False

    async def test_notify_risk_breach(self, manager):
        result = await manager.notify_risk_breach(
            account_id=FIXTURE_ACCOUNT,
            breach_type="drawdown",
            message="Drawdown limit exceeded",
            priority=NotificationPriority("P0"),
        )
        assert result == "accepted"

    async def test_notify_execution_failure(self, manager):
        result = await manager.notify_execution_failure(
            account_id=FIXTURE_ACCOUNT,
            failure_type="rejection",
            message="Order rejected by broker",
            priority=NotificationPriority("P1"),
        )
        assert result == "accepted"

    async def test_notify_research_event(self, manager):
        result = await manager.notify_research_event(
            event_type="completed",
            message="Research job completed",
            priority=NotificationPriority("P3"),
            strategy_id=FIXTURE_STRATEGY,
        )
        assert result == "accepted"

    async def test_notify_infrastructure_event(self, manager):
        result = await manager.notify_infrastructure_event(
            event_type="degradation",
            message="Service health degraded",
            priority=NotificationPriority("P2"),
        )
        assert result == "accepted"

    async def test_notify_strategy_lifecycle(self, manager):
        result = await manager.notify_strategy_lifecycle(
            event_type="approval",
            strategy_id=FIXTURE_STRATEGY,
            message="Strategy approved for trading",
            priority=NotificationPriority("P3"),
        )
        assert result == "accepted"

    async def test_set_account_policy(self, manager):
        policy = AccountRoutingPolicy(
            schema_version=1,
            policy_id="pol-1",
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            enabled=True,
            default_providers=[DeliveryProvider.IN_MEMORY],
            default_priority_threshold=NotificationPriority.P2,
        )
        await manager.set_account_policy(policy)
        # Policy should be stored in routing service

    async def test_set_firm_policy(self, manager):
        policy = FirmRoutingPolicy(
            schema_version=1,
            policy_id="firm-pol-1",
            firm_id=FIXTURE_FIRM,
            enabled=True,
            default_providers=[DeliveryProvider.IN_MEMORY],
            cross_account_recipients=["admin"],
        )
        await manager.set_firm_policy(policy)

    async def test_set_recipient(self, manager):
        recipient = RecipientConfig(
            schema_version=1,
            recipient_id="recip-1",
            provider=DeliveryProvider.IN_MEMORY,
            address="test",
            account_id=FIXTURE_ACCOUNT,
        )
        await manager.set_recipient(recipient)

    async def test_set_escalation_rule(self, manager):
        rule = EscalationRule(
            schema_version=1,
            rule_id="esc-1",
            name="Test Escalation",
            trigger="delivery_failed",
            escalate_to_providers=[DeliveryProvider.CONTROL_PLANE],
        )
        await manager.set_escalation_rule(rule)

    async def test_report_template_and_schedule(self, manager):
        template = ReportTemplate(
            schema_version=1,
            template_id="tmpl-1",
            name="Test Report",
            description="Test",
            category=NotificationCategory("morning_research_report"),
            sections=[
                ReportSection(
                    schema_version=1,
                    section_id="sec-1",
                    title="Section 1",
                    content_template="Content",
                    order=0,
                ),
            ],
        )
        await manager.set_report_template(template)

        schedule = ReportSchedule(
            schema_version=1,
            schedule_id="sched-1",
            template_id="tmpl-1",
            name="Daily Report",
            cron_expression="0 6 * * *",
        )
        await manager.set_report_schedule(schedule)

    async def test_get_metrics(self, manager):
        metrics = await manager.get_metrics()
        assert metrics.queue_depth >= 0

    async def test_get_health(self, manager):
        health = await manager.get_health()
        assert "healthy" in health

    async def test_add_provider(self, manager):
        provider = ControlPlaneProvider()
        manager.add_provider(provider)
        retrieved = manager.get_provider(DeliveryProvider("control_plane"))
        assert retrieved is provider

    async def test_full_flow(self, manager):
        """Test a complete notification flow."""
        await manager.start()

        # Configure routing
        policy = AccountRoutingPolicy(
            schema_version=1,
            policy_id="pol-1",
            account_id=FIXTURE_ACCOUNT,
            enabled=True,
            default_providers=[DeliveryProvider.IN_MEMORY],
        )
        await manager.set_account_policy(policy)

        recipient = RecipientConfig(
            schema_version=1,
            recipient_id="recip-1",
            provider=DeliveryProvider.IN_MEMORY,
            address="test",
            account_id=FIXTURE_ACCOUNT,
        )
        await manager.set_recipient(recipient)

        # Send notification
        result = await manager.notify_risk_breach(
            account_id=FIXTURE_ACCOUNT,
            breach_type="drawdown",
            message="Test drawdown breach",
            priority=NotificationPriority("P0"),
        )
        assert result == "accepted"

        # Give dispatch time to process
        await asyncio.sleep(0.2)

        # Check metrics
        metrics = await manager.get_metrics()
        assert metrics.notifications_received_total > 0

        await manager.stop()
