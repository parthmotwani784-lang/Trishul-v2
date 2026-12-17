"""Unit tests for Notification System services."""

from datetime import UTC, datetime

import pytest

from trishul.contracts.types import Counter, Identifier, UtcTime
from trishul.notification_system.contracts import (
    AccountRoutingPolicy,
    DeduplicationKey,
    DeliveryProvider,
    FirmRoutingPolicy,
    NotificationCategory,
    NotificationEnvelope,
    NotificationEvent,
    NotificationOutbox,
    NotificationPayload,
    NotificationPriority,
    NotificationStatus,
    RecipientConfig,
    RoutingResolution,
)
from trishul.notification_system.providers import InMemoryProvider
from trishul.notification_system.services import (
    NotificationDispatchService,
    NotificationIntakeService,
    NotificationMonitoringService,
    NotificationPersistenceService,
    NotificationRoutingService,
)
from trishul.ports.clock import Clock

FIXTURE_UTC = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
FIXTURE_ACCOUNT = "fixture-account"
FIXTURE_FIRM = "fixture-firm"


class MockClock(Clock):
    """Mock clock for testing."""

    def __init__(self, start_time: datetime = FIXTURE_UTC):
        self._time = start_time
        self._monotonic = 0

    def now_utc(self) -> UtcTime:
        return self._time

    def monotonic_ns(self) -> Counter:
        self._monotonic += 1_000_000
        return self._monotonic

    def advance(self, seconds: float):
        from datetime import timedelta

        self._time += timedelta(seconds=seconds)


def make_event(
    *,
    category: NotificationCategory = NotificationCategory.DRAWDOWN_BREACH,
    priority: NotificationPriority = NotificationPriority.P0,
    account_id: Identifier | None = FIXTURE_ACCOUNT,
    deduplication_key: str | None = None,
) -> NotificationEvent:
    return NotificationEvent(
        schema_version=1,
        kind="notification_event",
        source_module="risk-authority",
        event_category=category,
        priority=priority,
        title="Test",
        message="Test message",
        account_id=account_id,
        firm_id=FIXTURE_FIRM,
        deduplication_key=deduplication_key,
        event_timestamp=FIXTURE_UTC,
    )


def make_envelope(
    *,
    notification_id: Identifier = "notif-1",
    priority: NotificationPriority = NotificationPriority.P3,
    category: NotificationCategory = NotificationCategory.MORNING_RESEARCH_REPORT,
    account_id: Identifier = FIXTURE_ACCOUNT,
    firm_id: Identifier | None = FIXTURE_FIRM,
) -> NotificationEnvelope:
    payload = NotificationPayload(
        schema_version=1,
        kind="notification_payload",
        notification_id=notification_id,
        source_event_id="evt-1",
        correlation_id="corr-1",
        causation_id=None,
        source_module="test-module",
        event_category=category,
        priority=priority,
        event_timestamp=FIXTURE_UTC,
        created_at=FIXTURE_UTC,
        title="Test",
        message="Test message",
        account_id=account_id,
        firm_id=firm_id,
    )
    return NotificationEnvelope(
        schema_version=1,
        kind="notification_envelope",
        environment="offline",
        producer_id="test-producer",
        notification_id=notification_id,
        correlation_id="corr-1",
        causation_id=None,
        event_at=FIXTURE_UTC,
        received_at=FIXTURE_UTC,
        payload=payload,
    )


def make_recipient(
    *,
    recipient_id: Identifier = "recip-1",
    provider: DeliveryProvider = DeliveryProvider.IN_MEMORY,
    account_id: Identifier | None = FIXTURE_ACCOUNT,
) -> RecipientConfig:
    return RecipientConfig(
        schema_version=1,
        recipient_id=recipient_id,
        provider=provider,
        address="test-address",
        account_id=account_id,
    )


class TestNotificationIntakeService:
    """Tests for NotificationIntakeService."""

    @pytest.fixture
    def clock(self):
        return MockClock()

    @pytest.fixture
    def persistence(self, clock):
        return NotificationPersistenceService(clock=clock)

    @pytest.fixture
    def routing(self):
        return NotificationRoutingService()

    @pytest.fixture
    def intake(self, persistence, routing, clock):
        return NotificationIntakeService(
            persistence=persistence,
            routing=routing,
            clock=clock,
        )

    async def test_intake_event_accepted(self, intake):
        event = make_event()
        result = await intake.intake_event(event, producer_id="risk-authority")
        assert result == "accepted"

    async def test_intake_event_duplicate(self, intake):
        event = make_event(deduplication_key="test-dedup")
        # First intake
        result1 = await intake.intake_event(event, producer_id="risk-authority")
        assert result1 == "accepted"
        # Second intake with same dedup key
        result2 = await intake.intake_event(event, producer_id="risk-authority")
        assert result2 == "duplicate"

    async def test_intake_batch(self, intake):
        events = [make_event() for _ in range(5)]
        results = await intake.intake_batch(events, producer_id="risk-authority")
        assert len(results) == 5
        assert all(r == "accepted" for r in results)


class TestNotificationRoutingService:
    """Tests for NotificationRoutingService."""

    @pytest.fixture
    def routing(self):
        return NotificationRoutingService()

    @pytest.fixture
    def envelope(self):
        return make_envelope(
            notification_id="notif-1",
            priority=NotificationPriority.P0,
            category=NotificationCategory.DRAWDOWN_BREACH,
        )

    async def test_default_routing(self, routing, envelope):
        resolution = await routing.resolve_routing(envelope, now=FIXTURE_UTC)
        assert DeliveryProvider.IN_MEMORY in resolution.resolved_providers
        assert resolution.priority == NotificationPriority.P0
        assert not resolution.suppressed

    async def test_account_policy_routing(self, routing, envelope):
        policy = AccountRoutingPolicy(
            schema_version=1,
            policy_id="pol-1",
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
            enabled=True,
            default_providers=[DeliveryProvider.CONTROL_PLANE],
            default_priority_threshold=NotificationPriority.P2,
            recipients=["account-recip"],
        )
        await routing.set_account_policy(policy)

        resolution = await routing.resolve_routing(envelope, now=FIXTURE_UTC)
        assert DeliveryProvider.CONTROL_PLANE in resolution.resolved_providers
        assert "account-recip" in resolution.resolved_recipients
        # Priority should be upgraded to P0 (max of P0 and P2)
        assert resolution.priority == NotificationPriority.P0

    async def test_firm_policy_routing(self, routing, envelope):
        policy = FirmRoutingPolicy(
            schema_version=1,
            policy_id="firm-pol-1",
            firm_id=FIXTURE_FIRM,
            enabled=True,
            default_providers=[DeliveryProvider.CONTROL_PLANE],
            default_priority_threshold=NotificationPriority.P1,
            cross_account_recipients=["firm-admin"],
        )
        await routing.set_firm_policy(policy)

        resolution = await routing.resolve_routing(envelope, now=FIXTURE_UTC)
        assert DeliveryProvider.CONTROL_PLANE in resolution.resolved_providers
        assert "firm-admin" in resolution.resolved_recipients

    async def test_quiet_hours_suppression(self, routing):
        # Create envelope with P3 priority during quiet hours
        envelope = make_envelope(
            notification_id="notif-1",
            priority=NotificationPriority.P3,
            category=NotificationCategory.MORNING_RESEARCH_REPORT,
        )

        policy = AccountRoutingPolicy(
            schema_version=1,
            policy_id="pol-1",
            account_id=FIXTURE_ACCOUNT,
            enabled=True,
            default_providers=[DeliveryProvider.IN_MEMORY],
            quiet_hours_start=10,  # 10 AM
            quiet_hours_end=14,  # 2 PM
            quiet_hours_priority_override=NotificationPriority.P1,  # P0/P1 bypass
        )
        await routing.set_account_policy(policy)

        # During quiet hours (12 PM), P3 should be suppressed
        quiet_time = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        resolution = await routing.resolve_routing(envelope, now=quiet_time)
        assert resolution.suppressed is True
        assert resolution.suppression_reason == "quiet_hours"

        # P0 should not be suppressed
        envelope_p0 = make_envelope(
            notification_id="notif-2",
            priority=NotificationPriority.P0,
            category=NotificationCategory.DRAWDOWN_BREACH,
        )
        resolution = await routing.resolve_routing(envelope_p0, now=quiet_time)
        assert resolution.suppressed is False

        # Outside quiet hours, P3 should not be suppressed
        outside_time = datetime(2026, 1, 1, 15, 0, 0, tzinfo=UTC)
        resolution = await routing.resolve_routing(envelope, now=outside_time)
        assert resolution.suppressed is False

    async def test_rate_limiting(self, routing):
        # Use P3 priority to test rate limiting (P0 bypasses rate limiting)
        envelope = make_envelope(
            notification_id="notif-1",
            priority=NotificationPriority.P3,
            category=NotificationCategory.MORNING_RESEARCH_REPORT,
        )

        policy = AccountRoutingPolicy(
            schema_version=1,
            policy_id="pol-1",
            account_id=FIXTURE_ACCOUNT,
            enabled=True,
            default_providers=[DeliveryProvider.IN_MEMORY],
            max_notifications_per_minute=2,
        )
        await routing.set_account_policy(policy)

        # First 2 should pass
        for _i in range(2):
            limited, key = await routing.check_rate_limit(envelope, now=FIXTURE_UTC)
            assert limited is False

        # Third should be rate limited
        limited, key = await routing.check_rate_limit(envelope, now=FIXTURE_UTC)
        assert limited is True
        assert key == "account:fixture-account:minute"


class TestNotificationDispatchService:
    """Tests for NotificationDispatchService."""

    @pytest.fixture
    def clock(self):
        return MockClock()

    @pytest.fixture
    def persistence(self):
        return NotificationPersistenceService()

    @pytest.fixture
    def routing(self):
        return NotificationRoutingService()

    @pytest.fixture
    def providers(self):
        return {DeliveryProvider.IN_MEMORY: InMemoryProvider()}

    @pytest.fixture
    def dispatch(self, persistence, routing, providers, clock):
        return NotificationDispatchService(
            persistence=persistence,
            routing=routing,
            providers=providers,
            clock=clock,
        )

    @pytest.fixture
    def envelope(self):
        return make_envelope(notification_id="notif-1", priority=NotificationPriority.P3)

    @pytest.fixture
    def resolution(self):
        return RoutingResolution(
            schema_version=1,
            notification_id="notif-1",
            matched_policies=[],
            resolved_providers=[DeliveryProvider.IN_MEMORY],
            resolved_recipients=["recip-1"],
            priority=NotificationPriority.P3,
            escalation_rules=[],
            rate_limit_key=None,
            deduplication_key=None,
        )

    async def test_dispatch_success(self, dispatch, persistence, routing, envelope, resolution):
        # Set up recipient
        recipient = make_recipient()
        await routing.set_recipient(recipient)

        # Write outbox entry
        outbox = NotificationOutbox(
            schema_version=1,
            outbox_id="outbox-1",
            notification_id="notif-1",
            envelope=envelope,
            status=NotificationStatus.PENDING,
            created_at=FIXTURE_UTC,
            updated_at=FIXTURE_UTC,
        )
        await persistence.write_outbox(outbox)

        result = await dispatch.dispatch(envelope, resolution)
        assert result == "dispatched"

    async def test_dispatch_no_recipients(self, dispatch, envelope, resolution):
        resolution = resolution.model_copy(update={"resolved_recipients": []})
        result = await dispatch.dispatch(envelope, resolution)
        assert result == "no_recipients"

    async def test_dispatch_suppressed(self, dispatch, envelope, resolution):
        resolution = resolution.model_copy(update={"suppressed": True})
        result = await dispatch.dispatch(envelope, resolution)
        assert result == "suppressed"

    async def test_retry_failed(self, dispatch, persistence, routing, envelope, resolution):
        recipient = make_recipient()
        await routing.set_recipient(recipient)

        outbox = NotificationOutbox(
            schema_version=1,
            outbox_id="outbox-1",
            notification_id="notif-1",
            envelope=envelope,
            status=NotificationStatus.FAILED,
            created_at=FIXTURE_UTC,
            updated_at=FIXTURE_UTC,
        )
        await persistence.write_outbox(outbox)

        result = await dispatch.retry_failed("notif-1", attempt=1)
        assert result == "dispatched"

    async def test_cancel_dispatch(self, dispatch, persistence, envelope):
        outbox = NotificationOutbox(
            schema_version=1,
            outbox_id="outbox-1",
            notification_id="notif-1",
            envelope=envelope,
            status=NotificationStatus.PENDING,
            created_at=FIXTURE_UTC,
            updated_at=FIXTURE_UTC,
        )
        await persistence.write_outbox(outbox)

        result = await dispatch.cancel_dispatch("notif-1", reason="Test cancel")
        assert result is True

        # Try to cancel already cancelled
        result = await dispatch.cancel_dispatch("notif-1", reason="Test cancel")
        assert result is False


class TestNotificationPersistenceService:
    """Tests for NotificationPersistenceService."""

    @pytest.fixture
    def clock(self):
        return MockClock()

    @pytest.fixture
    def persistence(self, clock):
        return NotificationPersistenceService(clock=clock)

    @pytest.fixture
    def envelope(self):
        return make_envelope(notification_id="notif-1")

    async def test_store_envelope(self, persistence, envelope):
        result = await persistence.store_envelope(envelope)
        assert result == "stored"

        # Duplicate should return duplicate
        result = await persistence.store_envelope(envelope)
        assert result == "duplicate"

    async def test_get_envelope(self, persistence, envelope):
        await persistence.store_envelope(envelope)
        retrieved = await persistence.get_envelope("offline", "test-producer", "notif-1")
        assert retrieved is not None
        assert retrieved.notification_id == "notif-1"

    async def test_update_envelope_status(self, persistence, envelope):
        await persistence.store_envelope(envelope)
        result = await persistence.update_envelope_status(
            "offline",
            "test-producer",
            "notif-1",
            NotificationStatus("delivered"),
        )
        assert result == "updated"

        retrieved = await persistence.get_envelope("offline", "test-producer", "notif-1")
        assert retrieved.payload.delivery_status == "delivered"

    async def test_outbox_operations(self, persistence, envelope):
        outbox = NotificationOutbox(
            outbox_id="outbox-1",
            notification_id="notif-1",
            envelope=envelope,
            status="pending",
            created_at=FIXTURE_UTC,
            updated_at=FIXTURE_UTC,
        )

        result = await persistence.write_outbox(outbox)
        assert result == "stored"

        retrieved = await persistence.read_outbox("outbox-1")
        assert retrieved is not None
        assert retrieved.outbox_id == "outbox-1"

        # Update outbox
        retrieved = retrieved.model_copy(update={"status": "delivered"})
        result = await persistence.update_outbox(retrieved)
        assert result == "updated"

    async def test_get_pending_outbox(self, persistence, envelope):
        outbox = NotificationOutbox(
            outbox_id="outbox-1",
            notification_id="notif-1",
            envelope=envelope,
            status="pending",
            created_at=FIXTURE_UTC,
            updated_at=FIXTURE_UTC,
        )
        await persistence.write_outbox(outbox)

        pending = await persistence.get_pending_outbox(limit=10)
        assert len(pending) == 1
        assert pending[0].outbox_id == "outbox-1"

    async def test_deduplication(self, persistence):
        key = DeduplicationKey(
            source_module="risk-authority",
            event_category=NotificationCategory.DRAWDOWN_BREACH,
            account_id=FIXTURE_ACCOUNT,
            firm_id=FIXTURE_FIRM,
        )

        # Initially no duplicate
        exists = await persistence.check_deduplication(key, window_seconds=3600)
        assert exists is False

        # Record deduplication
        await persistence.record_deduplication(key, "notif-1", expires_at=FIXTURE_UTC)

        # Now should be duplicate
        exists = await persistence.check_deduplication(key, window_seconds=3600)
        assert exists is True

    async def test_dead_letter(self, persistence, envelope):
        outbox = NotificationOutbox(
            outbox_id="outbox-1",
            notification_id="notif-1",
            envelope=envelope,
            status="failed",
            created_at=FIXTURE_UTC,
            updated_at=FIXTURE_UTC,
        )
        await persistence.write_outbox(outbox)

        result = await persistence.move_to_dead_letter("outbox-1", "Max retries exceeded")
        assert result == "stored"

        dead = await persistence.get_dead_letter("outbox-1")
        assert dead is not None
        assert dead.status == "dead_letter"
        assert dead.dead_letter_reason == "Max retries exceeded"

    async def test_count_by_status(self, persistence, envelope):
        await persistence.store_envelope(envelope)
        counts = await persistence.count_by_status(NotificationStatus("pending"))
        assert counts >= 1

    async def test_count_by_account(self, persistence, envelope):
        await persistence.store_envelope(envelope)
        counts = await persistence.count_by_account(FIXTURE_ACCOUNT)
        assert counts.get("pending", 0) >= 1


class TestNotificationMonitoringService:
    """Tests for NotificationMonitoringService."""

    @pytest.fixture
    def clock(self):
        return MockClock()

    @pytest.fixture
    def persistence(self):
        return NotificationPersistenceService()

    @pytest.fixture
    def monitoring(self, persistence, clock):
        return NotificationMonitoringService(persistence=persistence, clock=clock)

    async def test_get_metrics(self, monitoring):
        metrics = await monitoring.get_metrics()
        assert metrics.queue_depth >= 0
        assert metrics.collected_at is not None

    async def test_get_health_status(self, monitoring):
        health = await monitoring.get_health_status()
        assert "healthy" in health
        assert "queue_depth" in health

    async def test_record_metric(self, monitoring):
        await monitoring.record_metric("test_metric", 42.0, labels={"env": "test"})
        await monitoring.get_metrics()
        # Custom metrics would be in the returned metrics

    async def test_export_metrics_prometheus(self, monitoring):
        output = await monitoring.export_metrics("prometheus")
        assert "notification_queue_depth" in output
        assert "notifications_total" in output

    async def test_export_metrics_json(self, monitoring):
        output = await monitoring.export_metrics("json")
        assert "queue_depth" in output
