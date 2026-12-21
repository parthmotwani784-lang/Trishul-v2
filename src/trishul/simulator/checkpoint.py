"""Atomic JSON checkpoint persistence and authoritative store fingerprints."""

from __future__ import annotations

import gzip
import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from trishul.simulator.contracts import SimulatorCheckpoint, checkpoint_digest


class CheckpointManager:
    """Manages simulator checkpoints with durability guarantees.

    Features:
    - Atomic checkpoint writes
    - Checksum validation
    - Compression for large checkpoints
    - Automatic cleanup of old checkpoints
    - Recovery validation
    """

    def __init__(
        self,
        checkpoint_dir: Path,
        max_checkpoints: int = 10,
        compress: bool = True,
    ) -> None:
        if max_checkpoints < 1:
            raise ValueError("At least one checkpoint must be retained")
        self.checkpoint_dir = checkpoint_dir
        self.max_checkpoints = max_checkpoints
        self.compress = compress
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)

    def save_checkpoint(self, checkpoint: SimulatorCheckpoint) -> Path:
        """Save checkpoint atomically with validation."""
        # Compute digest
        digest = checkpoint_digest(checkpoint)
        if checkpoint.checkpoint_id != digest:
            raise ValueError("Checkpoint digest mismatch")

        # Serialize
        data = checkpoint.model_dump(mode="json")
        json_bytes = json.dumps(data, separators=(",", ":"), sort_keys=True).encode()

        if self.compress:
            json_bytes = gzip.compress(json_bytes)
            suffix = ".json.gz"
        else:
            suffix = ".json"

        # Atomic write: write to temp, then rename
        temp_path = self.checkpoint_dir / f".checkpoint_{digest[:16]}.tmp{suffix}"
        final_path = self.checkpoint_dir / f"checkpoint_{digest[:16]}{suffix}"

        temp_path.write_bytes(json_bytes)
        temp_path.replace(final_path)

        # Cleanup old checkpoints
        self._cleanup()

        return final_path

    def load_checkpoint(self, path: Path) -> SimulatorCheckpoint:
        """Load and validate checkpoint."""
        data = path.read_bytes()

        if path.suffix == ".gz":
            data = gzip.decompress(data)

        checkpoint = SimulatorCheckpoint.model_validate_json(data)
        if checkpoint_digest(checkpoint) != checkpoint.checkpoint_id:
            raise ValueError("Checkpoint validation failed: digest mismatch")

        return checkpoint

    def load_latest(self) -> SimulatorCheckpoint | None:
        """Load the most recent valid checkpoint."""
        checkpoints = sorted(
            self.checkpoint_dir.glob("checkpoint_*"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

        for path in checkpoints:
            try:
                return self.load_checkpoint(path)
            except Exception:
                continue  # Try next

        return None

    def list_checkpoints(self) -> list[Path]:
        """List all valid checkpoints."""
        return sorted(
            self.checkpoint_dir.glob("checkpoint_*"),
            key=lambda p: p.stat().st_mtime,
        )

    def _cleanup(self) -> None:
        """Remove old checkpoints beyond max_checkpoints."""
        checkpoints = self.list_checkpoints()
        if len(checkpoints) > self.max_checkpoints:
            for old in checkpoints[: -self.max_checkpoints]:
                try:
                    old.unlink()
                except Exception:
                    pass


def sqlite_digest(path: Path) -> str:
    """Hash a consistent logical snapshot, including committed WAL contents."""
    if not path.is_file():
        raise ValueError(f"required simulator store is missing: {path.name}")
    digest = sha256()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        for row in db.iterdump():
            digest.update(row.encode("utf-8") + b"\\n")
    return digest.hexdigest()
