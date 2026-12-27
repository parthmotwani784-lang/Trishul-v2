"""Notification Manager - main entry point for the Notification System."""

from pathlib import Path
from typing import Any

from trishul.contracts.types import Identifier, UtcTime
from trishul.ports.clock import Clock

from ..contracts.notification import NotificationEnvelope, NotificationEvent
from ..contracts.report import ReportSchedule, ReportTemplate
from ..contracts.routing import (
    AccountRoutingPolicy,
    EscalationRule,
    FirmRoutingPolicy,
    RecipientConfig,
)
from ..contracts.types import (
    DeliveryProvider,
    NotificationCategory,
    NotificationPriority,
)
from ..ports.intake import IntakeResult
from ..ports.persistence import NotificationPersistencePort
from ..ports.provider import DeliveryProviderPort
from ..ports.routing import NotificationRoutingPort
from .dispatch import NotificationDispatchService
from .intake import NotificationIntakeService
from .monitoring import NotificationMonitoringService
from .reporting import NotificationReportingService
from .routing import NotificationRoutingService
from .sqlite_persistence import SQLiteNotificationPersistence


class NotificationManager:
    """Main entry point for the Notification System.

    Coordinates all sub-services and provides a unified interface
    for producing and managing notifications.
    """

    _persistence: NotificationPersistencePort

    def __init__(
        self,
        clock: Clock,
        *,
        persistence: NotificationPersistencePort | None = None,
        routing: NotificationRoutingPort | None = None,
        providers: dict[DeliveryProvider, DeliveryProviderPort] | None = None,
        db_path: str | Path = "./notification_data/notification.db",
        max_queue_size: int = 10000,
    ):
        """Initialize the Notification Manager.

        Args:
            clock: Injected clock for deterministic timestamps
            persistence: Persistence implementation (defaults to SQLite for durability)
            routing: Routing implementation (defaults to in-memory)
            providers: Delivery providers (defaults to in-memory + control plane)
            db_path: Path to SQLite database (used when persistence not provided)
            max_queue_size: Maximum pending outbox entries for backpressure
        """
        self._clock = clock

        # Initialize core services - default to SQLite for operational durability
        if persistence is None:
            self._persistence = SQLiteNotificationPersistence(
                db_path=db_path,
                clock=clock,
                max_queue_size=max_queue_size,
            )
        else:
            self._persistence = persistence
        self._routing = routing or NotificationRoutingService()

        # Initialize providers
        self._providers = providers or {}
        if "in_memory" not in self._providers:
            from ..providers.in_memory import InMemoryProvider

            self._providers[DeliveryProvider("in_memory")] = InMemoryProvider()
        if "control_plane" not in self._providers:
            from ..providers.control_plane import ControlPlaneProvider

            self._providers[DeliveryProvider("control_plane")] = ControlPlaneProvider()

        # Initialize sub-services
        self._intake = NotificationIntakeService(
            persistence=self._persistence,
            routing=self._routing,
            clock=self._clock,
        )

        self._dispatch = NotificationDispatchService(
            persistence=self._persistence,
            routing=self._routing,
            providers=self._providers,
            clock=self._clock,
        )

        self._reporting = NotificationReportingService(
            persistence=self._persistence,
            clock=self._clock,
        )

        self._monitoring = NotificationMonitoringService(
            persistence=self._persistence,
            clock=self._clock,
        )

        self._running = False

    # Lifecycle
    async def start(self) -> None:
        """Start all background services."""
        if self._running:
            return
        await self._dispatch.start()
        self._running = True

    async def stop(self) -> None:
        """Stop all background services."""
        await self._dispatch.stop()
        if self._running:
            self._running = False
        # Close persistence connection
        if hasattr(self._persistence, "close"):
            await self._persistence.close()

    @property
    def delivery_failed(self) -> bool:
        return self._dispatch.delivery_failed

    async def drain_once(self) -> int:
        result = await self._dispatch.drain_once()
        self._dispatch.delivery_failed = self._dispatch._worker_supervisor.blocked
        return result

    # Intake interface (producer-facing)
    async def notify(
        self,
        event: NotificationEvent,
        *,
        producer_id: Identifier | None = None,
    ) -> IntakeResult:
        """Submit a notification event from a producer.

        Args:
            event: The notification event to submit
            producer_id: Optional producer identifier

        Returns:
            IntakeResult indicating acceptance status
        """
        return await self._intake.intake_event(
            event,
            producer_id=producer_id or "unknown-producer",
        )

    async def notify_batch(
        self,
        events: list[NotificationEvent],
        *,
        producer_id: Identifier | None = None,
    ) -> list[IntakeResult]:
        """Submit multiple notification events."""
        return await self._intake.intake_batch(
            events,
            producer_id=producer_id or "unknown-producer",
        )

    # Convenience methods for common notification types
    async def notify_risk_breach(
        self,
        account_id: Identifier,
        breach_type: str,
        message: str,
        *,
        priority: NotificationPriority = NotificationPriority.P0,
        producer_id: Identifier = "risk-authority",
        **extra_fields: Any,
    ) -> IntakeResult:
        """Send a risk breach notification."""
        category_map = {
            "drawdown": "drawdown_breach",
            "daily_loss": "daily_loss_breach",
            "exposure": "exposure_limit_breach",
            "margin": "margin_warning",
            "kill_switch": "kill_switch_activation",
        }
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module=producer_id,
            event_category=NotificationCategory(category_map.get(breach_type, "drawdown_breach")),
            priority=priority,
            title=f"Risk Breach: {breach_type}",
            message=message,
            account_id=account_id,
            structured_payload=extra_fields,
        )
        return await self.notify(event, producer_id=producer_id)

    async def notify_execution_failure(
        self,
        account_id: Identifier,
        failure_type: str,
        message: str,
        *,
        priority: NotificationPriority = NotificationPriority.P1,
        producer_id: Identifier = "shiva",
        **extra_fields: Any,
    ) -> IntakeResult:
        """Send an execution failure notification."""
        category_map = {
            "rejection": "order_rejection",
            "timeout": "execution_timeout",
            "failure": "execution_failure",
            "partial_fill": "partial_fill_anomaly",
            "slippage": "excessive_slippage",
            "disconnection": "broker_disconnection",
        }
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module=producer_id,
            event_category=NotificationCategory(
                category_map.get(failure_type, "execution_failure")
            ),
            priority=priority,
            title=f"Execution Failure: {failure_type}",
            message=message,
            account_id=account_id,
            structured_payload=extra_fields,
        )
        return await self.notify(event, producer_id=producer_id)

    async def notify_research_event(
        self,
        event_type: str,
        message: str,
        *,
        priority: NotificationPriority = NotificationPriority.P3,
        producer_id: Identifier = "vishnu",
        strategy_id: Identifier | None = None,
        **extra_fields: Any,
    ) -> IntakeResult:
        """Send a research/validation notification."""
        category_map = {
            "started": "research_job_started",
            "completed": "research_job_completed",
            "failed": "research_job_failed",
            "candidate": "strategy_candidate_discovered",
            "validation_passed": "validation_passed",
            "validation_failed": "validation_failed",
            "walk_forward": "walk_forward_results",
            "monte_carlo": "monte_carlo_results",
            "night_backtest": "night_backtester_completion",
            "morning_report": "morning_research_report",
        }
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module=producer_id,
            event_category=NotificationCategory(
                category_map.get(event_type, "research_job_completed")
            ),
            priority=priority,
            title=f"Research: {event_type}",
            message=message,
            strategy_id=strategy_id,
            structured_payload=extra_fields,
        )
        return await self.notify(event, producer_id=producer_id)

    async def notify_infrastructure_event(
        self,
        event_type: str,
        message: str,
        *,
        priority: NotificationPriority = NotificationPriority.P2,
        producer_id: Identifier = "monitoring",
        **extra_fields: Any,
    ) -> IntakeResult:
        """Send an infrastructure/data notification."""
        category_map = {
            "stale_data": "stale_market_data",
            "missing_data": "missing_historical_data",
            "corruption": "data_corruption",
            "ingestion_failure": "data_ingestion_failure",
            "db_failure": "database_failure",
            "degradation": "service_health_degradation",
            "termination": "unexpected_process_termination",
            "exhaustion": "resource_exhaustion",
            "security": "security_failure",
            "config": "configuration_failure",
        }
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module=producer_id,
            event_category=NotificationCategory(
                category_map.get(event_type, "service_health_degradation")
            ),
            priority=priority,
            title=f"Infrastructure: {event_type}",
            message=message,
            structured_payload=extra_fields,
        )
        return await self.notify(event, producer_id=producer_id)

    async def notify_strategy_lifecycle(
        self,
        event_type: str,
        strategy_id: Identifier,
        message: str,
        *,
        priority: NotificationPriority = NotificationPriority.P3,
        producer_id: Identifier = "strategy-registry",
        **extra_fields: Any,
    ) -> IntakeResult:
        """Send a strategy lifecycle notification."""
        category_map = {
            "registration": "candidate_registration",
            "approval": "strategy_approval",
            "suspension": "strategy_suspension",
            "retirement": "strategy_retirement",
            "degradation": "strategy_performance_degradation",
        }
        event = NotificationEvent(
            schema_version=1,
            kind="notification_event",
            source_module=producer_id,
            event_category=NotificationCategory(
                category_map.get(event_type, "candidate_registration")
            ),
            priority=priority,
            title=f"Strategy {event_type}: {strategy_id}",
            message=message,
            strategy_id=strategy_id,
            structured_payload=extra_fields,
        )
        return await self.notify(event, producer_id=producer_id)

    # Routing configuration
    async def set_account_policy(self, policy: AccountRoutingPolicy) -> None:
        await self._routing.set_account_policy(policy)

    async def set_firm_policy(self, policy: FirmRoutingPolicy) -> None:
        await self._routing.set_firm_policy(policy)

    async def set_recipient(self, recipient: RecipientConfig) -> None:
        await self._routing.set_recipient(recipient)

    async def set_escalation_rule(self, rule: EscalationRule) -> None:
        await self._routing.set_escalation_rule(rule)

    # Reporting
    async def set_report_template(self, template: ReportTemplate) -> None:
        await self._reporting.set_template(template)

    async def set_report_schedule(self, schedule: ReportSchedule) -> None:
        await self._reporting.set_schedule(schedule)

    async def generate_report(
        self,
        template_id: Identifier,
        *,
        period_start: UtcTime,
        period_end: UtcTime,
        **kwargs: Any,
    ) -> Any:
        return await self._reporting.generate_report(
            template_id,
            period_start=period_start,
            period_end=period_end,
            **kwargs,
        )

    # Monitoring
    async def get_metrics(self) -> Any:
        return await self._monitoring.get_metrics()

    async def get_health(self) -> dict[str, Any]:
        health = await self._monitoring.get_health_status()
        quarantined = 0
        if isinstance(self._persistence, SQLiteNotificationPersistence):
            quarantined = await self._persistence.worker_quarantine_count()
        if self._dispatch._worker_supervisor.blocked or quarantined:
            health["healthy"] = False
            health["issues"].append("External worker ownership quarantined")
            health["worker_lifecycle"] = "blocked"
            health["quarantined_operations"] = quarantined
        return health

    async def export_metrics(self, format: str = "prometheus") -> str:
        return await self._monitoring.export_metrics(format)

    # Provider access
    def get_provider(self, provider_type: DeliveryProvider) -> DeliveryProviderPort | None:
        return self._providers.get(provider_type)

    def add_provider(self, provider: DeliveryProviderPort) -> None:
        self._providers[provider.provider_type] = provider

    # Direct dispatch (for testing)
    async def dispatch_now(
        self,
        envelope: NotificationEnvelope,
        resolution: Any,
    ) -> Any:
        return await self._dispatch.dispatch(envelope, resolution)
