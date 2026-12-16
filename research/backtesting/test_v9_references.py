"""Independent arithmetic vectors for every exposed V9 feature family.

Expected values below come from closed-form linear-series arithmetic or a
separate batch reference, never from SharedFeatureFactory internals.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from research_factory import Bar
from shared_features import SUPPORTED, FeatureSpec, FeatureStream

ORIGIN = datetime(2026, 1, 5, 12, tzinfo=UTC)


def row(index, *, close=None, high=None, low=None, volume=D(10)):
    price = D(100 + index) if close is None else D(close)
    at = ORIGIN + timedelta(minutes=index)
    return Bar(
        event_at=at,
        available_at=at,
        open=price,
        high=price + 1 if high is None else D(high),
        low=price - 1 if low is None else D(low),
        close=price,
        volume=volume,
        volume_kind="tick",
    )


def linear_ema(index, period):
    """Closed form for EMA of 100,101,...,100+index seeded at 100."""
    alpha = D(2) / (period + 1)
    q = 1 - alpha
    return D(100 + index) - q / alpha * (1 - q**index)


def expected_linear():
    deviation = (D(2) / 3).sqrt()
    line = linear_ema(209, 2) - linear_ema(209, 3)
    signal = None
    for i in range(2, 210):
        sample = linear_ema(i, 2) - linear_ema(i, 3)
        signal = sample if signal is None else signal + (sample - signal) * D(2) / 4
    return {
        "sma": D(308),
        "ema": linear_ema(209, 3),
        "wma": D(1850) / 6,
        "macd": line,
        "macd_signal": signal,
        "macd_histogram": line - signal,
        "rsi": D(100),
        "rsi_wilder": D(100),
        "stochastic": D(75),
        "stochastic_d": D(75),
        "stoch_rsi": D(50),
        "cci": D(100),
        "williams_r": D(-25),
        "roc": (D(309) / D(306) - 1) * 100,
        "atr": D(2),
        "atr_wilder": D(2),
        "bb_upper": D(308) + 2 * deviation,
        "bb_lower": D(308) - 2 * deviation,
        "keltner_upper": D(312),
        "keltner_lower": D(304),
        "donchian_upper": D(309),
        "donchian_lower": D(305),
        "stddev": deviation,
        "vwap": D(308),
        "obv": D(2090),
        "mfi": D(100),
        "tick_volume": D(10),
        "range": D(2),
        "bullish": D(0),
        "breakout_high": D(0),
        "breakout_low": D(0),
        "support": D(305),
        "resistance": D(309),
        "trend_regime": D(1),
        "utc_hour": D(15),
        "adx": D(100),
        "adx_wilder": D(100),
        "supertrend": D(305),
        "ichimoku_conversion": D(305),
        "ichimoku_base": D("296.5"),
        "ichimoku_span_a": D("274.75"),
        "ichimoku_span_b": D("257.5"),
    }


@pytest.mark.parametrize("name", sorted(SUPPORTED))
def test_independent_linear_reference_vector(name):
    expected = expected_linear()
    assert set(expected) == SUPPORTED
    stream = FeatureStream(FeatureSpec(name, period=3, fast=2, slow=3, signal_period=3))
    for index in range(210):
        stream.update(row(index))
    assert stream.value is not None
    assert abs(stream.value - expected[name]) < D("1e-20")


@pytest.mark.parametrize("name", ["sma", "ema", "wma"])
@pytest.mark.parametrize("period", [100, 200])
def test_long_period_reference_and_bounded_history(name, period):
    stream = FeatureStream(FeatureSpec(name, period=period, max_bars=period + 1))
    for index in range(210):
        stream.update(row(index))
    closes = [D(100 + i) for i in range(210 - period, 210)]
    expected = (
        sum(closes, D(0)) / period
        if name == "sma"
        else sum((i + 1) * price for i, price in enumerate(closes)) / (period * (period + 1) // 2)
        if name == "wma"
        else linear_ema(209, period)
    )
    assert abs(stream.value - expected) < D("1e-20")
    assert len(stream.bars) <= period + 1


def test_roc_uses_n_completed_intervals_and_mfi_uses_typical_price_direction():
    roc = FeatureStream(FeatureSpec("roc", period=2))
    for i, price in enumerate((100, 110, 120)):
        roc.update(row(i, close=price))
    assert roc.value == D(20)
    mfi = FeatureStream(FeatureSpec("mfi", period=2))
    # Close falls while high rises enough to increase typical price.
    mfi.update(row(0, close=100, high=101, low=99))
    mfi.update(row(1, close=99, high=115, low=98))
    mfi.update(row(2, close=98, high=130, low=97))
    assert mfi.value == D(100)


@pytest.mark.parametrize(
    "name,expected",
    [
        ("rsi", 50),
        ("rsi_wilder", 50),
        ("stochastic", 50),
        ("williams_r", -50),
        ("mfi", 50),
        ("adx_wilder", 0),
    ],
)
def test_flat_market_zero_denominators_are_explicit(name, expected):
    stream = FeatureStream(FeatureSpec(name, period=3))
    for i in range(20):
        stream.update(row(i, close=100, high=100, low=100))
    assert stream.value == D(expected)


def test_hand_calculated_wilder_recursive_vectors():
    streams = {
        name: FeatureStream(FeatureSpec(name, period=2, fast=2, slow=3))
        for name in ("rsi_wilder", "atr_wilder", "adx_wilder")
    }
    expected = {
        2: {"rsi_wilder": D(200) / 3, "atr_wilder": D("2.5"), "adx_wilder": None},
        3: {"rsi_wilder": D(600) / 7, "atr_wilder": D("2.75"), "adx_wilder": D(1100) / 21},
        4: {"adx_wilder": D(24200) / 483},
    }
    for i, price in enumerate((100, 102, 101, 103, 99)):
        current = row(i, close=price)
        for name, stream in streams.items():
            value = stream.update(current)
            if name in expected.get(i, {}):
                reference = expected[i][name]
                if reference is None:
                    assert value is None
                else:
                    assert abs(value - reference) < D("1e-20")


def test_supertrend_reversal_resets_trailing_band():
    stream = FeatureStream(FeatureSpec("supertrend", period=2, fast=2, slow=3))
    observed = []
    for index, price in enumerate((100, 101, 102, 90, 89)):
        observed.append(stream.update(row(index, close=price)))
    assert observed[2] == D(98)
    assert observed[3] == D(105)
    assert observed[4] == D(104)
