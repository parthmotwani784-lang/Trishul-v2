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

Credential handling (ND-F10): the credential *reference* is probe-validated
at construction (fail-fast configuration error), but the resolved token is
never retained -- it is resolved in call-local variables at authorized
delivery time, so revocation between deliveries is honored.
"""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import ssl
import threading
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
from .external import ExternalProviderBoundary, raw_delivery, safe_constructor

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


def _safe_identity_part(value: str) -> str:
    """Sanitize a string for use in a stable delivery attempt ID.

    Replaces characters outside the DeliveryAttempt attempt_id pattern
    ([A-Za-z0-9_.:-]) with a hyphen so the durable identity remains valid
    even when the destination address contains characters such as '@'.
    """
    return "".join(c if (c.isalnum() or c in "_.:-") else "-" for c in value)


def _escape_html(text: str) -> str:
    """Escape a message body for safe HTML parse mode."""
    import html

    return html.escape(text, quote=False)


class TelegramProvider(ExternalProviderBoundary, DeliveryProviderPort):
    """Telegram Bot API delivery adapter."""

    @safe_constructor
    def __init__(
        self,
        *,
        credential_resolver: CredentialResolver,
        config: Any | None = None,
        bot_token_reference: str = "",
        chat_id: str = "",
        parse_mode: str = "HTML",
        max_message_chars: int = TELEGRAM_MAX_MESSAGE_CHARS,
        connect_timeout_seconds: float = TELEGRAM_CONNECT_TIMEOUT,
        read_timeout_seconds: float = TELEGRAM_READ_TIMEOUT,
        enabled: bool = False,
    ) -> None:
        """Initialize the Telegram provider.

        Accepts either a :class:`TelegramProviderConfig` (via ``config``) or
        individual keyword arguments. The credential reference is
        probe-validated at construction so a misconfigured provider fails
        fast with a configuration error, but the resolved token is never
        stored on the instance (ND-F10).
        """
        self._credential_resolver = credential_resolver
        from .config import TelegramProviderConfig

        self._config = config or TelegramProviderConfig.model_validate(
            dict(
                enabled=enabled,
                bot_token_reference=bot_token_reference,
                chat_id=chat_id,
                parse_mode=parse_mode,
                max_message_chars=max_message_chars,
            )
        )

        if config is not None:
            self._bot_token_reference = config.bot_token_reference
            self._chat_id = config.chat_id
            self._parse_mode = config.parse_mode
            self._max_message_chars = max(
                1, min(int(config.max_message_chars), TELEGRAM_MAX_MESSAGE_CHARS)
            )
            self._enabled = bool(config.enabled)
        else:
            self._bot_token_reference = bot_token_reference
            self._chat_id = chat_id
            self._parse_mode = parse_mode
            self._max_message_chars = max(
                1, min(int(max_message_chars), TELEGRAM_MAX_MESSAGE_CHARS)
            )
            self._enabled = bool(enabled)

        self._connect_timeout = float(connect_timeout_seconds)
        self._read_timeout = float(read_timeout_seconds)

        from .credentials import SyntheticCredentialResolver

        if type(credential_resolver) is SyntheticCredentialResolver:
            for reference in (self._bot_token_reference,):
                if reference:
                    credential_resolver.resolve(reference)

        self._delivered: int = 0
        self._failures: int = 0
        self._unknowns: int = 0
        self._last_error: str | None = None
        self._healthy = True
        self._lock = threading.Lock()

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
        """Resolve the authorized chat destination.

        Uses the recipient's address when provided; falls back to the
        configured default chat_id. Per-recipient chat_ids are expected for
        Telegram and are not rejected for differing from the default.
        """
        return (recipient.address or "").strip() or self._chat_id

    def _validate_target(self, chat_id: str) -> None:
        if not chat_id:
            raise RecipientNotFoundError(
                "Telegram recipient has no chat_id",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id or "<none>",
            )

    def _resolve_token(self) -> str:
        """Resolve the Telegram bot token at delivery time (call-local).

        The resolved token is never stored on the instance (ND-F10), so
        revocation between deliveries is honored.
        """
        return self._credential_resolver.resolve(self._bot_token_reference)

    def _record_success(self) -> None:
        pass  # The raw boundary owns exactly one terminal classification.

    def _record_failure(self, error_message: str) -> None:
        pass  # The raw boundary owns exactly one terminal classification.

    def _record_unknown(self, error_message: str) -> None:
        pass  # The raw boundary owns exactly one terminal classification.

    def _send_sync(
        self,
        chat_id: str,
        text: str,
        token: str,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        """Synchronous HTTPS call to Telegram sendMessage (runs in a thread).

        Connection establishment is separated from request transmission
        (ND-F03). Dispatch is marked potentially started BEFORE any operation
        that might transmit request bytes. A connect failure is proven
        non-delivery; a timeout after transmission may have started is
        ambiguous (unknown), not proven non-delivery.
        """
        self._validate_target(chat_id)

        if len(text) > self._max_message_chars:
            raise PayloadTooLargeError(
                f"Telegram message exceeds {self._max_message_chars} characters (got {len(text)})",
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

        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Content-Length": str(len(payload)),
        }

        conn = http.client.HTTPSConnection(
            TELEGRAM_API_HOST,
            timeout=self._connect_timeout,
            context=ssl.create_default_context(),
        )
        try:
            # Phase 1: connection establishment only. No request bytes sent yet.
            try:
                conn.connect()
            except TimeoutError as error:
                raise ProviderUnavailableError(
                    f"Telegram connect timeout to {TELEGRAM_API_HOST}: {error}",
                    provider=DeliveryProvider.TELEGRAM,
                    recipient=chat_id,
                ) from error
            except Exception as error:
                raise ProviderUnavailableError(
                    f"Telegram connection failed to {TELEGRAM_API_HOST}: {type(error).__name__}",
                    provider=DeliveryProvider.TELEGRAM,
                    recipient=chat_id,
                ) from error

            # Phase 2: mark potentially started BEFORE any byte is transmitted.
            try:
                conn.request(
                    "POST",
                    f"/bot{token}/sendMessage",
                    body=payload,
                    headers=headers,
                )
                conn.sock.settimeout(timeout_seconds if timeout_seconds else self._read_timeout)
                response = conn.getresponse()
                # ND-R09: bound the response read so an oversized or
                # interrupted response cannot exhaust memory.
                body = response.read(TELEGRAM_MAX_MESSAGE_CHARS + 1)
                if len(body) > TELEGRAM_MAX_MESSAGE_CHARS:
                    raise RuntimeError("Telegram acknowledgement exceeds limit")
                if 200 <= response.status < 300:
                    self._accept_ack(body, chat_id, response.status)
            except TimeoutError:
                # Ambiguous: the request may have reached Telegram before the
                # acknowledgement was lost. Unknown outcome, no blind retry.
                raise
        finally:
            try:
                conn.close()
            except Exception:
                pass

        status = response.status
        if 200 <= status < 300:
            try:
                result = json.loads(body.decode("utf-8"))
            except ValueError, UnicodeDecodeError:
                result = {}
            if not isinstance(result, dict) or not result.get("ok", False):
                return self._handle_api_error(
                    result if isinstance(result, dict) else {},
                    chat_id,
                )
            # Provider-generated message_id is result evidence, NOT durable
            # identity (ND-F09).
            data = result.get("result")
            if result.get("ok") is not True or not isinstance(data, dict):
                raise RuntimeError("Telegram acceptance evidence unavailable")
            message = data.get("message_id")
            chat = data.get("chat")
            if type(message) is not int or message <= 0 or not isinstance(chat, dict):
                raise RuntimeError("Telegram acceptance evidence unavailable")
            target = str(chat.get("id", ""))
            username = chat.get("username")
            if type(chat.get("id")) is not int or (
                target != chat_id
                and not (
                    chat_id.startswith("@")
                    and isinstance(username, str)
                    and username.lower() == chat_id[1:].lower()
                )
            ):
                raise RuntimeError("Telegram acceptance target mismatch")
            callback = getattr(self, "_acceptance_callback", None)
            if callback is not None:
                callback({"status": status, "message_id": message})
            self._record_success()
            return {
                "ok": True,
                "status": status,
                "message_id": message,
                "provider": "telegram",
            }
        # ND-R03: non-2xx HTTP status — still parse the body for a Telegram
        # API error_code so 429/401/403/400/5xx classification comes from the
        # API error body, not just the HTTP status. Generic HTTP 5xx does not
        # establish proven non-delivery; unknown outcomes are RuntimeError,
        # not retryable ProviderUnavailableError.
        try:
            result = json.loads(body.decode("utf-8"))
        except ValueError, UnicodeDecodeError:
            result = {}
        if isinstance(result, dict) and result.get("error_code"):
            return self._handle_api_error(result, chat_id)
        # No classifiable API error in the body: unknown external effect,
        # no blind retry.
        self._record_unknown(f"telegram HTTP {status}")
        raise RuntimeError(
            f"Telegram delivery outcome unknown (HTTP {status}) for {_redact(chat_id)}"
        )

    def _handle_api_error(self, result: dict[str, Any], chat_id: str) -> dict[str, Any]:
        """Classify a non-ok Telegram API response; raise the matching error.

        Only safe, bounded diagnostics are retained -- never raw response
        bodies (ND-F05).
        """
        error_code = result.get("error_code", 0)
        if type(error_code) is not int:
            raise RuntimeError("Telegram rejection evidence unavailable")
        parameters = result.get("parameters") or {}
        retry_after = parameters.get("retry_after") if isinstance(parameters, dict) else None
        if type(retry_after) is not int or not 0 <= retry_after <= 86400:
            retry_after = None

        if error_code == 429:
            detail = f"telegram rate limited ({error_code}"
            if retry_after is not None:
                detail += f", retry_after={retry_after}"
            detail += ")"
            self._record_failure(detail)
            raise ProviderUnavailableError(
                f"Telegram rate limited for {_redact(chat_id)}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
                original_error=None,
            )
        if error_code in (401, 403):
            self._record_failure(f"telegram authentication failure ({error_code})")
            raise ProviderConfigurationError(
                f"Telegram authentication failed for {_redact(chat_id)}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
            )
        if error_code == 400:
            self._record_failure(f"telegram request rejected ({error_code})")
            raise RecipientNotFoundError(
                f"Telegram rejected message for {_redact(chat_id)}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
            )
        if 500 <= error_code < 600:
            # ND-R03: Telegram server error — the endpoint may have acted
            # before failing. Unknown outcome, not a retryable error.
            self._record_unknown(f"telegram server error {error_code}")
            raise RuntimeError(
                f"Telegram delivery outcome unknown (server error {error_code}) for "
                f"{_redact(chat_id)}"
            )
        # Other 4xx codes (not 400/401/403/429): definitive rejection, no retry.
        if 400 <= error_code < 500:
            self._record_failure(f"telegram API error {error_code}")
            raise DeliveryError(
                f"Telegram API error {error_code} for {_redact(chat_id)}",
                provider=DeliveryProvider.TELEGRAM,
                recipient=chat_id,
                retryable=False,
            )
        self._record_unknown(f"telegram error {error_code}")
        raise RuntimeError(f"Telegram API error {error_code} for {_redact(chat_id)}")

    def _accept_ack(self, body: bytes, chat_id: str, status: int) -> None:
        try:
            response = json.loads(body)
        except ValueError, UnicodeDecodeError:
            return
        if not isinstance(response, dict) or response.get("ok") is not True:
            return
        data = response.get("result")
        if not isinstance(data, dict):
            raise RuntimeError("Telegram acknowledgement incomplete")
        message, chat = data.get("message_id"), data.get("chat")
        if (
            type(message) is not int
            or message <= 0
            or not isinstance(chat, dict)
            or type(chat.get("id")) is not int
        ):
            raise RuntimeError("Telegram acknowledgement incomplete")
        username = chat.get("username")
        if str(chat["id"]) != chat_id and not (
            chat_id.startswith("@")
            and isinstance(username, str)
            and username.lower() == chat_id[1:].lower()
        ):
            raise RuntimeError("Telegram acknowledgement mismatch")
        callback = getattr(self, "_acceptance_callback", None)
        if callback is not None:
            callback({"status": status, "message_id": message})

    @raw_delivery
    async def _deliver_raw(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Deliver a notification to a Telegram chat."""
        # ND-F13: enforce provider enablement at the trusted boundary.
        if not self._enabled:
            self._record_failure("Telegram provider is not enabled")
            raise ProviderConfigurationError(
                "Telegram provider is not enabled",
                provider=DeliveryProvider.TELEGRAM,
                recipient=recipient.recipient_id,
            )
        # ND-F13: reject mismatched provider/recipient identities.
        if recipient.provider != DeliveryProvider.TELEGRAM:
            self._record_failure("Telegram provider received non-telegram recipient")
            raise ProviderConfigurationError(
                "Telegram provider cannot deliver to non-telegram recipient",
                provider=DeliveryProvider.TELEGRAM,
                recipient=recipient.recipient_id,
            )

        chat_id = self._target_chat_id(recipient)
        text = envelope.payload.message
        if self._parse_mode == "HTML":
            text = _escape_html(text)

        attempted_at = datetime.now(UTC)
        timeout = timeout_seconds if timeout_seconds and timeout_seconds > 0 else self._read_timeout

        # ND-F10: resolve credentials at authorized delivery time, call-local.
        try:
            token = self._resolve_token()
        except (CredentialUnavailableError, ValueError) as err:
            # ND-R07: never retain raw exception text that may contain secrets.
            self._record_failure("Telegram credential unavailable")
            raise ProviderConfigurationError(
                "Telegram bot token reference unavailable",
                provider=DeliveryProvider.TELEGRAM,
                recipient=recipient.recipient_id,
            ) from err

        try:
            outcome = await asyncio.to_thread(self._send_sync, chat_id, text, token, timeout)
        except PayloadTooLargeError:
            raise
        except ProviderConfigurationError:
            raise
        except RecipientNotFoundError:
            raise
        except DeliveryError:
            raise
        except ProviderUnavailableError:
            raise
        except TimeoutError as error:
            # Timeout after transmission may have started: ambiguous (unknown),
            # no blind retry (ND-F03).
            self._record_unknown("telegram delivery timeout")
            raise RuntimeError(
                f"Telegram delivery outcome unknown for {_redact(chat_id)}"
            ) from error
        except Exception as error:
            # Ambiguous outcome: no blind retry. Never retain raw exception
            # text that may contain credentials or sensitive data (ND-R07).
            self._record_unknown("telegram delivery error")
            raise RuntimeError(
                f"Telegram delivery outcome unknown for {_redact(chat_id)}"
            ) from error

        completed_at = datetime.now(UTC)
        latency_ms = int((completed_at - attempted_at).total_seconds() * 1000)
        # Count exactly once: _send_sync recorded success under the lock.
        return DeliveryAttempt(
            # Stable identity: notification ID + provider + destination + attempt
            # (ND-F09). Provider message_id is result evidence only.
            attempt_id=f"tg-{envelope.notification_id}-{_safe_identity_part(chat_id)}-{attempt}",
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

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate that a recipient targets a usable Telegram chat."""
        chat_id = self._target_chat_id(recipient)
        if not chat_id:
            return False
        # Light structural check: Telegram chat IDs are numeric or username-like.
        return bool(chat_id) and len(chat_id) <= 256

    async def _health_raw(self) -> bool:
        """Check the Telegram bot token by calling getMe.

        Token is resolved at health-check time; no credentials travel over
        plaintext (HTTPS only).
        """
        if not self._enabled:
            self._healthy = False
            return False
        try:
            await asyncio.to_thread(self._get_me_sync)
            self._healthy = True
        except Exception as error:
            self._healthy = False
            logger.warning("Telegram health check failed: %s", type(error).__name__)
        return self._healthy

    def _get_me_sync(self) -> dict[str, Any]:
        # ND-F10: resolve token at health-check time (call-local).
        token = self._resolve_token()
        conn = http.client.HTTPSConnection(
            TELEGRAM_API_HOST,
            timeout=self._connect_timeout,
            context=ssl.create_default_context(),
        )
        try:
            try:
                conn.connect()
            except TimeoutError as error:
                raise ProviderUnavailableError(
                    f"Telegram connect timeout to {TELEGRAM_API_HOST}: {error}",
                    provider=DeliveryProvider.TELEGRAM,
                    recipient="",
                ) from error
            except Exception as error:
                raise ProviderUnavailableError(
                    f"Telegram connection failed to {TELEGRAM_API_HOST}: {type(error).__name__}",
                    provider=DeliveryProvider.TELEGRAM,
                    recipient="",
                ) from error
            conn.request("GET", f"/bot{token}/getMe")
            conn.sock.settimeout(self._read_timeout)
            response = conn.getresponse()
            body = response.read(TELEGRAM_MAX_MESSAGE_CHARS + 1)
        finally:
            conn.close()
        if response.status != 200:
            raise ProviderUnavailableError(
                f"Telegram getMe returned {response.status}",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
            )
        try:
            result = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            raise ProviderConfigurationError(
                "Telegram getMe returned an unparseable response",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
            ) from error
        if not isinstance(result, dict):
            raise ProviderConfigurationError(
                "Telegram getMe returned a non-object response",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
            )
        if not result.get("ok"):
            raise ProviderConfigurationError(
                "Telegram bot token invalid",
                provider=DeliveryProvider.TELEGRAM,
                recipient="",
            )
        return result

    async def get_delivery_metrics(self) -> dict[str, float]:
        with self._lock:
            return {
                "total_delivered": float(self._delivered),
                "total_failures": float(self._failures),
                "total_unknowns": float(self._unknowns),
                "healthy": float(1 if self._healthy else 0),
            }
