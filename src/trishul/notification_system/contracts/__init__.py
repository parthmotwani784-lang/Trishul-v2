"""Notification System contracts - validated, versioned notification schemas."""

from .notification import (
    NotificationEnvelope,
    NotificationEvent,
    NotificationOutbox,
    NotificationPayload,
)
from .report import (
    AggregatedReport,
    ReportPayload,
    ReportSchedule,
    ReportSection,
    ReportSectionPayload,
    ReportTemplate,
)
from .routing import (
    AccountRoutingPolicy,
    EscalationRule,
    FirmRoutingPolicy,
    RecipientConfig,
    RoutingResolution,
)
from .types import (
    DeduplicationKey,
    DeliveryAttempt,
    DeliveryProvider,
    ExpirationPolicy,
    NotificationCategory,
    NotificationPriority,
    NotificationStatus,
    RetryPolicy,
    RoutingPolicy,
)

__all__ = [
    # Types
    "NotificationPriority",
    "NotificationCategory",
    "NotificationStatus",
    "DeliveryProvider",
    "RoutingPolicy",
    "ExpirationPolicy",
    "RetryPolicy",
    "DeduplicationKey",
    "DeliveryAttempt",
    "NotificationOutbox",
    # Notification
    "NotificationEvent",
    "NotificationEnvelope",
    "NotificationPayload",
    # Routing
    "AccountRoutingPolicy",
    "FirmRoutingPolicy",
    "RecipientConfig",
    "EscalationRule",
    "RoutingResolution",
    # Reports
    "ReportTemplate",
    "ReportSchedule",
    "ReportPayload",
    "AggregatedReport",
    "ReportSection",
    "ReportSectionPayload",
]
