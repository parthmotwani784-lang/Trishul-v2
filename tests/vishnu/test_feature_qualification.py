"""V1 — Feature qualification tests.

Synthetic datasets only. No historical archive access.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from research_factory import Dataset
from shared_features import FeatureSpec
from vishnu.feature_qualification import FeatureQualifier
from vishnu.fixtures.synthetic import make_synthetic_bars


def _dataset(bars, **overrides):
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    kwargs = dict(
        version="ds-v1",
        instrument="SYNTH",
        timeframe="M1",
        partition="research",
        start=base,
        end=base + timedelta(minutes=len(bars)),
        availability_cutoff=base + timedelta(minutes=len(bars) + 1),
        lineage="synthetic",
    )
    kwargs.update(overrides)
    return Dataset(**kwargs)


def test_qualifies_valid_feature():
    bars = make_synthetic_bars(count=40)
    dataset = _dataset(bars)
    # slow must exceed fast; keep slow <= period so warmup_bars drives the bound.
    spec = FeatureSpec(name="sma", period=14, fast=12, slow=13, signal_period=9)
    qualifier = FeatureQualifier()
    result = qualifier.qualify(spec, dataset, bars=bars, warmup_bars=14)
    assert result.state.value == "qualified", result.rejection_reason
    assert result.warmup_bars == 14
    assert result.available_from is not None
    assert result.identity.fingerprint


def test_rejects_invalid_feature_spec():
    bars = make_synthetic_bars(count=40)
    dataset = _dataset(bars)
    # FeatureSpec construction itself enforces bounds: period=1 is invalid.
    with pytest.raises(ValueError, match="unsupported or unbounded feature specification"):
        FeatureSpec(name="sma", period=1, fast=2, slow=3, signal_period=4, max_bars=512)
    # qualify() re-validates defensively and never raises for an invalid spec.
    qualifier = FeatureQualifier()

    class InvalidSpec:
        name = "sma"
        period = 1
        fast = 2
        slow = 3
        multiplier = Decimal("2")
        max_bars = 512
        signal_period = 4

    result = qualifier.qualify(InvalidSpec(), dataset, bars=bars)
    assert result.state.value == "rejected"
    assert result.rejection_reason is not None
    assert result.rejection_reason.startswith("invalid_feature_spec:")


def test_fingerprint_reproducible():
    bars = make_synthetic_bars(count=40)
    dataset = _dataset(bars)
    spec = FeatureSpec(name="rsi", period=14)
    qualifier = FeatureQualifier()
    first = qualifier.qualify(spec, dataset, bars=bars)
    second = qualifier.qualify(spec, dataset, bars=bars)
    assert first.identity.fingerprint == second.identity.fingerprint
    # Fingerprint is bound to dataset identity: a different dataset version differs.
    dataset_v2 = _dataset(bars, version="ds-v2")
    third = qualifier.qualify(spec, dataset_v2, bars=bars)
    assert third.identity.fingerprint != first.identity.fingerprint


def test_defers_insufficient_warmup():
    bars = make_synthetic_bars(count=5)
    dataset = _dataset(bars)
    # FeatureSpec defaults slow=26, which dominates warmup_bars=14.
    spec = FeatureSpec(name="sma", period=14)
    qualifier = FeatureQualifier()
    result = qualifier.qualify(spec, dataset, bars=bars, warmup_bars=14)
    assert result.state.value == "deferred"
    assert result.rejection_reason == "insufficient_feature_warmup"
    assert result.warmup_bars == 26


def test_stream_value_causal():
    bars = make_synthetic_bars(count=20)
    spec = FeatureSpec(name="sma", period=5)
    qualifier = FeatureQualifier()
    values = qualifier.stream_value(spec, bars)
    assert len(values) == len(bars)
    # Each value is keyed by its bar's available_at (causal, no look-ahead).
    for value, bar in zip(values, bars, strict=True):
        assert value["available_at"] == bar.available_at
    # Early bars (before warm-up) have None mean; later bars have a value.
    non_none = [v for v in values if v["mean"] is not None]
    assert non_none
