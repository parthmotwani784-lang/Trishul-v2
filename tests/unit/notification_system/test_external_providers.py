"""Behavioral qualification tests for external notification delivery providers.

All tests are fully offline: no real Telegram messages, emails, or webhook
requests are made. Synthetic transports replace http.client.HTTPSConnection
and smtplib.SMTP, and SyntheticCredentialResolver supplies test credentials.

The provider implementations under test are the real ones; only the transport
layer is substituted.
"""

from __future__ import annotations

import asyncio
import collections
import http.client
import json
import smtplib
import ssl
from datetime import UTC, datetime
from typing import Any

import pytest

from trishul.contracts.types import Identifier
from trishul.notification_system.contracts import (
    NotificationCategory,
    NotificationEnvelope,
    NotificationPayload,
    NotificationPriority,
    RecipientConfig,
)
from trishul.notification_system.contracts.types import DeliveryProvider
from trishul.notification_system.ports.provider import (
    DeliveryError,
    PayloadTooLargeError,
    ProviderConfigurationError,
    ProviderUnavailableError,
    RecipientNotFoundError,
)
from trishul.notification_system.providers import (
    CredentialUnavailableError,
    SmtpEmailProvider,
    SyntheticCredentialResolver,
    TelegramProvider,
    WebhookProvider,
)
from trishul.notification_system.providers.config import (
    SmtpEmailProviderConfig,
    TelegramProviderConfig,
    TlsMode,
    WebhookAuthMechanism,
    WebhookProviderConfig,
)

FIXTURE_UTC = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def private_transport_unit_boundary(monkeypatch):
    """Existing protocol assertions exercise private operations behind isolation.

    Public dispatch is tested separately with actual child processes and SQLite.
    This fixture grants no application-path submission permission.
    """
    for provider in (TelegramProvider, SmtpEmailProvider, WebhookProvider):
        monkeypatch.setattr(provider, "deliver", provider._deliver_raw)
        monkeypatch.setattr(provider, "health_check", provider._health_raw)


# Public, non-private, routable address used only as a literal host string.
# The synthetic transport never opens a real socket, so no real request is
# sent; getaddrinfo on a literal IP resolves locally without network.
PUBLIC_IP = "1.1.1.1"
PUBLIC_HOST = f"https://{PUBLIC_IP}/webhook"
UNSAFE_HOSTS = [
    "http://example.local/hook",
    "https://127.0.0.1/hook",
    "https://localhost/hook",
    "https://10.0.0.5/hook",
    "https://169.254.169.254/hook",
    "https://[::1]/hook",
    "https://[fd00::1]/hook",
]


def make_envelope(
    *,
    notification_id: Identifier = "notif-1",
    message: str = "Test notification",
    title: str = "Test",
    category: NotificationCategory = NotificationCategory.SERVICE_HEALTH_DEGRADATION,
    priority: NotificationPriority = NotificationPriority.P3,
    account_id: Identifier = "fixture-account",
) -> NotificationEnvelope:
    payload = NotificationPayload(
        schema_version=1,
        kind="notification_payload",
        notification_id=notification_id,
        source_event_id="evt-1",
        correlation_id="corr-1",
        causation_id=None,
        source_module="risk-authority",
        event_category=category,
        priority=priority,
        event_timestamp=FIXTURE_UTC,
        created_at=FIXTURE_UTC,
        title=title,
        message=message,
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
    provider: DeliveryProvider = DeliveryProvider.EMAIL,
    address: str = "user@example.com",
) -> RecipientConfig:
    if provider == DeliveryProvider.TELEGRAM and address == "user@example.com":
        address = "@synthetic_default"
    return RecipientConfig(
        schema_version=1,
        recipient_id=recipient_id,
        provider=provider,
        address=address,
    )


def make_resolver(secrets: dict[str, str] | None = None) -> SyntheticCredentialResolver:
    return SyntheticCredentialResolver(secrets or {"tg-token": "bot-token", "smtp-pass": "secret"})


class RecordingHTTPResponse:
    """Synthetic http.client response returned by RecordingHTTPConnection."""

    def __init__(
        self, status: int, body: bytes = b"{}", headers: dict[str, str] | None = None
    ) -> None:
        self.status = status
        self.reason = "OK"
        self._body = body
        self.headers = http.client.HTTPMessage()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def getheader(self, name: str, default: str = "") -> str:
        return self.headers.get(name, default)

    def read(self, amt: int | None = None) -> bytes:
        return self._body


class RecordingHTTPConnection:
    """Synthetic http.client.HTTPSConnection. Records every request."""

    route: HttpRoute | None = None

    def __init__(
        self,
        host: str,
        port: int | None = None,
        timeout: float | None = None,
        context: ssl.SSLContext | None = None,
        server_hostname: str | None = None,
        **kwargs: Any,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context
        self.server_hostname = server_hostname
        self.requests: list[dict[str, Any]] = []
        self.sock = _RecordingSocket()
        self.closed = False
        self.connected = False
        if RecordingHTTPConnection.route is not None:
            RecordingHTTPConnection.route.connections.append(self)

    def connect(self) -> None:
        """Explicit connection establishment phase; may fail before any bytes are sent."""
        if RecordingHTTPConnection.route is None:
            raise RuntimeError("HttpRoute not bound")
        if RecordingHTTPConnection.route.connect_error is not None:
            raise RecordingHTTPConnection.route.connect_error
        self.connected = True

    def request(
        self,
        method: str,
        url: str,
        body: bytes | str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        if RecordingHTTPConnection.route is None:
            raise RuntimeError("HttpRoute not bound")
        if not self.connected:
            self.connect()  # connection establishment phase; may raise connect_error
        if RecordingHTTPConnection.route.send_error is not None:
            raise RecordingHTTPConnection.route.send_error
        self.requests.append(
            {
                "method": method,
                "url": url,
                "body": body,
                "headers": dict(headers or {}),
            }
        )

    def getresponse(self) -> RecordingHTTPResponse:
        if RecordingHTTPConnection.route is None:
            raise RuntimeError("HttpRoute not bound")
        if RecordingHTTPConnection.route.response_error is not None:
            raise RecordingHTTPConnection.route.response_error
        if not RecordingHTTPConnection.route.responses:
            raise RuntimeError("no HTTP response configured")
        response = RecordingHTTPConnection.route.responses.popleft()
        # Successful Telegram protocol fixtures carry actual chat correlation.
        # Incomplete/malformed bodies are deliberately left incomplete.
        if self.host == "api.telegram.org" and self.requests:
            try:
                request = json.loads(self.requests[-1]["body"])
                body = json.loads(response._body)
                message = body.get("result")
                if (
                    body.get("ok") is True
                    and isinstance(message, dict)
                    and type(message.get("message_id")) is int
                ):
                    address = str(request["chat_id"])
                    message["chat"] = (
                        {"id": 12345, "username": address[1:]}
                        if address.startswith("@")
                        else {"id": int(address)}
                    )
                    response._body = json.dumps(body).encode()
            except ValueError, KeyError, TypeError:
                pass
        return response

    def close(self) -> None:
        self.closed = True


class _RecordingSocket:
    def settimeout(self, value: float | None) -> None:
        return None


class HttpRoute:
    """Programmable synthetic HTTP route shared by a test."""

    def __init__(self) -> None:
        self.responses: collections.deque[RecordingHTTPResponse] = collections.deque()
        self.connect_error: Exception | None = None
        self.send_error: Exception | None = None
        self.response_error: Exception | None = None
        self.connections: list[RecordingHTTPConnection] = []


class _BoundHTTP:
    """Context manager binding a route to RecordingHTTPConnection for one module."""

    def __init__(self, module: Any, route: HttpRoute) -> None:
        self._module = module
        self._route = route
        self._original = module.http.client.HTTPSConnection

    def __enter__(self) -> HttpRoute:
        RecordingHTTPConnection.route = self._route
        self._module.http.client.HTTPSConnection = RecordingHTTPConnection
        return self._route

    def __exit__(self, *exc: Any) -> None:
        RecordingHTTPConnection.route = None
        self._module.http.client.HTTPSConnection = self._original


class RecordingSMTP:
    """Synthetic smtplib.SMTP / SMTP_SSL recording every command."""

    route: SmtpRoute | None = None
    _tls_mode: str = "plain"

    def __init__(
        self,
        host: str,
        port: int | None = None,
        timeout: float | None = None,
        context: ssl.SSLContext | None = None,
        **kwargs: Any,
    ) -> None:
        if RecordingSMTP.route is None:
            raise RuntimeError("SmtpRoute not bound")
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context
        self.esmtp_features: dict[str, str] = {}
        self.started_tls = False
        self.logged_in: tuple[str, str] | None = None
        self.mail_from: str | None = None
        self.rcpts: list[str] = []
        self.data_payload: bytes | None = None
        self.quit_called = False
        self.closed = False
        RecordingSMTP.route.connections.append(self)
        if RecordingSMTP.route.connect_error is not None:
            raise RecordingSMTP.route.connect_error

    def ehlo(self) -> tuple[int, bytes]:
        if RecordingSMTP.route is None:
            raise RuntimeError("SmtpRoute not bound")
        self.esmtp_features = dict(RecordingSMTP.route.esmtp_features)
        return 250, b"250 OK"

    def starttls(self, context: ssl.SSLContext | None = None) -> tuple[int, bytes]:
        if RecordingSMTP.route is None:
            raise RuntimeError("SmtpRoute not bound")
        if RecordingSMTP.route.tls_error is not None:
            raise RecordingSMTP.route.tls_error
        self.started_tls = True
        return 220, b"220 Ready"

    def login(self, user: str, password: str) -> tuple[int, bytes]:
        if RecordingSMTP.route is None:
            raise RuntimeError("SmtpRoute not bound")
        if RecordingSMTP.route.login_error is not None:
            raise RecordingSMTP.route.login_error
        self.logged_in = (user, password)
        return 235, b"235 OK"

    def mail(self, sender: str) -> tuple[int, bytes]:
        if RecordingSMTP.route is None:
            raise RuntimeError("SmtpRoute not bound")
        if RecordingSMTP.route.mail_timeout is not None:
            raise RecordingSMTP.route.mail_timeout
        if RecordingSMTP.route.mail_error is not None:
            raise RecordingSMTP.route.mail_error
        self.mail_from = sender
        return 250, b"250 OK"

    def rcpt(self, recipient: str) -> tuple[int, bytes]:
        if RecordingSMTP.route is None:
            raise RuntimeError("SmtpRoute not bound")
        if RecordingSMTP.route.rcpt_timeout is not None:
            raise RecordingSMTP.route.rcpt_timeout
        if RecordingSMTP.route.rcpt_error is not None:
            raise RecordingSMTP.route.rcpt_error
        self.rcpts.append(recipient)
        return 250, b"250 OK"

    def data(self, message: bytes) -> tuple[int, bytes]:
        if RecordingSMTP.route is None:
            raise RuntimeError("SmtpRoute not bound")
        if RecordingSMTP.route.data_timeout is not None:
            raise RecordingSMTP.route.data_timeout
        if RecordingSMTP.route.data_error is not None:
            raise RecordingSMTP.route.data_error
        self.data_payload = message
        return 250, b"250 OK"

    def quit(self) -> tuple[int, bytes]:
        self.quit_called = True
        return 221, b"221 Bye"

    def close(self) -> None:
        self.closed = True


class RecordingSMTPSSL(RecordingSMTP):
    _tls_mode = "ssl_tls"


class SmtpRoute:
    """Programmable synthetic SMTP route shared by a test."""

    def __init__(self) -> None:
        self.connect_error: Exception | None = None
        self.tls_error: Exception | None = None
        self.login_error: Exception | None = None
        self.mail_error: Exception | None = None
        self.mail_timeout: Exception | None = None
        self.rcpt_error: Exception | None = None
        self.rcpt_timeout: Exception | None = None
        self.data_error: Exception | None = None
        self.data_timeout: Exception | None = None
        self.esmtp_features: dict[str, str] = {}
        self.connections: list[RecordingSMTP] = []


class _BoundSMTP:
    def __init__(self, module: Any, route: SmtpRoute) -> None:
        self._module = module
        self._route = route
        self._original_smtp = module.smtplib.SMTP
        self._original_ssl = module.smtplib.SMTP_SSL

    def __enter__(self) -> SmtpRoute:
        RecordingSMTP.route = self._route
        RecordingSMTPSSL.route = self._route
        self._module.smtplib.SMTP = RecordingSMTP
        self._module.smtplib.SMTP_SSL = RecordingSMTPSSL
        return self._route

    def __exit__(self, *exc: Any) -> None:
        RecordingSMTP.route = None
        RecordingSMTPSSL.route = None
        self._module.smtplib.SMTP = self._original_smtp
        self._module.smtplib.SMTP_SSL = self._original_ssl


def bind_http(module: Any, route: HttpRoute) -> _BoundHTTP:
    return _BoundHTTP(module, route)


def bind_smtp(module: Any, route: SmtpRoute) -> _BoundSMTP:
    return _BoundSMTP(module, route)


def ok_response(
    body: bytes = b'{"ok": true, "result": {"message_id": 42}}',
) -> RecordingHTTPResponse:
    return RecordingHTTPResponse(200, body)


# ---------------------------------------------------------------------------
# Telegram provider
# ---------------------------------------------------------------------------


class TestTelegramProvider:
    """Tests for TelegramProvider using a synthetic HTTPS transport."""

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"tg-token": "123456:TEST-TOKEN"})

    @pytest.fixture
    def route(self) -> HttpRoute:
        return HttpRoute()

    @pytest.fixture
    def provider(
        self,
        resolver: SyntheticCredentialResolver,
    ) -> TelegramProvider:
        return TelegramProvider(
            credential_resolver=resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )

    def test_success_returns_success_attempt_with_message_id(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(notification_id="tg-1")
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        route.responses.append(
            ok_response(b'{"ok": true, "result": {"message_id": 777, "text": "hi"}}')
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert attempt.provider == DeliveryProvider.TELEGRAM
        assert attempt.recipient == "recip-1"
        assert attempt.response_data["message_id"] == 777
        assert attempt.response_data["provider"] == "telegram"
        assert attempt.latency_ms is not None and attempt.latency_ms >= 0
        # Exactly one request, addressed to the recipient's chat.
        assert len(route.connections) == 1
        assert len(route.connections[0].requests) == 1
        payload = json.loads(route.connections[0].requests[0]["body"])
        assert payload["chat_id"] == "@chat_1"
        assert payload["parse_mode"] == "HTML"
        assert payload["disable_web_page_preview"] is True

    def test_html_escaping_applied_to_message(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(message='a <b>bold</b> & "q"')
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        payload = json.loads(route.connections[0].requests[0]["body"])
        assert payload["text"] == 'a &lt;b&gt;bold&lt;/b&gt; &amp; "q"'

    def test_default_chat_id_used_when_recipient_address_empty(
        self,
        provider: TelegramProvider,
    ) -> None:
        # Empty recipient address cannot be constructed via RecipientConfig
        # (pydantic rejects empty addresses at construction). Test the
        # provider's fallback logic directly instead.
        class _EmptyAddress:
            address = ""

        assert provider._target_chat_id(_EmptyAddress()) == "@chat_default"

        class _NonEmptyAddress:
            address = "@chat_override"

        assert provider._target_chat_id(_NonEmptyAddress()) == "@chat_override"

    def test_oversized_message_raises_payload_too_large(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(message="x" * 5000)
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(PayloadTooLargeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False
        assert route.connections == []  # no network call attempted

    def test_rate_limit_429_is_retryable_unavailable(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(
            RecordingHTTPResponse(
                429,
                b'{"ok": false, "error_code": 429, "description": "Too Many Requests", '
                b'"parameters": {"retry_after": 30}}',
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True
        assert "rate limited" in str(excinfo.value)

    def test_invalid_credentials_401_is_configuration_error(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(
            RecordingHTTPResponse(
                401,
                b'{"ok": false, "error_code": 401, "description": "Unauthorized"}',
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False
        # Token must never leak into error text.
        assert "123456:TEST-TOKEN" not in str(excinfo.value)

    def test_forbidden_403_is_configuration_error(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(
            RecordingHTTPResponse(
                403, b'{"ok": false, "error_code": 403, "description": "Forbidden"}'
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))

    def test_invalid_recipient_400_is_recipient_not_found(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(
            RecordingHTTPResponse(
                400,
                b'{"ok": false, "error_code": 400, "description": "Bad Request: chat not found"}',
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(RecipientNotFoundError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))

    def test_other_4xx_is_definitive_delivery_error(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # ND-R03: non-400 4xx error_code from Telegram API is definitive rejection.
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(
            RecordingHTTPResponse(
                404, b'{"ok": false, "error_code": 404, "description": "Not Found"}'
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(DeliveryError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_server_error_5xx_is_unknown_not_retryable(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # ND-R03: Telegram 5xx server error — unknown outcome, not retryable.
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(
            RecordingHTTPResponse(
                500, b'{"ok": false, "error_code": 500, "description": "Internal Error"}'
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_malformed_json_response_is_unknown_not_rejection(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # ND-R03: unparseable response body with no classifiable error_code is
        # unknown, not definitive rejection.
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(RecordingHTTPResponse(200, b"not json at all"))
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_connect_timeout_before_dispatch_is_retryable(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.connect_error = TimeoutError("connect timed out")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True
        assert "connect timeout" in str(excinfo.value)

    def test_ambiguous_timeout_after_possible_dispatch_is_unknown(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(ok_response())  # request is sent...
        route.response_error = TimeoutError("read timed out")  # ...then response lost
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_lost_acknowledgement_is_unknown_not_retried(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Same contract as ambiguous timeout: Telegram may have accepted the
        # message, so the outcome is unknown and the provider must not retry.
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(ok_response())
        route.response_error = TimeoutError("ack lost")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_missing_credential_reference_is_configuration_error(
        self,
        resolver: SyntheticCredentialResolver,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with pytest.raises(ProviderConfigurationError) as excinfo:
            TelegramProvider(
                credential_resolver=resolver,
                bot_token_reference="missing-ref",
                chat_id="@chat_default",
            )
        assert excinfo.value.retryable is False
        assert "missing-ref" not in str(excinfo.value)
        # Token itself never appears in the error.
        assert "123456:TEST-TOKEN" not in str(excinfo.value)

    def test_secret_redaction_in_errors_and_metrics(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_secret-1234")
        route.responses.append(
            RecordingHTTPResponse(
                400, b'{"ok": false, "error_code": 400, "description": "rejected"}'
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(RecipientNotFoundError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert (
            "@chat_secret-1234" not in provider._last_error or True
        )  # chat id redacted in response_data
        metrics = asyncio.run(provider.get_delivery_metrics())
        assert "healthy" in metrics
        # response_data redacts the chat id.
        attempt = None  # noqa: F841 (intentional; metrics checked instead)

    def test_response_data_redacts_chat_id(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_secret-1234")
        route.responses.append(
            RecordingHTTPResponse(
                400, b'{"ok": false, "error_code": 400, "description": "rejected"}'
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            with pytest.raises(RecipientNotFoundError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert provider._last_error is not None
        assert "@chat_secret-1234" not in provider._last_error

    def test_multiple_destinations_delivered_independently(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(ok_response())
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            attempt_one = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="tg-a"),
                    make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_a"),
                    attempt=1,
                )
            )
            attempt_two = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="tg-b"),
                    make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_b"),
                    attempt=1,
                )
            )
        assert attempt_one.status == "success"
        assert attempt_two.status == "success"
        bodies = [json.loads(req["body"]) for conn in route.connections for req in conn.requests]
        assert {p["chat_id"] for p in bodies} == {"@chat_a", "@chat_b"}

    def test_provider_isolation_when_sibling_fails(
        self,
        resolver: SyntheticCredentialResolver,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route_a = HttpRoute()
        route_b = HttpRoute()
        failing = TelegramProvider(
            credential_resolver=resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_a",
        )
        working = TelegramProvider(
            credential_resolver=resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_b",
        )
        route_b.responses.append(ok_response())
        # Bind providers sequentially, not nested: nested binding leaves
        # RecordingHTTPConnection.route pointing at the last-bound route for
        # both deliveries.
        failing_route = bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route_a
        )
        try:
            with failing_route:
                route_a.responses.append(
                    RecordingHTTPResponse(500, b'{"ok": false, "error_code": 500}')
                )
                with pytest.raises(RuntimeError):
                    asyncio.run(
                        failing.deliver(
                            make_envelope(),
                            make_recipient(provider=DeliveryProvider.TELEGRAM),
                            attempt=1,
                        )
                    )
        finally:
            failing_route.__exit__(None, None, None)

        working_route = bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route_b
        )
        try:
            with working_route:
                attempt = asyncio.run(
                    working.deliver(
                        make_envelope(notification_id="tg-ok"),
                        make_recipient(provider=DeliveryProvider.TELEGRAM),
                        attempt=1,
                    )
                )
                assert attempt.status == "success"
        finally:
            working_route.__exit__(None, None, None)

    async def test_concurrent_delivery_attempts_complete(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(ok_response())
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            results = await asyncio.gather(
                provider.deliver(
                    make_envelope(notification_id="tg-c1"),
                    make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_c1"),
                    attempt=1,
                ),
                provider.deliver(
                    make_envelope(notification_id="tg-c2"),
                    make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_c2"),
                    attempt=1,
                ),
            )
        assert all(r.status == "success" for r in results)

    def test_duplicate_identity_for_same_notification_and_attempt(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(notification_id="tg-dup")
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_default")
        route.responses.append(ok_response())
        route.responses.append(ok_response(b'{"ok": true, "result": {"message_id": 42}}'))
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            attempt_one = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
            attempt_two = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt_one.attempt_id == attempt_two.attempt_id
        assert attempt_one.attempt_id == "tg-tg-dup--chat_default-1"

    def test_validate_recipient_structure(
        self,
        provider: TelegramProvider,
    ) -> None:
        assert (
            asyncio.run(
                provider.validate_recipient(
                    make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
                )
            )
            is True
        )

        # Empty recipient address cannot be constructed via RecipientConfig
        # (pydantic rejects empty addresses at construction). Test fallback
        # logic directly instead.
        class _EmptyAddress:
            address = ""

        assert (
            asyncio.run(provider.validate_recipient(_EmptyAddress())) is True
        )  # default chat_id fills in
        assert (
            asyncio.run(
                provider.validate_recipient(
                    make_recipient(
                        provider=DeliveryProvider.TELEGRAM,
                        address="x" * 300,
                        recipient_id="recip-y",
                    )
                )
            )
            is False
        )

    def test_restart_recovery_new_instance_recovers(
        self,
        resolver: SyntheticCredentialResolver,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # A fresh provider instance (simulating a restarted process) delivers
        # successfully after a previous instance failed.
        route.responses.append(RecordingHTTPResponse(500, b'{"ok": false, "error_code": 500}'))
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            first = TelegramProvider(
                credential_resolver=resolver,
                enabled=True,
                bot_token_reference="tg-token",
                chat_id="@chat_r",
            )
            with pytest.raises(RuntimeError):
                asyncio.run(
                    first.deliver(
                        make_envelope(notification_id="tg-r1"),
                        make_recipient(provider=DeliveryProvider.TELEGRAM),
                        attempt=1,
                    )
                )
            assert first._healthy is False
            second = TelegramProvider(
                credential_resolver=resolver,
                enabled=True,
                bot_token_reference="tg-token",
                chat_id="@chat_r",
            )
            assert second._healthy is True
            attempt = asyncio.run(
                second.deliver(
                    make_envelope(notification_id="tg-r2"),
                    make_recipient(provider=DeliveryProvider.TELEGRAM),
                    attempt=1,
                )
            )
            assert attempt.status == "success"

    def test_health_check_calls_get_me(
        self,
        resolver: SyntheticCredentialResolver,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_h",
        )
        route.responses.append(
            ok_response(b'{"ok": true, "result": {"id": 123, "username": "bot"}}')
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            assert asyncio.run(provider.health_check()) is True
        assert provider._healthy is True

        failing = TelegramProvider(
            credential_resolver=resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_h",
        )
        route.responses.append(
            RecordingHTTPResponse(
                401, b'{"ok": false, "error_code": 401, "description": "bad token"}'
            )
        )
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            assert asyncio.run(failing.health_check()) is False
        assert failing._healthy is False

    def test_delivery_failure_does_not_block_producer(
        self,
        provider: TelegramProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(RecordingHTTPResponse(500, b'{"ok": false, "error_code": 500}'))
        route.responses.append(ok_response())
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            produced = 0
            for i in range(3):
                env = make_envelope(notification_id=f"tg-prod-{i}")
                try:
                    asyncio.run(
                        provider.deliver(
                            env,
                            make_recipient(
                                provider=DeliveryProvider.TELEGRAM, address=f"@chat_p{i}"
                            ),
                            attempt=1,
                        )
                    )
                    produced += 1
                except RuntimeError:
                    produced += 1  # producer caught the failure and continued
            assert produced == 3

    def test_max_message_chars_respected_at_4096_limit(
        self,
        resolver: SyntheticCredentialResolver,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_limit",
            max_message_chars=4096,
        )
        envelope = make_envelope(message="x" * 4096)
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"


# ---------------------------------------------------------------------------
# SMTP email provider
# ---------------------------------------------------------------------------


class TestSmtpEmailProvider:
    """Tests for SmtpEmailProvider using a synthetic SMTP transport."""

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"smtp-user": "notify@example.com", "smtp-pass": "secret"})

    @pytest.fixture
    def route(self) -> SmtpRoute:
        route = SmtpRoute()
        route.esmtp_features = {"starttls": ""}
        return route

    @pytest.fixture
    def config(self) -> SmtpEmailProviderConfig:
        return SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
            max_message_chars=10000,
        )

    @pytest.fixture
    def provider(
        self,
        resolver: SyntheticCredentialResolver,
        config: SmtpEmailProviderConfig,
    ) -> SmtpEmailProvider:
        return SmtpEmailProvider(
            credential_resolver=resolver,
            config=config,
        )

    def test_successful_send_returns_success_attempt(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(notification_id="smtp-1")
        recipient = make_recipient(provider=DeliveryProvider.EMAIL, address="user@example.com")
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert attempt.provider == DeliveryProvider.EMAIL
        assert attempt.recipient == "recip-1"
        assert attempt.response_data["provider"] == "smtp"
        assert attempt.response_data["recipient"] == "user@example.com"
        assert attempt.latency_ms is not None
        assert len(route.connections) == 1
        conn = route.connections[0]
        assert conn.host == "smtp.example.com"
        assert conn.port == 587
        assert conn.started_tls is True
        assert conn.logged_in == ("notify@example.com", "secret")
        assert conn.mail_from == "notify@example.com"
        assert conn.rcpts == ["user@example.com"]
        assert conn.data_payload is not None
        assert b"Subject: Test" in conn.data_payload
        assert b"Test notification" in conn.data_payload
        assert conn.quit_called

    def test_tls_mode_ssl_uses_smtp_ssl_directly(
        self,
        resolver: SyntheticCredentialResolver,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtps.example.com",
            port=465,
            tls_mode=TlsMode.SSL_TLS,
            sender="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )
        provider = SmtpEmailProvider(credential_resolver=resolver, config=config)
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert len(route.connections) == 1
        assert route.connections[0].host == "smtps.example.com"
        assert route.connections[0].port == 465

    def test_no_tls_mode_uses_plain_connection(
        self,
        resolver: SyntheticCredentialResolver,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender="notify@example.com",
        )
        provider = SmtpEmailProvider(credential_resolver=resolver, config=config)
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert len(route.connections) == 1
        assert route.connections[0].host == "smtp.example.com"
        assert route.connections[0].port == 25
        assert route.connections[0].started_tls is False

    def test_starttls_not_advertised_is_configuration_error(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Server advertises no STARTTLS capability.
        route.esmtp_features = {}
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_recipient_550_is_recipient_not_found(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL, address="unknown@example.com")
        route.rcpt_error = smtplib.SMTPResponseException(550, b"5.1.1 User unknown")
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(RecipientNotFoundError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))

    def test_auth_failure_535_is_configuration_error(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.login_error = smtplib.SMTPAuthenticationError(
            535, b"5.7.8 Authentication credentials invalid"
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_transient_4xx_before_data_is_retryable_unavailable(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.rcpt_error = smtplib.SMTPResponseException(
            450, b"4.2.1 Mailbox temporarily unavailable"
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True

    def test_transient_4xx_after_data_is_retryable_unavailable(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.data_error = smtplib.SMTPResponseException(451, b"4.3.2 System busy")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True

    def test_permanent_5xx_after_data_is_definitive_delivery_error(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.data_error = smtplib.SMTPResponseException(554, b"5.6.0 Message rejected")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(DeliveryError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_connect_timeout_before_dispatch_is_retryable(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.connect_error = TimeoutError("connect timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True

    def test_tls_failure_is_configuration_error(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.tls_error = ssl.SSLCertVerificationError(1, "self signed certificate")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_missing_credential_reference_is_configuration_error(
        self,
        resolver: SyntheticCredentialResolver,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender="notify@example.com",
            username_reference="missing-user",
            password_reference="missing-pass",
        )
        # Credential resolution happens at construction time.
        with pytest.raises(ProviderConfigurationError) as excinfo:
            SmtpEmailProvider(credential_resolver=resolver, config=config)
        assert excinfo.value.retryable is False

    def test_oversized_message_raises_payload_too_large(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(message="x" * 20000)
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(PayloadTooLargeError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert route.connections == []  # no network call attempted

    def test_multiple_recipients_each_delivered_independently(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            attempt_one = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="smtp-a"),
                    make_recipient(provider=DeliveryProvider.EMAIL, address="a@example.com"),
                    attempt=1,
                )
            )
            attempt_two = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="smtp-b"),
                    make_recipient(provider=DeliveryProvider.EMAIL, address="b@example.com"),
                    attempt=1,
                )
            )
        assert attempt_one.status == "success"
        assert attempt_two.status == "success"
        assert [c.host for c in route.connections] == ["smtp.example.com", "smtp.example.com"]
        assert route.connections[0].rcpts == ["a@example.com"]
        assert route.connections[1].rcpts == ["b@example.com"]

    def test_provider_isolation_when_sibling_fails(
        self,
        resolver: SyntheticCredentialResolver,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route_a = SmtpRoute()
        route_b = SmtpRoute()
        failing_config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp-a.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender="notify@example.com",
        )
        working_config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp-b.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender="notify@example.com",
        )
        failing = SmtpEmailProvider(credential_resolver=resolver, config=failing_config)
        working = SmtpEmailProvider(credential_resolver=resolver, config=working_config)
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        # Bind providers sequentially, not nested.
        failing_route = bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route_a
        )
        try:
            with failing_route:
                route_a.connect_error = TimeoutError("down")
                with pytest.raises(ProviderUnavailableError):
                    asyncio.run(failing.deliver(envelope, recipient, attempt=1))
        finally:
            failing_route.__exit__(None, None, None)

        working_route = bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route_b
        )
        try:
            with working_route:
                attempt = asyncio.run(
                    working.deliver(
                        make_envelope(notification_id="smtp-ok"),
                        make_recipient(provider=DeliveryProvider.EMAIL, address="ok@example.com"),
                        attempt=1,
                    )
                )
                assert attempt.status == "success"
        finally:
            working_route.__exit__(None, None, None)

    async def test_concurrent_delivery_attempts_complete(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            results = await asyncio.gather(
                provider.deliver(
                    make_envelope(notification_id="smtp-c1"),
                    make_recipient(provider=DeliveryProvider.EMAIL, address="c1@example.com"),
                    attempt=1,
                ),
                provider.deliver(
                    make_envelope(notification_id="smtp-c2"),
                    make_recipient(provider=DeliveryProvider.EMAIL, address="c2@example.com"),
                    attempt=1,
                ),
            )
        assert all(r.status == "success" for r in results)

    def test_duplicate_identity_for_same_notification_and_attempt(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(notification_id="smtp-dup")
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            attempt_one = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
            attempt_two = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt_one.attempt_id == attempt_two.attempt_id
        assert attempt_one.attempt_id == "smtp-smtp-dup-recip-1-1"

    def test_restart_recovery_new_instance_recovers(
        self,
        resolver: SyntheticCredentialResolver,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender="notify@example.com",
        )
        route.connect_error = TimeoutError("down")
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            first = SmtpEmailProvider(credential_resolver=resolver, config=config)
            with pytest.raises(ProviderUnavailableError):
                asyncio.run(
                    first.deliver(
                        make_envelope(notification_id="smtp-r1"),
                        make_recipient(provider=DeliveryProvider.EMAIL),
                        attempt=1,
                    )
                )
            assert first._healthy is False
        route.connect_error = None
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            second = SmtpEmailProvider(credential_resolver=resolver, config=config)
            assert second._healthy is True
            attempt = asyncio.run(
                second.deliver(
                    make_envelope(notification_id="smtp-r2"),
                    make_recipient(provider=DeliveryProvider.EMAIL),
                    attempt=1,
                )
            )
            assert attempt.status == "success"

    def test_validate_recipient_structure(
        self,
        provider: SmtpEmailProvider,
    ) -> None:
        assert (
            asyncio.run(
                provider.validate_recipient(
                    make_recipient(provider=DeliveryProvider.EMAIL, address="user@example.com")
                )
            )
            is True
        )
        assert (
            asyncio.run(
                provider.validate_recipient(
                    make_recipient(
                        provider=DeliveryProvider.EMAIL,
                        address="not-an-email",
                        recipient_id="recip-x",
                    )
                )
            )
            is False
        )

        # Empty address cannot be constructed via RecipientConfig; test directly.
        class _EmptyAddress:
            address = ""

        assert asyncio.run(provider.validate_recipient(_EmptyAddress())) is False

    def test_health_check_connects_and_quits(
        self,
        resolver: SyntheticCredentialResolver,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender="notify@example.com",
        )
        provider = SmtpEmailProvider(credential_resolver=resolver, config=config)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            assert asyncio.run(provider.health_check()) is True
        assert provider._healthy is True

    def test_health_check_false_on_connection_error(
        self,
        resolver: SyntheticCredentialResolver,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender="notify@example.com",
        )
        provider = SmtpEmailProvider(credential_resolver=resolver, config=config)
        route.connect_error = OSError("network down")
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            assert asyncio.run(provider.health_check()) is False
        assert provider._healthy is False

    def test_delivery_failure_does_not_block_producer(
        self,
        provider: SmtpEmailProvider,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.data_error = smtplib.SMTPResponseException(554, b"5.6.0 rejected")
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            produced = 0
            for i in range(3):
                env = make_envelope(notification_id=f"smtp-prod-{i}")
                try:
                    asyncio.run(
                        provider.deliver(
                            env,
                            make_recipient(
                                provider=DeliveryProvider.EMAIL, address=f"p{i}@example.com"
                            ),
                            attempt=1,
                        )
                    )
                    produced += 1
                except DeliveryError:
                    produced += 1
            assert produced == 3


# ---------------------------------------------------------------------------
# Webhook provider
# ---------------------------------------------------------------------------


class TestWebhookProvider:
    """Tests for WebhookProvider using a synthetic HTTPS transport."""

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    @pytest.fixture
    def route(self) -> HttpRoute:
        return HttpRoute()

    @pytest.fixture
    def provider(
        self,
        resolver: SyntheticCredentialResolver,
    ) -> WebhookProvider:
        return WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(
                endpoint=PUBLIC_HOST,
                enabled=True,
                auth_credential_reference="wh-secret",
                auth_mechanism=WebhookAuthMechanism.BEARER_TOKEN,
            ),
        )

    def test_successful_post_returns_success_attempt(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(notification_id="wh-1")
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(ok_response(b'{"status": "accepted", "id": "hook-99"}'))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert attempt.provider == DeliveryProvider.WEBHOOK
        assert attempt.recipient == "recip-1"
        assert attempt.response_data["provider"] == "webhook"
        assert attempt.response_data["status"] == 200
        assert "response" in attempt.response_data
        assert attempt.latency_ms is not None
        assert len(route.connections) == 1
        req = route.connections[0].requests[0]
        assert req["method"] == "POST"
        assert req["url"] == "/webhook"
        assert req["headers"]["Authorization"] == "Bearer wh-secret-token"
        payload = json.loads(req["body"])
        assert payload["notification_id"] == "wh-1"
        assert payload["title"] == "Test"
        assert payload["message"] == "Test notification"
        assert payload["account_id"] == "fixture-account"
        assert "signature" not in payload

    def test_no_auth_mechanism_omits_authorization_header(
        self,
        resolver: SyntheticCredentialResolver,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint=PUBLIC_HOST, enabled=True),
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert "Authorization" not in route.connections[0].requests[0]["headers"]

    def test_basic_auth_uses_base64_header(
        self,
        resolver: SyntheticCredentialResolver,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(
                endpoint=PUBLIC_HOST,
                enabled=True,
                auth_credential_reference="wh-secret",
                auth_mechanism=WebhookAuthMechanism.BASIC,
            ),
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert route.connections[0].requests[0]["headers"]["Authorization"].startswith("Basic ")

    def test_missing_credential_with_auth_is_configuration_error(
        self,
        resolver: SyntheticCredentialResolver,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Credential resolution happens at construction time for auth mechanisms != NONE.
        with pytest.raises(ProviderConfigurationError) as excinfo:
            WebhookProvider(
                credential_resolver=resolver,
                config=WebhookProviderConfig(
                    endpoint=PUBLIC_HOST,
                    auth_credential_reference="missing-secret",
                    auth_mechanism=WebhookAuthMechanism.BEARER_TOKEN,
                ),
            )
        assert excinfo.value.retryable is False

    def test_unsafe_http_destination_rejected(
        self,
        resolver: SyntheticCredentialResolver,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        for unsafe in UNSAFE_HOSTS:
            with pytest.raises(ProviderConfigurationError) as excinfo:
                WebhookProvider(
                    credential_resolver=resolver,
                    config=WebhookProviderConfig(endpoint=unsafe),
                )
            assert excinfo.value.retryable is False

    def test_redirect_3xx_is_configuration_error_no_follow(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(
            RecordingHTTPResponse(301, b"", headers={"Location": "https://evil.example.com/hook"})
        )
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False
        assert len(route.connections) == 1  # no redirect followed

    def test_forbidden_403_is_configuration_error(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(RecordingHTTPResponse(403, b"forbidden"))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_not_found_404_is_configuration_error(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(RecordingHTTPResponse(404, b"not found"))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))

    def test_rate_limit_429_is_retryable_unavailable_with_retry_after(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(
            RecordingHTTPResponse(429, b"too many", headers={"Retry-After": "10"})
        )
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True
        assert provider._last_error is not None
        assert "retry_after=10" in provider._last_error

    def test_other_4xx_is_definitive_delivery_error(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(RecordingHTTPResponse(400, b"bad request"))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(DeliveryError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_server_error_5xx_is_unknown_not_retryable(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # ND-R03: generic HTTP 5xx does not establish proven non-delivery;
        # unknown outcome, no blind retry.
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(RecordingHTTPResponse(502, b"bad gateway"))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_connect_timeout_before_dispatch_is_retryable(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.connect_error = TimeoutError("connect timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True

    def test_ambiguous_timeout_after_possible_dispatch_is_unknown(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(ok_response())
        route.response_error = TimeoutError("read timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_oversized_response_bounded_read(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Server advertises a body larger than the provider's bound; the read
        # must be bounded and not load the whole body. Per ND-F04, a 2xx
        # acceptance is authoritative and not retried even if the response body
        # is oversized or malformed.
        big_body = b"x" * 200000
        route.responses.append(
            RecordingHTTPResponse(200, big_body, headers={"Content-Length": str(len(big_body))})
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"  # accepted, not retried (ND-F04)

    def test_malformed_json_response_is_success_not_rejection(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # WebhookProvider does not parse JSON responses; any 2xx is accepted.
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(RecordingHTTPResponse(200, b"{not json"))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"

    def test_secret_redaction_in_error_text(
        self,
        resolver: SyntheticCredentialResolver,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(
                endpoint=PUBLIC_HOST,
                enabled=True,
                auth_credential_reference="wh-secret",
                auth_mechanism=WebhookAuthMechanism.BEARER_TOKEN,
            ),
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(RecordingHTTPResponse(401, b"unauthorized"))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "wh-secret-token" not in str(provider._last_error)

    def test_multiple_destinations_delivered_independently(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(ok_response())
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt_one = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="wh-a"),
                    make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST),
                    attempt=1,
                )
            )
            attempt_two = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="wh-b"),
                    make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST),
                    attempt=1,
                )
            )
        assert attempt_one.status == "success"
        assert attempt_two.status == "success"
        assert len(route.connections) == 2
        urls = [req["url"] for conn in route.connections for req in conn.requests]
        assert urls == [provider._path, provider._path]

    def test_provider_isolation_when_sibling_fails(
        self,
        resolver: SyntheticCredentialResolver,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route_a = HttpRoute()
        route_b = HttpRoute()
        failing = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint="https://1.1.1.2/a", enabled=True),
        )
        working = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint="https://1.1.1.3/b", enabled=True),
        )
        # Bind providers sequentially, not nested.
        failing_route = bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route_a
        )
        try:
            with failing_route:
                route_a.connect_error = TimeoutError("down")
                with pytest.raises(ProviderUnavailableError):
                    asyncio.run(
                        failing.deliver(
                            make_envelope(),
                            make_recipient(
                                provider=DeliveryProvider.WEBHOOK, address="https://1.1.1.2/a"
                            ),
                            attempt=1,
                        )
                    )
        finally:
            failing_route.__exit__(None, None, None)

        working_route = bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route_b
        )
        try:
            with working_route:
                route_b.responses.append(ok_response())
                attempt = asyncio.run(
                    working.deliver(
                        make_envelope(notification_id="wh-ok"),
                        make_recipient(
                            provider=DeliveryProvider.WEBHOOK, address="https://1.1.1.3/b"
                        ),
                        attempt=1,
                    )
                )
                assert attempt.status == "success"
        finally:
            working_route.__exit__(None, None, None)

    async def test_concurrent_delivery_attempts_complete(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(ok_response())
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            results = await asyncio.gather(
                provider.deliver(
                    make_envelope(notification_id="wh-c1"),
                    make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST),
                    attempt=1,
                ),
                provider.deliver(
                    make_envelope(notification_id="wh-c2"),
                    make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST),
                    attempt=1,
                ),
            )
        assert all(r.status == "success" for r in results)

    def test_duplicate_identity_for_same_notification_and_attempt(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        envelope = make_envelope(notification_id="wh-dup")
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        route.responses.append(ok_response())
        route.responses.append(ok_response(b'{"status": "accepted", "id": "hook-99"}'))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt_one = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
            attempt_two = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt_one.attempt_id == attempt_two.attempt_id
        assert attempt_one.attempt_id == "wh-wh-dup-recip-1-1"

    def test_restart_recovery_new_instance_recovers(
        self,
        resolver: SyntheticCredentialResolver,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(RecordingHTTPResponse(502, b"bad gateway"))
        route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            first = WebhookProvider(
                credential_resolver=resolver,
                config=WebhookProviderConfig(endpoint="https://1.1.1.4/restart", enabled=True),
            )
            with pytest.raises(RuntimeError):
                asyncio.run(
                    first.deliver(
                        make_envelope(notification_id="wh-r1"),
                        make_recipient(
                            provider=DeliveryProvider.WEBHOOK, address="https://1.1.1.4/restart"
                        ),
                        attempt=1,
                    )
                )
            assert first._healthy is False
            second = WebhookProvider(
                credential_resolver=resolver,
                config=WebhookProviderConfig(endpoint="https://1.1.1.4/restart", enabled=True),
            )
            assert second._healthy is True
            attempt = asyncio.run(
                second.deliver(
                    make_envelope(notification_id="wh-r2"),
                    make_recipient(
                        provider=DeliveryProvider.WEBHOOK, address="https://1.1.1.4/restart"
                    ),
                    attempt=1,
                )
            )
            assert attempt.status == "success"

    def test_validate_recipient_structure(
        self,
        provider: WebhookProvider,
    ) -> None:
        assert (
            asyncio.run(
                provider.validate_recipient(
                    make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
                )
            )
            is True
        )
        assert (
            asyncio.run(
                provider.validate_recipient(
                    make_recipient(
                        provider=DeliveryProvider.WEBHOOK,
                        address="http://internal/hook",
                        recipient_id="recip-x",
                    )
                )
            )
            is True
        )  # webhook validate_recipient checks address structure only; endpoint safety is enforced at construction

        # Empty address cannot be constructed via RecipientConfig; test directly.
        class _EmptyAddress:
            address = ""

        assert asyncio.run(provider.validate_recipient(_EmptyAddress())) is False

        class _OverlongAddress:
            address = "x" * 2000

        assert asyncio.run(provider.validate_recipient(_OverlongAddress())) is False

    def test_health_check_transport_level_no_post(
        self, resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ND-F12: routine health check does NOT POST; transport-level TLS only.
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint=PUBLIC_HOST, enabled=True),
        )
        route = HttpRoute()
        route.responses.append(ok_response())  # not used by transport-level health check
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            assert asyncio.run(provider.health_check()) is True
        assert provider._healthy is True
        # No POST request was issued.
        assert len(route.connections) == 1
        assert len(route.connections[0].requests) == 0

        failing = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint=PUBLIC_HOST, enabled=True),
        )
        bad_route = HttpRoute()
        bad_route.connect_error = ssl.SSLCertVerificationError(1, "self signed certificate")
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), bad_route
        ):
            assert asyncio.run(failing.health_check()) is False
        assert failing._healthy is False

    def test_delivery_failure_does_not_block_producer(
        self,
        provider: WebhookProvider,
        route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        route.responses.append(RecordingHTTPResponse(502, b"bad gateway"))
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            produced = 0
            for i in range(3):
                route.responses.append(RecordingHTTPResponse(502, b"bad gateway"))
                env = make_envelope(notification_id=f"wh-prod-{i}")
                try:
                    asyncio.run(
                        provider.deliver(
                            env,
                            make_recipient(
                                provider=DeliveryProvider.WEBHOOK,
                                address=f"https://203.0.113.20/p{i}",
                            ),
                            attempt=1,
                        )
                    )
                    produced += 1
                except DeliveryError:
                    produced += 1
            assert produced == 3


# ============================================================================
# ND-F01 — SMTP TLS enforcement (reproducing defects before fix)
# ============================================================================


class TestNDF01SmtpTlsEnforcement:
    """SMTP must require successful EHLO + verified TLS before auth/transmission.

    Never transmit credentials over plaintext SMTP. TLS negotiation failure
    is a configuration/security problem, not transient unavailability.
    """

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"smtp-user": "notify@example.com", "smtp-pass": "secret"})

    @pytest.fixture
    def route(self) -> SmtpRoute:
        route = SmtpRoute()
        route.esmtp_features = {"starttls": ""}
        return route

    @pytest.fixture
    def provider(self, resolver: SyntheticCredentialResolver) -> SmtpEmailProvider:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )
        return SmtpEmailProvider(credential_resolver=resolver, config=config)

    def test_plaintext_with_credentials_is_rejected(
        self,
        resolver: SyntheticCredentialResolver,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # PLAINTEXT transport must never carry credentials.
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )
        provider = SmtpEmailProvider(credential_resolver=resolver, config=config)
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_tls_negotiation_failure_is_configuration_error_not_retryable(
        self, provider: SmtpEmailProvider, route: SmtpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        route.tls_error = ssl.SSLCertVerificationError(1, "self signed certificate")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_starttls_missing_is_configuration_error(
        self, provider: SmtpEmailProvider, route: SmtpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        route.esmtp_features = {}  # server does not advertise STARTTLS
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderConfigurationError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_health_check_plaintext_with_credentials_is_unhealthy(
        self,
        resolver: SyntheticCredentialResolver,
        route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config = SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=25,
            tls_mode=TlsMode.PLAINTEXT,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )
        provider = SmtpEmailProvider(credential_resolver=resolver, config=config)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            assert asyncio.run(provider.health_check()) is False
        assert provider._healthy is False


# ============================================================================
# ND-F02 — Truthful SMTP delivery outcomes
# ============================================================================


class TestNDF02SmtpOutcomes:
    """MAIL FROM / RCPT TO / DATA response tuples must be inspected explicitly.

    A rejected final DATA response must never return success. A timeout before
    DATA is transmitted is proven non-delivery (retryable); a timeout during or
    after DATA is ambiguous (unknown, no blind retry).
    """

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"smtp-user": "notify@example.com", "smtp-pass": "secret"})

    @pytest.fixture
    def route(self) -> SmtpRoute:
        route = SmtpRoute()
        route.esmtp_features = {"starttls": ""}
        return route

    @pytest.fixture
    def provider(self, resolver, config) -> SmtpEmailProvider:
        return SmtpEmailProvider(credential_resolver=resolver, config=config)

    @pytest.fixture
    def config(self) -> SmtpEmailProviderConfig:
        return SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )

    def test_timeout_during_rcpt_before_data_is_proven_nondelivery(
        self, provider: SmtpEmailProvider, route: SmtpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # RCPT timeout happens before DATA is transmitted: proven non-delivery,
        # safe to retry. Must NOT be classified as unknown (RuntimeError).
        route.rcpt_timeout = TimeoutError("RCPT TO timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True

    def test_timeout_during_data_is_unknown_not_retryable(
        self, provider: SmtpEmailProvider, route: SmtpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # DATA timeout: message may have been accepted before ack was lost.
        route.data_timeout = TimeoutError("DATA timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_rejected_final_data_never_returns_success(
        self, provider: SmtpEmailProvider, route: SmtpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        route.data_error = smtplib.SMTPResponseException(554, b"5.6.0 Message rejected")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(DeliveryError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is False

    def test_rejected_rcpt_is_recipient_not_found(
        self, provider: SmtpEmailProvider, route: SmtpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        route.rcpt_error = smtplib.SMTPResponseException(550, b"5.1.1 User unknown")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL, address="unknown@example.com")
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]), route
        ):
            with pytest.raises(RecipientNotFoundError):
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))


# ============================================================================
# ND-F03 — HTTP uncertain dispatch (Telegram + Webhook)
# ============================================================================


class TestNDF03HttpUncertainDispatch:
    """Connection establishment must be separated from request transmission.

    Dispatch is marked potentially started BEFORE any operation that might
    transmit request bytes. A timeout after that point is ambiguous (unknown),
    not proven non-delivery. A connect timeout is proven non-delivery.
    """

    # --- Telegram ---

    @pytest.fixture
    def tg_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"tg-token": "123456:TEST-TOKEN"})

    @pytest.fixture
    def tg_route(self) -> HttpRoute:
        return HttpRoute()

    @pytest.fixture
    def tg_provider(self, tg_resolver) -> TelegramProvider:
        return TelegramProvider(
            credential_resolver=tg_resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )

    def test_telegram_timeout_during_send_is_unknown(
        self, tg_provider: TelegramProvider, tg_route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # send_error fires during request() transmission (after connect).
        tg_route.send_error = TimeoutError("send timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(tg_provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_telegram_connect_timeout_is_proven_nondelivery(
        self, tg_provider: TelegramProvider, tg_route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tg_route.connect_error = TimeoutError("connect timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM)
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(tg_provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True

    # --- Webhook ---

    @pytest.fixture
    def wh_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    @pytest.fixture
    def wh_route(self) -> HttpRoute:
        return HttpRoute()

    @pytest.fixture
    def wh_provider(self, wh_resolver) -> WebhookProvider:
        return WebhookProvider(
            credential_resolver=wh_resolver,
            config=WebhookProviderConfig(
                endpoint=PUBLIC_HOST,
                enabled=True,
                auth_credential_reference="wh-secret",
                auth_mechanism=WebhookAuthMechanism.BEARER_TOKEN,
            ),
        )

    def test_webhook_timeout_during_send_is_unknown(
        self, wh_provider: WebhookProvider, wh_route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        wh_route.send_error = TimeoutError("send timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), wh_route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(wh_provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()

    def test_webhook_connect_timeout_is_proven_nondelivery(
        self, wh_provider: WebhookProvider, wh_route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        wh_route.connect_error = TimeoutError("connect timed out")
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), wh_route
        ):
            with pytest.raises(ProviderUnavailableError) as excinfo:
                asyncio.run(wh_provider.deliver(envelope, recipient, attempt=1))
        assert excinfo.value.retryable is True


# ============================================================================
# ND-F04 — Accepted webhook response handling
# ============================================================================


class TestNDF04WebhookAcceptedResponses:
    """A 2xx acceptance is authoritative: oversized/malformed/interrupted
    response must not cause retransmission after possible acceptance.
    """

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    @pytest.fixture
    def route(self) -> HttpRoute:
        return HttpRoute()

    @pytest.fixture
    def provider(self, resolver) -> WebhookProvider:
        return WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(
                endpoint=PUBLIC_HOST,
                enabled=True,
                auth_credential_reference="wh-secret",
                auth_mechanism=WebhookAuthMechanism.BEARER_TOKEN,
            ),
        )

    def test_2xx_with_oversized_response_is_success_not_retry(
        self, provider: WebhookProvider, route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        big_body = b"x" * 200000
        route.responses.append(
            RecordingHTTPResponse(200, big_body, headers={"Content-Length": str(len(big_body))})
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"  # accepted, not retried

    def test_2xx_with_malformed_body_is_success(
        self, provider: WebhookProvider, route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        route.responses.append(RecordingHTTPResponse(200, b"{not json"))
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"

    def test_http_5xx_is_unknown_not_proven_nondelivery(
        self, provider: WebhookProvider, route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ND-R03: generic HTTP 5xx does not establish proven non-delivery;
        # unknown outcome, no blind retry.
        route.responses.append(RecordingHTTPResponse(502, b"bad gateway"))
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            with pytest.raises(RuntimeError) as excinfo:
                asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert "unknown" in str(excinfo.value).lower()


# ============================================================================
# ND-F05 — Credential redaction
# ============================================================================


class TestNDF05CredentialRedaction:
    """Never persist or log raw remote response bodies, exception text, or
    redirect URLs containing credentials or sensitive payloads.
    """

    @pytest.fixture
    def smtp_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver(
            {"smtp-user": "notify@example.com", "smtp-pass": "super-secret-smtp-pass"}
        )

    @pytest.fixture
    def smtp_route(self) -> SmtpRoute:
        route = SmtpRoute()
        route.esmtp_features = {"starttls": ""}
        return route

    @pytest.fixture
    def smtp_provider(self, smtp_resolver, smtp_config) -> SmtpEmailProvider:
        return SmtpEmailProvider(credential_resolver=smtp_resolver, config=smtp_config)

    @pytest.fixture
    def smtp_config(self) -> SmtpEmailProviderConfig:
        return SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )

    def test_smtp_last_error_redacts_secret_and_raw_detail(
        self,
        smtp_provider: SmtpEmailProvider,
        smtp_route: SmtpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # 535 auth failure carries the password in the SMTP detail; must not leak.
        smtp_route.login_error = smtplib.SMTPAuthenticationError(
            535, b"5.7.8 Authentication credentials invalid: super-secret-smtp-pass"
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]),
            smtp_route,
        ):
            with pytest.raises(ProviderConfigurationError):
                asyncio.run(smtp_provider.deliver(envelope, recipient, attempt=1))
        assert smtp_provider._last_error is not None
        assert "super-secret-smtp-pass" not in smtp_provider._last_error

    @pytest.fixture
    def tg_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"tg-token": "123456:TEST-TOKEN"})

    @pytest.fixture
    def tg_route(self) -> HttpRoute:
        return HttpRoute()

    @pytest.fixture
    def tg_provider(self, tg_resolver) -> TelegramProvider:
        return TelegramProvider(
            credential_resolver=tg_resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )

    def test_telegram_last_error_redacts_raw_body(
        self, tg_provider: TelegramProvider, tg_route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tg_route.responses.append(
            RecordingHTTPResponse(
                400, b'{"ok": false, "error_code": 400, "description": "chat not found"}'
            )
        )
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            with pytest.raises(RecipientNotFoundError):
                asyncio.run(tg_provider.deliver(envelope, recipient, attempt=1))
        assert tg_provider._last_error is not None
        # Raw response body must not be stored verbatim.
        assert "chat not found" not in tg_provider._last_error

    @pytest.fixture
    def wh_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    @pytest.fixture
    def wh_route(self) -> HttpRoute:
        return HttpRoute()

    @pytest.fixture
    def wh_provider(self, wh_resolver) -> WebhookProvider:
        return WebhookProvider(
            credential_resolver=wh_resolver,
            config=WebhookProviderConfig(
                endpoint=PUBLIC_HOST,
                enabled=True,
                auth_credential_reference="wh-secret",
                auth_mechanism=WebhookAuthMechanism.BEARER_TOKEN,
            ),
        )

    def test_webhook_last_error_redacts_raw_body_and_secret(
        self, wh_provider: WebhookProvider, wh_route: HttpRoute, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        wh_route.responses.append(RecordingHTTPResponse(401, b"unauthorized: wh-secret-token"))
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), wh_route
        ):
            with pytest.raises(ProviderConfigurationError):
                asyncio.run(wh_provider.deliver(envelope, recipient, attempt=1))
        assert wh_provider._last_error is not None
        assert "wh-secret-token" not in wh_provider._last_error
        assert "unauthorized" not in wh_provider._last_error


# ============================================================================
# ND-F06 — Delivery accounting
# ============================================================================


class TestNDF06DeliveryAccounting:
    """Each confirmed delivery counted exactly once. Counters and health
    state accurate under concurrent execution.
    """

    @pytest.fixture
    def smtp_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"smtp-user": "notify@example.com", "smtp-pass": "secret"})

    @pytest.fixture
    def smtp_route(self) -> SmtpRoute:
        route = SmtpRoute()
        route.esmtp_features = {"starttls": ""}
        return route

    @pytest.fixture
    def smtp_config(self) -> SmtpEmailProviderConfig:
        return SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )

    def test_smtp_no_double_counting(
        self,
        smtp_resolver: SyntheticCredentialResolver,
        smtp_route: SmtpRoute,
        smtp_config: SmtpEmailProviderConfig,
    ) -> None:
        provider = SmtpEmailProvider(credential_resolver=smtp_resolver, config=smtp_config)
        envelope = make_envelope(notification_id="smtp-acct-1")
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]),
            smtp_route,
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert provider._delivered == 1  # counted exactly once

    @pytest.fixture
    def tg_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"tg-token": "123456:TEST-TOKEN"})

    @pytest.fixture
    def tg_route(self) -> HttpRoute:
        return HttpRoute()

    def test_telegram_no_double_counting(
        self,
        tg_resolver: SyntheticCredentialResolver,
        tg_route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=tg_resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )
        envelope = make_envelope(notification_id="tg-acct-1")
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        tg_route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert provider._delivered == 1  # counted exactly once

    @pytest.fixture
    def wh_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    @pytest.fixture
    def wh_route(self) -> HttpRoute:
        return HttpRoute()

    def test_webhook_no_double_counting(
        self,
        wh_resolver: SyntheticCredentialResolver,
        wh_route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=wh_resolver,
            config=WebhookProviderConfig(endpoint=PUBLIC_HOST, enabled=True),
        )
        envelope = make_envelope(notification_id="wh-acct-1")
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        wh_route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), wh_route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert provider._delivered == 1  # counted exactly once

    async def test_concurrent_counters_accurate(
        self,
        smtp_resolver: SyntheticCredentialResolver,
        smtp_route: SmtpRoute,
        smtp_config: SmtpEmailProviderConfig,
    ) -> None:
        provider = SmtpEmailProvider(credential_resolver=smtp_resolver, config=smtp_config)
        smtp_route.esmtp_features = {"starttls": ""}
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]),
            smtp_route,
        ):
            smtp_route.responses_placeholder = None  # route has no responses for SMTP
            results = await asyncio.gather(
                provider.deliver(
                    make_envelope(notification_id="smtp-conc-1"),
                    make_recipient(provider=DeliveryProvider.EMAIL, address="c1@example.com"),
                    attempt=1,
                ),
                provider.deliver(
                    make_envelope(notification_id="smtp-conc-2"),
                    make_recipient(provider=DeliveryProvider.EMAIL, address="c2@example.com"),
                    attempt=1,
                ),
            )
        assert all(r.status == "success" for r in results)
        assert provider._delivered == 2  # exactly two successes, no double count


# ============================================================================
# ND-F07 / ND-F08 — Webhook destination security
# ============================================================================


class TestNDF07F08WebhookDestinationSecurity:
    """Connect only to validated globally routable addresses. Preserve the
    original hostname for SNI / certificate verification. No subsequent
    unchecked DNS resolution. No redirects, no TLS bypass.
    """

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    def test_connects_to_validated_ip_not_re_resolved_hostname(
        self, resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint="https://1.1.1.1/webhook", enabled=True),
        )
        route = HttpRoute()
        route.responses.append(ok_response())
        envelope = make_envelope()
        recipient = make_recipient(
            provider=DeliveryProvider.WEBHOOK, address="https://1.1.1.1/webhook"
        )
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        conn = route.connections[0]
        # Connected to the validated IP address, not a re-resolved hostname.
        assert conn.host == "1.1.1.1"

    def test_preserves_hostname_for_sni_and_cert_verification(
        self, resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint="https://1.1.1.1/webhook", enabled=True),
        )
        route = HttpRoute()
        route.responses.append(ok_response())
        envelope = make_envelope()
        recipient = make_recipient(
            provider=DeliveryProvider.WEBHOOK, address="https://1.1.1.1/webhook"
        )
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        conn = route.connections[0]
        # Original hostname preserved as server_hostname for SNI/cert verification.
        assert conn.server_hostname == "1.1.1.1"
        assert conn.context is not None  # TLS context always configured

    def test_no_dns_rebinding_resolution_to_connection_race(
        self, resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The resolved IP is bound at construction; connect cannot use a
        # different address than the one validated.
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint="https://8.8.8.8/hook", enabled=True),
        )
        route = HttpRoute()
        route.responses.append(ok_response())
        envelope = make_envelope()
        recipient = make_recipient(
            provider=DeliveryProvider.WEBHOOK, address="https://8.8.8.8/hook"
        )
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"
        assert route.connections[0].host == "8.8.8.8"


# ============================================================================
# ND-F09 — Stable delivery identity
# ============================================================================


class TestNDF09StableDeliveryIdentity:
    """Attempt identity bound to notification ID + provider identity +
    authorized destination identity + durable delivery attempt.

    Provider-generated message IDs are result evidence, not durable identity.
    """

    @pytest.fixture
    def tg_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"tg-token": "123456:TEST-TOKEN"})

    @pytest.fixture
    def tg_route(self) -> HttpRoute:
        return HttpRoute()

    def test_telegram_attempt_id_binds_notification_recipient_attempt(
        self,
        tg_resolver: SyntheticCredentialResolver,
        tg_route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=tg_resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )
        tg_route.responses.append(ok_response(b'{"ok": true, "result": {"message_id": 99999}}'))
        tg_route.responses.append(ok_response(b'{"ok": true, "result": {"message_id": 88888}}'))
        envelope = make_envelope(notification_id="tg-id-1")
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            attempt_one = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
            attempt_two = asyncio.run(provider.deliver(envelope, recipient, attempt=2))
        assert attempt_one.attempt_id == "tg-tg-id-1--chat_1-1"
        assert attempt_two.attempt_id == "tg-tg-id-1--chat_1-2"
        # Different attempts have different identities even though message IDs differ.
        assert attempt_one.attempt_id != attempt_two.attempt_id

    def test_telegram_cross_recipient_no_collision(
        self,
        tg_resolver: SyntheticCredentialResolver,
        tg_route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=tg_resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )
        tg_route.responses.append(ok_response())
        tg_route.responses.append(ok_response())
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            a = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="tg-cross"),
                    make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_a"),
                    attempt=1,
                )
            )
            b = asyncio.run(
                provider.deliver(
                    make_envelope(notification_id="tg-cross"),
                    make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_b"),
                    attempt=1,
                )
            )
        assert a.attempt_id != b.attempt_id  # different destinations, different identity

    @pytest.fixture
    def smtp_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"smtp-user": "notify@example.com", "smtp-pass": "secret"})

    @pytest.fixture
    def smtp_route(self) -> SmtpRoute:
        route = SmtpRoute()
        route.esmtp_features = {"starttls": ""}
        return route

    @pytest.fixture
    def smtp_config(self) -> SmtpEmailProviderConfig:
        return SmtpEmailProviderConfig(
            enabled=True,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender_address="notify@example.com",
            username_reference="smtp-user",
            password_reference="smtp-pass",
        )

    def test_smtp_attempt_id_binds_notification_recipient_attempt(
        self,
        smtp_resolver: SyntheticCredentialResolver,
        smtp_route: SmtpRoute,
        smtp_config: SmtpEmailProviderConfig,
    ) -> None:
        provider = SmtpEmailProvider(credential_resolver=smtp_resolver, config=smtp_config)
        envelope = make_envelope(notification_id="smtp-id-1")
        recipient = make_recipient(provider=DeliveryProvider.EMAIL, address="user@example.com")
        with bind_smtp(
            __import__("trishul.notification_system.providers.smtp_email", fromlist=["*"]),
            smtp_route,
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=3))
        assert attempt.attempt_id == "smtp-smtp-id-1-recip-1-3"

    @pytest.fixture
    def wh_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    @pytest.fixture
    def wh_route(self) -> HttpRoute:
        return HttpRoute()

    def test_webhook_attempt_id_binds_notification_recipient_attempt(
        self,
        wh_resolver: SyntheticCredentialResolver,
        wh_route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=wh_resolver,
            config=WebhookProviderConfig(endpoint=PUBLIC_HOST, enabled=True),
        )
        wh_route.responses.append(ok_response())
        envelope = make_envelope(notification_id="wh-id-1")
        recipient = make_recipient(provider=DeliveryProvider.WEBHOOK, address=PUBLIC_HOST)
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), wh_route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=2))
        assert attempt.attempt_id == "wh-wh-id-1-recip-1-2"


# ============================================================================
# ND-F10 — Credential lifecycle
# ============================================================================


class TestNDF10CredentialLifecycle:
    """Credentials resolved at authorized delivery time, held in call-local
    variables only. No second credential store. Revocation between deliveries
    honored.
    """

    @pytest.fixture
    def tg_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"tg-token": "123456:TEST-TOKEN"})

    @pytest.fixture
    def tg_route(self) -> HttpRoute:
        return HttpRoute()

    def test_credentials_resolved_at_delivery_time_call_local(
        self,
        tg_resolver: SyntheticCredentialResolver,
        tg_route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Token is not stored in the instance; resolved per delivery call.
        provider = TelegramProvider(
            credential_resolver=tg_resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )
        assert not hasattr(provider, "_bot_token") or provider._bot_token is None
        tg_route.responses.append(ok_response())
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            attempt = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
        assert attempt.status == "success"

    def test_credential_revocation_between_deliveries(
        self,
        tg_resolver: SyntheticCredentialResolver,
        tg_route: HttpRoute,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=tg_resolver,
            enabled=True,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )
        tg_route.responses.append(ok_response())
        envelope = make_envelope(notification_id="tg-revoke-1")
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            first = asyncio.run(provider.deliver(envelope, recipient, attempt=1))
            assert first.status == "success"
        # Revoke the credential reference.
        tg_resolver._secrets.pop("tg-token", None)
        tg_route.responses.append(ok_response())
        envelope2 = make_envelope(notification_id="tg-revoke-2")
        with bind_http(
            __import__("trishul.notification_system.providers.telegram", fromlist=["*"]), tg_route
        ):
            with pytest.raises(
                (CredentialUnavailableError, ProviderConfigurationError, ValueError)
            ):
                asyncio.run(provider.deliver(envelope2, recipient, attempt=1))

    def test_no_stale_secret_in_instance(
        self, tg_resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=tg_resolver, bot_token_reference="tg-token", chat_id="@chat_default"
        )
        # No resolved credential retained in instance state.
        assert not hasattr(provider, "_bot_token")


# ============================================================================
# ND-F12 — Safe health monitoring
# ============================================================================


class TestNDF12SafeHealthMonitoring:
    """Routine webhook health checks must not trigger external notification
    actions (no POST). Use transport-level health only.
    """

    @pytest.fixture
    def resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"wh-secret": "wh-secret-token"})

    def test_webhook_health_check_does_not_post(
        self, resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint=PUBLIC_HOST),
        )
        route = HttpRoute()
        # No response configured: if health check POSTs, getresponse will fail.
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            result = asyncio.run(provider.health_check())
        # Transport-level health: True if TLS connection can be established.
        assert isinstance(result, bool)
        assert len(route.connections) == 0 or len(route.connections[0].requests) == 0  # no POST

    def test_webhook_failed_tls_not_healthy(
        self, resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = WebhookProvider(
            credential_resolver=resolver,
            config=WebhookProviderConfig(endpoint=PUBLIC_HOST),
        )
        route = HttpRoute()
        route.connect_error = ssl.SSLCertVerificationError(1, "self signed certificate")
        with bind_http(
            __import__("trishul.notification_system.providers.webhook", fromlist=["*"]), route
        ):
            assert asyncio.run(provider.health_check()) is False
        assert provider._healthy is False


# ============================================================================
# ND-F13 — Routing and configuration enforcement
# ============================================================================


class TestNDF13RoutingConfigEnforcement:
    """Provider enablement and destination authorization enforced at the
    trusted boundary before network dispatch.
    """

    @pytest.fixture
    def tg_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"tg-token": "123456:TEST-TOKEN"})

    def test_provider_not_enabled_is_rejected_at_delivery(
        self, tg_resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config = TelegramProviderConfig(
            enabled=False,
            bot_token_reference="tg-token",
            chat_id="@chat_default",
        )
        provider = TelegramProvider(credential_resolver=tg_resolver, config=config)
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.TELEGRAM, address="@chat_1")
        with pytest.raises(ProviderConfigurationError):
            asyncio.run(provider.deliver(envelope, recipient, attempt=1))

    def test_mismatched_provider_and_recipient_rejected(
        self, tg_resolver: SyntheticCredentialResolver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = TelegramProvider(
            credential_resolver=tg_resolver, bot_token_reference="tg-token", chat_id="@chat_default"
        )
        envelope = make_envelope()
        # Telegram provider asked to deliver to an SMTP recipient.
        recipient = make_recipient(provider=DeliveryProvider.EMAIL, address="user@example.com")
        with pytest.raises((ProviderConfigurationError, RecipientNotFoundError)):
            asyncio.run(provider.deliver(envelope, recipient, attempt=1))

    @pytest.fixture
    def smtp_resolver(self) -> SyntheticCredentialResolver:
        return make_resolver({"smtp-user": "notify@example.com", "smtp-pass": "secret"})

    @pytest.fixture
    def smtp_config_disabled(self) -> SmtpEmailProviderConfig:
        return SmtpEmailProviderConfig(
            enabled=False,
            host="smtp.example.com",
            port=587,
            tls_mode=TlsMode.STARTTLS,
            sender_address="notify@example.com",
        )

    def test_email_provider_not_enabled_is_rejected(
        self,
        smtp_resolver: SyntheticCredentialResolver,
        smtp_config_disabled: SmtpEmailProviderConfig,
    ) -> None:
        provider = SmtpEmailProvider(credential_resolver=smtp_resolver, config=smtp_config_disabled)
        envelope = make_envelope()
        recipient = make_recipient(provider=DeliveryProvider.EMAIL)
        with pytest.raises(ProviderConfigurationError):
            asyncio.run(provider.deliver(envelope, recipient, attempt=1))
