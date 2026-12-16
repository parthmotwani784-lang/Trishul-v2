"""Night Backtester checkpoint contracts — resumable pipeline state."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, UTC
from enum import Enum
from pathlib import Path
from typing import Mapping

from ..contracts.research import ComputeProvider, JobStatus, ResearchJob


class PipelinePhase(str, Enum):
    INITIALIZED = "initialized"
    GENERATION = "generation"
    DEDUPLICATION = "deduplication"
    SHARED_FEATURES = "shared_features"
    SCREENING = "screening"
    BACKTEST = "backtest"
    OPTIMIZATION = "optimization"
    VALIDATION = "validation"
    RANKING = "ranking"
    MEMORY_UPDATE = "memory_update"
    REPORTING = "reporting"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class JobQueueSnapshot:
    pending_job_ids: tuple[str, ...]
    completed_job_ids: tuple[str, ...]
    failed_job_ids: tuple[str, ...]
    running_job_id: str | None = None


@dataclass(frozen=True, slots=True)
class GeneratorState:
    rng_seed: int
    explored_space_hash: str
    regime_context: str
    templates_used: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PipelineCheckpoint:
    """Complete pipeline state for recovery."""

    timestamp: datetime
    phase: PipelinePhase
    job_queue: JobQueueSnapshot
    generator_state: GeneratorState
    memory_snapshot_hash: str  # SHA-256 of DuckDB at checkpoint
    completed_count: int
    failed_count: int
    compute_time_seconds: float
    provider: ComputeProvider
    config_hash: str

    @property
    def is_valid(self) -> bool:
        return self.completed_count >= 0 and self.compute_time_seconds >= 0


@dataclass(frozen=True, slots=True)
class CheckpointMetadata:
    """Index entry for checkpoint catalog."""

    checkpoint_hash: str
    timestamp: datetime
    phase: PipelinePhase
    completed_count: int
    file_path: Path
    size_bytes: int
    valid: bool = True