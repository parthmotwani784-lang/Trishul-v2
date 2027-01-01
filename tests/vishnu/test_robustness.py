"""V4 — Robustness and prop-firm compatibility tests.

Descriptive only: no profitability guarantees, no universal thresholds.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from economic_simulator import AccountConfig, Instrument

from research_factory import Bar
from strategy_v6 import Component, executable_combinations
from vishnu.robustness import CompatibilityEngine, RobustnessEngine


def _instrument() -> Instrument:
    return Instrument(
        symbol="SYNTH",
        quote_currency="USD",
        contract_size=Decimal("100000"),
        tick_size=Decimal("0.00001"),
        tick_value=Decimal("1"),
        tick_value_currency="USD",
        point_size=Decimal("0.0001"),
        pip_size=Decimal("0.0001"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        session_start=time(0),
        session_end=time(23, 59),
        rollover=time(0),
    )


def _account() -> AccountConfig:
    return AccountConfig(
        id="research",
        currency="USD",
        starting_balance=Decimal("10000"),
        leverage=Decimal("30"),
        risk_limit=Decimal("0.1"),
    )


def _bars(count: int = 60) -> tuple[Bar, ...]:
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    bars = []
    close = Decimal("100")
    for index in range(count):
        event_at = base + timedelta(minutes=5 * index)
        available_at = event_at + timedelta(minutes=1)
        open_price = close
        close = close + Decimal("0.05")
        bars.append(
            Bar(
                event_at=event_at,
                available_at=available_at,
                open=open_price,
                high=close + Decimal("0.02"),
                low=open_price - Decimal("0.02"),
                close=close,
                timeframe="M5",
                volume=Decimal(1000 + index),
                volume_kind="real",
            )
        )
    return tuple(bars)


def _strategy():
    return tuple(
        executable_combinations(
            name="synthetic",
            instrument="SYNTH",
            timeframe="M5",
            variants=(
                (
                    Component(
                        "above", "indicator", "close_above_mean", period=14, threshold=Decimal(0)
                    ),
                    Component(
                        "below", "indicator", "close_below_mean", period=14, threshold=Decimal(0)
                    ),
                ),
            ),
            limit=1,
        )
    )[0]


def test_robustness_assess_returns_descriptive_result():
    engine = RobustnessEngine(_instrument(), _account())
    strategy = _strategy()
    result = engine.assess(strategy, _bars(60), train=30, test=15, step=5)
    assert result.candidate_id == strategy.configuration_digest
    assert result.state.value in {"unverified", "rejected"}
    assert "variants" in result.sensitivity
    assert "folds" in result.regime_results
    assert "stresses" in result.cost_sensitivity
    assert "max_equity_drawdown" in result.drawdown_analysis
    assert "complete_trade_samples" in result.drawdown_analysis


def test_robustness_cost_stress():
    engine = RobustnessEngine(_instrument(), _account())
    result = engine.assess(
        _strategy(),
        _bars(60),
        train=30,
        test=15,
        step=5,
        stress_spreads=("0.0001", "0.0005"),
    )
    assert len(result.cost_sensitivity["stresses"]) == 2


def test_compatibility_unsupported_rule_is_unverified():
    engine = CompatibilityEngine()
    result = engine.assess_account(
        account_id=1, rule_version="prop-firm-v1", strategy_max_drawdown="0.02"
    )
    assert result.compatible is None
    assert result.rejection_reason == "unsupported_or_ambiguous_rule"
    assert result.evidence["governing_envelope"] == "0.04"


def test_compatibility_authoritative_rule_within_limit():
    def resolver(rule_version: str) -> dict:
        assert rule_version == "prop-firm-v1"
        return {"max_drawdown": "0.05"}

    engine = CompatibilityEngine(rule_resolver=resolver)
    result = engine.assess_account(
        account_id=1, rule_version="prop-firm-v1", strategy_max_drawdown="0.02"
    )
    assert result.compatible is None
    assert result.evidence["drawdown_envelope_passed"] is True
    assert result.rejection_reason == "full_rule_compatibility_unverified"
    assert result.evidence["rule_source"] == "authoritative"


def test_compatibility_authoritative_rule_exceeds_limit():
    def resolver(rule_version: str) -> dict:
        return {"max_drawdown": "0.05"}

    engine = CompatibilityEngine(rule_resolver=resolver)
    result = engine.assess_account(
        account_id=1, rule_version="prop-firm-v1", strategy_max_drawdown="0.08"
    )
    assert result.compatible is False
    assert result.rejection_reason == "strategy_drawdown_exceeds_account_limit"


def test_compatibility_stricter_account_limit_wins():
    def resolver(rule_version: str) -> dict:
        return {"max_drawdown": "0.05"}

    # Governing envelope 4% is stricter than the account's 10%.
    engine = CompatibilityEngine(rule_resolver=resolver, max_drawdown_risk="0.04")
    result = engine.assess_account(
        account_id=2,
        rule_version="prop-firm-v1",
        strategy_max_drawdown="0.06",
        account_drawdown_limit="0.10",
    )
    assert result.compatible is False
    assert result.evidence["applied_limit"] == "0.04"

    # Account-specific limit 2% is stricter than the 4% envelope.
    result = engine.assess_account(
        account_id=3,
        rule_version="prop-firm-v1",
        strategy_max_drawdown="0.03",
        account_drawdown_limit="0.02",
    )
    assert result.compatible is False
    assert result.evidence["applied_limit"] == "0.02"


def test_compatibility_resolver_failure_is_unverified():
    def resolver(rule_version: str) -> dict:
        raise RuntimeError("rule service down")

    engine = CompatibilityEngine(rule_resolver=resolver)
    result = engine.assess_account(
        account_id=1, rule_version="prop-firm-v1", strategy_max_drawdown="0.01"
    )
    assert result.compatible is None
