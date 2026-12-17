"""Notification monitoring service - exposes metrics and health information."""

from dataclasses import dataclass
from typing import Any

from trishul.contracts.types import Identifier, UtcTime
from trishul.ports.clock import Clock

from ..contracts.types import (
    DeliveryProvider,
    NotificationPriority,
    NotificationStatus,
)
from ..ports.monitoring import NotificationMonitoringPort
from ..ports.persistence import NotificationPersistencePort


@dataclass
class NotificationMetricsData:
    """Concrete metrics data class for monitoring."""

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
    account_queue_pressure: dict[Identifier, float]
    account_failure_rate: dict[Identifier, float]

    # Timestamp
    collected_at: UtcTime


class NotificationMonitoringService(NotificationMonitoringPort):
    """Service for notification system observability."""

    def __init__(
        self,
        persistence: NotificationPersistencePort,
        clock: Clock,
    ):
        """Initialize the monitoring service.

        Args:
            persistence: Persistence port for querying metrics
            clock: Injected clock for timestamps
        """
        self._persistence = persistence
        self._clock = clock
        self._custom_metrics: dict[str, float] = {}
        self._metric_labels: dict[str, dict[str, str]] = {}

    async def get_metrics(self) -> NotificationMetricsData:
        """Get current metrics snapshot."""
        # Get counts from persistence
        status_counts: dict[NotificationStatus, int] = {}
        for status in NotificationStatus:
            count = await self._persistence.count_by_status(status)
            status_counts[status] = count

        # Get queue depth by priority (would query pending outbox)
        queue_by_priority: dict[NotificationPriority, int] = {}
        for priority in NotificationPriority:
            queue_by_priority[priority] = 0  # Would query

        # Get queue depth by account
        queue_by_account: dict[Identifier, int] = {}

        # Get oldest pending age
        oldest_age = await self._persistence.get_oldest_pending_age()
        oldest_by_priority: dict[NotificationPriority, float | None] = {
            p: None for p in NotificationPriority
        }

        # Provider metrics (would aggregate from providers)
        provider_availability: dict[DeliveryProvider, bool] = {p: True for p in DeliveryProvider}
        provider_latency: dict[DeliveryProvider, float | None] = {p: None for p in DeliveryProvider}
        provider_error_rate: dict[DeliveryProvider, float] = {p: 0.0 for p in DeliveryProvider}

        return NotificationMetricsData(
            queue_depth=status_counts.get(NotificationStatus.PENDING, 0)
            + status_counts.get(NotificationStatus.QUEUED, 0),
            queue_depth_by_priority=queue_by_priority,
            queue_depth_by_account=queue_by_account,
            oldest_pending_age_seconds=oldest_age,
            oldest_pending_by_priority=oldest_by_priority,
            notifications_received_total=sum(status_counts.values()),
            notifications_delivered_total=status_counts.get(NotificationStatus.DELIVERED, 0),
            notifications_failed_total=status_counts.get(NotificationStatus.FAILED, 0),
            notifications_deduplicated_total=status_counts.get(NotificationStatus.DEDUPLICATED, 0),
            notifications_suppressed_total=status_counts.get(NotificationStatus.SUPPRESSED, 0),
            notifications_expired_total=status_counts.get(NotificationStatus.EXPIRED, 0),
            dead_letter_total=status_counts.get(NotificationStatus.DEAD_LETTER, 0),
            delivery_attempts_total=0,  # Would aggregate
            delivery_successes_total=0,
            delivery_failures_total=0,
            delivery_retries_total=0,
            avg_dispatch_latency_ms=None,
            p50_dispatch_latency_ms=None,
            p95_dispatch_latency_ms=None,
            p99_dispatch_latency_ms=None,
            provider_availability=provider_availability,
            provider_latency_ms=provider_latency,
            provider_error_rate=provider_error_rate,
            account_queue_pressure={},
            account_failure_rate={},
            collected_at=self._clock.now_utc(),
        )

    async def get_health_status(self) -> dict[str, Any]:
        """Get overall health status."""
        metrics = await self.get_metrics()

        # Determine health
        healthy = True
        issues = []

        if metrics.queue_depth > 10000:
            healthy = False
            issues.append("High queue depth")

        if metrics.oldest_pending_age_seconds and metrics.oldest_pending_age_seconds > 3600:
            healthy = False
            issues.append("Old pending notifications")

        if metrics.dead_letter_total > 100:
            healthy = False
            issues.append("High dead letter count")

        provider_issues = sum(1 for v in metrics.provider_availability.values() if not v)
        if provider_issues > 0:
            healthy = False
            issues.append(f"{provider_issues} providers unavailable")

        return {
            "healthy": healthy,
            "issues": issues,
            "queue_depth": metrics.queue_depth,
            "oldest_pending_age_seconds": metrics.oldest_pending_age_seconds,
            "dead_letter_count": metrics.dead_letter_total,
            "provider_availability": metrics.provider_availability,
        }

    async def get_provider_health(self) -> dict[DeliveryProvider, dict[str, Any]]:
        """Get health status for each provider."""
        # Would query each provider's health_check()
        return {}

    async def get_account_health(self, account_id: Identifier) -> dict[str, Any]:
        """Get health status for a specific account."""
        counts = await self._persistence.count_by_account(account_id)
        total = sum(counts.values())
        failed = counts.get(NotificationStatus.FAILED, 0) + counts.get(
            NotificationStatus.DEAD_LETTER, 0
        )
        failure_rate = failed / total if total > 0 else 0.0

        return {
            "account_id": account_id,
            "total_notifications": total,
            "by_status": counts,
            "failure_rate": failure_rate,
            "healthy": failure_rate < 0.1,
        }

    async def record_metric(
        self,
        name: str,
        value: float,
        *,
        labels: dict[str, str] | None = None,
    ) -> None:
        """Record a custom metric."""
        self._custom_metrics[name] = value
        if labels:
            self._metric_labels[name] = labels

    async def check_alerts(self) -> list[dict[str, Any]]:
        """Check for alert conditions."""
        alerts = []
        health = await self.get_health_status()

        if not health["healthy"]:
            alerts.append(
                {
                    "severity": "warning",
                    "message": f"Notification system unhealthy: {', '.join(health['issues'])}",
                    "details": health,
                }
            )

        return alerts

    async def export_metrics(self, format: str = "prometheus") -> str:
        """Export metrics in specified format."""
        metrics = await self.get_metrics()

        if format == "prometheus":
            return self._export_prometheus(metrics)
        elif format == "json":
            import json

            return json.dumps(metrics.__dict__, default=str, indent=2)
        else:
            return self._export_prometheus(metrics)

    def _export_prometheus(self, metrics: NotificationMetricsData) -> str:
        """Export metrics in Prometheus format."""
        lines = [
            "# HELP notification_queue_depth Current queue depth",
            "# TYPE notification_queue_depth gauge",
            f"notification_queue_depth {metrics.queue_depth}",
            "",
            "# HELP notification_oldest_pending_age_seconds Age of oldest pending notification",
            "# TYPE notification_oldest_pending_age_seconds gauge",
            f"notification_oldest_pending_age_seconds {metrics.oldest_pending_age_seconds or 0}",
            "",
            "# HELP notifications_total Total notifications by status",
            "# TYPE notifications_total counter",
        ]

        for status in [
            "received",
            "delivered",
            "failed",
            "deduplicated",
            "suppressed",
            "expired",
            "dead_letter",
        ]:
            value = getattr(metrics, f"notifications_{status}_total", 0)
            lines.append(f'notifications_total{{status="{status}"}} {value}')

        lines.append("")
        lines.append("# HELP provider_availability Provider availability")
        lines.append("# TYPE provider_availability gauge")
        for provider, available in metrics.provider_availability.items():
            lines.append(
                f'provider_availability{{provider="{provider.value}"}} {1 if available else 0}'
            )

        return "\n".join(lines)
