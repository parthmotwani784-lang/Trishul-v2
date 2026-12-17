"""Synthetic single-instrument event simulator. No execution authority."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import Literal

from trishul.contracts.market import ClosedBar, MarketEvent, Quote


@dataclass(frozen=True)
class Order:
    id: str
    side: Literal["buy", "sell"]
    quantity: Decimal
    kind: Literal["market", "limit", "stop"] = "market"
    limit: Decimal | None = None
    stop: Decimal | None = None
    take: Decimal | None = None

    def __post_init__(self):
        if (
            not self.id
            or self.side not in {"buy", "sell"}
            or self.kind not in {"market", "limit", "stop"}
        ):
            raise ValueError("invalid order identity or type")
        values = (self.quantity, self.limit, self.stop, self.take)
        if any(
            v is not None and (not isinstance(v, Decimal) or not v.is_finite() or v <= 0)
            for v in values
        ):
            raise ValueError("values must be positive finite Decimals")
        if (self.kind in {"limit", "stop"}) != (self.limit is not None):
            raise ValueError("price required exactly for limit and stop orders")


@dataclass(frozen=True)
class Cancel:
    """Cancel a previously queued synthetic order after the current event."""

    order_id: str


@dataclass(frozen=True)
class Config:
    initial_cash: Decimal
    latency: timedelta = timedelta(0)
    slippage: Decimal = Decimal(0)
    commission_per_unit: Decimal = Decimal(0)
    swap_per_unit_per_event: Decimal = Decimal(0)
    max_fill: Decimal = Decimal("1000000")
    reject_ids: frozenset[str] = frozenset()

    def __post_init__(self):
        values = (
            self.initial_cash,
            self.slippage,
            self.commission_per_unit,
            self.swap_per_unit_per_event,
            self.max_fill,
        )
        if any(not isinstance(v, Decimal) or not v.is_finite() for v in values):
            raise ValueError("configuration requires finite Decimal values")
        if (
            self.initial_cash <= 0
            or self.max_fill <= 0
            or min(self.slippage, self.commission_per_unit) < 0
            or self.latency < timedelta(0)
        ):
            raise ValueError("invalid simulation parameters")


@dataclass
class Pending:
    order: Order
    active_at: datetime
    remaining: Decimal


@dataclass
class Result:
    cash: Decimal
    initial_cash: Decimal
    position: Decimal = Decimal(0)
    fills: list = field(default_factory=list)
    events: list = field(default_factory=list)
    equity: list = field(default_factory=list)
    costs: Decimal = Decimal(0)


def simulate(
    events: list[MarketEvent],
    strategy: Callable,
    config: Config,
    risk_adapter: Callable | None = None,
) -> Result:
    """Strategy sees one available event at a time. Orders match on later events."""
    result = Result(config.initial_cash, config.initial_cash)
    pending: list[Pending] = []
    brackets = []
    ids: set[str] = set()
    last = None
    instrument = None
    with localcontext() as ctx:
        ctx.prec = 80
        for event in events:
            event = MarketEvent.model_validate(event)
            if event.environment != "offline":
                raise ValueError("offline events only")
            if instrument is None:
                instrument = event.instrument_id
            if event.instrument_id != instrument:
                raise ValueError("single instrument only")
            key = (event.received_at, event.event_at, event.market_event_id)
            if last is not None and key <= last:
                raise ValueError("events must be strictly ordered by availability, event time, id")
            last = key
            if isinstance(event.data, Quote):
                quote = event.data
            elif isinstance(event.data, ClosedBar):
                # Explicit synthetic close-only quote. Intrabar paths are unavailable.
                quote = Quote(
                    schema_version=1, kind="quote", bid=event.data.close, ask=event.data.close
                )
            else:
                raise ValueError("trade prints cannot establish bid/ask")
            open_brackets = []
            for side, quantity, stop, take, entry_time in brackets:
                mark = quote.bid if side == "buy" else quote.ask
                triggered = event.received_at > entry_time and (
                    (stop is not None and (mark <= stop if side == "buy" else mark >= stop))
                    or (take is not None and (mark >= take if side == "buy" else mark <= take))
                )
                if not triggered:
                    open_brackets.append((side, quantity, stop, take, entry_time))
                    continue
                available = max(Decimal(0), result.position if side == "buy" else -result.position)
                close_quantity = min(quantity, available, config.max_fill)
                if close_quantity:
                    price = mark - config.slippage if side == "buy" else mark + config.slippage
                    if price <= 0:
                        raise ValueError("nonpositive protective price")
                    signed = -close_quantity if side == "buy" else close_quantity
                    fee = close_quantity * config.commission_per_unit
                    result.cash -= signed * price + fee
                    result.position += signed
                    result.costs += fee + close_quantity * config.slippage
                    result.fills.append(
                        (
                            event.received_at,
                            "protective",
                            "sell" if side == "buy" else "buy",
                            close_quantity,
                            price,
                            fee,
                        )
                    )
                if quantity > close_quantity and available > close_quantity:
                    open_brackets.append((side, quantity - close_quantity, stop, take, entry_time))
            brackets = open_brackets
            remaining_orders = []
            for item in pending:
                order = item.order
                price = (
                    quote.ask + config.slippage
                    if order.side == "buy"
                    else quote.bid - config.slippage
                )
                executable = (
                    order.kind == "market"
                    or (order.kind == "limit" and order.side == "buy" and price <= order.limit)
                    or (order.kind == "limit" and order.side == "sell" and price >= order.limit)
                    or (order.kind == "stop" and order.side == "buy" and price >= order.limit)
                    or (order.kind == "stop" and order.side == "sell" and price <= order.limit)
                )
                if event.received_at < item.active_at or not executable:
                    remaining_orders.append(item)
                    continue
                if price <= 0:
                    raise ValueError("slippage produces nonpositive price")
                quantity = min(item.remaining, config.max_fill)
                signed = quantity if order.side == "buy" else -quantity
                fee = quantity * config.commission_per_unit
                result.cash -= signed * price + fee
                if order.stop is not None or order.take is not None:
                    if result.position and (result.position > 0) != (signed > 0):
                        raise ValueError("bracket entry cannot offset another position")
                    brackets.append(
                        (order.side, quantity, order.stop, order.take, event.received_at)
                    )
                result.position += signed
                result.costs += fee + quantity * config.slippage
                result.fills.append((event.received_at, order.id, order.side, quantity, price, fee))
                item.remaining -= quantity
                if item.remaining:
                    remaining_orders.append(item)
            pending = remaining_orders
            # Swap is an explicit signed cash charge per quote event, not a real rollover model.
            swap = abs(result.position) * config.swap_per_unit_per_event
            result.cash -= swap
            result.costs += swap
            result.equity.append(
                (
                    event.received_at,
                    result.cash,
                    result.cash
                    + result.position * (quote.bid if result.position >= 0 else quote.ask),
                )
            )
            for order in strategy(event):
                if isinstance(order, Cancel):
                    matched = [item for item in pending if item.order.id == order.order_id]
                    pending = [item for item in pending if item.order.id != order.order_id]
                    result.events.append(
                        (
                            event.received_at,
                            order.order_id,
                            "canceled" if matched else "cancel_unavailable",
                        )
                    )
                    continue
                if not isinstance(order, Order):
                    raise ValueError("unsupported strategy instruction")
                if order.id in ids:
                    raise ValueError("duplicate order id")
                ids.add(order.id)
                if risk_adapter is not None and not risk_adapter(event, order):
                    result.events.append((event.received_at, order.id, "risk_denied"))
                    continue
                if order.id in config.reject_ids:
                    result.events.append((event.received_at, order.id, "rejected"))
                    continue
                pending.append(Pending(order, event.received_at + config.latency, order.quantity))
        result.events.extend((last[0], item.order.id, "unfilled") for item in pending)
    return result


def drawdown(values):
    peak = None
    maximum = Decimal(0)
    for value in values:
        peak = value if peak is None else max(peak, value)
        maximum = max(maximum, peak - value)
    return maximum


def metrics(result: Result):
    """Account values plus fill-derived counts. Trade-level metrics need closed-lot matching."""
    return {
        "net_profit": result.equity[-1][2] - result.initial_cash if result.equity else None,
        "return": (result.equity[-1][2] / result.initial_cash - 1) if result.equity else None,
        "max_balance_drawdown": drawdown([result.initial_cash, *(row[1] for row in result.equity)]),
        "max_equity_drawdown": drawdown([result.initial_cash, *(row[2] for row in result.equity)]),
        "execution_costs": result.costs,
        "profit_factor": None,
        "win_rate": None,
        "risk_reward": None,
        "expectancy": None,
        "sharpe": None,
        "sortino": None,
        "recovery_factor": None,
        "consecutive_losses": None,
        "trade_duration": None,
        "exposure": None,
        "rule_violations": None,
    }


def chronological_split(events, train_end, holdout_start):
    if train_end >= holdout_start:
        raise ValueError("require a positive embargo")
    train = [e for e in events if e.received_at < train_end]
    holdout = [e for e in events if e.received_at >= holdout_start]
    return train, holdout
