"""Tests for BRAHMA read-only integration projections (B5).

Covers: dashboard-compatible module views, aggregate readiness
projections, and rules-evidence read-side shapes. These projections are
pure functions: no downstream modules are imported or coupled to (B-D12).
A single module view is never a complete DashboardSnapshot.
"""

from __future__ import annotations

from datetime import UTC, datetime

from trishul.brahma.integration import (
    aggregate_readiness_projection,
    feed_health_module_view,
    rules_evidence_read_side,
)
from trishul.brahma.state import (
    AggregateHealth,
    ClockStatus,
    FeedHealth,
    FeedState,
    Freshness,
    ScopeKey,
    SequenceStatus,
)


def _utc(year=2026, month=1, day=1, hour=0, minute=0, second=0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


def _scope_key(**overrides) -> ScopeKey:
    base = dict(
        provider="synthetic",
        feed_id="feed-1",
        account_id=None,
        session_id=None,
        runtime_instance="runtime-1",
        connection_epoch=2,
        subscription_id="sub-1",
        canonical_instrument="EURUSD",
        source_symbol="EURUSD",
        data_type="tick",
        timeframe=None,
        price_basis=None,
        config_version=None,
    )
    base.update(overrides)
    return ScopeKey(**base)


def _health(
    *,
    state: FeedState = "healthy",
    freshness: Freshness = "fresh",
    sequence: SequenceStatus = "continuous",
    clock: ClockStatus = "healthy",
    epoch: int = 2,
    gap=None,
    reason=None,
    anomaly=False,
) -> FeedHealth:
    return FeedHealth(
        scope_key=_scope_key(connection_epoch=epoch),
        state=state,
        freshness=freshness,
        sequence_status=sequence,
        clock_status=clock,
        connection_epoch=epoch,
        last_valid_at=_utc(),
        fresh_until=_utc(2026, 1, 2),
        received_at=_utc(),
        gap_evidence=gap,
        clock_anomaly=anomaly,
        unsupported_reason=reason,
    )


def test_feed_health_module_view_shape() -> None:
    health = _health(state="healthy")
    view = feed_health_module_view(health, as_of=_utc(), provenance="synthetic_fixture")
    assert set(view) == {"name", "health", "as_of", "detail", "provenance"}
    assert view["name"] == "synthetic.feed-1"
    assert view["health"] == "healthy"
    assert view["as_of"] == _utc()
    assert view["provenance"] == "synthetic_fixture"
    assert "epoch=2" in view["detail"]
    assert "seq=continuous" in view["detail"]
    assert "clock=healthy" in view["detail"]


def test_feed_health_module_view_maps_states_to_dashboard_domain() -> None:
    cases = {
        "healthy": "healthy",
        "degraded": "degraded",
        "failed": "blocked",
        "unknown": "unavailable",
        "unsupported": "unavailable",
    }
    for state, expected in cases.items():
        view = feed_health_module_view(_health(state=state), as_of=_utc())
        assert view["health"] == expected


def test_feed_health_module_view_reports_gap_and_unsupported_in_detail() -> None:
    view = feed_health_module_view(
        _health(state="degraded", gap="discontinuity: last=3 observed=7")
    )
    assert "gap=discontinuity: last=3 observed=7" in view["detail"]
    view = feed_health_module_view(
        _health(state="unsupported", reason="provider has no source sequence")
    )
    assert "unsupported=provider has no source sequence" in view["detail"]


def test_feed_health_module_view_is_not_a_full_dashboard_snapshot() -> None:
    """A single module view does not satisfy the full dashboard contract (B5)."""
    view = feed_health_module_view(_health())
    # Only ModuleView-shaped keys are produced; no DashboardSnapshot claim.
    assert set(view) <= {"name", "health", "as_of", "detail", "provenance"}


def test_aggregate_readiness_projection_shape() -> None:
    aggregate = AggregateHealth(
        overall="degraded",
        scope_count=3,
        healthy_count=1,
        degraded_count=1,
        failed_count=0,
        unknown_count=1,
        unsupported_count=0,
        unhealthy_scopes=("synthetic|feed-1||runtime-1|2|sub-b|EURUSD|EURUSD|tick||",),
    )
    stamp = _utc()
    projection = aggregate_readiness_projection(aggregate, generated_at=stamp)
    assert projection["overall"] == "degraded"
    assert projection["scope_count"] == 3
    assert projection["healthy_count"] == 1
    assert projection["degraded_count"] == 1
    assert projection["unknown_count"] == 1
    assert projection["fully_healthy"] is False
    assert projection["generated_at"] == stamp
    assert projection["provenance"] == "synthetic_fixture"
    assert projection["unhealthy_scopes"] == [
        "synthetic|feed-1||runtime-1|2|sub-b|EURUSD|EURUSD|tick||"
    ]


def test_aggregate_projection_fully_healthy_when_all_scopes_healthy() -> None:
    aggregate = AggregateHealth(
        overall="healthy",
        scope_count=2,
        healthy_count=2,
        degraded_count=0,
        failed_count=0,
        unknown_count=0,
        unsupported_count=0,
        unhealthy_scopes=(),
        valid_from=_utc(),
        fresh_until=_utc(2026, 1, 2),
    )
    projection = aggregate_readiness_projection(aggregate, generated_at=_utc())
    assert projection["fully_healthy"] is True
    assert projection["unhealthy_scopes"] == []


def test_rules_evidence_read_side_shape() -> None:
    health = _health(state="healthy")
    evidence = rules_evidence_read_side(health, as_of=_utc())
    assert evidence["source"] == "synthetic"
    assert evidence["feed"] == "feed-1"
    assert evidence["instrument"] == "EURUSD"
    assert evidence["source_symbol"] == "EURUSD"
    assert evidence["data_type"] == "tick"
    assert evidence["timeframe"] is None
    assert evidence["price_basis"] is None
    assert evidence["connection_epoch"] == 2
    assert evidence["freshness"] == "fresh"
    assert evidence["sequence_status"] == "continuous"
    assert evidence["clock_status"] == "healthy"
    assert evidence["clock_anomaly"] is False
    assert evidence["gap_evidence"] is None
    assert isinstance(evidence["last_valid_at"], datetime)
    assert isinstance(evidence["received_at"], datetime)


def test_rules_evidence_read_side_carries_gap_and_anomaly() -> None:
    health = _health(state="failed", gap="last=5 observed=9", anomaly=True)
    evidence = rules_evidence_read_side(health, as_of=_utc())
    assert evidence["gap_evidence"] == "last=5 observed=9"
    assert evidence["clock_anomaly"] is True


def test_projections_are_plain_dicts_without_downstream_coupling() -> None:
    """No dashboard, ruleswatcher, or notification types appear in output."""
    view = feed_health_module_view(_health())
    projection = aggregate_readiness_projection(
        AggregateHealth(
            overall="healthy",
            scope_count=0,
            healthy_count=0,
            degraded_count=0,
            failed_count=0,
            unknown_count=0,
            unsupported_count=0,
            unhealthy_scopes=(),
        )
    )
    evidence = rules_evidence_read_side(_health())
    for value in (*view.values(), *projection.values(), *evidence.values()):
        assert not hasattr(value, "__pydantic_fields__")
