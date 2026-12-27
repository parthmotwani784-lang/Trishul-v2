"""Clock-integrity checks for source and receipt timestamps (B-D10).

Detects backward wall clocks, future observations and skewed source clocks.
A clock anomaly never revives expired evidence -- freshness and clock
integrity are separate judgments.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Literal

ClockStatus = Literal["healthy", "skewed", "backward", "future", "untrusted"]


class ClockIntegrity:
    """Judges source-clock health against an injected wall clock."""

    def __init__(self, *, now: Callable[[], datetime], max_skew_seconds: int) -> None:
        if max_skew_seconds < 0:
            raise ValueError("max_skew_seconds must be >= 0")
        self._now = now
        self._max_skew = timedelta(seconds=max_skew_seconds)
        self._last_wall: datetime | None = None

    def check(
        self,
        event_at: datetime,
        received_at: datetime,
        wall_now: datetime | None = None,
    ) -> ClockStatus:
        at = wall_now if wall_now is not None else self._now()

        if (
            event_at.utcoffset() is None
            or received_at.utcoffset() is None
            or at.utcoffset() is None
        ):
            return "untrusted"

        # Backward wall clock: observer's own time went backwards -- never
        # allow stale evidence to look fresh because of a rollback.
        if self._last_wall is not None and at < self._last_wall:
            return "backward"
        if self._last_wall is None or at > self._last_wall:
            self._last_wall = at

        # Source event time ahead of the observer's wall clock.
        if event_at > at or received_at > at:
            return "future"

        # Source and receipt disagree beyond tolerance.
        if received_at < event_at or abs(event_at - received_at) > self._max_skew:
            return "skewed"

        return "healthy"

    def reset(self) -> None:
        """Drop wall-clock history (new connection epoch)."""
        self._last_wall = None


__all__ = [
    "ClockIntegrity",
    "ClockStatus",
]
