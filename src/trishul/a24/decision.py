"""Deterministic synthetic signal routing through existing financial authorities."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

from strategy_v6 import AccountSignal, ComposedStrategy

from ..contracts.decision import TradeSignal
from ..contracts.guardian import GuardianProtection, GuardianResolution
from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import PolicyAdmission
from ..contracts.rule_evidence import ReviewApproval
from ..contracts.types import canonical_bytes, utc_datetime
from ..risk_authority.guardian import GuardianLedger
from ..risk_authority.ledger import LedgerResult
from ..shiva.execution import ExecutionOutcome, Shiva
from .features import FeatureCoordinator
from .lifecycle import LifecyclePending
from .protected_reservation import SignalAcceptance, reserve_protected
from .protective_exit import queue_exit, reconcile_exit
from .registry import StrategyRegistry
from .runtime import LiveRuntime


@dataclass(frozen=True, slots=True)
class Candidate:
    account_alias: str
    strategy: ComposedStrategy
    signal: TradeSignal
    admission: PolicyAdmission


@dataclass(frozen=True, slots=True)
class DecisionOutcome:
    account_alias: str
    status: str
    reason: str
    execution: ExecutionOutcome | None = None


class DecisionEngine:
    """Resolve conflicting proposals before the existing account and ledger checks."""

    def __init__(
        self,
        registry: StrategyRegistry,
        accounts: dict[str, AccountIdentity],
        ledger: GuardianLedger,
        shiva: Shiva,
        runtime: LiveRuntime,
    ):
        if (
            not 1 <= len(accounts) <= 100
            or any(not key or value.environment != "offline" for key, value in accounts.items())
            or len(set(accounts.values())) != len(accounts)
        ):
            raise ValueError("unique bounded offline account bindings required")
        self._registry, self._accounts, self._ledger, self._shiva = (
            registry,
            dict(accounts),
            ledger,
            shiva,
        )
        if shiva._ledger is not ledger:
            raise ValueError("SHIVA and Decision Engine must share the Guardian ledger")
        self._runtime = runtime
        self._entries_open = True

    @classmethod
    def recover(
        cls,
        registry: StrategyRegistry,
        accounts: dict[str, AccountIdentity],
        ledger: GuardianLedger,
        shiva: Shiva,
        features: FeatureCoordinator,
        bindings: tuple[tuple[ComposedStrategy, str], ...],
    ) -> DecisionEngine:
        if shiva._ledger is not ledger:
            raise ValueError("SHIVA and Decision Engine must share the Guardian ledger")
        for account in accounts.values():
            shiva.recover_protected(account)
        runtime = LiveRuntime(features, registry, bindings, ledger=ledger, accounts=accounts)
        return cls(registry, accounts, ledger, shiva, runtime)

    @property
    def runtime(self) -> LiveRuntime:
        return self._runtime

    def stop_entries(self) -> None:
        self._entries_open = False

    def route(
        self, candidates: tuple[Candidate, ...], *, at: datetime
    ) -> tuple[DecisionOutcome, ...]:
        at = utc_datetime(at)
        if not self._entries_open:
            return tuple(
                DecisionOutcome(item.account_alias, "denied", "intake_stopped")
                for item in candidates
            )
        if not 1 <= len(candidates) <= 100:
            return tuple(
                DecisionOutcome(c.account_alias, "denied", "invalid_batch_size") for c in candidates
            )
        if self._runtime.matches(self._ledger, self._accounts):
            try:
                self._runtime.sync()
            except LifecyclePending:
                return tuple(
                    DecisionOutcome(item.account_alias, "unknown", "reconcile_original_lifecycle")
                    for item in candidates
                )
        counts: dict[tuple[str, str], int] = {}
        for candidate in candidates:
            key = (candidate.account_alias, candidate.signal.instrument_id)
            counts[key] = counts.get(key, 0) + 1
        results = []
        uncertain = False
        for candidate in candidates:
            if uncertain:
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "unknown", "reconcile_original_lifecycle"
                    )
                )
                continue
            account = self._accounts.get(candidate.account_alias)
            signal = candidate.signal
            approval = self._registry.approval(candidate.strategy, candidate.account_alias)
            if counts[(candidate.account_alias, signal.instrument_id)] > 1:
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "denied", "conflicting_or_duplicate_signals"
                    )
                )
                continue
            if (
                account is None
                or approval is None
                or approval.deployment != "active"
                or signal.environment != "offline"
                or signal.freshness_at(at) != "fresh"
                or signal.strategy.strategy_id != candidate.strategy.identity
                or signal.strategy.revision != str(candidate.strategy.version)
                or signal.strategy.artifact_digest != candidate.strategy.configuration_digest
                or signal.instrument_id != candidate.strategy.instrument
                or candidate.admission.request.session.account != account
                or canonical_bytes(candidate.admission.request.signal) != canonical_bytes(signal)
            ):
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "denied", "signal_or_deployment_unverified"
                    )
                )
                continue
            if not self._runtime.matches(self._ledger, self._accounts):
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "denied", "protective_proposal_contract_required"
                    )
                )
                continue
            if not self._runtime.entry_version_clear(candidate.account_alias, candidate.strategy):
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "denied", "original_strategy_version_owns_risk"
                    )
                )
                continue
            try:
                protection = self._runtime.protection_evidence(
                    candidate.account_alias, account, signal
                )
            except ValueError:
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "denied", "runtime_signal_missing_or_replayed"
                    )
                )
                continue
            with self._registry.entry_fence(candidate.strategy, candidate.account_alias) as active:
                if not active:
                    results.append(
                        DecisionOutcome(
                            candidate.account_alias, "denied", "strategy_deployment_changed_or_busy"
                        )
                    )
                    continue
                allocation = reserve_protected(
                    self._ledger,
                    candidate.admission,
                    protection,
                    acceptance=SignalAcceptance(
                        candidate.account_alias, self._runtime.boundary, at
                    ),
                )
                if allocation.status != "committed" or allocation.intent is None:
                    uncertain = allocation.status == "unknown"
                    results.append(
                        DecisionOutcome(
                            candidate.account_alias, allocation.status, allocation.reason
                        )
                    )
                    continue
                self._runtime.sync()
                outcome = self._shiva.submit(account, allocation.intent.intent_id)
                if outcome.status == "committed":
                    self._runtime.sync()
            uncertain = outcome.status == "unknown"
            results.append(
                DecisionOutcome(candidate.account_alias, outcome.status, outcome.reason, outcome)
            )
        return tuple(results)

    def advance(
        self,
        alias: str,
        intent_id: str,
        status: Literal["partial_fill", "filled", "canceled"],
        *,
        cumulative: Decimal,
        fill_price: Decimal | None = None,
    ) -> ExecutionOutcome:
        if not self._runtime.matches(self._ledger, self._accounts):
            raise ValueError("bound runtime required")
        outcome = self._shiva.advance_protected(
            self._accounts[alias],
            intent_id,
            status,
            cumulative=cumulative,
            fill_price=fill_price,
            boundary=self._runtime.boundary,
        )
        if outcome.status == "committed":
            self._runtime.sync()
        return outcome

    def reconcile(self, alias: str, intent_id: str) -> ExecutionOutcome:
        outcome = self._shiva.reconcile(self._accounts[alias], intent_id)
        if outcome.status == "committed":
            self._runtime.sync()
        return outcome

    def queue_exit(
        self,
        intent_id: str,
        request: GuardianProtection,
        approval: ReviewApproval,
        proposer: str,
        *,
        price: Decimal | None,
    ) -> LedgerResult:
        return queue_exit(self._ledger, intent_id, request, approval, proposer, price=price)

    def queue_strategy_close(
        self,
        alias: str,
        signal: AccountSignal,
        intent_id: str,
        request: GuardianProtection,
        approval: ReviewApproval,
        proposer: str,
    ) -> LedgerResult:
        if self._accounts.get(alias) != request.session.account:
            return LedgerResult("denied", "strategy_close_account_mismatch")
        self._runtime.validate_close(alias, signal, at=utc_datetime(self._ledger._clock.now_utc()))
        return queue_exit(
            self._ledger,
            intent_id,
            request,
            approval,
            proposer,
            price=None,
            strategy=signal.strategy_id,
        )

    def reconcile_exit(
        self, resolution: GuardianResolution, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        result = reconcile_exit(
            self._ledger, resolution, approval, proposer, boundary=self._runtime.boundary
        )
        if result.status == "committed":
            self._runtime.sync()
        return result
