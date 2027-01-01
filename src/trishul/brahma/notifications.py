"""BRAHMA notification publishing adapter.

Bounded, deduplicated notification publishing for BRAHMA infrastructure
events through the existing Notification System intake port. Publish is
non-blocking: events are handed to a dedicated publisher thread so a slow
or unavailable delivery consumer can never block feed processing (B-D08).

Never implements external delivery (Telegram / SMTP / webhook); never
resolves real credentials or mutates configuration or credential stores
(B-D09). Notification categories are read-only reuse of the existing
``NotificationCategory`` taxonomy; the mapping from BRAHMA event kind to
category is fixed and internal.

Delivery is attempted on the publisher thread only. If no intake port is
configured (offline qualification scope) events are accepted and counted
locally without any external side effect.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Literal
from uuid import uuid4

from trishul.brahma.errors import FeedError
from trishul.contracts.types import Identifier, UtcTime, utc_datetime
from trishul.notification_system.contracts.notification import NotificationEvent
from trishul.notification_system.contracts.types import (
    NotificationCategory,
    NotificationPriority,
)

DEFAULT_PRODUCER_ID = Identifier("brahma")
_NO_VALUE = object()

NotificationKind = Literal[
    "feed_health_degraded",
    "feed_sequence_gap",
    "feed_overflow",
    "feed_worker_failed",
    "feed_shutdown",
    "feed_unavailable",
]

# Fixed read-only mapping from BRAHMA event kind to the existing
# NotificationCategory taxonomy (no new categories, no configuration freedom).
_KIND_CATEGORY: Mapping[NotificationKind, NotificationCategory] = {
    "feed_health_degraded": NotificationCategory.SERVICE_HEALTH_DEGRADATION,
    "feed_sequence_gap": NotificationCategory.DATA_INGESTION_FAILURE,
    "feed_overflow": NotificationCategory.RESOURCE_EXHAUSTION,
    "feed_worker_failed": NotificationCategory.UNEXPECTED_PROCESS_TERMINATION,
    "feed_shutdown": NotificationCategory.SERVICE_HEALTH_DEGRADATION,
    "feed_unavailable": NotificationCategory.STALE_MARKET_DATA,
}

# Fixed read-only priority per kind.
_KIND_PRIORITY: Mapping[NotificationKind, NotificationPriority] = {
    "feed_worker_failed": NotificationPriority.P1,
    "feed_overflow": NotificationPriority.P1,
    "feed_sequence_gap": NotificationPriority.P2,
    "feed_health_degraded": NotificationPriority.P2,
    "feed_unavailable": NotificationPriority.P2,
    "feed_shutdown": NotificationPriority.P3,
}


def notification_category_for(kind: NotificationKind) -> NotificationCategory:
    """Existing-taxonomy category for a BRAHMA event kind (read-only)."""
    return _KIND_CATEGORY[kind]


def notification_priority_for(kind: NotificationKind) -> NotificationPriority:
    """Default priority for a BRAHMA event kind (read-only)."""
    return _KIND_PRIORITY[kind]


@dataclass(frozen=True, slots=True)
class BrahmaNotificationEvent:
    """BRAHMA infrastructure event offered to notification intake.

    ``scope_id`` binds the event to one feed scope; it is never embedded in
    notification identifiers (scope ids may contain characters forbidden in
    ``Identifier``).
    """

    kind: NotificationKind
    scope_id: str
    title: str
    message: str
    event_at: UtcTime
    category: NotificationCategory | None = None
    priority: NotificationPriority | None = None
    structured_payload: dict[str, object] = field(default_factory=dict)
    deduplication_key: str | None = None

    def __post_init__(self) -> None:
        if not self.title or not self.message:
            raise ValueError("title and message must be non-empty")
        object.__setattr__(self, "category", self.category or notification_category_for(self.kind))
        object.__setattr__(self, "priority", self.priority or notification_priority_for(self.kind))


@dataclass(frozen=True, slots=True)
class PublishResult:
    """Outcome of ``NotificationPublisher.publish`` (never blocks the caller)."""

    accepted: bool
    enqueued_at: UtcTime
    reason: str
    dedup_hit: bool = False
    queue_depth: int = 0


class NotificationPublisher:
    """Thread-bounded, deduplicated publisher for BRAHMA infrastructure events.

    ``publish()`` is non-blocking and never waits on delivery. A dedicated
    publisher thread drains the bounded queue and attempts delivery through
    the configured intake port. A slow or failing delivery consumer inflates
    queue depth and error counters truthfully; it never blocks feed
    processing.
    """

    def __init__(
        self,
        *,
        now: Callable[[], datetime],
        intake_port: object | None = None,
        producer_id: Identifier = DEFAULT_PRODUCER_ID,
        max_queue_size: int = 256,
        max_dedup_entries: int = 4096,
        dedup_ttl_seconds: int = 300,
        max_event_bytes: int = 65536,
    ) -> None:
        if max_queue_size < 1:
            raise ValueError("max_queue_size must be >= 1")
        if max_dedup_entries < 1:
            raise ValueError("max_dedup_entries must be >= 1")
        if dedup_ttl_seconds < 1:
            raise ValueError("dedup_ttl_seconds must be >= 1")
        if max_event_bytes < 1:
            raise ValueError("max_event_bytes must be >= 1")
        self._max_event_bytes = max_event_bytes
        self._now = now
        self._intake_port = intake_port
        self._producer_id = _require_identifier(producer_id, "producer_id")
        self._max_queue_size = max_queue_size
        self._max_dedup_entries = max_dedup_entries
        self._dedup_ttl = timedelta(seconds=dedup_ttl_seconds)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[BrahmaNotificationEvent | None] | None = None
        self._thread: threading.Thread | None = None
        self._started = False
        self._closed = False
        self._lock = threading.Lock()
        self._dedup: dict[str, datetime] = {}
        self._sequence = 0
        self._instance = uuid4().hex
        self._enqueued = 0
        self._accepted_depth = 0  # publisher-side, lock-protected accepted depth
        self._duplicates = 0
        self._overflows = 0
        self._delivered = 0
        self._delivery_errors = 0

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> None:
        """Start the publisher thread and its delivery loop."""
        with self._lock:
            if self._closed or self._started:
                return
            self._loop = asyncio.new_event_loop()
            self._queue = asyncio.Queue(maxsize=self._max_queue_size)
            self._started = True
            self._thread = threading.Thread(
                target=self._run, name="brahma-notification-publisher", daemon=True
            )
            self._thread.start()

    def _run(self) -> None:
        assert self._loop is not None
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._delivery_loop())
        finally:
            self._loop.close()

    async def _delivery_loop(self) -> None:
        assert self._queue is not None
        while True:
            event = await self._queue.get()
            if event is None:
                return  # shutdown sentinel
            try:
                delivered = await self._deliver_one(event)
                if delivered:
                    with self._lock:
                        self._delivered += 1
            except Exception:  # delivery failure is evidence, not a publisher failure
                with self._lock:
                    self._delivery_errors += 1
            finally:
                with self._lock:
                    self._accepted_depth = max(0, self._accepted_depth - 1)

    async def _deliver_one(self, event: BrahmaNotificationEvent) -> bool:
        """Attempt delivery of one event. Returns True only when offered to an intake port."""
        port = self._intake_port
        if port is None:
            return False  # no delivery provider configured in offline scope
        notification = self._to_notification_event(event)
        received_at = utc_datetime(self._now())
        intake = getattr(port, "intake_event", None)
        if intake is None:
            return False
        if inspect.iscoroutinefunction(intake):
            result = await intake(
                notification, producer_id=self._producer_id, received_at=received_at
            )
        else:
            result = intake(notification, producer_id=self._producer_id, received_at=received_at)
        if result not in {"accepted", "duplicate"}:
            raise FeedError(scope="notification_intake", reason="intake_not_accepted")
        return bool(result == "accepted")

    def _to_notification_event(self, event: BrahmaNotificationEvent) -> NotificationEvent:
        self._sequence += 1
        notification_id = f"brahma.{self._instance}.{self._sequence}"
        return NotificationEvent(
            kind="notification_event",
            schema_version=1,
            source_module="brahma",
            event_category=event.category or notification_category_for(event.kind),
            priority=event.priority or notification_priority_for(event.kind),
            title=event.title,
            message=event.message,
            source_event_id=notification_id,
            correlation_id=notification_id,
            account_id=None,
            firm_id=None,
            strategy_id=None,
            instrument_id=None,
            structured_payload=dict(event.structured_payload),
            deduplication_key=event.deduplication_key,
            event_timestamp=event.event_at,
        )

    # -- publish (non-blocking) ----------------------------------------------

    def publish(self, event: BrahmaNotificationEvent) -> PublishResult:
        """Offer an event for delivery without blocking the caller.

        Returns immediately with an accepted/rejected result. Rejection
        reasons (``duplicate``, ``queue_full``, ``publisher_closed``,
        ``publisher_not_started``) are truthful overflow/backpressure
        evidence, never silent loss.
        """
        stamp = utc_datetime(self._now())
        try:
            payload = json.dumps(event.structured_payload, allow_nan=False, ensure_ascii=True)
            if (
                len(payload) + len(event.title.encode()) + len(event.message.encode())
                > self._max_event_bytes
            ):
                return PublishResult(False, stamp, "event_size_exceeded")
            if event.deduplication_key is not None and len(event.deduplication_key) > 128:
                return PublishResult(False, stamp, "invalid_deduplication_key")
            event = replace(event, structured_payload=json.loads(payload))
        except ValueError, TypeError:
            return PublishResult(False, stamp, "invalid_event")
        with self._lock:
            if self._closed:
                return PublishResult(False, stamp, "publisher_closed", queue_depth=0)
            if not self._started:
                return PublishResult(False, stamp, "publisher_not_started", queue_depth=0)
            if self._accepted_depth >= self._max_queue_size:
                self._overflows += 1
                return PublishResult(False, stamp, "queue_full", queue_depth=self._accepted_depth)
            key = event.deduplication_key
            if key is not None:
                seen = self._dedup.get(key)
                if seen is not None and stamp - seen < self._dedup_ttl:
                    self._duplicates += 1
                    return PublishResult(
                        False, stamp, "duplicate", dedup_hit=True, queue_depth=self._accepted_depth
                    )
                self._dedup[key] = stamp
                self._evict_dedup_locked(stamp)
            # Acceptance is atomic with the capacity check: the depth is
            # reserved here and released only after delivery completes, so a
            # blocked or slow consumer truthfully inflates backpressure.
            self._accepted_depth += 1
            self._enqueued += 1
            depth = self._accepted_depth
            assert self._loop is not None and self._queue is not None
            future = asyncio.run_coroutine_threadsafe(self._queue.put(event), self._loop)
            future.add_done_callback(self._record_enqueue_error)
        return PublishResult(True, stamp, "accepted", queue_depth=depth)

    def _record_enqueue_error(self, future: concurrent.futures.Future[None]) -> None:
        if future.cancelled() or future.exception() is not None:
            with self._lock:
                self._delivery_errors += 1

    # -- shutdown ------------------------------------------------------------

    def shutdown(self, timeout: float) -> None:
        """Request shutdown and require termination acknowledgement.

        Waits up to ``timeout`` seconds for the publisher thread to drain
        its queue and exit. If termination cannot be confirmed, ownership
        stays blocked and ``FeedError("shutdown_blocked")`` is raised
        (B-D07).
        """
        if timeout < 0:
            raise ValueError("timeout must be >= 0")
        with self._lock:
            already_closed = self._closed
            self._closed = True
            loop = self._loop
            queue = self._queue
            if not already_closed and loop is not None and queue is not None:
                asyncio.run_coroutine_threadsafe(queue.put(None), loop)
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout)
            if thread.is_alive():
                raise FeedError(scope=self._producer_id, reason="shutdown_blocked", retryable=False)

    # -- introspection -------------------------------------------------------

    def _queue_depth_locked(self) -> int:
        return self._accepted_depth

    def queue_depth(self) -> int:
        with self._lock:
            return self._accepted_depth

    def enqueued_count(self) -> int:
        with self._lock:
            return self._enqueued

    def duplicate_count(self) -> int:
        with self._lock:
            return self._duplicates

    def overflow_count(self) -> int:
        with self._lock:
            return self._overflows

    def delivered_count(self) -> int:
        with self._lock:
            return self._delivered

    def delivery_error_count(self) -> int:
        with self._lock:
            return self._delivery_errors

    def is_running(self) -> bool:
        with self._lock:
            return self._started and not self._closed

    def _evict_dedup_locked(self, stamp: datetime) -> None:
        cutoff = stamp - self._dedup_ttl
        expired = [key for key, seen_at in self._dedup.items() if seen_at < cutoff]
        for key in expired:
            self._dedup.pop(key, None)
        if len(self._dedup) > self._max_dedup_entries:
            oldest = sorted(self._dedup.items(), key=lambda item: item[1])[
                : len(self._dedup) - self._max_dedup_entries
            ]
            for key, _ in oldest:
                self._dedup.pop(key, None)


def _require_identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 128:
        raise ValueError(f"invalid {field}: {value!r}")
    if not (value[0].isalnum() and all(ch.isalnum() or ch in "_.:-" for ch in value)):
        raise ValueError(f"invalid {field}: {value!r}")
    return value


__all__ = [
    "BrahmaNotificationEvent",
    "DEFAULT_PRODUCER_ID",
    "FeedError",
    "NotificationCategory",
    "NotificationKind",
    "NotificationPriority",
    "NotificationPublisher",
    "PublishResult",
    "notification_category_for",
    "notification_priority_for",
]
