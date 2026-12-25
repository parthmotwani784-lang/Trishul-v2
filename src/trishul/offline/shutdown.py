"""Safe shutdown coordination for the TRISHUL V2 offline launcher.

Reuses existing lifecycle mechanisms:
  - OfflineRuntime.stop_intake() to stop new admissions (preserves the
    separately authorized protective exit path).
  - ResearchWorker.stop() for bounded child-process termination.
  - FixtureObserver.finish_notifications() + stop() for bounded drain.

Does not close broker positions, does not terminate unrelated processes,
does not implement new financial or protection policies.
"""

from __future__ import annotations

import asyncio
from types import TracebackType
from typing import Any, Optional


# Bitmask exit codes (consistent with offline/__main__.py):
#   bit 1 = execution (denied or unresolved)
#   bit 2 = auxiliary (failed or pending services)
#   bit 4 = monitor (monitor failure)
BIT_EXECUTION = 1
BIT_AUXILIARY = 2
BIT_MONITOR = 4


async def _stop_research(research: Any) -> int:
    """Stop a ResearchWorker with terminate -> kill fallback (5s timeout).

    Returns BIT_AUXILIARY on failure, 0 on success.
    """
    if research is None:
        return 0
    try:
        await research.stop()
        return 0
    except TimeoutError:
        return BIT_AUXILIARY
    except Exception:
        return BIT_AUXILIARY


async def _drain_notifications(observer: Any) -> int:
    """Bounded notification drain via FixtureObserver.finish_notifications().

    Returns BIT_AUXILIARY on failure, 0 on success.
    """
    if observer is None:
        return 0
    try:
        await observer.finish_notifications()
        return 0
    except Exception:
        return BIT_AUXILIARY


async def _stop_observer(observer: Any) -> int:
    """Stop FixtureObserver (closes SQLite reader, stops manager).

    Returns BIT_AUXILIARY on failure, 0 on success.
    """
    if observer is None:
        return 0
    try:
        await observer.stop()
        return 0
    except Exception:
        return BIT_AUXILIARY


async def _stop_dashboard(server: Any, thread: Any) -> int:
    """Stop the loopback dashboard server and join its thread (5s timeout).

    Returns BIT_AUXILIARY on failure, 0 on success.
    """
    if server is None or thread is None:
        return 0
    if not thread.is_alive():
        try:
            server.server_close()
        except Exception:
            return BIT_AUXILIARY
        return 0
    try:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        return 0
    except Exception:
        try:
            server.server_close()
        except Exception:
            pass
        return BIT_AUXILIARY


async def shutdown_sequence(
    runtime: Any,
    observer: Optional[Any] = None,
    research: Optional[Any] = None,
    server: Optional[Any] = None,
    thread: Optional[Any] = None,
) -> int:
    """Coordinate safe shutdown of the offline launcher.

    Order:
      1. Stop new admissions (runtime.stop_intake()).
      2. Stop owned research worker (bounded terminate/kill).
      3. Drain notifications (bounded).
      4. Stop observer.
      5. Stop dashboard server + join thread (bounded).

    Returns a bitmask of exit-code contributions:
      bit 1 = execution, bit 2 = auxiliary, bit 4 = monitor.

    Does not close broker positions, does not terminate unrelated
    processes, does not implement new financial policies.
    """
    code = 0

    # 1. Stop new admissions while preserving protective obligations.
    if runtime is not None:
        try:
            runtime.stop_intake()
        except Exception:
            code |= BIT_EXECUTION

    # 2. Stop owned research worker safely.
    code |= await _stop_research(research)

    # 3. Bounded notification drain.
    code |= await _drain_notifications(observer)

    # 4. Stop observer.
    code |= await _stop_observer(observer)

    # 5. Stop dashboard server + join thread.
    code |= await _stop_dashboard(server, thread)

    return code
