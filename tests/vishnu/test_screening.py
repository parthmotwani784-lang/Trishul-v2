"""V3 — Screening and validation tests.

All economic replay is delegated to pipeline_v6.screen_composed and
validation_v8.validate_actual. No universal thresholds.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import pytest
from economic_simulator import AccountConfig, Instrument

from research_factory import Bar
from strategy_v6 import Component, executable_combinations
from vishnu.contracts import QualificationState
from vishnu.screening import ScreeningEngine, ValidationEngine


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
    """M5 bars spaced 5 minutes apart; available_at is 1 minute after event_at
    so consecutive bars are causal (available_at < next event_at)."""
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


def _strategy() -> object:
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


def test_screen_returns_typed_results():
    engine = ScreeningEngine(_instrument(), _account())
    strategies = [_strategy()]
    results = engine.screen(
        strategies, _bars(), spread="0.0001", max_fill="0.01", portfolio_limit="1"
    )
    assert len(results) == 1
    result = results[0]
    assert result.candidate_id == strategies[0].identity
    assert result.state in {QualificationState.QUALIFIED, QualificationState.REJECTED}
    assert result.rejection_reason is None or isinstance(result.rejection_reason, str)
    assert "marked_net" in result.evidence


def test_screen_empty_strategies():
    engine = ScreeningEngine(_instrument(), _account())
    assert engine.screen([], _bars()) == []


def test_screen_rejects_too_many_strategies():
    engine = ScreeningEngine(_instrument(), _account())
    with pytest.raises(ValueError):
        engine.screen([_strategy()] * 33, _bars())


def test_validation_requires_chronological_partitions():
    engine = ValidationEngine(_instrument(), _account())
    bars = _bars(40)
    train = bars[:20]
    validation = bars[10:30]  # overlaps train -> non-chronological
    result = engine.validate(
        strategies[0] if (strategies := [_strategy()]) else None, train, validation
    )
    assert result.state.value == "rejected"
    assert result.rejection_reason == "non_chronological_partitions"


def test_validation_rejects_empty_partition():
    engine = ValidationEngine(_instrument(), _account())
    result = engine.validate(_strategy(), (), _bars(20))
    assert result.state.value == "rejected"
    assert result.rejection_reason == "empty_partition"


def test_validation_returns_typed_result():
    engine = ValidationEngine(_instrument(), _account())
    bars = _bars(60)
    train = bars[:30]
    validation = bars[30:60]
    result = engine.validate(
        _strategy(), train, validation, train_window=20, test_window=10, step=5
    )
    assert result.candidate_id == _strategy().identity
    assert result.state in {
        QualificationState.QUALIFIED,
        QualificationState.REJECTED,
        QualificationState.UNVERIFIED,
    }
    assert result.report["partition"] == "validation"
    assert "complete_trade_samples" in result.report


def test_walk_forward_select_no_candidates():
    engine = ValidationEngine(_instrument(), _account())
    result = engine.walk_forward_select((), _bars(60))
    assert result["status"] == "rejected"
    assert result["reason"] == "no_candidates"
