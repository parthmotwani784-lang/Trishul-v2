"""V4 — Robustness and prop-firm compatibility.

Qualification workflows for parameter sensitivity, market-regime robustness,
trading-cost sensitivity, drawdown analysis, strategy risk requirements and
rule-version-specific compatibility. Reuses existing authoritative rule and
risk contracts; never bypasses stricter account limits, unresolved rule
evidence or Guardian protection. Unknown compatibility stays explicit
(unverified) rather than being invented.

Does not claim historical robustness guarantees future profitability.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Any

from validation_v8 import validate_actual

from research_factory import SessionGap

from .contracts import (
    CompatibilityResult,
    QualificationState,
    RobustnessResult,
)


class RobustnessEngine:
    """Assesses strategy robustness through sensitivity, cost and drawdown
    analysis delegated to the existing validation engine."""

    def __init__(self, instrument: Any, account: Any):
        self.instrument = instrument
        self.account = account

    def assess(
        self,
        strategy: Any,
        bars: tuple[Any, ...],
        *,
        partition: str = "validation",
        spread: str = "0.0001",
        max_fill: str = "0.01",
        portfolio_limit: str = "1",
        train: int = 30,
        test: int = 15,
        step: int = 5,
        sensitivity_variants: tuple[Any, ...] = (),
        stress_spreads: tuple[str, ...] = (),
        session_gaps: tuple[SessionGap, ...] = (),
    ) -> RobustnessResult:
        """Run walk-forward validation with parameter sensitivity, cost stress
        and drawdown analysis. All results are descriptive only."""
        from decimal import Decimal as _Decimal

        report = validate_actual(
            strategy,
            bars,
            self.instrument,
            self.account,
            partition=partition,
            spread=_Decimal(spread),
            max_fill=_Decimal(max_fill),
            portfolio_limit=_Decimal(portfolio_limit),
            train=train,
            test=test,
            step=step,
            sensitivity=sensitivity_variants,
            stress_spreads=tuple(_Decimal(s) for s in stress_spreads),
            session_gaps=session_gaps,
        )

        folds = report.get("folds", [])

        def decimal_value(value: Any) -> Decimal:
            with localcontext() as context:
                context.prec = 80
                if isinstance(value, Fraction):
                    return Decimal(value.numerator) / Decimal(value.denominator)
                return Decimal(str(value))

        drawdowns = [decimal_value(fold["test"]["max_equity_drawdown"]) for fold in folds]
        marked_nets = [decimal_value(fold["test"]["marked_net"]) for fold in folds]
        max_drawdown = max(drawdowns) if drawdowns else Decimal(0)
        worst_marked_net = min(marked_nets) if marked_nets else Decimal(0)
        complete_samples = int(report.get("complete_trade_samples", 0))

        return RobustnessResult(
            candidate_id=strategy.configuration_digest,
            state=(
                QualificationState.UNVERIFIED
                if report.get("eligible_for_review")
                else QualificationState.REJECTED
            ),
            sensitivity={
                "variants": len(report.get("sensitivity", [])),
                "digests": [variant[0] for variant in report.get("sensitivity", [])],
            },
            regime_results={
                "folds": len(folds),
                "eligible_for_review": bool(report.get("eligible_for_review")),
            },
            cost_sensitivity={
                "stresses": [
                    {"spread": str(cost), "marked_net": str(result.get("marked_net", 0))}
                    for cost, result in report.get("execution_stress", [])
                ],
            },
            drawdown_analysis={
                "max_equity_drawdown": str(max_drawdown),
                "worst_marked_net": str(worst_marked_net),
                "complete_trade_samples": complete_samples,
                "fold_drawdowns": [str(d) for d in drawdowns],
            },
            rejection_reason=None
            if report.get("eligible_for_review")
            else "robustness_not_established",
        )


class CompatibilityEngine:
    """Account- and rule-version-specific compatibility.

    VISHNU does not implement a prop-firm rule authority. An injected
    ``rule_resolver`` represents the authoritative RulesWatcher / Firm
    Intelligence contract. When no resolver is provided, or a rule version is
    unsupported or ambiguous, compatibility is reported as unverified
    (``compatible=None``) — never assumed.
    """

    def __init__(self, rule_resolver: Any = None, max_drawdown_risk: str = "0.04"):
        """``rule_resolver``: callable(rule_version) -> dict of authoritative
        rule limits or None when unknown. ``max_drawdown_risk`` is the
        governing strategy risk envelope (owner's 4% maximum), expressed as a
        fraction of equity. Account-specific limits may be stricter."""
        self.rule_resolver = rule_resolver
        self.max_drawdown_risk = Decimal(max_drawdown_risk)
        if not self.max_drawdown_risk.is_finite() or not 0 < self.max_drawdown_risk <= Decimal(
            "0.04"
        ):
            raise ValueError("drawdown envelope must be finite, positive and no looser than 4%")

    def assess_account(
        self,
        account_id: int,
        rule_version: str,
        strategy_max_drawdown: Decimal | str,
        account_drawdown_limit: Decimal | str | None = None,
    ) -> CompatibilityResult:
        """Assess whether a strategy is compatible with an account under a
        rule version.

        A supplied maximum-drawdown bound can refuse a candidate. Passing that
        single bound remains unverified for full account compatibility because
        daily/trailing semantics and required fixtures are unresolved.
        """
        drawdown = Decimal(str(strategy_max_drawdown))
        if type(account_id) is not int or not 1 <= account_id <= 100 or not rule_version.strip():
            raise ValueError("explicit synthetic account and rule version required")
        if not drawdown.is_finite() or drawdown < 0:
            raise ValueError("finite nonnegative drawdown required")
        # Governing strategy risk envelope: owner's 4% maximum drawdown risk.
        limit = self.max_drawdown_risk
        if account_drawdown_limit is not None:
            # Account-specific limits may be stricter than the governing envelope.
            account_limit = Decimal(str(account_drawdown_limit))
            if not account_limit.is_finite() or account_limit <= 0:
                raise ValueError("finite positive account limit required")
            if account_limit < limit:
                limit = account_limit

        rule = None
        if self.rule_resolver is not None:
            try:
                rule = self.rule_resolver(rule_version)
            except Exception:
                rule = None

        try:
            if not isinstance(rule, dict):
                raise ValueError("rule evidence missing")
            rule_limit = Decimal(str(rule["max_drawdown"]))
            if not rule_limit.is_finite() or rule_limit <= 0:
                rule = None
            else:
                limit = min(limit, rule_limit)
        except TypeError, KeyError, ValueError, ArithmeticError:
            rule = None
        if rule is None:
            return CompatibilityResult(
                account_id=account_id,
                rule_version=rule_version,
                compatible=None,
                rejection_reason="unsupported_or_ambiguous_rule",
                evidence={
                    "strategy_max_drawdown": str(drawdown),
                    "applied_limit": str(limit),
                    "governing_envelope": str(self.max_drawdown_risk),
                },
            )

        compatible = drawdown <= limit
        return CompatibilityResult(
            account_id=account_id,
            rule_version=rule_version,
            compatible=None if compatible else False,
            rejection_reason="full_rule_compatibility_unverified"
            if compatible
            else "strategy_drawdown_exceeds_account_limit",
            evidence={
                "strategy_max_drawdown": str(drawdown),
                "applied_limit": str(limit),
                "governing_envelope": str(self.max_drawdown_risk),
                "rule_version": rule_version,
                "rule_source": "authoritative",
                "scope": "supplied_max_drawdown_only; daily/trailing and full compliance unverified",
                "drawdown_envelope_passed": compatible,
            },
        )
