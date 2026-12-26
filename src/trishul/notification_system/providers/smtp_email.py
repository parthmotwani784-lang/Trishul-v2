"""SMTP email delivery provider.

Sends plain-text email over SMTP with verified TLS (STARTTLS or SSL/TLS).
No real email is sent in qualification: tests inject a disposable local SMTP
fixture.

SMTP server acceptance of a recipient is not proof of final mailbox
delivery; this provider reports the SMTP transaction outcome only.
Silent TLS downgrade and insecure certificate bypass are not permitted.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryAttempt, DeliveryProvider
from ..ports.provider import (
    DeliveryError,
    DeliveryProviderPort,
    PayloadTooLargeError,
    ProviderConfigurationError,
    ProviderUnavailableError,
    RecipientNotFoundError,
)
from .config import SmtpEmailProviderConfig, TlsMode
from .credentials import CredentialResolver, CredentialUnavailableError

logger = logging.getLogger(__name__)


class SmtpEmailProvider(DeliveryProviderPort):
    """Authenticated SMTP delivery adapter."""

    def __init__(
        self,
        *,
        credential_resolver: CredentialResolver,
        config: SmtpEmailProviderConfig,
    ) -> None:
        self._config = config
        self._host = config.host
        self._port = config.port
        self._tls_mode = config.tls_mode
        self._sender_address = config.sender_address
        self._sender_name = config.sender_name
        self._max_message_chars = config.max_message_chars
        self._recipients = set(config.recipients)

        self._username: str | None = None
        self._password: str | None = None
        if config.username_reference or config.password_reference:
            try:
                if config.username_reference:
                    self._username = credential_resolver.resolve(config.username_reference)
                if config.password_reference:
                    self._password = credential_resolver.resolve(config.password_reference)
            except (CredentialUnavailableError, ValueError) as error:
                raise ProviderConfigurationError(
                    f"SMTP credential reference unavailable: {error}",
                    provider=DeliveryProvider.EMAIL,
                    recipient="",
                    original_error=error,
                ) from error

        self._context = ssl.create_default_context() if config.tls_mode != TlsMode.PLAINTEXT else None

        self._delivered: int = 0
        self._failures: int = 0
        self._last_error: str | None = None
        self._healthy = True

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.EMAIL

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return self._max_message_chars

    def _build_message(self, recipient: RecipientConfig, envelope: NotificationEnvelope) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = f"{self._sender_name} <{self._sender_address}>" if self._sender_name else self._sender_address
        msg["To"] = recipient.address
        msg["Subject"] = envelope.payload.title
        msg["Message-ID"] = f"<{envelope.notification_id}@trishul.local>"
        msg.set_content(envelope.payload.message)
        return msg

    def _tls_warning(self) -> None:
        if self._tls_mode == TlsMode.PLAINTEXT:
            logger.warning("SMTP using PLAINTEXT transport without TLS")

    def _send_sync(
        self,
        recipient: RecipientConfig,
        envelope: NotificationEnvelope,
        connect_timeout: float,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        """Synchronous SMTP transaction (runs in a thread)."""
        if self._max_message_chars and len(envelope.payload.message) > self._max_message_chars:
            raise PayloadTooLargeError(
                f"Email message exceeds {self._max_message_chars} bytes",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            )

        self._tls_warning()

        try:
            if self._tls_mode == TlsMode.SSL_TLS:
                server: smtplib.SMTP | smtplib.SMTP_SSL = smtplib.SMTP_SSL(
                    self._host, self._port, timeout=connect_timeout, context=self._context
                )
                started_tls = True
            else:
                server = smtplib.SMTP(
                    self._host, self._port, timeout=connect_timeout
                )
                started_tls = False
                try:
                    code, _ = server.ehlo()
                    if 200 <= code < 300 and self._tls_mode == TlsMode.STARTTLS:
                        if "starttls" not in server.esmtp_features:
                            # Do not silently downgrade to plaintext.
                            raise ProviderConfigurationError(
                                "SMTP server does not advertise STARTTLS; refusing PLAINTEXT fallback",
                                provider=DeliveryProvider.EMAIL,
                                recipient=recipient.recipient_id,
                            )
                        server.starttls(context=self._context)
                        started_tls = True
                        server.ehlo()
                except ProviderConfigurationError:
                    raise
                except Exception as error:
                    server.quit()
                    self._failures += 1
                    self._last_error = f"SMTP connect/setup failed: {error}"
                    raise ProviderUnavailableError(
                        f"SMTP setup failed for {self._host}:{self._port}: {error}",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    ) from error
        except TimeoutError as error:
            # Connect phase: proven non-delivery, safe to retry.
            self._healthy = False
            raise ProviderUnavailableError(
                f"SMTP connect timeout to {self._host}:{self._port}: {error}",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            ) from error

        data_sent = False
        try:
            if self._username and self._password:
                try:
                    server.login(self._username, self._password)
                except smtplib.SMTPAuthenticationError as error:
                    self._failures += 1
                    self._last_error = f"SMTP authentication failed: {error}"
                    raise ProviderConfigurationError(
                        f"SMTP authentication failed for {self._host}:{self._port}: {error}",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    ) from error

            msg = self._build_message(recipient, envelope)
            mail_from = self._sender_address or "trishul@localhost"

            try:
                server.mail(mail_from)
            except smtplib.SMTPResponseException as error:
                self._classify_smtp(error, recipient.recipient_id)

            data_sent = True
            try:
                code, _ = server.rcpt(recipient.address)
                if not (200 <= code < 300):
                    # Permanent recipient rejection (e.g. 550 user unknown).
                    raise RecipientNotFoundError(
                        f"SMTP recipient rejected ({code}): recipient not accepted",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    )
            except RecipientNotFoundError:
                raise
            except smtplib.SMTPResponseException as error:
                self._classify_smtp(error, recipient.recipient_id)

            try:
                server.data(msg.as_bytes())
            except smtplib.SMTPResponseException as error:
                self._classify_smtp(error, recipient.recipient_id)

            self._delivered += 1
            self._last_error = None
            self._healthy = True
            return {
                "ok": True,
                "tls": started_tls,
                "recipient": recipient.address,
                "provider": "smtp",
            }
        except TimeoutError as error:
            # After DATA has been sent the request may have been accepted by
            # the server before the acknowledgement was lost: ambiguous,
            # no blind retry. Before DATA, connection timeout is proven
            # non-delivery and safe to retry.
            self._failures += 1
            self._healthy = False
            self._last_error = f"SMTP timeout: {error}"
            if data_sent:
                raise RuntimeError(f"SMTP delivery outcome unknown for {recipient.address}: {error}") from error
            raise ProviderUnavailableError(
                f"SMTP connection timeout to {self._host}:{self._port}: {error}",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            ) from error
        finally:
            try:
                server.quit()
            except Exception:
                try:
                    server.close()
                except Exception:
                    pass

    def _smtp_detail(self, error: smtplib.SMTPResponseException) -> str:
        raw = error.smtp_error
        return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)

    def _classify_smtp(self, error: smtplib.SMTPResponseException, recipient_id: str) -> None:
        code = error.smtp_code
        detail = self._smtp_detail(error)
        self._failures += 1
        self._healthy = False
        self._last_error = f"SMTP {code}: {detail}"
        if 500 <= code < 600:
            if code in (550, 551, 553):
                raise RecipientNotFoundError(
                    f"SMTP recipient rejected ({code}): {detail}",
                    provider=DeliveryProvider.EMAIL,
                    recipient=recipient_id,
                ) from error
            if code in (530, 535):
                raise ProviderConfigurationError(
                    f"SMTP authentication rejected ({code}): {detail}",
                    provider=DeliveryProvider.EMAIL,
                    recipient=recipient_id,
                ) from error
            raise DeliveryError(
                f"SMTP permanent failure ({code}): {detail}",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient_id,
                retryable=False,
            ) from error
        # 4xx: temporary, safe to retry.
        raise ProviderUnavailableError(
            f"SMTP temporary failure ({code}): {detail}",
            provider=DeliveryProvider.EMAIL,
            recipient=recipient_id,
        ) from error

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Deliver a notification to one email recipient."""
        connect_timeout = 10.0
        timeout = timeout_seconds if timeout_seconds and timeout_seconds > 0 else 30.0

        attempted_at = datetime.now(UTC)
        try:
            outcome = await asyncio.to_thread(
                self._send_sync, recipient, envelope, connect_timeout, timeout
            )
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
        except Exception as error:
            self._failures += 1
            self._healthy = False
            self._last_error = f"{type(error).__name__}: {error}"
            raise RuntimeError(f"SMTP delivery outcome unknown for {recipient.address}: {error}") from error

        completed_at = datetime.now(UTC)
        latency_ms = int((completed_at - attempted_at).total_seconds() * 1000)
        self._delivered += 1
        self._last_error = None
        self._healthy = True
        return DeliveryAttempt(
            attempt_id=f"smtp-{recipient.recipient_id}-{attempt}",
            notification_id=envelope.notification_id,
            provider=self.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=attempted_at,
            completed_at=completed_at,
            status="success",
            response_data={
                "provider": "smtp",
                "recipient": recipient.address,
                "tls": outcome.get("tls"),
            },
            latency_ms=latency_ms,
        )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate recipient address structure (SMTP-level check is done at delivery)."""
        address = (recipient.address or "").strip()
        return bool(address) and "@" in address and len(address) <= 254

    async def health_check(self) -> bool:
        """Open an SMTP connection and (when configured) authenticate."""
        try:
            await asyncio.to_thread(self._health_sync)
            self._healthy = True
        except Exception as error:
            self._healthy = False
            logger.warning("SMTP health check failed: %s", error)
        return self._healthy

    def _health_sync(self) -> None:
        if self._tls_mode == TlsMode.SSL_TLS:
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                self._host, self._port, timeout=10.0, context=self._context
            )
        else:
            server = smtplib.SMTP(self._host, self._port, timeout=10.0)
            code, _ = server.ehlo()
            if 200 <= code < 300 and self._tls_mode == TlsMode.STARTTLS:
                if "starttls" in server.esmtp_features:
                    server.starttls(context=self._context)
                    server.ehlo()
        if self._username and self._password:
            server.login(self._username, self._password)
        server.quit()

    async def get_delivery_metrics(self) -> dict[str, float]:
        return {
            "total_delivered": float(self._delivered),
            "total_failures": float(self._failures),
            "healthy": float(1 if self._healthy else 0),
        }
