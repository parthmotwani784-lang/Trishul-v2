"""Behavioral tests for SequenceGapDetector (B3, B-D03, B-D04, B-D05).

Covers: arbitrary initial sequence as baseline, contiguous sequences, exact
duplicates, discontinuities, out-of-order events, gap persistence until
verified resynchronization, unsupported vs unknown sequence semantics, and
per-scope isolation (feed-wide versus instrument-specific sequencing).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from trishul.brahma.capabilities import FeedCapabilities
from trishul.brahma.errors import FeedUnsupported
from trishul.brahma.sequence import SequenceGapDetector

_BASE = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)


def _scope(provider: str, instrument: str) -> str:
    return f"{provider}|feed-1|acc-1|sess-1|runtime-1|1|sub-1|{instrument}|tick"


def _available() -> FeedCapabilities:
    return FeedCapabilities(
        provider="synthetic",
        feed_id="feed-1",
        sequence_available="available",
        sequence_scope="instrument",
        sequence_ordering="ordered",
        sequence_continuity="contiguous",
    )


def _detector() -> SequenceGapDetector:
    return SequenceGapDetector(_available(), now=lambda: _BASE)


def test_first_sequence_other_than_one_is_baseline_not_proof():
    detector = _detector()
    assert detector.observe(_scope("synthetic", "EURUSD"), 1000) == "continuous"
    assert detector.status(_scope("synthetic", "EURUSD")) == "continuous"


def test_contiguous_sequences_continuous():
    detector = _detector()
    assert detector.observe(_scope("synthetic", "EURUSD"), 1) == "continuous"
    assert detector.observe(_scope("synthetic", "EURUSD"), 2) == "continuous"
    assert detector.observe(_scope("synthetic", "EURUSD"), 3) == "continuous"


def test_exact_duplicate_is_continuous():
    detector = _detector()
    assert detector.observe(_scope("synthetic", "EURUSD"), 7) == "continuous"
    assert detector.observe(_scope("synthetic", "EURUSD"), 7) == "continuous"


def test_discontinuity_is_gap():
    detector = _detector()
    assert detector.observe(_scope("synthetic", "EURUSD"), 1) == "continuous"
    assert detector.observe(_scope("synthetic", "EURUSD"), 5) == "gap"
    assert detector.status(_scope("synthetic", "EURUSD")) == "gap"


def test_out_of_order_is_gap():
    detector = _detector()
    assert detector.observe(_scope("synthetic", "EURUSD"), 10) == "continuous"
    assert detector.observe(_scope("synthetic", "EURUSD"), 3) == "gap"


def test_gap_persists_until_verified_resynchronization():
    detector = _detector()
    detector.observe(_scope("synthetic", "EURUSD"), 1)
    detector.observe(_scope("synthetic", "EURUSD"), 5)  # gap
    assert detector.observe(_scope("synthetic", "EURUSD"), 6) == "gap"
    assert detector.observe(_scope("synthetic", "EURUSD"), 7) == "gap"
    evidence = detector.gap_evidence(_scope("synthetic", "EURUSD"))
    assert evidence is not None
    assert evidence["last_sequence"] == 1
    assert evidence["observed_sequence"] == 5


def test_verified_resynchronization_clears_gap():
    detector = _detector()
    detector.observe(_scope("synthetic", "EURUSD"), 1)
    detector.observe(_scope("synthetic", "EURUSD"), 5)
    detector.resynchronize(
        _scope("synthetic", "EURUSD"), 100, recovered_sequences=tuple(range(2, 101))
    )
    assert detector.status(_scope("synthetic", "EURUSD")) == "continuous"
    assert detector.gap_evidence(_scope("synthetic", "EURUSD")) is None
    recoveries = detector.recovery_events(_scope("synthetic", "EURUSD"))
    assert len(recoveries) == 1
    assert recoveries[0]["baseline_sequence"] == 100


def test_unsupported_sequences_never_continuous():
    caps = FeedCapabilities(
        provider="synthetic",
        feed_id="feed-1",
        sequence_available="unsupported",
        sequence_scope="unknown",
        sequence_ordering="unknown",
        sequence_continuity="unknown",
    )
    detector = SequenceGapDetector(caps, now=lambda: _BASE)
    assert detector.observe(_scope("synthetic", "EURUSD"), 1) == "unsupported"
    assert detector.status(_scope("synthetic", "EURUSD")) == "unsupported"


def test_unknown_sequences_are_distinct_from_unsupported():
    caps = FeedCapabilities(
        provider="synthetic",
        feed_id="feed-1",
        sequence_available="unknown",
        sequence_scope="unknown",
        sequence_ordering="unknown",
        sequence_continuity="unknown",
    )
    detector = SequenceGapDetector(caps, now=lambda: _BASE)
    assert detector.observe(_scope("synthetic", "EURUSD"), 1) == "unknown"
    assert detector.status(_scope("synthetic", "EURUSD")) == "unknown"


def test_per_scope_isolation_feed_versus_instrument():
    detector = _detector()
    eur = _scope("synthetic", "EURUSD")
    gbp = _scope("synthetic", "GBPUSD")
    detector.observe(eur, 1)
    detector.observe(eur, 5)  # EURUSD gap
    detector.observe(gbp, 1)  # GBPUSD unaffected
    detector.observe(gbp, 2)
    assert detector.status(eur) == "gap"
    assert detector.status(gbp) == "continuous"


def test_invalid_source_sequence_rejected():
    detector = _detector()
    with pytest.raises(FeedUnsupported):
        detector.observe(_scope("synthetic", "EURUSD"), -1)


__all__ = [
    "test_first_sequence_other_than_one_is_baseline_not_proof",
    "test_contiguous_sequences_continuous",
    "test_exact_duplicate_is_continuous",
    "test_discontinuity_is_gap",
    "test_out_of_order_is_gap",
    "test_gap_persists_until_verified_resynchronization",
    "test_verified_resynchronization_clears_gap",
    "test_unsupported_sequences_never_continuous",
    "test_unknown_sequences_are_distinct_from_unsupported",
    "test_per_scope_isolation_feed_versus_instrument",
    "test_invalid_source_sequence_rejected",
]
