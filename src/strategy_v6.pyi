from collections.abc import Iterator
from datetime import datetime, time
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal

from research_factory import Bar
from shared_features import FeatureSpec, SharedFeatureFactory
from strategy_v5 import Approval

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

class Component:
    key: str
    category: Kind
    operation: str
    period: int
    threshold: Decimal
    source_timeframe: str | None
    session_start: time | None
    session_end: time | None
    feature: FeatureSpec | None
    other_feature: FeatureSpec | None
    lookback: int
    sequence_length: int
    def __init__(
        self,
        key: str,
        category: Kind,
        operation: str,
        period: int = ...,
        threshold: Decimal = ...,
        source_timeframe: str | None = ...,
        session_start: time | None = ...,
        session_end: time | None = ...,
        feature: FeatureSpec | None = ...,
        other_feature: FeatureSpec | None = ...,
        lookback: int = ...,
        sequence_length: int = ...,
    ) -> None: ...

class ComposedStrategy:
    name: str
    version: int
    instrument: str
    timeframe: str
    identity: str
    configuration_digest: str
    components: tuple[Any, ...]

class BarEvent:
    def __init__(
        self, sequence: int, instrument: str, timeframe: str, bar: Bar, complete: bool = ...
    ) -> None: ...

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
    expires_at: datetime
    quantity_proposal: Fraction
    reference_price: Decimal
    stop: Decimal | None
    take: Decimal | None
    feature_digest: str

class ExecutionFeedback:
    def __init__(
        self,
        event_id: str,
        sequence: int,
        kind: str,
        account: str,
        strategy_id: str,
        signal_id: str | None,
        intent_id: str | None = ...,
        cumulative_fill: Fraction = ...,
        position_after: Fraction | None = ...,
        authorized_quantity: Fraction | None = ...,
        order_expires_at: datetime | None = ...,
    ) -> None: ...

class AccountState:
    outstanding: AccountSignal | None
    accepted: bool
    reconciled: Fraction
    feedback_sequence: int

class Runtime:
    feature_factory: SharedFeatureFactory
    states: dict[tuple[str, str], AccountState]
    def __init__(
        self,
        strategies: tuple[ComposedStrategy, ...],
        approvals: tuple[Approval, ...],
        accounts: tuple[str, ...],
        **kwargs: Any,
    ) -> None: ...
    def on_market(self, event: BarEvent, *, now: datetime) -> tuple[AccountSignal, ...]: ...
    def on_feedback(self, feedback: ExecutionFeedback, *, at: datetime | None = ...) -> None: ...

def feature_combinations(
    *,
    name: str,
    instrument: str,
    timeframe: str,
    specifications: tuple[FeatureSpec, ...],
    thresholds: tuple[Decimal, ...],
    filters: tuple[Any, ...] = ...,
    limit: int = ...,
    stop_distance: Decimal = ...,
    take_distance: Decimal = ...,
    quantity: Decimal = ...,
) -> Iterator[ComposedStrategy]: ...
def executable_combinations(
    *,
    name: str,
    instrument: str,
    timeframe: str,
    variants: tuple[tuple[Component, ...], ...],
    limit: int = ...,
) -> Iterator[ComposedStrategy]: ...
