"""Market-calendar evidence, deferred pending approved evidence (B-D10).

Without approved calendar evidence the market state is ``unknown`` -- never
verified closed or verified open. BRAHMA does not fabricate a calendar.
"""

from __future__ import annotations

from typing import Literal

CalendarState = Literal["unknown"]


class MarketCalendar:
    """Calendar availability evidence.

    BRAHMA-approved calendar evidence does not exist in B1-B6 scope, so every
    query reports unknown. This is a deliberate design decision, not a gap to
    paper over with a fabricated schedule.
    """

    def state(self) -> CalendarState:
        return "unknown"


__all__ = [
    "CalendarState",
    "MarketCalendar",
]
