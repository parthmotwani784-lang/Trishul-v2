"""Behavioral tests for FreshnessTracker (B3, B-D10).

Covers: fresh/stale/unknown classification, per-scope policies, read-time
expiry while the provider is silent, heartbeat not refreshing price
evidence, and missing policy never fabricating freshness.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from trishul.brahma.config import FreshnessPolicy
from trishul.brahma.freshness import FreshnessTracker

_SCOPE_EURUSD = "synthetic|feed-1|acc-1|sess-1|runtime-1|1|sub-1|EURUSD|tick"
_SCOPE_GBPUSD = "synthetic|feed-1|acc-1|sess-1|runtime-1|1|sub-2|GBPUSD|tick"


def _now() -> datetime:
    return datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)


def _tracker() -> FreshnessTracker:
    return FreshnessTracker(
        {
            _SCOPE_EURUSD: FreshnessPolicy(
                scope_id=_SCOPE_EURUSD, fresh_seconds=30, stale_seconds=60
            ),
            _SCOPE_GBPUSD: FreshnessPolicy(
                scope_id=_SCOPE_GBPUSD, fresh_seconds=10, stale_seconds=20
            ),
        },
        now=_now,
    )


def test_never_observed_is_unknown():
    assert _tracker().classify(_SCOPE_EURUSD) == "unknown"


def test_no_policy_is_never_fresh():
    tracker = FreshnessTracker({}, now=_now)
    tracker.record_observation(_SCOPE_EURUSD, _now())
    assert tracker.classify(_SCOPE_EURUSD) == "unknown"


def test_fresh_right_after_observation():
    tracker = _tracker()
    tracker.record_observation(_SCOPE_EURUSD, _now())
    assert tracker.classify(_SCOPE_EURUSD) == "fresh"


def test_fresh_quote_becomes_stale_while_provider_silent():
    tracker = _tracker()
    base = _now()
    tracker.record_observation(_SCOPE_EURUSD, base)
    # fresh_seconds=30: fresh at +5s, stale at +31s, provider silent throughout
    assert tracker.classify(_SCOPE_EURUSD, base + timedelta(seconds=5)) == "fresh"
    assert tracker.classify(_SCOPE_EURUSD, base + timedelta(seconds=31)) == "stale"
    assert tracker.classify(_SCOPE_EURUSD, base + timedelta(seconds=100)) == "stale"


def test_stale_until_boundary_respected():
    tracker = _tracker()
    base = _now()
    tracker.record_observation(_SCOPE_EURUSD, base)
    assert tracker.classify(_SCOPE_EURUSD, base + timedelta(seconds=59)) == "stale"
    assert tracker.classify(_SCOPE_EURUSD, base + timedelta(seconds=60)) == "stale"


def test_per_scope_policies_do_not_leak():
    tracker = _tracker()
    base = _now()
    tracker.record_observation(_SCOPE_EURUSD, base)
    tracker.record_observation(_SCOPE_GBPUSD, base)
    # EURUSD fresh_seconds=30, GBPUSD fresh_seconds=10
    at_eur_fresh = base + timedelta(seconds=20)
    at_gbp_stale = base + timedelta(seconds=20)
    assert tracker.classify(_SCOPE_EURUSD, at_eur_fresh) == "fresh"
    assert tracker.classify(_SCOPE_GBPUSD, at_gbp_stale) == "stale"


def test_heartbeat_does_not_refresh_price_evidence():
    tracker = _tracker()
    base = _now()
    tracker.record_observation(_SCOPE_EURUSD, base)
    assert tracker.classify(_SCOPE_EURUSD, base + timedelta(seconds=40)) == "stale"
    # Heartbeat at +40s: connectivity evidence only, price stays stale.
    assert tracker.heartbeat(_SCOPE_EURUSD, base + timedelta(seconds=40)) == "stale"
    assert tracker.classify(_SCOPE_EURUSD, base + timedelta(seconds=40)) == "stale"


def test_evidence_contains_timestamps():
    tracker = _tracker()
    base = _now()
    tracker.record_observation(_SCOPE_EURUSD, base)
    ev = tracker.evidence(_SCOPE_EURUSD, base + timedelta(seconds=10))
    assert ev["state"] == "fresh"
    assert ev["last_valid_at"] == base
    assert ev["fresh_until"] == base + timedelta(seconds=30)
    assert ev["stale_until"] == base + timedelta(seconds=60)
    assert ev["policy_configured"] is True


__all__ = [
    "test_never_observed_is_unknown",
    "test_no_policy_is_never_fresh",
    "test_fresh_right_after_observation",
    "test_fresh_quote_becomes_stale_while_provider_silent",
    "test_stale_until_boundary_respected",
    "test_per_scope_policies_do_not_leak",
    "test_heartbeat_does_not_refresh_price_evidence",
    "test_evidence_contains_timestamps",
]
