"""Injected clock boundary for deterministic consumers."""

from typing import Protocol

from ..contracts.types import Counter, UtcTime


class Clock(Protocol):
    def now_utc(self) -> UtcTime:
        """Return aware UTC wall time for timestamps and lifetimes."""
        ...

    def monotonic_ns(self) -> Counter:
        """Return elapsed-clock ticks meaningful only within the same clock domain."""
        ...
