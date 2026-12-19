"""Bounded offline account owners and one durable portfolio coordinator."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from threading import Lock

from ..contracts.execution import BrokerOrderReplacement, ExecutionReport
from ..contracts.guardian import GuardianControl, GuardianObservation
from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import EquityEvent, ExposureFeed, PolicyAdmission
from ..contracts.rule_evidence import ReviewApproval
from .guardian import GuardianLedger
from .ledger import LedgerResult, _account_key
from .prepared_accounts import PreparedAccounts


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    account: AccountIdentity
    versions: tuple[int, int, int]
    checkpoint: str
    guardian: str
    as_of: datetime
    expires: datetime


class ContinuousRisk:
    """Serialize bounded offline mutations and rebuild snapshots from the ledger.

    Every public mutation is applied to durable authority before its derived
    account state is refreshed. A busy coordinator refuses an offer without
    writing. The underlying ledger remains authoritative for callers outside
    this coordinator and for recovery after a process restart.
    """

    def __init__(self, ledger: GuardianLedger, *, capacity: int = 100) -> None:
        if type(capacity) is not int or not 1 <= capacity <= 100:
            raise ValueError("Invalid account-owner capacity")
        self._ledger = ledger
        self._states = PreparedAccounts(ledger, capacity=capacity, lanes=1)
        self._accounts: dict[str, AccountIdentity] = {}
        self._capacity = capacity
        self._uncertain_request: PolicyAdmission | None = None
        self._uncertain_mutation = False
        self._owner = Lock()

    def _refresh(self, account: AccountIdentity) -> bool:
        self._states.discard(account)
        if self._states.refresh(account) and self._states.current(account) is not None:
            return True
        self._states.discard(account)
        return False

    def register(self, account: AccountIdentity) -> bool:
        try:
            account = AccountIdentity.model_validate(account)
        except ValueError:
            return False
        if not self._owner.acquire(blocking=False):
            return False
        try:
            key = _account_key(account)
            if key not in self._accounts and len(self._accounts) >= self._capacity:
                return False
            self._accounts[key] = account
            return self._refresh(account)
        finally:
            self._owner.release()

    def snapshot(self, account: AccountIdentity) -> AccountSnapshot | None:
        try:
            account = AccountIdentity.model_validate(account)
        except ValueError:
            return None
        if not self._owner.acquire(blocking=False):
            return None
        try:
            if _account_key(account) not in self._accounts:
                return None
            state = self._states.current(account)
            if state is None:
                return None
            return AccountSnapshot(
                account,
                state.version,
                state.checkpoint_digest,
                state.guardian_state,
                state.at,
                state.expires,
            )
        finally:
            self._owner.release()

    def _apply(
        self, account: AccountIdentity, operation: Callable[[], LedgerResult]
    ) -> LedgerResult:
        if not self._owner.acquire(blocking=False):
            return LedgerResult("busy", "risk_coordinator_busy")
        try:
            if _account_key(account) not in self._accounts:
                return LedgerResult("denied", "risk_account_unregistered")
            try:
                result = operation()
            except Exception:
                self._states.discard(account)
                self._uncertain_mutation = True
                raise
            if result.status == "unknown":
                self._states.discard(account)
                self._uncertain_mutation = True
            elif result.status != "replayed" or self._states.current(account) is None:
                self._refresh(account)
            return result
        finally:
            self._owner.release()

    def append_equity(self, item: EquityEvent) -> LedgerResult:
        try:
            item = EquityEvent.model_validate(item)
        except ValueError:
            return LedgerResult("denied", "invalid_equity_event")
        return self._apply(item.session.account, lambda: self._ledger.append_equity(item))

    def observe_exposure(self, item: ExposureFeed) -> LedgerResult:
        try:
            item = ExposureFeed.model_validate(item)
        except ValueError:
            return LedgerResult("denied", "invalid_exposure_feed")
        return self._apply(item.session.account, lambda: self._ledger.observe_exposure(item))

    def observe_guardian(self, item: GuardianObservation) -> LedgerResult:
        try:
            item = GuardianObservation.model_validate(item)
        except ValueError:
            return LedgerResult("denied", "invalid_guardian_observation")
        return self._apply(item.session.account, lambda: self._ledger.observe_guardian(item))

    def control_guardian(
        self, item: GuardianControl, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        try:
            item = GuardianControl.model_validate(item)
        except ValueError:
            return LedgerResult("denied", "invalid_guardian_control")
        return self._apply(
            item.session.account, lambda: self._ledger.control_guardian(item, approval, proposer)
        )

    def apply_report(
        self, item: ExecutionReport, *, replacement: BrokerOrderReplacement | None = None
    ) -> LedgerResult:
        try:
            item = ExecutionReport.model_validate(item)
        except ValueError:
            return LedgerResult("denied", "invalid_execution_report")
        return self._apply(
            item.session.account, lambda: self._ledger.apply_report(item, replacement=replacement)
        )

    def reserve(self, admissions: tuple[PolicyAdmission, ...]) -> tuple[LedgerResult, ...]:
        count = len(admissions)
        if not 1 <= count <= 100:
            return (LedgerResult("denied", "invalid_policy_batch_size"),) * count
        try:
            checked = tuple(PolicyAdmission.model_validate(item) for item in admissions)
            accounts = tuple(item.request.session.account for item in checked)
            keys = tuple(_account_key(account) for account in accounts)
        except ValueError, OverflowError:
            return (LedgerResult("denied", "invalid_policy_admission"),) * count
        if len(set(keys)) != count:
            return (LedgerResult("denied", "duplicate_policy_batch_account"),) * count
        if not self._owner.acquire(blocking=False):
            return (LedgerResult("busy", "risk_coordinator_busy"),) * count
        try:
            if self._uncertain_mutation or self._uncertain_request is not None:
                return (LedgerResult("busy", "risk_reconciliation_required"),) * count
            order = list(range(count))
            if count > 1:
                portfolios = self._ledger._account_portfolios(keys)
                if portfolios is None:
                    return (LedgerResult("busy", "independent_order_unavailable"),) * count
                order.sort(key=lambda i: (portfolios[i] or "", keys[i]))
            outcomes: dict[int, LedgerResult] = {}
            uncertain = False
            for index in order:
                account = accounts[index]
                if uncertain:
                    outcomes[index] = LedgerResult("busy", "prior_commit_uncertain")
                    continue
                if keys[index] not in self._accounts:
                    outcomes[index] = LedgerResult("denied", "risk_account_unregistered")
                    continue
                if self._states.current(account) is None and not self._refresh(account):
                    # The accepted path records mandatory uncertainty holds.
                    result = self._ledger.reserve_policy(checked[index])
                else:
                    result = self._states.reserve(checked[index])
                outcomes[index] = result
                self._states.discard(account)
                if result.status == "unknown":
                    self._uncertain_request = checked[index]
                    uncertain = True
                else:
                    self._refresh(account)
            return tuple(outcomes[index] for index in range(count))
        finally:
            self._owner.release()

    def reconcile(self, admission: PolicyAdmission) -> LedgerResult:
        """Reconcile an uncertain admission without returning executable intent."""
        try:
            admission = PolicyAdmission.model_validate(admission)
        except ValueError:
            return LedgerResult("denied", "invalid_policy_admission")
        if not self._owner.acquire(blocking=False):
            return LedgerResult("busy", "risk_coordinator_busy")
        try:
            if self._uncertain_request != admission:
                return LedgerResult("denied", "reconciliation_request_mismatch")
            result = self._ledger.reconcile(admission.request)
            if result.status in {"replayed", "absent"}:
                self._uncertain_request = None
                self._refresh(admission.request.session.account)
            return result
        finally:
            self._owner.release()
