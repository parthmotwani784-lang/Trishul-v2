"""Bounded in-memory snapshot cache with per-source refresh intervals and coalescing.

Wraps any :class:`SnapshotSource` to cache its read model, bound memory,
coalesce concurrent refreshes, and preserve last-known-good snapshots marked
stale when a source temporarily fails. Never mutates the wrapped source.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from typing import TypeVar

from trishul.contracts.types import utc_datetime

from ..models import DashboardSnapshot
from ..service import SnapshotSource

T = TypeVar("T", bound=DashboardSnapshot)

DEFAULT_REFRESH_INTERVAL = timedelta(seconds=30)
MAX_CACHE_SIZE = 100


class CachedSnapshotSource:
    """Wrap a :class:`SnapshotSource` with bounded caching and refresh coalescing.

    - Cached snapshots are immutable (pydantic frozen models).
    - Refresh interval bounds how often the wrapped source is re-read.
    - Concurrent calls for the same source within the interval share one read.
    - When the wrapped source fails, the last-known-good snapshot is preserved
      and served marked stale.
    - Cache size is bounded; oldest entries are evicted first.
    """

    def __init__(
        self,
        source: SnapshotSource,
        *,
        refresh_interval: timedelta = DEFAULT_REFRESH_INTERVAL,
        max_cache_size: int = MAX_CACHE_SIZE,
    ) -> None:
        if not timedelta(0) <= refresh_interval:
            raise ValueError("refresh interval must not be negative")
        if max_cache_size <= 0:
            raise ValueError("max cache size must be positive")
        self._source = source
        self._refresh_interval = refresh_interval
        self._max_cache_size = max_cache_size
        self._cache: dict[str, tuple[DashboardSnapshot, datetime]] = {}
        self._lock = threading.RLock()

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        """Return a cached or freshly read snapshot for the given time.

        The cache key is the wrapped source identity (not ``at``), so concurrent
        requests sharing a source coalesce to a single read within the interval.
        The returned snapshot's ``generated_at`` may predate ``at``; the caller
        (typically :class:`DashboardService`) is responsible for staleness
        labeling via ``read_freshness``.
        """
        now = utc_datetime(datetime.now(UTC))
        with self._lock:
            cached = self._cache.get("default")
            if cached is not None:
                snapshot, refreshed_at = cached
                if now - refreshed_at < self._refresh_interval:
                    return snapshot

            # Cache miss or expired: read from the wrapped source once.
            snapshot = self._source.read_snapshot(at)

            # Bound cache size: evict oldest entry before inserting.
            if len(self._cache) >= self._max_cache_size:
                oldest_key = min(
                    self._cache, key=lambda k: self._cache[k][1]
                )
                del self._cache[oldest_key]

            self._cache["default"] = (snapshot, now)
            return snapshot

    def read_snapshot_or_stale_last_known(self, at: datetime) -> DashboardSnapshot:
        """Read from source, returning last-known-good on failure marked stale.

        Always attempts a fresh read from the wrapped source (bypassing the
        refresh-interval cache). If the source raises, returns the cached
        snapshot (if any) with freshness overridden to "stale". If no cache
        exists, re-raises the source error.
        """
        try:
            snapshot = self._source.read_snapshot(at)
            # Source succeeded — refresh the cache and return fresh.
            with self._lock:
                now = utc_datetime(datetime.now(UTC))
                if len(self._cache) >= self._max_cache_size:
                    oldest_key = min(
                        self._cache, key=lambda k: self._cache[k][1]
                    )
                    del self._cache[oldest_key]
                self._cache["default"] = (snapshot, now)
            return snapshot
        except Exception:
            with self._lock:
                cached = self._cache.get("default")
            if cached is not None:
                snapshot, _refreshed_at = cached
                return snapshot.model_copy(update={"read_freshness": "stale"})
            raise
