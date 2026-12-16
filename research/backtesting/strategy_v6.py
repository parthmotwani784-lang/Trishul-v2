"""Bounded synthetic composed-bar runtime with account-scoped execution feedback.

This supersedes the V5 assumed-position runtime for V6 workflows. It has no
broker, accepted financial authority, authenticated feed or durable state.
"""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from itertools import product
from time import perf_counter_ns
from typing import Literal

from research_factory import Bar
from shared_features import FeatureSpec, SharedFeatureFactory
from strategy_v5 import Approval, FeatureStream, digest

Kind = Literal[
    "entry",
    "exit",
    "indicator",
    "trend",
    "momentum",
    "volatility",
    "price_action",
    "market_structure",
    "regime",
    "session",
    "risk",
]
FeedbackKind = Literal[
    "signal_accepted",
    "signal_rejected",
    "order_authorized",
    "order_rejected",
    "order_submitted",
    "partial_fill",
    "complete_fill",
    "cancellation",
    "signal_expired",
    "order_expired",
    "stop_loss_execution",
    "take_profit_execution",
    "external_position_closure",
    "reconciliation_mismatch",
]


@dataclass(frozen=True)
class Component:
    key: str
    category: Kind
    operation: str
    period: int = 2
    threshold: Decimal = Decimal(0)
    source_timeframe: str | None = None
    session_start: time | None = None
    session_end: time | None = None
    feature: FeatureSpec | None = None
    other_feature: FeatureSpec | None = None
    lookback: int = 1
    sequence_length: int = 1

    def __post_init__(self):
        supported = {
            ("indicator", "close_above_mean"),
            ("indicator", "close_below_mean"),
            ("price_action", "bullish_bar"),
            ("price_action", "bearish_bar"),
            ("momentum", "up_close"),
            ("momentum", "down_close"),
            ("momentum", "return_above"),
            ("trend", "mean_rising"),
            ("volatility", "range_below"),
            ("session", "utc_session"),
            ("indicator", "higher_mean_above"),
            ("indicator", "feature_above"),
            ("indicator", "feature_below"),
            ("trend", "feature_above"),
            ("trend", "feature_below"),
            ("momentum", "feature_above"),
            ("momentum", "feature_below"),
            ("volatility", "feature_above"),
            ("volatility", "feature_below"),
            ("regime", "feature_above"),
            ("regime", "feature_below"),
            ("price_action", "feature_above"),
            ("price_action", "feature_below"),
            ("market_structure", "feature_above"),
            ("market_structure", "feature_below"),
            ("session", "feature_above"),
            ("session", "feature_below"),
        }
        advanced = {
            "feature_cross_above",
            "feature_cross_below",
            "feature_slope_up",
            "feature_slope_down",
            "feature_bullish_divergence",
            "feature_bearish_divergence",
            "feature_above_n",
            "feature_below_n",
        }
        if not self.key or (
            (self.category, self.operation) not in supported
            and not (
                self.category in {"indicator", "trend", "momentum", "regime"}
                and self.operation in advanced
            )
        ):
            raise ValueError("component is declared but not implemented")
        if (
            not 2 <= self.period <= 4096
            or not self.threshold.is_finite()
            or (not self.operation.startswith("feature_") and self.threshold < 0)
        ):
            raise ValueError("invalid component parameters")
        if self.operation.startswith("feature_") != (self.feature is not None):
            raise ValueError("feature specification required only for feature predicates")
        if (
            not 1 <= self.lookback <= 16
            or not 1 <= self.sequence_length <= 16
            or (
                self.feature is not None
                and self.feature.max_bars < max(self.lookback + 1, self.sequence_length)
            )
            or (
                self.operation
                in {
                    "feature_slope_up",
                    "feature_slope_down",
                    "feature_bullish_divergence",
                    "feature_bearish_divergence",
                }
                and self.threshold < 0
            )
            or (
                self.other_feature is not None
                and (
                    self.operation not in {"feature_cross_above", "feature_cross_below"}
                    or self.other_feature == self.feature
                    or self.other_feature.max_bars < 2
                    or self.threshold != 0
                )
            )
        ):
            raise ValueError("incompatible feature condition")
        if self.operation in {"return_above", "range_below"} and self.threshold <= 0:
            raise ValueError("positive component threshold required")
        if self.operation == "higher_mean_above":
            if self.source_timeframe is None:
                raise ValueError("higher timeframe source required")
        elif self.source_timeframe is not None and not self.operation.startswith("feature_"):
            raise ValueError("unexpected component source timeframe")
        if self.operation == "utc_session":
            if (
                self.session_start is None
                or self.session_end is None
                or self.session_start.tzinfo is not None
                or self.session_end.tzinfo is not None
                or self.session_start >= self.session_end
            ):
                raise ValueError("bounded same-day UTC session required")
        elif self.session_start is not None or self.session_end is not None:
            raise ValueError("unexpected session parameters")


def timeframe_minutes(value: str) -> int:
    supported = {"M1": 1, "M5": 5, "M15": 15, "H1": 60}
    if value not in supported:
        raise ValueError("unsupported timeframe")
    return supported[value]


@dataclass(frozen=True)
class Expr:
    op: Literal["leaf", "and", "or", "not"]
    children: tuple[Expr, ...] = ()
    key: str | None = None

    def __post_init__(self):
        expected = {"leaf": 0, "not": 1, "and": 2, "or": 2}
        if self.op not in expected or len(self.children) != expected[self.op]:
            raise ValueError("invalid logical expression")
        if (self.op == "leaf") != (self.key is not None):
            raise ValueError("leaf identity mismatch")

    def evaluate(self, values: dict[str, bool]) -> bool:
        if self.op == "leaf":
            return values[self.key]
        if self.op == "not":
            return not self.children[0].evaluate(values)
        if self.op == "and":
            return all(child.evaluate(values) for child in self.children)
        return any(child.evaluate(values) for child in self.children)

    def keys(self) -> tuple[str, ...]:
        return (
            (self.key,)
            if self.op == "leaf"
            else tuple(key for child in self.children for key in child.keys())
        )


def leaf(key: str) -> Expr:
    return Expr("leaf", key=key)


def executable_combinations(
    *,
    name: str,
    instrument: str,
    timeframe: str,
    variants: tuple[tuple[Component, ...], ...],
    limit: int = 16,
):
    """Bounded Vishnu-facing generator from explicitly supported components."""
    if not 1 <= limit <= 64 or len(variants) > limit:
        raise ValueError("candidate search bound exceeded")
    for index, components in enumerate(variants):
        keys = {c.operation: c.key for c in components}
        if "close_above_mean" not in keys or "close_below_mean" not in keys:
            raise ValueError("supported entry pair required")
        above, below = leaf(keys["close_above_mean"]), leaf(keys["close_below_mean"])
        buy = above
        if "up_close" in keys:
            buy = Expr("and", (above, leaf(keys["up_close"])))
        sell = below
        if "down_close" in keys:
            sell = Expr("or", (below, Expr("not", (leaf(keys["down_close"]),))))
        yield ComposedStrategy(
            name,
            index + 1,
            instrument,
            timeframe,
            tuple(sorted(components, key=lambda c: c.key)),
            buy,
            sell,
            below,
            above,
            Decimal(10),
            Decimal(20),
            Decimal("0.1"),
            "synthetic_supported_components",
        )


def feature_combinations(
    *,
    name: str,
    instrument: str,
    timeframe: str,
    specifications: tuple[FeatureSpec, ...],
    thresholds: tuple[Decimal, ...],
    filters: tuple[Component, ...] = (),
    limit: int = 16,
    stop_distance: Decimal = Decimal(10),
    take_distance: Decimal = Decimal(20),
    quantity: Decimal = Decimal("0.1"),
):
    """Lazy, bounded Vishnu proposals from executable shared features."""
    if (
        not 1 <= limit <= 64
        or len(specifications) != len(thresholds)
        or not 1 <= len(specifications) <= limit
        or len(filters) > 4
        or any(not threshold.is_finite() for threshold in thresholds)
    ):
        raise ValueError("bounded compatible feature proposals required")
    for index, (spec, threshold) in enumerate(zip(specifications, thresholds, strict=True), 1):
        above = Component(
            f"entry_above_{index}", "indicator", "feature_above", threshold=threshold, feature=spec
        )
        below = Component(
            f"entry_below_{index}", "indicator", "feature_below", threshold=threshold, feature=spec
        )
        if any(
            item.source_timeframe is not None
            and timeframe_minutes(item.source_timeframe) <= timeframe_minutes(timeframe)
            for item in filters
        ):
            raise ValueError("incompatible filter timeframe")
        components = tuple(sorted((above, below, *filters), key=lambda item: item.key))
        condition = leaf(filters[0].key) if filters else None
        buy = Expr("and", (leaf(above.key), condition)) if condition else leaf(above.key)
        sell = Expr("and", (leaf(below.key), condition)) if condition else leaf(below.key)
        for item in filters[1:]:
            buy = Expr("and", (buy, leaf(item.key)))
            sell = Expr("and", (sell, leaf(item.key)))
        yield ComposedStrategy(
            name,
            index,
            instrument,
            timeframe,
            components,
            buy,
            sell,
            leaf(below.key),
            leaf(above.key),
            stop_distance,
            take_distance,
            quantity,
            "synthetic_shared_feature_v8",
        )


def parameter_search(
    *,
    name: str,
    instrument: str,
    timeframe: str,
    specifications: tuple[FeatureSpec, ...],
    thresholds: tuple[Decimal, ...],
    modes: tuple[str, ...],
    stops: tuple[Decimal, ...],
    takes: tuple[Decimal, ...],
    filters: tuple[Component, ...] = (),
    other_feature: FeatureSpec | None = None,
    lookback: int = 1,
    sequence_length: int = 2,
    quantity: Decimal = Decimal("0.1"),
    limit: int = 32,
):
    """Predeclared bounded search; generation never reads validation/test outcomes."""
    supported = {"level", "cross", "slope", "divergence", "sequential"}
    dimensions = (specifications, thresholds, modes, stops, takes)
    count = 1
    for dimension in dimensions:
        count *= len(dimension)
    if (
        not 1 <= count <= limit <= 100000
        or not set(modes) <= supported
        or not 1 <= lookback <= 16
        or not 1 <= sequence_length <= 16
        or len(filters) > 4
        or len({c.key for c in filters}) != len(filters)
        or any(not x.is_finite() for x in thresholds)
        or any(not x.is_finite() or x <= 0 for x in (*stops, *takes, quantity))
        or (
            other_feature is not None
            and (
                set(modes) != {"cross"}
                or any(other_feature == spec for spec in specifications)
                or any(threshold != 0 for threshold in thresholds)
            )
        )
        or (
            "divergence" in modes
            and any(
                spec.name
                not in {"rsi", "rsi_wilder", "macd", "macd_histogram", "roc", "obv", "mfi"}
                for spec in specifications
            )
        )
        or (set(modes) & {"slope", "divergence"} and any(threshold < 0 for threshold in thresholds))
        or any(spec.max_bars < max(lookback + 1, sequence_length) for spec in specifications)
        or any(
            (parts := c.key.split("_", 1))[0] in {"buy", "sell"}
            and len(parts) == 2
            and parts[1].isdigit()
            and 1 <= int(parts[1]) <= count
            for c in filters
        )
        or any(
            c.source_timeframe is not None
            and timeframe_minutes(c.source_timeframe) <= timeframe_minutes(timeframe)
            for c in filters
        )
    ):
        raise ValueError("unsupported, incompatible or unbounded parameter search")
    mapping = {
        "level": ("feature_above", "feature_below"),
        "cross": ("feature_cross_above", "feature_cross_below"),
        "slope": ("feature_slope_up", "feature_slope_down"),
        "divergence": ("feature_bullish_divergence", "feature_bearish_divergence"),
        "sequential": ("feature_above_n", "feature_below_n"),
    }
    for index, (spec, threshold, mode, stop, take) in enumerate(product(*dimensions), 1):
        above_op, below_op = mapping[mode]
        params = dict(
            feature=spec,
            threshold=threshold,
            lookback=lookback,
            sequence_length=sequence_length,
            other_feature=other_feature if mode == "cross" else None,
        )
        above = Component(f"buy_{index}", "indicator", above_op, **params)
        below = Component(f"sell_{index}", "indicator", below_op, **params)
        components = tuple(sorted((above, below, *filters), key=lambda c: c.key))
        buy, sell = leaf(above.key), leaf(below.key)
        for component in filters:
            buy = Expr("and", (buy, leaf(component.key)))
            sell = Expr("and", (sell, leaf(component.key)))
        yield ComposedStrategy(
            name,
            index,
            instrument,
            timeframe,
            components,
            buy,
            sell,
            leaf(below.key),
            leaf(above.key),
            stop,
            take,
            quantity,
            "synthetic_v9_parameter_search",
        )


@dataclass(frozen=True)
class ComposedStrategy:
    name: str
    version: int
    instrument: str
    timeframe: str
    components: tuple[Component, ...]
    buy_when: Expr
    sell_when: Expr
    exit_buy_when: Expr
    exit_sell_when: Expr
    stop_distance: Decimal
    take_distance: Decimal
    quantity: Decimal
    provenance: str

    def __post_init__(self):
        if (
            not all((self.name, self.instrument, self.timeframe, self.provenance))
            or self.version < 1
        ):
            raise ValueError("strategy identity required")
        keys = tuple(c.key for c in self.components)
        if not keys or len(keys) != len(set(keys)) or keys != tuple(sorted(keys)):
            raise ValueError("canonical unique components required")
        expressions = (self.buy_when, self.sell_when, self.exit_buy_when, self.exit_sell_when)
        if any(key not in keys for expr in expressions for key in expr.keys()):
            raise ValueError("expression references unknown component")
        primary_minutes = timeframe_minutes(self.timeframe)
        for component in self.components:
            if component.source_timeframe is not None:
                source_minutes = timeframe_minutes(component.source_timeframe)
                if source_minutes <= primary_minutes or source_minutes % primary_minutes:
                    raise ValueError("higher timeframe must be an aligned multiple")
        if any(
            not v.is_finite() or v <= 0
            for v in (self.stop_distance, self.take_distance, self.quantity)
        ):
            raise ValueError("positive finite proposals required")

    @property
    def configuration_digest(self) -> str:
        return digest(self)

    @property
    def identity(self) -> str:
        return digest((self.name, self.version, self.configuration_digest))


@dataclass(frozen=True)
class BarEvent:
    sequence: int
    instrument: str
    timeframe: str
    bar: Bar
    complete: bool = True

    def __post_init__(self):
        if self.sequence < 1 or not self.instrument or not self.timeframe:
            raise ValueError("sequenced source required")


@dataclass(frozen=True)
class AccountSignal:
    id: str
    strategy_id: str
    version: int
    account: str
    instrument: str
    action: Literal["buy", "sell", "close"]
    source_sequence: int
    source_at: datetime
    available_at: datetime
    ingested_at: datetime
    evaluated_monotonic_ns: int
    published_at: datetime
    expires_at: datetime
    reference_price: Decimal
    quantity_proposal: Fraction
    stop: Decimal | None
    take: Decimal | None
    feature_digest: str


@dataclass(frozen=True)
class ExecutionFeedback:
    event_id: str
    sequence: int
    kind: FeedbackKind
    account: str
    strategy_id: str
    signal_id: str | None
    intent_id: str | None = None
    cumulative_fill: Fraction = Fraction(0)
    position_after: Fraction | None = None
    authorized_quantity: Fraction | None = None
    order_expires_at: datetime | None = None

    def __post_init__(self):
        allowed = {
            "signal_accepted",
            "signal_rejected",
            "order_authorized",
            "order_rejected",
            "order_submitted",
            "partial_fill",
            "complete_fill",
            "cancellation",
            "signal_expired",
            "order_expired",
            "stop_loss_execution",
            "take_profit_execution",
            "external_position_closure",
            "reconciliation_mismatch",
        }
        if (
            self.kind not in allowed
            or not self.event_id
            or self.sequence < 1
            or not self.account
            or not self.strategy_id
        ):
            raise ValueError("feedback identity required")
        if (
            not isinstance(self.cumulative_fill, Fraction)
            or self.cumulative_fill < 0
            or (self.position_after is not None and not isinstance(self.position_after, Fraction))
            or (
                self.authorized_quantity is not None
                and (
                    not isinstance(self.authorized_quantity, Fraction)
                    or self.authorized_quantity <= 0
                )
            )
        ):
            raise ValueError("exact feedback quantity required")
        if self.order_expires_at is not None and self.order_expires_at.utcoffset() != timedelta(0):
            raise ValueError("UTC order expiry required")


@dataclass
class AccountState:
    desired: Literal["buy", "sell", "flat"] = "flat"
    authorized: Fraction = Fraction(0)
    pending: Fraction = Fraction(0)
    actual: Fraction = Fraction(0)
    reconciled: Fraction = Fraction(0)
    outstanding: AccountSignal | None = None
    accepted: bool = False
    intent_id: str | None = None
    order_expires_at: datetime | None = None
    submitted: bool = False
    cumulative_fill: Fraction = Fraction(0)
    feedback_sequence: int = 0
    recent_feedback: OrderedDict[str, ExecutionFeedback] = field(default_factory=OrderedDict)
    quarantined: bool = False
    terminal_intent: str | None = None
    terminal_kind: str | None = None
    terminal_fill: Fraction = Fraction(0)
    terminal_authorized: Fraction = Fraction(0)
    terminal_history: OrderedDict[str, tuple[str, Fraction, Fraction]] = field(
        default_factory=OrderedDict
    )
    protective_observation: Fraction | None = None


class Runtime:
    """Single-worker synthetic evaluator; feedback is never silently queued or dropped."""

    def __init__(
        self,
        strategies: tuple[ComposedStrategy, ...],
        approvals: tuple[Approval, ...],
        accounts: tuple[str, ...],
        *,
        signal_retention: int = 64,
        dedup_retention: int = 64,
        queue_capacity: int = 32,
        max_event_age: timedelta = timedelta(minutes=2),
        max_source_age: timedelta | None = None,
        audit: Callable[[object], None] | None = None,
    ):
        if (
            not 1 <= signal_retention <= 4096
            or not 1 <= dedup_retention <= 4096
            or not 1 <= queue_capacity <= 1024
            or not 1 <= len(strategies) <= 128
            or not 1 <= len(accounts) <= 128
            or max_event_age <= timedelta(0)
            or (max_source_age is not None and max_source_age <= timedelta(0))
        ):
            raise ValueError("bounded positive runtime configuration required")
        records = {a.strategy_id: a for a in approvals}
        if len(records) != len(approvals) or len(set(accounts)) != len(accounts):
            raise ValueError("duplicate approval or account")
        self.strategies = {}
        for strategy in strategies:
            record = records.get(strategy.identity)
            if record is None or record.configuration_digest != strategy.configuration_digest:
                raise PermissionError("strategy is not approved for this synthetic runtime")
            if strategy.identity in self.strategies:
                raise ValueError("duplicate strategy")
            self.strategies[strategy.identity] = (strategy, record)
        self.allowed_scopes = {(s.instrument, s.timeframe) for s in strategies}
        self.allowed_scopes.update(
            (s.instrument, c.source_timeframe)
            for s in strategies
            for c in s.components
            if c.source_timeframe is not None
        )
        self.states = {
            (sid, account): AccountState() for sid in self.strategies for account in accounts
        }
        self.features: dict[tuple[str, str, int], FeatureStream] = {}
        self.feature_factory = SharedFeatureFactory()
        for strategy in strategies:
            for component in strategy.components:
                if component.feature is not None:
                    self.feature_factory.register(
                        strategy.instrument,
                        component.source_timeframe or strategy.timeframe,
                        component.feature,
                    )
                if component.other_feature is not None:
                    self.feature_factory.register(
                        strategy.instrument,
                        component.source_timeframe or strategy.timeframe,
                        component.other_feature,
                    )
        self.previous_close: dict[tuple[str, str], Decimal] = {}
        self.previous_means: dict[tuple[str, str, int], Decimal | None] = {}
        self.edge_consumed: dict[tuple[str, str], int] = {}
        self.last_market: dict[tuple[str, str], BarEvent] = {}
        self.market_blocked: set[tuple[str, str]] = set()
        self.signals: deque[AccountSignal] = deque(maxlen=signal_retention)
        self.queue: deque[BarEvent] = deque()
        self.queue_capacity = queue_capacity
        self.dedup_retention = dedup_retention
        self.max_event_age = max_event_age
        self.max_source_age = max_source_age or max_event_age
        self.audit = audit or (lambda _: None)

    def enqueue(self, event: BarEvent):
        if (event.instrument, event.timeframe) not in self.allowed_scopes:
            raise ValueError("unsubscribed market scope")
        if len(self.queue) >= self.queue_capacity:
            scope = (event.instrument, event.timeframe)
            self.market_blocked.add(scope)
            self.audit(("market_queue_overflow", scope, event.sequence))
            raise OverflowError("market queue full; new-risk evaluation blocked")
        self.queue.append(event)

    def drain_one(self, *, now: datetime):
        if not self.queue:
            return ()
        result = self.on_market(self.queue[0], now=now)
        self.queue.popleft()
        return result

    def _conditions(self, strategy: ComposedStrategy, event: BarEvent, means):
        key = (event.instrument, event.timeframe)
        previous = self.previous_close.get(key)
        values = {}
        for component in strategy.components:
            if component.operation == "close_above_mean":
                values[component.key] = (
                    event.bar.close > means[component.period] + component.threshold
                )
            elif component.operation == "close_below_mean":
                values[component.key] = (
                    event.bar.close < means[component.period] - component.threshold
                )
            elif component.operation == "bullish_bar":
                values[component.key] = event.bar.close > event.bar.open
            elif component.operation == "bearish_bar":
                values[component.key] = event.bar.close < event.bar.open
            elif component.operation == "up_close":
                values[component.key] = previous is not None and event.bar.close > previous
            elif component.operation == "down_close":
                values[component.key] = previous is not None and event.bar.close < previous
            elif component.operation == "return_above":
                values[component.key] = (
                    previous is not None
                    and (event.bar.close - previous) / previous > component.threshold
                )
            elif component.operation == "mean_rising":
                earlier = self.previous_means.get((*key, component.period))
                values[component.key] = earlier is not None and means[component.period] > earlier
            elif component.operation == "range_below":
                values[component.key] = event.bar.high - event.bar.low <= component.threshold
            elif component.operation == "utc_session":
                values[component.key] = (
                    component.session_start <= event.bar.event_at.time() < component.session_end
                    and component.session_start
                    <= event.bar.available_at.time()
                    < component.session_end
                )
            elif component.operation == "higher_mean_above":
                higher = self.features[
                    (event.instrument, component.source_timeframe, component.period)
                ].mean
                values[component.key] = event.bar.close > higher + component.threshold
            elif component.operation.startswith("feature_"):
                source = component.source_timeframe or event.timeframe
                stream = self.feature_factory.streams[(event.instrument, source, component.feature)]
                history = stream.value_history
                value = stream.value
                operation = component.operation
                if value is None:
                    return None
                if operation in {"feature_above", "feature_below"}:
                    values[component.key] = (
                        value > component.threshold
                        if operation == "feature_above"
                        else value < component.threshold
                    )
                elif operation in {"feature_above_n", "feature_below_n"}:
                    samples = tuple(history)[-component.sequence_length :]
                    if len(samples) < component.sequence_length or any(x is None for x in samples):
                        return None
                    values[component.key] = all(
                        x > component.threshold
                        if operation == "feature_above_n"
                        else x < component.threshold
                        for x in samples
                    )
                elif operation in {"feature_cross_above", "feature_cross_below"}:
                    if len(history) < 2 or history[-2] is None:
                        return None
                    other = (
                        self.feature_factory.streams[
                            (event.instrument, source, component.other_feature)
                        ].value_history
                        if component.other_feature is not None
                        else None
                    )
                    if other is not None and (
                        len(other) < 2 or other[-1] is None or other[-2] is None
                    ):
                        return None
                    current_target = other[-1] if other is not None else component.threshold
                    prior_target = other[-2] if other is not None else component.threshold
                    values[component.key] = (
                        history[-2] <= prior_target and value > current_target
                        if operation == "feature_cross_above"
                        else history[-2] >= prior_target and value < current_target
                    )
                    if component.source_timeframe is not None:
                        source_event = self.last_market[(event.instrument, source)]
                        edge_key = (strategy.identity, component.key)
                        if self.edge_consumed.get(edge_key) == source_event.sequence:
                            values[component.key] = False
                        else:
                            self.edge_consumed[edge_key] = source_event.sequence
                else:
                    if (
                        len(history) <= component.lookback
                        or history[-component.lookback - 1] is None
                    ):
                        return None
                    delta = value - history[-component.lookback - 1]
                    if operation == "feature_slope_up":
                        values[component.key] = delta > component.threshold
                    elif operation == "feature_slope_down":
                        values[component.key] = delta < -component.threshold
                    else:
                        if len(stream.bars) <= component.lookback:
                            return None
                        price_delta = (
                            stream.bars[-1].close - stream.bars[-component.lookback - 1].close
                        )
                        values[component.key] = (
                            price_delta < 0 and delta > component.threshold
                            if operation == "feature_bullish_divergence"
                            else price_delta > 0 and delta < -component.threshold
                        )
        return values

    def on_market(self, event: BarEvent, *, now: datetime) -> tuple[AccountSignal, ...]:
        try:
            return self._on_market(event, now=now)
        except Exception:
            scope = (event.instrument, event.timeframe)
            if scope in self.allowed_scopes:
                self.market_blocked.add(scope)
            raise

    def prewarm_market(self, event: BarEvent, *, now: datetime):
        """Advance causal features before a partition without creating financial work."""
        if any(
            state.outstanding is not None
            or state.feedback_sequence
            or state.actual
            or state.pending
            for state in self.states.values()
        ):
            raise ValueError("feature prewarm requires untouched account state")
        try:
            self._on_market(event, now=now, emit=False)
        except Exception:
            scope = (event.instrument, event.timeframe)
            if scope in self.allowed_scopes:
                self.market_blocked.add(scope)
            raise

    def _on_market(
        self, event: BarEvent, *, now: datetime, emit: bool = True
    ) -> tuple[AccountSignal, ...]:
        scope = (event.instrument, event.timeframe)
        if scope not in self.allowed_scopes:
            raise ValueError("unsubscribed market scope")
        period_minutes = timeframe_minutes(event.timeframe)
        close_at = event.bar.event_at
        if (close_at.hour * 60 + close_at.minute) % period_minutes or (
            close_at.second or close_at.microsecond
        ):
            raise ValueError("completed candle timestamp is not timeframe-aligned")
        prior = self.last_market.get(scope)
        if prior is not None:
            if event.sequence == prior.sequence and event == prior:
                return ()
            if event.sequence <= prior.sequence:
                self.market_blocked.add(scope)
                raise ValueError("conflicting or out-of-order market event")
            if event.sequence != prior.sequence + 1:
                self.market_blocked.add(scope)
                raise ValueError("missing market sequence")
            if (event.bar.available_at, event.bar.event_at) <= (
                prior.bar.available_at,
                prior.bar.event_at,
            ):
                self.market_blocked.add(scope)
                raise ValueError("out-of-order market availability")
        if (
            not event.complete
            or event.bar.available_at < event.bar.event_at
            or now < event.bar.available_at
            or now - event.bar.available_at > self.max_event_age
            or now - event.bar.event_at > self.max_source_age
        ):
            self.market_blocked.add(scope)
            raise ValueError("incomplete, future or stale market event")
        if scope in self.market_blocked:
            raise ValueError("feed blocked; explicit recovery required")
        ingested = now
        mean_ops = {"close_above_mean", "close_below_mean", "mean_rising", "higher_mean_above"}
        required = {
            c.period
            for strategy, record in self.strategies.values()
            if record.deployment != "suspended"
            for c in strategy.components
            if (strategy.instrument, c.source_timeframe or strategy.timeframe) == scope
            and c.operation in mean_ops
        }
        means = {}
        self.feature_factory.update(event.instrument, event.timeframe, event.bar)
        for period in required:
            stream = self.features.setdefault((*scope, period), FeatureStream(period))
            self.previous_means[(*scope, period)] = stream.mean
            means[period] = stream.update(event.bar)
        if not emit:
            for strategy, _record in self.strategies.values():
                for component in strategy.components:
                    if (
                        strategy.instrument,
                        component.source_timeframe,
                    ) == scope and component.operation in {
                        "feature_cross_above",
                        "feature_cross_below",
                    }:
                        self.edge_consumed[(strategy.identity, component.key)] = event.sequence
            self.previous_close[scope] = event.bar.close
            self.last_market[scope] = event
            return ()
        output = []
        for sid, (strategy, record) in self.strategies.items():
            if (
                record.deployment == "suspended"
                or (strategy.instrument, strategy.timeframe) != scope
            ):
                continue
            if any(
                means[c.period] is None
                for c in strategy.components
                if c.operation in mean_ops and c.source_timeframe is None
            ):
                continue
            if any(
                c.operation == "mean_rising" and self.previous_means.get((*scope, c.period)) is None
                for c in strategy.components
            ):
                continue
            if (
                any(
                    c.operation in {"up_close", "down_close", "return_above"}
                    for c in strategy.components
                )
                and scope not in self.previous_close
            ):
                continue
            if any(
                c.feature is not None
                and c.source_timeframe is None
                and self.feature_factory.value(event.instrument, event.timeframe, c.feature) is None
                for c in strategy.components
            ):
                continue
            if any(
                c.other_feature is not None
                and c.source_timeframe is None
                and self.feature_factory.value(event.instrument, event.timeframe, c.other_feature)
                is None
                for c in strategy.components
            ):
                continue
            higher_evidence = {}
            missing_higher = False
            for component in strategy.components:
                if component.source_timeframe is None:
                    continue
                higher_scope = (event.instrument, component.source_timeframe)
                stream = (
                    self.features.get((*higher_scope, component.period))
                    if component.operation == "higher_mean_above"
                    else None
                )
                source_event = self.last_market.get(higher_scope)
                feature_value = (
                    stream.mean
                    if stream is not None
                    else self.feature_factory.value(
                        event.instrument, component.source_timeframe, component.feature
                    )
                    if component.feature is not None
                    else None
                )
                if (
                    feature_value is None
                    or source_event is None
                    or higher_scope in self.market_blocked
                    or source_event.bar.available_at > event.bar.available_at
                    or source_event.bar.event_at > event.bar.event_at
                    or event.bar.available_at - source_event.bar.available_at
                    >= timedelta(minutes=timeframe_minutes(component.source_timeframe))
                ):
                    missing_higher = True
                    break
                higher_evidence[component.key] = (
                    source_event.sequence,
                    str(feature_value),
                    str(
                        self.feature_factory.value(
                            event.instrument, component.source_timeframe, component.other_feature
                        )
                    )
                    if component.other_feature is not None
                    else None,
                    source_event.bar.available_at.isoformat(),
                )
            if missing_higher:
                continue
            values = self._conditions(strategy, event, means)
            if values is None:
                continue
            buy = strategy.buy_when.evaluate(values)
            sell = strategy.sell_when.evaluate(values)
            if buy and sell:
                continue  # conflicting entry evidence is not a trade
            desired = "buy" if buy else "sell" if sell else "flat"
            feature_id = digest(
                (
                    scope,
                    event.sequence,
                    values,
                    {p: str(means[p]) for p in sorted(means)},
                    higher_evidence,
                )
            )
            for (owner, account), state in self.states.items():
                if owner != sid or state.quarantined:
                    continue
                state.desired = desired
                if state.outstanding is not None:
                    continue  # unresolved signal or order, even if its expiry has passed
                actual = state.reconciled
                action = None
                if actual > 0 and strategy.exit_buy_when.evaluate(values):
                    action = "close"
                elif actual < 0 and strategy.exit_sell_when.evaluate(values):
                    action = "close"
                elif actual == 0 and desired != "flat":
                    action = desired
                if action is None:
                    continue
                quantity = abs(actual) if action == "close" else Fraction(strategy.quantity)
                stop = (
                    event.bar.close - strategy.stop_distance
                    if action == "buy"
                    else (event.bar.close + strategy.stop_distance if action == "sell" else None)
                )
                take = (
                    event.bar.close + strategy.take_distance
                    if action == "buy"
                    else (event.bar.close - strategy.take_distance if action == "sell" else None)
                )
                signal = AccountSignal(
                    digest((sid, account, event.sequence, action)),
                    sid,
                    strategy.version,
                    account,
                    event.instrument,
                    action,
                    event.sequence,
                    event.bar.event_at,
                    event.bar.available_at,
                    ingested,
                    perf_counter_ns(),
                    now,
                    now + self.max_event_age,
                    event.bar.close,
                    quantity,
                    stop,
                    take,
                    feature_id,
                )
                if record.deployment == "active":
                    self.audit(signal)
                    state.outstanding = signal
                    self.signals.append(signal)
                    output.append(signal)
        self.previous_close[scope] = event.bar.close
        self.last_market[scope] = event
        return tuple(output)

    def on_feedback(self, feedback: ExecutionFeedback, *, at: datetime | None = None):
        key = (feedback.strategy_id, feedback.account)
        state = self.states.get(key)
        if state is None:
            raise ValueError("unknown account or strategy")
        prior = state.recent_feedback.get(feedback.event_id)
        if prior is not None:
            if prior == feedback:
                return
            state.quarantined = True
            raise ValueError("conflicting duplicate feedback; reconciliation required")
        if feedback.sequence != state.feedback_sequence + 1:
            state.quarantined = True
            raise ValueError("feedback sequence gap or old replay")
        terminal = state.terminal_history.get(feedback.intent_id)
        if terminal is not None:
            terminal_kind, terminal_fill, terminal_authorized = terminal
            if feedback.kind == terminal_kind and feedback.cumulative_fill == terminal_fill:
                state.feedback_sequence = feedback.sequence
                state.recent_feedback[feedback.event_id] = feedback
                while len(state.recent_feedback) > self.dedup_retention:
                    state.recent_feedback.popitem(last=False)
                try:
                    self.audit(feedback)
                except Exception:
                    state.quarantined = True
                    raise
                return
            state.quarantined = True
            state.authorized = max(state.authorized, terminal_authorized)
            state.pending = max(state.pending, terminal_authorized)
            raise ValueError("contradictory terminal or late fill requires reconciliation")
        protective = feedback.kind in {
            "stop_loss_execution",
            "take_profit_execution",
            "external_position_closure",
            "reconciliation_mismatch",
        }
        can_reduce_uncertainty = protective or feedback.kind in {
            "partial_fill",
            "complete_fill",
            "cancellation",
            "order_expired",
        }
        if state.quarantined and not can_reduce_uncertainty:
            raise ValueError("account state quarantined")
        signal = state.outstanding
        if not protective and (signal is None or feedback.signal_id != signal.id):
            state.quarantined = True
            raise ValueError("feedback has no matching outstanding signal")
        if feedback.kind in {"signal_accepted", "order_authorized", "order_submitted"}:
            if (
                not isinstance(at, datetime)
                or at.utcoffset() != timedelta(0)
                or not signal.available_at <= at < signal.expires_at
            ):
                state.quarantined = True
                raise ValueError("stale or untimeable new-risk feedback")
        if feedback.kind == "reconciliation_mismatch":
            state.quarantined = True
        elif feedback.kind in {"signal_rejected", "order_rejected"}:
            if state.authorized or state.submitted or state.cumulative_fill:
                state.quarantined = True
                raise ValueError("rejection contradicts authorized, submitted or filled order")
            state.outstanding = None
            state.accepted = False
            state.authorized = state.pending = Fraction(0)
            state.intent_id = None
            state.submitted = False
        elif feedback.kind == "signal_accepted":
            if state.accepted or state.intent_id is not None:
                state.quarantined = True
                raise ValueError("duplicate or late signal acceptance")
            state.accepted = True
        elif feedback.kind == "order_authorized":
            quantity = feedback.authorized_quantity
            if (
                not state.accepted
                or not feedback.intent_id
                or state.intent_id is not None
                or quantity is None
                or quantity > signal.quantity_proposal
                or feedback.order_expires_at is None
                or at >= feedback.order_expires_at
            ):
                state.quarantined = True
                raise ValueError("invalid account-specific authorization evidence")
            state.authorized = quantity
            state.intent_id = feedback.intent_id
            state.order_expires_at = feedback.order_expires_at
        elif feedback.kind == "order_submitted":
            if (
                state.authorized <= 0
                or feedback.intent_id != state.intent_id
                or state.submitted
                or at >= state.order_expires_at
            ):
                state.quarantined = True
                raise ValueError("duplicate or stale submission")
            state.pending = state.authorized - state.cumulative_fill
            state.submitted = True
        elif feedback.kind in {"partial_fill", "complete_fill"}:
            if (
                not state.submitted
                or state.intent_id is None
                or feedback.intent_id != state.intent_id
                or feedback.cumulative_fill <= state.cumulative_fill
                or feedback.cumulative_fill > state.authorized
                or (
                    feedback.kind == "complete_fill"
                    and feedback.cumulative_fill != state.authorized
                )
            ):
                state.quarantined = True
                raise ValueError("invalid cumulative fill")
            delta = feedback.cumulative_fill - state.cumulative_fill
            if signal.action == "close" and abs(state.actual) < delta:
                state.quarantined = True
                raise ValueError("late close fill exceeds reconciled exposure")
            direction = (
                1
                if signal.action == "buy"
                else -1
                if signal.action == "sell"
                else (-1 if state.actual > 0 else 1)
            )
            updated = state.actual + direction * delta
            if feedback.position_after is not None and feedback.position_after != updated:
                state.quarantined = True
                raise ValueError("fill disagrees with reconciled position")
            state.actual = updated
            state.reconciled = state.actual
            state.cumulative_fill = feedback.cumulative_fill
            state.pending = state.authorized - state.cumulative_fill
            if feedback.kind == "complete_fill":
                state.terminal_intent = state.intent_id
                state.terminal_kind = feedback.kind
                state.terminal_fill = feedback.cumulative_fill
                state.terminal_authorized = state.authorized
                state.terminal_history[state.intent_id] = (
                    feedback.kind,
                    feedback.cumulative_fill,
                    state.authorized,
                )
                state.outstanding = None
                state.accepted = False
                state.authorized = state.pending = Fraction(0)
                state.intent_id = None
                state.order_expires_at = None
                state.submitted = False
                state.cumulative_fill = Fraction(0)
        elif feedback.kind == "signal_expired":
            if state.accepted or state.authorized or state.submitted:
                state.quarantined = True
                raise ValueError("signal expiry cannot terminate accepted or authorized work")
            state.outstanding = None
            state.accepted = False
        elif feedback.kind in {"cancellation", "order_expired"}:
            if (
                not state.submitted
                or feedback.intent_id != state.intent_id
                or feedback.cumulative_fill != state.cumulative_fill
            ):
                state.quarantined = True
                raise ValueError("terminal evidence does not match submitted intent")
            state.terminal_intent = state.intent_id
            state.terminal_kind = feedback.kind
            state.terminal_fill = feedback.cumulative_fill
            state.terminal_authorized = state.authorized
            state.terminal_history[state.intent_id] = (
                feedback.kind,
                feedback.cumulative_fill,
                state.authorized,
            )
            state.outstanding = None
            state.accepted = False
            state.authorized = state.pending = Fraction(0)
            state.intent_id = None
            state.order_expires_at = None
            state.submitted = False
            state.cumulative_fill = Fraction(0)
        elif feedback.kind in {
            "stop_loss_execution",
            "take_profit_execution",
            "external_position_closure",
        }:
            after = feedback.position_after
            if state.quarantined and after is not None:
                # Preserve the observation while the uncertain position and pending
                # liability remain reserved for explicit reviewed reconciliation.
                state.protective_observation = after
                state.feedback_sequence = feedback.sequence
                state.recent_feedback[feedback.event_id] = feedback
                self.audit(feedback)
                return
            if (
                after is None
                or state.actual == 0
                or abs(after) > abs(state.actual)
                or (state.actual != 0 and after != 0 and (after > 0) != (state.actual > 0))
            ):
                state.quarantined = True
                raise ValueError("protective feedback contradicts actual exposure")
            state.actual = state.reconciled = after
            if state.outstanding is not None:
                state.quarantined = True
                # A protective fill does not prove the pending order was cancelled.
        state.feedback_sequence = feedback.sequence
        state.recent_feedback[feedback.event_id] = feedback
        while len(state.recent_feedback) > self.dedup_retention:
            state.recent_feedback.popitem(last=False)
        if len(state.terminal_history) >= self.dedup_retention:
            state.quarantined = True
        try:
            self.audit(feedback)
        except Exception:
            state.quarantined = True
            raise

    def reviewed_reconcile(
        self,
        strategy_id: str,
        account: str,
        *,
        position: Fraction,
        review_id: str,
        terminal_confirmed: bool = False,
    ):
        """Synthetic explicit review seam; no production authentication is implied."""
        if not review_id:
            raise ValueError("review provenance required")
        state = self.states[(strategy_id, account)]
        if (
            state.outstanding is not None or state.accepted or state.authorized or state.submitted
        ) and not terminal_confirmed:
            raise ValueError("unresolved signal or order requires confirmed reconciliation")
        if state.intent_id is not None:
            state.terminal_intent = state.intent_id
            state.terminal_kind = "reviewed_terminal"
            state.terminal_fill = state.cumulative_fill
            state.terminal_authorized = state.authorized
            state.terminal_history[state.intent_id] = (
                "reviewed_terminal",
                state.cumulative_fill,
                state.authorized,
            )
        if len(state.terminal_history) >= self.dedup_retention:
            state.quarantined = True
        state.actual = state.reconciled = position
        state.outstanding = None
        state.accepted = False
        state.authorized = state.pending = state.cumulative_fill = Fraction(0)
        state.intent_id = None
        state.order_expires_at = None
        state.submitted = False
        state.quarantined = len(state.terminal_history) >= self.dedup_retention
        state.protective_observation = None

    def interrupt_feed(self, instrument: str, timeframe: str):
        scope = (instrument, timeframe)
        if scope not in self.allowed_scopes:
            raise ValueError("unsubscribed market scope")
        self.market_blocked.add(scope)
        self.audit(("feed_interrupted", scope))

    def recover_feed(self, instrument: str, timeframe: str, *, next_sequence: int):
        scope = (instrument, timeframe)
        prior = self.last_market.get(scope)
        if (
            scope not in self.market_blocked
            or next_sequence < 1
            or (prior is not None and next_sequence <= prior.sequence)
        ):
            raise ValueError("explicit forward recovery required")
        self.features = {key: value for key, value in self.features.items() if key[:2] != scope}
        self.feature_factory.reset(*scope)
        for strategy, _record in self.strategies.values():
            for component in strategy.components:
                if (
                    component.feature is not None
                    and (strategy.instrument, component.source_timeframe or strategy.timeframe)
                    == scope
                ):
                    self.feature_factory.register(*scope, component.feature)
                if (
                    component.other_feature is not None
                    and (strategy.instrument, component.source_timeframe or strategy.timeframe)
                    == scope
                ):
                    self.feature_factory.register(*scope, component.other_feature)
        self.previous_close.pop(scope, None)
        self.previous_means = {
            key: value for key, value in self.previous_means.items() if key[:2] != scope
        }
        self.edge_consumed = {
            key: value
            for key, value in self.edge_consumed.items()
            if not any(
                strategy.identity == key[0]
                and (strategy.instrument, component.source_timeframe) == scope
                and component.key == key[1]
                for strategy, _record in self.strategies.values()
                for component in strategy.components
            )
        }
        discarded = tuple(
            event for event in self.queue if (event.instrument, event.timeframe) == scope
        )
        self.queue = deque(
            event for event in self.queue if (event.instrument, event.timeframe) != scope
        )
        for event in discarded:
            self.audit(("reviewed_feed_recovery_discard", event))
        if prior is not None:
            self.last_market[scope] = BarEvent(next_sequence - 1, instrument, timeframe, prior.bar)
        self.market_blocked.remove(scope)
