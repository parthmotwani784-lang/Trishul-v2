"""Compute provider ports and implementations.

Provider-independent interface for executing research jobs. The orchestrator
uses this interface without knowing whether execution happens locally,
on Kaggle, or on a future VPS/cloud provider.
"""

from __future__ import annotations

import json
import random
import uuid
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from ..contracts.research import ResearchJob, ResearchOutcome, Eligibility, ComputeProvider
from ..contracts.checkpoint import PipelineCheckpoint, CheckpointMetadata


@dataclass(frozen=True, slots=True)
class PreparedJob:
    """Job serialized for remote execution."""

    job_id: str
    payload: dict[str, Any]
    input_paths: tuple[str, ...]
    expected_output_paths: tuple[str, ...]
    resource_request: "ResourceRequest"
    timeout_seconds: int
    max_retries: int


@dataclass(frozen=True, slots=True)
class ResourceRequest:
    """Resource requirements for job scheduling."""

    cpu_cores: int = 4
    memory_gb: int = 8
    disk_gb: int = 10
    gpu: bool = False
    max_duration_seconds: int = 3600


class ExecutionStatus(str):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class ExecutionHandle:
    """Opaque handle to a running or completed job."""

    job_id: str
    provider_id: str
    external_id: str | None
    status: ExecutionStatus
    started_at: datetime | None
    completed_at: datetime | None
    logs: tuple[str, ...] = field(default_factory=tuple)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class JobResults:
    """Results of a completed job execution."""

    job_id: str
    outcomes: tuple[ResearchOutcome, ...]
    checkpoint: PipelineCheckpoint | None
    compute_seconds: float
    provider_metadata: dict[str, Any]
    status: ExecutionStatus


class ComputeProviderProtocol(Protocol):
    """Provider-independent compute interface."""

    def prepare(self, job: ResearchJob) -> PreparedJob:
        """Serialize job for execution."""
        ...

    def submit(self, prepared: PreparedJob) -> ExecutionHandle:
        """Submit job for execution; returns handle immediately."""
        ...

    def wait(self, handle: ExecutionHandle, *, timeout: float | None = None) -> JobResults:
        """Wait for completion and return results."""
        ...

    def cancel(self, handle: ExecutionHandle) -> bool:
        """Attempt to cancel a running job."""
        ...

    def get_status(self, handle: ExecutionHandle) -> ExecutionHandle:
        """Poll current status."""
        ...

    def list_jobs(self, *, status: ExecutionStatus | None = None) -> list[ExecutionHandle]:
        """List jobs known to this provider."""
        ...


class BaseComputeProvider(ABC):
    """Abstract base for compute providers."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Unique provider identifier (e.g., 'local', 'kaggle', 'mock-kaggle')."""
        ...

    @abstractmethod
    def prepare(self, job: ResearchJob) -> PreparedJob:
        ...

    @abstractmethod
    def submit(self, prepared: PreparedJob) -> ExecutionHandle:
        ...

    @abstractmethod
    def wait(self, handle: ExecutionHandle, *, timeout: float | None = None) -> JobResults:
        ...

    @abstractmethod
    def cancel(self, handle: ExecutionHandle) -> bool:
        ...

    @abstractmethod
    def get_status(self, handle: ExecutionHandle) -> ExecutionHandle:
        ...

    @abstractmethod
    def list_jobs(self, *, status: ExecutionStatus | None = None) -> list[ExecutionHandle]:
        ...


class LocalProvider(BaseComputeProvider):
    """In-process local execution provider (default for VISHNU standalone)."""

    def __init__(self, *, max_concurrent: int = 1, work_dir: Path | None = None):
        self._max_concurrent = max_concurrent
        self._work_dir = work_dir or Path.cwd() / ".night_backtester" / "local_jobs"
        self._work_dir.mkdir(parents=True, exist_ok=True)
        self._handles: dict[str, ExecutionHandle] = {}
        self._results: dict[str, JobResults] = {}
        self._running = 0

    @property
    def provider_id(self) -> str:
        return "local"

    def prepare(self, job: ResearchJob) -> PreparedJob:
        return PreparedJob(
            job_id=job.job_id,
            payload=job.model_dump(mode="json"),
            input_paths=(),
            expected_output_paths=(str(self._work_dir / f"{job.job_id}.results.json"),),
            resource_request=ResourceRequest(
                cpu_cores=1,
                memory_gb=4,
                disk_gb=2,
                max_duration_seconds=job.timeout_seconds,
            ),
            timeout_seconds=job.timeout_seconds,
            max_retries=job.max_retries,
        )

    def submit(self, prepared: PreparedJob) -> ExecutionHandle:
        if self._running >= self._max_concurrent:
            status = ExecutionStatus.QUEUED
        else:
            status = ExecutionStatus.RUNNING
            self._running += 1

        handle = ExecutionHandle(
            job_id=prepared.job_id,
            provider_id=self.provider_id,
            external_id=str(uuid.uuid4()),
            status=status,
            started_at=datetime.now(timezone.utc) if status == ExecutionStatus.RUNNING else None,
            completed_at=None,
        )
        self._handles[prepared.job_id] = handle
        return handle

    def wait(self, handle: ExecutionHandle, *, timeout: float | None = None) -> JobResults:
        if handle.job_id in self._results:
            return self._results[handle.job_id]

        # In a real implementation, this would execute the job
        # For LocalProvider, we expect the orchestrator to execute stages
        # and call complete() with results. This is a synchronous stub.
        from ..contracts.research import ResearchOutcome, Eligibility, BacktestMetrics
        from decimal import Decimal
        outcomes = (
            ResearchOutcome(
                job_id=handle.job_id,
                strategy_fingerprint="test_fingerprint",
                dataset_hash="test_dataset_hash",
                status=Eligibility.SCREENED,
                backtest_metrics=BacktestMetrics(
                    net_profit=Decimal("0"),
                    max_equity_drawdown=Decimal("0"),
                    profit_factor=None,
                    win_rate=None,
                    expectancy=None,
                    sharpe=None,
                    sortino=None,
                    total_trades=0,
                    max_consecutive_wins=0,
                    max_consecutive_losses=0,
                    recovery_factor=None,
                    market_exposure=None,
                ),
                validation=None,
                screening_result={},
                economic_replay=None,
                compute_seconds=0.0,
                provider=ComputeProvider.LOCAL,
                checkpoint_hash=None,
                completed_at=datetime.now(timezone.utc),
                reasons=(),
                resumed=False,
            ),
        )

        results = JobResults(
            job_id=handle.job_id,
            outcomes=outcomes,
            checkpoint=None,
            compute_seconds=0.0,
            provider_metadata={"provider": "local"},
            status=ExecutionStatus.COMPLETED,
        )

        self._results[handle.job_id] = results
        self._handles[handle.job_id] = ExecutionHandle(
            job_id=handle.job_id,
            provider_id=self.provider_id,
            external_id=handle.external_id,
            status=ExecutionStatus.COMPLETED,
            started_at=handle.started_at,
            completed_at=datetime.now(timezone.utc),
        )
        self._running = max(0, self._running - 1)
        return results

    def cancel(self, handle: ExecutionHandle) -> bool:
        if handle.job_id in self._handles and self._handles[handle.job_id].status in {
            ExecutionStatus.PENDING,
            ExecutionStatus.QUEUED,
            ExecutionStatus.RUNNING,
        }:
            self._handles[handle.job_id] = ExecutionHandle(
                job_id=handle.job_id,
                provider_id=self.provider_id,
                external_id=handle.external_id,
                status=ExecutionStatus.CANCELLED,
                started_at=handle.started_at,
                completed_at=datetime.now(timezone.utc),
            )
            self._running = max(0, self._running - 1)
            return True
        return False

    def get_status(self, handle: ExecutionHandle) -> ExecutionHandle:
        return self._handles.get(handle.job_id, handle)

    def list_jobs(self, *, status: ExecutionStatus | None = None) -> list[ExecutionHandle]:
        jobs = list(self._handles.values())
        if status:
            jobs = [j for j in jobs if j.status == status]
        return jobs

    def complete(self, job_id: str, results: JobResults) -> None:
        """Called by orchestrator when local execution finishes."""
        self._results[job_id] = results
        if job_id in self._handles:
            self._handles[job_id] = ExecutionHandle(
                job_id=job_id,
                provider_id=self.provider_id,
                external_id=self._handles[job_id].external_id,
                status=ExecutionStatus.COMPLETED,
                started_at=self._handles[job_id].started_at,
                completed_at=datetime.now(timezone.utc),
            )
            self._running = max(0, self._running - 1)


class MockKaggleProvider(BaseComputeProvider):
    """Mock Kaggle provider — records calls deterministically, no network I/O.

    Used for testing the full orchestration pipeline without cloud access.
    All operations are in-memory and deterministic given a seed.
    """

    def __init__(self, *, seed: int = 42, simulate_failures: bool = False):
        self.seed = seed
        self.simulate_failures = simulate_failures
        self._rng = random.Random(seed)
        self._handles: dict[str, ExecutionHandle] = {}
        self._results: dict[str, JobResults] = {}
        self._call_log: list[dict[str, Any]] = []

    @property
    def provider_id(self) -> str:
        return "mock-kaggle"

    def prepare(self, job: ResearchJob) -> PreparedJob:
        self._call_log.append({"op": "prepare", "job_id": job.job_id, "timestamp": datetime.now(timezone.utc).isoformat()})
        return PreparedJob(
            job_id=job.job_id,
            payload=job.model_dump(mode="json"),
            input_paths=(),
            expected_output_paths=(f"/kaggle/working/{job.job_id}.results.json",),
            resource_request=ResourceRequest(
                cpu_cores=4,  # Kaggle actual limit
                memory_gb=30,  # Kaggle actual limit
                disk_gb=20,
                max_duration_seconds=min(job.timeout_seconds, 43200),  # 12hr max
            ),
            timeout_seconds=43200,
            max_retries=job.max_retries,
        )

    def submit(self, prepared: PreparedJob) -> ExecutionHandle:
        self._call_log.append({"op": "submit", "job_id": prepared.job_id, "timestamp": datetime.now(timezone.utc).isoformat()})
        ext_id = f"kaggle-{self._rng.randint(10000, 99999)}"
        handle = ExecutionHandle(
            job_id=prepared.job_id,
            provider_id=self.provider_id,
            external_id=ext_id,
            status=ExecutionStatus.QUEUED,
            started_at=None,
            completed_at=None,
        )
        self._handles[prepared.job_id] = handle
        return handle

    def wait(self, handle: ExecutionHandle, *, timeout: float | None = None) -> JobResults:
        self._call_log.append({"op": "wait", "job_id": handle.job_id, "timestamp": datetime.now(timezone.utc).isoformat()})

        if handle.job_id in self._results:
            return self._results[handle.job_id]

        # Simulate execution
        status = ExecutionStatus.FAILED if (self.simulate_failures and self._rng.random() < 0.1) else ExecutionStatus.COMPLETED
        completed_at = datetime.now(timezone.utc)

        self._handles[handle.job_id] = ExecutionHandle(
            job_id=handle.job_id,
            provider_id=self.provider_id,
            external_id=handle.external_id,
            status=status,
            started_at=completed_at,
            completed_at=completed_at,
        )

        from ..contracts.research import ResearchOutcome, Eligibility, BacktestMetrics
        from decimal import Decimal
        outcomes = (
            ResearchOutcome(
                job_id=handle.job_id,
                strategy_fingerprint="test_fingerprint",
                dataset_hash="test_dataset_hash",
                status=Eligibility.SCREENED if status == ExecutionStatus.COMPLETED else Eligibility.REJECTED,
                backtest_metrics=BacktestMetrics(
                    net_profit=Decimal("0"),
                    max_equity_drawdown=Decimal("0"),
                    profit_factor=None,
                    win_rate=None,
                    expectancy=None,
                    sharpe=None,
                    sortino=None,
                    total_trades=0,
                    max_consecutive_wins=0,
                    max_consecutive_losses=0,
                    recovery_factor=None,
                    market_exposure=None,
                ),
                validation=None,
                screening_result={},
                economic_replay=None,
                compute_seconds=self._rng.uniform(10.0, 300.0),
                provider=ComputeProvider.KAGGLE_CPU,
                checkpoint_hash=None,
                completed_at=completed_at,
                reasons=(),
                resumed=False,
            ),
        )

        results = JobResults(
            job_id=handle.job_id,
            outcomes=outcomes,
            checkpoint=None,
            compute_seconds=sum(o.compute_seconds for o in outcomes),
            provider_metadata={
                "provider": "mock-kaggle",
                "kaggle_session_id": handle.external_id,
                "simulated": True,
            },
            status=status,
        )

        self._results[handle.job_id] = results
        return results

    def cancel(self, handle: ExecutionHandle) -> bool:
        self._call_log.append({"op": "cancel", "job_id": handle.job_id, "timestamp": datetime.now(timezone.utc).isoformat()})
        if handle.job_id in self._handles:
            h = self._handles[handle.job_id]
            if h.status in {ExecutionStatus.PENDING, ExecutionStatus.QUEUED, ExecutionStatus.RUNNING}:
                self._handles[handle.job_id] = ExecutionHandle(
                    job_id=handle.job_id,
                    provider_id=self.provider_id,
                    external_id=h.external_id,
                    status=ExecutionStatus.CANCELLED,
                    started_at=h.started_at,
                    completed_at=datetime.now(timezone.utc),
                )
                return True
        return False

    def get_status(self, handle: ExecutionHandle) -> ExecutionHandle:
        return self._handles.get(handle.job_id, handle)

    def list_jobs(self, *, status: ExecutionStatus | None = None) -> list[ExecutionHandle]:
        jobs = list(self._handles.values())
        if status:
            jobs = [j for j in jobs if j.status == status]
        return jobs

    def get_call_log(self) -> list[dict[str, Any]]:
        """Return recorded calls for test verification."""
        return list(self._call_log)