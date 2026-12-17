"""Offline A24 strategy evaluation using the frozen V11 evaluator and shared cache."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from typing import Literal

from strategy_v6 import AccountSignal, AccountState, ComposedStrategy, ExecutionFeedback, Runtime
from strategy_v6 import BarEvent as V11BarEvent

from ..contracts.decision import TradeSignal
from ..contracts.identity import AccountIdentity, StrategyIdentity
from ..contracts.rule_evidence import record_digest
from ..contracts.strategy_protection import StrategyProtection
from ..contracts.types import canonical_bytes, utc_datetime
from ..risk_authority.guardian import GuardianLedger
from .brahma import BarEvent
from .features import FeatureCoordinator
from .lifecycle import Authorization, LifecyclePending, Receipt, history
from .protective_exit import Exit
from .registry import StrategyRegistry


@dataclass(frozen=True, slots=True)
class Emission:
    account_alias: str
    strategy: ComposedStrategy
    source: AccountSignal
    signal: TradeSignal | None


class LiveRuntime:
    """Bounded synchronous live owner; no research scheduler or broker dependency."""

    def __init__(
        self,
        features: FeatureCoordinator,
        registry: StrategyRegistry,
        bindings: tuple[tuple[ComposedStrategy, str], ...],
        *,
        max_pending: int = 256,
        ledger: GuardianLedger | None = None,
        accounts: dict[str, AccountIdentity] | None = None,
    ):
        if not 1 <= len(bindings) <= 128 or not 1 <= max_pending <= 4096:
            raise ValueError("bounded strategy bindings required")
        if features.recovered_events and (ledger is None or accounts is None):
            raise ValueError("strategy feedback recovery required before restart")
        self._features, self._registry, self._max_pending = features, registry, max_pending
        self._runtimes: list[tuple[ComposedStrategy, str, Runtime, frozenset[tuple[str, str]]]] = []
        self._issued: dict[tuple[str, str], tuple[bytes, Fraction, AccountSignal]] = {}
        self._failed = False
        self._applied: set[tuple[str, str, int | str]] = set()
        self._ledger = ledger
        self._accounts = dict(accounts or {})
        keys = set()
        for strategy, account in bindings:
            key = (strategy.identity, account)
            approval = registry.approval(strategy, account, historical=ledger is not None)
            if key in keys or approval is None or approval.deployment != "active":
                raise PermissionError("unique active account-scoped strategy approval required")
            keys.add(key)
            scopes = {(strategy.instrument, strategy.timeframe)}
            for component in strategy.components:
                if component.operation in {
                    "close_above_mean",
                    "close_below_mean",
                    "mean_rising",
                    "higher_mean_above",
                }:
                    raise ValueError("legacy duplicate mean indicators are not enabled")
                timeframe = component.source_timeframe or strategy.timeframe
                if component.source_timeframe is not None:
                    scopes.add((strategy.instrument, timeframe))
                for spec in (component.feature, component.other_feature):
                    if (
                        spec is not None
                        and (strategy.instrument, timeframe, spec) not in features._subscriptions
                    ):
                        raise ValueError("strategy feature subscription missing")
            evaluator = Runtime((strategy,), (approval,), (account,))
            evaluator.feature_factory = features._factory
            self._runtimes.append((strategy, account, evaluator, frozenset(scopes)))
        if ledger is not None:
            self._restore(ledger)

    @property
    def boundary(self) -> int:
        return self._features.boundary

    def matches(self, ledger: GuardianLedger, accounts: dict[str, AccountIdentity]) -> bool:
        self._features._check_owner()
        return self._ledger is ledger and self._accounts == accounts

    def _restore(self, ledger: GuardianLedger) -> None:
        aliases = {alias for _, alias, _, _ in self._runtimes}
        if aliases - self._accounts.keys() or len(set(self._accounts.values())) != len(
            self._accounts
        ):
            raise ValueError("unique account identities required for strategy recovery")
        events = history(ledger, self._accounts)
        if any(not 1 <= item.boundary <= self.boundary for item in events):
            raise ValueError("execution evidence is outside the feature journal")
        by_boundary: dict[int, list[Authorization | Receipt | Exit]] = {}
        for item in events:
            by_boundary.setdefault(item.boundary, []).append(item)
        if self._features.recovered_events:
            self._features._rewind_for_strategy_replay()
            for _, _, evaluator, _ in self._runtimes:
                evaluator.feature_factory = self._features._factory
            for boundary, (event, at) in enumerate(self._features.history, 1):
                if at is None:
                    raise ValueError("legacy feature journal timing requires reviewed migration")
                self._features._apply(event, at=at)
                self._evaluate(event, at=at, replay=True)
                for item in by_boundary.get(boundary, ()):
                    self._apply(item)
            self._issued.clear()

    def sync(self) -> None:
        self._features._check_owner()
        if self._ledger is None or self._failed:
            raise RuntimeError("bound strategy lifecycle recovery required")
        try:
            events = history(self._ledger, self._accounts)
            witnessed = {self._event_key(item) for item in events}
            if not self._applied <= witnessed:
                raise ValueError("previously applied lifecycle evidence is missing")
            for item in events:
                if not 1 <= item.boundary <= self.boundary:
                    raise ValueError("execution evidence is outside the feature journal")
                self._apply(item)
        except LifecyclePending:
            raise
        except Exception:
            self._failed = True
            raise

    def _state(self, alias: str, strategy: str) -> tuple[Runtime, AccountState]:
        for definition, bound_alias, runtime, _ in self._runtimes:
            if (definition.identity, bound_alias) == (strategy, alias):
                return runtime, runtime.states[(strategy, alias)]
        raise ValueError("original strategy version binding missing")

    @staticmethod
    def _event_key(item: Authorization | Receipt | Exit) -> tuple[str, str, int | str]:
        if isinstance(item, Authorization):
            return item.alias, item.intent.intent_id, 0
        if isinstance(item, Exit):
            return item.alias, item.intent.intent_id, record_digest(item.resolution)
        return item.authorization.alias, item.authorization.intent.intent_id, item.evidence.sequence

    def _apply(self, item: Authorization | Receipt | Exit) -> None:
        if isinstance(item, Exit):
            self._apply_exit(item)
            return
        auth = item if isinstance(item, Authorization) else item.authorization
        intent = auth.intent
        key = self._event_key(item)
        if key in self._applied:
            return
        strategy = auth.protection.signal.strategy.strategy_id
        evaluator, state = self._state(auth.alias, strategy)
        signal = state.outstanding
        if signal is None or signal.id != intent.signal_id:
            raise ValueError("execution evidence has no matching causal strategy signal")
        if isinstance(item, Authorization):
            observed = self.protection_evidence(
                auth.alias, auth.protection.account, auth.protection.signal
            )
            if observed != auth.protection:
                raise ValueError("replayed strategy protection changed")
            evaluator.on_feedback(
                ExecutionFeedback(
                    intent.intent_id + ":accepted",
                    state.feedback_sequence + 1,
                    "signal_accepted",
                    auth.alias,
                    strategy,
                    intent.signal_id,
                ),
                at=auth.accepted_at,
            )
            evaluator.on_feedback(
                ExecutionFeedback(
                    intent.intent_id + ":authorized",
                    state.feedback_sequence + 1,
                    "order_authorized",
                    auth.alias,
                    strategy,
                    intent.signal_id,
                    intent.intent_id,
                    authorized_quantity=Fraction(intent.quantity),
                    order_expires_at=intent.expires_at,
                ),
                at=auth.authorized_at,
            )
            self._issued.pop((auth.alias, intent.signal_id))
        else:
            report = item.evidence.report
            kind: Literal["order_submitted", "partial_fill", "complete_fill", "cancellation"]
            match report.status:
                case "accepted":
                    kind = "order_submitted"
                case "partial_fill":
                    kind = "partial_fill"
                case "filled":
                    kind = "complete_fill"
                case "canceled":
                    kind = "cancellation"
                case _:
                    raise ValueError("unsupported protected fixture report")
            assert report.broker_event_id is not None and report.cumulative_quantity is not None
            evaluator.on_feedback(
                ExecutionFeedback(
                    report.broker_event_id,
                    state.feedback_sequence + 1,
                    kind,
                    auth.alias,
                    strategy,
                    intent.signal_id,
                    intent.intent_id,
                    cumulative_fill=Fraction(report.cumulative_quantity),
                ),
                at=report.event_at,
            )
        self._applied.add(key)

    def entry_version_clear(self, alias: str, strategy: ComposedStrategy) -> bool:
        """Hold a replacement version while its predecessor owns risk."""
        for definition, bound_alias, evaluator, _ in self._runtimes:
            if (
                bound_alias != alias
                or definition.name != strategy.name
                or definition.identity == strategy.identity
            ):
                continue
            state = evaluator.states[(definition.identity, alias)]
            if state.accepted or state.reconciled:
                return False
        return True

    def _apply_exit(self, exit: Exit) -> None:
        receipt = exit.resolution.receipt
        identity = record_digest(exit.resolution)
        key = self._event_key(exit)
        if key in self._applied:
            return
        strategy = exit.protection.signal.strategy.strategy_id
        evaluator, state = self._state(exit.alias, strategy)
        if abs(state.reconciled) != Fraction(exit.remaining + receipt.reduced_by) or (
            state.reconciled > 0
        ) != (exit.intent.side == "buy"):
            raise ValueError("exit evidence disagrees with original strategy position")
        if state.outstanding is not None:
            if state.outstanding.action != "close" or state.accepted:
                raise ValueError("protective exit conflicts with outstanding strategy work")
            evaluator.on_feedback(
                ExecutionFeedback(
                    identity + ":close-satisfied",
                    state.feedback_sequence + 1,
                    "signal_rejected",
                    exit.alias,
                    strategy,
                    state.outstanding.id,
                )
            )
        direction = 1 if exit.intent.side == "buy" else -1
        evaluator.on_feedback(
            ExecutionFeedback(
                identity,
                state.feedback_sequence + 1,
                exit.kind,
                exit.alias,
                strategy,
                None,
                position_after=direction * Fraction(exit.remaining),
            )
        )
        self._applied.add(key)

    def validate_close(self, alias: str, signal: AccountSignal, *, at: datetime) -> None:
        self._features._check_owner()
        _, state = self._state(alias, signal.strategy_id)
        if (
            signal != state.outstanding
            or signal.action != "close"
            or not signal.available_at <= at < signal.expires_at
            or signal.quantity_proposal != abs(state.reconciled)
        ):
            raise ValueError("original strategy close signal required")

    def position(self, alias: str, strategy: ComposedStrategy) -> Fraction:
        self._features._check_owner()
        return self._state(alias, strategy.identity)[1].reconciled

    def _expire(self, evaluator: Runtime, state: AccountState, at: datetime) -> None:
        source = state.outstanding
        if source is None or at < source.expires_at or state.accepted:
            return
        evaluator.on_feedback(
            ExecutionFeedback(
                source.id + ":expired",
                state.feedback_sequence + 1,
                "signal_expired",
                source.account,
                source.strategy_id,
                source.id,
            )
        )
        self._issued.pop((source.account, source.id), None)

    def ingest(self, event: BarEvent, *, at: datetime) -> tuple[Emission, ...]:
        if self._ledger is not None:
            self.sync()
        if self._failed:
            raise RuntimeError("runtime recovery required")
        at = utc_datetime(at)
        self._features.ingest(event, at=at)
        return self._evaluate(event, at=at)

    def _evaluate(
        self, event: BarEvent, *, at: datetime, replay: bool = False
    ) -> tuple[Emission, ...]:
        generated: list[Emission] = []
        try:
            for strategy, account, evaluator, scopes in self._runtimes:
                if (event.instrument, event.timeframe) not in scopes:
                    continue
                approved = self._registry.approval(strategy, account)
                state = evaluator.states[(strategy.identity, account)]
                self._expire(evaluator, state, at)
                active = approved is not None and approved.deployment == "active"
                for source in evaluator.on_market(
                    V11BarEvent(event.sequence, event.instrument, event.timeframe, event.bar),
                    now=at,
                ):
                    if not replay and not active and source.action != "close":
                        continue
                    signal = None
                    if source.action in {"buy", "sell"}:
                        signal = TradeSignal(
                            schema_version=1,
                            kind="trade_signal",
                            signal_id=source.id,
                            environment="offline",
                            strategy=StrategyIdentity(
                                schema_version=1,
                                strategy_id=strategy.identity,
                                revision=str(strategy.version),
                                artifact_digest=strategy.configuration_digest,
                            ),
                            instrument_id=source.instrument,
                            side=source.action,
                            observed_at=source.available_at,
                            expires_at=source.expires_at,
                        )
                    generated.append(Emission(account, strategy, source, signal))
            if (
                len(self._issued) + sum(item.signal is not None for item in generated)
                > self._max_pending
            ):
                raise OverflowError("signal retention capacity exceeded")
            for item in generated:
                if item.signal is not None:
                    self._issued[(item.account_alias, item.signal.signal_id)] = (
                        canonical_bytes(item.signal),
                        item.source.quantity_proposal,
                        item.source,
                    )
            return tuple(generated)
        except Exception:
            self._failed = True
            raise

    def consume(self, account: str, signal: TradeSignal, *, at: datetime, desired: Decimal) -> bool:
        if self._failed or signal.freshness_at(utc_datetime(at)) != "fresh":
            return False
        key = (account, signal.signal_id)
        issued = self._issued.get(key)
        if (
            issued is None
            or issued[0] != canonical_bytes(signal)
            or not Decimal(0) < desired
            or Fraction(desired) > issued[1]
        ):
            return False
        del self._issued[key]
        return True

    def protection_evidence(
        self, alias: str, account: AccountIdentity, signal: TradeSignal
    ) -> StrategyProtection:
        """Copy an outstanding V11 proposal without granting execution authority."""
        issued = self._issued.get((alias, signal.signal_id))
        if (
            self._failed
            or issued is None
            or issued[0] != canonical_bytes(signal)
            or self._ledger is not None
            and self._accounts.get(alias) != account
        ):
            raise ValueError("Outstanding exact runtime signal required")
        source = issued[2]
        if (
            source.account != alias
            or source.id != signal.signal_id
            or source.strategy_id != signal.strategy.strategy_id
            or str(source.version) != signal.strategy.revision
            or source.instrument != signal.instrument_id
            or source.action != signal.side
            or source.stop is None
            or source.take is None
        ):
            raise ValueError("Complete matching protective proposal required")
        return StrategyProtection(
            schema_version=1,
            kind="strategy_protection",
            account=account,
            signal=signal,
            source_sequence=source.source_sequence,
            source_at=source.source_at,
            feature_digest=source.feature_digest,
            reference_price=source.reference_price,
            stop=source.stop,
            take=source.take,
            quantity_numerator=source.quantity_proposal.numerator,
            quantity_denominator=source.quantity_proposal.denominator,
        )
