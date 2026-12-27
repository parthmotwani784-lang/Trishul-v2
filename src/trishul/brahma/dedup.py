"""Bounded deduplication table keyed by scope and observation identity.

Entries are scoped to provider/feed/instrument/data-type so different feeds
never share dedup state (B-D04). A hard entry cap plus TTL bounds memory
(B-D06). After TTL expiry or eviction, duplicate detection no longer applies
for the evicted identity; callers must treat resumed evidence as unverified
(documented limitation).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Literal

from .errors import FeedRejected
from .observation import Observation

_DedupVerdict = Literal["new", "duplicate", "conflict"]


class DedupTable:
    """Bounded deduplication table."""

    def __init__(self, *, max_entries: int, ttl_seconds: int) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be >= 1")
        self._max_entries = max_entries
        self._ttl_seconds = ttl_seconds
        self._by_observation_id: dict[tuple[tuple[str, ...], str], Observation] = {}
        self._by_sequence: dict[tuple[tuple[str, ...], int], str] = {}
        self._first_seen: dict[tuple[tuple[str, ...], str], datetime] = {}

    def _scope_key(self, observation: Observation) -> tuple[str, ...]:
        return (
            observation.identity.provider,
            observation.identity.feed_id,
            observation.instrument,
            observation.identity.data_type,
            observation.identity.timeframe or "",
            observation.identity.price_basis or "",
            observation.identity.source_symbol,
            observation.config_version or "",
            observation.account.model_dump_json() if observation.account else "",
            observation.session.model_dump_json() if observation.session else "",
        )

    def _evict_expired(self, now: datetime) -> int:
        cutoff = now - timedelta(seconds=self._ttl_seconds)
        expired = [key for key, seen_at in self._first_seen.items() if seen_at < cutoff]
        for key in expired:
            obs = self._by_observation_id.pop(key, None)
            if obs is not None and obs.source_sequence is not None:
                self._by_sequence.pop((key[0], obs.source_sequence), None)
            self._first_seen.pop(key, None)
        return len(expired)

    def check(
        self, observation: Observation, now: datetime, *, scope_id: str | None = None
    ) -> _DedupVerdict:
        self._evict_expired(now)
        scope_key = (scope_id,) if scope_id is not None else self._scope_key(observation)
        obs_id = observation.identity.observation_id
        by_id_key = (scope_key, obs_id)

        previous = self._by_observation_id.get(by_id_key)
        if previous is not None:
            if (
                replace(
                    previous,
                    received_at=observation.received_at,
                    local_sequence=observation.local_sequence,
                )
                == observation
            ):
                return "duplicate"
            return "conflict"

        if observation.source_sequence is not None:
            previous_id = self._by_sequence.get((scope_key, observation.source_sequence))
            if previous_id is not None and previous_id != obs_id:
                return "conflict"

        return "new"

    def record(
        self, observation: Observation, now: datetime, *, scope_id: str | None = None
    ) -> None:
        self._evict_expired(now)
        verdict = self.check(observation, now, scope_id=scope_id)
        if verdict == "duplicate":
            return
        if verdict == "conflict":
            raise FeedRejected(
                scope=observation.identity.provider, reason="conflicting_observation"
            )
        if len(self._by_observation_id) >= self._max_entries:
            raise FeedRejected(
                scope=observation.identity.provider,
                reason="dedup_capacity_exceeded",
                retryable=True,
            )
        scope_key = (scope_id,) if scope_id is not None else self._scope_key(observation)
        self._by_observation_id[(scope_key, observation.identity.observation_id)] = observation
        self._first_seen[(scope_key, observation.identity.observation_id)] = now
        if observation.source_sequence is not None:
            self._by_sequence[(scope_key, observation.source_sequence)] = (
                observation.identity.observation_id
            )

    def __len__(self) -> int:
        return len(self._by_observation_id)


__all__ = ["DedupTable"]
