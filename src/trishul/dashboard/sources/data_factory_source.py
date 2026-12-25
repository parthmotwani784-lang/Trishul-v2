"""Data Factory read source. Read-only observer of data coverage and ingestion."""

from __future__ import annotations

from datetime import datetime

from ..models import (
    CoverageView,
    DashboardSnapshot,
    ExecutionView,
    Health,
    ModuleView,
    PerformanceView,
)

MAX_COVERAGE_ENTRIES = 100


class DataFactorySource:
    """Data Factory read source.

    Reports available instruments, historical date coverage, missing
    partitions, ingestion status, reconciliation status and data acceptance
    status. Consumes existing metadata and reports. Does not initiate
    historical archive scans.
    """

    def __init__(
        self,
        *,
        coverage: tuple[CoverageView, ...] = (),
        instruments_available: int = 0,
    ) -> None:
        self._coverage = coverage[:MAX_COVERAGE_ENTRIES]
        self._instruments_available = instruments_available

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._coverage and self._instruments_available == 0:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="Data Factory",
                        health="unavailable",
                        as_of=None,
                        detail="No data catalog connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Determine overall health from coverage freshness and completeness
        any_stale = False
        any_missing = False
        total_missing_partitions = 0
        for entry in self._coverage:
            if entry.ingestion_status not in (None, "complete", "healthy"):
                any_stale = True
            if entry.reconciliation_status not in (None, "reconciled", "healthy"):
                any_stale = True
            total_missing_partitions += entry.missing_partitions
            if entry.missing_partitions > 0:
                any_missing = True

        health: Health = (
            "degraded" if any_stale or any_missing else "healthy"
        )

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="Data Factory",
                    health=health,
                    as_of=None,
                    detail=(
                        f"{self._instruments_available} instrument(s), "
                        f"{len(self._coverage)} coverage entry(ies), "
                        f"{total_missing_partitions} missing partition(s)"
                    ),
                    provenance="accepted_contract",
                ),
            ),
            coverage=self._coverage,
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
