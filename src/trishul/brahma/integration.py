"""Read-only integration projections for BRAHMA readiness evidence.

Pure functions: no downstream modules are imported, called, or coupled to
(B-D12). Shapes mirror existing contract domains (dashboard module views,
notification intake, rules-evidence read side) without importing them.

A per-module view is not a complete ``DashboardSnapshot`` (B5) and these
projections never claim financial, rule, or execution authority.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from trishul.contracts.types import UtcTime

from .state import AggregateHealth, FeedHealth

_DASHBOARD_HEALTH_MAP: dict[str, str] = {
    "healthy": "healthy",
    "degraded": "degraded",
    "failed": "blocked",
    "unknown": "unavailable",
    "unsupported": "unavailable",
}


def _health_detail(health: FeedHealth) -> str:
    parts = [
        f"epoch={health.connection_epoch}",
        f"seq={health.sequence_status}",
        f"clock={health.clock_status}",
    ]
    if health.gap_evidence:
        parts.append(f"gap={health.gap_evidence}")
    if health.unsupported_reason:
        parts.append(f"unsupported={health.unsupported_reason}")
    return "; ".join(parts)


def feed_health_module_view(
    health: FeedHealth,
    *,
    as_of: UtcTime | None = None,
    provenance: str = "synthetic_fixture",
) -> dict[str, Any]:
    """Dashboard-compatible ModuleView-shaped dict for one feed scope.

    Keys mirror ``trishul.dashboard.ModuleView`` (name, health, as_of,
    detail, provenance). This is a single module view, not a complete
    ``DashboardSnapshot``, and never claims to satisfy the full dashboard
    contract (B5).
    """
    health = health.at(as_of if as_of is not None else datetime.now(UTC))
    return {
        "name": f"{health.scope_key.provider}.{health.scope_key.feed_id}",
        "health": _DASHBOARD_HEALTH_MAP[health.state],
        "as_of": as_of,
        "detail": _health_detail(health),
        "provenance": provenance,
    }


def aggregate_readiness_projection(
    aggregate: AggregateHealth,
    *,
    generated_at: UtcTime | None = None,
    provenance: str = "synthetic_fixture",
) -> dict[str, Any]:
    """Read-only aggregate readiness projection.

    Derived from per-scope health; unhealthy scopes are listed explicitly
    and never concealed (B-D08).
    """
    at = generated_at if generated_at is not None else datetime.now(UTC)
    if aggregate.is_fully_healthy and (
        aggregate.valid_from is None
        or aggregate.fresh_until is None
        or not aggregate.valid_from <= at < aggregate.fresh_until
    ):
        aggregate = replace(
            aggregate,
            overall="unknown",
            healthy_count=0,
            unknown_count=aggregate.unknown_count + aggregate.healthy_count,
            unhealthy_scopes=aggregate.scope_ids,
        )
    return {
        "overall": aggregate.overall,
        "scope_count": aggregate.scope_count,
        "healthy_count": aggregate.healthy_count,
        "degraded_count": aggregate.degraded_count,
        "failed_count": aggregate.failed_count,
        "unknown_count": aggregate.unknown_count,
        "unsupported_count": aggregate.unsupported_count,
        "unhealthy_scopes": list(aggregate.unhealthy_scopes),
        "fully_healthy": aggregate.is_fully_healthy,
        "generated_at": generated_at,
        "provenance": provenance,
    }


def rules_evidence_read_side(health: FeedHealth, *, as_of: UtcTime | None = None) -> dict[str, Any]:
    """Factual market-source evidence for RulesWatcher consumption (read-only).

    RulesWatcher remains authoritative for rule evidence, versions, and
    policy integration (B-D12). BRAHMA contributes source health,
    freshness, sequence integrity, and clock integrity only.
    """
    health = health.at(as_of if as_of is not None else datetime.now(UTC))
    return {
        "source": health.scope_key.provider,
        "feed": health.scope_key.feed_id,
        "instrument": health.scope_key.canonical_instrument,
        "source_symbol": health.scope_key.source_symbol,
        "data_type": health.scope_key.data_type,
        "timeframe": health.scope_key.timeframe,
        "price_basis": health.scope_key.price_basis,
        "connection_epoch": health.connection_epoch,
        "freshness": health.freshness,
        "sequence_status": health.sequence_status,
        "clock_status": health.clock_status,
        "clock_anomaly": health.clock_anomaly,
        "gap_evidence": health.gap_evidence,
        "last_valid_at": health.last_valid_at,
        "received_at": health.received_at,
    }


__all__ = [
    "aggregate_readiness_projection",
    "feed_health_module_view",
    "rules_evidence_read_side",
]
