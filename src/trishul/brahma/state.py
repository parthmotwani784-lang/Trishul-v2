"""Immutable per-scope feed health and derived aggregate health.

Per-scope health is mandatory; aggregate health is derived and must not
conceal unhealthy scopes (owner configuration decision).
"""

from __future__ import annotations

import json
from dataclasses import astuple, dataclass, replace
from datetime import datetime
from typing import Literal

from trishul.contracts.types import Freshness, UtcTime

FeedState = Literal["healthy", "degraded", "failed", "unknown", "unsupported"]
SequenceStatus = Literal["continuous", "gap", "unsupported", "unknown"]
ClockStatus = Literal["healthy", "skewed", "backward", "future", "untrusted"]


@dataclass(frozen=True, slots=True)
class ScopeKey:
    """Fully qualified scope binding for every observation/queue/readiness record
    (B-D04). Different feeds, accounts, timeframes or runtime instances never
    share freshness, sequence or deduplication state.
    """

    provider: str
    feed_id: str
    account_id: str | None
    session_id: str | None
    runtime_instance: str
    connection_epoch: int
    subscription_id: str
    canonical_instrument: str
    source_symbol: str
    data_type: str
    timeframe: str | None
    price_basis: str | None
    config_version: str | None

    def __post_init__(self) -> None:
        for value in astuple(self):
            if isinstance(value, str) and (not value or len(value) > 128):
                raise ValueError("scope components must be nonempty and at most 128 characters")
        if type(self.connection_epoch) is not int or self.connection_epoch < 0:
            raise ValueError("invalid connection epoch")

    @property
    def scope_id(self) -> str:
        return json.dumps(astuple(self), separators=(",", ":"), ensure_ascii=True)

    @property
    def connection_id(self) -> str:
        """Stable lifecycle identity; evidence still includes the actual epoch."""
        return replace(self, connection_epoch=0).scope_id


@dataclass(frozen=True, slots=True)
class FeedHealth:
    """Immutable per-scope feed health evidence."""

    scope_key: ScopeKey
    state: FeedState
    freshness: Freshness
    sequence_status: SequenceStatus
    clock_status: ClockStatus
    connection_epoch: int
    last_valid_at: UtcTime | None
    fresh_until: UtcTime | None
    received_at: UtcTime
    gap_evidence: str | None = None
    clock_anomaly: bool = False
    unsupported_reason: str | None = None

    @property
    def is_healthy(self) -> bool:
        return (
            self.state == "healthy"
            and self.freshness == "fresh"
            and self.sequence_status == "continuous"
            and self.clock_status == "healthy"
            and not self.clock_anomaly
            and self.gap_evidence is None
            and self.unsupported_reason is None
            and self.last_valid_at is not None
            and self.fresh_until is not None
            and self.last_valid_at < self.fresh_until
            and self.connection_epoch == self.scope_key.connection_epoch
        )

    def at(self, now: datetime) -> FeedHealth:
        """Re-evaluate immutable evidence; missing or future times fail closed."""
        if self.state != "healthy":
            return self
        times = (now, self.last_valid_at, self.fresh_until, self.received_at)
        if any(t is None or t.utcoffset() is None for t in times):
            return replace(self, state="unknown", freshness="unknown")
        assert self.last_valid_at is not None and self.fresh_until is not None
        if now < self.last_valid_at or now < self.received_at:
            return replace(self, state="unknown", freshness="unknown", clock_anomaly=True)
        if now >= self.fresh_until:
            return replace(self, state="degraded", freshness="stale")
        if not self.is_healthy:
            return replace(self, state="unknown")
        return self


@dataclass(frozen=True, slots=True)
class AggregateHealth:
    """Derived aggregate health. Derived from per-scope health and cannot
    conceal unhealthy scopes (B-D08 / owner configuration decision).
    """

    overall: FeedState
    scope_count: int
    healthy_count: int
    degraded_count: int
    failed_count: int
    unknown_count: int
    unsupported_count: int
    unhealthy_scopes: tuple[str, ...]
    fresh_until: UtcTime | None = None
    valid_from: UtcTime | None = None
    scope_ids: tuple[str, ...] = ()

    @property
    def is_fully_healthy(self) -> bool:
        return (
            self.overall == "healthy"
            and self.scope_count > 0
            and self.healthy_count == self.scope_count
            and self.unhealthy_scopes == ()
        )

    @classmethod
    def from_scope_health(cls, scopes: tuple[FeedHealth, ...]) -> AggregateHealth:
        scopes = tuple(
            replace(s, state="unknown") if s.state == "healthy" and not s.is_healthy else s
            for s in scopes
        )
        healthy = sum(1 for s in scopes if s.is_healthy)
        degraded = sum(1 for s in scopes if s.state == "degraded")
        failed = sum(1 for s in scopes if s.state == "failed")
        unknown = sum(1 for s in scopes if s.state == "unknown")
        unsupported = sum(1 for s in scopes if s.state == "unsupported")
        unhealthy = tuple(s.scope_key.scope_id for s in scopes if not s.is_healthy)
        if failed:
            overall: FeedState = "failed"
        elif degraded:
            overall = "degraded"
        elif unknown or not scopes:
            overall = "unknown"
        elif unsupported:
            overall = "unsupported"
        else:
            overall = "healthy"
        return cls(
            overall=overall,
            scope_count=len(scopes),
            healthy_count=healthy,
            degraded_count=degraded,
            failed_count=failed,
            unknown_count=unknown,
            unsupported_count=unsupported,
            unhealthy_scopes=unhealthy,
            fresh_until=min(
                (s.fresh_until for s in scopes if s.fresh_until is not None), default=None
            ),
            valid_from=max((s.received_at for s in scopes), default=None),
            scope_ids=tuple(s.scope_key.scope_id for s in scopes),
        )


__all__ = [
    "AggregateHealth",
    "FeedHealth",
    "FeedState",
    "ScopeKey",
    "SequenceStatus",
    "ClockStatus",
]
