"""Behavioral tests for ClockIntegrity (B3, B-D10).

Covers: healthy source/receipt/wall relationship, future observations,
skewed source clocks, backward wall-clock rollback, untrusted timestamps,
and epoch reset clearing wall-clock history.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from trishul.brahma.clock import ClockIntegrity

_BASE = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)


def _integrity(max_skew_seconds: int = 60) -> ClockIntegrity:
    return ClockIntegrity(now=lambda: _BASE, max_skew_seconds=max_skew_seconds)


def test_healthy_when_event_receipt_wall_agree():
    integrity = _integrity()
    assert (
        integrity.check(
            event_at=_BASE - timedelta(seconds=1),
            received_at=_BASE,
        )
        == "healthy"
    )


def test_future_event_timestamp():
    integrity = _integrity()
    assert (
        integrity.check(
            event_at=_BASE + timedelta(seconds=10),
            received_at=_BASE,
        )
        == "future"
    )


def test_skewed_source_clock_beyond_tolerance():
    integrity = _integrity(max_skew_seconds=5)
    assert (
        integrity.check(
            event_at=_BASE - timedelta(seconds=20),
            received_at=_BASE,
        )
        == "skewed"
    )


def test_within_skew_is_healthy():
    integrity = _integrity(max_skew_seconds=60)
    assert (
        integrity.check(
            event_at=_BASE - timedelta(seconds=30),
            received_at=_BASE,
        )
        == "healthy"
    )


def test_backward_wall_clock_is_anomaly():
    integrity = _integrity()
    integrity.check(event_at=_BASE, received_at=_BASE, wall_now=_BASE)
    # Wall clock rolls back by a minute.
    assert (
        integrity.check(
            event_at=_BASE - timedelta(seconds=30),
            received_at=_BASE - timedelta(seconds=30),
            wall_now=_BASE - timedelta(seconds=60),
        )
        == "backward"
    )


def test_naive_timestamps_are_untrusted():
    integrity = _integrity()
    assert (
        integrity.check(
            event_at=datetime(2026, 6, 15, 12, 0, 0),
            received_at=_BASE,
        )
        == "untrusted"
    )


def test_epoch_reset_clears_wall_clock_history():
    integrity = _integrity()
    integrity.check(event_at=_BASE, received_at=_BASE, wall_now=_BASE)
    integrity.reset()
    # After reset, an earlier wall clock is a fresh baseline, not backward.
    assert (
        integrity.check(
            event_at=_BASE - timedelta(seconds=30),
            received_at=_BASE - timedelta(seconds=30),
            wall_now=_BASE - timedelta(seconds=30),
        )
        == "healthy"
    )


__all__ = [
    "test_healthy_when_event_receipt_wall_agree",
    "test_future_event_timestamp",
    "test_skewed_source_clock_beyond_tolerance",
    "test_within_skew_is_healthy",
    "test_backward_wall_clock_is_anomaly",
    "test_naive_timestamps_are_untrusted",
    "test_epoch_reset_clears_wall_clock_history",
]
