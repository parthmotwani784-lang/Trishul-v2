"""TRISHUL V2 Notification System - Independent notification delivery module.

This module provides a production-oriented, offline-testable notification system
capable of receiving structured events from all TRISHUL V2 components and
delivering them through multiple provider channels with full reliability guarantees.
"""

from .contracts import (
    # Routing
    AccountRoutingPolicy,
    AggregatedReport,
    DeduplicationKey,
    DeliveryAttempt,
    DeliveryProvider,
    EscalationRule,
    ExpirationPolicy,
    FirmRoutingPolicy,
    NotificationCategory,
    NotificationEnvelope,
    # Notification
    NotificationEvent,
    NotificationOutbox,
    NotificationPayload,
    # Types
    NotificationPriority,
    NotificationStatus,
    RecipientConfig,
    ReportPayload,
    ReportSchedule,
    ReportSection,
    ReportSectionPayload,
    # Reports
    ReportTemplate,
    RetryPolicy,
    RoutingPolicy,
    RoutingResolution,
)
from .ports import (
    DeliveryProviderPort,
    NotificationDispatchPort,
    NotificationIntakePort,
    NotificationMonitoringPort,
    NotificationPersistencePort,
    NotificationReportingPort,
    NotificationRoutingPort,
)
from .providers import (
    ControlPlaneProvider,
    FailureInjectionProvider,
    InMemoryProvider,
    LocalDurableProvider,
)
from .services import (
    NotificationDispatchService,
    NotificationIntakeService,
    NotificationManager,
    NotificationMonitoringService,
    NotificationPersistenceService,
    NotificationReportingService,
    NotificationRoutingService,
    SQLiteNotificationPersistence,
)

__version__ = "0.1.0"

__all__ = [
    # Contracts - Types
    "NotificationPriority",
    "NotificationCategory",
    "NotificationStatus",
    "DeliveryProvider",
    "RoutingPolicy",
    "ExpirationPolicy",
    "RetryPolicy",
    "DeduplicationKey",
    # Contracts - Notification
    "NotificationEvent",
    "NotificationEnvelope",
    "NotificationPayload",
    "DeliveryAttempt",
    "NotificationOutbox",
    # Contracts - Routing
    "AccountRoutingPolicy",
    "FirmRoutingPolicy",
    "RecipientConfig",
    "EscalationRule",
    "RoutingResolution",
    # Contracts - Reports
    "ReportTemplate",
    "ReportSchedule",
    "ReportPayload",
    "AggregatedReport",
    "ReportSection",
    "ReportSectionPayload",
    # Ports
    "NotificationIntakePort",
    "NotificationDispatchPort",
    "NotificationPersistencePort",
    "NotificationRoutingPort",
    "DeliveryProviderPort",
    "NotificationReportingPort",
    "NotificationMonitoringPort",
    # Providers
    "InMemoryProvider",
    "LocalDurableProvider",
    "FailureInjectionProvider",
    "ControlPlaneProvider",
    # Services
    "NotificationIntakeService",
    "NotificationRoutingService",
    "NotificationDispatchService",
    "NotificationPersistenceService",
    "SQLiteNotificationPersistence",
    "NotificationReportingService",
    "NotificationMonitoringService",
    "NotificationManager",
]
