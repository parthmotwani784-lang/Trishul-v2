"""Telegram Bot API delivery provider.

Delivers plain-text notifications via the Telegram ``sendMessage`` method
over HTTPS with certificate verification. No real Telegram messages are
sent in qualification: tests inject a synthetic transport.

Provider-specific idempotency limitation: the Telegram Bot API has no
idempotency key for ``sendMessage``, so a retry after an ambiguous
outcome may deliver a duplicate message. Unknown outcomes are therefore
reported as ``unknown`` (no blind retry) rather than retried.
Telegram API acceptance confirms the message was queued by Telegram, not
that the recipient read it.
"""

from __future__ import annotations

import asyncio
import html
import http.client
import json
import logging
import ssl
from datetime import UTC, datetime
from typing import Any

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import (
    DeliveryAttempt,
    DeliveryProvider,
)
from ..ports.provider import (
    DeliveryError,
    DeliveryProviderPort,
    PayloadTooLargeError,
    ProviderConfigurationError,
    ProviderUnavailableError,
    RecipientNotFoundError,
)
from .credentials import CredentialResolver, CredentialUnavailableError

logger = logging.getLogger(__name__)

TELEGRAM_API_HOST = "api.telegram.org"
TELEGRAM_MAX_MESSAGE_CHARS = 4096
TELEGRAM_CONNECT_TIMEOUT = 10.0
TELEGRAM_READ_TIMEOUT = 20.0


def _redact(value: str) -> str:
    """Redact all but the last four characters of a secret for diagnostics."""
    if not value:
        return ""
    return "*" * max(0, len(value) - 4) + value[-4:]


def _escape_html(text: str) -> str:
    """Escape a message body for safe HTML parse mode."""
    return html.escape(text, quote=False)


class TelegramProvider(DeliveryProviderPort):
    """Telegram Bot API delivery adapter."""

    def __init__(
        self,
        *,
        credential_resolver: CredentialResolver,
        bot_token_reference: str,
        chat_id: str,
        parse_mode: str = "HTML",
        max_message_chars: int = TELEGRAM_MAX_MESSAGE_CHARS,
        connect_timeout_seconds: float = TELEGRAM_CONNECT_TIMEOUT,
        read_timeout_seconds: float = TELEGRAM_READ_TIMEOUT,
    ) -> None:
        """Initialize the Telegram provider.

        The bot token is resolved through the credential resolver and held in
        memory only; the reference is never logged.
        """
        try:
            self._bot_token = credential_resolver.resolve(bot_token_reference)
        except (CredentialUnavailableError, ValueError) as error:
            raise ProviderConfigurationError(
                f"Telegram bot token reference unavailable: {bot_token_reference!r}",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
                original_error=error,
            ) from error

        self._chat_id = chat_id
        self._parse_mode = parse_mode
        self._max_message_chars = max(1, min(max_message_chars, TELEGRAM_MAX_MESSAGE_CHARS))
        self._connect_timeout = connect_timeout_seconds
        self._read_timeout = read_timeout_seconds

        self._delivered: int = 0
        self._failures: int = 0
        self._last_error: str | None = None
        self._healthy = True

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.TELEGRAM

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return self._max_message_chars

    def _target_chat_id(self, recipient: RecipientConfig) -> str:
        return (recipient.address or "").strip() or self._chat_id

    def _validate_target(self, chat_id: str) -> None:
        if not chat_id:
            raise RecipientNotFoundError(
                "Telegram recipient has no chat_id",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id or "<none>",
            )

    def _send_sync(
        self,
        chat_id: str,
        text: str,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        """Synchronous HTTPS call to Telegram sendMessage (runs in a thread)."""
        self._validate_target(chat_id)

        if len(text) > self._max_message_chars:
            raise PayloadTooLargeError(
                f"Telegram message exceeds {self._max_message_chars} characters "
                f"(got {len(text)})",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
            )

        payload = json.dumps(
            {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": self._parse_mode,
                "disable_web_page_preview": True,
            },
            ensure_ascii=False,
        ).encode("utf-8")

        # Connect timeout then read timeout, distinguished so a connect failure
        # is proven non-delivery (retryable) while a response-loss timeout is
        # ambiguous (unknown, no blind retry).
        conn = http.client.HTTPSConnection(
            TELEGRAM_API_HOST,
            timeout=self._connect_timeout,
            context=ssl.create_default_context(),
        )
        try:
            headers_sent = False
            try:
                conn.request(
                    "POST",
                    f"/bot{self._bot_token}/sendMessage",
                    body=payload,
                    headers={
                        "Content-Type": "application/json; charset=utf-8",
                        "Content-Length": str(len(payload)),
                    },
                )
                # request() returned: the request was sent. Any later timeout
                # is ambiguous because Telegram may have accepted the message.
                headers_sent = True
                conn.sock.settimeout(timeout_seconds if timeout_seconds else self._read_timeout)
                response = conn.getresponse()
                body = response.read()
            except TimeoutError as error:
                if headers_sent:
                    # Ambiguous: re-raise so deliver reports unknown (no retry).
                    raise
                raise ProviderUnavailableError(
                    f"Telegram connect timeout to {TELEGRAM_API_HOST}: {error}",
                    provider=DeliveryProvider.TELEGRAM,
                    recipient=chat_id,
                ) from error
        finally:
            conn.close()

        status = response.status
        if 200 <= status < 300:
            try:
                result = json.loads(body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                result = {}
            if not result.get("ok", False):
                return self._handle_api_error(result, chat_id)
            message = (result.get("result") or {}).get("message_id")
            self._delivered += 1
            self._last_error = None
            return {
                "ok": True,
                "status": status,
                "message_id": message,
                "provider": "telegram",
            }
        return self._handle_api_error(
            {"ok": False, "error_code": status, "description": body.decode("utf-8", "replace")},
            chat_id,
        )

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Deliver a notification to a Telegram chat."""
        chat_id = self._target_chat_id(recipient)
        text = envelope.payload.message
        if self._parse_mode == "HTML":
            text = _escape_html(text)

        attempted_at = datetime.now(UTC)
        timeout = timeout_seconds if timeout_seconds and timeout_seconds > 0 else self._read_timeout

        try:
            outcome = await asyncio.to_thread(self._send_sync, chat_id, text, timeout)
        except PayloadTooLargeError:
            raise
        except ProviderConfigurationError:
            raise
        except RecipientNotFoundError:
            raise
        except DeliveryError:
            raise
        except Exception as error:
            # Ambiguous outcome: the request may have reached Telegram before
            # the acknowledgement was lost. Report unknown (no blind retry).
            self._failures += 1
            self._last_error = f"{type(error).__name__}: {error}"
            self._healthy = False
            raise RuntimeError(
                f"Telegram delivery outcome unknown for {chat_id}: {error}"
            ) from error

        completed_at = datetime.now(UTC)
        latency_ms = int((completed_at - attempted_at).total_seconds() * 1000)
        self._delivered += 1
        self._last_error = None
        self._healthy = True
        return DeliveryAttempt(
            attempt_id=f"tg-{outcome.get('message_id', 'unknown')}-{attempt}",
            notification_id=envelope.notification_id,
            provider=self.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=attempted_at,
            completed_at=completed_at,
            status="success",
            response_data={
                "provider": "telegram",
                "status": outcome.get("status"),
                "message_id": outcome.get("message_id"),
                "chat_id": _redact(chat_id),
            },
            latency_ms=latency_ms,
        )

    def _handle_api_error(self, result: dict[str, Any], chat_id: str) -> dict[str, Any]:
        """Classify a non-ok Telegram API response; raise the matching error."""
        error_code = int(result.get("error_code", 0) or 0)
        description = str(result.get("description", "") or "")
        parameters = result.get("parameters") or {}
        retry_after = parameters.get("retry_after")

        self._failures += 1
        self._healthy = False

        if error_code == 429:
            self._last_error = f"telegram rate limited (retry_after={retry_after}): {description}"
            raise ProviderUnavailableError(
                f"Telegram rate limited for {_redact(chat_id)}: {description}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
                original_error=None,
            )
        if error_code in (401, 403):
            self._last_error = f"telegram authentication failure: {description}"
            raise ProviderConfigurationError(
                f"Telegram authentication failed for {_redact(chat_id)}: {description}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
            )
        if error_code == 400:
            # Bad request: typically an invalid chat_id or malformed message.
            self._last_error = f"telegram request rejected: {description}"
            raise RecipientNotFoundError(
                f"Telegram rejected message for {_redact(chat_id)}: {description}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
            )
        if 500 <= error_code < 600:
            self._last_error = f"telegram server error {error_code}: {description}"
            raise ProviderUnavailableError(
                f"Telegram server error {error_code} for {_redact(chat_id)}: {description}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
            )
        # Any other 4xx: definitive rejection, no retry.
        self._last_error = f"telegram error {error_code}: {description}"
        raise DeliveryError(
            f"Telegram API error {error_code} for {_redact(chat_id)}: {description}",
            provider=DeliveryProvider.TELEGRAM,
            recipient=chat_id,
            retryable=False,
        )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate that a recipient targets a usable Telegram chat."""
        chat_id = self._target_chat_id(recipient)
        if not chat_id:
            return False
        # Light structural check: Telegram chat IDs are numeric or username-like.
        return bool(chat_id) and len(chat_id) <= 256

    async def health_check(self) -> bool:
        """Check the Telegram bot token by calling getMe."""
        try:
            await asyncio.to_thread(self._get_me_sync)
            self._healthy = True
        except Exception as error:
            self._healthy = False
            logger.warning("Telegram health check failed: %s", error)
        return self._healthy

    def _get_me_sync(self) -> dict[str, Any]:
        conn = http.client.HTTPSConnection(
            TELEGRAM_API_HOST,
            timeout=self._connect_timeout,
            context=ssl.create_default_context(),
        )
        try:
            conn.request("GET", f"/bot{self._bot_token}/getMe")
            conn.sock.settimeout(self._read_timeout)
            response = conn.getresponse()
            body = response.read()
        finally:
            conn.close()
        if response.status != 200:
            raise ProviderUnavailableError(
                f"Telegram getMe returned {response.status}",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
            )
        result = json.loads(body.decode("utf-8"))
        if not isinstance(result, dict):
            raise ProviderConfigurationError(
                "Telegram getMe returned a non-object response",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
            )
        if not result.get("ok"):
            raise ProviderConfigurationError(
                f"Telegram bot token invalid: {result.get('description')}",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
            )
        return result

    async def get_delivery_metrics(self) -> dict[str, float]:
        return {
            "total_delivered": float(self._delivered),
            "total_failures": float(self._failures),
            "healthy": float(1 if self._healthy else 0),
        }
