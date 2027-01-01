"""Tests for BRAHMA notification publishing adapter (B5).

Covers: non-blocking publish, bounded dedup with TTL, truthful queue_full
overflow evidence, slow-consumer isolation, delivery failure isolation,
startup/shutdown with termination acknowledgement, blocked shutdown, and
that no external delivery provider is required in offline scope.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime
from time import monotonic

import pytest

from trishul.brahma.errors import FeedError
from trishul.brahma.notifications import (
    DEFAULT_PRODUCER_ID,
    BrahmaNotificationEvent,
    NotificationPublisher,
    notification_category_for,
    notification_priority_for,
)
from trishul.notification_system.contracts.types import (
    NotificationCategory,
    NotificationPriority,
)


def _utc(year=2026, month=1, day=1, hour=0, minute=0, second=0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


def _event(
    *,
    kind="feed_health_degraded",
    scope_id="scope-1",
    dedup_key=None,
    category=None,
    priority=None,
) -> BrahmaNotificationEvent:
    return BrahmaNotificationEvent(
        kind=kind,
        scope_id=scope_id,
        title="feed health",
        message="feed degraded",
        event_at=_utc(),
        category=category,
        priority=priority,
        deduplication_key=dedup_key,
    )


class _RecordingIntake:
    """Fake intake port: records events, optional per-event delay, optional failure, optional non-return."""

    def __init__(
        self,
        *,
        delay: float = 0.0,
        fail: bool = False,
        never_return: threading.Event | None = None,
    ) -> None:
        self.events = []
        self.delay = delay
        self.fail = fail
        self.never_return = never_return
        self.delivered = threading.Event()

    async def intake_event(self, event, *, producer_id, received_at) -> str:
        self.delivered.set()
        if self.fail:
            raise ValueError("injected intake failure")
        if self.never_return is not None:
            self.never_return.wait()
        if self.delay:
            await asyncio.sleep(self.delay)
        self.events.append(event)
        return "accepted"


def _wait_for(delivered: threading.Event, timeout: float = 5.0) -> None:
    deadline = monotonic() + timeout
    while not delivered.is_set():
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("delivery did not occur")
        delivered.wait(timeout=min(0.05, remaining))


def _wait_for_count(count_fn, expected: int, timeout: float = 5.0) -> None:
    deadline = monotonic() + timeout
    while count_fn() < expected:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError(f"expected count {expected}, got {count_fn()}")
        threading.Event().wait(min(0.05, remaining))


def test_category_and_priority_defaults_are_read_only() -> None:
    assert notification_category_for("feed_overflow") == NotificationCategory.RESOURCE_EXHAUSTION
    assert (
        notification_category_for("feed_sequence_gap")
        == NotificationCategory.DATA_INGESTION_FAILURE
    )
    assert notification_category_for("feed_unavailable") == NotificationCategory.STALE_MARKET_DATA
    assert notification_priority_for("feed_worker_failed") == NotificationPriority.P1
    assert notification_priority_for("feed_shutdown") == NotificationPriority.P3


def test_publish_before_start_is_rejected() -> None:
    def now():
        return _utc()

    pub = NotificationPublisher(now=now)
    try:
        result = pub.publish(_event())
        assert result.accepted is False
        assert result.reason == "publisher_not_started"
        assert result.dedup_hit is False
    finally:
        pub.shutdown(1.0)


def test_publish_after_shutdown_is_rejected() -> None:
    def now():
        return _utc()

    pub = NotificationPublisher(now=now)
    pub.start()
    pub.shutdown(1.0)
    try:
        result = pub.publish(_event())
        assert result.accepted is False
        assert result.reason == "publisher_closed"
        assert result.queue_depth == 0
    finally:
        pub.shutdown(1.0)


def test_publish_accepted_and_delivered_to_intake_port() -> None:
    intake = _RecordingIntake()

    def now():
        return _utc()

    pub = NotificationPublisher(now=now, intake_port=intake)
    pub.start()
    try:
        event = _event(dedup_key="k-1")
        result = pub.publish(event)
        assert result.accepted is True
        assert result.reason == "accepted"
        assert result.dedup_hit is False
        assert result.enqueued_at.tzinfo is not None
        assert result.queue_depth >= 1
        _wait_for(intake.delivered)
        _wait_for_count(pub.delivered_count, 1)
        assert pub.delivered_count() == 1
        assert pub.delivery_error_count() == 0
        assert len(intake.events) == 1
        delivered = intake.events[0]
        assert delivered.source_module == "brahma"
        assert delivered.title == "feed health"
        assert delivered.message == "feed degraded"
        assert delivered.event_timestamp == event.event_at
        assert delivered.deduplication_key == "k-1"
    finally:
        pub.shutdown(1.0)


def test_producer_id_is_bounded_identifier() -> None:
    intake = _RecordingIntake()
    pub = NotificationPublisher(now=lambda: _utc(), intake_port=intake, producer_id="brahma.test")
    pub.start()
    try:
        pub.publish(_event())
        _wait_for(intake.delivered)
    finally:
        pub.shutdown(1.0)
    assert pub._producer_id == "brahma.test"  # type: ignore[attr-defined]


def test_duplicate_dedup_key_within_ttl_is_rejected() -> None:
    t = [_utc(2026, 1, 1, 12, 0, 0)]
    pub = NotificationPublisher(now=lambda: t[0], dedup_ttl_seconds=60)
    pub.start()
    try:
        event = _event(dedup_key="k-1")
        first = pub.publish(event)
        assert first.accepted is True
        t[0] = _utc(2026, 1, 1, 12, 0, 30)  # still within TTL
        second = pub.publish(event)
        assert second.accepted is False
        assert second.reason == "duplicate"
        assert second.dedup_hit is True
        assert pub.duplicate_count() == 1
    finally:
        pub.shutdown(1.0)


def test_duplicate_dedup_key_after_ttl_is_accepted_again() -> None:
    t = [_utc(2026, 1, 1, 12, 0, 0)]
    pub = NotificationPublisher(now=lambda: t[0], dedup_ttl_seconds=60)
    pub.start()
    try:
        event = _event(dedup_key="k-1")
        assert pub.publish(event).accepted is True
        t[0] = _utc(2026, 1, 1, 12, 1, 0)  # beyond TTL
        assert pub.publish(event).accepted is True
        assert pub.duplicate_count() == 0
    finally:
        pub.shutdown(1.0)


def test_queue_full_is_truthful_overflow_evidence() -> None:
    release = threading.Event()
    intake = _RecordingIntake(never_return=release)
    pub = NotificationPublisher(
        now=lambda: _utc(), intake_port=intake, max_queue_size=1, dedup_ttl_seconds=60
    )
    pub.start()
    try:
        # First event is accepted; its delivery blocks the publisher thread.
        assert pub.publish(_event(dedup_key="k-1")).accepted is True
        _wait_for(intake.delivered)  # delivery loop is blocked inside intake_event
        # Depth is reserved while delivery is in flight: the next event is
        # truthfully refused as queue_full, never silently lost.
        second = pub.publish(_event(dedup_key="k-2"))
        assert second.accepted is False
        assert second.reason == "queue_full"
        assert second.queue_depth == 1
        assert pub.overflow_count() == 1
        assert pub.queue_depth() == 1
    finally:
        release.set()
        pub.shutdown(2.0)


def test_slow_consumer_is_isolated_and_non_blocking() -> None:
    intake = _RecordingIntake(never_return=threading.Event())
    pub = NotificationPublisher(now=lambda: _utc(), intake_port=intake, max_queue_size=16)
    pub.start()
    try:
        # First event's delivery blocks the (slow) consumer.
        assert pub.publish(_event(dedup_key="k-0")).accepted is True
        _wait_for(intake.delivered)
        # Every later publish returns immediately: the blocked consumer never
        # blocks the caller or unrelated feeds (B-D08).
        results = [pub.publish(_event(dedup_key=f"k-{i}")) for i in range(1, 6)]
        assert all(r.accepted is True for r in results)
        assert pub.delivered_count() == 0  # nothing delivered while blocked
        assert pub.queue_depth() == 6  # in-flight delivery holds its depth reservation
        # Release the slow consumer: all queued events deliver.
        intake.never_return.set()
        _wait_for_count(pub.delivered_count, 6)
        assert pub.delivered_count() == 6
        assert pub.queue_depth() == 0
    finally:
        pub.shutdown(2.0)


def test_intake_failure_is_isolated_from_publisher() -> None:
    intake = _RecordingIntake(fail=True)
    pub = NotificationPublisher(now=lambda: _utc(), intake_port=intake, max_queue_size=16)
    pub.start()
    try:
        assert pub.publish(_event(dedup_key="k-1")).accepted is True
        # Delivery error counted; publisher keeps accepting events.
        _wait_for_count(pub.delivery_error_count, 1)
        assert pub.delivered_count() == 0
        assert pub.publish(_event(dedup_key="k-2")).accepted is True
    finally:
        pub.shutdown(2.0)


def test_shutdown_waits_for_termination_acknowledgement() -> None:
    intake = _RecordingIntake()
    pub = NotificationPublisher(now=lambda: _utc(), intake_port=intake, max_queue_size=16)
    pub.start()
    pub.publish(_event())
    _wait_for(intake.delivered)
    thread = pub._thread  # type: ignore[attr-defined]
    pub.shutdown(2.0)
    assert thread is not None and not thread.is_alive()
    assert pub.is_running() is False


def test_shutdown_is_idempotent() -> None:
    pub = NotificationPublisher(now=lambda: _utc())
    pub.start()
    pub.shutdown(2.0)
    pub.shutdown(2.0)  # second shutdown must not raise


def test_blocked_shutdown_raises_shutdown_blocked() -> None:
    release = threading.Event()
    intake = _RecordingIntake(never_return=release)
    pub = NotificationPublisher(now=lambda: _utc(), intake_port=intake, max_queue_size=16)
    pub.start()
    try:
        assert pub.publish(_event(dedup_key="k-1")).accepted is True
        _wait_for(intake.delivered)  # delivery loop blocked; thread cannot terminate
        # Shutdown cannot confirm termination: ownership stays blocked.
        with pytest.raises(FeedError) as excinfo:
            pub.shutdown(0.5)
        assert excinfo.value.reason == "shutdown_blocked"
        thread = pub._thread  # type: ignore[attr-defined]
        assert thread is not None and thread.is_alive()  # ownership still blocked
    finally:
        release.set()
        # Let the delivery thread drain and exit cleanly.
        pub.shutdown(5.0)
        assert pub.is_running() is False


def test_no_intake_port_still_accepts_locally_offline_scope() -> None:
    """No delivery provider configured: events accepted without side effects (B-D09)."""
    pub = NotificationPublisher(now=lambda: _utc())
    pub.start()
    try:
        result = pub.publish(_event())
        assert result.accepted is True
        assert pub.enqueued_count() == 1
        assert pub.delivered_count() == 0
        assert pub.delivery_error_count() == 0
    finally:
        pub.shutdown(1.0)


def test_invalid_queue_and_dedup_limits_are_rejected() -> None:
    with pytest.raises(ValueError):
        NotificationPublisher(now=lambda: _utc(), max_queue_size=0)
    with pytest.raises(ValueError):
        NotificationPublisher(now=lambda: _utc(), max_dedup_entries=0)
    with pytest.raises(ValueError):
        NotificationPublisher(now=lambda: _utc(), dedup_ttl_seconds=0)


def test_dedup_table_is_bounded_and_evicts() -> None:
    t = [_utc(2026, 1, 1, 12, 0, 0)]
    pub = NotificationPublisher(now=lambda: t[0], max_dedup_entries=3, dedup_ttl_seconds=60)
    pub.start()
    try:
        # Fill the dedup table beyond capacity with unique keys.
        for i in range(10):
            assert pub.publish(_event(dedup_key=f"k-{i}")).accepted is True
        # Eviction is bounded; the publisher keeps accepting.
        assert pub.enqueued_count() == 10
        # An evicted key is treated as new again (documented limitation).
        t[0] = _utc(2026, 1, 1, 12, 0, 0)
        assert pub.publish(_event(dedup_key="k-0")).accepted is True
    finally:
        pub.shutdown(1.0)


def test_default_producer_id() -> None:
    assert DEFAULT_PRODUCER_ID == "brahma"
