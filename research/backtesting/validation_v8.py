"""Bounded validation of actual synthetic strategy lifecycles, never sealed holdout."""

from __future__ import annotations

from decimal import Decimal

from economic_simulator import AccountConfig, Instrument
from pipeline_v6 import simulate_composed
from research_factory import Bar, bootstrap_blocks, walk_forward
from strategy_v6 import ComposedStrategy
from trade_analytics import lifecycle_summary


def validate_actual(
    strategy: ComposedStrategy,
    bars: tuple[Bar, ...],
    instrument: Instrument,
    account: AccountConfig,
    *,
    partition: str,
    spread: Decimal,
    max_fill: Decimal,
    portfolio_limit: Decimal,
    train: int,
    test: int,
    step: int,
    sensitivity: tuple[ComposedStrategy, ...] = (),
    stress_spreads: tuple[Decimal, ...] = (),
    seed: int = 0,
):
    """Walk-forward, complete-trade bootstrap, parameter and execution stress."""
    if (
        partition not in {"research", "validation"}
        or not 6 <= len(bars) <= 128
        or not 1 <= train < len(bars)
        or not 3 <= test <= len(bars) - train
        or not 1 <= step <= 32
        or len(sensitivity) > 8
        or len(stress_spreads) > 8
        or any(x < spread for x in stress_spreads)
    ):
        raise ValueError("bounded unsealed validation inputs required")

    def replay(candidate, rows, cost):
        sim, _runtime, signals = simulate_composed(
            candidate,
            rows,
            instrument,
            (account,),
            spread=cost,
            max_fill=max_fill,
            portfolio_limit=portfolio_limit,
        )
        summary = lifecycle_summary(sim.accounts[account.id])
        return {
            "marked_net": summary["marked_net"],
            "max_equity_drawdown": summary["max_equity_drawdown"],
            "complete_trades": summary["complete_trade_count"],
            "complete_trade_net": summary["complete_trade_net"],
            "open_liability": sim.liabilities(sim.accounts[account.id]),
            "signals": len(signals),
            "trade_profits": tuple(row["net"] for row in summary["complete_trades"]),
        }

    folds = []
    for start, middle, end in walk_forward(
        len(bars), train=train, test=test, step=step, anchored=False
    ):
        if len(folds) == 8:
            break
        folds.append(
            {
                "bounds": (start, middle, end),
                "train": replay(strategy, bars[start:middle], spread),
                "test": replay(strategy, bars[middle:end], spread),
            }
        )
    profits = tuple(
        Decimal(x.numerator) / Decimal(x.denominator)
        for fold in folds
        for x in fold["test"]["trade_profits"]
    )
    monte_carlo = (
        tuple(
            sum(path, Decimal(0))
            for path in bootstrap_blocks(profits, block=min(3, len(profits)), samples=16, seed=seed)
        )
        if profits
        else ()
    )
    variants = tuple(
        (item.configuration_digest, replay(item, bars, spread)) for item in sensitivity
    )
    stresses = tuple((cost, replay(strategy, bars, cost)) for cost in stress_spreads)
    return {
        "status": "descriptive_only",
        "partition": partition,
        "seed": seed,
        "folds": tuple(folds),
        "monte_carlo_net": monte_carlo,
        "sensitivity": variants,
        "execution_stress": stresses,
        "complete_trade_samples": len(profits),
        "eligible_for_review": bool(profits)
        and all(
            fold["test"]["marked_net"] >= 0 and fold["test"]["open_liability"] == 0
            for fold in folds
        ),
    }
