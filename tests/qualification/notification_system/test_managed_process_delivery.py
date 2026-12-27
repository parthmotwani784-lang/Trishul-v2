"""Genuine manager/routing/SQLite/provider tests through the process boundary."""

import asyncio

import pytest

from trishul.notification_system.contracts.notification import NotificationEvent
from trishul.notification_system.contracts.routing import AccountRoutingPolicy, RecipientConfig
from trishul.notification_system.contracts.types import (
    DeliveryProvider,
    NotificationCategory,
    NotificationPriority,
)
from trishul.notification_system.providers.config import (
    SmtpEmailProviderConfig,
    TelegramProviderConfig,
    WebhookProviderConfig,
)
from trishul.notification_system.providers.credentials import SyntheticCredentialResolver
from trishul.notification_system.providers.smtp_email import SmtpEmailProvider
from trishul.notification_system.providers.telegram import TelegramProvider
from trishul.notification_system.providers.webhook import WebhookProvider
from trishul.notification_system.services.manager import NotificationManager
from trishul.notification_system.services.sqlite_persistence import SQLiteNotificationPersistence

from .worker_fixtures import synthetic_provider


class SyntheticTelegram(TelegramProvider):
    stage = None
    effect = None

    def worker_spec(self):
        result = super().worker_spec()
        result.update(runner=synthetic_provider, stage=self.stage, effect=self.effect)
        return result


class SyntheticWebhook(WebhookProvider):
    stage = None
    effect = None

    def worker_spec(self):
        result = super().worker_spec()
        result.update(runner=synthetic_provider, stage=self.stage, effect=self.effect)
        return result


class SyntheticSmtp(SmtpEmailProvider):
    stage = None
    effect = None

    def worker_spec(self):
        result = super().worker_spec()
        result.update(runner=synthetic_provider, stage=self.stage, effect=self.effect)
        return result


async def manager_fixture(tmp_path, clock, provider, existing=False):
    store = SQLiteNotificationPersistence(tmp_path / "synthetic.sqlite", clock=clock)
    manager = NotificationManager(
        clock, persistence=store, providers={provider.provider_type: provider}
    )
    address = (
        "12345"
        if provider.provider_type == DeliveryProvider.TELEGRAM
        else "https://alerts.example.test/hook"
    )
    if provider.provider_type == DeliveryProvider.EMAIL:
        address = "synthetic@example.test"
    await manager.set_recipient(
        RecipientConfig(
            schema_version=1,
            recipient_id="recipient",
            provider=provider.provider_type,
            address=address,
        )
    )
    await manager.set_account_policy(
        AccountRoutingPolicy(
            schema_version=1,
            policy_id="policy",
            account_id="synthetic",
            default_providers=[provider.provider_type],
            recipients=["recipient"],
        )
    )
    manager._dispatch._default_timeout = 5.0
    event = NotificationEvent(
        schema_version=1,
        kind="notification_event",
        source_module="qualification",
        source_event_id="process-event",
        event_category=NotificationCategory.GUARDIAN_VETO,
        priority=NotificationPriority.P0,
        title="Synthetic",
        message="Synthetic offline event",
        account_id="synthetic",
    )
    if not existing:
        assert await manager.notify(event) == "accepted"
    return manager, store


def telegram():
    return SyntheticTelegram(
        credential_resolver=SyntheticCredentialResolver({"token": "synthetic-only"}),
        config=TelegramProviderConfig(enabled=True, bot_token_reference="token", chat_id="12345"),
    )


async def test_native_telegram_through_manager_dispatch_and_sqlite(tmp_path, mock_clock):
    provider = telegram()
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    try:
        assert await manager.drain_once() == 1
        row = await store.read_outbox_by_notification_id("process-event")
        assert row.status == "delivered"
        assert row.recipient_status == {"recipient": "success"}
        assert (await provider.get_delivery_metrics())["total_delivered"] == 1
    finally:
        await manager.stop()


@pytest.mark.parametrize("stage", ["credential", "connect", "dns", "tls", "send", "ack"])
async def test_deadlines_terminate_before_durable_ownership_release(tmp_path, mock_clock, stage):
    provider = SyntheticWebhook(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
    )
    provider.stage = stage
    effect = tmp_path / "synthetic-effect.txt"
    provider.effect = str(effect)
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    manager._dispatch._default_timeout = 1.5
    try:
        await manager.drain_once()
        row = await store.read_outbox_by_notification_id("process-event")
        assert row.status == "dead_letter"
        assert row.recipient_status == {"recipient": "unknown"}
        assert not manager._dispatch._worker_supervisor._active
        assert effect.exists() == (stage == "ack")
        mock_clock.advance(301)
        assert await manager.drain_once() == 0
        assert len(row.attempts) == 1
    finally:
        await manager.stop()


async def test_webhook_acceptance_survives_blocked_cleanup(tmp_path, mock_clock):
    provider = SyntheticWebhook(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
    )
    provider.stage = "cleanup"
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    manager._dispatch._default_timeout = 1.5
    try:
        await manager.drain_once()
        assert (await store.read_outbox_by_notification_id("process-event")).status == "delivered"
        assert (await provider.get_delivery_metrics())["total_delivered"] == 1
    finally:
        await manager.stop()


async def test_unmanaged_public_provider_cannot_transmit(tmp_path):
    from trishul.notification_system.ports.provider import ProviderConfigurationError

    from .test_nd_v_counterexamples import envelope, recipient

    with pytest.raises(ProviderConfigurationError):
        await telegram().deliver(
            envelope(), recipient(DeliveryProvider.TELEGRAM, "12345"), attempt=1
        )


async def test_native_smtp_through_manager_dispatch_and_sqlite(tmp_path, mock_clock):
    provider = SyntheticSmtp(
        credential_resolver=SyntheticCredentialResolver(),
        config=SmtpEmailProviderConfig(
            enabled=True, host="smtp.example.test", sender_address="sender@example.test"
        ),
    )
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    try:
        assert await manager.drain_once() == 1
        row = await store.read_outbox_by_notification_id("process-event")
        assert row.status == "delivered" and row.attempts[0].status == "success"
        assert provider._delivered == 1
    finally:
        await manager.stop()


async def test_live_guard_blocks_expired_lease_recovery_and_shutdown_terminates(
    tmp_path, mock_clock
):
    provider = telegram()
    provider.stage = "ack"
    effect = tmp_path / "effect.txt"
    provider.effect = str(effect)
    first, store = await manager_fixture(tmp_path, mock_clock, provider)
    first._dispatch._default_timeout = 10
    second, other = await manager_fixture(tmp_path, mock_clock, telegram(), existing=True)
    task = asyncio.create_task(first.drain_once())
    try:
        for _ in range(300):
            if effect.exists():
                break
            await asyncio.sleep(0.01)
        assert effect.exists()
        mock_clock.advance(301)
        assert await second.drain_once() == 0
        assert (await other.read_outbox_by_notification_id("process-event")).status == "dispatching"
        await first.stop()
        await task
        assert await second.drain_once() == 1
        row = await other.read_outbox_by_notification_id("process-event")
        assert row.recipient_status == {"recipient": "unknown"} and len(row.attempts) == 1
    finally:
        await first.stop()
        await second.stop()


async def test_stale_claim_cannot_authorize_worker(tmp_path, mock_clock):
    from dataclasses import replace
    from uuid import uuid4

    from trishul.notification_system.contracts.types import DeliveryAttempt
    from trishul.notification_system.contracts.worker import WorkerBinding
    from trishul.notification_system.services.process_ownership import ownership_scope

    manager, store = await manager_fixture(tmp_path, mock_clock, telegram())
    try:
        row = await store.read_outbox_by_notification_id("process-event")
        claim = await store.claim_outbox(row.outbox_id)
        attempt = DeliveryAttempt(
            schema_version=1,
            attempt_id="bound-attempt",
            notification_id=row.notification_id,
            recipient="recipient",
            provider=DeliveryProvider.TELEGRAM,
            attempted_at=mock_clock.now_utc(),
        )
        assert await store.save_claimed(claim.model_copy(update={"attempts": [attempt]}))
        binding = WorkerBinding(
            uuid4().hex,
            ownership_scope(),
            row.notification_id,
            "recipient",
            "telegram",
            attempt.attempt_id,
            1,
            row.outbox_id,
            claim.dispatch_token,
        )
        assert await store.prepare_worker(binding)
        assert not await store.permit_worker(replace(binding, claim_token="stale-token"))
        assert not await store.accept_worker(
            replace(binding, claim_token="stale-token"), {"status": 200}
        )
        assert not await store.finish_worker(
            replace(binding, claim_token="stale-token"), quiescent=True
        )
        assert await store.finish_worker(binding, quiescent=False)
        assert (await manager.get_health())["worker_lifecycle"] == "blocked"
        restarted, _ = await manager_fixture(tmp_path, mock_clock, telegram(), existing=True)
        try:
            health = await restarted.get_health()
            assert health["healthy"] is False and health["quarantined_operations"] == 1
        finally:
            await restarted.stop()
        assert await store.finish_worker(binding, quiescent=True)
    finally:
        await manager.stop()


async def test_nonmutating_health_uses_bounded_process_and_sends_no_notification(tmp_path):
    provider = SyntheticWebhook(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
    )
    effect = tmp_path / "health-effect.txt"
    provider.effect = str(effect)
    try:
        assert await provider.health_check()
        assert not effect.exists()
        assert (await provider.get_delivery_metrics())["total_delivered"] == 0
    finally:
        assert await provider.close_health()


@pytest.mark.parametrize("entry", ["immediate", "retry", "priority_batch"])
async def test_all_managed_entrypoints_use_one_durable_operation(tmp_path, mock_clock, entry):
    provider = telegram()
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    try:
        row = await store.read_outbox_by_notification_id("process-event")
        resolution = await manager._routing.resolve_routing(row.envelope, now=mock_clock.now_utc())
        if entry == "immediate":
            assert await manager.dispatch_now(row.envelope, resolution) == "delivered"
        elif entry == "retry":
            assert (
                await manager._dispatch.retry_failed(row.notification_id, attempt=99) == "delivered"
            )
        else:
            assert await manager._dispatch.dispatch_priority_batch(
                [row.envelope], [resolution], priority="P0"
            ) == ["delivered"]
        assert await manager.drain_once() == 0
        assert provider._delivered == 1
        assert len((await store.read_outbox(row.outbox_id)).attempts) == 1
    finally:
        await manager.stop()


async def test_legitimate_multi_recipient_routes_use_distinct_bound_workers(tmp_path, mock_clock):
    provider = telegram()
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    try:
        await manager.set_recipient(
            RecipientConfig(
                schema_version=1,
                recipient_id="second-recipient",
                provider=DeliveryProvider.TELEGRAM,
                address="67890",
            )
        )
        await manager.drain_once()
        row = await store.read_outbox_by_notification_id("process-event")
        assert row.status == "delivered"
        assert row.recipient_status == {"recipient": "success", "second-recipient": "success"}
        assert len({attempt.attempt_id for attempt in row.attempts}) == 2
        assert provider._delivered == 2
    finally:
        await manager.stop()


async def test_durable_acceptance_survives_lost_persistence_callback_ack(tmp_path, mock_clock):
    provider = telegram()
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    original = store.accept_worker

    async def lose_ack(binding, evidence):
        assert await original(binding, evidence)
        raise OSError("synthetic lost acknowledgement after durable acceptance")

    store.accept_worker = lose_ack
    try:
        await manager.drain_once()
        row = await store.read_outbox_by_notification_id("process-event")
        assert row.status == "delivered"
        assert row.recipient_status == {"recipient": "success"}
        assert row.attempts[0].status == "success"
        assert provider._delivered == 1 and provider._unknowns == 0
    finally:
        await manager.stop()


async def test_cancelled_before_drain_starts_has_no_worker_or_attempt(tmp_path, mock_clock):
    provider = telegram()
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    try:
        task = asyncio.create_task(manager.drain_once())
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        row = await store.read_outbox_by_notification_id("process-event")
        assert row.status == "pending" and row.attempts == []
        assert provider._delivered == 0 and not manager._dispatch._worker_supervisor._active
    finally:
        await manager.stop()


async def test_cancellation_during_partial_native_transmission_stops_worker_before_return(
    tmp_path, mock_clock
):
    provider = telegram()
    provider.stage = "partial_send"
    effect = tmp_path / "partial-effect.txt"
    provider.effect = str(effect)
    manager, store = await manager_fixture(tmp_path, mock_clock, provider)
    task = asyncio.create_task(manager.drain_once())
    try:
        for _ in range(300):
            if effect.exists():
                break
            await asyncio.sleep(0.01)
        assert effect.exists()
        task.cancel()
        await asyncio.wait_for(task, 4)
        row = await store.read_outbox_by_notification_id("process-event")
        assert row.status == "dead_letter" and row.recipient_status == {"recipient": "unknown"}
        assert len(row.attempts) == 1 and provider._unknowns == 1
        assert not manager._dispatch._worker_supervisor._active
        mock_clock.advance(301)
        assert await manager.drain_once() == 0
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await manager.stop()


async def test_blocked_health_does_not_block_loop_or_send_notification(tmp_path):
    provider = SyntheticWebhook(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
    )
    provider.stage = "tls"
    effect = tmp_path / "blocked-health-effect.txt"
    provider.effect = str(effect)
    task = asyncio.create_task(provider.health_check())
    ticks = 0
    try:
        while not task.done():
            await asyncio.sleep(0.02)
            ticks += 1
            assert ticks < 500, "health did not finish its operation/termination policy"
        assert await task is False
        assert ticks > 2 and not effect.exists()
        assert not provider._health_supervisor._active
        assert (await provider.get_delivery_metrics())["healthy"] == 0
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert await provider.close_health()
