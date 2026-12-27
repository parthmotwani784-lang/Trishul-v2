"""ND-V01–V08 equivalents against the private isolated protocol operations.

Historical counterexamples are unchanged. Lifecycle equivalents live in the
actual subprocess/manager suites instead of reusing their thread monkeypatches.
"""

import asyncio
import socket
import ssl
import traceback

import pytest

from trishul.notification_system.contracts.types import DeliveryProvider, NotificationCategory
from trishul.notification_system.ports.provider import ProviderConfigurationError
from trishul.notification_system.providers.config import (
    SmtpEmailProviderConfig,
    TelegramProviderConfig,
    WebhookProviderConfig,
)
from trishul.notification_system.providers.credentials import SyntheticCredentialResolver
from trishul.notification_system.providers.external import validate_filters
from trishul.notification_system.providers.smtp_email import SmtpEmailProvider
from trishul.notification_system.providers.telegram import TelegramProvider
from trishul.notification_system.providers.webhook import (
    WebhookProvider,
    _is_private_ip,
    _ResolvedDestination,
)

from .test_nd_v_counterexamples import ENDPOINT, envelope, recipient, telegram, webhook
from .test_nd_v_counterexamples import wire as wire


async def test_v01_real_dns_hostname_and_native_pinning(wire):
    provider = WebhookProvider(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint="https://alerts.example.test/hook"),
    )
    result = await provider._deliver_raw(
        envelope(), recipient(address="https://alerts.example.test/hook"), attempt=1
    )
    assert result.status == "success"
    assert wire.addresses == [("1.1.1.1", 443)] and wire.sni == ["alerts.example.test"]
    assert b"Host: alerts.example.test\r\n" in b"".join(wire.sent)


async def test_v01_public_ipv6_is_pinned_and_preserves_literal_identity(wire, monkeypatch):
    address = "2606:4700:4700::1111"
    endpoint = f"https://[{address}]/hook"
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (address, 443, 0, 0))
        ],
    )
    provider = WebhookProvider(
        credential_resolver=SyntheticCredentialResolver(),
        config=WebhookProviderConfig(enabled=True, endpoint=endpoint),
    )
    assert (
        await provider._deliver_raw(envelope(), recipient(address=endpoint), attempt=1)
    ).status == "success"
    assert wire.addresses == [(address, 443)] and wire.sni == [address]
    assert f"Host: [{address}]\r\n".encode() in b"".join(wire.sent)


@pytest.mark.parametrize("port", [0, 65536])
def test_v04_invalid_ports_fail_closed(port):
    with pytest.raises(ProviderConfigurationError):
        WebhookProvider(
            credential_resolver=SyntheticCredentialResolver(),
            config=WebhookProviderConfig(enabled=True, endpoint=f"https://1.1.1.1:{port}/hook"),
        )


@pytest.mark.parametrize(
    "addresses", [["1.1.1.1", "127.0.0.1"], ["ff02::1"], ["192.0.2.1"], ["not-an-address"]]
)
async def test_v01_v05_every_dns_answer_must_be_safe(wire, monkeypatch, addresses):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)) for address in addresses
        ],
    )
    with pytest.raises(ProviderConfigurationError):
        await webhook()._deliver_raw(envelope(), recipient(), attempt=1)
    assert wire.sent == []


@pytest.mark.parametrize("provider_type", ["telegram", "email", "webhook"])
@pytest.mark.parametrize("minimum", ["P0", "P1", "P2", "P3", "P4"])
@pytest.mark.parametrize("priority", ["P0", "P1", "P2", "P3", "P4"])
def test_v02_full_priority_matrix(provider_type, minimum, priority):
    resolver = SyntheticCredentialResolver({"token": "synthetic"})
    if provider_type == "telegram":
        provider = TelegramProvider(
            credential_resolver=resolver,
            config=TelegramProviderConfig(
                enabled=True, bot_token_reference="token", min_severity=minimum
            ),
        )
    elif provider_type == "email":
        provider = SmtpEmailProvider(
            credential_resolver=resolver,
            config=SmtpEmailProviderConfig(
                enabled=True, host="smtp.example.test", min_severity=minimum
            ),
        )
    else:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(enabled=True, endpoint=ENDPOINT, min_severity=minimum),
        )
    target = recipient(
        DeliveryProvider(provider_type), "12345" if provider_type == "telegram" else ENDPOINT
    )
    if priority <= minimum:
        validate_filters(provider, envelope(priority), target)
    else:
        with pytest.raises(ProviderConfigurationError):
            validate_filters(provider, envelope(priority), target)


@pytest.mark.parametrize("provider_type", ["telegram", "email", "webhook"])
@pytest.mark.parametrize("category", list(NotificationCategory))
def test_v02_category_allowlist_for_all_contract_categories(category, provider_type):
    resolver = SyntheticCredentialResolver({"token": "synthetic"})
    categories = [NotificationCategory.GUARDIAN_VETO.value]
    if provider_type == "telegram":
        provider = TelegramProvider(
            credential_resolver=resolver,
            config=TelegramProviderConfig(
                enabled=True, bot_token_reference="token", categories=categories
            ),
        )
    elif provider_type == "email":
        provider = SmtpEmailProvider(
            credential_resolver=resolver,
            config=SmtpEmailProviderConfig(enabled=True, categories=categories),
        )
    else:
        provider = webhook(categories=categories)
    target = recipient(
        DeliveryProvider(provider_type), "12345" if provider_type == "telegram" else ENDPOINT
    )
    item = envelope("P0")
    item = item.model_copy(
        update={"payload": item.payload.model_copy(update={"event_category": category})}
    )
    if category == NotificationCategory.GUARDIAN_VETO:
        validate_filters(provider, item, target)
    else:
        with pytest.raises(ProviderConfigurationError):
            validate_filters(provider, item, target)


@pytest.mark.parametrize("body_error", [TimeoutError(), ConnectionResetError(), ValueError()])
async def test_v03_acceptance_preserved_after_status(wire, body_error):
    wire.body_error = body_error
    assert (await webhook()._deliver_raw(envelope(), recipient(), attempt=1)).status == "success"


@pytest.mark.parametrize(
    "address",
    [
        "http://1.1.1.1/hook",
        "https://1.1.1.1:444/hook",
        "https://1.1.1.1/other",
        ENDPOINT + "?a=1",
        ENDPOINT + "#fragment",
        "https://user:synthetic@1.1.1.1/hook",
    ],
)
async def test_v04_canonical_destination_rejected_before_credentials(wire, address):
    provider = webhook()

    class ForbiddenResolver:
        def resolve(self, reference):
            pytest.fail("credential retrieval must follow full destination authorization")

    provider._credential_resolver = ForbiddenResolver()
    provider._auth_credential_reference = "reference"
    with pytest.raises(ProviderConfigurationError):
        await provider._deliver_raw(envelope(), recipient(address=address), attempt=1)
    assert wire.sent == []


@pytest.mark.parametrize(
    "address",
    [
        "192.0.2.1",
        "198.51.100.1",
        "203.0.113.1",
        "ff02::1",
        "224.0.0.1",
        "::ffff:127.0.0.1",
        "64:ff9b::1",
        "100.64.0.1",
        "::",
        "::1",
        "2001:db8::1",
        "198.18.0.1",
    ],
)
def test_v05_special_use_rejected(address):
    assert _is_private_ip(address)


def test_v05_failed_tls_closes_raw_socket(wire, monkeypatch):
    def fail(*args, **kwargs):
        raise ssl.SSLCertVerificationError("synthetic certificate mismatch")

    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", fail)
    with pytest.raises(ssl.SSLCertVerificationError):
        _ResolvedDestination("alerts.example.test", 443, "/hook", "1.1.1.1").connect(1)
    assert wire.closed.is_set()


@pytest.mark.parametrize(
    "secret",
    ["x", "synthetic-secret", "c3ludGhldGlj", "https://user:synthetic@host/path?q=synthetic"],
)
async def test_v06_traceback_cause_metrics_are_redacted(wire, secret):
    provider = telegram()

    class BadResolver:
        def resolve(self, reference):
            raise ValueError(secret)

    provider._credential_resolver = BadResolver()
    with pytest.raises(ProviderConfigurationError) as caught:
        await provider._deliver_raw(
            envelope(), recipient(DeliveryProvider.TELEGRAM, "12345"), attempt=1
        )
    assert secret not in str(caught.value)
    # A one-letter value may occur in Python source/paths in any traceback;
    # instead verify no raw cause/context/original error is retained.
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert caught.value.original_error is None
    if len(secret) > 1:
        assert secret not in "".join(traceback.format_exception(caught.value))
    assert secret not in str(await provider.get_delivery_metrics())


@pytest.mark.parametrize(
    "body",
    [
        b'{"ok":true}',
        b'{"ok":true,"result":{"message_id":0,"chat":{"id":12345}}}',
        b'{"ok":true,"result":{"message_id":7,"chat":{"id":999}}}',
        b'{"ok":true,"result":{"message_id":true,"chat":{"id":12345}}}',
        b"not json",
    ],
)
async def test_v07_incomplete_or_uncorrelated_ack_is_unknown(wire, body):
    wire.body = body
    provider = telegram()
    with pytest.raises(RuntimeError):
        await provider._deliver_raw(
            envelope(), recipient(DeliveryProvider.TELEGRAM, "12345"), attempt=1
        )
    assert provider._delivered == 0 and provider._unknowns == 1


async def test_v08_concurrent_503_count_once_and_expose_unknown(wire):
    wire.status = 503
    provider = webhook()
    results = await asyncio.gather(
        *(provider._deliver_raw(envelope(), recipient(), attempt=i + 1) for i in range(8)),
        return_exceptions=True,
    )
    assert all(isinstance(result, RuntimeError) for result in results)
    metrics = await provider.get_delivery_metrics()
    assert metrics["total_unknowns"] == 8 and metrics["total_failures"] == 0
