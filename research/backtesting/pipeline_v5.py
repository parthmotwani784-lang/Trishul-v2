"""Bounded synthetic strategy screening, simulation and validation orchestration."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

from economic_simulator import AccountConfig, Instrument, Order, Quote, Simulation
from research_factory import Bar, trade_metrics
from strategy_v5 import Approval, ExecutableStrategy, StrategyRuntime, digest
from validation_v3 import reproducible_report


class SyntheticDecision:
    """Offline signal freshness and account eligibility, not financial authority."""

    def __init__(self, eligible_accounts: frozenset[str]):
        self.eligible_accounts = eligible_accounts
        self.accepted: set[tuple[str, str]] = set()

    def admit(self, signal, account: str, *, at):
        if account not in self.eligible_accounts or not signal.generated_at <= at < signal.expires_at:
            return False
        key = (signal.id, account)
        if key in self.accepted:
            return False
        self.accepted.add(key)
        return True


def research_approval(strategy: ExecutableStrategy) -> Approval:
    """Explicit synthetic fixture only; never a production approval."""
    return Approval(strategy.identity, strategy.configuration_digest,
                    "synthetic_fixture_reviewer", digest("synthetic_fixture_evidence"), "active")


def screen_strategy(strategy: ExecutableStrategy, bars: tuple[Bar, ...], *,
                    cost_per_side: Decimal, minimum_trades: int = 1,
                    minimum_net: Decimal = Decimal(0)) -> dict:
    """Candidate-specific mid-price screen; excludes margin and fill realism."""
    if not 2 <= len(bars) <= 2048 or cost_per_side < 0 or minimum_trades < 1:
        raise ValueError("bounded valid screen required")
    runtime = StrategyRuntime((strategy,), (research_approval(strategy),))
    entry = None
    side = None
    profits = []
    equity = Decimal(0)
    peak = Decimal(0)
    drawdown = Decimal(0)
    for bar in bars:
        for signal in runtime.on_bar(strategy.instrument, strategy.timeframe, bar):
            if signal.action == "close" and entry is not None:
                gain = (bar.close - entry) * (1 if side == "buy" else -1)
                value = gain - 2 * cost_per_side
                profits.append(value)
                equity += value
                entry = side = None
            elif signal.action in {"buy", "sell"}:
                entry, side = bar.close, signal.action
        mark = equity + ((bar.close - entry) * (1 if side == "buy" else -1)
                         - 2 * cost_per_side if entry is not None else Decimal(0))
        peak = max(peak, mark)
        drawdown = max(drawdown, peak - mark)
    if entry is not None:
        profits.append((bars[-1].close - entry) * (1 if side == "buy" else -1)
                       - 2 * cost_per_side)
    net = sum(profits, Decimal(0))
    reasons = []
    if len(profits) < minimum_trades:
        reasons.append("minimum_trades")
    if net < minimum_net:
        reasons.append("minimum_net")
    return {"strategy": strategy.identity, "status": "rejected" if reasons else "screened",
            "reasons": reasons, "trades": len(profits), "net": net,
            "max_marked_drawdown": drawdown, "trade_metrics": trade_metrics(tuple(profits)),
            "accuracy": "mid_price_screen_only"}


def screen_batch(strategies, bars, *, cost_per_side: Decimal,
                 minimum_trades: int = 1, limit: int = 32):
    if not 1 <= limit <= 128:
        raise ValueError("invalid batch limit")
    results = []
    for strategy in strategies:
        if len(results) >= limit:
            raise ValueError("screen batch bound exceeded")
        try:
            result = screen_strategy(strategy, bars, cost_per_side=cost_per_side,
                                     minimum_trades=minimum_trades)
        except (ValueError, PermissionError) as exc:
            result = {"strategy": strategy.identity, "status": "deferred",
                      "reasons": [type(exc).__name__], "net": Decimal(0)}
        results.append(result)
    return tuple(sorted(results, key=lambda x: (x["status"] != "screened", -x["net"], x["strategy"])))


def simulate_strategy(strategy: ExecutableStrategy, bars: tuple[Bar, ...],
                      instrument: Instrument, accounts: tuple[AccountConfig, ...], *,
                      spread: Decimal, portfolio_limit: Decimal,
                      max_fill: Decimal):
    """Run the same evaluator through synthetic quote, policy and order events."""
    if not 3 <= len(bars) <= 2048 or spread < 0 or not accounts:
        raise ValueError("bounded synthetic replay required")
    runtime = StrategyRuntime((strategy,), (research_approval(strategy),))
    sim = Simulation((instrument,), accounts, portfolio_limit, lambda *_: "allow")
    decision = SyntheticDecision(frozenset(account.id for account in accounts))
    emitted = []
    for bar in bars:
        quote = Quote(instrument.symbol, bar.event_at, bar.available_at,
                      bar.close - spread / 2, bar.close + spread / 2,
                      Decimal(1), bar.available_at,
                      bar.available_at + timedelta(minutes=2))
        sim.on_quote(quote, max_fill=max_fill)
        signals = runtime.on_bar(instrument.symbol, strategy.timeframe, bar)
        emitted.extend(signals)
        for signal in signals:
            if not signal.generated_at < signal.expires_at:
                continue
            for account in accounts:
                if not decision.admit(signal, account.id, at=bar.available_at):
                    continue
                state = sim.accounts[account.id]
                if signal.action == "close":
                    lots = [lot for lot in state.lots if lot.symbol == signal.instrument]
                    if not lots:
                        continue
                    side = "sell" if lots[0].side == "buy" else "buy"
                    quantity = sum((lot.quantity for lot in lots), Fraction(0))
                    order = Order(digest((signal.id, account.id, "close")), account.id,
                                  signal.instrument, side, Decimal(quantity.numerator) /
                                  Decimal(quantity.denominator), "close", bar.available_at,
                                  signal.expires_at, Decimal(0))
                else:
                    order = Order(digest((signal.id, account.id, "entry")), account.id,
                                  signal.instrument, signal.action, strategy.quantity,
                                  "market", bar.available_at, signal.expires_at,
                                  Decimal(0), stop_loss=signal.stop,
                                  take_profit=signal.take)
                sim.offer(order)
    return sim, tuple(emitted)


def validate_strategy(strategy: ExecutableStrategy, train: tuple[Bar, ...],
                      validation: tuple[Bar, ...], *, cost: Decimal,
                      attempt_count: int = 1):
    """Actual separated candidate screens; descriptive research evidence only."""
    if not train or not validation or train[-1].available_at >= validation[0].event_at:
        raise ValueError("chronological nonoverlapping partitions required")
    first = screen_strategy(strategy, train, cost_per_side=cost)
    second = screen_strategy(strategy, validation, cost_per_side=cost)
    metrics = {"train_net": str(first["net"]), "validation_net": str(second["net"]),
               "train_trades": first["trades"], "validation_trades": second["trades"],
               "status": "awaiting_independent_review"}
    return reproducible_report(strategy.configuration_digest,
                               digest(tuple(b.model_dump(mode="json") for b in validation)),
                               seed=0, metrics=metrics, attempts=attempt_count)
