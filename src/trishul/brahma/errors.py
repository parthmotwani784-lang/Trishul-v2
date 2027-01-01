"""BRAHMA feed errors and rejection reasons.

All errors carry a scope identifier so readiness evidence can be attributed
to the correct provider/feed/instrument scope (B-D04).
"""

from __future__ import annotations


class FeedError(Exception):
    """Base error for BRAHMA feed operations."""

    def __init__(self, scope: str, reason: str, *, retryable: bool = False) -> None:
        self.scope = scope
        self.reason = reason
        self.retryable = retryable
        super().__init__(f"{scope}: {reason}")


class FeedUnsupported(FeedError):
    """Requested capability is not supported by the provider."""


class FeedSequenceGap(FeedError):
    """Source sequence discontinuity detected; continuity not established."""


class FeedStale(FeedError):
    """Observation or evidence is stale relative to configured freshness."""


class FeedClockAnomaly(FeedError):
    """Clock integrity violation (future, backward, or malformed timestamp)."""


class FeedRejected(FeedError):
    """Observation rejected by validation; reason recorded truthfully."""


__all__ = [
    "FeedError",
    "FeedUnsupported",
    "FeedSequenceGap",
    "FeedStale",
    "FeedClockAnomaly",
    "FeedRejected",
]
