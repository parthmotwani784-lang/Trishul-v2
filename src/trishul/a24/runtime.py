"""Offline A24 strategy evaluation using the frozen V11 evaluator and shared cache."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from fractions import Fraction

from strategy_v6 import AccountSignal, ComposedStrategy, Runtime
from strategy_v6 import BarEvent as V11BarEvent

from ..contracts.decision import TradeSignal
from ..contracts.identity import AccountIdentity, StrategyIdentity
from ..contracts.strategy_protection import StrategyProtection
from ..contracts.types import canonical_bytes, utc_datetime
from .brahma import BarEvent
from .features import FeatureCoordinator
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
    ):
        if not 1 <= len(bindings) <= 128 or not 1 <= max_pending <= 4096:
            raise ValueError("bounded strategy bindings required")
        if features.recovered_events:
            raise ValueError("strategy feedback recovery required before restart")
        self._features, self._registry, self._max_pending = features, registry, max_pending
        self._runtimes: list[tuple[ComposedStrategy, str, Runtime, frozenset[tuple[str, str]]]] = []
        self._issued: dict[tuple[str, str], tuple[bytes, Fraction, AccountSignal]] = {}
        self._failed = False
        keys = set()
        for strategy, account in bindings:
            key = (strategy.identity, account)
            approval = registry.approval(strategy, account)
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

    def ingest(self, event: BarEvent, *, at: datetime) -> tuple[Emission, ...]:
        if self._failed:
            raise RuntimeError("runtime recovery required")
        at = utc_datetime(at)
        self._features.ingest(event, at=at)
        generated: list[Emission] = []
        try:
            for strategy, account, evaluator, scopes in self._runtimes:
                if (event.instrument, event.timeframe) not in scopes:
                    continue
                approved = self._registry.approval(strategy, account)
                state = evaluator.states[(strategy.identity, account)]
                if approved is None and not state.reconciled:
                    continue
                for source in evaluator.on_market(
                    V11BarEvent(event.sequence, event.instrument, event.timeframe, event.bar),
                    now=at,
                ):
                    if approved is None and source.action != "close":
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

    def protection_mapped(self, account: str, signal: TradeSignal) -> bool:
        issued = self._issued.get((account, signal.signal_id))
        if issued is None or issued[0] != canonical_bytes(signal):
            return False
        # The accepted OrderIntent cannot carry either protective proposal.
        # Never discard strategy protection to make an entry appear executable.
        return issued[2].stop is None and issued[2].take is None

    def protection_evidence(
        self, alias: str, account: AccountIdentity, signal: TradeSignal
    ) -> StrategyProtection:
        """Copy an outstanding V11 proposal without granting execution authority."""
        issued = self._issued.get((alias, signal.signal_id))
        if self._failed or issued is None or issued[0] != canonical_bytes(signal):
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
