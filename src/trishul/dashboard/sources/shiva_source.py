"""SHIVA execution read source. Read-only observer; never submits or modifies orders."""

from __future__ import annotations

from datetime import datetime

from trishul.contracts.execution import ExecutionReport, OrderIntent

from ..models import (
    DashboardSnapshot,
    ExecutionView,
    Health,
    ModuleView,
    PerformanceView,
)

MAX_REPORTS = 200
MAX_INTENTS = 200


class ShivaSource:
    """SHIVA execution read source.

    Projects execution reports and order evidence into a DashboardSnapshot
    fragment. No order submission or modification.
    """

    def __init__(
        self,
        *,
        reports: tuple[ExecutionReport, ...] = (),
        intents: tuple[OrderIntent, ...] = (),
    ) -> None:
        self._reports = reports[:MAX_REPORTS]
        self._intents = intents[:MAX_INTENTS]

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._reports and not self._intents:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="SHIVA",
                        health="unavailable",
                        as_of=None,
                        detail="No execution adapter connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Aggregate execution evidence
        statuses = {report.status for report in self._reports}
        if "rejected" in statuses or "unknown" in statuses:
            health: Health = "degraded"
        else:
            health = "healthy"

        latest_event: datetime | None = None
        for report in self._reports:
            if report.received_at is not None and (latest_event is None or report.received_at > latest_event):
                latest_event = report.received_at

        rejected = sum(1 for r in self._reports if r.status == "rejected")
        uncertain = sum(1 for r in self._reports if r.status == "unknown")

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="SHIVA",
                    health=health,
                    as_of=latest_event,
                    detail=(
                        f"{len(self._reports)} report(s), {rejected} rejected, "
                        f"{uncertain} uncertain"
                    ),
                    provenance="accepted_contract",
                ),
            ),
            execution=ExecutionView(
                status=(
                    "planned"
                    if not self._reports
                    else "unavailable"
                ),
                submission_latency_ms=None,
                first_last_skew_ms=None,
                acknowledgement_state=(
                    "rejected" if rejected > 0 else "uncertain" if uncertain > 0 else "acknowledged"
                ),
                reconciliation_status=(
                    "reconciled" if rejected == 0 and uncertain == 0 else "unreconciled"
                ),
                position_count=len(self._reports),
                order_count=len(self._intents),
                provenance="accepted_contract",
            ),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
