"""Tests for BRAHMA readiness registry (B5).

Covers: immutable per-scope FeedHealth storage, read-time retrieval,
bounded scope capacity, derived aggregate health that cannot conceal
unhealthy scopes, and immutable read-only projections.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import pytest

from trishul.brahma.config import BRAHMACfg, FreshnessPolicy, ResourceLimits, SymbolMappingConfig
from trishul.brahma.errors import FeedError
from trishul.brahma.readiness import (
    ReadinessProjection,
    ReadinessRegistry,
    ScopeView,
)
from trishul.brahma.state import (
    AggregateHealth,
    FeedHealth,
    ScopeKey,
)


def _utc(year=2026, month=1, day=1, hour=0, minute=0, second=0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


def _make_scope_key(
    provider="synthetic",
    feed_id="feed-1",
    account=None,
    session=None,
    runtime="runtime-1",
    epoch=1,
    sub="sub-1",
    instrument="EURUSD",
    source="EURUSD",
    dtype="tick",
    tf=None,
    pb=None,
    cv=None,
) -> ScopeKey:
    return ScopeKey(
        provider=provider,
        feed_id=feed_id,
        account_id=account,
        session_id=session,
        runtime_instance=runtime,
        connection_epoch=epoch,
        subscription_id=sub,
        canonical_instrument=instrument,
        source_symbol=source,
        data_type=dtype,
        timeframe=tf,
        price_basis=pb,
        config_version=cv,
    )


def _health(
    scope_key: ScopeKey,
    *,
    state="healthy",
    freshness="fresh",
    sequence="continuous",
    clock="healthy",
    epoch=1,
    last_valid=None,
    fresh_until=None,
    received=None,
    gap=None,
    anomaly=False,
    reason=None,
) -> FeedHealth:
    return FeedHealth(
        scope_key=scope_key,
        state=state,
        freshness=freshness,
        sequence_status=sequence,
        clock_status=clock,
        connection_epoch=epoch,
        last_valid_at=last_valid,
        fresh_until=fresh_until,
        received_at=received or _utc(),
        gap_evidence=gap,
        clock_anomaly=anomaly,
        unsupported_reason=reason,
    )


def _registry(now=None, max_scopes=1024) -> ReadinessRegistry:
    if now is None:

        def now():
            return _utc()

    return ReadinessRegistry(now=now, max_scopes=max_scopes)


def test_record_health_stores_and_returns_feed_health() -> None:
    registry = _registry(now=lambda: _utc(2026, 1, 2, 12, 0, 0))
    key = _make_scope_key(epoch=3)
    received = _utc(2026, 1, 2, 12, 0, 0)
    health = registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(2026, 1, 2, 11, 59, 0),
        fresh_until=_utc(2026, 1, 2, 12, 0, 30),
        received_at=received,
    )
    assert isinstance(health, FeedHealth)
    assert health.scope_key is key
    assert health.state == "healthy"
    assert health.freshness == "fresh"
    assert health.sequence_status == "continuous"
    assert health.clock_status == "healthy"
    assert health.connection_epoch == 3
    assert health.last_valid_at == _utc(2026, 1, 2, 11, 59, 0)
    assert health.received_at == received
    assert registry.health(key.scope_id) is health


def test_health_returns_none_for_unobserved_scope() -> None:
    registry = _registry()
    assert registry.health("does-not-exist") is None


def test_record_health_replaces_existing_scope_without_capacity_error() -> None:
    registry = _registry(max_scopes=1)
    key = _make_scope_key()
    registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    second = registry.record_health(
        scope_key=key,
        state="degraded",
        freshness="stale",
        sequence_status="gap",
        clock_status="skewed",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    assert second.state == "degraded"
    assert registry.health(key.scope_id).state == "degraded"
    assert len(registry) == 1


def test_scope_capacity_exceeded_for_new_scope_beyond_limit() -> None:
    registry = _registry(max_scopes=1)
    key_a = _make_scope_key(sub="sub-a", instrument="EURUSD")
    key_b = _make_scope_key(sub="sub-b", instrument="GBPUSD")
    registry.record_health(
        scope_key=key_a,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    with pytest.raises(FeedError) as excinfo:
        registry.record_health(
            scope_key=key_b,
            state="healthy",
            freshness="fresh",
            sequence_status="continuous",
            clock_status="healthy",
            last_valid_at=_utc(),
            fresh_until=_utc() + timedelta(seconds=30),
            received_at=_utc(),
        )
    assert excinfo.value.reason == "scope_capacity_exceeded"
    assert excinfo.value.scope == key_b.scope_id
    # Existing scope still updatable after capacity reached.
    registry.record_health(
        scope_key=key_a,
        state="degraded",
        freshness="stale",
        sequence_status="gap",
        clock_status="skewed",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    assert registry.health(key_a.scope_id).state == "degraded"


def test_scope_ids_sorted_tuple() -> None:
    registry = _registry()
    keys = []
    for sub in ("sub-b", "sub-a", "sub-c"):
        key = _make_scope_key(sub=sub)
        registry.record_health(
            scope_key=key,
            state="healthy",
            freshness="fresh",
            sequence_status="continuous",
            clock_status="healthy",
            last_valid_at=_utc(),
            fresh_until=_utc() + timedelta(seconds=30),
            received_at=_utc(),
        )
        keys.append(key.scope_id)
    assert registry.scope_ids() == tuple(sorted(keys))


def test_scope_isolation_different_scope_keys_independent() -> None:
    registry = _registry()
    key_a = _make_scope_key(feed_id="feed-a", sub="sub-a", instrument="EURUSD")
    key_b = _make_scope_key(feed_id="feed-b", sub="sub-b", instrument="GBPUSD")
    registry.record_health(
        scope_key=key_a,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    registry.record_health(
        scope_key=key_b,
        state="failed",
        freshness="stale",
        sequence_status="gap",
        clock_status="backward",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    assert registry.health(key_a.scope_id).state == "healthy"
    assert registry.health(key_b.scope_id).state == "failed"


def test_aggregate_failed_scope_makes_overall_failed() -> None:
    registry = _registry()
    key_a = _make_scope_key(sub="sub-a")
    key_b = _make_scope_key(sub="sub-b")
    registry.record_health(
        scope_key=key_a,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    registry.record_health(
        scope_key=key_b,
        state="failed",
        freshness="stale",
        sequence_status="gap",
        clock_status="backward",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    aggregate = registry.aggregate()
    assert isinstance(aggregate, AggregateHealth)
    assert aggregate.overall == "failed"
    assert aggregate.scope_count == 2
    assert aggregate.healthy_count == 1
    assert aggregate.failed_count == 1
    assert key_b.scope_id in aggregate.unhealthy_scopes
    assert key_a.scope_id not in aggregate.unhealthy_scopes


def test_aggregate_degraded_without_failed() -> None:
    registry = _registry()
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="degraded",
        freshness="stale",
        sequence_status="continuous",
        clock_status="skewed",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    aggregate = registry.aggregate()
    assert aggregate.overall == "degraded"
    assert aggregate.is_fully_healthy is False


def test_aggregate_all_healthy() -> None:
    registry = _registry()
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    aggregate = registry.aggregate()
    assert aggregate.overall == "healthy"
    assert aggregate.unhealthy_scopes == ()
    assert aggregate.is_fully_healthy is True


def test_aggregate_unknown_without_degraded_or_failed() -> None:
    registry = _registry()
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="unknown",
        freshness="unknown",
        sequence_status="unknown",
        clock_status="untrusted",
        last_valid_at=None,
        fresh_until=None,
        received_at=_utc(),
    )
    aggregate = registry.aggregate()
    assert aggregate.overall == "unknown"
    assert key.scope_id in aggregate.unhealthy_scopes


def test_empty_registry_aggregate() -> None:
    aggregate = _registry().aggregate()
    assert aggregate.overall == "unknown"
    assert not aggregate.is_fully_healthy
    assert aggregate.scope_count == 0
    assert aggregate.unhealthy_scopes == ()


def test_projection_contains_scope_views_and_aggregate() -> None:
    registry = _registry()
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    stamp = _utc() + timedelta(seconds=1)
    projection = registry.projection(generated_at=stamp)
    assert isinstance(projection, ReadinessProjection)
    assert projection.generated_at == stamp
    assert projection.aggregate.is_fully_healthy is True
    views = projection.scopes
    assert len(views) == 1
    view = views[0]
    assert isinstance(view, ScopeView)
    assert view.scope_id == key.scope_id
    assert view.state == "healthy"
    assert view.freshness == "fresh"
    assert view.sequence_status == "continuous"
    assert view.clock_status == "healthy"
    assert view.connection_epoch == 1
    assert view.gap_evidence is None
    assert view.is_healthy is True


def test_projection_is_point_in_time_snapshot() -> None:
    registry = _registry()
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    first = registry.projection(generated_at=_utc(2026, 1, 1))
    registry.record_health(
        scope_key=key,
        state="failed",
        freshness="stale",
        sequence_status="gap",
        clock_status="backward",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    second = registry.projection(generated_at=_utc(2026, 1, 2))
    assert first.aggregate.overall == "healthy"
    assert second.aggregate.overall == "failed"
    assert first.generated_at != second.generated_at


def test_projection_scope_views_are_immutable() -> None:
    registry = _registry()
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    view = registry.projection().scopes[0]
    with pytest.raises(FrozenInstanceError):
        view.state = "failed"  # type: ignore[assignment]


def test_len_matches_scope_count() -> None:
    registry = _registry()
    assert len(registry) == 0
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    assert len(registry) == 1


def test_supports_state_not_concealed_in_aggregate() -> None:
    """Unsupported scopes are reported separately, never hidden (B-D03/B-D04)."""
    registry = _registry()
    key = _make_scope_key(sub="sub-a")
    registry.record_health(
        scope_key=key,
        state="unsupported",
        freshness="unknown",
        sequence_status="unsupported",
        clock_status="healthy",
        last_valid_at=None,
        fresh_until=None,
        received_at=_utc(),
        unsupported_reason="provider has no source sequence",
    )
    aggregate = registry.aggregate()
    assert aggregate.unsupported_count == 1
    assert aggregate.healthy_count == 0
    assert key.scope_id in aggregate.unhealthy_scopes
    assert not aggregate.is_fully_healthy


def test_cfg_and_state_types_compose() -> None:
    """BRAHMACfg resource limits feed the registry's max_scopes (B-D06)."""
    cfg = BRAHMACfg(
        provider="synthetic",
        feed_id="feed-1",
        environment="offline",
        connection_target="config-ref",
        credential_ref="cred-ref",
        subscriptions=(
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EURUSD",
                config_version="cv-1",
            ),
        ),
        freshness_policies=(
            FreshnessPolicy(
                scope_id="synthetic|feed-1||runtime-1|1|sub-1|EURUSD|EURUSD|tick||",
                fresh_seconds=5,
                stale_seconds=30,
            ),
        ),
        resource_limits=ResourceLimits(
            max_feeds=4,
            max_workers=4,
            max_subscriptions=8,
            max_consumers=8,
            max_scopes=2,
            max_queue_entries=64,
            max_observation_size=4096,
            max_dedup_entries=256,
            max_outstanding_callbacks=16,
            max_outstanding_retries=4,
        ),
        max_retries=3,
        max_backoff_seconds=30,
        backoff_base_seconds=1,
        gap_handling="degrade",
        overflow_policy="drop_oldest",
        notification_enabled=True,
        config_version="cv-1",
    )
    registry = ReadinessRegistry(now=lambda: _utc(), max_scopes=cfg.resource_limits.max_scopes)
    key_a = _make_scope_key(sub="sub-a")
    key_b = _make_scope_key(sub="sub-b")
    registry.record_health(
        scope_key=key_a,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    registry.record_health(
        scope_key=key_b,
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        last_valid_at=_utc(),
        fresh_until=_utc() + timedelta(seconds=30),
        received_at=_utc(),
    )
    assert len(registry) == 2
    with pytest.raises(FeedError):
        registry.record_health(
            scope_key=_make_scope_key(sub="sub-c"),
            state="healthy",
            freshness="fresh",
            sequence_status="continuous",
            clock_status="healthy",
            last_valid_at=_utc(),
            fresh_until=_utc() + timedelta(seconds=30),
            received_at=_utc(),
        )
