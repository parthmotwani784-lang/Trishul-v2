"""Control Plane notification provider for dashboard integration."""

import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from trishul.contracts.types import Identifier

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryAttempt, DeliveryProvider
from ..ports.provider import (
    DeliveryProviderPort,
    ProviderUnavailableError,
)


class ControlPlaneProvider(DeliveryProviderPort):
    """Control Plane provider for dashboard/management UI integration.

    Delivers notifications to an in-memory queue that can be polled
    by a dashboard or management interface. Notifications are retained
    for a configurable TTL and can be queried by various filters.
    """

    def __init__(
        self,
        *,
        max_queue_size: int = 10000,
        default_ttl_seconds: int = 3600,
    ):
        """Initialize the Control Plane provider.

        Args:
            max_queue_size: Maximum notifications to retain
            default_ttl_seconds: Default time-to-live for notifications
        """
        self.max_queue_size = max_queue_size
        self.default_ttl_seconds = default_ttl_seconds
        self._queue: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()
        self._healthy = True
        self._metrics: dict[str, float] = defaultdict(float)

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.CONTROL_PLANE

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return 10 * 1024 * 1024  # 10 MB

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Add notification to control plane queue."""
        async with self._lock:
            if not self._healthy:
                raise ProviderUnavailableError(
                    f"Provider {self.provider_type.value} marked unhealthy for recipient {recipient.recipient_id}",
                    provider=self.provider_type,
                    recipient=recipient.recipient_id,
                )

            # Enforce queue size limit (FIFO eviction)
            if len(self._queue) >= self.max_queue_size:
                self._queue.pop(0)
                self._metrics["evicted"] += 1

            record = {
                "id": f"cp-{len(self._queue)}-{datetime.now(UTC).strftime('%Y%m%d%H%M%S%f')}",
                "envelope": envelope.model_dump(mode="json"),
                "recipient": recipient.model_dump(mode="json"),
                "attempt": attempt,
                "received_at": datetime.now(UTC).isoformat(),
                "expires_at": (
                    datetime.now(UTC).timestamp() + self.default_ttl_seconds
                ),
                "acknowledged": False,
                "acknowledged_at": None,
            }

            self._queue.append(record)
            self._metrics["total_received"] += 1

            attempt_id = str(record["id"])
            return DeliveryAttempt(
                attempt_id=attempt_id,
                notification_id=envelope.notification_id,
                provider=self.provider_type,
                recipient=recipient.recipient_id,
                attempted_at=datetime.now(UTC),
                completed_at=datetime.now(UTC),
                status="success",
                response_data={"queued": True, "queue_position": len(self._queue)},
                latency_ms=1,
            )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Control plane accepts all recipients."""
        return True

    async def health_check(self) -> bool:
        """Check provider health."""
        return self._healthy

    async def get_delivery_metrics(self) -> dict[str, float]:
        """Get provider metrics."""
        async with self._lock:
            return dict(self._metrics) | {
                "current_queue_size": float(len(self._queue)),
                "max_queue_size": float(self.max_queue_size),
            }

    # Dashboard query methods
    async def get_notifications(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        account_id: Identifier | None = None,
        priority: str | None = None,
        category: str | None = None,
        status: str | None = None,
        since: datetime | None = None,
        unacknowledged_only: bool = False,
    ) -> list[dict[str, Any]]:
        """Query notifications for dashboard display."""
        async with self._lock:
            now = datetime.now(UTC).timestamp()
            results = []

            for record in reversed(self._queue):  # Newest first
                # Filter expired
                if record["expires_at"] < now:
                    continue

                envelope = record["envelope"]
                payload = envelope.get("payload", {})

                # Apply filters
                if account_id and payload.get("account_id") != account_id:
                    continue
                if priority and payload.get("priority") != priority:
                    continue
                if category and payload.get("event_category") != category:
                    continue
                if status and envelope.get("payload", {}).get("delivery_status") != status:
                    continue
                if since:
                    received_at = datetime.fromisoformat(record["received_at"])
                    if received_at < since:
                        continue
                if unacknowledged_only and record["acknowledged"]:
                    continue

                results.append(record)
                if len(results) >= limit:
                    break

            return results[offset:offset + limit]

    async def acknowledge_notification(self, notification_id: str) -> bool:
        """Mark a notification as acknowledged in the dashboard."""
        async with self._lock:
            for record in self._queue:
                if record["id"] == notification_id:
                    record["acknowledged"] = True
                    record["acknowledged_at"] = datetime.now(UTC).isoformat()
                    return True
            return False

    async def get_queue_stats(self) -> dict[str, Any]:
        """Get queue statistics for monitoring."""
        async with self._lock:
            now = datetime.now(UTC).timestamp()
            active = [r for r in self._queue if r["expires_at"] >= now]
            expired = len(self._queue) - len(active)

            by_priority: dict[str, int] = defaultdict(int)
            by_category: dict[str, int] = defaultdict(int)
            by_account: dict[str, int] = defaultdict(int)

            for record in active:
                payload = record["envelope"].get("payload", {})
                by_priority[payload.get("priority", "unknown")] += 1
                by_category[payload.get("event_category", "unknown")] += 1
                account = payload.get("account_id")
                by_account[account or "global"] += 1

            return {
                "total": len(self._queue),
                "active": len(active),
                "expired": expired,
                "by_priority": dict(by_priority),
                "by_category": dict(by_category),
                "by_account": dict(by_account),
                "acknowledged": sum(1 for r in active if r["acknowledged"]),
                "unacknowledged": sum(1 for r in active if not r["acknowledged"]),
            }

    def clear_expired(self) -> int:
        """Remove expired notifications. Returns count removed."""
        now = datetime.now(UTC).timestamp()
        original_len = len(self._queue)
        self._queue = [r for r in self._queue if r["expires_at"] >= now]
        return original_len - len(self._queue)

    def set_healthy(self, healthy: bool) -> None:
        """Set provider health state."""
        self._healthy = healthy