"""Deterministic synthetic signal routing through existing financial authorities."""

from dataclasses import dataclass
from datetime import datetime

from strategy_v6 import ComposedStrategy

from ..account_management import allocate_policy
from ..contracts.decision import TradeSignal
from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import PolicyAdmission
from ..contracts.types import canonical_bytes, utc_datetime
from ..risk_authority.guardian import GuardianLedger
from ..shiva.execution import ExecutionOutcome, Shiva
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
        self._runtime = runtime

    def route(
        self, candidates: tuple[Candidate, ...], *, at: datetime
    ) -> tuple[DecisionOutcome, ...]:
        at = utc_datetime(at)
        if not 1 <= len(candidates) <= 100:
            return tuple(
                DecisionOutcome(c.account_alias, "denied", "invalid_batch_size") for c in candidates
            )
        counts: dict[tuple[str, str], int] = {}
        for candidate in candidates:
            key = (candidate.account_alias, candidate.signal.instrument_id)
            counts[key] = counts.get(key, 0) + 1
        results = []
        for candidate in candidates:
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
            if not self._runtime.protection_mapped(candidate.account_alias, signal):
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "denied", "protective_proposal_contract_required"
                    )
                )
                continue
            if not self._runtime.consume(
                candidate.account_alias, signal, at=at, desired=candidate.admission.desired_quantity
            ):
                results.append(
                    DecisionOutcome(
                        candidate.account_alias, "denied", "runtime_signal_missing_or_replayed"
                    )
                )
                continue
            allocation = allocate_policy(signal, (candidate.admission,), self._ledger)[0]
            if allocation.status != "committed":
                results.append(
                    DecisionOutcome(candidate.account_alias, allocation.status, allocation.reason)
                )
                continue
            outcome = self._shiva.submit(account, allocation.intent_id)
            results.append(
                DecisionOutcome(candidate.account_alias, outcome.status, outcome.reason, outcome)
            )
        return tuple(results)
