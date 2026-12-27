"""Observation validation, symbol resolution, and Data Factory conversion.

BRAHMA keeps a provider-independent observation envelope (B-D02) and converts
to Data Factory ``Tick`` only when every required historical field genuinely
exists. Historical contracts are never modified.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import cast

from trishul.contracts.types import utc_datetime
from trishul.data_factory.ticks import Tick

from .config import SymbolMappingConfig
from .errors import FeedRejected
from .observation import Observation

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

_TICK_SOURCES = frozenset({"dukascopy", "histdata", "mt5", "synthetic"})


def _require_identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER_RE.fullmatch(value):
        raise FeedRejected(scope="validation", reason=f"invalid {field}: {value!r}")
    return value


class ObservationValidator:
    """Validates bid/ask, spread, OHLC, timestamps, provenance and sequence presence.

    Rejects invalid observations truthfully (FeedRejected); never fabricates
    prices, volume or timestamps. Sequence absence is reported, not invented.
    """

    def __init__(self, *, now: Callable[[], datetime]) -> None:
        self._now = now

    def validate(self, observation: Observation) -> Observation:
        _require_identifier(observation.identity.provider, "provider")
        _require_identifier(observation.identity.feed_id, "feed_id")
        _require_identifier(observation.identity.source_symbol, "source_symbol")
        _require_identifier(observation.identity.observation_id, "observation_id")
        _require_identifier(observation.instrument, "instrument")

        try:
            event_at = utc_datetime(observation.event_at)
        except ValueError:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="malformed_event_timestamp",
            ) from None
        try:
            received_at = utc_datetime(observation.received_at)
        except ValueError:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="malformed_receipt_timestamp",
            ) from None
        now = utc_datetime(self._now())

        if observation.identity.data_type not in {"tick", "bar"}:
            raise FeedRejected(scope="validation", reason="invalid_data_type")
        if observation.availability != "observed_receipt":
            raise FeedRejected(scope="validation", reason="unverified_receipt_provenance")
        if observation.source != observation.identity.provider:
            raise FeedRejected(scope="validation", reason="source_provider_mismatch")
        if type(observation.local_sequence) is not int or observation.local_sequence < 0:
            raise FeedRejected(scope="validation", reason="invalid_local_sequence")
        if observation.session is not None and observation.session.account != observation.account:
            raise FeedRejected(scope="validation", reason="account_session_mismatch")
        if observation.is_tick and observation.bid is None and observation.ask is None:
            raise FeedRejected(scope="validation", reason="missing_tick_prices")
        for size in (observation.bid_size, observation.ask_size):
            if size is not None and (
                not isinstance(size, Decimal) or not size.is_finite() or size < 0
            ):
                raise FeedRejected(scope="validation", reason="invalid_size")

        if received_at < event_at:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="receipt_timestamp_precedes_event_timestamp",
            )
        if event_at > now:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="future_event_timestamp",
            )
        if received_at > now:
            raise FeedRejected(scope="validation", reason="future_receipt_timestamp")

        for price, field in (
            (observation.bid, "bid"),
            (observation.ask, "ask"),
            (observation.open, "open"),
            (observation.high, "high"),
            (observation.low, "low"),
            (observation.close, "close"),
        ):
            if price is not None and (not isinstance(price, Decimal) or not price.is_finite()):
                raise FeedRejected(
                    scope=observation.identity.provider,
                    reason=f"non_finite_price:{field}",
                )

        if observation.bid is not None and observation.ask is not None:
            if observation.bid > observation.ask:
                raise FeedRejected(
                    scope=observation.identity.provider,
                    reason="crossed_quote",
                )

        if observation.identity.data_type == "bar":
            prices = (observation.open, observation.high, observation.low, observation.close)
            if any(p is None for p in prices):
                raise FeedRejected(
                    scope=observation.identity.provider,
                    reason="incomplete_ohlc",
                )
            if all(p is not None for p in prices):
                open_ = cast("Decimal", prices[0])
                high = cast("Decimal", prices[1])
                low = cast("Decimal", prices[2])
                close = cast("Decimal", prices[3])
                if observation.opens_at is None:
                    raise FeedRejected(
                        scope=observation.identity.provider,
                        reason="missing_bar_opens_at",
                    )
                try:
                    opens_at = utc_datetime(observation.opens_at)
                except ValueError:
                    raise FeedRejected(
                        scope=observation.identity.provider,
                        reason="malformed_bar_opens_at",
                    ) from None
                if opens_at > event_at:
                    raise FeedRejected(
                        scope=observation.identity.provider,
                        reason="bar_opens_after_event",
                    )
                if not (low <= min(open_, close) <= max(open_, close) <= high):
                    raise FeedRejected(
                        scope=observation.identity.provider,
                        reason="ohlc_bounds_violation",
                    )
            if observation.tick_count is not None and (
                type(observation.tick_count) is not int or observation.tick_count < 0
            ):
                raise FeedRejected(
                    scope=observation.identity.provider,
                    reason="invalid_tick_count",
                )

        if observation.source_sequence is not None and (
            type(observation.source_sequence) is not int or observation.source_sequence < 0
        ):
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="invalid_source_sequence",
            )

        return observation


class SymbolResolver:
    """Provider-specific source symbol -> canonical instrument mapping.

    Zero or more than one match is rejected: source symbol ambiguity is never
    silently resolved (B-D02).
    """

    def __init__(self, mappings: tuple[SymbolMappingConfig, ...]) -> None:
        if len({m.provider for m in mappings}) > 1:
            raise ValueError("SymbolResolver requires a single provider")
        self.provider = mappings[0].provider if mappings else None
        seen: dict[str, str] = {}
        ambiguous: set[str] = set()
        for mapping in mappings:
            previous = seen.get(mapping.source_symbol)
            if previous is not None and previous != mapping.canonical_instrument:
                ambiguous.add(mapping.source_symbol)
            seen[mapping.source_symbol] = mapping.canonical_instrument
        self._ambiguous = ambiguous
        self._mapping: dict[str, str] = {}
        for mapping in mappings:
            if mapping.source_symbol not in ambiguous:
                self._mapping[mapping.source_symbol] = mapping.canonical_instrument

    def resolve(self, source_symbol: str) -> str:
        if source_symbol in self._ambiguous:
            raise FeedRejected(
                scope="symbol_resolution",
                reason=f"ambiguous_source_symbol:{source_symbol}",
            )
        canonical = self._mapping.get(source_symbol)
        if canonical is None:
            raise FeedRejected(
                scope="symbol_resolution",
                reason=f"unmapped_source_symbol:{source_symbol}",
            )
        return canonical


class DataFactoryConverter:
    """Converts validated observations to Data Factory Tick when fully valid.

    Conversion requires a provider-reported source sequence (Tick.sequence is
    mandatory) and a source in the Data Factory taxonomy. Providers without
    sequences are unsupported for conversion, not fabricated (B-D02).
    """

    def __init__(self, resolver: SymbolResolver) -> None:
        self._resolver = resolver

    def can_convert(self, observation: Observation) -> bool:
        if observation.source_sequence is None:
            return False
        if observation.identity.provider not in _TICK_SOURCES:
            return False
        if observation.bid is None or observation.ask is None:
            return False
        return True

    def convert(self, observation: Observation) -> Tick:
        if observation.source_sequence is None:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="source_sequence_required_for_conversion",
            )
        if observation.identity.provider not in _TICK_SOURCES:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason=f"unsupported_source_for_conversion:{observation.identity.provider}",
            )
        if observation.bid is None or observation.ask is None:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="bid_and_ask_required_for_conversion",
            )

        # resolve() validates the mapping exists; result is the canonical symbol.
        canonical = self._resolver.resolve(observation.identity.source_symbol)
        if (
            canonical != observation.instrument
            or self._resolver.provider != observation.identity.provider
        ):
            raise FeedRejected(scope="conversion", reason="mapping_identity_mismatch")
        ObservationValidator(now=lambda: observation.received_at).validate(observation)
        if not observation.is_tick:
            raise FeedRejected(scope="conversion", reason="tick_observation_required")
        return Tick(
            source=observation.identity.provider,  # type: ignore[arg-type]
            instrument=observation.instrument,
            source_symbol=observation.identity.source_symbol,
            tick_id=observation.identity.observation_id,
            sequence=observation.source_sequence,
            event_at=observation.event_at,
            available_at=observation.received_at,
            availability="observed_receipt",
            bid=observation.bid,
            ask=observation.ask,
            bid_size=observation.bid_size,
            ask_size=observation.ask_size,
            size_basis="unavailable",
        )


__all__ = [
    "DataFactoryConverter",
    "ObservationValidator",
    "SymbolResolver",
]
