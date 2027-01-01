"""V3 — Screening and validation.

Configurable qualification workflows for candidate screening, training /
validation / out-of-sample separation, independent out-of-sample evaluation,
walk-forward validation, parameter selection without out-of-sample
optimization, and transaction-cost / spread / commission / slippage
assumptions.

All economic replay is delegated to the existing synthetic simulator
(pipeline_v6.screen_composed, validation_v8.validate_actual). VISHNU adds only
typed qualification workflows, explicit rejection reasons and reproducible
reports. No fabricated performance measurements; no universal thresholds
without owner-approved configuration.
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from typing import Any

from economic_simulator import AccountConfig, Instrument
from pipeline_v6 import screen_composed
from scalable_screen import semantic_fingerprint
from validation_v8 import validate_actual, walk_forward_select

from research_factory import Bar
from strategy_v6 import ComposedStrategy

from .contracts import (
    QualificationState,
    ScreeningResult,
    ValidationResult,
)


class ScreeningEngine:
    """Screens candidate strategies through the synthetic quote simulator."""

    def __init__(self, instrument: Instrument, account: AccountConfig):
        self.instrument = instrument
        self.account = account

    def screen(
        self,
        strategies: list[ComposedStrategy],
        bars: tuple[Bar, ...],
        *,
        spread: str = "0.0001",
        max_fill: str = "0.01",
        portfolio_limit: str = "1",
        minimum_trades: int = 1,
        max_equity_drawdown: Fraction | None = None,
        max_open_liability: Fraction | None = None,
        minimum_marked_net: Fraction = Fraction(0),
        session_gaps: tuple[Any, ...] = (),
    ) -> list[ScreeningResult]:
        """Run a bounded screening batch and return explicit per-candidate
        outcomes with rejection reasons."""
        if not strategies:
            return []
        if not 1 <= len(strategies) <= 32:
            raise ValueError("bounded candidate batch required")
        fingerprints = {semantic_fingerprint(strategy) for strategy in strategies}
        if len(fingerprints) != len(strategies):
            raise ValueError(
                "duplicate_candidate: equivalent strategies cannot count as independent evidence"
            )

        results = screen_composed(
            tuple(strategies),
            bars,
            self.instrument,
            self.account,
            spread=Decimal(spread),
            max_fill=Decimal(max_fill),
            portfolio_limit=Decimal(portfolio_limit),
            minimum_trades=minimum_trades,
            max_equity_drawdown=max_equity_drawdown,
            max_open_liability=max_open_liability,
            minimum_marked_net=minimum_marked_net,
            session_gaps=session_gaps,
        )
        return [
            ScreeningResult(
                candidate_id=row["strategy"],
                state=(
                    QualificationState.QUALIFIED
                    if row["status"] == "screened"
                    else QualificationState.REJECTED
                ),
                score=row["marked_net"],
                rejection_reason=None if row["status"] == "screened" else "; ".join(row["reasons"]),
                evidence={
                    "closed_net": str(row["closed_net"]),
                    "complete_trades": row["complete_trades"],
                    "marked_net": str(row["marked_net"]),
                    "max_equity_drawdown": str(row["max_equity_drawdown"]),
                    "open_liability": str(row["open_liability"]),
                    "signals": row["signals"],
                },
            )
            for row in results
        ]


class ValidationEngine:
    """Validates candidates on independent out-of-sample data with walk-forward
    selection that never optimizes on the out-of-sample slice."""

    def __init__(self, instrument: Instrument, account: AccountConfig):
        self.instrument = instrument
        self.account = account

    def validate(
        self,
        strategy: ComposedStrategy,
        train: tuple[Bar, ...],
        validation: tuple[Bar, ...],
        *,
        partition: str = "validation",
        spread: str = "0.0001",
        max_fill: str = "0.01",
        portfolio_limit: str = "1",
        train_window: int = 50,
        test_window: int = 20,
        step: int = 10,
        session_gaps: tuple[Any, ...] = (),
    ) -> ValidationResult:
        """Independent out-of-sample evaluation via walk-forward validation.

        Parameter selection happens only on training slices; each frozen choice
        is evaluated once on its test slice. The out-of-sample slice is never
        used to tune the candidate.
        """
        if not train or not validation:
            return ValidationResult(
                candidate_id=strategy.identity,
                state=QualificationState.REJECTED,
                rejection_reason="empty_partition",
            )
        if train[-1].available_at > validation[0].event_at:
            return ValidationResult(
                candidate_id=strategy.identity,
                state=QualificationState.REJECTED,
                rejection_reason="non_chronological_partitions",
            )
        if not 1 <= train_window <= len(train):
            raise ValueError("training window must fit the declared training partition")

        report = validate_actual(
            strategy,
            (*train, *validation),
            self.instrument,
            self.account,
            partition=partition,
            spread=Decimal(spread),
            max_fill=Decimal(max_fill),
            portfolio_limit=Decimal(portfolio_limit),
            train=train_window,
            test=test_window,
            step=step,
            decision_start=len(train) - train_window,
            session_gaps=session_gaps,
        )
        eligible = bool(report.get("eligible_for_review"))
        return ValidationResult(
            candidate_id=strategy.identity,
            state=(QualificationState.UNVERIFIED if eligible else QualificationState.REJECTED),
            report={
                "partition": partition,
                "seed": report.get("seed"),
                "decision_start": report.get("decision_start"),
                "folds": report.get("folds"),
                "complete_trade_samples": report.get("complete_trade_samples"),
                "eligible_for_review": eligible,
            },
            rejection_reason=None if eligible else "not_eligible_for_independent_review",
        )

    def walk_forward_select(
        self,
        candidates: tuple[ComposedStrategy, ...],
        bars: tuple[Bar, ...],
        *,
        partition: str = "validation",
        spread: str = "0.0001",
        max_fill: str = "0.01",
        portfolio_limit: str = "1",
        train: int = 30,
        test: int = 15,
        step: int = 5,
        purge: int = 0,
        minimum_complete_trades: int = 1,
        max_open_liability: Fraction = Fraction(0),
        session_gaps: tuple[Any, ...] = (),
    ) -> dict[str, Any]:
        """Predeclared bounded walk-forward selection.

        Selection is made on each training slice and evaluated only on the
        corresponding frozen test slice; no candidate is re-tuned against
        out-of-sample outcomes.
        """
        if not candidates:
            return {"status": "rejected", "reason": "no_candidates"}
        result = walk_forward_select(
            candidates,
            bars,
            self.instrument,
            self.account,
            partition=partition,
            spread=Decimal(spread),
            max_fill=Decimal(max_fill),
            portfolio_limit=Decimal(portfolio_limit),
            train=train,
            test=test,
            step=step,
            purge=purge,
            minimum_complete_trades=minimum_complete_trades,
            max_open_liability=max_open_liability,
            session_gaps=session_gaps,
        )
        return dict(result)
