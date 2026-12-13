"""Opt-in offline writer evaluation with a bounded reserved protection queue."""

from collections import deque
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, TimeoutError
from dataclasses import dataclass
from threading import Condition, Thread
from time import perf_counter_ns

from ..contracts.guardian import GuardianObservation
from ..contracts.identity import SessionIdentity
from ..contracts.policy_integration import PolicyAdmission
from .guardian import GuardianLedger
from .guardian_adapter import FakeProtectiveAdapter
from .ledger import LedgerResult
from .prepared_accounts import _PreparedBatch


@dataclass(frozen=True, slots=True)
class QueuedOutcome:
    result: LedgerResult
    queue_ns: int | None
    operation_ns: int | None
    batch: tuple[LedgerResult, ...] = ()


@dataclass(frozen=True, slots=True)
class QueuedBatch:
    results: tuple[LedgerResult, ...]
    queue_ns: int | None
    operation_ns: int | None


@dataclass(frozen=True, slots=True)
class _Work:
    action: Callable[[], LedgerResult | tuple[LedgerResult, ...]]
    enqueued: int
    expires: int
    future: Future[QueuedOutcome]


class PriorityGuardianWriter:
    """Protective requests run first between calls. Active calls keep the writer."""

    def __init__(self, ledger: GuardianLedger, *, regular: int, protective: int) -> None:
        if (
            type(regular) is not int
            or type(protective) is not int
            or not (1 <= regular <= 128 and 1 <= protective <= 32)
        ):
            raise ValueError("Expected finite regular and protective capacity")
        self._ledger = ledger
        self._capacity = (regular, protective)
        self._work: tuple[deque[_Work], deque[_Work]] = (deque(), deque())
        self._monitor = Condition()
        self._closed = False
        self._worker = Thread(target=self._run, daemon=True, name="guardian-priority-fixture")
        self._worker.start()

    def _submit(
        self,
        action: Callable[[], LedgerResult | tuple[LedgerResult, ...]],
        *,
        protective: bool,
        timeout: float,
        batch_size: int | None = None,
    ) -> QueuedOutcome:
        if not 0 < timeout <= (60 if batch_size is not None else 5):
            raise ValueError("Invalid bounded writer deadline")
        offered = perf_counter_ns()
        deadline = offered + int(timeout * 1_000_000_000)
        job = _Work(action, offered, deadline, Future())
        lane = int(protective)
        with self._monitor:
            if self._closed:
                return QueuedOutcome(LedgerResult("denied", "priority_writer_closed"), None, None)
            if len(self._work[lane]) >= self._capacity[lane]:
                return QueuedOutcome(LedgerResult("busy", "priority_lane_full"), None, None)
            self._work[lane].append(job)
            self._monitor.notify()
        try:
            return job.future.result(timeout=max(0, (deadline - perf_counter_ns()) / 1_000_000_000))
        except CancelledError:
            return QueuedOutcome(LedgerResult("busy", "priority_queued_cancelled"), None, None)
        except TimeoutError:
            if job.future.cancel():
                return QueuedOutcome(LedgerResult("busy", "priority_queued_expired"), None, None)
            if job.future.done():
                return job.future.result(timeout=0)
            return QueuedOutcome(
                LedgerResult("unknown", "priority_started_result_unknown"), None, None
            )

    def reserve(self, item: PolicyAdmission, *, timeout: float = 2) -> QueuedOutcome:
        return self._submit(
            lambda: self._ledger.reserve_policy(item), protective=False, timeout=timeout
        )

    def reserve_batch(self, batch: _PreparedBatch, *, timeout: float = 5) -> QueuedBatch:
        outcome = self._submit(
            batch.commit, protective=False, timeout=timeout, batch_size=batch.size
        )
        return QueuedBatch(
            outcome.batch or (outcome.result,) * batch.size,
            outcome.queue_ns,
            outcome.operation_ns,
        )

    def observe(self, item: GuardianObservation, *, timeout: float = 2) -> QueuedOutcome:
        return self._submit(
            lambda: self._ledger.observe_guardian(item), protective=False, timeout=timeout
        )

    def protect(
        self,
        session: SessionIdentity,
        request: str,
        adapter: FakeProtectiveAdapter,
        *,
        timeout: float = 2,
    ) -> QueuedOutcome:
        return self._submit(
            lambda: self._ledger.step_protection(session, request, adapter),
            protective=True,
            timeout=timeout,
        )

    def _run(self) -> None:
        while True:
            with self._monitor:
                self._monitor.wait_for(lambda: self._closed or any(self._work))
                if self._closed:
                    return
                queue = self._work[1] or self._work[0]
                job = queue.popleft()
            if not job.future.set_running_or_notify_cancel():
                continue
            start = perf_counter_ns()
            result: LedgerResult | tuple[LedgerResult, ...]
            if start >= job.expires:
                result = LedgerResult("busy", "priority_queued_expired")
            else:
                try:
                    result = job.action()
                except Exception:
                    result = LedgerResult("unknown", "priority_worker_uncertain")
            duration = perf_counter_ns() - start
            if isinstance(result, tuple):
                job.future.set_result(
                    QueuedOutcome(
                        LedgerResult("committed", "batch_completed"),
                        start - job.enqueued,
                        duration,
                        result,
                    )
                )
            else:
                job.future.set_result(QueuedOutcome(result, start - job.enqueued, duration))

    def close(self, *, timeout: float = 2) -> bool:
        if not 0 < timeout <= 5:
            raise ValueError("Expected a bounded positive shutdown wait")
        with self._monitor:
            self._closed = True
            for queue in self._work:
                while queue:
                    queue.popleft().future.cancel()
            self._monitor.notify_all()
        self._worker.join(timeout)
        return not self._worker.is_alive()
