"""Independent behavioral probes; only synthetic clocks and observations."""

from dataclasses import replace
from datetime import timedelta
from threading import Event, Thread

import pytest

from trishul.brahma.config import FreshnessPolicy
from trishul.brahma.dedup import DedupTable
from trishul.brahma.errors import FeedError, FeedRejected
from trishul.brahma.feed import FeedManager, FeedWorker, WorkerIdentity
from trishul.brahma.freshness import FreshnessTracker
from trishul.brahma.ingest import DataFactoryConverter, ObservationValidator, SymbolResolver
from trishul.brahma.notifications import NotificationPublisher
from trishul.brahma.readiness import ReadinessRegistry
from trishul.brahma.sequence import SequenceGapDetector
from trishul.brahma.state import AggregateHealth

from .test_feed import _cfg, _manager, _utc
from .test_feed import _obs as _raw_obs
from .test_feed import _scope_key as _raw_scope_key
from .test_notifications import _event
from .test_sequence import _available


def _obs(**kwargs):
    return replace(_raw_obs(**kwargs), config_version="v1")


def _scope_key(**kwargs):
    return replace(_raw_scope_key(**kwargs), config_version="v1")


def test_real_retry_exhaustion_without_mutating_internals():
    manager = _manager(max_retries=1)
    key = _scope_key()
    manager.connect(key)
    manager.reconnect(key)
    with pytest.raises(FeedError, match="reconnect_retries_exhausted"):
        manager.reconnect(key)


def test_join_timeout_retains_live_worker_ownership():
    entered, release = Event(), Event()

    def blocked(_):
        entered.set()
        assert release.wait(5)

    worker = FeedWorker(WorkerIdentity("fixture", 1), [_obs()], blocked)
    worker.start()
    try:
        assert entered.wait(2)
        assert not worker.join(0)
        assert not worker.join(0)
        with pytest.raises(FeedError):
            worker.start()
    finally:
        release.set()
        assert worker.join(2)


def test_synchronous_worker_run_cannot_bypass_join_ownership():
    entered, release = Event(), Event()

    def blocked(_):
        entered.set()
        assert release.wait(5)

    worker = FeedWorker(WorkerIdentity("fixture", 1), [_obs()], blocked)
    thread = Thread(target=worker.run)
    thread.start()
    try:
        assert entered.wait(2)
        assert not worker.join(0)
        with pytest.raises(FeedError):
            worker.run()
    finally:
        release.set()
        thread.join(2)
    assert worker.join(0)


def test_duplicate_subscription_cannot_replace_owned_worker():
    manager = _manager()
    key = _scope_key()
    manager.connect(key)
    manager.subscribe(key, object(), lambda _: None)
    with pytest.raises(FeedRejected):
        manager.subscribe(key, object(), lambda _: None)
    manager.shutdown()


def test_stale_ack_handle_cannot_ack_replacement():
    manager = _manager()
    key = _scope_key()
    manager.connect(key)
    old = manager.subscribe(key, object(), lambda _: None)
    manager.reconnect(key)
    new = manager.subscribe(replace(key, connection_epoch=2), object(), lambda _: None)
    with pytest.raises(FeedRejected):
        manager.acknowledge(old)
    assert not new.acknowledged
    manager.shutdown()


def test_drop_oldest_is_visible_through_manager():
    manager = _manager()
    key = _scope_key()
    manager.connect(key)
    manager.subscribe(key, object(), lambda _: None)
    for i in range(9):
        manager.ingest(key.subscription_id, _obs(seq=i))
    assert manager.overflow_count(key.scope_id) == 1
    manager.shutdown()


def test_cross_instrument_delivery_rejected():
    manager = _manager()
    key = _scope_key()
    manager.connect(key)
    manager.subscribe(key, object(), lambda _: None)
    with pytest.raises(FeedRejected):
        manager.ingest(key.subscription_id, _obs(instrument="GBPUSD"))
    assert manager.drain(key.subscription_id) == []
    manager.shutdown()


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_retries", -1),
        ("environment", "invalid"),
        ("gap_handling", "ignore"),
        ("overflow_policy", "silent"),
    ],
)
def test_invalid_config_rejected_at_construction(field, value):
    with pytest.raises(ValueError):
        _cfg(**{field: value})


def test_invalid_resource_and_policy_bounds_rejected():
    with pytest.raises(ValueError):
        replace(_cfg().resource_limits, max_queue_entries=0)
    with pytest.raises(ValueError):
        FreshnessPolicy("fixture", 10, 1)


def test_scope_mapping_and_optional_fields_cannot_collide():
    key = _scope_key()
    assert key.scope_id != replace(key, source_symbol="EURUSD.raw").scope_id
    assert key.scope_id != replace(key, config_version="v2").scope_id
    assert replace(key, timeframe="bid").scope_id != replace(key, price_basis="bid").scope_id


def test_empty_aggregate_is_not_healthy():
    assert not AggregateHealth.from_scope_health(()).is_fully_healthy


def test_silent_registry_expires_all_read_paths():
    clock = [_utc()]
    key = _scope_key()
    registry = ReadinessRegistry(now=lambda: clock[0])
    registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=clock[0],
        fresh_until=clock[0] + timedelta(seconds=1),
        received_at=clock[0],
    )
    assert registry.health(key.scope_id).is_healthy
    clock[0] += timedelta(seconds=1)
    assert not registry.health(key.scope_id).is_healthy
    assert not registry.aggregate().is_fully_healthy
    assert not registry.projection().is_fully_healthy
    clock[0] -= timedelta(seconds=1)
    assert not registry.health(key.scope_id).is_healthy


def test_freshness_rollback_never_revives_expired_evidence():
    clock = [_utc()]
    tracker = FreshnessTracker({"s": FreshnessPolicy("s", 1, 2)}, now=lambda: clock[0])
    tracker.record_observation("s", clock[0])
    clock[0] += timedelta(seconds=2)
    assert tracker.classify("s") == "stale"
    clock[0] -= timedelta(seconds=2)
    assert tracker.classify("s") != "fresh"


@pytest.mark.parametrize(
    "change",
    [
        {"received_at": _utc() + timedelta(seconds=1)},
        {"bid": None, "ask": None},
        {"source_sequence": True},
        {"bid_size": -1},
        {"source": "other"},
    ],
)
def test_invalid_observation_boundary_rejects(change):
    with pytest.raises(FeedRejected):
        ObservationValidator(now=_utc).validate(replace(_obs(), **change))


def test_mapping_result_must_match_observation_instrument():
    converter = DataFactoryConverter(SymbolResolver(_cfg().subscriptions))
    with pytest.raises(FeedRejected):
        converter.convert(replace(_obs(), instrument="GBPUSD"))


def test_missing_sequence_cannot_leave_previous_continuity_healthy():
    detector = SequenceGapDetector(_available(), now=_utc)
    detector.observe("s", 1)
    assert detector.observe("s", None) == "unknown"
    assert detector.status("s") != "continuous"


@pytest.mark.parametrize("operation", ["unsubscribe", "shutdown", "reconnect"])
def test_failed_termination_stays_owned_on_repeated_attempts(monkeypatch, operation):
    manager = _manager()
    key = _scope_key()
    manager.connect(key)
    manager.subscribe(key, object(), lambda _: None)
    monkeypatch.setattr(FeedWorker, "join", lambda *a, **kw: False)
    for _ in range(2):
        with pytest.raises(FeedError):
            if operation == "unsubscribe":
                manager.unsubscribe(key.subscription_id)
            elif operation == "reconnect":
                manager.reconnect(key)
            else:
                manager.shutdown()
        assert manager.workers() == [key.subscription_id]
    monkeypatch.undo()
    manager.shutdown()


def test_small_notification_dedup_capacity_is_a_hard_bound():
    publisher = NotificationPublisher(now=_utc, max_dedup_entries=1)
    publisher.start()
    try:
        for i in range(4):
            publisher.publish(_event(dedup_key=f"fixture-{i}"))
            assert len(publisher._dedup) <= 1
    finally:
        publisher.shutdown(2)


def test_notification_shutdown_retry_cannot_claim_stopped(monkeypatch):
    publisher = NotificationPublisher(now=_utc)

    class Blocked:
        def join(self, timeout):
            pass

        def is_alive(self):
            return True

    monkeypatch.setattr(publisher, "_thread", Blocked())
    for _ in range(2):
        with pytest.raises(FeedError, match="shutdown_blocked"):
            publisher.shutdown(0)


def test_notification_identity_cannot_collide_across_restarts():
    first = NotificationPublisher(now=_utc)
    second = NotificationPublisher(now=_utc)
    assert (
        first._to_notification_event(_event()).source_event_id
        != second._to_notification_event(_event()).source_event_id
    )


def test_dedup_replay_uses_source_content_not_receipt_counter():
    table = DedupTable(max_entries=1, ttl_seconds=30)
    obs = _obs()
    table.record(obs, _utc())
    replay = replace(obs, local_sequence=99, received_at=_utc() + timedelta(seconds=1))
    assert table.check(replay, _utc()) == "duplicate"
    table.record(replay, _utc())
    assert len(table) == 1


def test_sequence_history_and_scope_capacity_are_bounded():
    detector = SequenceGapDetector(_available(), now=_utc, max_scopes=1, max_recovery_events=1)
    detector.observe("a", 1)
    for i in range(3):
        detector.observe("a", 3 + i * 2)
        detector.resynchronize("a", 3 + i * 2, recovered_sequences=(2 + i * 2, 3 + i * 2))
    assert len(detector.recovery_events("a")) == 1
    with pytest.raises(FeedError, match="scope_capacity_exceeded"):
        detector.observe("b", 1)
    history = detector.recovery_events("a")
    history[0]["resolved_gap"].clear()
    assert detector.recovery_events("a")[0]["resolved_gap"]


@pytest.mark.parametrize(
    "cap_change",
    [
        {"sequence_ordering": "unordered"},
        {"sequence_continuity": "non_contiguous"},
        {"sequence_scope": "unknown"},
    ],
)
def test_sequence_availability_alone_never_proves_continuity(cap_change):
    detector = SequenceGapDetector(replace(_available(), **cap_change), now=_utc)
    assert detector.observe("a", 1) != "continuous"


def test_gap_cannot_be_cleared_with_an_unverified_integer_baseline():
    detector = SequenceGapDetector(_available(), now=_utc)
    detector.observe("a", 1)
    detector.observe("a", 5)
    for baseline, evidence in [(100, ()), (2, (2,)), (5, (2, 4, 5))]:
        with pytest.raises(FeedError):
            detector.resynchronize("a", baseline, recovered_sequences=evidence)
        assert detector.status("a") == "gap"


def test_manager_offline_readiness_requires_ack_and_expires():
    clock = [_utc()]
    key = _scope_key()
    cfg = _cfg(freshness_policies=(FreshnessPolicy(key.scope_id, 1, 2),))
    manager = FeedManager(cfg, now=lambda: 0.0, wall_now=lambda: clock[0])
    manager.connect(key)
    subscription = manager.subscribe(key, _available(), lambda _: None)
    assert not manager.status(key).is_healthy
    manager.ingest(subscription.subscription_id, _obs())
    assert not manager.status(key).is_healthy
    manager.acknowledge(subscription)
    assert manager.status(key).is_healthy
    clock[0] += timedelta(seconds=1)
    assert not manager.status(key).is_healthy
    clock[0] -= timedelta(seconds=1)
    assert not manager.status(key).is_healthy
    manager.shutdown()


def test_reconnect_gap_and_overflow_cannot_recover_from_new_ack():
    clock = [_utc()]
    key = _scope_key()
    next_key = replace(key, connection_epoch=2)
    cfg = _cfg(
        freshness_policies=(
            FreshnessPolicy(key.scope_id, 10, 20),
            FreshnessPolicy(next_key.scope_id, 10, 20),
        )
    )
    manager = FeedManager(cfg, now=lambda: 0.0, wall_now=lambda: clock[0])
    manager.connect(key)
    old = manager.subscribe(key, _available(), lambda _: None)
    manager.acknowledge(old)
    manager.ingest(old.subscription_id, _obs(seq=1))
    manager.ingest(old.subscription_id, _obs(seq=3))
    assert not manager.status(key).is_healthy
    assert manager.reconnect(key) == 2
    new = manager.subscribe(next_key, _available(), lambda _: None)
    manager.acknowledge(new)
    manager._deliver(1, new.subscription_id, _obs(seq=4))
    assert manager.drain(new.subscription_id) == []
    manager.ingest(new.subscription_id, _obs(seq=4))
    assert manager.status(next_key).sequence_status == "gap"
    assert not manager.status(next_key).is_healthy
    manager.shutdown()
