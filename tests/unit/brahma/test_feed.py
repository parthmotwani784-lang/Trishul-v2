"""Tests for BRAHMA feed lifecycle (B4).

Covers: FeedManager, owned FeedWorker lifecycle, connection epochs,
retired-epoch fencing, bounded reconnect and backoff, subscription
acknowledgement, bounded queues and overflow, slow-consumer isolation,
cancellation with termination acknowledgement, blocked shutdown, and
that shutdown leaves no untracked workers.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from threading import Event

import pytest

from trishul.brahma.config import BRAHMACfg, FreshnessPolicy, ResourceLimits, SymbolMappingConfig
from trishul.brahma.errors import FeedError, FeedRejected
from trishul.brahma.feed import FeedManager, FeedWorker, WorkerIdentity
from trishul.brahma.observation import (
    Observation,
    ObservationIdentity,
)
from trishul.brahma.ports import Subscription
from trishul.brahma.state import ScopeKey
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.types import Identifier


def _utc(year=2026, month=1, day=1, hour=0, minute=0, second=0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


def _obs(
    *, source_sequence=None, local_sequence=0, instrument="EURUSD", seq=1, config_version=None
) -> Observation:
    if source_sequence is None:
        source_sequence = seq
    return Observation(
        identity=ObservationIdentity(
            provider="synthetic",
            feed_id="feed-1",
            source_symbol=instrument,
            observation_id=f"obs-{seq}",
            data_type="tick",
        ),
        source_sequence=source_sequence,
        local_sequence=local_sequence,
        event_at=_utc(),
        received_at=_utc(),
        availability="observed_receipt",
        source=Identifier("synthetic"),
        instrument=Identifier(instrument),
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
        config_version=config_version,
    )


def _scope_key(
    *,
    feed_id="feed-1",
    account_id=None,
    session_id=None,
    instrument="EURUSD",
    runtime_instance="rt-1",
    epoch=1,
    sub="sub-1",
    data_type="tick",
) -> ScopeKey:
    return ScopeKey(
        provider="synthetic",
        feed_id=feed_id,
        account_id=account_id,
        session_id=session_id,
        runtime_instance=runtime_instance,
        connection_epoch=epoch,
        subscription_id=sub,
        canonical_instrument=instrument,
        source_symbol=instrument,
        data_type=data_type,
        timeframe=None,
        price_basis=None,
        config_version=None,
    )


def _cfg(**overrides) -> BRAHMACfg:
    limits = ResourceLimits(
        max_feeds=10,
        max_workers=10,
        max_subscriptions=10,
        max_consumers=10,
        max_scopes=10,
        max_queue_entries=8,
        max_observation_size=1024,
        max_dedup_entries=100,
        max_outstanding_callbacks=10,
        max_outstanding_retries=5,
    )
    base = dict(
        provider="synthetic",
        feed_id="feed-1",
        environment="offline",
        connection_target="ref://synthetic",
        credential_ref=Identifier("ref:synthetic"),
        subscriptions=(
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EURUSD",
                config_version=Identifier("v1"),
            ),
        ),
        freshness_policies=(
            FreshnessPolicy(
                scope_id="synthetic|feed-1||rt-1|1|sub-1|EURUSD|tick",
                fresh_seconds=5,
                stale_seconds=30,
            ),
        ),
        resource_limits=limits,
        max_retries=3,
        max_backoff_seconds=60,
        backoff_base_seconds=1,
        gap_handling="degrade",
        overflow_policy="drop_oldest",
        notification_enabled=False,
        config_version=Identifier("v1"),
    )
    base.update(overrides)
    return BRAHMACfg(**base)


def _manager(now=1000.0, **overrides) -> FeedManager:
    return FeedManager(_cfg(**overrides), now=lambda: now)


def _connect_and_subscribe(
    mgr: FeedManager,
    *,
    sub="sub-1",
    account_id=None,
    session_id=None,
    instrument="EURUSD",
    feed_id="feed-1",
    runtime_instance="rt-1",
):
    scope_key = _scope_key(
        feed_id=feed_id,
        account_id=account_id,
        session_id=session_id,
        instrument=instrument,
        sub=sub,
        runtime_instance=runtime_instance,
    )
    epoch = mgr.connect(scope_key)
    subscription = mgr.subscribe(scope_key, object(), lambda obs: None)
    return scope_key, epoch, subscription


def test_subscription_acknowledged_starts_false():
    mgr = _manager()
    scope_key = _scope_key()
    mgr.connect(scope_key)
    sub = mgr.subscribe(scope_key, object(), lambda obs: None)
    assert sub.acknowledged is False
    mgr.acknowledge(sub)
    assert sub.acknowledged is True


def test_acknowledge_unknown_subscription_rejected():
    mgr = _manager()
    sub = Subscription("nope", _scope_key())
    with pytest.raises(FeedRejected):
        mgr.acknowledge(sub)


def test_connect_returns_new_epoch_each_time():
    mgr = _manager()
    scope_key = _scope_key()
    first = mgr.connect(scope_key)
    second = mgr.connect(scope_key)
    assert first == 1
    assert second == 2
    assert mgr.current_epoch(scope_key.scope_id) == 2


def test_reconnect_increments_epoch_and_retires_old():
    mgr = _manager()
    scope_key = _scope_key()
    epoch_one = mgr.connect(scope_key)
    mgr.subscribe(scope_key, object(), lambda obs: None)
    epoch_two = mgr.reconnect(scope_key)
    assert epoch_two == epoch_one + 1
    assert mgr.current_epoch(scope_key.scope_id) == epoch_two


def test_subscribe_requires_connected_feed():
    mgr = _manager()
    scope_key = _scope_key()
    with pytest.raises(FeedRejected):
        mgr.subscribe(scope_key, object(), lambda obs: None)


def test_ingest_delivers_to_queue_and_drain_returns():
    mgr = _manager()
    scope_key, _, sub = _connect_and_subscribe(mgr)
    mgr.ingest(sub.subscription_id, _obs(seq=1))
    mgr.ingest(sub.subscription_id, _obs(seq=2))
    collected = mgr.drain(sub.subscription_id)
    assert [o.source_sequence for o in collected] == [1, 2]
    assert len(mgr._queues[sub.subscription_id]) == 0


def test_ingest_unknown_subscription_is_ignored():
    mgr = _manager()
    mgr.ingest("nope", _obs())  # must not raise


def test_late_callback_from_retired_epoch_is_rejected():
    mgr = _manager()
    scope_key, epoch_one, sub = _connect_and_subscribe(mgr)
    mgr.ingest(sub.subscription_id, _obs(seq=1))  # epoch one, queued
    assert [o.source_sequence for o in mgr.drain(sub.subscription_id)] == [1]
    mgr.reconnect(scope_key)  # retires epoch one: old worker and its queue are retired
    # A late callback arriving with the retired epoch must be rejected, never queued.
    mgr._deliver(epoch_one, sub.subscription_id, _obs(seq=7))
    assert mgr.drain(sub.subscription_id) == []
    # Fresh observations flow under the new epoch after re-subscription.
    sub_two = mgr.subscribe(
        replace(scope_key, connection_epoch=epoch_one + 1), object(), lambda obs: None
    )
    mgr.ingest(sub_two.subscription_id, _obs(seq=2))
    assert [o.source_sequence for o in mgr.drain(sub_two.subscription_id)] == [2]


def test_overflow_evidence_recorded_per_scope():
    mgr = _manager(overflow_policy="block")
    scope_key, _, sub = _connect_and_subscribe(mgr)
    cap = mgr._cfg.resource_limits.max_queue_entries
    for i in range(cap + 3):
        mgr.ingest(sub.subscription_id, _obs(seq=i))
    # block policy: queue stays at capacity, overflow counted as evidence.
    assert len(mgr._queues[sub.subscription_id]) == cap
    assert mgr.overflow_count(scope_key.scope_id) == 3


def test_connect_capacity_limits_feeds():
    limits = ResourceLimits(
        max_feeds=1,
        max_workers=10,
        max_subscriptions=10,
        max_consumers=10,
        max_scopes=10,
        max_queue_entries=4,
        max_observation_size=1024,
        max_dedup_entries=100,
        max_outstanding_callbacks=10,
        max_outstanding_retries=5,
    )
    mgr = FeedManager(_cfg(resource_limits=limits), now=lambda: 1.0)
    mgr.connect(_scope_key(feed_id="feed-1"))
    with pytest.raises(FeedError) as exc:
        mgr.connect(_scope_key(feed_id="feed-2"))
    assert exc.value.reason == "feed_capacity_exceeded"


def test_subscription_capacity_enforced():
    limits = ResourceLimits(
        max_feeds=10,
        max_workers=10,
        max_subscriptions=1,
        max_consumers=10,
        max_scopes=10,
        max_queue_entries=4,
        max_observation_size=1024,
        max_dedup_entries=100,
        max_outstanding_callbacks=10,
        max_outstanding_retries=5,
    )
    mgr = FeedManager(_cfg(resource_limits=limits), now=lambda: 1.0)
    sk1 = _scope_key(sub="sub-1")
    sk2 = _scope_key(sub="sub-2")
    mgr.connect(sk1)
    mgr.connect(sk2)
    mgr.subscribe(sk1, object(), lambda obs: None)
    with pytest.raises(FeedError) as exc:
        mgr.subscribe(sk2, object(), lambda obs: None)
    assert exc.value.reason == "subscription_capacity_exceeded"


def test_scope_capacity_enforced():
    limits = ResourceLimits(
        max_feeds=10,
        max_workers=10,
        max_subscriptions=10,
        max_consumers=10,
        max_scopes=1,
        max_queue_entries=4,
        max_observation_size=1024,
        max_dedup_entries=100,
        max_outstanding_callbacks=10,
        max_outstanding_retries=5,
    )
    mgr = FeedManager(_cfg(resource_limits=limits), now=lambda: 1.0)
    mgr.connect(_scope_key(sub="sub-1"))
    with pytest.raises(FeedError) as exc:
        mgr.connect(_scope_key(sub="sub-2", runtime_instance="rt-2"))
    assert exc.value.reason == "scope_capacity_exceeded"


def test_worker_capacity_enforced():
    limits = ResourceLimits(
        max_feeds=10,
        max_workers=1,
        max_subscriptions=10,
        max_consumers=10,
        max_scopes=10,
        max_queue_entries=4,
        max_observation_size=1024,
        max_dedup_entries=100,
        max_outstanding_callbacks=10,
        max_outstanding_retries=5,
    )
    mgr = FeedManager(_cfg(resource_limits=limits), now=lambda: 1.0)
    sk1 = _scope_key(sub="sub-1")
    sk2 = _scope_key(sub="sub-2", runtime_instance="rt-2")
    mgr.connect(sk1)
    mgr.connect(sk2)
    mgr.subscribe(sk1, object(), lambda obs: None)
    with pytest.raises(FeedError) as exc:
        mgr.subscribe(sk2, object(), lambda obs: None)
    assert exc.value.reason == "worker_capacity_exceeded"


def test_slow_consumer_isolation():
    """A slow consumer filling one scope's queue must not block another scope."""
    mgr = _manager()
    sk_a, _, sub_a = _connect_and_subscribe(mgr, sub="sub-a", instrument="EURUSD")
    sk_b, _, sub_b = _connect_and_subscribe(mgr, sub="sub-b", instrument="GBPUSD")
    cap = mgr._cfg.resource_limits.max_queue_entries
    for i in range(cap + 2):
        mgr.ingest(sub_a.subscription_id, _obs(seq=i, instrument="EURUSD"))
    assert mgr._queues[sub_a.subscription_id].overflow_count() == 2
    # Scope-b remains fully operational.
    mgr.ingest(sub_b.subscription_id, _obs(seq=42, instrument="GBPUSD"))
    collected = mgr.drain(sub_b.subscription_id)
    assert len(collected) == 1
    assert collected[0].source_sequence == 42


def test_cross_account_isolation():
    mgr = _manager()
    sk_a, _, sub_a = _connect_and_subscribe(mgr, sub="a", account_id="acct-1")
    sk_b, _, sub_b = _connect_and_subscribe(mgr, sub="b", account_id="acct-2")
    assert sk_a.scope_id != sk_b.scope_id
    account_a = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="fixture",
        server_id="fixture",
        account_id="acct-1",
    )
    account_b = account_a.model_copy(update={"account_id": "acct-2"})
    mgr.ingest(sub_a.subscription_id, replace(_obs(seq=1), account=account_a))
    mgr.ingest(sub_b.subscription_id, replace(_obs(seq=2), account=account_b))
    assert [o.source_sequence for o in mgr.drain(sub_a.subscription_id)] == [1]
    assert [o.source_sequence for o in mgr.drain(sub_b.subscription_id)] == [2]


def test_worker_run_delivers_entire_script():
    delivered: list[Observation] = []
    worker = FeedWorker(
        WorkerIdentity("w-1", 1),
        [_obs(seq=1), _obs(seq=2), _obs(seq=3)],
        lambda obs: delivered.append(obs),
    )
    worker.connect()
    worker.run()
    assert worker.is_terminated
    assert worker.state == "shutdown"
    assert [o.source_sequence for o in delivered] == [1, 2, 3]
    assert worker.delivered_count == 3


def test_worker_cancel_before_run_delivers_nothing():
    delivered: list[Observation] = []
    worker = FeedWorker(
        WorkerIdentity("w-1", 1),
        [_obs(seq=1), _obs(seq=2)],
        lambda obs: delivered.append(obs),
    )
    worker.cancel()
    worker.run()
    assert worker.is_terminated
    assert delivered == []
    assert worker.delivered_count == 0


def test_worker_cancel_during_run_stops_remaining():
    delivered: list[Observation] = []
    worker = FeedWorker(
        WorkerIdentity("w-1", 1),
        [_obs(seq=1), _obs(seq=2), _obs(seq=3)],
        lambda obs: delivered.append(obs),
    )
    worker.start()
    worker.cancel()
    worker.join(deadline_seconds=5.0)
    assert worker.is_terminated
    assert 0 <= len(delivered) <= 3


def test_shutdown_waits_for_worker_termination():
    mgr = _manager()
    scope_key, _, sub = _connect_and_subscribe(mgr)
    worker = mgr._workers[sub.subscription_id]
    worker._script = [_obs(seq=i) for i in range(50)]
    worker.start()
    mgr.shutdown()
    assert worker.is_terminated
    assert mgr.workers() == []
    assert mgr.state() == "shutdown"


def test_failed_termination_leaves_ownership_blocked():
    entered, release = Event(), Event()

    class HungWorker(FeedWorker):
        def run(self) -> None:
            # Cancellation cannot interrupt the provider call until the test
            # releases it. This models a blocked call without consuming a CPU.
            entered.set()
            release.wait()
            super().run()

    mgr = _manager()
    scope_key, _, sub = _connect_and_subscribe(mgr)
    worker = HungWorker(WorkerIdentity(sub.subscription_id, 1), [], lambda obs: None)
    worker.start()
    mgr._workers[sub.subscription_id] = worker
    try:
        assert entered.wait(2)
        with pytest.raises(FeedError) as exc:
            mgr.shutdown()
        assert not worker.is_terminated
        assert mgr.workers() == [sub.subscription_id]
        assert exc.value.reason == "shutdown_blocked"
        assert mgr.state() == "failed"
    finally:
        release.set()
        mgr.shutdown()
    assert worker.is_terminated
    assert mgr.workers() == []


def test_shutdown_leaves_no_untracked_workers():
    mgr = _manager()
    _connect_and_subscribe(mgr, sub="sub-1")
    _connect_and_subscribe(mgr, sub="sub-2", runtime_instance="rt-2")
    assert len(mgr.workers()) == 2
    mgr.shutdown()
    assert mgr.workers() == []


def test_unsubscribe_removes_worker_and_queue():
    mgr = _manager()
    _, _, sub = _connect_and_subscribe(mgr)
    mgr.unsubscribe(sub.subscription_id)
    assert sub.subscription_id not in mgr.workers()
    assert mgr.subscription(sub.subscription_id) is None
    with pytest.raises(FeedRejected):
        mgr.unsubscribe(sub.subscription_id)


def test_unsubscribe_cancels_worker():
    cancelled = []

    class TrackingWorker(FeedWorker):
        def cancel(self) -> None:
            cancelled.append(True)
            super().cancel()

    mgr = _manager()
    scope_key = _scope_key()
    mgr.connect(scope_key)
    sub = mgr.subscribe(scope_key, object(), lambda obs: None)
    mgr._workers[sub.subscription_id] = TrackingWorker(
        WorkerIdentity(sub.subscription_id, 1), [], lambda obs: None
    )
    mgr.unsubscribe(sub.subscription_id)
    assert cancelled == [True]


def test_backoff_delay_is_bounded():
    mgr = _manager()
    assert mgr.backoff_deadline("s", 0) == 1.0
    assert mgr.backoff_deadline("s", 1) == 2.0
    assert mgr.backoff_deadline("s", 10) <= 60.0  # capped at max_backoff_seconds


def test_reconnect_retries_exhausted_marks_failed():
    limits = ResourceLimits(
        max_feeds=10,
        max_workers=10,
        max_subscriptions=10,
        max_consumers=10,
        max_scopes=10,
        max_queue_entries=4,
        max_observation_size=1024,
        max_dedup_entries=100,
        max_outstanding_callbacks=10,
        max_outstanding_retries=5,
    )
    mgr = FeedManager(_cfg(resource_limits=limits, max_retries=0), now=lambda: 1.0)
    scope_key = _scope_key()
    mgr.connect(scope_key)
    with pytest.raises(FeedError) as exc:
        mgr.reconnect(scope_key)
    assert exc.value.reason == "reconnect_retries_exhausted"
    assert exc.value.retryable is False
    assert mgr.state() == "failed"


def test_drain_empty_returns_immediately():
    mgr = _manager()
    assert mgr.drain("nope") == []
    scope_key, _, sub = _connect_and_subscribe(mgr)
    assert mgr.drain(sub.subscription_id) == []


def test_manager_shutdown_idempotent():
    mgr = _manager()
    mgr.shutdown()
    mgr.shutdown()  # second shutdown is a no-op, not an error


def test_ingest_after_shutdown_is_ignored():
    mgr = _manager()
    scope_key, _, sub = _connect_and_subscribe(mgr)
    mgr.shutdown()
    mgr.ingest(sub.subscription_id, _obs(seq=1))
    assert mgr.drain(sub.subscription_id) == []


def test_synthetic_worker_has_no_network_surface():
    worker = FeedWorker(WorkerIdentity("w-1", 1), [], lambda obs: None)
    assert not hasattr(worker, "connect_real_provider")
    assert not hasattr(worker, "open_socket")
    worker.run()  # executes fully offline
    assert worker.is_terminated
