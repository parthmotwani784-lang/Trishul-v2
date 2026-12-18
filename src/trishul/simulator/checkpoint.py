"""Checkpoint Management for Simulator Pause/Resume/Recovery.

Handles durable checkpoint serialization, validation, and recovery.
Integrates with Night Backtester checkpoint patterns.
"""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trishul.simulator.contracts import SimulatorCheckpoint, checkpoint_digest
from trishul.simulator.orchestrator import SimulationResult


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
        temp_path.rename(final_path)

        # Cleanup old checkpoints
        self._cleanup()

        return final_path

    def load_checkpoint(self, path: Path) -> SimulatorCheckpoint:
        """Load and validate checkpoint."""
        data = path.read_bytes()

        if path.suffix == ".gz":
            data = gzip.decompress(data)

        record = json.loads(data)

        # Verify digest
        checkpoint = SimulatorCheckpoint.model_validate(record)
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
            for old in checkpoints[self.max_checkpoints:]:
                try:
                    old.unlink()
                except Exception:
                    pass


def create_checkpoint_from_result(
    result: SimulationResult,
    orchestrator_state: dict[str, Any] | None = None,
) -> SimulatorCheckpoint:
    """Create a checkpoint from a simulation result."""
    # This would extract state from the orchestrator
    # Simplified for now
    return result.checkpoints[-1] if result.checkpoints else None


def validate_checkpoint_consistency(
    checkpoint: SimulatorCheckpoint,
    config_digest: str,
) -> tuple[bool, list[str]]:
    """Validate checkpoint consistency with configuration."""
    errors = []

    if checkpoint.config_digest != config_digest:
        errors.append(f"Config digest mismatch: {checkpoint.config_digest} != {config_digest}")

    if checkpoint.event_sequence < 0:
        errors.append("Invalid event sequence")

    if checkpoint.virtual_time < checkpoint.created_at:
        errors.append("Virtual time precedes checkpoint creation")

    return len(errors) == 0, errors


def serialize_simulator_state(
    orchestrator: Any,  # SimulatorOrchestrator
) -> dict[str, Any]:
    """Serialize complete simulator state for checkpointing."""
    # This would extract all component states
    # Simplified interface
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "version": 1,
    }


def deserialize_simulator_state(
    state: dict[str, Any],
    config: Any,  # SimulatorConfig
) -> Any:  # SimulatorOrchestrator
    """Deserialize and restore simulator state."""
    # Would create new orchestrator and restore all components
    raise NotImplementedError("Full state restoration requires component integration")