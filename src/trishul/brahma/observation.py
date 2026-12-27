"""Typed immutable provider-independent observation envelope.

Distinguishes (B-D02):

* provider-reported sequence (``source_sequence``) — may be ``None`` when the
  provider does not expose sequences;
* local ingestion ordering (``local_sequence``) — never evidence of provider
  continuity;
* source event time (``event_at``) versus actual receipt time (``received_at``);
* source identity and observation identity.

A local ingestion counter is never evidence of provider continuity.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from trishul.contracts.identity import AccountIdentity, SessionIdentity
from trishul.contracts.types import Identifier, UtcTime

ObservationKind = Literal["tick", "bar"]
AvailabilityBasis = Literal["observed_receipt", "event_time_proxy"]


@dataclass(frozen=True, slots=True)
class ObservationIdentity:
    provider: Identifier
    feed_id: Identifier
    source_symbol: str
    observation_id: Identifier
    data_type: ObservationKind
    timeframe: str | None = None
    price_basis: str | None = None


@dataclass(frozen=True, slots=True)
class Observation:
    """Immutable provider-independent observation.

    ``source_sequence`` is the provider-reported sequence (None when the
    provider does not expose sequences). ``local_sequence`` is a local
    ingestion-ordering counter and is never evidence of provider continuity.
    """

    identity: ObservationIdentity
    source_sequence: int | None
    local_sequence: int
    event_at: UtcTime
    received_at: UtcTime
    availability: AvailabilityBasis
    source: Identifier
    instrument: Identifier
    bid: Decimal | None = None
    ask: Decimal | None = None
    bid_size: Decimal | None = None
    ask_size: Decimal | None = None
    opens_at: UtcTime | None = None
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    close: Decimal | None = None
    tick_count: int | None = None
    session_truncated: bool | None = None
    account: AccountIdentity | None = None
    session: SessionIdentity | None = None
    config_version: Identifier | None = None

    @property
    def is_tick(self) -> bool:
        return self.identity.data_type == "tick"

    @property
    def is_bar(self) -> bool:
        return self.identity.data_type == "bar"

    def spread(self) -> Decimal | None:
        if self.bid is None or self.ask is None:
            return None
        return self.ask - self.bid


__all__ = [
    "Observation",
    "ObservationIdentity",
    "ObservationKind",
    "AvailabilityBasis",
]
