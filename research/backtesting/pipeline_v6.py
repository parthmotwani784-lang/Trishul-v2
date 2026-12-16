"""Small synthetic bridge from composed strategy to actual economic simulator results."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

from economic_simulator import AccountConfig, Instrument, Order, Quote, Simulation
from research_factory import Bar
from strategy_v5 import Approval, digest
from strategy_v6 import BarEvent, ComposedStrategy, ExecutionFeedback, Runtime
from trade_analytics import lifecycle_summary, portfolio
from validation_v3 import reproducible_report


def fixture_approval(strategy: ComposedStrategy) -> Approval:
    return Approval(strategy.identity, strategy.configuration_digest,
                    "synthetic_fixture_reviewer", digest("v6 synthetic evidence"), "active")


def simulate_composed(strategy: ComposedStrategy, bars: tuple[Bar, ...], instrument: Instrument,
                      accounts: tuple[AccountConfig, ...], *, spread: Decimal,
                      max_fill: Decimal, portfolio_limit: Decimal,
                      authorized_quantities: dict[str, Fraction] | None = None):
    """Route explicit synthetic simulator lifecycle events to the V7 runtime."""
    if not 3 <= len(bars) <= 512 or spread < 0 or not accounts:
        raise ValueError("bounded replay required")
    rt = Runtime((strategy,), (fixture_approval(strategy),), tuple(a.id for a in accounts))
    sim = Simulation((instrument,), accounts, portfolio_limit, lambda *_: "allow")
    requested = authorized_quantities or {}
    if set(requested) - {a.id for a in accounts}:
        raise ValueError("unknown account authorization fixture")
    signals_by_order = {}
    cursor = 0

    def feedback(account, kind, *, signal=None, intent=None, cumulative=Fraction(0),
                 position_after=None, authorized=None, order_expiry=None,
                 event_id=None, at=None):
        state = rt.states[strategy.identity, account]
        signal = signal or state.outstanding
        sequence = state.feedback_sequence + 1
        row = ExecutionFeedback(
            event_id or digest((strategy.identity, account, sequence, kind)),
            sequence, kind, account, strategy.identity,
            signal.id if signal else None, intent, cumulative, position_after,
            authorized, order_expiry,
        )
        rt.on_feedback(row, at=at)
        return row

    def deliver_lifecycle():
        nonlocal cursor
        for event in sim.lifecycle[cursor:]:
            signal = signals_by_order.get(event.order_id)
            if event.kind == "order_accepted":
                continue
            if event.kind == "order_rejected":
                feedback(event.account, "order_rejected", signal=signal,
                         intent=event.order_id, event_id=f"sim:{event.sequence}")
            elif event.kind in {"partial_fill", "complete_fill"}:
                feedback(event.account, event.kind, signal=signal,
                         intent=event.order_id, cumulative=event.cumulative_fill,
                         position_after=event.position_after,
                         event_id=f"sim:{event.sequence}")
            elif event.kind in {"cancellation", "order_expired"}:
                feedback(event.account, event.kind, signal=signal,
                         intent=event.order_id, cumulative=event.cumulative_fill,
                         event_id=f"sim:{event.sequence}")
            elif event.kind in {"stop_loss_execution", "take_profit_execution"}:
                feedback(event.account, event.kind,
                         position_after=event.position_after,
                         event_id=f"sim:{event.sequence}")
            else:
                raise ValueError("unsupported simulator lifecycle event")
        cursor = len(sim.lifecycle)

    emitted = []
    for index, bar in enumerate(bars):
        quote = Quote(instrument.symbol, bar.event_at, bar.available_at,
                      bar.close - spread / 2, bar.close + spread / 2,
                      Decimal(1), bar.available_at,
                      bar.available_at + timedelta(minutes=3))
        sim.on_quote(quote, max_fill=max_fill)
        deliver_lifecycle()
        for signal in rt.on_market(
            BarEvent(index + 1, instrument.symbol, strategy.timeframe, bar),
            now=bar.available_at,
        ):
            emitted.append(signal)
            feedback(signal.account, "signal_accepted", signal=signal,
                     at=bar.available_at)
            order_id = digest((signal.id, "synthetic_order"))
            quantity = requested.get(signal.account, signal.quantity_proposal)
            if not isinstance(quantity, Fraction) or not 0 < quantity <= signal.quantity_proposal:
                raise ValueError("invalid account-specific authorization fixture")
            if signal.action == "close":
                state = rt.states[strategy.identity, signal.account]
                side = "sell" if state.actual > 0 else "buy"
            else:
                side = signal.action
            order_expiry = signal.expires_at + timedelta(minutes=2)
            request = Order(
                order_id, signal.account, instrument.symbol, side,
                Decimal(quantity.numerator) / Decimal(quantity.denominator),
                "close" if signal.action == "close" else "market",
                bar.available_at, order_expiry, Decimal(0),
                stop_loss=signal.stop, take_profit=signal.take,
            )
            signals_by_order[order_id] = signal
            sim.offer(request)
            accepted = sim.lifecycle[-1].kind == "order_accepted"
            if accepted:
                feedback(signal.account, "order_authorized", signal=signal,
                         intent=order_id, authorized=quantity,
                         order_expiry=order_expiry, at=bar.available_at)
                feedback(signal.account, "order_submitted", signal=signal,
                         intent=order_id, at=bar.available_at)
            deliver_lifecycle()
    return sim, rt, tuple(emitted)

def screen_composed(strategies: tuple[ComposedStrategy, ...], bars: tuple[Bar, ...],
                    instrument: Instrument, account: AccountConfig, *,
                    spread: Decimal, max_fill: Decimal, portfolio_limit: Decimal,
                    minimum_trades: int = 1):
    if not 1 <= len(strategies) <= 32:
        raise ValueError("bounded candidate batch required")
    results = []
    for strategy in strategies:
        sim, _rt, signals = simulate_composed(strategy, bars, instrument, (account,),
                                               spread=spread, max_fill=max_fill,
                                               portfolio_limit=portfolio_limit)
        metrics = portfolio(sim.accounts)[account.id]
        lifecycle = lifecycle_summary(sim.accounts[account.id])
        reasons = []
        if lifecycle["complete_trade_count"] < minimum_trades:
            reasons.append("minimum_complete_trades")
        if lifecycle["marked_net"] < 0:
            reasons.append("negative_marked_net")
        results.append({"strategy": strategy.identity,
                        "status": "rejected" if reasons else "screened",
                        "reasons": reasons, "closed_net": metrics["closed_net"],
                        "fragments": len(metrics["fragments"]),
                        "complete_trades": lifecycle["complete_trade_count"],
                        "complete_trade_net": lifecycle["complete_trade_net"],
                        "marked_net": lifecycle["marked_net"],
                        "marked_equity": lifecycle["equity"],
                        "max_equity_drawdown": lifecycle["max_equity_drawdown"],
                        "open_lifecycles": lifecycle["open_lifecycles"],
                        "signals": len(signals),
                        "open_liability": sim.liabilities(sim.accounts[account.id]),
                        "accuracy": "synthetic_quote_simulator"})
    return tuple(sorted(results, key=lambda row: (
        row["status"] != "screened", -row["marked_net"], row["strategy"])))


def validate_composed(strategy: ComposedStrategy, train: tuple[Bar, ...],
                      validation: tuple[Bar, ...], instrument: Instrument,
                      account: AccountConfig, *, spread: Decimal,
                      max_fill: Decimal, portfolio_limit: Decimal):
    if not train or not validation or train[-1].available_at >= validation[0].event_at:
        raise ValueError("strict chronological partitions required")
    rows = []
    for partition in (train, validation):
        sim, _rt, _signals = simulate_composed(
            strategy, partition, instrument, (account,), spread=spread,
            max_fill=max_fill, portfolio_limit=portfolio_limit)
        result = portfolio(sim.accounts)[account.id]
        lifecycle = lifecycle_summary(sim.accounts[account.id])
        rows.append({"closed_net": str(result["closed_net"]),
                     "fragments": len(result["fragments"]),
                     "complete_trades": lifecycle["complete_trade_count"],
                     "complete_trade_net": str(lifecycle["complete_trade_net"]),
                     "marked_net": str(lifecycle["marked_net"]),
                     "max_equity_drawdown": str(lifecycle["max_equity_drawdown"]),
                     "open_liability": str(sim.liabilities(sim.accounts[account.id]))})
    return reproducible_report(strategy.configuration_digest,
                               digest(tuple(b.model_dump(mode="json") for b in validation)),
                               seed=0, metrics={"train": rows[0], "validation": rows[1],
                                                "status": "awaiting_independent_review"},
                               attempts=1)
