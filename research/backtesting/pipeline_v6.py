"""Small synthetic bridge from composed strategy to actual economic simulator results."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

from economic_simulator import AccountConfig, Instrument, Order, Quote, Simulation
from research_factory import Bar
from strategy_v5 import Approval, digest
from strategy_v6 import BarEvent, ComposedStrategy, ExecutionFeedback, Runtime
from trade_analytics import portfolio
from validation_v3 import reproducible_report


def fixture_approval(strategy: ComposedStrategy) -> Approval:
    return Approval(strategy.identity, strategy.configuration_digest,
                    "synthetic_fixture_reviewer", digest("v6 synthetic evidence"), "active")


def simulate_composed(strategy: ComposedStrategy, bars: tuple[Bar, ...], instrument: Instrument,
                      accounts: tuple[AccountConfig, ...], *, spread: Decimal,
                      max_fill: Decimal, portfolio_limit: Decimal):
    """Synthetic feedback is inferred from simulator state; no broker semantics claimed."""
    if not 3 <= len(bars) <= 512 or spread < 0 or not accounts:
        raise ValueError("bounded replay required")
    rt = Runtime((strategy,), (fixture_approval(strategy),), tuple(a.id for a in accounts))
    sim = Simulation((instrument,), accounts, portfolio_limit, lambda *_: "allow")
    links = {}

    def feedback(account, kind, *, signal=None, intent=None, cumulative=Fraction(0),
                 position_after=None):
        state = rt.states[strategy.identity, account]
        signal = signal or state.outstanding
        sequence = state.feedback_sequence + 1
        row = ExecutionFeedback(digest((strategy.identity, account, sequence, kind)),
                                sequence, kind, account, strategy.identity,
                                signal.id if signal else None, intent, cumulative,
                                position_after)
        rt.on_feedback(row, at=signal.available_at if signal is not None else None)

    def simulator_position(account):
        return sum((lot.quantity * (1 if lot.side == "buy" else -1)
                    for lot in sim.accounts[account].lots), Fraction(0))

    emitted = []
    for index, bar in enumerate(bars):
        quote = Quote(instrument.symbol, bar.event_at, bar.available_at,
                      bar.close - spread / 2, bar.close + spread / 2,
                      Decimal(1), bar.available_at,
                      bar.available_at + timedelta(minutes=3))
        sim.on_quote(quote, max_fill=max_fill)
        for account in accounts:
            key = (strategy.identity, account.id)
            state = rt.states[key]
            actual = simulator_position(account.id)
            link = links.get(key)
            if link is None:
                if actual != state.actual:
                    if abs(actual) > abs(state.actual):
                        feedback(account.id, "reconciliation_mismatch", position_after=actual)
                    else:
                        feedback(account.id, "external_position_closure", position_after=actual)
                continue
            signal, order_id, base = link
            if signal.action == "close":
                cumulative = abs(base) - abs(actual)
            else:
                cumulative = abs(actual) - abs(base)
            if cumulative > state.cumulative_fill:
                kind = "complete_fill" if cumulative == state.authorized else "partial_fill"
                feedback(account.id, kind, signal=signal, intent=order_id,
                         cumulative=cumulative)
                if kind == "complete_fill":
                    links.pop(key)
                    continue
            if cumulative < state.cumulative_fill:
                sim.cancel(account.id, order_id)
                feedback(account.id, "external_position_closure", position_after=actual)
                links.pop(key)
                continue
            if not any(p.order.id == order_id for p in sim.accounts[account.id].pending):
                feedback(account.id, "expiration", signal=signal, intent=order_id)
                links.pop(key)
        for signal in rt.on_market(BarEvent(index + 1, instrument.symbol, strategy.timeframe, bar),
                                   now=bar.available_at):
            emitted.append(signal)
            state = rt.states[strategy.identity, signal.account]
            feedback(signal.account, "signal_accepted", signal=signal)
            order_id = digest((signal.id, "synthetic_order"))
            if signal.action == "close":
                side = "sell" if state.actual > 0 else "buy"
                quantity = signal.quantity_proposal
            else:
                side = signal.action
                quantity = Fraction(strategy.quantity)
            request = Order(order_id, signal.account, instrument.symbol, side,
                            Decimal(quantity.numerator) / Decimal(quantity.denominator),
                            "close" if signal.action == "close" else "market",
                            bar.available_at, signal.expires_at, Decimal(0),
                            stop_loss=signal.stop, take_profit=signal.take)
            before = len(sim.accounts[signal.account].pending)
            sim.offer(request)
            if len(sim.accounts[signal.account].pending) == before:
                feedback(signal.account, "order_rejected", signal=signal)
                continue
            feedback(signal.account, "order_authorized", signal=signal, intent=order_id)
            feedback(signal.account, "order_submitted", signal=signal, intent=order_id)
            links[strategy.identity, signal.account] = (signal, order_id, state.actual)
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
        reasons = []
        if len(metrics["fragments"]) < minimum_trades:
            reasons.append("minimum_closed_fragments")
        if metrics["closed_net"] < 0:
            reasons.append("negative_closed_net")
        results.append({"strategy": strategy.identity,
                        "status": "rejected" if reasons else "screened",
                        "reasons": reasons, "closed_net": metrics["closed_net"],
                        "fragments": len(metrics["fragments"]),
                        "signals": len(signals),
                        "open_liability": sim.liabilities(sim.accounts[account.id]),
                        "accuracy": "synthetic_quote_simulator"})
    return tuple(sorted(results, key=lambda row: (
        row["status"] != "screened", -row["closed_net"], row["strategy"])))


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
        rows.append({"closed_net": str(result["closed_net"]),
                     "fragments": len(result["fragments"]),
                     "open_liability": str(sim.liabilities(sim.accounts[account.id]))})
    return reproducible_report(strategy.configuration_digest,
                               digest(tuple(b.model_dump(mode="json") for b in validation)),
                               seed=0, metrics={"train": rows[0], "validation": rows[1],
                                                "status": "awaiting_independent_review"},
                               attempts=1)
