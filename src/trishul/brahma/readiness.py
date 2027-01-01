"""Readiness registry: immutable per-scope FeedHealth and aggregate projection (B5).

Per-scope health is mandatory; aggregate health is derived and must not
conceal unhealthy scopes. Retained evidence is bounded per scope so the
registry cannot grow without limit (B-D06).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from threading import Lock

from trishul.contracts.types import Freshness

from .errors import FeedError
from .state import (
    AggregateHealth,
    ClockStatus,
    FeedHealth,
    FeedState,
    ScopeKey,
    SequenceStatus,
)

__all__ = [
    "ScopeView",
    "ReadinessProjection",
    "ReadinessRegistry",
]


@dataclass(frozen=True, slots=True)
class ScopeView:
    """Read-only view of one scope's readiness evidence."""

    scope_id: str
    state: FeedState
    freshness: Freshness
    sequence_status: SequenceStatus
    clock_status: ClockStatus
    connection_epoch: int
    gap_evidence: str | None
    is_healthy: bool
    fresh_until: datetime | None = None


@dataclass(frozen=True, slots=True)
class ReadinessProjection:
    """Immutable, bounded read-only snapshot of feed readiness (B5).

    A projection is a point-in-time copy: it never conceals unhealthy
    scopes, and consumers must evaluate expiry themselves (read-time
    expiry, B-D10).
    """

    generated_at: datetime
    scopes: tuple[ScopeView, ...]
    aggregate: AggregateHealth

    @property
    def is_fully_healthy(self) -> bool:
        return self.aggregate.is_fully_healthy


class ReadinessRegistry:
    """Holds the latest per-scope FeedHealth evidence.

    Bound to the configured max_scopes so retained evidence is bounded
    (B-D06). All publication is immutable; consumers project from here.
    """

    def __init__(self, *, now: Callable[[], datetime], max_scopes: int = 1024) -> None:
        if max_scopes < 1:
            raise ValueError("max_scopes must be >= 1")
        self._now = now
        self._max_scopes = max_scopes
        self._health: dict[str, FeedHealth] = {}
        self._lock = Lock()
        self._wall_high: datetime | None = None

    def _current(self, requested_at: datetime | None = None) -> tuple[FeedHealth, ...]:
        at = self._now()
        if requested_at is not None and requested_at > at:
            at = requested_at
        with self._lock:
            if self._wall_high is None or at > self._wall_high:
                self._wall_high = at
            # A rollback cannot revive evidence, even if no consumer read at expiry.
            high = self._wall_high
            self._health = {key: value.at(high).at(at) for key, value in self._health.items()}
            return tuple(self._health.values())

    def record_health(
        self,
        *,
        scope_key: ScopeKey,
        state: FeedState,
        freshness: Freshness,
        sequence_status: SequenceStatus,
        clock_status: ClockStatus,
        last_valid_at: datetime | None,
        fresh_until: datetime | None,
        received_at: datetime,
        gap_evidence: str | None = None,
        clock_anomaly: bool = False,
        unsupported_reason: str | None = None,
    ) -> FeedHealth:
        """Record (or replace) readiness evidence for one scope."""
        health = FeedHealth(
            scope_key=scope_key,
            state=state,
            freshness=freshness,
            sequence_status=sequence_status,
            clock_status=clock_status,
            connection_epoch=scope_key.connection_epoch,
            last_valid_at=last_valid_at,
            fresh_until=fresh_until,
            received_at=received_at,
            gap_evidence=gap_evidence,
            clock_anomaly=clock_anomaly,
            unsupported_reason=unsupported_reason,
        )
        with self._lock:
            if scope_key.scope_id not in self._health and len(self._health) >= self._max_scopes:
                raise FeedError(scope=scope_key.scope_id, reason="scope_capacity_exceeded")
            self._health[scope_key.scope_id] = health
        return health

    def health(self, scope_id: str) -> FeedHealth | None:
        self._current()
        with self._lock:
            return self._health.get(scope_id)

    def scope_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._health.keys()))

    def aggregate(self) -> AggregateHealth:
        """Derived aggregate: cannot conceal unhealthy scopes (B-D08)."""
        scopes = self._current()
        return AggregateHealth.from_scope_health(scopes)

    def projection(self, generated_at: datetime | None = None) -> ReadinessProjection:
        stamp = self._now() if generated_at is None else generated_at
        health_values = self._current(stamp)
        scopes = tuple(
            ScopeView(
                scope_id=h.scope_key.scope_id,
                state=h.state,
                freshness=h.freshness,
                sequence_status=h.sequence_status,
                clock_status=h.clock_status,
                connection_epoch=h.connection_epoch,
                gap_evidence=h.gap_evidence,
                is_healthy=h.is_healthy,
                fresh_until=h.fresh_until,
            )
            for h in health_values
        )
        return ReadinessProjection(
            generated_at=stamp,
            scopes=scopes,
            aggregate=AggregateHealth.from_scope_health(health_values),
        )

    def __len__(self) -> int:
        with self._lock:
            return len(self._health)
