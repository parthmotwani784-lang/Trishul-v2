"""Disposable offline coordinator for a proposed rolling-capacity supervisor.

The coordinator does not install a guard, own an admission path, or make
claims about broker state. Callers provide independently verified snapshots,
monitor operations and recovery operations. A missing or failed check keeps
new admissions disabled. Protective work is never disabled by this module.
"""

from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class Snapshot:
    occupied: tuple[str, ...]
    pending: tuple[str, ...]
    intact: bool


@dataclass(frozen=True)
class Cycle:
    admission_ready: bool
    monitored: tuple[str, ...]
    failed_monitoring: tuple[str, ...]
    recovered: tuple[str, ...]
    unresolved: tuple[str, ...]
    reason: str


class OfflineSupervisor:
    """Run one bounded, single-process test cycle; no background threads."""

    def __init__(
        self,
        snapshot: Callable[[], Snapshot],
        monitor: Callable[[str], bool],
        recover: Callable[[str], str],
        is_abandoned: Callable[[str], bool],
    ) -> None:
        self._snapshot = snapshot
        self._monitor = monitor
        self._recover = recover
        self._is_abandoned = is_abandoned
        self._cycle_lock = Lock()

    def cycle(self) -> Cycle:
        if not self._cycle_lock.acquire(blocking=False):
            return Cycle(False, (), (), (), (), "cycle_in_progress")
        try:
            try:
                before = self._snapshot()
            except Exception:
                return Cycle(False, (), (), (), (), "snapshot_unavailable")
            if not before.intact or len(set(before.occupied)) != len(before.occupied):
                return Cycle(False, (), (), (), (), "snapshot_invalid")
            if len(set(before.pending)) != len(before.pending):
                return Cycle(False, (), (), (), (), "snapshot_invalid")
            monitored = []
            failed = []
            for account in before.occupied:
                try:
                    ok = self._monitor(account)
                except Exception:
                    ok = False
                (monitored if ok is True else failed).append(account)
            recovered = []
            unresolved = []
            for claim in before.pending:
                try:
                    if self._is_abandoned(claim) is not True:
                        unresolved.append(claim)
                        continue
                    outcome = self._recover(claim)
                except Exception:
                    unresolved.append(claim)
                    continue
                if outcome in {"absent", "replayed"}:
                    recovered.append(claim)
                else:
                    unresolved.append(claim)
            try:
                after = self._snapshot()
            except Exception:
                return Cycle(False, tuple(monitored), tuple(failed), tuple(recovered),
                             tuple(unresolved), "snapshot_unavailable")
            if not after.intact or len(set(after.occupied)) != len(after.occupied):
                return Cycle(False, tuple(monitored), tuple(failed), tuple(recovered),
                             tuple(unresolved), "snapshot_invalid")
            if set(after.occupied) - set(monitored) or after.pending or failed or unresolved:
                return Cycle(False, tuple(monitored), tuple(failed), tuple(recovered),
                             tuple(unresolved), "reconciliation_or_monitoring_pending")
            if len(after.occupied) >= 10:
                return Cycle(False, tuple(monitored), (), tuple(recovered), (), "capacity_full")
            return Cycle(True, tuple(monitored), (), tuple(recovered), (), "cycle_complete")
        finally:
            self._cycle_lock.release()
