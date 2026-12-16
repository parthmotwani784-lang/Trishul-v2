"""Bounded validation of actual synthetic strategy lifecycles, never sealed holdout."""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

from economic_simulator import AccountConfig, Instrument
from pipeline_v6 import simulate_composed, validate_completed_batch
from research_factory import Bar, SessionGap, bootstrap_blocks, walk_forward
from strategy_v6 import ComposedStrategy
from trade_analytics import lifecycle_summary


def _causal_higher(strategy, rows, higher_bars):
    required = {c.source_timeframe for c in strategy.components if c.source_timeframe}
    if required != set(higher_bars or {}):
        raise ValueError("all required higher timeframe streams must be supplied")
    return {
        scope: tuple(
            bar
            for bar in source
            if bar.event_at <= rows[-1].event_at and bar.available_at <= rows[-1].available_at
        )
        for scope, source in (higher_bars or {}).items()
    }


def _candidate_higher(candidate, higher_bars):
    required = {c.source_timeframe for c in candidate.components if c.source_timeframe}
    if not required <= set(higher_bars or {}):
        raise ValueError("all required higher timeframe streams must be supplied")
    return {scope: higher_bars[scope] for scope in required}


def _validate_chronology(rows, timeframe, session_gaps=()):
    try:
        validate_completed_batch(rows, timeframe, session_gaps=session_gaps)
    except ValueError as exc:
        raise ValueError(f"invalid validation chronology or timeframe: {exc}") from exc


def _nonoverlapping_folds(count, *, train, test, step):
    previous_test_end = -1
    for start, middle, end in walk_forward(
        count, train=train, test=test, step=step, anchored=False
    ):
        if middle < previous_test_end:
            continue
        previous_test_end = end
        yield start, middle, end


def _replay(
    candidate,
    rows,
    instrument,
    account,
    spread,
    max_fill,
    portfolio_limit,
    higher_bars,
    warmup_bars=(),
    session_gaps=(),
):
    sim, _runtime, signals = simulate_composed(
        candidate,
        rows,
        instrument,
        (account,),
        spread=spread,
        max_fill=max_fill,
        portfolio_limit=portfolio_limit,
        higher_bars=_causal_higher(candidate, rows, higher_bars),
        warmup_bars=warmup_bars,
        session_gaps=session_gaps,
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
    higher_bars: dict[str, tuple[Bar, ...]] | None = None,
    seed: int = 0,
    session_gaps: tuple[SessionGap, ...] = (),
    decision_start: int = 0,
):
    """Walk-forward, complete-trade bootstrap, parameter and execution stress."""
    if (
        partition not in {"research", "validation"}
        or not 6 <= len(bars) <= 512
        or not 0 <= decision_start <= len(bars) - 6
        or not 1 <= train < len(bars) - decision_start
        or not 3 <= test <= len(bars) - decision_start - train
        or not 1 <= step <= 32
        or len(sensitivity) > 8
        or len(stress_spreads) > 8
        or any(x < spread for x in stress_spreads)
    ):
        raise ValueError("bounded unsealed validation inputs required")

    _validate_chronology(bars, strategy.timeframe, session_gaps)
    if any(
        item.instrument != strategy.instrument or item.timeframe != strategy.timeframe
        for item in sensitivity
    ):
        raise ValueError("mixed candidate market scopes")
    required_scopes = {
        component.source_timeframe
        for candidate in (strategy, *sensitivity)
        for component in candidate.components
        if component.source_timeframe
    }
    if set(higher_bars or {}) != required_scopes:
        raise ValueError("mixed candidate validation requires exact higher timeframe sources")
    decision_bars = bars[decision_start:]

    def replay(candidate, rows, cost, warmup=()):
        return _replay(
            candidate,
            rows,
            instrument,
            account,
            cost,
            max_fill,
            portfolio_limit,
            _candidate_higher(candidate, higher_bars),
            warmup,
            session_gaps,
        )

    folds = []
    for start, middle, end in _nonoverlapping_folds(
        len(decision_bars), train=train, test=test, step=step
    ):
        if len(folds) == 8:
            break
        folds.append(
            {
                "bounds": (decision_start + start, decision_start + middle,
                           decision_start + end),
                "train": replay(strategy, decision_bars[start:middle], spread,
                                bars[:decision_start + start]),
                "test": replay(strategy, decision_bars[middle:end], spread,
                               bars[:decision_start + middle]),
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
        (item.configuration_digest, replay(item, decision_bars[:train], spread,
                                           bars[:decision_start])) for item in sensitivity
    )
    stresses = tuple((cost, replay(strategy, decision_bars, cost,
                                  bars[:decision_start])) for cost in stress_spreads)
    return {
        "status": "descriptive_only",
        "partition": partition,
        "seed": seed,
        "decision_start": decision_start,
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


def walk_forward_select(
    candidates: tuple[ComposedStrategy, ...],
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
    purge: int = 0,
    minimum_complete_trades: int = 1,
    max_open_liability: Fraction = Fraction(0),
    higher_bars: dict[str, tuple[Bar, ...]] | None = None,
    session_gaps: tuple[SessionGap, ...] = (),
    decision_start: int = 0,
):
    """Select on each training slice; evaluate only that frozen choice on its test slice."""
    if (
        partition not in {"research", "validation"}
        or not 1 <= len(candidates) <= 8
        or len({c.configuration_digest for c in candidates}) != len(candidates)
        or not 6 <= len(bars) <= 512
        or not 0 <= decision_start <= len(bars) - 6
        or not 3 <= train < len(bars) - decision_start
        or not 3 <= test <= len(bars) - decision_start - train
        or not 1 <= step <= 32
        or not 0 <= purge < train - 2
        or minimum_complete_trades < 1
        or max_open_liability < 0
    ):
        raise ValueError("bounded predeclared walk-forward selection required")
    if any(
        candidate.timeframe != candidates[0].timeframe
        or candidate.instrument != candidates[0].instrument
        for candidate in candidates
    ):
        raise ValueError("mixed candidate market scopes")
    _validate_chronology(bars, candidates[0].timeframe, session_gaps)
    required_scopes = {
        component.source_timeframe
        for candidate in candidates
        for component in candidate.components
        if component.source_timeframe
    }
    if set(higher_bars or {}) != required_scopes:
        raise ValueError("mixed candidate selection requires exact higher timeframe sources")
    decision_bars = bars[decision_start:]
    frozen_ids = tuple(c.configuration_digest for c in candidates)
    folds = []
    for start, middle, end in _nonoverlapping_folds(
        len(decision_bars), train=train, test=test, step=step
    ):
        if len(folds) >= 8:
            break
        train_rows = decision_bars[start : middle - purge]
        test_rows = decision_bars[middle:end]
        training = tuple(
            (
                candidate.configuration_digest,
                _replay(
                    candidate,
                    train_rows,
                    instrument,
                    account,
                    spread,
                    max_fill,
                    portfolio_limit,
                    _candidate_higher(candidate, higher_bars),
                    bars[:decision_start + start],
                    session_gaps,
                ),
            )
            for candidate in candidates
        )
        eligible = [
            (identity, result)
            for identity, result in training
            if result["complete_trades"] >= minimum_complete_trades
            and result["open_liability"] <= max_open_liability
        ]
        selected = (
            max(
                eligible,
                key=lambda row: (row[1]["marked_net"], -row[1]["max_equity_drawdown"], row[0]),
            )[0]
            if eligible
            else None
        )
        training_spread = (
            max(row[1]["marked_net"] for row in eligible)
            - min(row[1]["marked_net"] for row in eligible)
            if len(eligible) >= 2
            else None
        )
        chosen = next((c for c in candidates if c.configuration_digest == selected), None)
        test_result = (
            _replay(
                chosen,
                test_rows,
                instrument,
                account,
                spread,
                max_fill,
                portfolio_limit,
                _candidate_higher(chosen, higher_bars),
                bars[:decision_start + middle],
                session_gaps,
            )
            if chosen is not None
            else None
        )
        folds.append(
            {
                "bounds": (decision_start + start, decision_start + middle - purge,
                           decision_start + middle, decision_start + end),
                "training": training,
                "selected": selected,
                "training_score_spread": training_spread,
                "test": test_result,
            }
        )
    return {
        "status": "descriptive_only",
        "partition": partition,
        "decision_start": decision_start,
        "candidate_identities": frozen_ids,
        "selection_rule": "training marked net, drawdown tie-break, frozen identity; minimum complete trades and liability gate",
        "test_used_for_selection": False,
        "folds": tuple(folds),
        "selection_frequency": {
            identity: sum(f["selected"] == identity for f in folds) for identity in frozen_ids
        },
    }
