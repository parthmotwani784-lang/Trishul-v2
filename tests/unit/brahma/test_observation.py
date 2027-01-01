"""Tests for BRAHMA observation envelope (B1).

Covers: Observation immutability, ObservationIdentity, spread computation,
tick/bar kind discrimination, source vs receipt timestamp preservation,
and that local_sequence is distinct from source_sequence.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from trishul.brahma.errors import FeedError
from trishul.brahma.observation import (
    Observation,
    ObservationIdentity,
    ObservationKind,
)


def _identity(
    *,
    provider: str = "synthetic",
    feed_id: str = "feed-1",
    source_symbol: str = "EURUSD",
    observation_id: str = "obs-1",
    data_type: ObservationKind = "tick",
) -> ObservationIdentity:
    return ObservationIdentity(
        provider=provider,
        feed_id=feed_id,
        source_symbol=source_symbol,
        observation_id=observation_id,
        data_type=data_type,
    )


def _event_at() -> datetime:
    return datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _received_at() -> datetime:
    return datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC)


def test_observation_is_immutable():
    obs = Observation(
        identity=_identity(),
        source_sequence=1,
        local_sequence=1,
        event_at=_event_at(),
        received_at=_received_at(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        obs.bid = Decimal("1.2000")  # type: ignore[misc]


def test_observation_source_and_receipt_timestamps_preserved():
    obs = Observation(
        identity=_identity(),
        source_sequence=None,
        local_sequence=1,
        event_at=_event_at(),
        received_at=_received_at(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
    )
    assert obs.event_at < obs.received_at


def test_observation_spread():
    obs = Observation(
        identity=_identity(),
        source_sequence=None,
        local_sequence=1,
        event_at=_event_at(),
        received_at=_received_at(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
    )
    assert obs.spread() == Decimal("0.0002")


def test_observation_spread_none_when_no_prices():
    obs = Observation(
        identity=_identity(),
        source_sequence=None,
        local_sequence=1,
        event_at=_event_at(),
        received_at=_received_at(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
    )
    assert obs.spread() is None


def test_observation_kind_tick_and_bar():
    tick = Observation(
        identity=_identity(data_type="tick"),
        source_sequence=None,
        local_sequence=1,
        event_at=_event_at(),
        received_at=_received_at(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
    )
    bar = Observation(
        identity=_identity(data_type="bar"),
        source_sequence=None,
        local_sequence=1,
        event_at=_event_at(),
        received_at=_received_at(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        opens_at=_event_at(),
        open=Decimal("1.1000"),
        high=Decimal("1.1002"),
        low=Decimal("1.0998"),
        close=Decimal("1.1001"),
    )
    assert tick.is_tick and not tick.is_bar
    assert bar.is_bar and not bar.is_tick


def test_local_sequence_is_not_source_sequence():
    obs = Observation(
        identity=_identity(),
        source_sequence=None,
        local_sequence=42,
        event_at=_event_at(),
        received_at=_received_at(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
    )
    assert obs.source_sequence is None
    assert obs.local_sequence == 42


def test_feed_error_carries_scope_and_reason():
    err = FeedError("synthetic|feed-1|EURUSD", "test reason", retryable=True)
    assert err.scope == "synthetic|feed-1|EURUSD"
    assert err.reason == "test reason"
    assert err.retryable is True
    assert "test reason" in str(err)


__all__ = [
    "test_observation_is_immutable",
    "test_observation_source_and_receipt_timestamps_preserved",
    "test_observation_spread",
    "test_observation_spread_none_when_no_prices",
    "test_observation_kind_tick_and_bar",
    "test_local_sequence_is_not_source_sequence",
    "test_feed_error_carries_scope_and_reason",
]
