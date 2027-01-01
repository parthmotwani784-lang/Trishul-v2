"""Tests for BRAHMA bounded queues (B4, B-D06, B-D08).

Overflow is truthful and per-scope: a slow subscriber never blocks
unrelated feeds, and dropped observations are recorded as evidence.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from trishul.brahma.observation import (
    Observation,
    ObservationIdentity,
)
from trishul.brahma.queue import BoundedFeedQueue, QueueFull


def _utc() -> datetime:
    return datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _obs(seq: int) -> Observation:
    return Observation(
        identity=ObservationIdentity(
            provider="synthetic",
            feed_id="feed-1",
            source_symbol="EURUSD",
            observation_id=f"obs-{seq}",
            data_type="tick",
        ),
        source_sequence=seq,
        local_sequence=seq,
        event_at=_utc(),
        received_at=_utc(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
    )


def test_queue_fifo_order():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=4, overflow_policy="drop_oldest")
    for i in range(3):
        q.put(_obs(i))
    assert [q.get(timeout=0).source_sequence for _ in range(3)] == [0, 1, 2]
    assert q.get(timeout=0) is None


def test_queue_capacity_hard_cap():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=2, overflow_policy="drop_oldest")
    q.put(_obs(1))
    q.put(_obs(2))
    assert len(q) == 2


def test_queue_drop_oldest_records_overflow():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=2, overflow_policy="drop_oldest")
    q.put(_obs(1))
    q.put(_obs(2))
    q.put(_obs(3))  # drops obs-1
    assert len(q) == 2
    assert q.overflow_count() == 1
    evidence = q.overflow_evidence()
    assert evidence is not None
    assert evidence.scope_id == "s1"
    assert evidence.dropped_count == 1
    remaining = [q.get(timeout=0).source_sequence for _ in range(2)]
    assert remaining == [2, 3]


def test_queue_no_overflow_evidence_before_drops():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=4, overflow_policy="drop_oldest")
    q.put(_obs(1))
    assert q.overflow_evidence() is None


def test_queue_backpressure_block_refuses_when_full():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=1, overflow_policy="backpressure")
    q.put(_obs(1))
    with pytest.raises(QueueFull):
        q.put(_obs(2))
    assert len(q) == 1
    assert q.overflow_count() == 0  # backpressure refuses, never silently drops


def test_queue_block_policy_same_as_backpressure():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=1, overflow_policy="block")
    q.put(_obs(1))
    with pytest.raises(QueueFull):
        q.put(_obs(2))


def test_queue_get_timeout_returns_none_on_empty():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=4, overflow_policy="drop_oldest")
    assert q.get(timeout=0) is None


def test_queue_clear_returns_count_and_empties():
    q = BoundedFeedQueue[Observation](scope_id="s1", max_entries=4, overflow_policy="drop_oldest")
    q.put(_obs(1))
    q.put(_obs(2))
    assert q.clear() == 2
    assert len(q) == 0
    assert q.get(timeout=0) is None


def test_queue_max_entries_must_be_positive():
    with pytest.raises(ValueError):
        BoundedFeedQueue[Observation](scope_id="s1", max_entries=0, overflow_policy="drop_oldest")


def test_queue_is_per_scope():
    q_a = BoundedFeedQueue[Observation](
        scope_id="scope-a", max_entries=2, overflow_policy="drop_oldest"
    )
    q_b = BoundedFeedQueue[Observation](
        scope_id="scope-b", max_entries=2, overflow_policy="drop_oldest"
    )
    q_a.put(_obs(1))
    q_b.put(_obs(2))
    assert q_a.get(timeout=0).source_sequence == 1
    assert q_b.get(timeout=0).source_sequence == 2
    # Filling scope-a does not affect scope-b.
    q_a.put(_obs(3))
    q_a.put(_obs(4))
    q_a.put(_obs(5))
    assert q_a.overflow_count() == 1
    assert q_b.overflow_count() == 0
    q_b.put(_obs(99))
    assert q_b.get(timeout=0).source_sequence == 99
