"""Bounded per-account scheduling for offline Guardian updates and protection."""

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError, wait
from threading import RLock
from typing import Literal

from ..contracts.guardian import GuardianObservation
from ..contracts.identity import AccountIdentity, SessionIdentity
from ..contracts.rule_evidence import record_digest
from .guardian import GuardianLedger
from .guardian_adapter import FakeProtectiveAdapter
from .ledger import LedgerResult

Lane = Literal["monitor", "protective"]


class GuardianScheduler:
    def __init__(self, ledger: GuardianLedger, *, workers: int, capacity: int) -> None:
        if (
            type(workers) is not int
            or type(capacity) is not int
            or not 1 <= workers <= capacity <= 128
        ):
            raise ValueError("Expected bounded Guardian workers and capacity")
        self._ledger = ledger
        self._workers = {
            "monitor": ThreadPoolExecutor(max_workers=workers, thread_name_prefix="guardian"),
            "protective": ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="protective-fixture"
            ),
        }
        self._capacity = {"monitor": capacity, "protective": min(capacity, 32)}
        self._pending: dict[tuple[Lane, str], Future[LedgerResult]] = {}
        self._lock = RLock()
        self._closed = False

    @staticmethod
    def _bounded(timeout: float) -> None:
        if not 0 < timeout <= 5:
            raise ValueError("Guardian waits must be positive and at most five seconds")

    def _enqueue(
        self,
        lane: Lane,
        account: AccountIdentity,
        action: Callable[[], LedgerResult],
        timeout: float,
    ) -> LedgerResult:
        self._bounded(timeout)
        key = lane, record_digest(account)
        with self._lock:
            if self._closed:
                return LedgerResult("denied", "guardian_scheduler_closed")
            if (
                key in self._pending
                or sum(label == lane for label, _ in self._pending) >= self._capacity[lane]
            ):
                return LedgerResult("busy", "guardian_scheduler_backpressure")
            future = self._workers[lane].submit(action)
            self._pending[key] = future

            def complete(_: Future[LedgerResult]) -> None:
                with self._lock:
                    self._pending.pop(key, None)

            future.add_done_callback(complete)
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            if future.cancel():
                return LedgerResult("busy", "guardian_scheduler_queue_expired")
            return LedgerResult("unknown", "guardian_started_result_unknown")
        except Exception:
            return LedgerResult("unknown", "guardian_scheduler_worker_uncertain")

    def observe(self, item: GuardianObservation, *, timeout: float = 2) -> LedgerResult:
        return self._enqueue(
            "monitor", item.session.account, lambda: self._ledger.observe_guardian(item), timeout
        )

    def expire(self, session: SessionIdentity, *, timeout: float = 2) -> LedgerResult:
        return self._enqueue(
            "monitor", session.account, lambda: self._ledger.expire_guardian(session), timeout
        )

    def protect(
        self,
        session: SessionIdentity,
        request_id: str,
        adapter: FakeProtectiveAdapter,
        *,
        timeout: float = 2,
    ) -> LedgerResult:
        return self._enqueue(
            "protective",
            session.account,
            lambda: self._ledger.step_protection(session, request_id, adapter),
            timeout,
        )

    def close(self, *, timeout: float = 2) -> bool:
        self._bounded(timeout)
        with self._lock:
            self._closed = True
            futures = tuple(self._pending.values())
        for executor in self._workers.values():
            executor.shutdown(wait=False, cancel_futures=True)
        _, pending = wait(futures, timeout=timeout)
        return not pending
