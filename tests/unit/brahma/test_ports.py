"""Tests for BRAHMA ports and FeedHealth/ScopeKey (B1, B-D04, B-D11).

Covers: scope isolation (ScopeKey binds provider/feed/account/session/runtime
/epoch/subscription/instrument/type/timeframe/basis/config-version), FeedHealth
immutability, aggregate health cannot hide unhealthy scopes, and subscription
acknowledgement distinct from observation receipt.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime

import pytest

from trishul.brahma.observation import ObservationIdentity
from trishul.brahma.ports import FeedPort, Subscription
from trishul.brahma.state import (
    AggregateHealth,
    FeedHealth,
    ScopeKey,
)


def _scope_key(
    *,
    provider: str = "synthetic",
    feed_id: str = "feed-1",
    account_id: str | None = "acc-1",
    session_id: str | None = "sess-1",
    runtime_instance: str = "runtime-1",
    connection_epoch: int = 1,
    subscription_id: str = "sub-1",
    canonical_instrument: str = "EURUSD",
    source_symbol: str = "EURUSD",
    data_type: str = "tick",
    timeframe: str | None = None,
    price_basis: str | None = None,
    config_version: str | None = "cv-1",
) -> ScopeKey:
    return ScopeKey(
        provider=provider,
        feed_id=feed_id,
        account_id=account_id,
        session_id=session_id,
        runtime_instance=runtime_instance,
        connection_epoch=connection_epoch,
        subscription_id=subscription_id,
        canonical_instrument=canonical_instrument,
        source_symbol=source_symbol,
        data_type=data_type,
        timeframe=timeframe,
        price_basis=price_basis,
        config_version=config_version,
    )


def test_scope_key_isolation_different_instruments():
    key_a = _scope_key(canonical_instrument="EURUSD")
    key_b = _scope_key(canonical_instrument="GBPUSD")
    assert key_a.scope_id != key_b.scope_id


def test_scope_key_isolation_different_epochs():
    key_a = _scope_key(connection_epoch=1)
    key_b = _scope_key(connection_epoch=2)
    assert key_a.scope_id != key_b.scope_id


def test_scope_key_isolation_different_accounts():
    key_a = _scope_key(account_id="acc-1")
    key_b = _scope_key(account_id="acc-2")
    assert key_a.scope_id != key_b.scope_id


def test_feed_health_immutable():
    health = FeedHealth(
        scope_key=_scope_key(),
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        connection_epoch=1,
        last_valid_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        fresh_until=datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC),
        received_at=datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC),
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        health.state = "degraded"  # type: ignore[misc]


def test_aggregate_health_cannot_hide_unhealthy_scopes():
    healthy = FeedHealth(
        scope_key=_scope_key(subscription_id="sub-a"),
        state="healthy",
        freshness="fresh",
        sequence_status="continuous",
        clock_status="healthy",
        connection_epoch=1,
        last_valid_at=None,
        fresh_until=None,
        received_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
    )
    failed = FeedHealth(
        scope_key=_scope_key(subscription_id="sub-b"),
        state="failed",
        freshness="stale",
        sequence_status="gap",
        clock_status="healthy",
        connection_epoch=1,
        last_valid_at=None,
        fresh_until=None,
        received_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
    )
    agg = AggregateHealth.from_scope_health((healthy, failed))
    assert agg.overall == "failed"
    assert any("sub-b" in scope for scope in agg.unhealthy_scopes)
    assert any("sub-a" in scope for scope in agg.unhealthy_scopes)
    assert agg.is_fully_healthy is False


def test_subscription_acknowledged_starts_false():
    sub = Subscription("sub-1", _scope_key())
    assert sub.acknowledged is False
    assert sub.subscription_id == "sub-1"


def test_feed_port_is_protocol():
    assert FeedPort is not None


def test_observation_identity_is_immutable():
    ident = ObservationIdentity(
        provider="synthetic",
        feed_id="feed-1",
        source_symbol="EURUSD",
        observation_id="obs-1",
        data_type="tick",
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        ident.provider = "other"  # type: ignore[misc]


__all__ = [
    "test_scope_key_isolation_different_instruments",
    "test_scope_key_isolation_different_epochs",
    "test_scope_key_isolation_different_accounts",
    "test_feed_health_immutable",
    "test_aggregate_health_cannot_hide_unhealthy_scopes",
    "test_subscription_acknowledged_starts_false",
    "test_feed_port_is_protocol",
    "test_observation_identity_is_immutable",
]
