"""Tests for VirtualClock."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest

from trishul.simulator.clock import VirtualClock, VirtualClockConfig


class TestVirtualClockConfig:
    def test_valid_config(self):
        config = VirtualClockConfig(
            start_time=datetime(2024, 1, 1, tzinfo=UTC),
            end_time=datetime(2024, 12, 31, tzinfo=UTC),
            acceleration=1000.0,
        )
        assert config.acceleration == 1000.0

    def test_invalid_acceleration(self):
        with pytest.raises(ValueError):
            VirtualClockConfig(
                start_time=datetime(2024, 1, 1, tzinfo=UTC),
                end_time=datetime(2024, 12, 31, tzinfo=UTC),
                acceleration=0,
            )

    def test_invalid_time_range(self):
        with pytest.raises(ValueError):
            VirtualClockConfig(
                start_time=datetime(2024, 12, 31, tzinfo=UTC),
                end_time=datetime(2024, 1, 1, tzinfo=UTC),
            )


class TestVirtualClock:
    def setup_method(self):
        self.config = VirtualClockConfig(
            start_time=datetime(2024, 1, 1, tzinfo=UTC),
            end_time=datetime(2024, 12, 31, tzinfo=UTC),
            acceleration=1000.0,
        )
        self.clock = VirtualClock(self.config)

    def test_initial_time(self):
        assert self.clock.current_time == self.config.start_time
        assert not self.clock.is_running

    def test_advance_to(self):
        target = datetime(2024, 6, 15, tzinfo=UTC)
        result = self.clock.advance_to(target)
        assert result is True
        assert self.clock.current_time == target

    def test_advance_to_past(self):
        target = datetime(2024, 1, 1, tzinfo=UTC)
        result = self.clock.advance_to(target)
        assert result is False  # Already at start

    def test_advance_by(self):
        self.clock.advance_by(timedelta(days=30))
        expected = datetime(2024, 1, 31, tzinfo=UTC)
        assert self.clock.current_time == expected

    def test_start_pause_resume(self):
        self.clock.start()
        assert self.clock.is_running

        self.clock.pause()
        assert self.clock.is_paused
        paused_time = self.clock.current_time

        time.sleep(0.01)  # Small real time delay
        assert self.clock.current_time == paused_time

        self.clock.resume()
        assert self.clock.is_running
        assert not self.clock.is_paused

    def test_stop(self):
        self.clock.start()
        self.clock.stop()
        assert not self.clock.is_running

    def test_reset(self):
        self.clock.advance_by(timedelta(days=100))
        self.clock.start()
        self.clock.stop()
        self.clock.reset()
        assert self.clock.current_time == self.config.start_time
        assert not self.clock.is_running

    def test_callbacks(self):
        called_times = []

        def callback(t):
            called_times.append(t)

        self.clock.register_callback(callback)
        self.clock.advance_to(datetime(2024, 6, 15, tzinfo=UTC))
        assert len(called_times) == 1
        assert called_times[0] == datetime(2024, 6, 15, tzinfo=UTC)

        self.clock.unregister_callback(callback)
        self.clock.advance_to(datetime(2024, 7, 15, tzinfo=UTC))
        assert len(called_times) == 1  # No new callback

    def test_state_dict_roundtrip(self):
        self.clock.advance_to(datetime(2024, 6, 15, tzinfo=UTC))
        state = self.clock.get_state_dict()

        restored = VirtualClock.from_state_dict(state)
        assert restored.current_time == self.clock.current_time
        assert restored.config.acceleration == self.clock.config.acceleration

    def test_accelerated_mode(self):
        # Test accelerated mode with very high acceleration for quick test
        config = VirtualClockConfig(
            start_time=datetime(2024, 1, 1, tzinfo=UTC),
            end_time=datetime(2024, 1, 1, 0, 0, 10, tzinfo=UTC),  # 10 seconds duration
            acceleration=10000.0,  # 10k x speed = 10 sim seconds per 1ms real
        )
        clock = VirtualClock(config)
        clock.start()

        start_real = time.time()
        while clock.is_running and (time.time() - start_real) < 0.1:
            clock.tick()
            time.sleep(0.001)

        # Should have advanced significantly in virtual time
        assert clock.current_time > clock.config.start_time


class TestVirtualClockContextManagers:
    def test_paused_context(self):
        config = VirtualClockConfig(
            start_time=datetime(2024, 1, 1, tzinfo=UTC),
            end_time=datetime(2024, 12, 31, tzinfo=UTC),
        )
        clock = VirtualClock(config)
        clock.start()

        with clock.paused():
            assert clock.is_paused
        assert not clock.is_paused
        assert clock.is_running

    def test_accelerated_context(self):
        config = VirtualClockConfig(
            start_time=datetime(2024, 1, 1, tzinfo=UTC),
            end_time=datetime(2024, 12, 31, tzinfo=UTC),
            acceleration=1000.0,
        )
        clock = VirtualClock(config)

        with clock.accelerated(5000.0):
            assert clock.acceleration == 5000.0
        assert clock.acceleration == 1000.0
