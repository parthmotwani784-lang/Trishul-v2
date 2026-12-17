"""Unit tests for Notification System providers."""

from datetime import UTC, datetime

import pytest

from trishul.contracts.types import Identifier
from trishul.notification_system.contracts import (
    DeliveryProvider,
    NotificationCategory,
    NotificationEnvelope,
    NotificationPayload,
    NotificationPriority,
    RecipientConfig,
)
from trishul.notification_system.providers import (
    ControlPlaneProvider,
    FailureInjectionProvider,
    FailureMode,
    InMemoryProvider,
    LocalDurableProvider,
)

FIXTURE_UTC = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def make_envelope(
    *,
    notification_id: Identifier = "notif-1",
    priority: NotificationPriority = NotificationPriority.P3,
    category: NotificationCategory = NotificationCategory.MORNING_RESEARCH_REPORT,
    account_id: Identifier = "fixture-account",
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
) -> RecipientConfig:
    return RecipientConfig(
        schema_version=1,
        recipient_id=recipient_id,
        provider=provider,
        address="test-address",
    )


class TestInMemoryProvider:
    """Tests for InMemoryProvider."""

    @pytest.fixture
    def provider(self):
        return InMemoryProvider()

    @pytest.fixture
    def envelope(self):
        return make_envelope()

    @pytest.fixture
    def recipient(self):
        return make_recipient()

    async def test_deliver_success(self, provider, envelope, recipient):
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "success"
        assert attempt.provider == "in_memory"
        assert attempt.recipient == "recip-1"
        assert attempt.latency_ms >= 0

    async def test_deliver_stores_notification(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        delivered = provider.get_delivered()
        assert len(delivered) == 1
        assert delivered[0]["envelope"]["notification_id"] == envelope.notification_id

    async def test_validate_recipient(self, provider, recipient):
        valid = await provider.validate_recipient(recipient)
        assert valid is True

        invalid_recipient = recipient.model_copy(update={"address": ""})
        valid = await provider.validate_recipient(invalid_recipient)
        assert valid is False

    async def test_health_check(self, provider):
        healthy = await provider.health_check()
        assert healthy is True

        provider.set_healthy(False)
        healthy = await provider.health_check()
        assert healthy is False

    async def test_get_metrics(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        await provider.deliver(envelope, recipient, attempt=2)

        metrics = await provider.get_delivery_metrics()
        assert metrics["total_delivered"] == 2.0
        assert metrics["delivery_count"] == 2.0

    async def test_clear(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        provider.clear()
        delivered = provider.get_delivered()
        assert len(delivered) == 0

    async def test_fail_after(self, envelope, recipient):
        provider = InMemoryProvider(fail_after=2)
        # First 2 should succeed
        await provider.deliver(envelope, recipient, attempt=1)
        await provider.deliver(envelope, recipient, attempt=2)
        # Third should fail
        with pytest.raises(Exception, match="Simulated failure after 2 deliveries"):
            await provider.deliver(envelope, recipient, attempt=3)

    async def test_fail_rate(self, envelope, recipient):
        provider = InMemoryProvider(fail_rate=1.0)  # Always fail
        with pytest.raises(Exception, match="Simulated random failure"):
            await provider.deliver(envelope, recipient, attempt=1)


class TestLocalDurableProvider:
    """Tests for LocalDurableProvider."""

    @pytest.fixture
    def temp_dir(self, tmp_path):
        return tmp_path / "notifications"

    @pytest.fixture
    def provider(self, temp_dir):
        return LocalDurableProvider(storage_path=temp_dir)

    @pytest.fixture
    def envelope(self):
        return make_envelope()

    @pytest.fixture
    def recipient(self):
        return make_recipient()

    async def test_deliver_persists(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        delivered = await provider.get_delivered_notifications()
        assert len(delivered) == 1
        assert delivered[0]["envelope"]["notification_id"] == envelope.notification_id

    async def test_health_check(self, provider):
        healthy = await provider.health_check()
        assert healthy is True

    async def test_metrics(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        metrics = await provider.get_delivery_metrics()
        assert metrics["total_delivered"] == 1.0
        assert metrics["total_bytes"] > 0


class TestFailureInjectionProvider:
    """Tests for FailureInjectionProvider."""

    @pytest.fixture
    def envelope(self):
        return make_envelope()

    @pytest.fixture
    def recipient(self):
        return make_recipient()

    async def test_none_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(mode=FailureMode.NONE)
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "success"

    async def test_always_fail_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(mode=FailureMode.ALWAYS_FAIL)
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "failed"
        assert attempt.error_message == "Injected failure"

    async def test_random_fail_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(mode=FailureMode.RANDOM_FAIL, failure_rate=1.0, seed=42)
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "failed"

        # With rate 0, should succeed
        provider.set_failure_rate(0.0)
        attempt = await provider.deliver(envelope, recipient, attempt=2)
        assert attempt.status == "success"

    async def test_timeout_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(
            mode=FailureMode.TIMEOUT,
            timeout_seconds=0.1,
        )
        attempt = await provider.deliver(envelope, recipient, attempt=1, timeout_seconds=0.05)
        assert attempt.status == "failed"
        assert "Timeout" in attempt.error_message

    async def test_slow_response_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(
            mode=FailureMode.SLOW_RESPONSE,
            slow_delay_seconds=0.1,
        )
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "success"
        assert attempt.latency_ms >= 100  # At least 100ms

    async def test_first_n_succeed_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(
            mode=FailureMode.FIRST_N_SUCCEED,
            fail_after=2,
        )
        # First 2 succeed
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "success"
        attempt = await provider.deliver(envelope, recipient, attempt=2)
        assert attempt.status == "success"
        # Third fails
        attempt = await provider.deliver(envelope, recipient, attempt=3)
        assert attempt.status == "failed"

    async def test_alternate_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(mode=FailureMode.ALTERNATE)
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "success"  # First succeeds
        attempt = await provider.deliver(envelope, recipient, attempt=2)
        assert attempt.status == "failed"  # Second fails
        attempt = await provider.deliver(envelope, recipient, attempt=3)
        assert attempt.status == "success"  # Third succeeds

    async def test_intermittent_mode(self, envelope, recipient):
        provider = FailureInjectionProvider(mode=FailureMode.INTERMITTENT)
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "success"  # Odd = success
        attempt = await provider.deliver(envelope, recipient, attempt=2)
        assert attempt.status == "failed"  # Even = fail

    async def test_metrics(self, envelope, recipient):
        provider = FailureInjectionProvider(mode=FailureMode.NONE)
        await provider.deliver(envelope, recipient, attempt=1)
        await provider.deliver(envelope, recipient, attempt=2)
        metrics = await provider.get_delivery_metrics()
        assert metrics["total_attempts"] == 2.0
        assert metrics["successful"] == 2.0
        assert metrics["success_rate"] == 1.0

    async def test_reset_counters(self, envelope, recipient):
        provider = FailureInjectionProvider(mode=FailureMode.NONE)
        await provider.deliver(envelope, recipient, attempt=1)
        provider.reset_counters()
        metrics = await provider.get_delivery_metrics()
        assert metrics["total_attempts"] == 0.0


class TestControlPlaneProvider:
    """Tests for ControlPlaneProvider."""

    @pytest.fixture
    def provider(self):
        return ControlPlaneProvider(max_queue_size=100)

    @pytest.fixture
    def envelope(self):
        return make_envelope(notification_id="notif-1", priority=NotificationPriority.P0)

    @pytest.fixture
    def recipient(self):
        return make_recipient()

    async def test_deliver_queues(self, provider, envelope, recipient):
        attempt = await provider.deliver(envelope, recipient, attempt=1)
        assert attempt.status == "success"
        assert attempt.response_data["queued"] is True

    async def test_get_notifications(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        notifications = await provider.get_notifications(limit=10)
        assert len(notifications) == 1
        assert notifications[0]["envelope"]["notification_id"] == "notif-1"

    async def test_get_notifications_with_filters(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)

        # Filter by priority
        notifications = await provider.get_notifications(priority="P0", limit=10)
        assert len(notifications) == 1

        notifications = await provider.get_notifications(priority="P1", limit=10)
        assert len(notifications) == 0

        # Filter by account
        notifications = await provider.get_notifications(account_id="fixture-account", limit=10)
        assert len(notifications) == 1

        notifications = await provider.get_notifications(account_id="other-account", limit=10)
        assert len(notifications) == 0

    async def test_acknowledge(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        notifications = await provider.get_notifications(limit=10)
        notif_id = notifications[0]["id"]

        result = await provider.acknowledge_notification(notif_id)
        assert result is True

        # Should be marked acknowledged
        notifications = await provider.get_notifications(unacknowledged_only=True, limit=10)
        assert len(notifications) == 0

    async def test_queue_stats(self, provider, envelope, recipient):
        await provider.deliver(envelope, recipient, attempt=1)
        stats = await provider.get_queue_stats()
        assert stats["total"] == 1
        assert stats["active"] == 1
        assert stats["by_priority"]["P0"] == 1
        assert stats["unacknowledged"] == 1

    async def test_max_queue_size(self, provider, recipient):
        # Fill queue beyond max
        for i in range(150):
            env = make_envelope(notification_id=f"notif-{i}")
            await provider.deliver(env, recipient, attempt=1)

        stats = await provider.get_queue_stats()
        assert stats["total"] == 100  # Max queue size
        assert stats["active"] == 100

    async def test_clear_expired(self, provider):
        # Manually add expired notification
        provider._queue.append(
            {
                "id": "expired-1",
                "envelope": {},
                "expires_at": (datetime.now(UTC).timestamp() - 100),
                "acknowledged": False,
            }
        )
        provider._queue.append(
            {
                "id": "active-1",
                "envelope": {},
                "expires_at": (datetime.now(UTC).timestamp() + 100),
                "acknowledged": False,
            }
        )

        removed = provider.clear_expired()
        assert removed == 1
        stats = await provider.get_queue_stats()
        assert stats["total"] == 1
