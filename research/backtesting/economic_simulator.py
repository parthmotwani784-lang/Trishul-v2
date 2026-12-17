"""Bounded synthetic margin accounts. Financial values use exact fractions."""

from __future__ import annotations

from collections.abc import Callable
from copy import copy
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from functools import wraps
from typing import Literal


def number(value: Decimal) -> Fraction:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("finite Decimal required")
    return Fraction(value)


@dataclass(frozen=True)
class Instrument:
    symbol: str
    quote_currency: str
    contract_size: Decimal
    tick_size: Decimal
    tick_value: Decimal
    tick_value_currency: str
    point_size: Decimal
    pip_size: Decimal
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal
    session_start: time
    session_end: time
    rollover: time

    def __post_init__(self):
        if (
            not self.symbol
            or not self.quote_currency
            or self.tick_value_currency != self.quote_currency
        ):
            raise ValueError("explicit quote-valued instrument required")
        quantities = (
            self.contract_size,
            self.tick_size,
            self.tick_value,
            self.point_size,
            self.pip_size,
            self.volume_min,
            self.volume_max,
            self.volume_step,
        )
        if any(number(value) <= 0 for value in quantities):
            raise ValueError("positive instrument economics required")
        if self.volume_min > self.volume_max or number(self.volume_min) % number(self.volume_step):
            raise ValueError("invalid volume bounds")
        if number(self.tick_size) * number(self.contract_size) != number(self.tick_value):
            raise ValueError("linear tick value and contract size disagree")
        if self.session_start >= self.session_end:
            raise ValueError("session must be same-day UTC")


@dataclass(frozen=True)
class Quote:
    symbol: str
    event_at: datetime
    available_at: datetime
    bid: Decimal
    ask: Decimal
    conversion: Decimal
    conversion_at: datetime
    conversion_expires: datetime

    def validate(self):
        for value in (
            self.event_at,
            self.available_at,
            self.conversion_at,
            self.conversion_expires,
        ):
            if value.utcoffset() != timedelta(0):
                raise ValueError("UTC timestamps required")
        if not self.conversion_at <= self.available_at < self.conversion_expires:
            raise ValueError("conversion unavailable or stale")
        if (
            self.event_at > self.available_at
            or min(number(self.bid), number(self.ask), number(self.conversion)) <= 0
        ):
            raise ValueError("invalid quote")
        if self.bid > self.ask:
            raise ValueError("crossed quote")


@dataclass(frozen=True)
class AccountConfig:
    id: str
    currency: str
    starting_balance: Decimal
    leverage: Decimal
    risk_limit: Decimal
    latency: timedelta = timedelta(0)
    slippage: Decimal = Decimal(0)
    commission_per_lot: Decimal = Decimal(0)
    swap_per_lot_per_day: Decimal = Decimal(0)
    gap_stress: Decimal = Decimal(0)

    def __post_init__(self):
        if (
            not self.id
            or not self.currency
            or min(number(self.starting_balance), number(self.leverage), number(self.risk_limit))
            <= 0
        ):
            raise ValueError("invalid account")
        if min(
            number(self.slippage), number(self.commission_per_lot), number(self.gap_stress)
        ) < 0 or self.latency < timedelta(0):
            raise ValueError("invalid execution assumptions")
        number(self.swap_per_lot_per_day)


@dataclass(frozen=True)
class Order:
    id: str
    account: str
    symbol: str
    side: Literal["buy", "sell"]
    quantity: Decimal
    kind: Literal["market", "limit", "stop", "close"]
    created_at: datetime
    expires_at: datetime
    risk: Decimal
    trigger: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None

    def __post_init__(self):
        if self.side not in {"buy", "sell"} or self.kind not in {
            "market",
            "limit",
            "stop",
            "close",
        }:
            raise ValueError("invalid order")
        if (
            not self.id
            or self.created_at.utcoffset() != timedelta(0)
            or self.expires_at.utcoffset() != timedelta(0)
            or self.created_at >= self.expires_at
        ):
            raise ValueError("invalid order time or identity")
        if number(self.quantity) <= 0 or number(self.risk) < 0:
            raise ValueError("invalid quantity or risk")
        if (self.kind in {"limit", "stop"}) != (self.trigger is not None):
            raise ValueError("trigger required for pending orders")
        for value in (self.trigger, self.stop_loss, self.take_profit):
            if value is not None and number(value) <= 0:
                raise ValueError("positive price required")


@dataclass
class Lot:
    symbol: str
    side: str
    quantity: Fraction
    entry: Fraction
    risk: Fraction
    opened: datetime
    stop: Decimal | None
    take: Decimal | None
    mae: Fraction = Fraction(0)
    mfe: Fraction = Fraction(0)
    entry_fee: Fraction = Fraction(0)
    swap_cost: Fraction = Fraction(0)
    source_order_id: str = ""


@dataclass(frozen=True)
class LifecycleEvent:
    sequence: int
    account: str
    order_id: str
    symbol: str
    kind: str
    cumulative_fill: Fraction = Fraction(0)
    position_after: Fraction | None = None


@dataclass(frozen=True)
class CloseRecord:
    lifecycle_id: str
    symbol: str
    opened: datetime
    closed: datetime
    quantity: Fraction
    gross: Fraction
    entry_fee: Fraction
    exit_fee: Fraction
    swap: Fraction
    released_risk: Fraction


@dataclass
class Pending:
    order: Order
    remaining: Fraction
    liability: Fraction
    active: datetime


@dataclass
class Account:
    config: AccountConfig
    balance: Fraction
    lots: list[Lot] = field(default_factory=list)
    pending: list[Pending] = field(default_factory=list)
    realized: Fraction = Fraction(0)
    commissions: Fraction = Fraction(0)
    swap: Fraction = Fraction(0)
    trades: list = field(default_factory=list)
    close_records: list[CloseRecord] = field(default_factory=list)
    history: list = field(default_factory=list)


def atomic(method):
    """Journal mutable account rows; append-only histories are truncated on failure."""

    @wraps(method)
    def apply(self, *args, **kwargs):
        snapshots = {}
        for key, account in self.accounts.items():
            snapshots[key] = (
                account.balance,
                account.realized,
                account.commissions,
                account.swap,
                [copy(x) for x in account.lots],
                [copy(x) for x in account.pending],
                len(account.trades),
                len(account.close_records),
                len(account.history),
            )
        quotes = dict(self.quotes)
        prior_key = self.last_key
        rollovers = dict(self.day_rollover)
        new_order = (args[0] if args else kwargs.get("order")) if method.__name__ == "offer" else None
        new_id = new_order.id if new_order is not None else None
        existed = new_id in self.identities if new_id is not None else False
        event_count = len(self.events)
        lifecycle_count = len(self.lifecycle)
        prior_fill = self.last_fill_cap
        try:
            return method(self, *args, **kwargs)
        except Exception:
            self.quotes = quotes
            self.last_key = prior_key
            self.last_fill_cap = prior_fill
            self.day_rollover = rollovers
            if new_id is not None and not existed:
                self.identities.discard(new_id)
                self.order_identity.pop(new_id, None)
            del self.events[event_count:]
            del self.lifecycle[lifecycle_count:]
            for key, state in snapshots.items():
                account = self.accounts[key]
                (
                    account.balance,
                    account.realized,
                    account.commissions,
                    account.swap,
                    account.lots,
                    account.pending,
                    trades,
                    closes,
                    history,
                ) = state
                del account.trades[trades:]
                del account.close_records[closes:]
                del account.history[history:]
            raise

    return apply


class Simulation:
    """Synthetic position ledger; policy must explicitly allow each new risk offer."""

    def __init__(
        self,
        instruments: tuple[Instrument, ...],
        configs: tuple[AccountConfig, ...],
        portfolio_limit: Decimal,
        policy: Callable,
    ):
        self.instruments = {item.symbol: item for item in instruments}
        self.accounts = {item.id: Account(item, number(item.starting_balance)) for item in configs}
        if len(self.instruments) != len(instruments) or len(self.accounts) != len(configs):
            raise ValueError("duplicate instrument or account")
        self.limit = number(portfolio_limit)
        if self.limit <= 0 or not callable(policy):
            raise ValueError("portfolio and policy required")
        self.policy = policy
        self.quotes: dict[str, Quote] = {}
        self.last_key = None
        self.identities: set[str] = set()
        self.order_identity: dict[str, Order] = {}
        self.last_fill_cap: Fraction | None = None
        self.events: list = []
        self.lifecycle: list[LifecycleEvent] = []
        self.day_rollover: dict[tuple[str, str], datetime] = {}

    def liabilities(self, account: Account) -> Fraction:
        return sum((x.risk for x in account.lots), Fraction(0)) + sum(
            (x.liability for x in account.pending), Fraction(0)
        )

    def _position(self, account: Account, symbol: str) -> Fraction:
        return sum((lot.quantity * (1 if lot.side == "buy" else -1)
                    for lot in account.lots if lot.symbol == symbol), Fraction(0))

    def _emit(self, account: Account, order_id: str, kind: str,
              cumulative: Fraction = Fraction(0)):
        order = self.order_identity.get(order_id)
        symbol = order.symbol if order is not None else ""
        self.lifecycle.append(LifecycleEvent(len(self.lifecycle) + 1,
                                             account.config.id, order_id, symbol, kind,
                                             cumulative, self._position(account, symbol)))

    @atomic
    def offer(self, order: Order):
        if order.id in self.identities:
            if self.order_identity[order.id] == order:
                return
            raise ValueError("conflicting duplicate order")
        self.identities.add(order.id)
        self.order_identity[order.id] = order
        account = self.accounts[order.account]
        spec = self.instruments[order.symbol]
        quote = self.quotes.get(order.symbol)
        quantity = number(order.quantity)
        if quote is None or self.last_key is None or order.created_at != self.last_key[0]:
            raise ValueError("order must originate at the current available event")
        if (
            quote.available_at > order.created_at
            or not quote.conversion_at <= order.created_at < quote.conversion_expires
        ):
            raise ValueError("current quote and conversion required")
        if (
            quantity < number(spec.volume_min)
            or quantity > number(spec.volume_max)
            or quantity % number(spec.volume_step)
        ):
            raise ValueError("invalid volume")
        if order.kind != "close":
            risk = self._modeled_risk(account, spec, order, quote, quantity)
            if self.policy(account.config, order, quote) != "allow":
                self.events.append((order.id, "risk_denied"))
                self._emit(account, order.id, "order_rejected")
                return
            if (
                self.liabilities(account) + risk > number(account.config.risk_limit)
                or sum((self.liabilities(a) for a in self.accounts.values()), Fraction(0)) + risk
                > self.limit
            ):
                self.events.append((order.id, "risk_limit"))
                self._emit(account, order.id, "order_rejected")
                return
        else:
            risk = Fraction(0)
        account.pending.append(
            Pending(order, quantity, risk, order.created_at + account.config.latency)
        )
        self._emit(account, order.id, "order_accepted")

    @atomic
    def cancel(self, account_id: str, order_id: str):
        account = self.accounts[account_id]
        prior = len(account.pending)
        account.pending = [p for p in account.pending if p.order.id != order_id]
        self.events.append(
            (order_id, "canceled" if len(account.pending) < prior else "cancel_unavailable")
        )
        if len(account.pending) < prior:
            self._emit(account, order_id, "cancellation")

    def _modeled_risk(
        self, account: Account, spec: Instrument, order: Order, quote: Quote, quantity: Fraction
    ) -> Fraction:
        if order.stop_loss is None:
            raise ValueError("new risk requires an explicit protective stop")
        entry = number(quote.ask if order.side == "buy" else quote.bid)
        if order.trigger is not None:
            trigger = number(order.trigger)
            entry = max(entry, trigger) if order.side == "buy" else min(entry, trigger)
        spread = number(quote.ask) - number(quote.bid)
        adverse = number(account.config.slippage) + number(account.config.gap_stress)
        stop = number(order.stop_loss)
        distance = entry - stop if order.side == "buy" else stop - entry
        if distance <= 0:
            raise ValueError("stop must be adverse to entry")
        ticks = (distance + spread + 2 * adverse) / number(spec.tick_size)
        ticks = -(-ticks.numerator // ticks.denominator)
        rate = self._conversion(spec, account, quote)
        return quantity * (
            ticks * number(spec.tick_value) * rate + 2 * number(account.config.commission_per_lot)
        )

    def _conversion(self, spec: Instrument, account: Account, quote: Quote) -> Fraction:
        if spec.quote_currency == account.config.currency:
            if number(quote.conversion) != 1:
                raise ValueError("same-currency conversion must be one")
            return Fraction(1)
        if (
            self.last_key is not None
            and not quote.conversion_at <= self.last_key[0] < quote.conversion_expires
        ):
            raise ValueError("conversion stale at valuation time")
        return number(quote.conversion)

    def _pnl(
        self, lot: Lot, price: Fraction, quantity: Fraction, spec: Instrument, rate: Fraction
    ) -> Fraction:
        direction = 1 if lot.side == "buy" else -1
        return direction * (price - lot.entry) * number(spec.contract_size) * quantity * rate

    def _mark(self, account: Account):
        floating = Fraction(0)
        margin = Fraction(0)
        for lot in account.lots:
            quote = self.quotes[lot.symbol]
            spec = self.instruments[lot.symbol]
            rate = self._conversion(spec, account, quote)
            price = number(quote.bid if lot.side == "buy" else quote.ask)
            pnl = self._pnl(lot, price, lot.quantity, spec, rate)
            floating += pnl
            margin += (
                lot.quantity
                * number(spec.contract_size)
                * price
                * rate
                / number(account.config.leverage)
            )
            lot.mae = min(lot.mae, pnl)
            lot.mfe = max(lot.mfe, pnl)
        return account.balance + floating, margin

    def _close(self, account: Account, lot: Lot, quantity: Fraction, quote: Quote, at: datetime,
               *, reason: str = "discretionary"):
        spec = self.instruments[lot.symbol]
        rate = self._conversion(spec, account, quote)
        slip = number(account.config.slippage)
        price = number(quote.bid) - slip if lot.side == "buy" else number(quote.ask) + slip
        if price <= 0:
            raise ValueError("invalid slipped price")
        gross = self._pnl(lot, price, quantity, spec, rate)
        fee = quantity * number(account.config.commission_per_lot)
        account.balance += gross - fee
        account.realized += gross
        account.commissions += fee
        original = lot.quantity
        entry_fee = lot.entry_fee * quantity / original
        swap_cost = lot.swap_cost * quantity / original
        lot.entry_fee -= entry_fee
        lot.swap_cost -= swap_cost
        released = lot.risk * quantity / original
        lot.risk -= released
        lot.quantity -= quantity
        account.trades.append(
            (
                lot.symbol,
                lot.opened,
                at,
                quantity,
                gross,
                fee,
                lot.mae,
                lot.mfe,
                entry_fee,
                swap_cost,
                released,
            )
        )
        account.close_records.append(CloseRecord(
            lot.source_order_id, lot.symbol, lot.opened, at, quantity,
            gross, entry_fee, fee, swap_cost, released,
        ))
        if not lot.quantity:
            account.lots.remove(lot)
        if reason in {"stop_loss_execution", "take_profit_execution"}:
            self._emit(account, lot.source_order_id, reason)

    @atomic
    def on_quote(self, quote: Quote, *, max_fill: Decimal):
        quote.validate()
        spec = self.instruments[quote.symbol]
        fill_cap = number(max_fill)
        if fill_cap <= 0:
            raise ValueError("explicit positive liquidity required")
        key = (quote.available_at, quote.event_at, quote.symbol)
        if (
            self.last_key is not None
            and key == self.last_key
            and self.quotes.get(quote.symbol) == quote
        ):
            if self.last_fill_cap != fill_cap:
                raise ValueError("conflicting duplicate liquidity")
            return
        if self.last_key is not None and key <= self.last_key:
            raise ValueError("event order must be strict")
        self.last_key = key
        self.last_fill_cap = fill_cap
        self.quotes[quote.symbol] = quote
        for account in self.accounts.values():
            for item in list(account.pending):
                if item.order.symbol == quote.symbol and item.order.kind != "close":
                    try:
                        revised = self._modeled_risk(
                            account, spec, item.order, quote, item.remaining
                        )
                    except ValueError:
                        account.pending.remove(item)
                        self.events.append((item.order.id, "stop_invalidated"))
                        self._emit(account, item.order.id, "cancellation",
                                   number(item.order.quantity) - item.remaining)
                        continue
                    item.liability = max(item.liability, revised)
            for lot in account.lots:
                if lot.symbol == quote.symbol:
                    risk_order = Order(
                        "repricing",
                        account.config.id,
                        lot.symbol,
                        lot.side,
                        Decimal(lot.quantity.numerator) / Decimal(lot.quantity.denominator),
                        "market",
                        quote.available_at,
                        quote.available_at + timedelta(seconds=1),
                        Decimal(0),
                        stop_loss=lot.stop,
                    )
                    try:
                        current_risk = self._modeled_risk(
                            account, spec, risk_order, quote, lot.quantity
                        )
                    except ValueError:
                        current_risk = lot.risk
                    lot.risk = max(lot.risk, current_risk)
        for account in self.accounts.values():
            rate = self._conversion(spec, account, quote)
            for lot in list(account.lots):
                if lot.symbol != quote.symbol:
                    continue
                rollover = datetime.combine(
                    quote.available_at.date(), spec.rollover, tzinfo=quote.available_at.tzinfo
                )
                marker = (account.config.id, quote.symbol)
                prior = self.day_rollover.get(marker)
                previous_rollover = rollover - timedelta(days=1)
                if prior is not None and prior < previous_rollover:
                    raise ValueError("missing rollover observations")
                if prior is not None and prior < rollover <= quote.available_at:
                    charge = lot.quantity * number(account.config.swap_per_lot_per_day) * rate
                    account.balance -= charge
                    account.swap += charge
                    lot.swap_cost += charge
                mark = quote.bid if lot.side == "buy" else quote.ask
                stop_hit = (
                    lot.stop is not None
                    and (mark <= lot.stop if lot.side == "buy" else mark >= lot.stop)
                )
                take_hit = (
                    lot.take is not None
                    and (mark >= lot.take if lot.side == "buy" else mark <= lot.take)
                )
                if stop_hit or take_hit:
                    self._close(
                        account, lot, min(fill_cap, lot.quantity), quote, quote.available_at,
                        reason="stop_loss_execution" if stop_hit else "take_profit_execution",
                    )
            self.day_rollover[(account.config.id, quote.symbol)] = quote.available_at
            for item in list(account.pending):
                order = item.order
                if order.symbol != quote.symbol:
                    continue
                if order.kind != "close" and (
                    self.liabilities(account) > number(account.config.risk_limit)
                    or sum((self.liabilities(a) for a in self.accounts.values()), Fraction(0))
                    > self.limit
                ):
                    account.pending.remove(item)
                    self.events.append((order.id, "risk_repriced_over_limit"))
                    self._emit(account, order.id, "cancellation",
                               number(order.quantity) - item.remaining)
                    continue
                if quote.available_at >= order.expires_at:
                    account.pending.remove(item)
                    self.events.append((order.id, "expired"))
                    self._emit(account, order.id, "order_expired",
                               number(order.quantity) - item.remaining)
                    continue
                if (
                    quote.available_at <= order.created_at
                    or quote.available_at < item.active
                    or not (
                        quote.available_at.weekday() < 5
                        and spec.session_start <= quote.available_at.time() < spec.session_end
                    )
                ):
                    continue
                raw = quote.ask if order.side == "buy" else quote.bid
                if order.kind == "limit" and (
                    raw > order.trigger if order.side == "buy" else raw < order.trigger
                ):
                    continue
                if order.kind == "stop" and (
                    raw < order.trigger if order.side == "buy" else raw > order.trigger
                ):
                    continue
                quantity = min(fill_cap, item.remaining)
                if order.kind == "close":
                    eligible = [
                        lot
                        for lot in account.lots
                        if lot.symbol == order.symbol and lot.side != order.side
                    ]
                    for lot in eligible:
                        part = min(quantity, lot.quantity)
                        self._close(account, lot, part, quote, quote.available_at)
                        quantity -= part
                        item.remaining -= part
                        if not quantity:
                            break
                    if quantity:
                        account.pending.remove(item)
                        self.events.append((order.id, "close_remainder_rejected"))
                        cumulative = number(order.quantity) - item.remaining
                        if cumulative:
                            self._emit(account, order.id, "partial_fill", cumulative)
                        self._emit(account, order.id, "order_expired", cumulative)
                        continue
                else:
                    slip = number(account.config.slippage)
                    price = number(raw) + slip if order.side == "buy" else number(raw) - slip
                    if price <= 0 or (
                        order.kind == "limit"
                        and (
                            price > number(order.trigger)
                            if order.side == "buy"
                            else price < number(order.trigger)
                        )
                    ):
                        continue
                    equity, margin = self._mark(account)
                    needed = (
                        quantity
                        * number(spec.contract_size)
                        * price
                        * rate
                        / number(account.config.leverage)
                    )
                    fee = quantity * number(account.config.commission_per_lot)
                    if equity - margin < needed + fee:
                        account.pending.remove(item)
                        self.events.append((order.id, "margin_denied"))
                        self._emit(account, order.id, "cancellation",
                                   number(order.quantity) - item.remaining)
                        continue
                    liability = item.liability * quantity / item.remaining
                    account.lots.append(
                        Lot(
                            order.symbol,
                            order.side,
                            quantity,
                            price,
                            liability,
                            quote.available_at,
                            order.stop_loss,
                            order.take_profit,
                            entry_fee=fee,
                            source_order_id=order.id,
                        )
                    )
                    account.balance -= fee
                    account.commissions += fee
                    item.remaining -= quantity
                    item.liability -= liability
                cumulative = number(order.quantity) - item.remaining
                self._emit(account, order.id,
                           "complete_fill" if not item.remaining else "partial_fill",
                           cumulative)
                if not item.remaining:
                    account.pending.remove(item)
                    self.events.append((order.id, "filled"))
            equity, margin = self._mark(account)
            account.history.append(
                (quote.available_at, account.balance, equity, margin, equity - margin)
            )
