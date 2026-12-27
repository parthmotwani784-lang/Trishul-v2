"""Rejected requests must not allocate retained feed-manager state."""

from dataclasses import replace

import pytest

from trishul.brahma.errors import FeedError
from trishul.brahma.feed import FeedManager

from .test_feed import _cfg, _scope_key, _utc
from .test_sequence import _available


def manager(**overrides):
    cfg = _cfg(**overrides)
    cfg = replace(cfg, resource_limits=replace(cfg.resource_limits, max_scopes=2, max_feeds=1))
    return FeedManager(cfg, now=lambda: 0.0, wall_now=_utc)


def retained(mgr):
    """Inspect every retained container, including the separate resource tracker."""
    return {
        name: dict(value) if isinstance(value, dict) else set(value)
        for owner, prefix in ((mgr, "manager"), (mgr._tracker, "tracker"))
        for name, value in vars(owner).items()
        if isinstance(value, (dict, set))
        for name in (prefix + name,)
    }


@pytest.mark.parametrize("retries", [0, 1, 3])
@pytest.mark.parametrize("capacity", ["scope", "feed"])
def test_reconnect_capacity_refusal_does_not_retain_request_keys(retries, capacity):
    mgr = manager(max_retries=retries)
    first = _scope_key(sub="admitted-a")
    mgr.connect(first)
    if capacity == "scope":
        mgr.connect(_scope_key(sub="admitted-b"))
    before = retained(mgr)
    snapshots = []
    for i in range(12):
        rejected = _scope_key(
            sub=f"rejected-{i}", feed_id="other-feed" if capacity == "feed" else "feed-1"
        )
        with pytest.raises(FeedError):
            mgr.reconnect(rejected)
        snapshots.append(retained(mgr))
    assert all(snapshot == before for snapshot in snapshots), {
        "before_retry_entries": len(before["manager_reconnect_attempts"]),
        "after_retry_entries": len(mgr._reconnect_attempts),
        "scope_capacity": mgr._limits.max_scopes,
    }
    # Refused requests cannot consume or corrupt the admitted scope's ownership.
    sub = mgr.subscribe(first, _available(), lambda _: None)
    mgr.acknowledge(sub)
    assert mgr.subscription(sub.subscription_id) is sub
    mgr.shutdown()


@pytest.mark.parametrize("operation", ["connect", "subscribe", "reconnect"])
def test_shutdown_rejections_do_not_allocate_retained_state(operation):
    mgr = manager()
    mgr.shutdown()
    before = retained(mgr)
    for i in range(12):
        key = _scope_key(sub=f"refused-{i}")
        with pytest.raises(FeedError):
            if operation == "subscribe":
                mgr.subscribe(key, _available(), lambda _: None)
            else:
                getattr(mgr, operation)(key)
        assert retained(mgr) == before


def test_connect_feed_rejection_rolls_back_scope_capacity():
    mgr = manager()
    mgr.connect(_scope_key(sub="a"))
    before = retained(mgr)
    for i in range(12):
        with pytest.raises(FeedError):
            mgr.connect(_scope_key(feed_id="other", sub=f"refused-{i}"))
        assert retained(mgr) == before
    assert mgr.connect(_scope_key(sub="b")) == 1
    mgr.shutdown()


def test_invalid_subscription_capabilities_do_not_reserve_resources():
    mgr = manager()
    key = _scope_key()
    mgr.connect(key)
    before = retained(mgr)
    for i in range(12):
        with pytest.raises(FeedError):
            mgr.subscribe(key, replace(_available(), feed_id=f"wrong-{i}"), lambda _: None)
        assert retained(mgr) == before
    mgr.subscribe(key, _available(), lambda _: None)
    mgr.shutdown()


@pytest.mark.parametrize("bound", ["max_workers", "max_subscriptions", "max_consumers"])
def test_subscription_capacity_refusals_leave_admitted_resources_unchanged(bound):
    cfg = _cfg()
    cfg = replace(cfg, resource_limits=replace(cfg.resource_limits, **{bound: 1}))
    mgr = FeedManager(cfg, now=lambda: 0.0, wall_now=_utc)
    first, second = _scope_key(sub="a"), _scope_key(sub="b")
    mgr.connect(first)
    mgr.connect(second)
    mgr.subscribe(first, _available(), lambda _: None)
    before = retained(mgr)
    for _ in range(12):
        with pytest.raises(FeedError):
            mgr.subscribe(second, _available(), lambda _: None)
        assert retained(mgr) == before
    mgr.unsubscribe(first.subscription_id)
    mgr.subscribe(second, _available(), lambda _: None)
    mgr.shutdown()


def test_exhausted_retry_counter_saturates_and_cannot_be_reset_by_connect():
    mgr = manager(max_retries=1)
    key = _scope_key()
    mgr.connect(key)
    assert mgr.reconnect(key) == 2
    for _ in range(12):
        with pytest.raises(FeedError, match="reconnect_retries_exhausted"):
            mgr.reconnect(key)
        assert mgr._reconnect_attempts == {key.connection_id: 2}
    mgr.connect(key)
    with pytest.raises(FeedError, match="reconnect_retries_exhausted"):
        mgr.reconnect(key)
    mgr.shutdown()
