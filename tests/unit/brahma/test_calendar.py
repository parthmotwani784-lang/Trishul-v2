"""Behavioral tests for MarketCalendar (B3, B-D10).

Market-calendar implementation is deferred pending approved evidence; the
state is unknown -- never verified closed or verified open.
"""

from __future__ import annotations

from trishul.brahma.calendar import MarketCalendar


def test_calendar_unknown_without_approved_evidence():
    calendar = MarketCalendar()
    assert calendar.state() == "unknown"


__all__ = ["test_calendar_unknown_without_approved_evidence"]
