"""Notification monitoring port - interface for health metrics and observability."""

from typing import Any, Protocol

from trishul.contracts.types import Identifier, UtcTime

from ..contracts.types import DeliveryProvider, NotificationPriority


class NotificationMetrics(Protocol):
    """Read-only metrics snapshot for monitoring."""

    # Queue metrics
    queue_depth: int
    queue_depth_by_priority: dict[NotificationPriority, int]
    queue_depth_by_account: dict[Identifier, int]

    # Age metrics
    oldest_pending_age_seconds: float | None
    oldest_pending_by_priority: dict[NotificationPriority, float | None]

    # Throughput metrics
    notifications_received_total: int
    notifications_delivered_total: int
    notifications_failed_total: int
    notifications_deduplicated_total: int
    notifications_suppressed_total: int
    notifications_expired_total: int
    dead_letter_total: int

    # Delivery metrics
    delivery_attempts_total: int
    delivery_successes_total: int
    delivery_failures_total: int
    delivery_retries_total: int

    # Latency metrics (milliseconds)
    avg_dispatch_latency_ms: float | None
    p50_dispatch_latency_ms: float | None
    p95_dispatch_latency_ms: float | None
    p99_dispatch_latency_ms: float | None

    # Provider metrics
    provider_availability: dict[DeliveryProvider, bool]
    provider_latency_ms: dict[DeliveryProvider, float | None]
    provider_error_rate: dict[DeliveryProvider, float]

    # Account isolation metrics
    account_queue_pressure: dict[Identifier, float]  # 0.0 to 1.0
    account_failure_rate: dict[Identifier, float]

    # Timestamp
    collected_at: UtcTime


class NotificationMonitoringPort(Protocol):
    """Port for notification system observability.

    Implementations expose metrics, health checks, and alerts
    for operational monitoring.
    """

    async def get_metrics(self) -> NotificationMetrics:
        """Get current metrics snapshot.

        Returns:
            NotificationMetrics with current values
        """
        ...

    async def get_health_status(self) -> dict[str, Any]:
        """Get overall health status.

        Returns:
            Dict with health indicators
        """
        ...

    async def get_provider_health(self) -> dict[DeliveryProvider, dict[str, Any]]:
        """Get health status for each provider.

        Returns:
            Dict mapping provider to health info
        """
        ...

    async def get_account_health(
        self,
        account_id: Identifier,
    ) -> dict[str, Any]:
        """Get health status for a specific account.

        Args:
            account_id: Account identifier

        Returns:
            Dict with account-specific health info
        """
        ...

    async def record_metric(
        self,
        name: str,
        value: float,
        *,
        labels: dict[str, str] | None = None,
    ) -> None:
        """Record a custom metric.

        Args:
            name: Metric name
            value: Metric value
            labels: Optional labels
        """
        ...

    async def check_alerts(self) -> list[dict[str, Any]]:
        """Check for alert conditions.

        Returns:
            List of active alerts
        """
        ...

    async def export_metrics(self, format: str = "prometheus") -> str:
        """Export metrics in specified format.

        Args:
            format: Export format (prometheus, json, etc.)

        Returns:
            Formatted metrics string
        """
        ...
