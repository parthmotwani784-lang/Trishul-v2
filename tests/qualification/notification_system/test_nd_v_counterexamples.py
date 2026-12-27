"""Unresolved ND-V safety invariants; failures are retained, never xfailed.

Native HTTPConnection/HTTPSConnection and HTTPResponse execute against synthetic
socket bytes. No external traffic, credentials or provider-method substitution.
Run explicitly while this review gate is blocked; see the independent audit.
"""

from __future__ import annotations

import asyncio
import io
import json
import socket
import ssl
import threading
import traceback
from datetime import UTC, datetime

import pytest

from trishul.notification_system.contracts.notification import (
    NotificationEnvelope,
    NotificationEvent,
    NotificationPayload,
)
from trishul.notification_system.contracts.routing import AccountRoutingPolicy, RecipientConfig
from trishul.notification_system.contracts.types import (
    DeliveryProvider,
    NotificationCategory,
    NotificationPriority,
)
from trishul.notification_system.ports.provider import ProviderConfigurationError
from trishul.notification_system.providers.config import (
    TelegramProviderConfig,
    WebhookProviderConfig,
)
from trishul.notification_system.providers.credentials import SyntheticCredentialResolver
from trishul.notification_system.providers.telegram import TelegramProvider
from trishul.notification_system.providers.webhook import WebhookProvider, _ResolvedDestination
from trishul.notification_system.services.manager import NotificationManager
from trishul.notification_system.services.sqlite_persistence import SQLiteNotificationPersistence

NOW = datetime(2026, 1, 1, tzinfo=UTC)
ENDPOINT = "https://1.1.1.1/hook"


def envelope(priority="P3"):
    return NotificationEnvelope(
        schema_version=1,
        kind="notification_envelope",
        environment="offline",
        producer_id="qualification",
        notification_id="qualification-event",
        correlation_id="qualification-correlation",
        causation_id=None,
        event_at=NOW,
        received_at=NOW,
        payload=NotificationPayload(
            schema_version=1,
            kind="notification_payload",
            notification_id="qualification-event",
            source_event_id="qualification-event",
            correlation_id="qualification-correlation",
            causation_id=None,
            source_module="qualification",
            event_category=NotificationCategory.GUARDIAN_VETO,
            priority=NotificationPriority(priority),
            event_timestamp=NOW,
            created_at=NOW,
            title="Synthetic Guardian alert",
            message="Synthetic offline notification",
        ),
    )


def recipient(provider=DeliveryProvider.WEBHOOK, address=ENDPOINT):
    return RecipientConfig(
        schema_version=1, recipient_id="synthetic-recipient", provider=provider, address=address
    )


class BodyBuffer(io.BytesIO):
    def __init__(self, content, error=None):
        super().__init__(content)
        self.error = error

    def read(self, size=-1):
        if self.error:
            raise self.error
        return super().read(size)


class Wire:
    def __init__(self):
        self.status = 200
        self.body = b'{"ok":true,"result":{"message_id":7,"chat":{"id":12345}}}'
        self.body_error = None
        self.gate = False
        self.entered = threading.Event()
        self.release = threading.Event()
        self.closed = threading.Event()
        self.sent = []
        self.addresses = []
        self.sni = []
        self.contexts = []
        self.timeouts = []
        self.connections = 0

    def settimeout(self, value):
        self.timeouts.append(value)

    def setsockopt(self, *args):
        pass

    def sendall(self, data):
        if self.gate:
            self.entered.set()
            if not self.release.wait(5):
                raise TimeoutError("synthetic fixture cleanup bound")
        self.sent.append(bytes(data))

    def makefile(self, *args, **kwargs):
        headers = (
            f"HTTP/1.1 {self.status} Synthetic\r\n"
            f"Content-Length: {len(self.body)}\r\nConnection: close\r\n\r\n"
        ).encode()
        return BodyBuffer(headers + self.body, self.body_error)

    def close(self):
        self.closed.set()


@pytest.fixture
def wire(monkeypatch):
    wire = Wire()

    def create(address, timeout=None, *args, **kwargs):
        wire.addresses.append(address)
        wire.connections += 1
        return wire

    def tls(context, sock, *, server_hostname=None, **kwargs):
        assert context.check_hostname
        assert context.verify_mode == ssl.CERT_REQUIRED
        wire.sni.append(server_hostname)
        wire.contexts.append(context)
        return sock

    monkeypatch.setattr(socket, "create_connection", create)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))
        ],
    )

    # Native provider connection paths use the replaced factory. Do not replace
    # socket.socket.connect: Windows asyncio uses it for its internal wake pipe.
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", tls)
    yield wire
    wire.release.set()


def webhook(**kwargs):
    return WebhookProvider(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint=ENDPOINT, **kwargs),
    )


def telegram():
    return TelegramProvider(
        credential_resolver=SyntheticCredentialResolver({"synthetic-reference": "synthetic-token"}),
        config=TelegramProviderConfig(
            enabled=True, bot_token_reference="synthetic-reference", chat_id="12345"
        ),
    )


def test_nd_v01_valid_dns_hostname_is_accepted(wire):
    provider = WebhookProvider(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
    )
    assert provider._destination.ip == "1.1.1.1"


async def test_nd_v02_p0_guardian_alert_passes_p3_threshold(wire):
    receipt = await webhook().deliver(envelope("P0"), recipient(), attempt=1)
    assert receipt.status == "success"


async def test_nd_v03_confirmed_200_survives_body_timeout(wire):
    wire.body_error = TimeoutError("synthetic body timeout after HTTP acceptance")
    receipt = await webhook().deliver(envelope(), recipient(), attempt=1)
    assert receipt.status == "success"


@pytest.mark.parametrize(
    "address",
    [
        "http://1.1.1.1/hook",
        "https://1.1.1.1:444/hook",
        "https://1.1.1.1/other",
        ENDPOINT + "?other=1",
    ],
)
async def test_nd_v04_full_destination_mismatch_rejected(wire, address):
    with pytest.raises(ProviderConfigurationError):
        await webhook().deliver(envelope(), recipient(address=address), attempt=1)
    assert wire.sent == []


@pytest.mark.parametrize("address", ["192.0.2.1", "198.51.100.1", "203.0.113.1", "ff02::1"])
def test_nd_v05_nonpublic_destination_is_blocked(address):
    from trishul.notification_system.providers.webhook import _is_private_ip

    assert _is_private_ip(address)


def test_nd_v05_tls_failure_closes_partial_socket(wire, monkeypatch):
    def reject(*args, **kwargs):
        raise ssl.SSLError("synthetic certificate failure")

    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", reject)
    with pytest.raises(ssl.SSLError):
        _ResolvedDestination("alerts.example.test", 443, "/hook", "1.1.1.1").connect(1)
    assert wire.closed.is_set(), "raw socket leaked when TLS wrapping failed"


def test_nd_v06_constructor_traceback_does_not_expose_secret():
    class Resolver:
        def resolve(self, reference):
            raise ValueError("synthetic-credential-canary")

    with pytest.raises(ProviderConfigurationError) as caught:
        TelegramProvider(credential_resolver=Resolver(), bot_token_reference="synthetic-reference")
    diagnostic = "".join(traceback.format_exception(caught.value))
    assert "synthetic-credential-canary" not in diagnostic


async def test_nd_v07_incomplete_ack_does_not_confirm_acceptance(wire):
    wire.body = b'{"ok":true}'
    with pytest.raises(RuntimeError):
        await telegram().deliver(
            envelope(), recipient(DeliveryProvider.TELEGRAM, "12345"), attempt=1
        )


async def test_nd_v08_one_503_counts_one_unknown(wire):
    wire.status = 503
    provider = webhook()
    with pytest.raises(RuntimeError):
        await provider.deliver(envelope(), recipient(), attempt=1)
    assert provider._unknowns == 1
    assert (await provider.get_delivery_metrics())["total_unknowns"] == 1


async def configure_manager(store, mock_clock, provider):
    manager = NotificationManager(
        mock_clock, persistence=store, providers={DeliveryProvider.TELEGRAM: provider}
    )
    await manager.set_recipient(recipient(DeliveryProvider.TELEGRAM, "12345"))
    await manager.set_account_policy(
        AccountRoutingPolicy(
            schema_version=1,
            policy_id="synthetic-policy",
            account_id="synthetic-account",
            default_providers=[DeliveryProvider.TELEGRAM],
            recipients=["synthetic-recipient"],
        )
    )
    return manager


async def start_gated_delivery(tmp_path, mock_clock, wire, *, timeout):
    store = SQLiteNotificationPersistence(tmp_path / "synthetic.sqlite", clock=mock_clock)
    manager = await configure_manager(store, mock_clock, telegram())
    manager._dispatch._default_timeout = timeout
    event = NotificationEvent(
        schema_version=1,
        kind="notification_event",
        source_module="qualification",
        source_event_id="ownership-event",
        event_category=NotificationCategory.GUARDIAN_VETO,
        priority=NotificationPriority.P0,
        title="Synthetic ownership test",
        message="Synthetic offline notification",
        account_id="synthetic-account",
    )
    assert await manager.notify(event) == "accepted"
    wire.gate = True
    task = asyncio.create_task(manager.drain_once())
    if not await asyncio.to_thread(wire.entered.wait, 2):
        wire.release.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await manager.stop()
        pytest.fail("native HTTP send was not reached")
    return manager, store, task


async def finish(manager, task, wire):
    wire.release.set()
    if not task.done():
        task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert await asyncio.to_thread(wire.closed.wait, 2), "synthetic worker did not close"
    await manager.stop()


async def test_nd_v09_timeout_retains_claim_until_worker_cannot_send(tmp_path, mock_clock, wire):
    manager, store, task = await start_gated_delivery(tmp_path, mock_clock, wire, timeout=0.1)
    try:
        assert await asyncio.wait_for(task, 2) == 1
        row = await store.read_outbox_by_notification_id("ownership-event")
        assert wire.sent == [] and not wire.closed.is_set()
        assert row.status == "dispatching", (
            "dispatch finalized ownership while the native HTTP worker can still transmit"
        )
    finally:
        await finish(manager, task, wire)


async def test_nd_v09_cancelled_worker_cannot_send_after_recovery(tmp_path, mock_clock, wire):
    manager, store, task = await start_gated_delivery(tmp_path, mock_clock, wire, timeout=10)
    competitor = None
    try:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert wire.sent == []
        mock_clock.advance(301)
        second = SQLiteNotificationPersistence(store.db_path, clock=mock_clock)
        competitor = await configure_manager(second, mock_clock, telegram())
        assert await competitor.drain_once() == 1
        row = await second.read_outbox_by_notification_id("ownership-event")
        assert row.recipient_status["synthetic-recipient"] == "unknown"
        assert wire.connections == 1, "recovery must not submit a second external request"
        wire.release.set()
        assert await asyncio.to_thread(wire.closed.wait, 2)
        assert wire.sent == [], "cancelled original worker transmitted after recovery finalized"
    finally:
        await finish(manager, task, wire)
        if competitor:
            await competitor.stop()


async def test_control_native_pinned_webhook_preserves_tls_and_host(wire):
    receipt = await webhook().deliver(envelope(), recipient(), attempt=1)
    assert receipt.status == "success"
    assert wire.addresses == [("1.1.1.1", 443)]
    assert wire.sni == ["1.1.1.1"]
    assert b"Host: 1.1.1.1\r\n" in b"".join(wire.sent)


async def test_control_native_telegram_correlated_ack(wire):
    receipt = await telegram().deliver(
        envelope(), recipient(DeliveryProvider.TELEGRAM, "12345"), attempt=1
    )
    assert receipt.status == "success"
    assert receipt.response_data["message_id"] == 7
    assert json.loads(wire.body)["result"]["chat"]["id"] == 12345
