from datetime import UTC, datetime, timedelta

import pytest

from trishul.simulator.checkpoint import CheckpointManager
from trishul.simulator.contracts import SimulatorCheckpoint, checkpoint_digest


def test_retention_preserves_latest_checkpoint(tmp_path):
    manager = CheckpointManager(tmp_path, max_checkpoints=2)
    at = datetime(2026, 1, 1, tzinfo=UTC)
    saved = []
    for sequence in range(3):
        checkpoint = SimulatorCheckpoint(
            checkpoint_id="0" * 64,
            simulator_id="retention",
            created_at=at + timedelta(seconds=sequence),
            virtual_time=at + timedelta(seconds=sequence),
            event_sequence=sequence,
            accounts=(),
            replay_positions={},
            config_digest="a" * 64,
        )
        checkpoint = checkpoint.model_copy(update={"checkpoint_id": checkpoint_digest(checkpoint)})
        path = manager.save_checkpoint(checkpoint)
        # Make ordering independent of filesystem timestamp resolution.
        import os

        os.utime(path, (at.timestamp() + sequence, at.timestamp() + sequence))
        saved.append(path)
    assert not saved[0].exists()
    assert saved[1].exists() and saved[2].exists()
    assert manager.load_latest().event_sequence == 2


def test_retention_requires_positive_capacity(tmp_path):
    with pytest.raises(ValueError, match="At least one"):
        CheckpointManager(tmp_path, max_checkpoints=0)
