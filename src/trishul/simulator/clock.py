"""Virtual clock implementation for deterministic historical replay.

The VirtualClock replaces real-time with simulated time, enabling accelerated
replay, pause/resume, and deterministic checkpoint recovery.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any

from trishul.contracts.types import Counter, UtcTime
from trishul.ports.clock import Clock


class _RealTimeClock:
    """Simple real-time clock implementation for measuring acceleration."""

    def now_utc(self) -> UtcTime:
        return datetime.now(UTC)

    def monotonic_ns(self) -> Counter:
        # Use time.monotonic_ns if available, otherwise fallback
        try:
            import time

            return time.monotonic_ns()
        except AttributeError:
            return int(datetime.now(UTC).timestamp() * 1_000_000_000)


@dataclass(frozen=True, slots=True)
class VirtualClockConfig:
    """Configuration for virtual clock behavior."""

    start_time: datetime
    end_time: datetime
    acceleration: float = 1000.0  # Simulated seconds per real second
    initial_time: datetime | None = None

    def __post_init__(self) -> None:
        if self.start_time.tzinfo is None or self.end_time.tzinfo is None:
            raise ValueError("Start and end times must be timezone-aware (UTC)")
        if self.start_time >= self.end_time:
            raise ValueError("Start time must be before end time")
        if self.acceleration <= 0:
            raise ValueError("Acceleration must be positive")
        if self.initial_time is not None:
            if self.initial_time < self.start_time or self.initial_time > self.end_time:
                raise ValueError("Initial time must be within [start_time, end_time]")


@dataclass(slots=True)
class _ClockState:
    """Mutable clock state (protected by lock)."""

    current_time: datetime
    is_running: bool = False
    is_paused: bool = False
    real_start_time: datetime | None = None
    virtual_at_real_start: datetime | None = None
    pause_start: datetime | None = None
    total_paused_duration: timedelta = timedelta(0)
    callbacks: list[Callable[[datetime], None]] = field(default_factory=list)


class VirtualClock(Clock):
    """Virtual clock for deterministic historical replay.

    Features:
    - Configurable time acceleration (simulated time / real time)
    - Pause/resume with exact virtual time preservation
    - Deterministic advancement for testing
    - Callback notification on time changes
    - Checkpoint/restore support
    """

    def __init__(self, config: VirtualClockConfig) -> None:
        self._config = config
        self._state = _ClockState(
            current_time=config.initial_time or config.start_time,
        )
        self._lock = Lock()
        self._real_clock = _RealTimeClock()  # Real-time clock for measuring acceleration

    def now_utc(self) -> UtcTime:
        """Return the current virtual time (Clock protocol)."""
        return self.current_time

    def monotonic_ns(self) -> Counter:
        """Return monotonic ticks within the virtual clock domain (Clock protocol)."""
        with self._lock:
            return int(self._state.current_time.timestamp() * 1_000_000_000)

    @property
    def config(self) -> VirtualClockConfig:
        return self._config

    @property
    def current_time(self) -> datetime:
        """Get current virtual time (thread-safe)."""
        with self._lock:
            return self._state.current_time

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._state.is_running and not self._state.is_paused

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return self._state.is_paused

    @property
    def start_time(self) -> datetime:
        return self._config.start_time

    @property
    def end_time(self) -> datetime:
        return self._config.end_time

    @property
    def acceleration(self) -> float:
        return self._config.acceleration

    def now(self) -> datetime:
        """ClockProtocol implementation: return current virtual time."""
        return self.current_time

    def utc_now(self) -> datetime:
        """ClockProtocol implementation: return current virtual time in UTC."""
        t = self.current_time
        if t.tzinfo is None:
            return t.replace(tzinfo=UTC)
        return t.astimezone(UTC)

    def advance_to(self, target: datetime) -> bool:
        """Advance virtual time to target (deterministic, no acceleration).

        Args:
            target: Target virtual time (must be >= current time)

        Returns:
            True if advanced, False if target <= current time
        """
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)

        with self._lock:
            if target <= self._state.current_time:
                return False
            if target > self._config.end_time:
                target = self._config.end_time

            self._state.current_time = target
            self._notify_callbacks(target)

            return True

    def advance_by(self, delta: timedelta) -> bool:
        """Advance virtual time by a fixed delta (deterministic)."""
        return self.advance_to(self._state.current_time + delta)

    def start(self) -> None:
        """Start accelerated virtual time progression."""
        with self._lock:
            if self._state.is_running and not self._state.is_paused:
                return

            real_now = self._real_clock.now_utc()
            if self._state.is_paused:
                # Resume from pause
                pause_duration = real_now - (self._state.pause_start or real_now)
                self._state.total_paused_duration += pause_duration
                self._state.pause_start = None
            else:
                # Fresh start
                self._state.real_start_time = real_now
                self._state.virtual_at_real_start = self._state.current_time
                self._state.total_paused_duration = timedelta(0)

            self._state.is_running = True
            self._state.is_paused = False

    def pause(self) -> None:
        """Pause virtual time progression."""
        with self._lock:
            if not self._state.is_running or self._state.is_paused:
                return

            self._state.pause_start = self._real_clock.now_utc()
            self._state.is_paused = True

    def resume(self) -> None:
        """Resume from pause (alias for start when paused)."""
        self.start()

    def stop(self) -> None:
        """Stop virtual time progression entirely."""
        with self._lock:
            if not self._state.is_running:
                return

            if self._state.is_paused:
                self._state.pause_start = None
            else:
                real_now = self._real_clock.now_utc()
                pause_duration = real_now - (self._state.real_start_time or real_now)
                self._state.total_paused_duration += pause_duration

            self._state.is_running = False
            self._state.is_paused = False
            self._state.real_start_time = None
            self._state.virtual_at_real_start = None

    def reset(self) -> None:
        """Reset clock to initial configuration."""
        with self._lock:
            self._state.current_time = self._config.initial_time or self._config.start_time
            self._state.is_running = False
            self._state.is_paused = False
            self._state.real_start_time = None
            self._state.virtual_at_real_start = None
            self._state.pause_start = None
            self._state.total_paused_duration = timedelta(0)

    def set_acceleration(self, acceleration: float) -> None:
        """Change acceleration factor (takes effect on next resume)."""
        if acceleration <= 0:
            raise ValueError("Acceleration must be positive")
        with self._lock:
            self._config = VirtualClockConfig(
                start_time=self._config.start_time,
                end_time=self._config.end_time,
                acceleration=acceleration,
                initial_time=self._config.initial_time,
            )

    def register_callback(self, callback: Callable[[datetime], None]) -> None:
        """Register a callback for virtual time changes."""
        with self._lock:
            self._state.callbacks.append(callback)

    def unregister_callback(self, callback: Callable[[datetime], None]) -> bool:
        """Unregister a callback. Returns True if found and removed."""
        with self._lock:
            try:
                self._state.callbacks.remove(callback)
                return True
            except ValueError:
                return False

    def _notify_callbacks(self, time: datetime) -> None:
        """Notify all registered callbacks (caller must hold lock)."""
        for callback in self._state.callbacks:
            try:
                callback(time)
            except Exception:
                # Callbacks must not crash the clock
                pass

    def tick(self) -> datetime:
        """Advance virtual time based on real elapsed time (for accelerated mode).

        Call this periodically from the replay loop to drive virtual time forward.
        Returns the new virtual time.
        """
        with self._lock:
            if not self._state.is_running or self._state.is_paused:
                return self._state.current_time

            real_now = self._real_clock.now_utc()
            real_elapsed = real_now - (self._state.real_start_time or real_now)
            real_elapsed -= self._state.total_paused_duration

            virtual_elapsed = timedelta(
                seconds=real_elapsed.total_seconds() * self._config.acceleration
            )
            target = (
                self._state.virtual_at_real_start or self._config.start_time
            ) + virtual_elapsed

            if target >= self._config.end_time:
                target = self._config.end_time
                self._state.is_running = False

            if target > self._state.current_time:
                self._state.current_time = target
                self._notify_callbacks(target)

            return self._state.current_time

    def get_state_dict(self) -> dict[str, Any]:
        """Get serializable clock state for checkpointing."""
        with self._lock:
            return {
                "current_time": self._state.current_time.isoformat(),
                "is_running": self._state.is_running,
                "is_paused": self._state.is_paused,
                "real_start_time": self._state.real_start_time.isoformat()
                if self._state.real_start_time
                else None,
                "virtual_at_real_start": self._state.virtual_at_real_start.isoformat()
                if self._state.virtual_at_real_start
                else None,
                "total_paused_seconds": self._state.total_paused_duration.total_seconds(),
                "config": {
                    "start_time": self._config.start_time.isoformat(),
                    "end_time": self._config.end_time.isoformat(),
                    "acceleration": self._config.acceleration,
                    "initial_time": self._config.initial_time.isoformat()
                    if self._config.initial_time
                    else None,
                },
            }

    @classmethod
    def from_state_dict(cls, state: dict[str, Any]) -> VirtualClock:
        """Restore clock from checkpoint state."""
        config = VirtualClockConfig(
            start_time=datetime.fromisoformat(state["config"]["start_time"]),
            end_time=datetime.fromisoformat(state["config"]["end_time"]),
            acceleration=state["config"]["acceleration"],
            initial_time=datetime.fromisoformat(state["config"]["initial_time"])
            if state["config"]["initial_time"]
            else None,
        )
        clock = cls(config)
        with clock._lock:
            clock._state.current_time = datetime.fromisoformat(state["current_time"])
            clock._state.is_running = state["is_running"]
            clock._state.is_paused = state["is_paused"]
            clock._state.real_start_time = (
                datetime.fromisoformat(state["real_start_time"])
                if state["real_start_time"]
                else None
            )
            clock._state.virtual_at_real_start = (
                datetime.fromisoformat(state["virtual_at_real_start"])
                if state["virtual_at_real_start"]
                else None
            )
            clock._state.total_paused_duration = timedelta(seconds=state["total_paused_seconds"])
        return clock

    @contextmanager
    def paused(self) -> Generator[None]:
        """Context manager for temporary pause."""
        self.pause()
        try:
            yield
        finally:
            self.resume()

    @contextmanager
    def accelerated(self, acceleration: float) -> Generator[None]:
        """Context manager for temporary acceleration change."""
        old = self._config.acceleration
        self.set_acceleration(acceleration)
        try:
            yield
        finally:
            self.set_acceleration(old)
