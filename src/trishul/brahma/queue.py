"""Bounded per-subscription queues with truthful overflow policies (B-D06, B-D08).

A slow subscriber must not block unrelated feeds. Overflow is recorded as
evidence and affects the owning scope's readiness; it never silently
converts dropped observations into apparently complete inputs.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from threading import Condition
from typing import Literal, TypeVar

T = TypeVar("T")

OverflowPolicy = Literal["drop_oldest", "backpressure", "block"]


class QueueFull(Exception):
    """Raised by backpressure/block policies when the queue is at capacity."""


@dataclass(frozen=True, slots=True)
class OverflowEvidence:
    scope_id: str
    policy: OverflowPolicy
    dropped_count: int
    first_dropped_at: object  # set by caller: receipt time of first dropped observation


class BoundedFeedQueue[T]:
    """FIFO queue with a hard entry cap and a truthful overflow policy."""

    def __init__(
        self,
        *,
        scope_id: str,
        max_entries: int,
        overflow_policy: OverflowPolicy = "drop_oldest",
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._scope_id = scope_id
        self._max_entries = max_entries
        self._overflow_policy = overflow_policy
        self._buffer: deque[T] = deque()
        self._dropped = 0
        self._condition = Condition()

    def put(self, item: T) -> None:
        with self._condition:
            if len(self._buffer) >= self._max_entries:
                if self._overflow_policy == "drop_oldest":
                    self._buffer.popleft()
                    self._dropped += 1
                    self._buffer.append(item)
                    self._condition.notify_all()
                    return
                # backpressure / block: truthful refusal, never silent loss
                raise QueueFull(f"queue full for scope {self._scope_id}")
            self._buffer.append(item)
            self._condition.notify_all()

    def get(self, timeout: float | None = None) -> T | None:
        with self._condition:
            if not self._condition.wait_for(lambda: bool(self._buffer), timeout):
                return None
            return self._buffer.popleft()

    def __len__(self) -> int:
        with self._condition:
            return len(self._buffer)

    def overflow_count(self) -> int:
        with self._condition:
            return self._dropped

    def overflow_evidence(self) -> OverflowEvidence | None:
        if self._dropped == 0:
            return None
        return OverflowEvidence(
            scope_id=self._scope_id,
            policy=self._overflow_policy,
            dropped_count=self._dropped,
            first_dropped_at=None,
        )

    def clear(self) -> int:
        with self._condition:
            count = len(self._buffer)
            self._buffer.clear()
            return count


__all__ = [
    "BoundedFeedQueue",
    "OverflowEvidence",
    "OverflowPolicy",
    "QueueFull",
]
