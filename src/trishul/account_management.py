"""Offline allocation and a bounded optional single-writer reservation queue."""

from collections import Counter
from collections.abc import Iterable
from concurrent.futures import Future
from dataclasses import dataclass
from queue import Full, Queue
from threading import Lock, Thread
from time import perf_counter_ns
from types import TracebackType
from typing import Protocol

from .contracts.decision import TradeSignal
from .contracts.identity import AccountIdentity
from .contracts.policy_integration import PolicyAdmission
from .contracts.risk import RiskRequest
from .contracts.types import canonical_bytes
from .risk_authority.eligibility import allocation_intent_id
from .risk_authority.ledger import LedgerResult, Outcome


class ReservationWriter(Protocol):
    def reserve_managed(self, request: RiskRequest) -> LedgerResult: ...


@dataclass(frozen=True, slots=True)
class Allocation:
    account: AccountIdentity
    intent_id: str
    status: Outcome
    reason: str


def allocate(
    signal: TradeSignal, requests: Iterable[RiskRequest], writer: ReservationWriter
) -> tuple[Allocation, ...]:
    """Attempt each account once in stable identity order using its own evidence."""
    signal = TradeSignal.model_validate(signal)
    ordered = sorted(requests, key=lambda request: canonical_bytes(request.session.account))
    counts = Counter(canonical_bytes(item.session.account) for item in ordered)
    allocations: list[Allocation] = []
    for request in ordered:
        account = request.session.account
        intent_id = allocation_intent_id(signal, account)
        if counts[canonical_bytes(account)] > 1:
            if not allocations or allocations[-1].account != account:
                allocations.append(Allocation(account, intent_id, "denied", "ambiguous_account"))
            continue
        if canonical_bytes(request.signal) != canonical_bytes(signal):
            allocations.append(Allocation(account, intent_id, "denied", "signal_mismatch"))
            continue
        result = writer.reserve_managed(request.model_copy(update={"intent_id": intent_id}))
        allocations.append(Allocation(account, intent_id, result.status, result.reason))
    return tuple(allocations)


class IntegratedWriter(Protocol):
    def reserve_policy(self, admission: PolicyAdmission) -> LedgerResult: ...


def allocate_policy(
    signal: TradeSignal,
    candidates: Iterable[PolicyAdmission],
    writer: IntegratedWriter,
) -> tuple[Allocation, ...]:
    pending = tuple(candidates)
    by_account = {entry.request.session.account: entry for entry in pending}

    class BoundWriter:
        def reserve_managed(self, request: RiskRequest) -> LedgerResult:
            candidate = by_account[request.session.account]
            return writer.reserve_policy(candidate.model_copy(update={"request": request}))

    return allocate(signal, (entry.request for entry in pending), BoundWriter())


@dataclass(frozen=True, slots=True)
class TimedReservation:
    result: LedgerResult
    queue_ns: int
    ledger_ns: int


@dataclass(frozen=True, slots=True)
class _Job:
    request: RiskRequest
    enqueued: int
    future: Future[TimedReservation]


class SerializedWriter:
    """One writer with bounded admission and synchronous, definitive results."""

    def __init__(self, writer: ReservationWriter, *, capacity: int) -> None:
        if type(capacity) is not int or capacity <= 0:
            raise ValueError("The queue requires a finite positive capacity")
        self._writer = writer
        self._queue: Queue[_Job | None] = Queue(maxsize=capacity)
        self._admission = Lock()
        self._closed = False
        self._thread = Thread(target=self._run, name="offline-reservation-writer")
        self._thread.start()

    def __enter__(self) -> SerializedWriter:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def reserve_managed(self, request: RiskRequest) -> LedgerResult:
        return self.timed_reserve(request).result

    def timed_reserve(self, request: RiskRequest) -> TimedReservation:
        future: Future[TimedReservation] = Future()
        with self._admission:
            if self._closed:
                return TimedReservation(LedgerResult("denied", "writer_closed"), 0, 0)
            try:
                self._queue.put_nowait(_Job(request, perf_counter_ns(), future))
            except Full:
                return TimedReservation(LedgerResult("busy", "writer_queue_full"), 0, 0)
        return future.result()

    def _run(self) -> None:
        while (job := self._queue.get()) is not None:
            start = perf_counter_ns()
            try:
                result = self._writer.reserve_managed(job.request)
            except Exception:
                result = LedgerResult("unknown", "writer_failed")
            job.future.set_result(
                TimedReservation(result, start - job.enqueued, perf_counter_ns() - start)
            )

    def close(self) -> None:
        with self._admission:
            first_close = not self._closed
            self._closed = True
        if first_close:
            self._queue.put(None)
        self._thread.join()
