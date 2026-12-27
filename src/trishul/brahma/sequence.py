"""Source-sequence gap detection per scope (B-D03).

The first observation establishes a baseline -- never proof of historical
continuity. Providers without source sequences are reported as
``unsupported``; continuity is never fabricated. Once a gap is detected it
persists until an explicit, verified resynchronization (B-D05).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Literal

from .capabilities import FeedCapabilities
from .errors import FeedUnsupported

SequenceStatus = Literal["continuous", "gap", "unsupported", "unknown"]


class SequenceGapDetector:
    """Tracks sequence integrity per scope key."""

    def __init__(
        self,
        capabilities: FeedCapabilities,
        *,
        now: Callable[[], datetime],
        max_scopes: int = 1024,
        max_recovery_events: int = 64,
    ) -> None:
        self._capabilities = capabilities
        self._now = now
        if not 1 <= max_scopes <= 1024 or max_recovery_events < 1:
            raise ValueError("invalid sequence resource bounds")
        self._max_scopes = max_scopes
        self._max_recovery_events = max_recovery_events
        self._uncertain: set[str] = set()
        self._last_sequence: dict[str, int] = {}
        self._gap_evidence: dict[str, dict[str, object]] = {}
        self._recovery_events: dict[str, list[dict[str, object]]] = {}

    def status(self, scope_id: str) -> SequenceStatus:
        if self._capabilities.sequence_available == "unsupported":
            return "unsupported"
        if self._capabilities.sequence_available == "unknown":
            return "unknown"
        if (
            self._capabilities.sequence_ordering != "ordered"
            or self._capabilities.sequence_continuity != "contiguous"
            or self._capabilities.sequence_scope == "unknown"
        ):
            return "unknown"
        if scope_id in self._gap_evidence:
            return "gap"
        if scope_id in self._uncertain:
            return "unknown"
        if scope_id not in self._last_sequence:
            return "unknown"
        return "continuous"

    def observe(self, scope_id: str, source_sequence: int | None) -> SequenceStatus:
        if self._capabilities.sequence_available == "unsupported":
            return "unsupported"
        if self._capabilities.sequence_available == "unknown":
            return "unknown"
        if source_sequence is None:
            # Provider advertises sequences but this observation carries none.
            self._check_capacity(scope_id)
            self._uncertain.add(scope_id)
            return "unknown"
        if type(source_sequence) is not int or source_sequence < 0:
            raise FeedUnsupported(
                scope=scope_id,
                reason="invalid_source_sequence",
            )
        self._check_capacity(scope_id)
        if scope_id in self._uncertain:
            return "unknown"
        if (
            self._capabilities.sequence_ordering != "ordered"
            or self._capabilities.sequence_continuity != "contiguous"
            or self._capabilities.sequence_scope == "unknown"
        ):
            return "unknown"

        # An unresolved gap preserves its evidence until explicit recovery
        # (B-D05): later observations do not extend or replace it.
        if scope_id in self._gap_evidence:
            return "gap"

        last = self._last_sequence.get(scope_id)
        if last is None:
            # First observation establishes a baseline only (B-D03).
            self._last_sequence[scope_id] = source_sequence
            return "continuous"

        if source_sequence == last:
            # Exact duplicate; continuity unbroken (dedup layer reports it).
            return "continuous"
        if source_sequence == last + 1:
            self._last_sequence[scope_id] = source_sequence
            return "continuous"

        # Discontinuity: out-of-order or missing interval.
        self._gap_evidence[scope_id] = {
            "last_sequence": last,
            "observed_sequence": source_sequence,
            "kind": "out_of_order" if source_sequence < last else "discontinuity",
            "detected_at": self._now(),
        }
        return "gap"

    def resynchronize(
        self, scope_id: str, source_sequence: int, *, recovered_sequences: tuple[int, ...] = ()
    ) -> None:
        """Verified recovery after a gap (B-D05).

        Establishes a new baseline; the gap is resolved only by this explicit
        action, not by the mere arrival of later observations.
        """
        if type(source_sequence) is not int or source_sequence < 0:
            raise FeedUnsupported(scope=scope_id, reason="invalid_source_sequence")
        self._check_capacity(scope_id)
        last = self._last_sequence.get(scope_id)
        gap = self._gap_evidence.get(scope_id)
        if gap is not None and source_sequence < int(str(gap["observed_sequence"])):
            raise FeedUnsupported(scope=scope_id, reason="recovery_does_not_cover_gap")
        if last is None or source_sequence <= last or source_sequence - last > 4096:
            raise FeedUnsupported(scope=scope_id, reason="unverified_recovery_baseline")
        if any(type(s) is not int for s in recovered_sequences) or recovered_sequences != tuple(
            range(last + 1, source_sequence + 1)
        ):
            raise FeedUnsupported(scope=scope_id, reason="incomplete_recovery_evidence")
        self._uncertain.discard(scope_id)
        self._last_sequence[scope_id] = source_sequence
        evidence = self._gap_evidence.pop(scope_id, None)
        if evidence is not None:
            self._recovery_events.setdefault(scope_id, []).append(
                {
                    "recovered_at": self._now(),
                    "baseline_sequence": source_sequence,
                    "resolved_gap": evidence,
                }
            )
            del self._recovery_events[scope_id][: -self._max_recovery_events]

    def _check_capacity(self, scope_id: str) -> None:
        if scope_id not in self._last_sequence and scope_id not in self._uncertain:
            if len(self._last_sequence.keys() | self._uncertain) >= self._max_scopes:
                raise FeedUnsupported(scope=scope_id, reason="scope_capacity_exceeded")

    def gap_evidence(self, scope_id: str) -> dict[str, object] | None:
        evidence = self._gap_evidence.get(scope_id)
        return dict(evidence) if evidence is not None else None

    def recovery_events(self, scope_id: str) -> list[dict[str, object]]:
        from copy import deepcopy

        return deepcopy(self._recovery_events.get(scope_id, []))


__all__ = [
    "SequenceGapDetector",
    "SequenceStatus",
]
