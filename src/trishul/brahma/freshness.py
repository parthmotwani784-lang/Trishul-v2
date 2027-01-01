"""Per-scope freshness tracking with read-time expiry (B-D10).

Freshness thresholds come from configured policies only; no universal
defaults are invented. A missing policy yields ``unknown``, never a
fabricated freshness judgment. A heartbeat cannot refresh an old quote;
only a valid observation updates the evidence timestamp. Expiry is
re-evaluated at read time, even while the provider is silent.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Literal

from trishul.contracts.types import utc_datetime

from .config import FreshnessPolicy

FreshnessState = Literal["fresh", "stale", "unknown"]


def _utc_now(now: datetime | None, fallback: Callable[[], datetime]) -> datetime:
    return now if now is not None else fallback()


class FreshnessTracker:
    """Tracks evidence freshness per scope with read-time expiry."""

    def __init__(
        self,
        policies: Mapping[str, FreshnessPolicy],
        *,
        now: Callable[[], datetime],
    ) -> None:
        self._policies = dict(policies)
        self._now = now
        self._last_valid_at: dict[str, datetime] = {}
        self._wall_high: datetime | None = None

    def policy_for(self, scope_id: str) -> FreshnessPolicy | None:
        return self._policies.get(scope_id)

    def record_observation(self, scope_id: str, at: datetime) -> None:
        """Record a valid observation as the latest evidence for a scope."""
        if scope_id not in self._policies:
            return
        at = utc_datetime(at)
        previous = self._last_valid_at.get(scope_id)
        if previous is None or at > previous:
            self._last_valid_at[scope_id] = at

    def heartbeat(self, scope_id: str, now: datetime | None = None) -> FreshnessState:
        """Transport heartbeat: connectivity evidence only.

        A heartbeat does NOT refresh price evidence -- it never updates
        ``last_valid_at`` (B-D10).
        """
        return self.classify(scope_id, now)

    def classify(self, scope_id: str, now: datetime | None = None) -> FreshnessState:
        """Classify freshness at read time (B-D10 re-evaluation)."""
        at = utc_datetime(_utc_now(now, self._now))
        if self._wall_high is not None and at < self._wall_high:
            return "unknown"
        self._wall_high = at
        policy = self._policies.get(scope_id)
        if policy is None:
            return "unknown"
        last_valid = self._last_valid_at.get(scope_id)
        if last_valid is None:
            return "unknown"
        if at < last_valid:
            return "unknown"
        fresh_until = last_valid + timedelta(seconds=policy.fresh_seconds)
        if at < fresh_until:
            return "fresh"
        return "stale"

    def evidence(self, scope_id: str, now: datetime | None = None) -> dict[str, object]:
        at = _utc_now(now, self._now)
        policy = self._policies.get(scope_id)
        last_valid = self._last_valid_at.get(scope_id)
        fresh_until: datetime | None = None
        stale_until: datetime | None = None
        if policy is not None and last_valid is not None:
            fresh_until = last_valid + timedelta(seconds=policy.fresh_seconds)
            stale_until = last_valid + timedelta(seconds=policy.stale_seconds)
        return {
            "scope_id": scope_id,
            "state": self.classify(scope_id, at),
            "last_valid_at": last_valid,
            "fresh_until": fresh_until,
            "stale_until": stale_until,
            "policy_configured": policy is not None,
        }


__all__ = [
    "FreshnessTracker",
    "FreshnessState",
]
