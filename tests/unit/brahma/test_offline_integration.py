"""B7/B8 independently achievable synthetic checks, with all egress denied."""

import socket
from dataclasses import replace
from datetime import timedelta

import pytest

from trishul.brahma.config import FreshnessPolicy
from trishul.brahma.errors import FeedError
from trishul.brahma.feed import FeedManager
from trishul.brahma.ingest import DataFactoryConverter, SymbolResolver
from trishul.brahma.integration import feed_health_module_view, rules_evidence_read_side
from trishul.brahma.notifications import NotificationPublisher
from trishul.dashboard.models import ModuleView
from trishul.notification_system.services import (
    NotificationIntakeService,
    NotificationPersistenceService,
    NotificationRoutingService,
)
from trishul.ports.clock import Clock

from .test_feed import _cfg, _utc
from .test_feed import _obs as _raw_obs
from .test_feed import _scope_key as _raw_scope_key
from .test_notifications import _event
from .test_sequence import _available


def _obs(**kwargs):
    return replace(_raw_obs(**kwargs), config_version="v1")


def _scope_key(**kwargs):
    return replace(_raw_scope_key(**kwargs), config_version="v1")


@pytest.fixture(autouse=True)
async def deny_provider_connectivity(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("provider connectivity is forbidden in offline qualification")

    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)


def test_synthetic_ingestion_to_existing_dashboard_and_data_factory():
    clock = [_utc()]
    key = _scope_key()
    delivered = []
    cfg = _cfg(freshness_policies=(FreshnessPolicy(key.scope_id, 1, 2),))
    manager = FeedManager(cfg, now=lambda: 0.0, wall_now=lambda: clock[0])
    manager.connect(key)
    sub = manager.subscribe(key, _available(), delivered.append)
    manager.acknowledge(sub)
    manager.ingest(sub.subscription_id, _obs())
    observations = manager.drain(sub.subscription_id)
    assert delivered == observations
    tick = DataFactoryConverter(SymbolResolver(cfg.subscriptions)).convert(observations[0])
    assert tick.bid == observations[0].bid
    health = manager.status(key)
    view = ModuleView.model_validate(feed_health_module_view(health, as_of=clock[0]))
    assert view.health == "healthy"
    assert rules_evidence_read_side(health, as_of=clock[0])["freshness"] == "fresh"
    clock[0] += timedelta(seconds=1)
    expired = manager.status(key)
    assert (
        ModuleView.model_validate(feed_health_module_view(expired, as_of=clock[0])).health
        != "healthy"
    )
    assert rules_evidence_read_side(expired, as_of=clock[0])["freshness"] == "stale"
    manager.shutdown()
    assert manager.workers() == []


class FixtureClock(Clock):
    def now_utc(self):
        return _utc()

    def monotonic_ns(self):
        return 0


async def test_brahma_notification_reaches_existing_intake_and_outbox_only():
    clock = FixtureClock()
    persistence = NotificationPersistenceService(clock)
    intake = NotificationIntakeService(persistence, NotificationRoutingService(), clock)
    publisher = NotificationPublisher(now=_utc, intake_port=intake)
    assert await publisher._deliver_one(_event())
    assert await persistence.get_queue_depth() == 1
    # No dispatch service or delivery provider is constructed or activated.


@pytest.mark.parametrize("outcome", ["rejected", "error", "unexpected"])
async def test_intake_rejection_is_not_counted_as_delivery(outcome):
    class RefusingIntake:
        async def intake_event(self, *args, **kwargs):
            return outcome

    publisher = NotificationPublisher(now=_utc, intake_port=RefusingIntake())
    with pytest.raises(FeedError, match="intake_not_accepted"):
        await publisher._deliver_one(_event())


def test_oversize_and_wrong_mapping_cannot_refresh_current_evidence():
    clock = _utc()
    key = _scope_key()
    cfg = _cfg(freshness_policies=(FreshnessPolicy(key.scope_id, 1, 2),))
    manager = FeedManager(cfg, now=lambda: 0.0, wall_now=lambda: clock)
    manager.connect(key)
    sub = manager.subscribe(key, _available(), lambda _: None)
    manager.acknowledge(sub)
    manager.ingest(sub.subscription_id, _obs())
    assert manager.status(key).is_healthy
    oversized = replace(_obs(), identity=replace(_obs().identity, observation_id="x" * 2048))
    with pytest.raises(FeedError):
        manager.ingest(sub.subscription_id, oversized)
    assert not manager.status(key).is_healthy
    manager.shutdown()


def test_feed_wide_sequences_share_continuity_across_instruments():
    first = _scope_key(sub="a")
    second = _scope_key(sub="b", instrument="GBPUSD")
    cfg = _cfg(
        freshness_policies=(
            FreshnessPolicy(first.scope_id, 1, 2),
            FreshnessPolicy(second.scope_id, 1, 2),
        )
    )
    cfg = replace(
        cfg,
        subscriptions=(
            *cfg.subscriptions,
            replace(cfg.subscriptions[0], source_symbol="GBPUSD", canonical_instrument="GBPUSD"),
        ),
    )
    manager = FeedManager(cfg, now=lambda: 0.0, wall_now=_utc)
    caps = replace(_available(), sequence_scope="feed")
    for key in (first, second):
        manager.connect(key)
        manager.acknowledge(manager.subscribe(key, caps, lambda _: None))
    manager.ingest("a", _obs(seq=1))
    manager.ingest("b", _obs(seq=2, instrument="GBPUSD"))
    manager.ingest("a", _obs(seq=3))
    assert manager.status(first).is_healthy
    assert manager.status(second).is_healthy
    manager.ingest("b", _obs(seq=5, instrument="GBPUSD"))
    assert manager.status(first).sequence_status == "gap"
    assert manager.status(second).sequence_status == "gap"
    manager.shutdown()


def test_feed_wide_sequence_identity_conflicts_are_rejected():
    first = _scope_key(sub="a")
    second = _scope_key(sub="b", instrument="GBPUSD")
    manager = FeedManager(_cfg(), now=lambda: 0.0, wall_now=_utc)
    caps = replace(_available(), sequence_scope="feed")
    for key in (first, second):
        manager.connect(key)
        manager.subscribe(key, caps, lambda _: None)
    manager.ingest("a", _obs(seq=1))
    with pytest.raises(FeedError, match="conflicting_observation"):
        manager.ingest("b", _obs(seq=1, instrument="GBPUSD"))
    assert manager.drain("b") == []
    manager.shutdown()


@pytest.mark.parametrize(
    "change", [{"config_version": None}, {"config_version": "old"}, {"source_symbol": "EURUSD.raw"}]
)
def test_unconfigured_or_stale_mapping_never_establishes_readiness(change):
    key = replace(_scope_key(), **change)
    cfg = _cfg(freshness_policies=(FreshnessPolicy(key.scope_id, 10, 20),))
    manager = FeedManager(cfg, now=lambda: 0.0, wall_now=_utc)
    manager.connect(key)
    sub = manager.subscribe(key, _available(), lambda _: None)
    manager.acknowledge(sub)
    obs = replace(
        _obs(),
        config_version=key.config_version,
        identity=replace(_obs().identity, source_symbol=key.source_symbol),
    )
    manager.ingest(sub.subscription_id, obs)
    assert not manager.status(key).is_healthy
    manager.shutdown()
