"""V6 — Dashboard progress and qualification projections (read-only).

Exposes compatible research progress, configuration fields, qualification
results and rejection reasons. Implements no dashboard server.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .contracts import QualificationState


@dataclass(frozen=True)
class DashboardSummary:
    """Read-only summary VISHNU can expose to a dashboard (no server here)."""

    total_candidates: int
    qualified: int
    rejected: int
    deferred: int
    unverified: int
    artifacts_stored: int
    approvals_recorded: int
    approvals_revoked: int


@dataclass(frozen=True)
class QualificationProjection:
    """Read-only projection for a single candidate."""

    candidate_id: str
    state: QualificationState
    evidence_digest: str | None = None
    rejection_reason: str | None = None
    note: str = (
        "Synthetic qualification results do not certify actual historical or "
        "live performance."
    )


def summarize_states(results: list[Any]) -> DashboardSummary:
    """Aggregate qualification results into a dashboard summary."""
    counts: dict[str, int] = {
        "qualified": 0,
        "rejected": 0,
        "deferred": 0,
        "unverified": 0,
    }
    for result in results:
        state = getattr(result, "state", None)
        name = str(state) if state is not None else "unverified"
        if name in counts:
            counts[name] += 1
        else:
            counts["unverified"] += 1
    return DashboardSummary(
        total_candidates=len(results),
        qualified=counts["qualified"],
        rejected=counts["rejected"],
        deferred=counts["deferred"],
        unverified=counts["unverified"],
        artifacts_stored=0,
        approvals_recorded=0,
        approvals_revoked=0,
    )
