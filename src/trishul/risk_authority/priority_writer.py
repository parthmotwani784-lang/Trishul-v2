"""Opt-in offline writer evaluation with a bounded reserved protection queue."""

from collections import deque
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, TimeoutError
from dataclasses import dataclass, replace
from threading import Condition, Event, Lock, Thread
from time import perf_counter_ns

from ..contracts.guardian import GuardianObservation
from ..contracts.identity import SessionIdentity
from ..contracts.policy_integration import PolicyAdmission
from .continuous_state import ContinuousRisk
from .guardian import GuardianLedger
from .guardian_adapter import FakeProtectiveAdapter
from .ledger import LedgerResult, _account_key
from .prepared_accounts import _PreparedBatch


@dataclass(frozen=True, slots=True)
class QueuedOutcome:
    result: LedgerResult
    queue_ns: int | None
    operation_ns: int | None
    batch: tuple[LedgerResult, ...] = ()
    completed_ns: int | None = None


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
    """Prioritize protection while allowing one regular job per eight protective jobs."""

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
        self._protective_streak = 0
        self._wave_lock = Lock()
        self._uncertain_wave: tuple[PolicyAdmission, Event] | None = None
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

    def reserve_wave(
        self,
        coordinator: ContinuousRisk,
        admissions: tuple[PolicyAdmission, ...],
        *,
        timeout: float = 2,
    ) -> tuple[QueuedOutcome, ...]:
        """Serialize independent commits, allowing protection between accounts."""
        count = len(admissions)
        if not 1 <= count <= 100:
            return (
                QueuedOutcome(LedgerResult("denied", "invalid_policy_batch_size"), None, None),
            ) * count
        try:
            checked = tuple(PolicyAdmission.model_validate(item) for item in admissions)
            keys = tuple(_account_key(item.request.session.account) for item in checked)
        except ValueError, OverflowError:
            return (
                QueuedOutcome(LedgerResult("denied", "invalid_policy_admission"), None, None),
            ) * count
        if coordinator._ledger is not self._ledger:
            return (
                QueuedOutcome(LedgerResult("denied", "writer_ledger_mismatch"), None, None),
            ) * count
        if len(set(keys)) != count:
            return (
                QueuedOutcome(LedgerResult("denied", "duplicate_policy_batch_account"), None, None),
            ) * count
        if not self._wave_lock.acquire(blocking=False):
            return (QueuedOutcome(LedgerResult("busy", "risk_wave_busy"), None, None),) * count
        try:
            if self._uncertain_wave is not None:
                return (
                    QueuedOutcome(LedgerResult("busy", "risk_reconciliation_required"), None, None),
                ) * count
            portfolios = self._ledger._account_portfolios(keys)
            if portfolios is None:
                return (
                    QueuedOutcome(
                        LedgerResult("busy", "independent_order_unavailable"), None, None
                    ),
                ) * count
            order = sorted(range(count), key=lambda i: (portfolios[i] or "", keys[i]))
            outcomes: dict[int, QueuedOutcome] = {}
            uncertain = False
            for index in order:
                if uncertain:
                    outcomes[index] = QueuedOutcome(
                        LedgerResult("busy", "prior_commit_uncertain"),
                        None,
                        None,
                        completed_ns=perf_counter_ns(),
                    )
                    continue
                completed = Event()

                def commit(
                    item: PolicyAdmission = checked[index], finished: Event = completed
                ) -> LedgerResult:
                    try:
                        return coordinator.reserve((item,))[0]
                    finally:
                        finished.set()

                outcome = self._submit(commit, protective=False, timeout=timeout)
                if outcome.completed_ns is None:
                    outcome = replace(outcome, completed_ns=perf_counter_ns())
                outcomes[index] = outcome
                if outcome.result.status == "unknown":
                    self._uncertain_wave = checked[index], completed
                    uncertain = True
            return tuple(outcomes[index] for index in range(count))
        finally:
            self._wave_lock.release()

    def reconcile_wave(
        self, coordinator: ContinuousRisk, admission: PolicyAdmission
    ) -> LedgerResult:
        """Resolve a timed-out wave only after the running writer has stopped."""
        try:
            admission = PolicyAdmission.model_validate(admission)
        except ValueError:
            return LedgerResult("denied", "invalid_policy_admission")
        if not self._wave_lock.acquire(blocking=False):
            return LedgerResult("busy", "risk_wave_busy")
        try:
            if coordinator._ledger is not self._ledger:
                return LedgerResult("denied", "writer_ledger_mismatch")
            if self._uncertain_wave is None or self._uncertain_wave[0] != admission:
                return LedgerResult("denied", "reconciliation_request_mismatch")
            if not self._uncertain_wave[1].is_set():
                return LedgerResult("busy", "priority_operation_running")
            result = (
                coordinator.reconcile(admission)
                if coordinator._uncertain_request is not None
                else self._ledger.reconcile(admission.request)
            )
            if result.status in {"replayed", "absent"}:
                self._uncertain_wave = None
            return result
        finally:
            self._wave_lock.release()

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
                if self._work[1] and (not self._work[0] or self._protective_streak < 8):
                    queue = self._work[1]
                    self._protective_streak = min(self._protective_streak + 1, 8)
                else:
                    queue = self._work[0]
                    self._protective_streak = 0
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
                        perf_counter_ns(),
                    )
                )
            else:
                job.future.set_result(
                    QueuedOutcome(
                        result, start - job.enqueued, duration, completed_ns=perf_counter_ns()
                    )
                )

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
