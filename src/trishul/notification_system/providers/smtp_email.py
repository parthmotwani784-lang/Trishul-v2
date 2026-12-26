"""SMTP email delivery provider.

Sends plain-text email over SMTP with verified TLS (STARTTLS or SSL/TLS).
No real email is sent in qualification: tests inject a disposable local SMTP
fixture.

SMTP server acceptance of a recipient is not proof of final mailbox
delivery; this provider reports the SMTP transaction outcome only.
Silent TLS downgrade and insecure certificate bypass are not permitted.
Credentials are resolved at authorized delivery time and held in call-local
variables only; they are never transmitted over plaintext SMTP.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import threading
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
        self._enabled = config.enabled

        self._context = (
            ssl.create_default_context() if config.tls_mode != TlsMode.PLAINTEXT else None
        )

        # Credential references are stored, not resolved values. Resolution
        # happens at authorized delivery time in call-local variables (ND-F10).
        self._credential_resolver = credential_resolver
        self._username_reference = config.username_reference
        self._password_reference = config.password_reference

        # Fail-fast: probe-validate credential references at construction so a
        # misconfigured provider surfaces a configuration error immediately.
        # Resolved values are never retained; delivery re-resolves call-local
        # each time (ND-F10).
        if self._username_reference:
            try:
                self._credential_resolver.resolve(self._username_reference)
            except (CredentialUnavailableError, ValueError) as error:
                raise ProviderConfigurationError(
                    f"SMTP credential reference unavailable: {error}",
                    provider=DeliveryProvider.EMAIL,
                    recipient="",
                ) from error
        if self._password_reference:
            try:
                self._credential_resolver.resolve(self._password_reference)
            except (CredentialUnavailableError, ValueError) as error:
                raise ProviderConfigurationError(
                    f"SMTP credential reference unavailable: {error}",
                    provider=DeliveryProvider.EMAIL,
                    recipient="",
                ) from error

        self._delivered: int = 0
        self._failures: int = 0
        self._unknowns: int = 0
        self._last_error: str | None = None
        self._healthy = True
        self._lock = threading.Lock()

        # PLAINTEXT transport with credentials is rejected at delivery time,
        # not here: construction must succeed so the failure surfaces through
        # the authorized delivery path (ND-F01).

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.EMAIL

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return self._max_message_chars

    def _build_message(
        self, recipient: RecipientConfig, envelope: NotificationEnvelope
    ) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = (
            f"{self._sender_name} <{self._sender_address}>"
            if self._sender_name
            else self._sender_address
        )
        msg["To"] = recipient.address
        msg["Subject"] = envelope.payload.title
        msg["Message-ID"] = f"<{envelope.notification_id}@trishul.local>"
        msg.set_content(envelope.payload.message)
        return msg

    def _tls_warning(self) -> None:
        if self._tls_mode == TlsMode.PLAINTEXT:
            logger.warning("SMTP using PLAINTEXT transport without TLS")

    def _resolve_credentials(self) -> tuple[str | None, str | None]:
        """Resolve SMTP AUTH credentials at delivery time (call-local).

        Returns (username, password). Never stores resolved values in instance
        state (ND-F10).
        """
        username: str | None = None
        password: str | None = None
        if self._username_reference:
            username = self._credential_resolver.resolve(self._username_reference)
        if self._password_reference:
            password = self._credential_resolver.resolve(self._password_reference)
        return username, password

    def _record_success(self) -> None:
        with self._lock:
            self._delivered += 1
            self._last_error = None
            self._healthy = True

    def _record_failure(self, error_message: str) -> None:
        with self._lock:
            self._failures += 1
            self._healthy = False
            self._last_error = error_message

    def _record_unknown(self, error_message: str) -> None:
        """Record an uncertain external effect, not counted as a confirmed failure."""
        with self._lock:
            self._unknowns += 1
            self._healthy = False
            self._last_error = error_message

    def _smtp_detail(self, error: smtplib.SMTPResponseException) -> str:
        raw = error.smtp_error
        return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)

    def _safe_smtp_detail(self, error: smtplib.SMTPResponseException) -> str:
        """Return a safe, bounded diagnostic string for an SMTP error.

        Never includes raw response bodies that may carry credentials or
        sensitive payloads (ND-F05).
        """
        code = error.smtp_code
        return f"SMTP {code}"

    def _classify_smtp(self, error: smtplib.SMTPResponseException, recipient_id: str) -> None:
        code = error.smtp_code
        # 5xx: permanent failure, no retry.
        if 500 <= code < 600:
            if code in (550, 551, 553):
                raise RecipientNotFoundError(
                    f"SMTP recipient rejected ({code})",
                    provider=DeliveryProvider.EMAIL,
                    recipient=recipient_id,
                ) from error
            if code in (530, 535):
                raise ProviderConfigurationError(
                    f"SMTP authentication rejected ({code})",
                    provider=DeliveryProvider.EMAIL,
                    recipient=recipient_id,
                ) from error
            raise DeliveryError(
                f"SMTP permanent failure ({code})",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient_id,
                retryable=False,
            ) from error
        # 4xx: temporary, safe to retry.
        raise ProviderUnavailableError(
            f"SMTP temporary failure ({code})",
            provider=DeliveryProvider.EMAIL,
            recipient=recipient_id,
        ) from error

    def _send_sync(
        self,
        recipient: RecipientConfig,
        envelope: NotificationEnvelope,
        connect_timeout: float,
        timeout_seconds: float,
        username: str | None,
        password: str | None,
    ) -> dict[str, Any]:
        """Synchronous SMTP transaction (runs in a thread).

        Credentials are passed as call-local arguments; they are never stored
        on the instance (ND-F10).
        """
        if self._max_message_chars and len(envelope.payload.message) > self._max_message_chars:
            raise PayloadTooLargeError(
                f"Email message exceeds {self._max_message_chars} bytes",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            )

        self._tls_warning()

        started_tls = False
        server: smtplib.SMTP | smtplib.SMTP_SSL | None = None
        try:
            if self._tls_mode == TlsMode.SSL_TLS:
                server = smtplib.SMTP_SSL(
                    self._host, self._port, timeout=connect_timeout, context=self._context
                )
                started_tls = True
            else:
                server = smtplib.SMTP(self._host, self._port, timeout=connect_timeout)
                started_tls = False
                try:
                    code, _ = server.ehlo()
                    if not (200 <= code < 300):
                        self._record_failure(f"SMTP EHLO failed ({code})")
                        raise ProviderConfigurationError(
                            f"SMTP EHLO failed ({code})",
                            provider=DeliveryProvider.EMAIL,
                            recipient=recipient.recipient_id,
                        )
                    if self._tls_mode == TlsMode.STARTTLS:
                        if "starttls" not in server.esmtp_features:
                            # Do not silently downgrade to plaintext.
                            self._record_failure("SMTP server does not advertise STARTTLS")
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
                except TimeoutError as error:
                    if server is not None:
                        try:
                            server.quit()
                        except Exception:
                            pass
                    self._record_failure(f"SMTP EHLO/STARTTLS timeout: {error}")
                    raise ProviderUnavailableError(
                        f"SMTP setup timeout to {self._host}:{self._port}: {error}",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    ) from error
                except Exception as error:
                    if server is not None:
                        try:
                            server.quit()
                        except Exception:
                            pass
                    self._record_failure(
                        f"SMTP connect/setup failed: {self._safe_smtp_detail(error) if isinstance(error, smtplib.SMTPResponseException) else error}"
                    )
                    raise ProviderConfigurationError(
                        f"SMTP setup failed for {self._host}:{self._port}",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    ) from error

        except TimeoutError as error:
            # Connect phase: proven non-delivery, safe to retry.
            self._record_failure(f"SMTP connect timeout: {error}")
            raise ProviderUnavailableError(
                f"SMTP connect timeout to {self._host}:{self._port}: {error}",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            ) from error

        try:
            if username and password:
                try:
                    assert server is not None
                    server.login(username, password)
                except smtplib.SMTPAuthenticationError as error:
                    self._record_failure("SMTP authentication failed")
                    raise ProviderConfigurationError(
                        f"SMTP authentication failed for {self._host}:{self._port}",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    ) from error

            msg = self._build_message(recipient, envelope)
            mail_from = self._sender_address or "trishul@localhost"

            assert server is not None
            try:
                code, _ = server.mail(mail_from)
                if not (200 <= code < 300):
                    self._record_failure(f"SMTP MAIL FROM rejected ({code})")
                    raise ProviderConfigurationError(
                        f"SMTP MAIL FROM rejected ({code})",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    )
            except TimeoutError as error:
                # Before DATA: proven non-delivery, safe to retry.
                self._record_failure(f"SMTP MAIL FROM timeout: {error}")
                raise ProviderUnavailableError(
                    f"SMTP MAIL FROM timeout to {self._host}:{self._port}: {error}",
                    provider=DeliveryProvider.EMAIL,
                    recipient=recipient.recipient_id,
                ) from error
            except smtplib.SMTPResponseException as error:
                self._classify_smtp(error, recipient.recipient_id)

            try:
                code, _ = server.rcpt(recipient.address)
                if not (200 <= code < 300):
                    # Permanent recipient rejection (e.g. 550 user unknown).
                    self._record_failure(f"SMTP RCPT TO rejected ({code})")
                    raise RecipientNotFoundError(
                        f"SMTP recipient rejected ({code}): recipient not accepted",
                        provider=DeliveryProvider.EMAIL,
                        recipient=recipient.recipient_id,
                    )
            except TimeoutError as error:
                # RCPT happens before DATA is transmitted: proven
                # non-delivery, safe to retry (ND-F02).
                self._record_failure(f"SMTP RCPT TO timeout: {error}")
                raise ProviderUnavailableError(
                    f"SMTP RCPT TO timeout to {self._host}:{self._port}: {error}",
                    provider=DeliveryProvider.EMAIL,
                    recipient=recipient.recipient_id,
                ) from error
            except smtplib.SMTPResponseException as error:
                self._classify_smtp(error, recipient.recipient_id)

            # Transmission is potentially started ONLY once DATA is sent.
            # A timeout during or after DATA is ambiguous (unknown), not
            # proven non-delivery (ND-F02).
            # ND-R02: smtplib.SMTP.data() returns (code, resp) and may return
            # a negative final response code without raising. Inspect the code
            # so a rejected DATA is never reported as success.
            try:
                code, _response = server.data(msg.as_bytes())
            except TimeoutError as error:
                # Ambiguous: DATA bytes may have been transmitted before timeout.
                self._record_unknown("SMTP DATA timeout")
                raise RuntimeError(
                    f"SMTP delivery outcome unknown for {recipient.address}"
                ) from error
            except smtplib.SMTPResponseException as error:
                self._classify_smtp(error, recipient.recipient_id)
                raise  # _classify_smtp always raises

            if 200 <= code < 300:
                # Confirmed SMTP acceptance (250 = message accepted for delivery).
                self._record_success()
                return {
                    "ok": True,
                    "tls": started_tls,
                    "recipient": recipient.address,
                    "provider": "smtp",
                }
            if 400 <= code < 500:
                # Temporary rejection: message not accepted, retryable.
                self._record_failure(f"SMTP DATA temporary rejection ({code})")
                raise ProviderUnavailableError(
                    f"SMTP DATA temporary rejection ({code})",
                    provider=DeliveryProvider.EMAIL,
                    recipient=recipient.recipient_id,
                )
            # 5xx: permanent rejection — message definitively not accepted.
            self._record_failure(f"SMTP DATA permanent rejection ({code})")
            raise DeliveryError(
                f"SMTP DATA permanent rejection ({code})",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
                retryable=False,
            )
        except TimeoutError as error:
            # Connect phase: proven non-delivery, safe to retry.
            self._record_failure(f"SMTP connect timeout: {error}")
            raise ProviderUnavailableError(
                f"SMTP connect timeout to {self._host}:{self._port}: {error}",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            ) from error
        finally:
            if server is not None:
                try:
                    server.quit()
                except Exception:
                    try:
                        server.close()
                    except Exception:
                        pass

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Deliver a notification to one email recipient."""
        # ND-F13: enforce provider enablement at the trusted boundary.
        if not self._enabled:
            self._record_failure("SMTP provider is not enabled")
            raise ProviderConfigurationError(
                "SMTP provider is not enabled",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            )
        # ND-F13: reject mismatched provider/recipient identities.
        if recipient.provider != DeliveryProvider.EMAIL:
            self._record_failure("SMTP provider received non-email recipient")
            raise ProviderConfigurationError(
                "SMTP provider cannot deliver to non-email recipient",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            )
        # ND-F01: never transmit credentials over plaintext SMTP.
        if self._tls_mode == TlsMode.PLAINTEXT and (
            self._username_reference or self._password_reference
        ):
            self._record_failure("SMTP PLAINTEXT transport with credentials")
            raise ProviderConfigurationError(
                "SMTP PLAINTEXT transport with credentials is not permitted; "
                "use STARTTLS or SSL_TLS",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
            )

        connect_timeout = 10.0
        timeout = timeout_seconds if timeout_seconds and timeout_seconds > 0 else 30.0

        # ND-F10: resolve credentials at authorized delivery time, call-local.
        try:
            username, password = self._resolve_credentials()
        except (CredentialUnavailableError, ValueError) as error:
            self._record_failure(f"SMTP credential unavailable: {error}")
            raise ProviderConfigurationError(
                f"SMTP credential reference unavailable: {error}",
                provider=DeliveryProvider.EMAIL,
                recipient=recipient.recipient_id,
                original_error=error,
            ) from error

        attempted_at = datetime.now(UTC)
        try:
            outcome = await asyncio.to_thread(
                self._send_sync, recipient, envelope, connect_timeout, timeout, username, password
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
            # Ambiguous outcome: no blind retry. Never retain raw exception
            # text that may contain credentials or sensitive data (ND-R07).
            self._record_unknown("SMTP delivery error")
            raise RuntimeError(f"SMTP delivery outcome unknown for {recipient.address}") from error

        completed_at = datetime.now(UTC)
        latency_ms = int((completed_at - attempted_at).total_seconds() * 1000)
        # Count exactly once: _send_sync already recorded success under lock.
        return DeliveryAttempt(
            attempt_id=f"smtp-{envelope.notification_id}-{recipient.recipient_id}-{attempt}",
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
        """Open an SMTP connection and (when configured) authenticate.

        PLAINTEXT transport with credentials is rejected; TLS negotiation
        failure is reported as unhealthy, not as a silent plaintext fallback.
        """
        if not self._enabled:
            self._healthy = False
            return False
        if self._tls_mode == TlsMode.PLAINTEXT and (
            self._username_reference or self._password_reference
        ):
            self._healthy = False
            return False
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
            try:
                code, _ = server.ehlo()
                if not (200 <= code < 300):
                    raise ProviderConfigurationError(
                        f"SMTP EHLO failed ({code})",
                        provider=DeliveryProvider.EMAIL,
                        recipient="",
                    )
                if self._tls_mode == TlsMode.STARTTLS:
                    if "starttls" not in server.esmtp_features:
                        raise ProviderConfigurationError(
                            "SMTP server does not advertise STARTTLS",
                            provider=DeliveryProvider.EMAIL,
                            recipient="",
                        )
                    server.starttls(context=self._context)
                    server.ehlo()
            except TimeoutError as error:
                try:
                    server.quit()
                except Exception:
                    pass
                raise ProviderUnavailableError(
                    f"SMTP health check setup timeout: {error}",
                    provider=DeliveryProvider.EMAIL,
                    recipient="",
                ) from error
        try:
            if self._username_reference or self._password_reference:
                # PLAINTEXT + credentials already rejected at construction and
                # in health_check(); here we only resolve when TLS is active.
                username, password = self._resolve_credentials()
                if username is None or password is None:
                    self._record_failure("SMTP credentials unavailable")
                    raise ProviderConfigurationError(
                        "SMTP credentials unavailable",
                        provider=DeliveryProvider.EMAIL,
                        recipient="",
                    )
                server.login(username, password)
        except Exception:
            try:
                server.quit()
            except Exception:
                pass
            raise
        server.quit()

    async def get_delivery_metrics(self) -> dict[str, float]:
        with self._lock:
            return {
                "total_delivered": float(self._delivered),
                "total_failures": float(self._failures),
                "healthy": float(1 if self._healthy else 0),
            }
