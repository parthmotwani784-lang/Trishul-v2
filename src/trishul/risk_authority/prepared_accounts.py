"""Bounded offline preparation for the co-located Guardian ledger."""

from __future__ import annotations

from collections import OrderedDict
from threading import Lock

from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import PolicyAdmission
from .authorization import PreparedAdmission
from .guardian import GuardianLedger
from .ledger import LedgerResult, _account_key
from .policy_ledger import _ReadyAccount


class PreparedAccounts:
    """Keep one immutable, rebuildable projection per cached account.

    The caller refreshes after durable input changes. A missed refresh can reduce
    availability; current ledger versions still control authorization.
    """

    def __init__(self, ledger: GuardianLedger, *, capacity: int = 100, lanes: int = 4) -> None:
        if type(capacity) is not int or not 1 <= capacity <= 100:
            raise ValueError("Invalid prepared account capacity")
        if type(lanes) is not int or not 1 <= lanes <= 8:
            raise ValueError("Invalid prepared account lane count")
        self._ledger = ledger
        self._capacity = capacity
        self._lanes = tuple(Lock() for _ in range(lanes))
        self._states: OrderedDict[str, _ReadyAccount] = OrderedDict()
        self._lock = Lock()

    def refresh(self, account: AccountIdentity) -> bool:
        key = _account_key(account)
        lane = self._lanes[int(key[:8], 16) % len(self._lanes)]
        if not lane.acquire(blocking=False):
            return False
        try:
            with self._lock:
                self._states.pop(key, None)
            state = self._ledger._prepare_account(account)
            if state is None:
                return False
            with self._lock:
                self._states[key] = state
                if len(self._states) > self._capacity:
                    self._states.popitem(last=False)
            return True
        finally:
            lane.release()

    def discard(self, account: AccountIdentity) -> None:
        """Forget derived state after a durable mutation or uncertain result."""
        with self._lock:
            self._states.pop(_account_key(account), None)

    def current(self, account: AccountIdentity) -> _ReadyAccount | None:
        with self._lock:
            state = self._states.get(_account_key(account))
        if state is None or not self._ledger._ready_current(account, state):
            return None
        return state

    def prepare(self, admissions: tuple[PolicyAdmission, ...]) -> _PreparedBatch:
        if not 1 <= len(admissions) <= 100:
            return _PreparedBatch.refuse(len(admissions), "invalid_policy_batch_size")
        try:
            checked = tuple(PolicyAdmission.model_validate(item) for item in admissions)
        except ValueError:
            return _PreparedBatch.refuse(len(admissions), "invalid_policy_admission")
        keys = tuple(_account_key(item.request.session.account) for item in checked)
        if len(set(keys)) != len(keys):
            return _PreparedBatch.refuse(len(admissions), "duplicate_policy_batch_account")
        with self._lock:
            states = tuple(self._states.get(key) for key in keys)
        plans = tuple(
            self._ledger._prepare_from_account(item, state) if state is not None else None
            for item, state in zip(checked, states, strict=True)
        )
        return _PreparedBatch(
            self._ledger, checked, keys, plans, (), tuple(state is not None for state in states)
        )

    def reserve(self, admission: PolicyAdmission) -> LedgerResult:
        batch = self.prepare((admission,))
        if not batch._checked:
            return batch.commit()[0]
        item = batch._checked[0]
        return self._ledger._reserve(
            item.request,
            require_managed=True,
            admission=item,
            prepared=batch._plans[0],
            require_preflight=not (batch._ready[0] and batch._plans[0] is None),
            diagnose_missing=not batch._ready[0],
        )

    def reserve_independent(
        self, admissions: tuple[PolicyAdmission, ...]
    ) -> tuple[LedgerResult, ...]:
        """Commit one account at a time in stable portfolio and account order."""
        if not 1 <= len(admissions) <= 100:
            return (LedgerResult("denied", "invalid_policy_batch_size"),) * len(admissions)
        try:
            checked = tuple(PolicyAdmission.model_validate(item) for item in admissions)
            keys = tuple(_account_key(item.request.session.account) for item in checked)
            if len(set(keys)) != len(keys):
                return (LedgerResult("denied", "duplicate_policy_batch_account"),) * len(checked)
            portfolios = self._ledger._account_portfolios(keys)
            if portfolios is None:
                return (LedgerResult("busy", "independent_order_unavailable"),) * len(admissions)
            order = sorted(
                range(len(checked)),
                key=lambda i: (portfolios[i] or "", keys[i]),
            )
        except ValueError, OverflowError:
            return (LedgerResult("denied", "invalid_policy_admission"),) * len(admissions)
        results: dict[int, LedgerResult] = {}
        for index in order:
            results[index] = self.reserve(checked[index])
        return tuple(results[index] for index in range(len(checked)))


class _PreparedBatch:
    """Single-use in-process handle. Unknown outcomes require ledger reconciliation."""

    def __init__(
        self,
        ledger: GuardianLedger | None,
        checked: tuple[PolicyAdmission, ...],
        keys: tuple[str, ...],
        plans: tuple[PreparedAdmission | None, ...],
        refusal: tuple[LedgerResult, ...],
        ready: tuple[bool, ...] = (),
    ) -> None:
        self._ledger = ledger
        self._checked = checked
        self._keys = keys
        self._plans = plans
        self._refusal = refusal
        self._ready = ready
        self._lock = Lock()
        self._consumed = False

    @classmethod
    def refuse(cls, count: int, reason: str) -> _PreparedBatch:
        return cls(None, (), (), (), (LedgerResult("denied", reason),) * count)

    @property
    def size(self) -> int:
        return len(self._checked) if self._ledger is not None else len(self._refusal)

    def commit(self) -> tuple[LedgerResult, ...]:
        with self._lock:
            if self._consumed:
                return (LedgerResult("denied", "prepared_batch_consumed"),) * self.size
            self._consumed = True
        if self._ledger is None:
            return self._refusal
        return self._ledger._commit_policy_batch(
            self._checked, self._keys, self._plans, strict=True, evaluate_missing=self._ready
        )
