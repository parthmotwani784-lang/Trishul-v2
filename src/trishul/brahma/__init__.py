"""BRAHMA — provider-independent live market-data ingestion and readiness.

BRAHMA is an upstream ingestion/readiness service. It publishes factual
market-feed health evidence; it never predicts, authorizes trades, submits
orders, or alters financial risk policy. All qualification is offline using
deterministic synthetic providers only.
"""

from __future__ import annotations

from .calendar import CalendarState, MarketCalendar
from .capabilities import (
    FeedCapabilities,
    SequenceAvailability,
    SequenceContinuity,
    ordering_semantics,
)
from .clock import ClockIntegrity, ClockStatus
from .config import BRAHMACfg, FreshnessPolicy, ResourceLimits
from .dedup import DedupTable
from .errors import (
    FeedClockAnomaly,
    FeedError,
    FeedRejected,
    FeedSequenceGap,
    FeedStale,
    FeedUnsupported,
)
from .freshness import FreshnessState, FreshnessTracker
from .ingest import DataFactoryConverter, ObservationValidator, SymbolResolver
from .integration import (
    aggregate_readiness_projection,
    feed_health_module_view,
    rules_evidence_read_side,
)
from .notifications import (
    DEFAULT_PRODUCER_ID,
    BrahmaNotificationEvent,
    NotificationPublisher,
    PublishResult,
    notification_category_for,
    notification_priority_for,
)
from .observation import (
    Observation,
    ObservationIdentity,
    ObservationKind,
)
from .ports import FeedPort
from .sequence import SequenceGapDetector, SequenceStatus
from .state import AggregateHealth, FeedHealth, ScopeKey

__all__ = [
    "AggregateHealth",
    "BRAHMACfg",
    "DataFactoryConverter",
    "DedupTable",
    "FeedCapabilities",
    "FeedClockAnomaly",
    "FeedError",
    "FeedHealth",
    "FeedPort",
    "FeedRejected",
    "FeedSequenceGap",
    "FeedStale",
    "FeedUnsupported",
    "FreshnessPolicy",
    "ClockIntegrity",
    "ClockStatus",
    "CalendarState",
    "FreshnessState",
    "FreshnessTracker",
    "MarketCalendar",
    "NotificationPublisher",
    "BrahmaNotificationEvent",
    "DEFAULT_PRODUCER_ID",
    "PublishResult",
    "aggregate_readiness_projection",
    "feed_health_module_view",
    "rules_evidence_read_side",
    "notification_category_for",
    "notification_priority_for",
    "Observation",
    "ObservationIdentity",
    "ObservationKind",
    "ObservationValidator",
    "ResourceLimits",
    "ScopeKey",
    "SequenceAvailability",
    "SequenceContinuity",
    "SequenceGapDetector",
    "SequenceStatus",
    "SymbolResolver",
    "ordering_semantics",
]
