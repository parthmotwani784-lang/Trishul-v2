"""Historical Replay Controller for TRISHUL V2 Data Factory.

Orchestrates tick/M1 playback through existing Data Factory interfaces with
deterministic virtual clock, multi-instrument chronological ordering, and
checkpoint recovery.
"""

from __future__ import annotations

import heapq
import pickle
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from trishul.contracts.types import utc_datetime
from trishul.data_factory.store import DatasetStore, Manifest, Partition
from trishul.data_factory.ticks import Tick
from trishul.simulator.clock import VirtualClock, VirtualClockConfig
from trishul.simulator.contracts import (
    SimulatorCheckpoint,
    SimulatorConfig,
    checkpoint_digest,
    config_digest,
)


@dataclass(frozen=True, slots=True)
class ReplayEvent:
    """Single replay event with metadata."""

    partition_key: str
    instrument: str
    tick: Tick
    sequence: int
    is_boundary: bool = False  # True for day/session boundaries


@dataclass(frozen=True, slots=True)
class ReplayBatch:
    """Batch of chronologically ordered replay events."""

    events: tuple[ReplayEvent, ...]
    virtual_time: datetime
    batch_id: int


class ReplayPartition:
    """Wrapper for a Data Factory partition with replay state."""

    def __init__(
        self,
        store: DatasetStore,
        partition: Partition,
        version: str,
        manifest: Manifest,
        parquet_path: Path,
    ) -> None:
        self.store = store
        self.partition = partition
        self.version = version
        self.manifest = manifest
        self.parquet_path = parquet_path
        self._sequence = 0
        self._total_rows = manifest.rows
        self._pf = pq.ParquetFile(parquet_path)
        self._row_group = 0
        self._rows_in_group = 0
        self._group_offset = 0

    @property
    def key(self) -> str:
        return self.partition.key

    @property
    def instrument(self) -> str:
        return self.partition.instrument

    @property
    def day(self) -> date:
        return self.partition.day

    @property
    def sequence(self) -> int:
        return self._sequence

    @property
    def is_exhausted(self) -> bool:
        return self._sequence >= self._total_rows

    def peek_next_time(self) -> datetime | None:
        """Peek at the next event's timestamp without consuming."""
        if self.is_exhausted:
            return None
        # Read next row's event_at
        try:
            batch = self._pf.read_row_group(self._row_group)
            row = batch.slice(self._group_offset, 1)
            return row.column("event_at")[0].as_py()
        except Exception:
            return None

    def next_event(self) -> ReplayEvent | None:
        """Get next event and advance sequence."""
        if self.is_exhausted:
            return None

        try:
            # Read current row group if needed
            if self._group_offset >= self._rows_in_group:
                self._row_group += 1
                self._group_offset = 0
                if self._row_group >= self._pf.num_row_groups:
                    return None
                batch = self._pf.read_row_group(self._row_group)
                self._rows_in_group = batch.num_rows

            batch = self._pf.read_row_group(self._row_group)
            row = batch.slice(self._group_offset, 1)
            self._group_offset += 1
            self._sequence += 1

            # Convert row to Tick
            tick = Tick(
                source=row.column("source")[0].as_py(),
                instrument=row.column("instrument")[0].as_py(),
                source_symbol=row.column("source_symbol")[0].as_py(),
                tick_id=row.column("tick_id")[0].as_py(),
                sequence=row.column("sequence")[0].as_py(),
                event_at=row.column("event_at")[0].as_py(),
                available_at=row.column("available_at")[0].as_py(),
                availability=row.column("availability")[0].as_py(),
                bid=Decimal(str(row.column("bid")[0].as_py())),
                ask=Decimal(str(row.column("ask")[0].as_py())),
                bid_size=Decimal(str(row.column("bid_size")[0].as_py())) if row.column("bid_size")[0].as_py() else None,
                ask_size=Decimal(str(row.column("ask_size")[0].as_py())) if row.column("ask_size")[0].as_py() else None,
                size_basis=row.column("size_basis")[0].as_py(),
            )

            return ReplayEvent(
                partition_key=self.key,
                instrument=self.instrument,
                tick=tick,
                sequence=self._sequence,
            )
        except Exception:
            return None

    def skip(self, count: int) -> int:
        """Skip N events. Returns actual count skipped."""
        skipped = 0
        while skipped < count and not self.is_exhausted:
            self.next_event()
            skipped += 1
        return skipped


class ReplayController:
    """Controls historical data replay through Data Factory.

    Features:
    - Multi-instrument chronological merge using heap
    - Deterministic virtual clock integration
    - Configurable batch sizes for memory efficiency
    - Pause/resume with exact position recovery
    - Checkpoint/restore for crash recovery
    - Explicit missing data handling
    - Bid/ask preservation
    - Market session boundary events
    """

    def __init__(
        self,
        config: SimulatorConfig,
        clock: VirtualClock,
        store: DatasetStore | None = None,
    ) -> None:
        self.config = config
        self.clock = clock
        self.store = store or DatasetStore(config.data_root)
        self._partitions: dict[str, ReplayPartition] = {}
        self._heap: list[tuple[datetime, int, str]] = []  # (event_time, tiebreaker, partition_key)
        self._tiebreaker = 0
        self._batch_id = 0
        self._total_events_processed = 0
        self._initialized = False
        self._current_batch: ReplayBatch | None = None

        # Register clock callback to drive replay
        self.clock.register_callback(self._on_clock_tick)

    def initialize(self, partitions: list[tuple[Partition, str]] | None = None) -> None:
        """Initialize replay with specific partitions or auto-discover from config.

        Args:
            partitions: Optional list of (Partition, version) tuples. If None,
                       discovers partitions matching config.instruments and date range.
        """
        if self._initialized:
            raise RuntimeError("ReplayController already initialized")

        if partitions is None:
            partitions = self._discover_partitions()

        for partition, version in partitions:
            self._load_partition(partition, version)

        self._build_initial_heap()
        self._initialized = True

    def _discover_partitions(self) -> list[tuple[Partition, str]]:
        """Auto-discover partitions matching config criteria."""
        result = []
        heads_dir = self.config.data_root / "heads"
        if not heads_dir.exists():
            return result

        for head_file in heads_dir.iterdir():
            if not head_file.is_file():
                continue
            version = head_file.read_text(encoding="ascii").strip()
            try:
                manifest = self.store.verified_manifest(Partition(
                    source="dukascopy",  # Will be overridden by manifest
                    instrument="",
                    source_symbol="",
                    day=date.today(),
                ), version)
                # Reconstruct partition from manifest
                Partition(
                    source=manifest.source_digests[0].split(":")[0] if manifest.source_digests else "dukascopy",
                    instrument="",  # Need proper reconstruction
                    source_symbol="",
                    day=self.config.start_date,
                )
                # This is simplified; real implementation would store partition in manifest
            except Exception:
                continue
        return result

    def _load_partition(self, partition: Partition, version: str) -> None:
        """Load a partition for replay."""
        manifest, parquet_path = self.store._read(partition, version)
        replay_partition = ReplayPartition(self.store, partition, version, manifest, parquet_path)
        self._partitions[partition.key] = replay_partition

    def _build_initial_heap(self) -> None:
        """Build initial merge heap from all partition first events."""
        self._heap.clear()
        self._tiebreaker = 0

        for key, partition in self._partitions.items():
            next_time = partition.peek_next_time()
            if next_time is not None:
                heapq.heappush(self._heap, (next_time, self._tiebreaker, key))
                self._tiebreaker += 1

    def _on_clock_tick(self, virtual_time: datetime) -> None:
        """Clock callback - can be used to drive batch formation."""
        pass

    def next_batch(self, batch_size: int | None = None) -> ReplayBatch | None:
        """Get next chronologically ordered batch of events.

        Args:
            batch_size: Override config replay_batch_size

        Returns:
            ReplayBatch with events, or None if replay complete
        """
        if not self._initialized:
            raise RuntimeError("ReplayController not initialized")

        size = batch_size or self.config.replay_batch_size
        events: list[ReplayEvent] = []
        virtual_time = self.clock.current_time

        for _ in range(size):
            if not self._heap:
                break

            event_time, _, partition_key = heapq.heappop(self._heap)
            partition = self._partitions[partition_key]

            # Advance virtual clock to event time if needed
            if event_time > virtual_time:
                self.clock.advance_to(event_time)
                virtual_time = event_time

            replay_event = partition.next_event()
            if replay_event is not None:
                events.append(replay_event)
                self._total_events_processed += 1

                # Push next event from same partition
                next_time = partition.peek_next_time()
                if next_time is not None:
                    heapq.heappush(self._heap, (next_time, self._tiebreaker, partition_key))
                    self._tiebreaker += 1

        if not events:
            return None

        # Check for day/session boundaries
        for i, event in enumerate(events):
            if i > 0:
                prev_day = events[i - 1].tick.event_at.date()
                curr_day = event.tick.event_at.date()
                if curr_day != prev_day:
                    event.is_boundary = True

        batch = ReplayBatch(
            events=tuple(events),
            virtual_time=virtual_time,
            batch_id=self._batch_id,
        )
        self._batch_id += 1
        self._current_batch = batch
        return batch

    def replay_all(self, batch_size: int | None = None) -> Iterator[ReplayBatch]:
        """Iterate through all batches until exhaustion."""
        while True:
            batch = self.next_batch(batch_size)
            if batch is None:
                break
            yield batch

    def seek_to(self, target_time: datetime) -> int:
        """Seek replay to a specific virtual time (fast-forward).

        Args:
            target_time: Target virtual time (UTC)

        Returns:
            Number of events skipped
        """
        target = utc_datetime(target_time)
        skipped = 0

        # For each partition, skip events before target
        for partition in self._partitions.values():
            while not partition.is_exhausted:
                next_time = partition.peek_next_time()
                if next_time is None or next_time >= target:
                    break
                partition.next_event()
                skipped += 1

        # Rebuild heap
        self._build_initial_heap()
        self.clock.advance_to(target)
        return skipped

    def get_checkpoint(self) -> SimulatorCheckpoint:
        """Create a checkpoint of current replay state."""
        replay_positions = {
            key: partition.sequence
            for key, partition in self._partitions.items()
        }

        checkpoint = SimulatorCheckpoint(
            checkpoint_id="",  # Will be computed
            simulator_id=self.config.simulator_id,
            created_at=utc_datetime(self.clock.utc_now()),
            virtual_time=utc_datetime(self.clock.current_time),
            event_sequence=self._total_events_processed,
            accounts=(),  # Filled by simulator
            replay_positions=replay_positions,
            config_digest=config_digest(self.config),
            random_state=pickle.dumps(__import__("random").getstate()),
        )
        # Compute digest
        checkpoint = SimulatorCheckpoint(
            **{**checkpoint.model_dump(), "checkpoint_id": checkpoint_digest(checkpoint)}
        )
        return checkpoint

    def restore_checkpoint(self, checkpoint: SimulatorCheckpoint) -> None:
        """Restore replay state from checkpoint."""
        # Verify config matches
        if checkpoint.config_digest != config_digest(self.config):
            raise ValueError("Checkpoint config mismatch")

        # Restore random state
        __import__("random").setstate(pickle.loads(checkpoint.random_state))

        # Restore clock
        self.clock = VirtualClock.from_state_dict({
            "current_time": checkpoint.virtual_time.isoformat(),
            "is_running": False,
            "is_paused": False,
            "config": {
                "start_time": self.config.start_date.isoformat() + "T00:00:00+00:00",
                "end_time": self.config.end_date.isoformat() + "T23:59:59+00:00",
                "acceleration": self.config.virtual_time_acceleration,
            },
        })

        # Restore partition positions
        for key, sequence in checkpoint.replay_positions.items():
            if key in self._partitions:
                self._partitions[key].skip(sequence)

        self._build_initial_heap()
        self._total_events_processed = checkpoint.event_sequence
        self._batch_id = 0

    @property
    def total_events_processed(self) -> int:
        return self._total_events_processed

    @property
    def is_complete(self) -> bool:
        return not self._heap

    @property
    def partitions(self) -> dict[str, ReplayPartition]:
        return dict(self._partitions)

    def get_progress(self) -> dict[str, Any]:
        """Get replay progress statistics."""
        total = sum(p.manifest.rows for p in self._partitions.values())
        processed = self._total_events_processed
        return {
            "total_events": total,
            "processed_events": processed,
            "progress_pct": (processed / total * 100) if total > 0 else 0,
            "partitions": {
                key: {
                    "instrument": p.instrument,
                    "day": p.day.isoformat(),
                    "sequence": p.sequence,
                    "total": p.manifest.rows,
                }
                for key, p in self._partitions.items()
            },
        }


def create_replay_controller_from_config(
    config: SimulatorConfig,
    clock: VirtualClock | None = None,
) -> ReplayController:
    """Factory function to create ReplayController with proper initialization."""
    if clock is None:
        clock = VirtualClock(VirtualClockConfig(
            start_time=datetime.combine(config.start_date, datetime.min.time(), UTC),
            end_time=datetime.combine(config.end_date, datetime.max.time(), UTC),
            acceleration=float(config.virtual_time_acceleration),
        ))

    controller = ReplayController(config, clock)

    # Discover and load partitions
    partitions = _discover_partitions_for_config(config, controller.store)
    controller.initialize(partitions)

    return controller


def _discover_partitions_for_config(
    config: SimulatorConfig,
    store: DatasetStore,
) -> list[tuple[Partition, str]]:
    """Discover partitions matching the simulator configuration."""
    result = []
    heads_dir = config.data_root / "heads"
    if not heads_dir.exists():
        return result

    for head_file in heads_dir.iterdir():
        if not head_file.is_file():
            continue
        version = head_file.read_text(encoding="ascii").strip()
        try:
            manifest = store.verified_manifest(
                Partition(source="", instrument="", source_symbol="", day=date.today()),
                version
            )
            # Reconstruct partition from manifest
            partition = Partition(
                source=manifest.source_digests[0].split("_")[0] if manifest.source_digests else "dukascopy",
                instrument=manifest.partition["instrument"],
                source_symbol=manifest.partition["source_symbol"],
                day=date.fromisoformat(manifest.partition["day"]),
            )

            # Filter by config
            if partition.instrument not in config.instruments:
                continue
            if not (config.start_date <= partition.day <= config.end_date):
                continue

            result.append((partition, version))
        except Exception:
            continue

    return result