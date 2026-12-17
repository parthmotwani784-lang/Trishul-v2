"""Cross-connection claims, bounded recipient retries and unknown receipt recovery."""

import asyncio

from trishul.notification_system.contracts.notification import NotificationEvent
from trishul.notification_system.contracts.routing import RecipientConfig
from trishul.notification_system.contracts.types import (
    DeliveryAttempt,
    DeliveryProvider,
    NotificationCategory,
    NotificationPriority,
    RetryPolicy,
)
from trishul.notification_system.providers.in_memory import InMemoryProvider
from trishul.notification_system.services.manager import NotificationManager
from trishul.notification_system.services.sqlite_persistence import SQLiteNotificationPersistence


class MixedProvider(InMemoryProvider):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def deliver(self, envelope, recipient, *, attempt, timeout_seconds):
        self.calls.append((recipient.recipient_id, attempt))
        receipt = await super().deliver(
            envelope, recipient, attempt=attempt, timeout_seconds=timeout_seconds
        )
        if recipient.recipient_id == "failed-recipient":
            return receipt.model_copy(update={"status": "failed", "retryable": True})
        return receipt


async def config(store, clock, provider):
    manager = NotificationManager(
        clock, persistence=store, providers={DeliveryProvider.IN_MEMORY: provider}
    )
    for key in ("successful-recipient", "failed-recipient"):
        await manager.set_recipient(
            RecipientConfig(
                schema_version=1, recipient_id=key, provider=DeliveryProvider.IN_MEMORY, address=key
            )
        )
    return manager


def event(identity):
    return NotificationEvent(
        schema_version=1,
        kind="notification_event",
        source_module="fixture",
        source_event_id=identity,
        event_category=NotificationCategory.EXECUTION_RECONCILED,
        priority=NotificationPriority.P2,
        title="Fixture receipt",
        message="Reconciled",
        retry_policy=RetryPolicy(max_attempts=2, base_delay_seconds=1.0, jitter_factor=0.0),
    )


async def test_competing_workers_and_restart_preserve_per_recipient_results(tmp_path, mock_clock):
    path = tmp_path / "notifications.sqlite"
    provider = MixedProvider()
    first = SQLiteNotificationPersistence(path, clock=mock_clock)
    second = SQLiteNotificationPersistence(path, clock=mock_clock)
    one = await config(first, mock_clock, provider)
    two = await config(second, mock_clock, provider)
    try:
        assert await one.notify(event("receipt-1")) == "accepted"
        await second.get_queue_depth()
        assert sum(await asyncio.gather(one.drain_once(), two.drain_once())) == 1
        row = await first.read_outbox_by_notification_id("receipt-1")
        assert row.status == "failed"
        assert row.recipient_status == {
            "successful-recipient": "success",
            "failed-recipient": "failed",
        }
        assert await two.drain_once() == 0
    finally:
        await one.stop()
        await two.stop()
    mock_clock.advance(2)
    reopened = SQLiteNotificationPersistence(path, clock=mock_clock)
    manager = await config(reopened, mock_clock, provider)
    try:
        assert await manager.drain_once() == 1
        row = await reopened.read_outbox_by_notification_id("receipt-1")
        assert row.status == "dead_letter"
        assert row.recipient_status["successful-recipient"] == "success"
        assert len(row.attempts) == 3
        assert sorted(provider.calls) == [
            ("failed-recipient", 1),
            ("failed-recipient", 2),
            ("successful-recipient", 1),
        ]
        assert await reopened.get_dead_letter(row.outbox_id) is not None
    finally:
        await manager.stop()


async def test_expired_claim_fences_original_and_unknown_effect_is_not_resent(tmp_path, mock_clock):
    path = tmp_path / "notifications.sqlite"
    provider = MixedProvider()
    first = SQLiteNotificationPersistence(path, clock=mock_clock)
    second = SQLiteNotificationPersistence(path, clock=mock_clock)
    one = await config(first, mock_clock, provider)
    two = await config(second, mock_clock, provider)
    try:
        assert await one.notify(event("receipt-2")) == "accepted"
        row = await first.read_outbox_by_notification_id("receipt-2")
        original = await first.claim_outbox(row.outbox_id)
        assert await second.claim_outbox(row.outbox_id) is None
        intent = DeliveryAttempt(
            attempt_id="prior-attempt",
            notification_id=row.notification_id,
            provider=DeliveryProvider.IN_MEMORY,
            recipient="successful-recipient",
            attempted_at=mock_clock.now_utc(),
        )
        assert await first.save_claimed(
            original.model_copy(
                update={
                    "attempts": [intent],
                    "recipient_status": {"successful-recipient": "pending"},
                }
            )
        )
        mock_clock.advance(301)
        assert not await first.save_claimed(original.model_copy(update={"status": "delivered"}))
        assert await two.drain_once() == 1
        row = await second.read_outbox_by_notification_id("receipt-2")
        assert row.status == "dead_letter"
        assert row.recipient_status["successful-recipient"] == "unknown"
        assert provider.calls == []
    finally:
        await one.stop()
        await two.stop()


async def test_failed_retry_expires_without_resubmitting_or_erasing_recipient_history(
    tmp_path, mock_clock
):
    from datetime import timedelta

    store = SQLiteNotificationPersistence(tmp_path / "expiry.sqlite", clock=mock_clock)
    provider = MixedProvider()
    manager = await config(store, mock_clock, provider)
    try:
        assert await manager.notify(event("expiry")) == "accepted"
        original = await store.read_outbox_by_notification_id("expiry")
        assert (
            await store.update_outbox(
                original.model_copy(
                    update={
                        "expires_at": mock_clock.now_utc() + timedelta(seconds=1),
                    }
                )
            )
            == "updated"
        )
        assert await manager.drain_once() == 1
        retry = await store.read_outbox_by_notification_id("expiry")
        assert retry.status == "failed"
        mock_clock.advance(1)
        assert await manager.drain_once() == 0
        expired = await store.read_outbox_by_notification_id("expiry")
        assert expired.status == "expired"
        assert expired.recipient_status == retry.recipient_status
        assert expired.attempts == retry.attempts
        assert len(provider.calls) == 2
    finally:
        await manager.stop()


async def test_active_worker_cannot_be_cancelled_by_another_manager(tmp_path, mock_clock):
    path = tmp_path / "claimed.sqlite"
    first = SQLiteNotificationPersistence(path, clock=mock_clock)
    second = SQLiteNotificationPersistence(path, clock=mock_clock)
    manager = await config(first, mock_clock, MixedProvider())
    competitor = await config(second, mock_clock, MixedProvider())
    try:
        assert await manager.notify(event("cancel")) == "accepted"
        row = await first.read_outbox_by_notification_id("cancel")
        claim = await first.claim_outbox(row.outbox_id)
        assert claim is not None
        assert not await competitor._dispatch.cancel_dispatch("cancel", reason="synthetic")
        assert (await first.read_outbox_by_notification_id("cancel")).status == "dispatching"
    finally:
        await manager.stop()
        await competitor.stop()
