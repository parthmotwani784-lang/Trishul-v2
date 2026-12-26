"""Generic HTTPS webhook delivery provider.

Posts a structured JSON payload to a configured HTTPS endpoint. Destinations
are strictly validated: only public, non-metadata HTTPS hosts are reachable,
redirects are not followed, credentials are never forwarded off-host, TLS is
always verified, and response bodies are bounded.

No real webhook requests are sent in qualification: tests inject a synthetic
HTTP transport.
"""

from __future__ import annotations

import asyncio
import http.client
import ipaddress
import json
import logging
import socket
import ssl
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryAttempt, DeliveryProvider
from ..ports.provider import (
    DeliveryError,
    DeliveryProviderPort,
    PayloadTooLargeError,
    ProviderConfigurationError,
    ProviderUnavailableError,
)
from .config import WebhookAuthMechanism, WebhookProviderConfig
from .credentials import CredentialResolver, CredentialUnavailableError

logger = logging.getLogger(__name__)

WEBHOOK_CONNECT_TIMEOUT = 10.0
WEBHOOK_READ_TIMEOUT = 20.0

# Metadata-service and private/link-local/loopback address classes are never
# permissible webhook destinations (SSRF protection).
_METADATA_HOSTS = {"169.254.169.254", "fd00:ec2::254"}


def _is_allowed_ip(address: str) -> bool:
    """Return True only for routable public unicast addresses."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return False
    if ip.is_private:
        return False
    if str(ip) in _METADATA_HOSTS:
        return False
    return True


def _resolve_and_validate(hostname: str) -> list[str]:
    """Resolve a hostname and validate every address (SSRF / DNS-rebinding mitigation).

    Resolves twice and requires a stable address set so a rebinding name
    cannot slip a forbidden address in between resolution and connection.
    Returns the sorted list of validated public IP strings.
    """
    def _resolve(name: str) -> list[str]:
        addresses: set[str] = set()
        for _family, _type, _proto, _canon, sockaddr in socket.getaddrinfo(name, 0):
            host = sockaddr[0]
            if isinstance(host, str) and host not in addresses:
                addresses.add(host)
        return sorted(addresses)

    first = _resolve(hostname)
    if not first:
        raise ProviderConfigurationError(
            f"Webhook endpoint resolved to no addresses: {hostname}",
            provider=DeliveryProvider.WEBHOOK,
            recipient="",
        )
    second = _resolve(hostname)
    if set(first) != set(second):
        raise ProviderConfigurationError(
            f"Webhook endpoint DNS resolution unstable (possible rebinding): {hostname}",
            provider=DeliveryProvider.WEBHOOK,
            recipient="",
        )
    public: list[str] = []
    for address in first:
        if not _is_allowed_ip(address):
            raise ProviderConfigurationError(
                f"Webhook destination resolves to a forbidden address {address} ({hostname}); "
                "only public non-metadata hosts are permitted",
                provider=DeliveryProvider.WEBHOOK,
                recipient="",
            )
        public.append(address)
    return public


def _redact(value: str) -> str:
    if not value:
        return ""
    return "*" * max(0, len(value) - 4) + value[-4:]


class WebhookProvider(DeliveryProviderPort):
    """HTTPS webhook delivery adapter with destination hardening."""

    def __init__(
        self,
        *,
        credential_resolver: CredentialResolver,
        config: WebhookProviderConfig,
    ) -> None:
        parsed = urlparse(config.endpoint)
        if parsed.scheme != "https":
            raise ProviderConfigurationError(
                f"Webhook endpoint must use HTTPS, got scheme {parsed.scheme!r}",
                provider=DeliveryProvider.WEBHOOK,
                recipient="",
            )
        if not parsed.hostname:
            raise ProviderConfigurationError(
                "Webhook endpoint has no hostname",
                provider=DeliveryProvider.WEBHOOK,
                recipient="",
            )

        self._endpoint = config.endpoint
        self._hostname = parsed.hostname
        self._port = parsed.port or 443
        self._path = parsed.path or "/"
        if parsed.query:
            self._path += "?" + parsed.query

        self._auth_mechanism = config.auth_mechanism
        self._auth_credential_reference = config.auth_credential_reference
        self._auth_header_name = config.auth_header_name or "Authorization"

        self._auth_secret: str | None = None
        if config.auth_mechanism != WebhookAuthMechanism.NONE or config.auth_credential_reference:
            try:
                self._auth_secret = credential_resolver.resolve(config.auth_credential_reference)
            except (CredentialUnavailableError, ValueError) as error:
                raise ProviderConfigurationError(
                    f"Webhook auth credential reference unavailable: {config.auth_credential_reference!r}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient="",
                    original_error=error,
                ) from error

        self._max_request_chars = config.max_request_chars
        self._max_response_chars = config.max_response_chars
        self._connect_timeout = config.connect_timeout_seconds
        self._read_timeout = config.read_timeout_seconds

        # Resolve and validate the destination at construction so an unsafe
        # endpoint can never be used for delivery.
        _resolve_and_validate(self._hostname)

        self._delivered: int = 0
        self._failures: int = 0
        self._last_error: str | None = None
        self._healthy = True

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.WEBHOOK

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return self._max_request_chars

    def _auth_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._auth_secret is None:
            return headers
        if self._auth_mechanism == WebhookAuthMechanism.BEARER_TOKEN:
            headers["Authorization"] = f"Bearer {self._auth_secret}"
        elif self._auth_mechanism == WebhookAuthMechanism.BASIC:
            import base64

            headers["Authorization"] = "Basic " + base64.b64encode(
                self._auth_secret.encode("utf-8")
            ).decode("ascii")
        elif self._auth_mechanism == WebhookAuthMechanism.CUSTOM_HEADER:
            headers[self._auth_header_name] = self._auth_secret
        return headers

    def _send_sync(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        connect_timeout: float,
        read_timeout: float,
    ) -> dict[str, Any]:
        """Synchronous HTTPS POST (runs in a thread)."""
        payload = {
            "notification_id": envelope.notification_id,
            "correlation_id": envelope.correlation_id,
            "causation_id": envelope.causation_id,
            "source_module": envelope.payload.source_module,
            "event_category": envelope.payload.event_category.value,
            "priority": envelope.payload.priority.value,
            "account_id": envelope.payload.account_id,
            "firm_id": envelope.payload.firm_id,
            "strategy_id": envelope.payload.strategy_id,
            "instrument_id": envelope.payload.instrument_id,
            "event_timestamp": envelope.payload.event_timestamp.isoformat(),
            "title": envelope.payload.title,
            "message": envelope.payload.message,
            "structured_payload": envelope.payload.structured_payload,
        }
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(body) > self._max_request_chars:
            raise PayloadTooLargeError(
                f"Webhook request body exceeds {self._max_request_chars} bytes "
                f"(got {len(body)})",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
            )

        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Content-Length": str(len(body)),
            "X-Notification-Id": envelope.notification_id,
            "X-Notification-Source": envelope.payload.source_module,
            **self._auth_headers(),
        }

        context = ssl.create_default_context()
        conn = http.client.HTTPSConnection(
            self._hostname,
            self._port,
            timeout=connect_timeout,
            context=context,
        )
        headers_sent = False
        try:
            try:
                conn.request("POST", self._path, body=body, headers=headers)
                headers_sent = True
                # read_timeout applies to reading the response status/headers/body.
                conn.sock.settimeout(read_timeout)
                response = conn.getresponse()
                # http.client does not follow redirects; reject them explicitly so
                # credentials are never forwarded to a redirect target.
                if 300 <= response.status < 400:
                    location = response.getheader("Location", "")
                    self._failures += 1
                    self._healthy = False
                    self._last_error = f"webhook redirect blocked ({response.status}) to {_redact(location)}"
                    raise ProviderConfigurationError(
                        f"Webhook redirect ({response.status}) is not followed: {location}",
                        provider=DeliveryProvider.WEBHOOK,
                        recipient=recipient.recipient_id,
                    )
                body_bytes = response.read(self._max_response_chars + 1)
                if len(body_bytes) > self._max_response_chars:
                    self._failures += 1
                    self._healthy = False
                    self._last_error = "webhook response exceeds size bound"
                    raise ProviderUnavailableError(
                        f"Webhook response exceeds {self._max_response_chars} byte bound",
                        provider=DeliveryProvider.WEBHOOK,
                        recipient=recipient.recipient_id,
                    )
                raw = body_bytes
            except TimeoutError as error:
                if headers_sent:
                    # Ambiguous: the request may have reached the endpoint; re-raise
                    # so deliver reports unknown (no blind retry).
                    raise
                raise ProviderUnavailableError(
                    f"Webhook connect timeout to {self._hostname}:{self._port}: {error}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=recipient.recipient_id,
                ) from error
        except ProviderConfigurationError:
            raise
        except ProviderUnavailableError:
            raise
        except DeliveryError:
            raise
        except TimeoutError as error:
            # Ambiguous: the request may have reached the endpoint before the
            # acknowledgement was lost. Unknown outcome, no blind retry.
            self._failures += 1
            self._healthy = False
            self._last_error = f"webhook timeout: {error}"
            raise RuntimeError(
                f"Webhook delivery outcome unknown for {self._hostname}: {error}"
            ) from error
        except Exception as error:
            self._failures += 1
            self._healthy = False
            self._last_error = f"{type(error).__name__}: {error}"
            raise RuntimeError(
                f"Webhook delivery outcome unknown for {self._hostname}: {error}"
            ) from error
        finally:
            conn.close()

        status = response.status
        response_text = raw.decode("utf-8", "replace")

        if 200 <= status < 300:
            self._delivered += 1
            self._last_error = None
            self._healthy = True
            return {
                "ok": True,
                "status": status,
                "response": response_text,
                "provider": "webhook",
            }
        if status == 429:
            retry_after = response.getheader("Retry-After")
            self._failures += 1
            self._healthy = False
            self._last_error = f"webhook rate limited (retry_after={retry_after}): {response_text}"
            raise ProviderUnavailableError(
                f"Webhook rate limited for {self._hostname}: {response_text}",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
            )
        if status in (401, 403):
            self._failures += 1
            self._healthy = False
            self._last_error = f"webhook authentication rejected ({status}): {response_text}"
            raise ProviderConfigurationError(
                f"Webhook authentication failed ({status}) for {self._hostname}: {response_text}",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
            )
        if status == 404:
            self._failures += 1
            self._healthy = False
            self._last_error = f"webhook destination not found ({status}): {response_text}"
            raise ProviderConfigurationError(
                f"Webhook destination not found ({status}) for {self._hostname}: {response_text}",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
            )
        if 400 <= status < 500:
            self._failures += 1
            self._healthy = False
            self._last_error = f"webhook request rejected ({status}): {response_text}"
            raise DeliveryError(
                f"Webhook request rejected ({status}) for {self._hostname}: {response_text}",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
                retryable=False,
            )
        # 5xx: temporary, safe to retry.
        self._failures += 1
        self._healthy = False
        self._last_error = f"webhook server error ({status}): {response_text}"
        raise ProviderUnavailableError(
            f"Webhook server error ({status}) for {self._hostname}: {response_text}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=recipient.recipient_id,
        )

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """POST a structured JSON notification to the webhook endpoint."""
        connect_timeout = self._connect_timeout
        read_timeout = timeout_seconds if timeout_seconds and timeout_seconds > 0 else self._read_timeout

        attempted_at = datetime.now(UTC)
        try:
            outcome = await asyncio.to_thread(
                self._send_sync, envelope, recipient, connect_timeout, read_timeout
            )
        except PayloadTooLargeError:
            raise
        except ProviderConfigurationError:
            raise
        except ProviderUnavailableError:
            raise
        except DeliveryError:
            raise
        except Exception as error:
            self._failures += 1
            self._healthy = False
            self._last_error = f"{type(error).__name__}: {error}"
            raise RuntimeError(
                f"Webhook delivery outcome unknown for {recipient.address}: {error}"
            ) from error

        completed_at = datetime.now(UTC)
        latency_ms = int((completed_at - attempted_at).total_seconds() * 1000)
        self._delivered += 1
        self._last_error = None
        self._healthy = True
        return DeliveryAttempt(
            attempt_id=f"wh-{envelope.notification_id}-{attempt}",
            notification_id=envelope.notification_id,
            provider=self.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=attempted_at,
            completed_at=completed_at,
            status="success",
            response_data={
                "provider": "webhook",
                "status": outcome.get("status"),
                "endpoint": _redact(self._endpoint),
                "response": outcome.get("response", "")[:200],
            },
            latency_ms=latency_ms,
        )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate the webhook recipient address structure."""
        address = (recipient.address or "").strip()
        return bool(address) and len(address) <= 1024

    async def health_check(self) -> bool:
        """POST an empty payload to the endpoint and classify the response."""
        try:
            await asyncio.to_thread(self._health_sync)
            self._healthy = True
        except Exception as error:
            self._healthy = False
            logger.warning("Webhook health check failed: %s", error)
        return self._healthy

    def _health_sync(self) -> None:
        """Minimal probe: POST an empty JSON object; 2xx/4xx reachable, 5xx unhealthy."""
        body = b"{}"
        headers = {
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
            **self._auth_headers(),
        }
        context = ssl.create_default_context()
        conn = http.client.HTTPSConnection(
            self._hostname, self._port, timeout=self._connect_timeout, context=context
        )
        try:
            conn.request("POST", self._path, body=body, headers=headers)
            conn.sock.settimeout(self._read_timeout)
            response = conn.getresponse()
            response.read(self._max_response_chars + 1)
            if 300 <= response.status < 400:
                raise ProviderConfigurationError(
                    f"Webhook redirect ({response.status}) is not followed",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient="",
                )
            if response.status >= 500:
                raise ProviderUnavailableError(
                    f"Webhook health check failed ({response.status})",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient="",
                )
        finally:
            conn.close()

    async def get_delivery_metrics(self) -> dict[str, float]:
        return {
            "total_delivered": float(self._delivered),
            "total_failures": float(self._failures),
            "healthy": float(1 if self._healthy else 0),
        }
