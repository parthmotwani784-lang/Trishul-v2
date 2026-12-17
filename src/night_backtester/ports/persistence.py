"""Persistence ports — DuckDB/Parquet interfaces for research memory."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from ..contracts.checkpoint import CheckpointMetadata, PipelineCheckpoint
from ..contracts.research import (
    MorningReport,
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ValidationEvidence,
)


@dataclass(frozen=True, slots=True)
class FingerprintRecord:
    fingerprint_hash: str
    strategy_json: str
    first_seen: datetime
    times_tested: int
    best_result_hash: str | None
    status: str  # 'active', 'rejected', 'candidate'
    semantic_fingerprint: str | None = None


@dataclass(frozen=True, slots=True)
class RejectionLogEntry:
    fingerprint_hash: str
    stage: int
    reason_code: str
    reason_detail: str
    timestamp: datetime


@dataclass(frozen=True, slots=True)
class JobRecord:
    """Job record for deferred execution queue."""

    job_id: str
    payload: dict[str, Any]
    priority: int = 0
    max_retries: int = 3
    timeout_seconds: int = 3600
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.created_at is None:
            object.__setattr__(self, "created_at", datetime.now(UTC))


class ResearchMemory(Protocol):
    """Research memory — fingerprints, results, rejection patterns."""

    def add_fingerprint(self, record: FingerprintRecord) -> None: ...

    def get_fingerprint(self, fingerprint_hash: str) -> FingerprintRecord | None: ...

    def update_fingerprint(self, fingerprint_hash: str, **updates: Any) -> None: ...

    def fingerprint_exists(self, fingerprint_hash: str) -> bool: ...

    def semantic_fingerprint_exists(self, semantic_fingerprint: str) -> bool: ...

    def add_outcome(
        self, outcome: ResearchOutcome, semantic_fingerprint: str | None = None
    ) -> None: ...

    def get_outcome(self, job_id: str) -> ResearchOutcome | None: ...

    def get_outcomes_by_fingerprint(self, fingerprint_hash: str) -> list[ResearchOutcome]: ...

    def add_rejection(self, entry: RejectionLogEntry) -> None: ...

    def get_rejections(self, fingerprint_hash: str) -> list[RejectionLogEntry]: ...

    def get_rejection_patterns(self, stage: int | None = None) -> dict[str, int]: ...

    def add_validation(self, evidence: ValidationEvidence) -> None: ...

    def get_validation(
        self, strategy_fingerprint: str, dataset_hash: str
    ) -> ValidationEvidence | None: ...

    def register_dataset(self, dataset: ResearchDataset) -> None: ...

    def get_dataset(
        self, version: str, instrument: str, timeframe: str
    ) -> ResearchDataset | None: ...

    def list_datasets(self) -> list[ResearchDataset]: ...

    def add_morning_report(self, report: MorningReport) -> None: ...

    def get_morning_report(self, report_id: str) -> MorningReport | None: ...

    def list_morning_reports(self, limit: int = 100) -> list[MorningReport]: ...

    def close(self) -> None: ...


class CheckpointStore(Protocol):
    """Checkpoint persistence — versioned pipeline state."""

    def save(self, checkpoint: PipelineCheckpoint) -> str:
        """Save checkpoint, return content hash."""
        ...

    def load_latest(self) -> PipelineCheckpoint | None: ...

    def load(self, checkpoint_hash: str) -> PipelineCheckpoint | None: ...

    def verify_integrity(self, checkpoint: PipelineCheckpoint) -> bool: ...

    def list_checkpoints(self, limit: int = 100) -> list[CheckpointMetadata]: ...

    def prune_old(self, keep_latest: int = 50) -> int: ...


class JobQueue(Protocol):
    """Job queue with priorities and persistence."""

    def enqueue(self, job: ResearchJob) -> None: ...

    def dequeue(self, count: int) -> list[ResearchJob]: ...

    def claim(self, job_id: str) -> bool: ...

    def recover_running(self) -> int: ...

    def mark_completed(self, job_id: str) -> None: ...

    def mark_failed(self, job_id: str, error: str) -> None: ...

    def get_pending(self) -> list[ResearchJob]: ...

    def get_completed(self) -> list[str]: ...

    def get_failed(self) -> list[tuple[str, str]]: ...

    def size(self) -> int: ...

    def clear(self) -> None: ...


class BaseResearchMemory(ABC):
    """Base implementation with common validation."""

    @abstractmethod
    def _do_add_fingerprint(self, record: FingerprintRecord) -> None: ...

    @abstractmethod
    def _do_get_fingerprint(self, fingerprint_hash: str) -> FingerprintRecord | None: ...

    @abstractmethod
    def _do_update_fingerprint(self, fingerprint_hash: str, **updates: Any) -> None: ...

    @abstractmethod
    def _do_fingerprint_exists(self, fingerprint_hash: str) -> bool: ...

    @abstractmethod
    def _do_add_outcome(self, outcome: ResearchOutcome) -> None: ...

    @abstractmethod
    def _do_get_outcome(self, job_id: str) -> ResearchOutcome | None: ...

    @abstractmethod
    def _do_get_outcomes_by_fingerprint(self, fingerprint_hash: str) -> list[ResearchOutcome]: ...

    @abstractmethod
    def _do_add_rejection(self, entry: RejectionLogEntry) -> None: ...

    @abstractmethod
    def _do_get_rejections(self, fingerprint_hash: str) -> list[RejectionLogEntry]: ...

    @abstractmethod
    def _do_get_rejection_patterns(self, stage: int | None) -> dict[str, int]: ...

    @abstractmethod
    def _do_add_validation(self, evidence: ValidationEvidence) -> None: ...

    @abstractmethod
    def _do_get_validation(
        self, strategy_fingerprint: str, dataset_hash: str
    ) -> ValidationEvidence | None: ...

    @abstractmethod
    def _do_register_dataset(self, dataset: ResearchDataset) -> None: ...

    @abstractmethod
    def _do_get_dataset(
        self, version: str, instrument: str, timeframe: str
    ) -> ResearchDataset | None: ...

    @abstractmethod
    def _do_list_datasets(self) -> list[ResearchDataset]: ...

    @abstractmethod
    def _do_add_morning_report(self, report: MorningReport) -> None: ...

    @abstractmethod
    def _do_get_morning_report(self, report_id: str) -> MorningReport | None: ...

    @abstractmethod
    def _do_list_morning_reports(self, limit: int) -> list[MorningReport]: ...

    @abstractmethod
    def _do_close(self) -> None: ...

    def add_fingerprint(self, record: FingerprintRecord) -> None:
        if not record.fingerprint_hash or len(record.fingerprint_hash) != 64:
            raise ValueError("invalid fingerprint hash")
        self._do_add_fingerprint(record)

    def get_fingerprint(self, fingerprint_hash: str) -> FingerprintRecord | None:
        return self._do_get_fingerprint(fingerprint_hash)

    def update_fingerprint(self, fingerprint_hash: str, **updates: Any) -> None:
        self._do_update_fingerprint(fingerprint_hash, **updates)

    def fingerprint_exists(self, fingerprint_hash: str) -> bool:
        return self._do_fingerprint_exists(fingerprint_hash)

    def add_outcome(self, outcome: ResearchOutcome) -> None:
        self._do_add_outcome(outcome)

    def get_outcome(self, job_id: str) -> ResearchOutcome | None:
        return self._do_get_outcome(job_id)

    def get_outcomes_by_fingerprint(self, fingerprint_hash: str) -> list[ResearchOutcome]:
        return self._do_get_outcomes_by_fingerprint(fingerprint_hash)

    def add_rejection(self, entry: RejectionLogEntry) -> None:
        self._do_add_rejection(entry)

    def get_rejections(self, fingerprint_hash: str) -> list[RejectionLogEntry]:
        return self._do_get_rejections(fingerprint_hash)

    def get_rejection_patterns(self, stage: int | None = None) -> dict[str, int]:
        return self._do_get_rejection_patterns(stage)

    def add_validation(self, evidence: ValidationEvidence) -> None:
        self._do_add_validation(evidence)

    def get_validation(
        self, strategy_fingerprint: str, dataset_hash: str
    ) -> ValidationEvidence | None:
        return self._do_get_validation(strategy_fingerprint, dataset_hash)

    def register_dataset(self, dataset: ResearchDataset) -> None:
        self._do_register_dataset(dataset)

    def get_dataset(self, version: str, instrument: str, timeframe: str) -> ResearchDataset | None:
        return self._do_get_dataset(version, instrument, timeframe)

    def list_datasets(self) -> list[ResearchDataset]:
        return self._do_list_datasets()

    def add_morning_report(self, report: MorningReport) -> None:
        self._do_add_morning_report(report)

    def get_morning_report(self, report_id: str) -> MorningReport | None:
        return self._do_get_morning_report(report_id)

    def list_morning_reports(self, limit: int = 100) -> list[MorningReport]:
        return self._do_list_morning_reports(limit)

    def close(self) -> None:
        self._do_close()
