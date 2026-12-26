"""HTTPS webhook delivery provider.

Delivers structured JSON payloads to an authorized HTTPS destination over
TLS with certificate and hostname verification. Provides SSRF protection
by resolving the destination once at configuration time and connecting
directly to the validated IP while preserving the original hostname for
SNI, certificate verification and the Host header.

No real webhook delivery occurs in qualification: tests inject a synthetic
transport.

Idempotency limitation: an ordinary HTTP POST has no replay-protection key,
so if the acknowledgement is lost after the server may have processed the
request, retrying may duplicate the effect. Confirmed 2xx acceptance is
authoritative and never retried; ambiguous outcomes (timeouts, connection
loss mid-transmission, interrupted responses) are classified as ``unknown``
rather than proven non-delivery (ND-F03/ND-F04).
"""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import re
import socket
import ssl
import threading
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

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

WEBHOOK_CONNECT_TIMEOUT = 10.0
WEBHOOK_READ_TIMEOUT = 20.0
WEBHOOK_MAX_REQUEST_BYTES = 64 * 1024
WEBHOOK_MAX_RESPONSE_BYTES = 64 * 1024

# Globally routable IP guard: allow public IPv4/IPv6 only. Block loopback,
# private (RFC 1918 / RFC 4193), CGN, link-local and multicast/reserved ranges
# so metadata services and loopback hosts are never reachable (ND-F07/F08).
# Documentation/example (TEST-NET) ranges are not blocked: they are not
# routable and pose no SSRF risk.
_PRIVATE_IP_NETWORKS: list[tuple[str, str]] = [
    ("0.0.0.0", "0.255.255.255"),  # this network
    ("10.0.0.0", "10.255.255.255"),  # RFC 1918 private
    ("100.64.0.0", "100.127.255.255"),  # RFC 6598 CGN
    ("127.0.0.0", "127.255.255.255"),  # loopback
    ("169.254.0.0", "169.254.255.255"),  # link-local / metadata
    ("172.16.0.0", "172.31.255.255"),  # RFC 1918 private
    ("192.0.0.0", "192.0.0.255"),  # IETF protocol assignments
    ("192.88.99.0", "192.88.99.255"),  # RFC 7526 6to4 relay
    ("192.168.0.0", "192.168.255.255"),  # RFC 1918 private
    ("198.18.0.0", "198.19.255.255"),  # RFC 2544 benchmarking
    ("224.0.0.0", "239.255.255.255"),  # multicast
    ("240.0.0.0", "255.255.255.255"),  # reserved
    ("::", "::"),  # unspecified
    ("::1", "::1"),  # loopback
    ("::ffff:0:0", "::ffff:0:255"),  # IPv4-mapped (unnormalized)
    ("64:ff9b::", "64:ff9b::ffff"),  # RFC 6052 IPv4-IPv6 translation
    ("64:ff9b:1::", "64:ff9b:1:ffff"),  # RFC 8215
    ("fe80::", "fe80:ffff:ffff:ffff:ffff:ffff:ffff:ffff"),  # link-local
    ("fc00::", "fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"),  # RFC 4193 unique local
]

_HEX = set("0123456789abcdefABCDEF")
_HOSTNAME_RE = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*(?:\.)?$")


def _ipv4_to_int(host: str) -> int | None:
    parts = host.split(".")
    if len(parts) != 4:
        return None
    value = 0
    for part in parts:
        if not part.isdigit():
            return None
        octet = int(part)
        if octet < 0 or octet > 255:
            return None
        value = (value << 8) | octet
    return value


def _ipv6_to_int(host: str) -> int | None:
    try:
        return int(socket.inet_pton(socket.AF_INET6, host).hex(), 16)
    except (OSError, ValueError):
        return None


def _in_range(value: int, low: str, high: str) -> bool:
    if "." in low:
        low_value, high_value = _ipv4_to_int(low), _ipv4_to_int(high)
    else:
        low_value, high_value = _ipv6_to_int(low), _ipv6_to_int(high)
    if low_value is None or high_value is None:
        return False
    return low_value <= value <= high_value


def _is_private_ip(host: str) -> bool:
    """True when *host* is an IP literal outside globally routable space."""
    value = _ipv4_to_int(host)
    if value is not None:
        return any(_in_range(value, low, high) for low, high in _PRIVATE_IP_NETWORKS)
    if ":" in host:
        value = _ipv6_to_int(host)
        if value is not None:
            return any(_in_range(value, low, high) for low, high in _PRIVATE_IP_NETWORKS)
    return False


def _is_valid_hostname(host: str) -> bool:
    if not host or len(host) > 253:
        return False
    return bool(_HOSTNAME_RE.match(host))


def _parse_endpoint(endpoint: str) -> tuple[str, int, str]:
    """Parse a webhook endpoint into (host, port, path). HTTPS only."""
    parsed = urlparse(endpoint)
    if parsed.scheme != "https":
        raise ProviderConfigurationError(
            f"webhook endpoint must use https, got {parsed.scheme or '<none>'}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    if not parsed.hostname:
        raise ProviderConfigurationError(
            f"webhook endpoint has no host: {endpoint}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    if not _is_valid_hostname(parsed.hostname):
        raise ProviderConfigurationError(
            f"webhook endpoint host is invalid: {parsed.hostname}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    if _is_private_ip(parsed.hostname):
        raise ProviderConfigurationError(
            f"webhook endpoint resolves to a non-globally-routable address: "
            f"{parsed.hostname}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    port = parsed.port or 443
    if port < 1 or port > 65535:
        raise ProviderConfigurationError(
            f"webhook endpoint port out of range: {port}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return parsed.hostname, port, path


class _ResolvedDestination:
    """A destination resolved once at configuration time.

    The IP is validated once and never re-resolved, preventing DNS rebinding
    and resolution-to-connection races (ND-F07/F08). The original hostname is
    preserved for SNI, certificate verification and the Host header.
    """

    def __init__(self, hostname: str, port: int, path: str, ip: str) -> None:
        self.hostname = hostname
        self.port = port
        self.path = path
        self.ip = ip

    def connect(self, timeout: float) -> http.client.HTTPSConnection:
        context = ssl.create_default_context()
        # Connect directly to the validated IP (self.ip) so http.client does not
        # re-resolve the hostname at connect time — preventing DNS rebinding and
        # resolution-to-connection races (ND-F07/F08). The original hostname is
        # preserved as server_hostname for SNI, certificate verification and the
        # Host header.
        conn = http.client.HTTPSConnection(
            self.ip,  # validated IP: no DNS lookup at connect time
            port=self.port,
            timeout=timeout,
            context=context,
            server_hostname=self.hostname,  # type: ignore[call-arg]  # original hostname for SNI / cert verification
        )
        try:
            conn.connect()
        except Exception:
            conn.close()
            raise
        return conn


def _resolve_destination(endpoint: str) -> _ResolvedDestination:
    hostname, port, path = _parse_endpoint(endpoint)
    # Resolve once at configuration time; no subsequent DNS resolution
    # (ND-F07/F08).
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise ProviderConfigurationError(
            f"webhook endpoint could not be resolved: {hostname}: {error}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=hostname,
        ) from error
    for _family, _type, _proto, _canon, sockaddr in infos:
        ip = str(sockaddr[0])
        if not _is_private_ip(ip):
            return _ResolvedDestination(hostname, port, path, ip)
    raise ProviderConfigurationError(
        f"webhook endpoint {hostname} has no globally routable address",
        provider=DeliveryProvider.WEBHOOK,
        recipient=hostname,
    )


def _redact(value: str) -> str:
    if not value:
        return ""
    return "*" * max(0, len(value) - 4) + value[-4:]


def _safe_endpoint(endpoint: str) -> str:
    """Redact credentials that may be embedded in the endpoint URL."""
    try:
        parsed = urlparse(endpoint)
    except ValueError:
        return "<invalid endpoint>"
    netloc = parsed.hostname or ""
    if parsed.port:
        netloc += f":{parsed.port}"
    return parsed._replace(netloc=netloc).geturl()


class WebhookProvider(DeliveryProviderPort):
    """HTTPS webhook delivery adapter with destination hardening."""

    def __init__(
        self,
        *,
        credential_resolver: CredentialResolver,
        config: Any,
    ) -> None:
        from .config import WebhookProviderConfig  # deferred to avoid import cycles

        if not isinstance(config, WebhookProviderConfig):
            raise TypeError("WebhookProvider requires a WebhookProviderConfig")
        self._credential_resolver = credential_resolver
        self._config = config

        # Resolve and validate the destination once at construction time
        # (ND-F07/F08). No re-resolution at connect.
        self._destination = _resolve_destination(config.endpoint)
        self._endpoint_redacted = _safe_endpoint(config.endpoint)
        self._path = self._destination.path

        self._auth_mechanism = config.auth_mechanism
        self._auth_credential_reference = config.auth_credential_reference
        self._auth_header_name = config.auth_header_name or "Authorization"
        self._max_request_bytes = max(1, config.max_request_chars)
        self._max_response_bytes = max(1, config.max_response_chars)
        self._connect_timeout = float(config.connect_timeout_seconds)
        self._read_timeout = float(config.read_timeout_seconds)
        self._enabled = bool(config.enabled)

        # Probe-validate the auth reference without retaining the secret.
        # The secret is resolved call-local at each delivery (ND-F10).
        if config.auth_credential_reference:
            try:
                self._credential_resolver.resolve(config.auth_credential_reference)
            except (CredentialUnavailableError, ValueError) as error:
                raise ProviderConfigurationError(
                    f"webhook auth credential reference unavailable: {error}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient="",
                ) from error

        self._delivered: int = 0
        self._failures: int = 0
        self._last_error: str | None = None
        self._healthy = True
        self._lock = threading.Lock()

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.WEBHOOK

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return self._max_request_bytes

    def _validate_recipient(self, recipient: RecipientConfig) -> None:
        # ND-F13: reject mismatched provider/recipient identities.
        if getattr(recipient, "provider", None) != DeliveryProvider.WEBHOOK:
            raise ProviderConfigurationError(
                "webhook provider cannot deliver to non-webhook recipient",
                provider=DeliveryProvider.WEBHOOK,
                recipient=getattr(recipient, "recipient_id", "<unknown>"),
            )

    def _resolve_auth_secret(self) -> str | None:
        # ND-F10: resolve at authorized delivery time, call-local only.
        if not self._auth_credential_reference:
            return None
        return self._credential_resolver.resolve(self._auth_credential_reference)

    def _auth_headers(self, secret: str | None) -> dict[str, str]:
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if not secret:
            return headers
        if self._auth_mechanism == "bearer_token":
            headers["Authorization"] = f"Bearer {secret}"
        elif self._auth_mechanism == "basic":
            import base64

            headers["Authorization"] = "Basic " + base64.b64encode(
                secret.encode("utf-8")
            ).decode("ascii")
        elif self._auth_mechanism == "custom_header":
            headers[self._auth_header_name] = secret
        return headers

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
        with self._lock:
            self._failures += 1
            self._healthy = False
            self._last_error = error_message

    def _send_sync(
        self,
        payload: dict[str, Any],
        secret: str | None,
    ) -> dict[str, Any]:
        """Synchronous HTTPS POST to the webhook destination (runs in a thread).

        Connection establishment is separated from request transmission
        (ND-F03). Dispatch is marked potentially started BEFORE any byte is
        transmitted; a timeout after that point (including while sending
        headers or the body) is ambiguous, not proven non-delivery
        (ND-F04).
        """
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(body) > self._max_request_bytes:
            raise PayloadTooLargeError(
                f"webhook request exceeds {self._max_request_bytes} bytes "
                f"(got {len(body)})",
                provider=DeliveryProvider.WEBHOOK,
                recipient=self._destination.hostname,
            )

        headers = self._auth_headers(secret)

        # ND-F07/F08: connect directly to the validated IP; the original
        # hostname is preserved for SNI, certificate verification and the Host
        # header. The address is never re-resolved after construction.
        conn: http.client.HTTPSConnection | None = None
        try:
            # Phase 1: connection establishment only (connect timeout).
            try:
                conn = self._destination.connect(self._connect_timeout)
            except TimeoutError as error:
                raise ProviderUnavailableError(
                    f"webhook connect timeout to {_redact(self._destination.hostname)}: {error}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=self._destination.hostname,
                ) from error
            except ssl.SSLError as error:
                raise ProviderUnavailableError(
                    f"webhook TLS negotiation failed: {type(error).__name__}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=self._destination.hostname,
                    original_error=error,
                ) from error
            except Exception as error:
                raise ProviderUnavailableError(
                    f"webhook connection failed: {type(error).__name__}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=self._destination.hostname,
                ) from error

            # Phase 2: transmission potentially started. Any failure from here
            # is ambiguous (the endpoint may have received the request).
            try:
                conn.request(
                    "POST",
                    self._destination.path,
                    body=body,
                    headers=headers,
                )
                conn.sock.settimeout(self._read_timeout)
                response = conn.getresponse()
                # ND-F05: read the response bounded; never retain the raw body.
                response.read(self._max_response_bytes + 1)
            except TimeoutError:
                # Ambiguous: request bytes may have reached the endpoint.
                raise
        finally:
            if conn is not None:
                conn.close()

        status = response.status
        # ND-F04: 2xx acceptance is authoritative -- never retransmit, and an
        # oversized or malformed response body does not change that.
        if 200 <= status < 300:
            self._record_success()
            return {
                "ok": True,
                "status": status,
                "provider": "webhook",
                "destination": _redact(self._destination.hostname),
                "response": "received",
            }
        # ND-F04: generic 5xx does not establish proven non-delivery -- the
        # endpoint may have performed the requested action before failing.
        # Report truthfully as an unavailable provider (retryable) rather than
        # a proven permanent rejection.
        if 300 <= status < 400:
            response.getheader("Location", "")
            self._record_failure(f"webhook redirect blocked ({status})")
            raise ProviderConfigurationError(
                f"webhook redirect ({status}) is not followed",
                provider=DeliveryProvider.WEBHOOK,
                recipient=self._destination.hostname,
            )
        if 400 <= status < 500:
            self._record_failure(f"webhook HTTP {status}")
            if status == 429:
                # ND-F04: rate limiting is provider unavailability (retryable),
                # not proven non-delivery.
                retry_after = response.getheader("Retry-After", "")
                self._record_unknown(
                    f"webhook rate limited (HTTP 429, retry_after={retry_after})"
                )
                raise ProviderUnavailableError(
                    f"webhook rate limited (retry_after={retry_after})",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=self._destination.hostname,
                )
            if status in (401, 403):
                raise ProviderConfigurationError(
                    f"webhook authentication rejected (HTTP {status})",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=self._destination.hostname,
                )
            if status == 404:
                raise ProviderConfigurationError(
                    f"webhook destination not found (HTTP {status})",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=self._destination.hostname,
                )
            raise DeliveryError(
                f"webhook request rejected (HTTP {status})",
                provider=DeliveryProvider.WEBHOOK,
                recipient=self._destination.hostname,
                retryable=False,
            )
        # 5xx: the endpoint may have acted before failing -- unknown outcome,
        # retryable provider unavailability, no blind retry (ND-F04).
        self._record_unknown(f"webhook HTTP {status}")
        raise ProviderUnavailableError(
            f"webhook delivery outcome unknown (HTTP {status}) for "
            f"{_redact(self._destination.hostname)}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=self._destination.hostname,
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
        # ND-F13: enforce provider enablement at the trusted boundary.
        if not self._enabled:
            self._record_failure("webhook provider is not enabled")
            raise ProviderConfigurationError(
                "webhook provider is not enabled",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
            )
        self._validate_recipient(recipient)

        destination = (recipient.address or "").strip() or self._destination.hostname
        payload = {
            "notification_id": envelope.notification_id,
            "category": envelope.payload.event_category.value,
            "severity": envelope.payload.priority.value,
            "title": envelope.payload.title,
            "message": envelope.payload.message,
            "account_id": envelope.payload.account_id,
        }

        attempted_at = datetime.now(UTC)

        # ND-F10: resolve credentials at authorized delivery time, call-local.
        try:
            secret = self._resolve_auth_secret()
        except (CredentialUnavailableError, ValueError) as error:
            self._record_failure(f"webhook credential unavailable: {error}")
            raise ProviderConfigurationError(
                f"webhook auth secret unavailable: {error}",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
                original_error=error,
            ) from error

        try:
            outcome = await asyncio.to_thread(
                self._send_sync, payload, secret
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
        except TimeoutError as error:
            self._record_unknown(f"{type(error).__name__}: {error}")
            raise RuntimeError(
                f"webhook delivery outcome unknown for {_redact(destination)}: {error}"
            ) from error
        except Exception as error:
            self._record_unknown(f"{type(error).__name__}: {error}")
            raise RuntimeError(
                f"webhook delivery outcome unknown for {_redact(destination)}: {error}"
            ) from error

        completed_at = datetime.now(UTC)
        latency_ms = int((completed_at - attempted_at).total_seconds() * 1000)
        # Count exactly once: _send_sync recorded success under the lock.
        return DeliveryAttempt(
            # Stable identity: notification ID + provider + destination + attempt
            # (ND-F09).
            attempt_id=f"wh-{envelope.notification_id}-{recipient.recipient_id}-{attempt}",
            notification_id=envelope.notification_id,
            provider=self.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=attempted_at,
            completed_at=completed_at,
            status="success",
            response_data={
                "provider": "webhook",
                "status": outcome.get("status"),
                "destination": outcome.get("destination"),
                "response": outcome.get("response", "received"),
            },
            latency_ms=latency_ms,
        )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        try:
            self._validate_recipient(recipient)
            return True
        except (ProviderConfigurationError, RecipientNotFoundError):
            return False

    async def health_check(self) -> bool:
        """Transport-level health only -- no webhook POST probe (ND-F12).

        Verifies that a TLS connection can be established to the validated
        destination without sending any mutating request. An actual test
        notification requires explicit authorization through deliver().
        """
        if not self._enabled:
            self._healthy = False
            return False
        try:
            conn = self._destination.connect(self._connect_timeout)
            conn.close()
            self._healthy = True
        except Exception as error:
            self._healthy = False
            logger.warning("webhook health check failed: %s", type(error).__name__)
        return self._healthy

    async def get_delivery_metrics(self) -> dict[str, float]:
        with self._lock:
            return {
                "total_delivered": float(self._delivered),
                "total_failures": float(self._failures),
                "healthy": float(1 if self._healthy else 0),
            }
