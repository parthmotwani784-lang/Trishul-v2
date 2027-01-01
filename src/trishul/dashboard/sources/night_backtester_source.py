"""Night Backtester read source. Read-only observer of research jobs and checkpoints."""

from __future__ import annotations

from datetime import datetime

from night_backtester.contracts.checkpoint import PipelineCheckpoint

from ..models import (
    DashboardSnapshot,
    ExecutionView,
    Health,
    ModuleView,
    PerformanceView,
    ResearchJobView,
)

MAX_CHECKPOINTS = 50


class NightBacktesterSource:
    """Night Backtester read source.

    Reports research job status, completed and pending jobs, checkpoint
    status, available backtest results and strategy research reports.
    Does not start research jobs.
    """

    def __init__(self, *, checkpoints: tuple[PipelineCheckpoint, ...] = ()) -> None:
        self._checkpoints = checkpoints[:MAX_CHECKPOINTS]

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._checkpoints:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="Night Backtester",
                        health="unavailable",
                        as_of=None,
                        detail="No backtester checkpoint catalog connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Build research job views from checkpoints
        jobs: list[ResearchJobView] = []
        completed_total = 0
        pending_total = 0
        latest_checkpoint: datetime | None = None
        for cp in self._checkpoints:
            if latest_checkpoint is None or cp.timestamp > latest_checkpoint:
                latest_checkpoint = cp.timestamp
            completed_total += cp.completed_count
            pending_total += cp.failed_count  # failed treated as not-completed for display
            status = "completed" if cp.phase.value == "completed" else "running"
            jobs.append(
                ResearchJobView(
                    key=f"night-backtester-{cp.config_hash[:12]}",
                    status=status,  # type: ignore[arg-type]
                    completed=cp.completed_count,
                    total=cp.completed_count + cp.failed_count,
                    checkpoint_status=cp.phase.value,
                    as_of=cp.timestamp,
                    provenance="accepted_contract",
                )
            )

        health: Health = (
            "healthy"
            if all(cp.phase.value == "completed" for cp in self._checkpoints)
            else "degraded"
        )

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="Night Backtester",
                    health=health,
                    as_of=latest_checkpoint,
                    detail=(
                        f"{len(jobs)} job(s), {completed_total} completed, "
                        f"{pending_total} pending/failed"
                    ),
                    provenance="accepted_contract",
                ),
            ),
            research_jobs=tuple(jobs),
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
