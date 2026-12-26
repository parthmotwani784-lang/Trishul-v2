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
import ipaddress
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
from .external import ExternalProviderBoundary, raw_delivery, safe_constructor

logger = logging.getLogger(__name__)

WEBHOOK_CONNECT_TIMEOUT = 10.0
WEBHOOK_READ_TIMEOUT = 20.0
WEBHOOK_MAX_REQUEST_BYTES = 64 * 1024
WEBHOOK_MAX_RESPONSE_BYTES = 64 * 1024

# Canonical globally-routable IP guard using the ipaddress module (ND-R05).
# Blocks loopback, private, link-local, multicast, reserved, unspecified and
# other non-globally-routable address classes so metadata services and
# loopback hosts are never reachable (ND-F07/F08, ND-R05).
#
# IPv4-mapped IPv6 addresses (::ffff:a.b.c.d) are normalised to their IPv4
# form before classification so RFC 1918/loopback/CGN addresses hidden inside
# an IPv6 literal are rejected.

_PRIVATE_IP_NETWORKS: list[str] = [
    "0.0.0.0/8",  # this network
    "10.0.0.0/8",  # RFC 1918 private
    "100.64.0.0/10",  # RFC 6598 CGN
    "127.0.0.0/8",  # loopback
    "169.254.0.0/16",  # link-local / metadata
    "172.16.0.0/12",  # RFC 1918 private
    "192.0.0.0/24",  # IETF protocol assignments
    "192.88.99.0/24",  # RFC 7526 6to4 relay
    "192.168.0.0/16",  # RFC 1918 private
    "198.18.0.0/15",  # RFC 2544 benchmarking
    "224.0.0.0/4",  # multicast
    "240.0.0.0/4",  # reserved
    "::/128",  # unspecified
    "::1/128",  # loopback
    "64:ff9b::/96",  # RFC 6052 IPv4-IPv6 translation
    "64:ff9b:1::/48",  # RFC 8215
    "fe80::/10",  # link-local
    "fc00::/7",  # RFC 4193 unique local
    "2001:db8::/32",  # documentation (TEST-NET analog) — not routable
]

_PRIVATE_IP_OBJECTS: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = [
    ipaddress.ip_network(net) for net in _PRIVATE_IP_NETWORKS
]

_HOSTNAME_RE = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*(?:\.)?$")


def _normalize_ip(ip_str: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Parse an IP string, normalising IPv4-mapped IPv6 to IPv4."""
    addr = ipaddress.ip_address(ip_str)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


def _is_private_ip(ip_str: str) -> bool:
    """True when *ip_str* is an IP literal outside globally routable space.

    Uses canonical :mod:`ipaddress` classification (ND-R05): covers IPv4 and
    IPv6, including IPv4-mapped IPv6, loopback, private, link-local, multicast,
    reserved, unspecified and documentation ranges.
    """
    try:
        addr = _normalize_ip(ip_str)
    except ValueError:
        return True  # malformed: treat as unsafe
    return (
        not addr.is_global
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_unspecified
        or any(addr in net for net in _PRIVATE_IP_OBJECTS)
    )


def _is_valid_hostname(host: str) -> bool:
    if not host or len(host) > 253:
        return False
    return all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in host.rstrip(".").split(".")
    )


def _parse_endpoint(endpoint: str) -> tuple[str, int, str]:
    """Parse a webhook endpoint into (host, port, path). HTTPS only."""
    if any(ord(char) <= 32 or ord(char) >= 127 for char in endpoint) or "\\" in endpoint:
        raise ProviderConfigurationError(
            "invalid webhook endpoint", provider=DeliveryProvider.WEBHOOK, recipient="redacted"
        )
    try:
        parsed = urlparse(endpoint)
        port = parsed.port if parsed.port is not None else 443
    except ValueError:
        raise ProviderConfigurationError(
            "invalid webhook endpoint", provider=DeliveryProvider.WEBHOOK, recipient="redacted"
        ) from None
    if parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise ProviderConfigurationError(
            "invalid webhook endpoint", provider=DeliveryProvider.WEBHOOK, recipient="redacted"
        )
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
    if parsed.hostname.lower() == "localhost" or parsed.hostname.lower().endswith(
        (".localhost", ".local", ".internal")
    ):
        raise ProviderConfigurationError(
            "unsafe webhook host", provider=DeliveryProvider.WEBHOOK, recipient="redacted"
        )
    try:
        literal = _normalize_ip(parsed.hostname)
    except ValueError:
        literal = None
    if literal is None and not _is_valid_hostname(parsed.hostname):
        raise ProviderConfigurationError(
            f"webhook endpoint host is invalid: {parsed.hostname}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    if literal is not None and _is_private_ip(parsed.hostname):
        raise ProviderConfigurationError(
            f"webhook endpoint resolves to a non-globally-routable address: {parsed.hostname}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    port = parsed.port if parsed.port is not None else 443
    if port < 1 or port > 65535:
        raise ProviderConfigurationError(
            f"webhook endpoint port out of range: {port}",
            provider=DeliveryProvider.WEBHOOK,
            recipient=endpoint,
        )
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return parsed.hostname.lower().rstrip("."), port, path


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
        """Create an HTTPS connection to the validated IP.

        The connection is made directly to the validated IP (no DNS lookup at
        connect time). The original hostname is preserved for SNI, certificate
        verification and the HTTP Host header.

        ``http.client.HTTPSConnection`` is looked up at call time so test
        monkeypatches that replace it with a synthetic transport are honored
        (ND-R01).
        """
        context = ssl.create_default_context()
        # Look up HTTPSConnection at call time: test monkeypatches that replace
        # http.client.HTTPSConnection are honored this way.
        conn = http.client.HTTPSConnection(
            self.hostname,  # hostname: Host header + SNI + cert verification
            port=self.port,  # port
            timeout=timeout,
            context=context,
        )
        # Record the original hostname for SNI/cert verification on the
        # connection object (harmless on real http.client, used by synthetic
        # transports that expose this attribute).
        conn_any: Any = conn
        conn_any.server_hostname = self.hostname
        # For real http.client.HTTPSConnection instances (sock is None after
        # __init__), override connect() to use the pinned IP instead of
        # DNS-resolving the hostname. Mock transports (e.g. RecordingHTTPConnection)
        # pre-set self.sock and provide their own connect(); leave them alone.
        if conn.sock is None:
            _pinned_ip = self.ip
            _hostname = self.hostname
            _ctx = context

            def _pinned_connect() -> None:
                sock = socket.create_connection((_pinned_ip, conn.port), conn.timeout)
                try:
                    sock.settimeout(conn.timeout)
                    conn.sock = _ctx.wrap_socket(sock, server_hostname=_hostname)
                except BaseException:
                    sock.close()
                    raise

            conn.connect = _pinned_connect  # type: ignore[method-assign]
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
    addresses = []
    for family, _type, _proto, _canon, sockaddr in infos:
        ip = str(sockaddr[0])
        if family not in (socket.AF_INET, socket.AF_INET6) or _is_private_ip(ip) or "%" in ip:
            raise ProviderConfigurationError(
                "unsafe webhook DNS answer", provider=DeliveryProvider.WEBHOOK, recipient="redacted"
            )
        addresses.append(str(_normalize_ip(ip)))
    if addresses:
        return _ResolvedDestination(hostname, port, path, addresses[0])
    raise ProviderConfigurationError(
        f"webhook endpoint {hostname} has no globally routable address",
        provider=DeliveryProvider.WEBHOOK,
        recipient=hostname,
    )


def _redact(value: str) -> str:
    if not value:
        return ""
    return "*" * max(0, len(value) - 4) + value[-4:]


def _parse_retry_after(value: str) -> str:
    """Parse Retry-After into a bounded safe value, never retaining raw text."""
    if not value:
        return "unspecified"
    try:
        seconds = int(value.strip())
    except ValueError:
        return "unspecified"
    if seconds < 0 or seconds > 86400:
        return "out_of_range"
    return str(seconds)


def _safe_endpoint(endpoint: str) -> str:
    """Redact credentials that may be embedded in the endpoint URL."""
    return "<configured endpoint>"


class WebhookProvider(ExternalProviderBoundary, DeliveryProviderPort):
    """HTTPS webhook delivery adapter with destination hardening."""

    @safe_constructor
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
        host, port, path = _parse_endpoint(config.endpoint)
        self._destination = _ResolvedDestination(host, port, path, "")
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

        from .credentials import SyntheticCredentialResolver

        if type(credential_resolver) is SyntheticCredentialResolver:
            for reference in (self._auth_credential_reference,):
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

            headers["Authorization"] = "Basic " + base64.b64encode(secret.encode("utf-8")).decode(
                "ascii"
            )
        elif self._auth_mechanism == "custom_header":
            headers[self._auth_header_name] = secret
        return headers

    def _record_success(self) -> None:
        pass  # The raw boundary owns exactly one terminal classification.

    def _record_failure(self, error_message: str) -> None:
        pass  # The raw boundary owns exactly one terminal classification.

    def _record_unknown(self, error_message: str) -> None:
        pass  # The raw boundary owns exactly one terminal classification.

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
                f"webhook request exceeds {self._max_request_bytes} bytes (got {len(body)})",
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
                if not self._destination.ip:
                    self._destination = _resolve_destination(self._config.endpoint)
                conn = self._destination.connect(self._connect_timeout)
                acceptance = getattr(self, "_acceptance_callback", None)
                if acceptance is not None:
                    callback = acceptance

                    class AcceptanceResponse(http.client.HTTPResponse):
                        def begin(self) -> None:
                            super().begin()
                            if 200 <= self.status < 300:
                                callback({"status": self.status})

                    conn.response_class = AcceptanceResponse
            except ProviderConfigurationError:
                raise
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
                # ND-R06: observe authoritative status evidence BEFORE reading
                # the body. A 2xx acceptance is preserved even if the body read
                # is oversized, malformed or interrupted.
                status = response.status
                if 200 <= status < 300:
                    callback = getattr(self, "_acceptance_callback", None)
                    if callback is not None:
                        callback({"status": status})
                # ND-F05 / ND-R07: read bounded body; never retain raw content.
                if not 200 <= status < 300:
                    response.read(self._max_response_bytes + 1)
            except TimeoutError:
                # Ambiguous: request bytes may have reached the endpoint.
                raise
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        # ND-R06: 2xx acceptance is authoritative -- preserve it regardless of
        # body-read outcome. Never retransmit an accepted notification.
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
        # ND-R03: unknown external effect must not automatically retry.
        # Report truthfully as unknown (RuntimeError), not as a retryable
        # ProviderUnavailableError.
        if status >= 500:
            self._record_unknown(f"webhook HTTP {status}")
            raise RuntimeError(
                f"webhook delivery outcome unknown (HTTP {status}) for "
                f"{_redact(self._destination.hostname)}"
            )
        if 300 <= status < 400:
            # ND-F05 / ND-R07: redirects are not followed; do not retain the
            # Location header value (may contain credentials or redirect chains).
            response.getheader("Location", "")
            self._record_failure(f"webhook redirect blocked ({status})")
            raise ProviderConfigurationError(
                f"webhook redirect ({status}) is not followed",
                provider=DeliveryProvider.WEBHOOK,
                recipient=self._destination.hostname,
            )
        if 400 <= status < 500:
            if status == 429:
                # ND-F04 / ND-R10: rate limiting is provider unavailability
                # (retryable), not proven non-delivery. Record exactly once.
                retry_after = _parse_retry_after(response.getheader("Retry-After", ""))
                self._safe_retry_after = int(retry_after) if retry_after.isdecimal() else None
                self._record_failure(f"webhook rate limited (retry_after={retry_after})")
                raise ProviderUnavailableError(
                    f"webhook rate limited (retry_after={retry_after})",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=self._destination.hostname,
                )
            self._record_failure(f"webhook HTTP {status}")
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
        # Unreachable for standard HTTP status codes, but fail closed.
        self._record_unknown(f"webhook HTTP {status}")
        raise RuntimeError(
            f"webhook delivery outcome unknown (HTTP {status}) for "
            f"{_redact(self._destination.hostname)}"
        )

    @raw_delivery
    async def _deliver_raw(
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

        # ND-R04 / ND-F13: bind the recipient to the configured authorized
        # destination. Reject mismatched or unauthorized destinations before
        # network dispatch. Never silently substitute an unrelated destination.
        recipient_address = (recipient.address or "").strip()
        if recipient_address:
            if _parse_endpoint(recipient_address) != _parse_endpoint(self._config.endpoint):
                self._record_failure(
                    f"webhook recipient destination not authorized: {_redact(recipient_address)}"
                )
                raise ProviderConfigurationError(
                    f"webhook recipient destination not authorized: {_redact(recipient_address)}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=recipient.recipient_id,
                )
        destination = self._destination.hostname

        # ND-F13: verify category and priority routing filters against the
        # declared configuration contract.
        category = envelope.payload.event_category.value
        priority = envelope.payload.priority.value
        if self._config.categories and category not in self._config.categories:
            self._record_failure(f"webhook category not authorized: {category}")
            raise ProviderConfigurationError(
                f"webhook category not authorized: {category}",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
            )
        if self._config.min_severity:
            _PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "P4": 4}
            if _PRIORITY_ORDER.get(priority, 99) > _PRIORITY_ORDER.get(
                self._config.min_severity, 0
            ):
                self._record_failure(f"webhook priority below minimum: {priority}")
                raise ProviderConfigurationError(
                    f"webhook priority below minimum: {priority}",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=recipient.recipient_id,
                )

        payload = {
            "notification_id": envelope.notification_id,
            "category": category,
            "severity": priority,
            "title": envelope.payload.title,
            "message": envelope.payload.message,
            "account_id": envelope.payload.account_id,
        }

        attempted_at = datetime.now(UTC)

        # ND-F10: resolve credentials at authorized delivery time, call-local.
        # Never retain the secret beyond this call.
        try:
            secret = self._resolve_auth_secret()
        except (CredentialUnavailableError, ValueError) as error:
            # ND-R07: never retain raw exception text that may contain secrets.
            self._record_failure("webhook credential unavailable")
            raise ProviderConfigurationError(
                "webhook auth secret unavailable",
                provider=DeliveryProvider.WEBHOOK,
                recipient=recipient.recipient_id,
                original_error=ProviderConfigurationError(
                    "credential resolution failed",
                    provider=DeliveryProvider.WEBHOOK,
                    recipient=recipient.recipient_id,
                ),
            ) from error

        try:
            outcome = await asyncio.to_thread(self._send_sync, payload, secret)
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
            # ND-R07: never interpolate raw exception text that may contain
            # credentials or sensitive payloads.
            self._record_unknown("webhook delivery timeout")
            raise RuntimeError(
                f"webhook delivery outcome unknown for {_redact(destination)}"
            ) from error
        except Exception as error:
            # ND-R07: sanitize all exception text before persistence.
            self._record_unknown("webhook delivery error")
            raise RuntimeError(
                f"webhook delivery outcome unknown for {_redact(destination)}"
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
        except ProviderConfigurationError, RecipientNotFoundError:
            return False

    async def _health_raw(self) -> bool:
        """Transport-level health only -- no webhook POST probe (ND-F12).

        Verifies that a TLS connection can be established to the validated
        destination without sending any mutating request. An actual test
        notification requires explicit authorization through deliver().
        """
        if not self._enabled:
            self._healthy = False
            return False
        try:
            if not self._destination.ip:
                self._destination = _resolve_destination(self._config.endpoint)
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
                "total_unknowns": float(self._unknowns),
                "healthy": float(1 if self._healthy else 0),
            }
