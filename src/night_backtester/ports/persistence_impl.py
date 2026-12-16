"""Persistence implementations: DuckDB for research memory, SQLite for checkpoints and job queue."""

from __future__ import annotations

import json
import sqlite3
import hashlib
from collections.abc import Iterator
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from ..contracts.research import (
    ResearchDataset,
    ResearchJob,
    ResearchOutcome,
    ResearchStrategy,
    ValidationEvidence,
    MorningReport,
    Eligibility,
)
from ..contracts.checkpoint import (
    PipelineCheckpoint, CheckpointMetadata, PipelinePhase,
    JobQueueSnapshot, GeneratorState
)
from ..contracts.research import ComputeProvider as ResearchComputeProvider
from .persistence import (
    ResearchMemory,
    CheckpointStore,
    JobQueue,
    FingerprintRecord,
    RejectionLogEntry,
)


class DuckDBResearchMemory(ResearchMemory):
    """DuckDB-backed research memory with Parquet export support."""

    def __init__(self, path: Path, *, read_only: bool = False):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = duckdb.connect(str(path), read_only=read_only)
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS fingerprints (
                fingerprint_hash VARCHAR(64) PRIMARY KEY,
                semantic_fingerprint VARCHAR(64),  -- V11 configuration_digest for dataset/config-aware deduplication
                strategy_json TEXT NOT NULL,
                first_seen TIMESTAMP NOT NULL,
                times_tested INTEGER NOT NULL DEFAULT 0,
                best_result_hash VARCHAR(64),
                status VARCHAR(20) NOT NULL DEFAULT 'active',
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_fingerprints_semantic ON fingerprints(semantic_fingerprint)
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS outcomes (
                job_id VARCHAR(64) PRIMARY KEY,
                fingerprint_hash VARCHAR(64) NOT NULL,
                strategy_json TEXT NOT NULL,
                eligibility VARCHAR(20) NOT NULL,
                screening_json TEXT,
                backtest_json TEXT,
                validation_json TEXT,
                optimization_json TEXT,
                rank INTEGER NOT NULL DEFAULT 0,
                compute_seconds DOUBLE NOT NULL DEFAULT 0.0,
                completed_at TIMESTAMP NOT NULL,
                FOREIGN KEY (fingerprint_hash) REFERENCES fingerprints(fingerprint_hash)
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_outcomes_fingerprint ON outcomes(fingerprint_hash)
        """)
        self._conn.execute("CREATE SEQUENCE IF NOT EXISTS rejections_seq")
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS rejections (
                id BIGINT PRIMARY KEY DEFAULT nextval('rejections_seq'),
                fingerprint_hash VARCHAR(64) NOT NULL,
                stage INTEGER NOT NULL,
                reason_code VARCHAR(64) NOT NULL,
                reason_detail TEXT NOT NULL,
                timestamp TIMESTAMP NOT NULL,
                FOREIGN KEY (fingerprint_hash) REFERENCES fingerprints(fingerprint_hash)
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_rejections_fingerprint ON rejections(fingerprint_hash)
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_rejections_stage ON rejections(stage)
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS validations (
                strategy_fingerprint VARCHAR(64) NOT NULL,
                dataset_hash VARCHAR(64) NOT NULL,
                evidence_json TEXT NOT NULL,
                completed_at TIMESTAMP NOT NULL,
                PRIMARY KEY (strategy_fingerprint, dataset_hash)
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS datasets (
                version VARCHAR(64) NOT NULL,
                instrument VARCHAR(32) NOT NULL,
                timeframe VARCHAR(16) NOT NULL,
                partition VARCHAR(16) NOT NULL,
                dataset_json TEXT NOT NULL,
                registered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (version, instrument, timeframe, partition)
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS morning_reports (
                report_id VARCHAR(64) PRIMARY KEY,
                report_json TEXT NOT NULL,
                generated_at TIMESTAMP NOT NULL
            )
        """)

    def _row_to_fingerprint(self, row: tuple) -> FingerprintRecord:
        return FingerprintRecord(
            fingerprint_hash=row[0],
            semantic_fingerprint=row[1] if len(row) > 6 else None,
            strategy_json=row[2] if len(row) > 6 else row[1],
            first_seen=datetime.fromisoformat(row[3]) if isinstance(row[3], str) else row[3] if len(row) > 6 else datetime.fromisoformat(row[2]) if isinstance(row[2], str) else row[2],
            times_tested=row[4] if len(row) > 6 else row[3],
            best_result_hash=row[5] if len(row) > 6 else row[4],
            status=row[6] if len(row) > 6 else row[5],
        )

    def _row_to_outcome(self, row: tuple) -> ResearchOutcome:
        # Reconstruct ResearchOutcome from stored JSON
        # This is a simplified reconstruction for the interface
        from ..contracts.research import ScreeningResult, BacktestResult, OptimizationResult
        return ResearchOutcome(
            job_id=row[0],
            strategy=json.loads(row[2]) if row[2] else None,
            eligibility=Eligibility(row[3]),
            screening=json.loads(row[4]) if row[4] else None,
            backtest=json.loads(row[5]) if row[5] else None,
            validation=json.loads(row[6]) if row[6] else None,
            optimization=json.loads(row[7]) if row[7] else None,
            rank=row[8],
            compute_seconds=row[9],
            completed_at=datetime.fromisoformat(row[10]) if isinstance(row[10], str) else row[10],
        )

    def _row_to_rejection(self, row: tuple) -> RejectionLogEntry:
        return RejectionLogEntry(
            fingerprint_hash=row[1],
            stage=row[2],
            reason_code=row[3],
            reason_detail=row[4],
            timestamp=datetime.fromisoformat(row[5]) if isinstance(row[5], str) else row[5],
        )

    def _row_to_validation(self, row: tuple) -> ValidationEvidence:
        return ValidationEvidence(
            candidate_id=row[0],
            stages=json.loads(row[2]) if row[2] else [],
            passed=bool(row[3]),
            rejection_reasons=json.loads(row[4]) if row[4] else [],
            evidence_hash=row[5],
            completed_at=datetime.fromisoformat(row[6]) if isinstance(row[6], str) else row[6],
        )

    def _row_to_dataset(self, row: tuple) -> ResearchDataset:
        return ResearchDataset.model_validate_json(row[4])

    def _row_to_report(self, row: tuple) -> MorningReport:
        return MorningReport.model_validate_json(row[1])

    # Fingerprint operations
    def add_fingerprint(self, record: FingerprintRecord) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO fingerprints
            (fingerprint_hash, semantic_fingerprint, strategy_json, first_seen, times_tested, best_result_hash, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.fingerprint_hash,
                record.semantic_fingerprint,
                record.strategy_json,
                record.first_seen.isoformat(),
                record.times_tested,
                record.best_result_hash,
                record.status,
            ),
        )
        self._conn.commit()

    def get_fingerprint(self, fingerprint_hash: str) -> FingerprintRecord | None:
        row = self._conn.execute(
            "SELECT fingerprint_hash, semantic_fingerprint, strategy_json, first_seen, times_tested, best_result_hash, status FROM fingerprints WHERE fingerprint_hash = ?",
            (fingerprint_hash,),
        ).fetchone()
        return self._row_to_fingerprint(row) if row else None

    def update_fingerprint(self, fingerprint_hash: str, **updates) -> None:
        if not updates:
            return
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [fingerprint_hash]
        self._conn.execute(
            f"UPDATE fingerprints SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE fingerprint_hash = ?",
            values,
        )

    def fingerprint_exists(self, fingerprint_hash: str) -> bool:
        result = self._conn.execute(
            "SELECT 1 FROM fingerprints WHERE fingerprint_hash = ?", (fingerprint_hash,)
        ).fetchone()
        return result is not None

    def semantic_fingerprint_exists(self, semantic_fingerprint: str) -> bool:
        """Check if a strategy with the same semantic fingerprint exists.

        Semantic fingerprints include dataset/config context, so this provides
        dataset/config-aware deduplication.
        """
        result = self._conn.execute(
            "SELECT 1 FROM fingerprints WHERE semantic_fingerprint = ?", (semantic_fingerprint,)
        ).fetchone()
        return result is not None

    # Outcome operations
    def add_outcome(self, outcome: ResearchOutcome) -> None:
        fp_hash = outcome.strategy_fingerprint
        import json
        self._conn.execute(
            """
            INSERT OR REPLACE INTO outcomes
            (job_id, fingerprint_hash, strategy_json, eligibility, screening_json, backtest_json,
             validation_json, optimization_json, rank, compute_seconds, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                outcome.job_id,
                fp_hash,
                json.dumps({"fingerprint": fp_hash}),  # strategy reference
                outcome.status.value,
                json.dumps(outcome.screening_result) if outcome.screening_result else None,
                json.dumps({
                    "net_profit": str(outcome.backtest_metrics.net_profit) if outcome.backtest_metrics else None,
                    "max_equity_drawdown": str(outcome.backtest_metrics.max_equity_drawdown) if outcome.backtest_metrics else None,
                    "profit_factor": str(outcome.backtest_metrics.profit_factor) if outcome.backtest_metrics and outcome.backtest_metrics.profit_factor else None,
                    "sharpe": str(outcome.backtest_metrics.sharpe) if outcome.backtest_metrics and outcome.backtest_metrics.sharpe else None,
                    "total_trades": outcome.backtest_metrics.total_trades if outcome.backtest_metrics else None,
                }) if outcome.backtest_metrics else None,
                json.dumps({
                    "passed": outcome.validation.passed,
                    "rejection_reason": outcome.validation.rejection_reason,
                }) if outcome.validation else None,
                None,  # optimization_json
                0,  # rank
                outcome.compute_seconds,
                outcome.completed_at.isoformat(),
            ),
        )
        self._conn.commit()

    def get_outcome(self, job_id: str) -> ResearchOutcome | None:
        row = self._conn.execute(
            "SELECT job_id, fingerprint_hash, strategy_json, eligibility, screening_json, backtest_json, validation_json, optimization_json, rank, compute_seconds, completed_at FROM outcomes WHERE job_id = ?",
            (job_id,),
        ).fetchone()
        return self._row_to_outcome(row) if row else None

    def get_outcomes_by_fingerprint(self, fingerprint_hash: str) -> list[ResearchOutcome]:
        rows = self._conn.execute(
            "SELECT job_id, fingerprint_hash, strategy_json, eligibility, screening_json, backtest_json, validation_json, optimization_json, rank, compute_seconds, completed_at FROM outcomes WHERE fingerprint_hash = ? ORDER BY completed_at DESC",
            (fingerprint_hash,),
        ).fetchall()
        return [self._row_to_outcome(r) for r in rows]

    # Rejection operations
    def add_rejection(self, entry: RejectionLogEntry) -> None:
        self._conn.execute(
            """
            INSERT INTO rejections (fingerprint_hash, stage, reason_code, reason_detail, timestamp)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                entry.fingerprint_hash,
                entry.stage,
                entry.reason_code,
                entry.reason_detail,
                entry.timestamp.isoformat(),
            ),
        )
        self._conn.commit()

    def get_rejections(self, fingerprint_hash: str) -> list[RejectionLogEntry]:
        rows = self._conn.execute(
            "SELECT id, fingerprint_hash, stage, reason_code, reason_detail, timestamp FROM rejections WHERE fingerprint_hash = ? ORDER BY timestamp",
            (fingerprint_hash,),
        ).fetchall()
        return [self._row_to_rejection(r) for r in rows]

    def get_rejection_patterns(self, stage: int | None = None) -> dict[str, int]:
        query = "SELECT reason_code, COUNT(*) FROM rejections"
        params = []
        if stage is not None:
            query += " WHERE stage = ?"
            params.append(stage)
        query += " GROUP BY reason_code ORDER BY COUNT(*) DESC"
        rows = self._conn.execute(query, params).fetchall()
        return {row[0]: row[1] for row in rows}

    # Validation operations
    def add_validation(self, evidence: ValidationEvidence) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO validations
            (strategy_fingerprint, dataset_hash, evidence_json, completed_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                evidence.candidate_id,
                hashlib.sha256(json.dumps(evidence.stages, sort_keys=True).encode()).hexdigest()[:64],
                json.dumps([s for s in evidence.stages]),
                evidence.completed_at.isoformat(),
            ),
        )

    def get_validation(self, strategy_fingerprint: str, dataset_hash: str) -> ValidationEvidence | None:
        row = self._conn.execute(
            "SELECT strategy_fingerprint, dataset_hash, evidence_json, completed_at FROM validations WHERE strategy_fingerprint = ? AND dataset_hash = ?",
            (strategy_fingerprint, dataset_hash),
        ).fetchone()
        if row:
            return ValidationEvidence(
                candidate_id=row[0],
                stages=json.loads(row[2]) if row[2] else [],
                passed=False,  # Would need to store this separately
                rejection_reasons=[],
                evidence_hash=hashlib.sha256(row[2].encode()).hexdigest()[:16] if row[2] else "",
                completed_at=datetime.fromisoformat(row[3]) if isinstance(row[3], str) else row[3],
            )
        return None

    # Dataset operations
    def register_dataset(self, dataset: ResearchDataset) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO datasets
            (version, instrument, timeframe, partition, dataset_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                dataset.version,
                dataset.instrument,
                dataset.timeframe,
                dataset.partition,
                dataset.model_dump_json(),
            ),
        )

    def get_dataset(self, version: str, instrument: str, timeframe: str) -> ResearchDataset | None:
        row = self._conn.execute(
            "SELECT version, instrument, timeframe, partition, dataset_json FROM datasets WHERE version = ? AND instrument = ? AND timeframe = ?",
            (version, instrument, timeframe),
        ).fetchone()
        return self._row_to_dataset(row) if row else None

    def list_datasets(self) -> list[ResearchDataset]:
        rows = self._conn.execute(
            "SELECT version, instrument, timeframe, partition, dataset_json FROM datasets ORDER BY registered_at DESC"
        ).fetchall()
        return [self._row_to_dataset(r) for r in rows]

    # Morning report operations
    def add_morning_report(self, report: MorningReport) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO morning_reports (report_id, report_json, generated_at)
            VALUES (?, ?, ?)
            """,
            (report.report_id, report.model_dump_json(), report.generated_at.isoformat()),
        )

    def get_morning_report(self, report_id: str) -> MorningReport | None:
        row = self._conn.execute(
            "SELECT report_id, report_json, generated_at FROM morning_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
        return self._row_to_report(row) if row else None

    def list_morning_reports(self, limit: int = 100) -> list[MorningReport]:
        rows = self._conn.execute(
            "SELECT report_id, report_json, generated_at FROM morning_reports ORDER BY generated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._row_to_report(r) for r in rows]

    # Export to Parquet
    def export_to_parquet(self, output_dir: Path) -> None:
        """Export all tables to Parquet for archival/analysis."""
        output_dir.mkdir(parents=True, exist_ok=True)
        tables = ["fingerprints", "outcomes", "rejections", "validations", "datasets", "morning_reports"]
        for table in tables:
            try:
                self._conn.execute(f"COPY {table} TO '{output_dir / table}.parquet' (FORMAT PARQUET)")
            except Exception:
                pass  # Table might be empty

    def close(self) -> None:
        self._conn.close()


class SQLiteCheckpointStore(CheckpointStore):
    """SQLite-backed checkpoint store with integrity verification."""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), timeout=30)
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS checkpoints (
                hash VARCHAR(64) PRIMARY KEY,
                checkpoint_json TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_checkpoints_created ON checkpoints(created_at DESC)
        """)

    def _serialize_checkpoint(self, checkpoint: PipelineCheckpoint) -> str:
        """Serialize PipelineCheckpoint dataclass to JSON."""
        def default(o):
            if isinstance(o, datetime):
                return o.isoformat()
            if isinstance(o, PipelinePhase):
                return o.value
            if isinstance(o, ResearchComputeProvider):
                return o.value
            raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")

        # Convert dataclass to dict using asdict
        data = asdict(checkpoint)
        return json.dumps(data, default=default, sort_keys=True)

    def _deserialize_checkpoint(self, data: str) -> PipelineCheckpoint:
        """Deserialize JSON to PipelineCheckpoint dataclass."""
        obj = json.loads(data)
        # Convert nested objects
        obj['timestamp'] = datetime.fromisoformat(obj['timestamp'])
        obj['phase'] = PipelinePhase(obj['phase'])
        obj['provider'] = ResearchComputeProvider(obj['provider'])
        # Reconstruct nested dataclasses
        obj['job_queue'] = JobQueueSnapshot(**obj['job_queue'])
        obj['generator_state'] = GeneratorState(**obj['generator_state'])
        return PipelineCheckpoint(**obj)

    def _compute_hash(self, checkpoint: PipelineCheckpoint) -> str:
        data = self._serialize_checkpoint(checkpoint).encode()
        return hashlib.sha256(data).hexdigest()

    def save(self, checkpoint: PipelineCheckpoint) -> str:
        checkpoint_hash = self._compute_hash(checkpoint)
        checkpoint_json = self._serialize_checkpoint(checkpoint)
        metadata = CheckpointMetadata(
            checkpoint_hash=checkpoint_hash,
            timestamp=datetime.now(timezone.utc),
            phase=checkpoint.phase,
            completed_count=checkpoint.completed_count,
            file_path=Path(""),
            size_bytes=len(checkpoint_json.encode()),
        )

        def json_default(o):
            if isinstance(o, datetime):
                return o.isoformat()
            if isinstance(o, (PipelinePhase, ResearchComputeProvider)):
                return o.value
            if isinstance(o, Path):
                return str(o)
            raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")

        metadata_json = json.dumps(asdict(metadata), default=json_default)
        self._conn.execute(
            "INSERT OR REPLACE INTO checkpoints (hash, checkpoint_json, metadata_json, created_at) VALUES (?, ?, ?, ?)",
            (
                checkpoint_hash,
                checkpoint_json,
                metadata_json,
                metadata.timestamp.isoformat(),
            ),
        )
        self._conn.commit()
        return checkpoint_hash

    def load_latest(self) -> PipelineCheckpoint | None:
        row = self._conn.execute(
            "SELECT checkpoint_json FROM checkpoints ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row:
            return self._deserialize_checkpoint(row[0])
        return None

    def load(self, checkpoint_hash: str) -> PipelineCheckpoint | None:
        row = self._conn.execute(
            "SELECT checkpoint_json FROM checkpoints WHERE hash = ?", (checkpoint_hash,)
        ).fetchone()
        if row:
            return self._deserialize_checkpoint(row[0])
        return None

    def verify_integrity(self, checkpoint: PipelineCheckpoint) -> bool:
        expected_hash = self._compute_hash(checkpoint)
        stored = self.load(expected_hash)
        if stored is None:
            return False
        return self._serialize_checkpoint(stored) == self._serialize_checkpoint(checkpoint)

    def list_checkpoints(self, limit: int = 100) -> list[CheckpointMetadata]:
        rows = self._conn.execute(
            "SELECT hash, created_at, "
            "json_extract(metadata_json, '$.timestamp'), "
            "json_extract(metadata_json, '$.phase'), "
            "json_extract(metadata_json, '$.completed_count'), "
            "json_extract(metadata_json, '$.jobs_total'), "
            "json_extract(metadata_json, '$.compute_seconds'), "
            "json_extract(metadata_json, '$.data_hash') "
            "FROM checkpoints ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            CheckpointMetadata(
                checkpoint_hash=r[0],
                timestamp=datetime.fromisoformat(r[2]) if isinstance(r[2], str) else r[2],
                phase=r[3],
                completed_count=r[4],
                file_path=Path(""),
                size_bytes=r[6],
            )
            for r in rows
        ]

    def prune_old(self, keep_latest: int = 50) -> int:
        cursor = self._conn.execute(
            "DELETE FROM checkpoints WHERE hash NOT IN (SELECT hash FROM checkpoints ORDER BY created_at DESC LIMIT ?)",
            (keep_latest,),
        )
        self._conn.commit()
        return cursor.rowcount

    def close(self) -> None:
        self._conn.close()


class SQLiteJobQueue(JobQueue):
    """SQLite-backed job queue with priorities and persistence."""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), timeout=30)
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS job_queue (
                job_id VARCHAR(64) PRIMARY KEY,
                job_json TEXT NOT NULL,
                priority INTEGER NOT NULL DEFAULT 0,
                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                error TEXT
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_queue_status_priority ON job_queue(status, priority DESC, created_at)
        """)

    def _row_to_job(self, row: tuple) -> ResearchJob:
        return ResearchJob.model_validate_json(row[1])

    def enqueue(self, job: ResearchJob) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO job_queue (job_id, job_json, priority, status, created_at, updated_at)
            VALUES (?, ?, ?, 'pending', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (job.job_id, job.model_dump_json(), job.priority),
        )
        self._conn.commit()

    def dequeue(self, count: int) -> list[ResearchJob]:
        rows = self._conn.execute(
            """
            SELECT job_id, job_json FROM job_queue
            WHERE status = 'pending'
            ORDER BY priority DESC, created_at
            LIMIT ?
            """,
            (count,),
        ).fetchall()
        job_ids = [r[0] for r in rows]
        if job_ids:
            placeholders = ",".join("?" * len(job_ids))
            self._conn.execute(
                f"UPDATE job_queue SET status = 'running', updated_at = CURRENT_TIMESTAMP WHERE job_id IN ({placeholders})",
                job_ids,
            )
            self._conn.commit()
        return [self._row_to_job(r) for r in rows]

    def mark_completed(self, job_id: str) -> None:
        self._conn.execute(
            "UPDATE job_queue SET status = 'completed', updated_at = CURRENT_TIMESTAMP WHERE job_id = ?",
            (job_id,),
        )
        self._conn.commit()

    def mark_failed(self, job_id: str, error: str) -> None:
        self._conn.execute(
            "UPDATE job_queue SET status = 'failed', error = ?, updated_at = CURRENT_TIMESTAMP WHERE job_id = ?",
            (error, job_id),
        )
        self._conn.commit()

    def get_pending(self) -> list[ResearchJob]:
        rows = self._conn.execute(
            "SELECT job_id, job_json FROM job_queue WHERE status = 'pending' ORDER BY priority DESC, created_at"
        ).fetchall()
        return [self._row_to_job(r) for r in rows]

    def get_completed(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT job_id FROM job_queue WHERE status = 'completed' ORDER BY updated_at DESC"
        ).fetchall()
        return [r[0] for r in rows]

    def get_failed(self) -> list[tuple[str, str]]:
        rows = self._conn.execute(
            "SELECT job_id, error FROM job_queue WHERE status = 'failed' ORDER BY updated_at DESC"
        ).fetchall()
        return [(r[0], r[1] or "") for r in rows]

    def size(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM job_queue WHERE status IN ('pending', 'running')"
        ).fetchone()
        return row[0] if row else 0

    def clear(self) -> None:
        self._conn.execute("DELETE FROM job_queue")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


__all__ = [
    "DuckDBResearchMemory",
    "SQLiteCheckpointStore",
    "SQLiteJobQueue",
]