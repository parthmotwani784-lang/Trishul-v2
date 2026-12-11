from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from trishul.ports.clock import Clock


@dataclass(frozen=True)
class FixtureClock:
    instant: datetime
    ticks: int

    def now_utc(self) -> datetime:
        return self.instant

    def monotonic_ns(self) -> int:
        return self.ticks


def test_wall_clock_adjustment_does_not_change_monotonic_duration() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    before: Clock = FixtureClock(start, 50)
    after: Clock = FixtureClock(start - timedelta(seconds=1), 72)
    assert after.now_utc() < before.now_utc()
    assert after.monotonic_ns() - before.monotonic_ns() == 22
