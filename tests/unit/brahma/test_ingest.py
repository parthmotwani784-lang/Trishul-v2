"""Behavioral tests for B2 ingestion, normalization and validation.

Covers: valid/invalid observations, bid/ask and spread, OHLC consistency,
numeric precision, timestamp/provenance validation, duplicate and conflicting
identities, out-of-order events, first sequence other than 1, missing source
sequence, Data Factory conversion boundaries, symbol mapping ambiguity, and
cross-feed isolation (B-D02, B-D03).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from trishul.brahma.config import SymbolMappingConfig
from trishul.brahma.dedup import DedupTable
from trishul.brahma.errors import FeedRejected
from trishul.brahma.ingest import (
    DataFactoryConverter,
    ObservationValidator,
    SymbolResolver,
)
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
    timeframe: str | None = None,
    price_basis: str | None = None,
) -> ObservationIdentity:
    return ObservationIdentity(
        provider=provider,
        feed_id=feed_id,
        source_symbol=source_symbol,
        observation_id=observation_id,
        data_type=data_type,
        timeframe=timeframe,
        price_basis=price_basis,
    )


def _now() -> datetime:
    return datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)


def _tick_observation(
    *,
    observation_id: str = "obs-1",
    source_sequence: int | None = 1,
    bid: Decimal | None = Decimal("1.1000"),
    ask: Decimal | None = Decimal("1.1002"),
    event_offset: timedelta | None = timedelta(seconds=-5),
    data_type: ObservationKind = "tick",
) -> Observation:
    event_at = _now() + (event_offset or timedelta(0))
    return Observation(
        identity=_identity(observation_id=observation_id, data_type=data_type),
        source_sequence=source_sequence,
        local_sequence=1,
        event_at=event_at,
        received_at=_now(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=bid,
        ask=ask,
    )


def _make_validator() -> ObservationValidator:
    return ObservationValidator(now=_now)


def test_valid_tick_accepted():
    obs = _make_validator().validate(_tick_observation())
    assert obs.bid == Decimal("1.1000")
    assert obs.ask == Decimal("1.1002")
    assert obs.spread() == Decimal("0.0002")


def test_valid_bar_accepted():
    obs = _tick_observation(
        observation_id="bar-1",
        data_type="bar",
        bid=None,
        ask=None,
    )
    obs = Observation(
        identity=_identity(data_type="bar"),
        source_sequence=5,
        local_sequence=1,
        event_at=_now() - timedelta(seconds=5),
        received_at=_now(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=None,
        ask=None,
        open=Decimal("1.1000"),
        high=Decimal("1.1010"),
        low=Decimal("1.0990"),
        close=Decimal("1.1005"),
        tick_count=120,
        opens_at=_now() - timedelta(minutes=5),
    )
    validated = _make_validator().validate(obs)
    assert validated.is_bar
    assert validated.tick_count == 120


def test_first_source_sequence_other_than_one_accepted():
    obs = _tick_observation(source_sequence=1000)
    validated = _make_validator().validate(obs)
    assert validated.source_sequence == 1000


def test_missing_source_sequence_accepted_unsupported():
    obs = _tick_observation(source_sequence=None)
    validated = _make_validator().validate(obs)
    assert validated.source_sequence is None


def test_local_ordering_is_not_provider_continuity():
    obs_a = _tick_observation(observation_id="obs-a", source_sequence=50)
    obs_b = _tick_observation(observation_id="obs-b", source_sequence=1)
    validator = _make_validator()
    validator.validate(obs_a)
    validator.validate(obs_b)  # out-of-order sequence is not a validation error here
    assert obs_a.source_sequence == 50
    assert obs_b.source_sequence == 1
    assert obs_a.identity.observation_id != obs_b.identity.observation_id


def test_crossed_quote_rejected():
    obs = _tick_observation(bid=Decimal("1.1005"), ask=Decimal("1.1002"))
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert exc.value.reason == "crossed_quote"


def test_nonfinite_bid_rejected():
    obs = _tick_observation(bid=Decimal("NaN"))
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert "non_finite_price:bid" in exc.value.reason


def test_nonfinite_ask_rejected():
    obs = _tick_observation(ask=Decimal("Infinity"))
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert "non_finite_price:ask" in exc.value.reason


def test_naive_timestamp_rejected():
    obs = _tick_observation()
    naive = datetime(2026, 6, 15, 11, 59, 55)
    obs = Observation(
        identity=obs.identity,
        source_sequence=obs.source_sequence,
        local_sequence=obs.local_sequence,
        event_at=naive,
        received_at=obs.received_at,
        availability=obs.availability,
        source=obs.source,
        instrument=obs.instrument,
        bid=obs.bid,
        ask=obs.ask,
    )
    with pytest.raises(FeedRejected):
        _make_validator().validate(obs)


def test_future_event_timestamp_rejected():
    event_at = _now() + timedelta(seconds=60)
    obs = Observation(
        identity=_identity(),
        source_sequence=1,
        local_sequence=1,
        event_at=event_at,
        received_at=event_at + timedelta(seconds=10),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
    )
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert exc.value.reason == "future_event_timestamp"


def test_receipt_precedes_event_rejected():
    obs = _tick_observation(event_offset=timedelta(seconds=5))
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert exc.value.reason == "receipt_timestamp_precedes_event_timestamp"


def test_invalid_ohlc_bounds_rejected():
    obs = Observation(
        identity=_identity(data_type="bar"),
        source_sequence=3,
        local_sequence=1,
        event_at=_now() - timedelta(seconds=5),
        received_at=_now(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=None,
        ask=None,
        open=Decimal("1.1000"),
        high=Decimal("1.0990"),  # high below open
        low=Decimal("1.0980"),
        close=Decimal("1.0995"),
        tick_count=10,
        opens_at=_now() - timedelta(minutes=5),
    )
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert exc.value.reason == "ohlc_bounds_violation"


def test_incomplete_ohlc_rejected():
    obs = Observation(
        identity=_identity(data_type="bar"),
        source_sequence=3,
        local_sequence=1,
        event_at=_now() - timedelta(seconds=5),
        received_at=_now(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=None,
        ask=None,
        open=Decimal("1.1000"),
        high=None,
        low=Decimal("1.0990"),
        close=Decimal("1.0995"),
        opens_at=_now() - timedelta(minutes=5),
    )
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert exc.value.reason == "incomplete_ohlc"


def test_bar_missing_opens_at_rejected():
    obs = Observation(
        identity=_identity(data_type="bar"),
        source_sequence=3,
        local_sequence=1,
        event_at=_now() - timedelta(seconds=5),
        received_at=_now(),
        availability="observed_receipt",
        source="synthetic",
        instrument="EURUSD",
        bid=None,
        ask=None,
        open=Decimal("1.1000"),
        high=Decimal("1.1010"),
        low=Decimal("1.0990"),
        close=Decimal("1.1005"),
        opens_at=None,
    )
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert exc.value.reason == "missing_bar_opens_at"


def test_duplicate_observation_identity_detected():
    table = DedupTable(max_entries=100, ttl_seconds=300)
    obs = _tick_observation()
    validator = _make_validator()
    validator.validate(obs)
    assert table.check(obs, _now()) == "new"
    table.record(obs, _now())
    assert table.check(obs, _now()) == "duplicate"


def test_conflicting_observation_identity_rejected():
    table = DedupTable(max_entries=100, ttl_seconds=300)
    obs = _tick_observation(observation_id="obs-x")
    validator = _make_validator()
    validator.validate(obs)
    table.record(obs, _now())
    conflicting = Observation(
        identity=obs.identity,
        source_sequence=obs.source_sequence,
        local_sequence=obs.local_sequence,
        event_at=obs.event_at,
        received_at=obs.received_at,
        availability=obs.availability,
        source=obs.source,
        instrument=obs.instrument,
        bid=Decimal("1.1500"),
        ask=Decimal("1.1502"),
    )
    validator.validate(conflicting)
    assert table.check(conflicting, _now()) == "conflict"


def test_duplicate_source_sequence_with_new_id_rejected():
    table = DedupTable(max_entries=100, ttl_seconds=300)
    obs_a = _tick_observation(observation_id="obs-a", source_sequence=42)
    obs_b = _tick_observation(observation_id="obs-b", source_sequence=42)
    validator = _make_validator()
    validator.validate(obs_a)
    validator.validate(obs_b)
    table.record(obs_a, _now())
    assert table.check(obs_b, _now()) == "conflict"


def test_cross_feed_isolation_not_duplicate():
    table = DedupTable(max_entries=100, ttl_seconds=300)
    obs_a = _tick_observation(observation_id="obs-1")
    obs_b = Observation(
        identity=_identity(
            provider="other-provider",
            feed_id="feed-2",
            source_symbol="GBPUSD",
            observation_id="obs-1",
        ),
        source_sequence=1,
        local_sequence=1,
        event_at=_now() - timedelta(seconds=5),
        received_at=_now(),
        availability="observed_receipt",
        source="other-provider",
        instrument="GBPUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
    )
    validator = _make_validator()
    validator.validate(obs_a)
    table.record(obs_a, _now())
    assert table.check(obs_b, _now()) == "new"


def test_dedup_capacity_bound():
    table = DedupTable(max_entries=2, ttl_seconds=300)
    obs_a = _tick_observation(observation_id="obs-a")
    obs_b = _tick_observation(observation_id="obs-b", source_sequence=2)
    obs_c = _tick_observation(observation_id="obs-c", source_sequence=3)
    table.record(obs_a, _now())
    table.record(obs_b, _now())
    with pytest.raises(FeedRejected) as exc:
        table.record(obs_c, _now())
    assert exc.value.reason == "dedup_capacity_exceeded"


def test_dedup_ttl_expiry_allows_reinsertion():
    table = DedupTable(max_entries=100, ttl_seconds=1)
    obs = _tick_observation()
    table.record(obs, _now())
    assert table.check(obs, _now()) == "duplicate"
    assert table.check(obs, _now() + timedelta(seconds=2)) == "new"


def test_symbol_resolver_exact_match():
    resolver = SymbolResolver(
        (
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EURUSD",
                config_version="cv-1",
            ),
        )
    )
    assert resolver.resolve("EURUSD") == "EURUSD"


def test_symbol_resolver_unmapped_rejected():
    resolver = SymbolResolver(())
    with pytest.raises(FeedRejected) as exc:
        resolver.resolve("XXXYYY")
    assert exc.value.reason == "unmapped_source_symbol:XXXYYY"


def test_symbol_resolver_ambiguous_rejected():
    resolver = SymbolResolver(
        (
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EUR.FX",
                config_version="cv-1",
            ),
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EUR.FX2",
                config_version="cv-2",
            ),
        )
    )
    with pytest.raises(FeedRejected) as exc:
        resolver.resolve("EURUSD")
    assert exc.value.reason == "ambiguous_source_symbol:EURUSD"


def test_data_factory_conversion_valid():
    resolver = SymbolResolver(
        (
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EURUSD",
                config_version="cv-1",
            ),
        )
    )
    converter = DataFactoryConverter(resolver)
    obs = _tick_observation(source_sequence=7)
    assert converter.can_convert(obs)
    tick = converter.convert(obs)
    assert tick.sequence == 7
    assert tick.bid == Decimal("1.1000")
    assert tick.ask == Decimal("1.1002")
    assert tick.instrument == "EURUSD"


def test_conversion_without_source_sequence_rejected():
    resolver = SymbolResolver(
        (
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EURUSD",
                config_version="cv-1",
            ),
        )
    )
    converter = DataFactoryConverter(resolver)
    obs = _tick_observation(source_sequence=None)
    assert converter.can_convert(obs) is False
    with pytest.raises(FeedRejected):
        converter.convert(obs)


def test_conversion_unsupported_source_rejected():
    resolver = SymbolResolver(())
    converter = DataFactoryConverter(resolver)
    obs = Observation(
        identity=_identity(provider="unknown-vendor"),
        source_sequence=1,
        local_sequence=1,
        event_at=_now() - timedelta(seconds=5),
        received_at=_now(),
        availability="observed_receipt",
        source="unknown-vendor",
        instrument="EURUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
    )
    with pytest.raises(FeedRejected):
        converter.convert(obs)


def test_conversion_without_bid_ask_rejected():
    resolver = SymbolResolver(
        (
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EURUSD",
                config_version="cv-1",
            ),
        )
    )
    converter = DataFactoryConverter(resolver)
    obs = _tick_observation(bid=None, ask=None)
    assert converter.can_convert(obs) is False
    with pytest.raises(FeedRejected):
        converter.convert(obs)


def test_error_carries_provider_scope():
    obs = _tick_observation(bid=Decimal("1.2"), ask=Decimal("1.1"))
    with pytest.raises(FeedRejected) as exc:
        _make_validator().validate(obs)
    assert exc.value.scope == "synthetic"


__all__ = [
    "test_valid_tick_accepted",
    "test_valid_bar_accepted",
    "test_first_source_sequence_other_than_one_accepted",
    "test_missing_source_sequence_accepted_unsupported",
    "test_local_ordering_is_not_provider_continuity",
    "test_crossed_quote_rejected",
    "test_nonfinite_bid_rejected",
    "test_nonfinite_ask_rejected",
    "test_naive_timestamp_rejected",
    "test_future_event_timestamp_rejected",
    "test_receipt_precedes_event_rejected",
    "test_invalid_ohlc_bounds_rejected",
    "test_incomplete_ohlc_rejected",
    "test_bar_missing_opens_at_rejected",
    "test_duplicate_observation_identity_detected",
    "test_conflicting_observation_identity_rejected",
    "test_duplicate_source_sequence_with_new_id_rejected",
    "test_cross_feed_isolation_not_duplicate",
    "test_dedup_capacity_bound",
    "test_dedup_ttl_expiry_allows_reinsertion",
    "test_symbol_resolver_exact_match",
    "test_symbol_resolver_unmapped_rejected",
    "test_symbol_resolver_ambiguous_rejected",
    "test_data_factory_conversion_valid",
    "test_conversion_without_source_sequence_rejected",
    "test_conversion_unsupported_source_rejected",
    "test_conversion_without_bid_ask_rejected",
    "test_error_carries_provider_scope",
]
