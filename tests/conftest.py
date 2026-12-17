"""Shared test configuration for Notification System tests."""

from datetime import UTC, datetime

import pytest

from trishul.ports.clock import Clock


class MockClock(Clock):
    """Mock clock for deterministic testing."""

    def __init__(self, start_time: datetime = None):
        self._time = start_time or datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        self._monotonic = 0

    def now_utc(self):
        return self._time

    def monotonic_ns(self) -> int:
        self._monotonic += 1_000_000
        return self._monotonic

    def advance(self, seconds: float):
        from datetime import timedelta

        self._time += timedelta(seconds=seconds)


@pytest.fixture
def mock_clock():
    return MockClock()


@pytest.fixture
def fixture_utc():
    return datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def fixture_account_id():
    return "fixture-account"


@pytest.fixture
def fixture_firm_id():
    return "fixture-firm"


@pytest.fixture
def fixture_strategy_id():
    return "fixture-strategy"
