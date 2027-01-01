"""Provider sequence capabilities.

Declares sequence availability, scope, ordering and continuity semantics
(B-D03). A provider without source sequences is represented explicitly as
unsupported — continuity is never fabricated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SequenceAvailability = Literal["available", "unsupported", "unknown"]
SequenceContinuity = Literal["contiguous", "non_contiguous", "unknown"]


@dataclass(frozen=True, slots=True)
class FeedCapabilities:
    """What a feed/provider can and cannot guarantee about sequencing."""

    provider: str
    feed_id: str
    sequence_available: SequenceAvailability = "unknown"
    sequence_scope: Literal["feed", "instrument", "unknown"] = "unknown"
    sequence_ordering: Literal["ordered", "unordered", "unknown"] = "unknown"
    sequence_continuity: SequenceContinuity = "unknown"
    supports_tick: bool = True
    supports_bar: bool = False
    max_observation_size: int | None = None

    @property
    def exposes_sequences(self) -> bool:
        return self.sequence_available == "available"


def ordering_semantics(
    *,
    sequence_available: SequenceAvailability = "unknown",
    sequence_scope: Literal["feed", "instrument", "unknown"] = "unknown",
) -> str:
    """Human-readable description of sequence semantics for a feed."""
    if sequence_available == "unsupported":
        return "provider does not expose source sequences; continuity unsupported"
    if sequence_available == "unknown":
        return "sequence availability unknown"
    return f"{sequence_scope}-scoped {sequence_available} sequences"


__all__ = [
    "FeedCapabilities",
    "SequenceAvailability",
    "SequenceContinuity",
    "ordering_semantics",
]
