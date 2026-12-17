"""In-memory notification provider for testing and offline use."""

import asyncio
from datetime import UTC, datetime
from typing import Any

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryAttempt, DeliveryProvider
from ..ports.provider import (
    DeliveryProviderPort,
    ProviderUnavailableError,
)


class InMemoryProvider(DeliveryProviderPort):
    """In-memory delivery provider for testing and offline development.

    Stores delivered notifications in memory for inspection.
    Does not persist across restarts.
    """

    def __init__(self, *, fail_after: int | None = None, fail_rate: float = 0.0):
        """Initialize the in-memory provider.

        Args:
            fail_after: Fail after N successful deliveries (for testing)
            fail_rate: Probability of failure (0.0 to 1.0)
        """
        self._delivered: list[dict[str, Any]] = []
        self._fail_after = fail_after
        self._fail_rate = fail_rate
        self._delivery_count = 0
        self._lock = asyncio.Lock()
        self._healthy = True

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.IN_MEMORY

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
        """Store notification in memory as 'delivered'."""
        async with self._lock:
            if not self._healthy:
                raise ProviderUnavailableError(
                    f"Provider {self.provider_type.value} marked unhealthy for recipient {recipient.recipient_id}",
                    provider=self.provider_type,
                    recipient=recipient.recipient_id,
                )

            self._delivery_count += 1

            # Simulate failure for testing
            import random

            if self._fail_after is not None and self._delivery_count > self._fail_after:
                raise ProviderUnavailableError(
                    f"Simulated failure after {self._fail_after} deliveries for {self.provider_type.value}",
                    provider=self.provider_type,
                    recipient=recipient.recipient_id,
                )
            if self._fail_rate > 0 and random.random() < self._fail_rate:
                raise ProviderUnavailableError(
                    f"Simulated random failure for {self.provider_type.value}",
                    provider=self.provider_type,
                    recipient=recipient.recipient_id,
                )

            # Record delivery
            delivered_record = {
                "envelope": envelope.model_dump(mode="json"),
                "recipient": recipient.model_dump(mode="json"),
                "attempt": attempt,
                "delivered_at": datetime.now(UTC).isoformat(),
            }
            self._delivered.append(delivered_record)

            return DeliveryAttempt(
                attempt_id=f"attempt-{self._delivery_count}",
                notification_id=envelope.notification_id,
                provider=self.provider_type,
                recipient=recipient.recipient_id,
                attempted_at=datetime.now(UTC),
                completed_at=datetime.now(UTC),
                status="success",
                response_data={"stored": True, "index": len(self._delivered) - 1},
                latency_ms=1,
            )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate recipient has required fields for in-memory provider."""
        return bool(recipient.address.strip())

    async def health_check(self) -> bool:
        """Check provider health."""
        return self._healthy

    async def get_delivery_metrics(self) -> dict[str, float]:
        """Get provider metrics."""
        async with self._lock:
            return {
                "total_delivered": float(len(self._delivered)),
                "delivery_count": float(self._delivery_count),
            }

    def get_delivered(self) -> list[dict[str, Any]]:
        """Get all delivered notifications (for testing)."""
        return self._delivered.copy()

    def clear(self) -> None:
        """Clear delivered notifications (for testing)."""
        self._delivered.clear()
        self._delivery_count = 0

    def set_healthy(self, healthy: bool) -> None:
        """Set provider health state (for testing)."""
        self._healthy = healthy
