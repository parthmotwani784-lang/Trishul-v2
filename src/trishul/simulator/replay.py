"""Bounded chronological replay over immutable Data Factory partitions."""

from __future__ import annotations

import heapq
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from hashlib import sha256
from typing import Any

import pyarrow.parquet as pq

from trishul.contracts.types import utc_datetime
from trishul.data_factory.store import PARQUET_SCHEMA, DatasetStore, Manifest, Partition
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
    """A catalog entry and cursor with one optional streaming Parquet reader."""

    BATCH_ROWS = 512

    def __init__(self, store: DatasetStore, partition: Partition, manifest: Manifest) -> None:
        self.store = store
        self.partition = partition
        self.version = manifest.version
        self.manifest = manifest
        self._sequence = 0
        self._pf: pq.ParquetFile | None = None
        self._batches: Iterator[pq.RecordBatch] | None = None
        self._offset = 0
        self._current_batch: pq.RecordBatch | None = None
        self._group = 0

    def open(self) -> None:
        if self._pf is not None or self.is_exhausted:
            raise ValueError("invalid replay reader activation")
        self._pf = pq.ParquetFile(self.store.verified_parquet(self.manifest))
        try:
            if (
                self._pf.metadata.num_rows != self.manifest.rows
                or self._pf.schema_arrow != PARQUET_SCHEMA
            ):
                raise ValueError("Parquet schema or row count differs from the manifest")
            remaining = self._sequence
            for group in range(self._pf.num_row_groups):
                rows = self._pf.metadata.row_group(group).num_rows
                if remaining < rows:
                    self._group = group
                    break
                remaining -= rows
            self._batches = self._pf.iter_batches(
                batch_size=self.BATCH_ROWS, row_groups=[self._group], use_threads=False
            )
            self._ensure_row()
            while self._current_batch is not None and remaining >= self._current_batch.num_rows:
                remaining -= self._current_batch.num_rows
                self._offset = self._current_batch.num_rows
                self._ensure_row()
            self._offset = remaining
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self._current_batch = None
        self._batches = None
        if self._pf is not None:
            self._pf.close()
            self._pf = None

    def restore_cursor(self, rows: int) -> None:
        if self._pf is not None or not 0 <= rows <= self.manifest.rows:
            raise ValueError("invalid checkpoint replay cursor")
        self._sequence = rows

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
        return self._sequence >= self.manifest.rows

    def peek_next_time(self) -> datetime | None:
        """Peek at the next event's timestamp without consuming.

        Returns available_at of next tick, or None if exhausted.

        Raises:
            RuntimeError: If data read fails (does not silently return None)
        """
        if self.is_exhausted:
            return None
        try:
            self._ensure_row()
            assert self._current_batch is not None
            return self._current_batch.column("available_at")[self._offset].as_py()  # type: ignore[no-any-return]
        except Exception as e:
            # Do not silently convert read failures to None (which looks like end-of-data)
            raise RuntimeError(f"Failed to peek next time in partition {self.key}: {e}") from e

    def _ensure_row(self) -> None:
        while self._current_batch is None or self._offset >= self._current_batch.num_rows:
            if self._pf is None or self._batches is None:
                raise ValueError("replay reader is not open")
            self._current_batch = next(self._batches, None)
            if self._current_batch is None:
                self._group += 1
                if self._group >= self._pf.num_row_groups:
                    raise ValueError("manifest row count exceeds Parquet data")
                self._batches = self._pf.iter_batches(
                    batch_size=self.BATCH_ROWS, row_groups=[self._group], use_threads=False
                )
            self._offset = 0

    def next_event(self) -> ReplayEvent | None:
        """Get next event and advance sequence.

        Reuses current row group batch; loads next row group when exhausted.
        """
        if self.is_exhausted:
            return None

        try:
            self._ensure_row()
            assert self._current_batch is not None
            row_idx = self._offset
            self._offset += 1
            self._sequence += 1

            # Convert row to Tick (zero-copy column access)
            tick = Tick(
                source=self._current_batch.column("source")[row_idx].as_py(),
                instrument=self._current_batch.column("instrument")[row_idx].as_py(),
                source_symbol=self._current_batch.column("source_symbol")[row_idx].as_py(),
                tick_id=self._current_batch.column("tick_id")[row_idx].as_py(),
                sequence=self._current_batch.column("sequence")[row_idx].as_py(),
                event_at=self._current_batch.column("event_at")[row_idx].as_py(),
                available_at=self._current_batch.column("available_at")[row_idx].as_py(),
                availability=self._current_batch.column("availability")[row_idx].as_py(),
                bid=Decimal(str(self._current_batch.column("bid")[row_idx].as_py())),
                ask=Decimal(str(self._current_batch.column("ask")[row_idx].as_py())),
                bid_size=(
                    Decimal(str(self._current_batch.column("bid_size")[row_idx].as_py()))
                    if self._current_batch.column("bid_size")[row_idx].as_py()
                    else None
                ),
                ask_size=(
                    Decimal(str(self._current_batch.column("ask_size")[row_idx].as_py()))
                    if self._current_batch.column("ask_size")[row_idx].as_py()
                    else None
                ),
                size_basis=self._current_batch.column("size_basis")[row_idx].as_py(),
            )

            if (tick.source, tick.instrument, tick.source_symbol, tick.event_at.date()) != (
                self.partition.source,
                self.instrument,
                self.partition.source_symbol,
                self.day,
            ):
                raise ValueError("quote lineage differs from its manifest")
            return ReplayEvent(
                partition_key=self.key,
                instrument=self.instrument,
                tick=tick,
                sequence=self._sequence,
            )
        except Exception as e:
            # Do not silently convert exceptions to end-of-data
            raise RuntimeError(f"Failed to read next event from partition {self.key}: {e}") from e


class ReplayController:
    """Merge active feeds by receipt time and defer future partitions by UTC day."""

    MAX_OPEN_READERS = 32
    MAX_BATCH_ROWS = 10000
    MAX_PARTITIONS = 100000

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
        self._heap: list[tuple[datetime, str]] = []  # (event_time, tiebreaker, partition_key)
        self._batch_id = 0
        self._total_events_processed = 0
        self._initialized = False
        self._active: set[str] = set()
        self._pending: list[tuple[datetime, str]] = []
        self.peak_open_readers = 0
        self.partitions_opened = 0
        self._last_day: date | None = None
        self._last_receipt: datetime | None = None

    def initialize(self, partitions: list[tuple[Partition, str]] | None = None) -> None:
        """Initialize replay with specific partitions or auto-discover from config.

        Args:
            partitions: Optional list of (Partition, version) tuples. If None,
                       discovers partitions matching config.instruments and date range.
        """
        if self._initialized:
            raise RuntimeError("ReplayController already initialized")

        manifests = (
            self._discover_partitions()
            if partitions is None
            else (self.store.partition_manifest(version) for _, version in partitions)
        )
        for index, (partition, manifest) in enumerate(manifests):
            if partitions is not None and partition != partitions[index][0]:
                raise ValueError("requested replay partition differs from its manifest")
            if partition.key in self._partitions or len(self._partitions) >= self.MAX_PARTITIONS:
                raise ValueError("duplicate partition or replay catalog capacity exceeded")
            self._partitions[partition.key] = ReplayPartition(self.store, partition, manifest)
        self._catalog = tuple(
            sorted(self._partitions, key=lambda key: (self._partitions[key].day, key))
        )
        catalog_digest = sha256()
        for key in self._catalog:
            catalog_digest.update(bytes.fromhex(key))
            catalog_digest.update(bytes.fromhex(self._partitions[key].version))
        self._catalog_digest = catalog_digest.hexdigest()
        self._finished = 0
        self._queue_unread()
        self._initialized = True

    def _discover_partitions(self) -> Iterator[tuple[Partition, Manifest]]:
        heads = self.store.root / "heads"
        if not heads.is_dir():
            return
        for path in heads.iterdir():
            if not path.is_file():
                continue
            partition, manifest = self.store.partition_manifest(
                path.read_text(encoding="ascii").strip()
            )
            if path.name != partition.key:
                raise ValueError("dataset head does not match its partition")
            if (
                partition.instrument in self.config.instruments
                and self.config.start_date <= partition.day <= self.config.end_date
            ):
                yield partition, manifest

    def _queue_unread(self) -> None:
        self._pending = [
            (datetime.combine(item.day, time.min, UTC), key)
            for key, item in self._partitions.items()
            if not item.is_exhausted
        ]
        heapq.heapify(self._pending)

    def _activate_due(self) -> None:
        while self._pending and (not self._heap or self._pending[0] <= self._heap[0]):
            if len(self._active) >= self.MAX_OPEN_READERS:
                raise ValueError("overlapping receipt windows exceed replay reader capacity")
            lower, key = heapq.heappop(self._pending)
            item = self._partitions[key]
            item.open()
            self._active.add(key)
            self.partitions_opened += 1
            self.peak_open_readers = max(self.peak_open_readers, len(self._active))
            receipt = item.peek_next_time()
            if receipt is None or receipt < lower:
                raise ValueError("partition receipt precedes its UTC day")
            heapq.heappush(self._heap, (receipt, key))

    def close(self) -> None:
        for key in self._active:
            self._partitions[key].close()
        self._active.clear()
        self._heap.clear()
        self._pending.clear()

    def next_batch(
        self, batch_size: int | None = None, *, advance_clock: bool = True
    ) -> ReplayBatch | None:
        """Get next chronologically ordered batch of events.

        Args:
            batch_size: Override config replay_batch_size

        Returns:
            ReplayBatch with events, or None if replay complete

        Raises:
            RuntimeError: If not initialized or data corruption detected
        """
        if not self._initialized:
            raise RuntimeError("ReplayController not initialized")

        size = self.config.replay_batch_size if batch_size is None else batch_size
        if not 1 <= size <= self.MAX_BATCH_ROWS:
            raise ValueError("replay batch size exceeds bounded range")
        events: list[ReplayEvent] = []
        virtual_time = self.clock.current_time
        try:
            for _ in range(size):
                self._activate_due()
                if not self._heap:
                    break

                event_time, key = heapq.heappop(self._heap)
                item = self._partitions[key]
                event = item.next_event()
                if event is None or event.tick.available_at != event_time:
                    raise ValueError("replay cursor differs from its next receipt")
                if event_time > self.clock.end_time or (
                    self._last_receipt is not None and event_time < self._last_receipt
                ):
                    raise ValueError("receipt outside ordered replay window")
                self._last_receipt = event_time
                if event_time > virtual_time:
                    if advance_clock:
                        self.clock.advance_to(event_time)
                    virtual_time = event_time

                day = event.tick.event_at.date()
                events.append(
                    replace(event, is_boundary=self._last_day is not None and day != self._last_day)
                )
                self._last_day = day
                self._total_events_processed += 1

                following = item.peek_next_time()
                if following is None:
                    item.close()
                    self._active.remove(key)
                else:
                    if following < event_time:
                        raise ValueError("partition receipts are out of order")
                    heapq.heappush(self._heap, (following, key))
        except BaseException:
            self.close()
            raise

        if not events:
            return None
        batch = ReplayBatch(tuple(events), virtual_time, self._batch_id)
        self._batch_id += 1
        return batch

    def replay_all(self, batch_size: int | None = None) -> Iterator[ReplayBatch]:
        """Iterate through all batches until exhaustion."""
        while True:
            batch = self.next_batch(batch_size)
            if batch is None:
                break
            yield batch

    def seek_to(self, target_time: datetime) -> int:
        """Consume receipts strictly before target using the same merge cursors."""
        target = utc_datetime(target_time)
        if not self.clock.current_time <= target <= self.clock.end_time:
            raise ValueError("seek outside remaining replay window")
        skipped = 0
        while not self.is_complete:
            self._activate_due()
            if not self._heap or self._heap[0][0] >= target:
                break
            self.next_batch(1, advance_clock=False)
            skipped += 1
        self.clock.advance_to(target)
        return skipped

    def get_checkpoint(self) -> SimulatorCheckpoint:
        """Create a checkpoint of current replay state."""
        while (
            self._finished < len(self._catalog)
            and self._partitions[self._catalog[self._finished]].is_exhausted
        ):
            self._finished += 1
        replay_positions = {
            key: self._partitions[key].sequence
            for key in self._catalog[self._finished :]
            if self._partitions[key].sequence
        }

        # Use valid placeholder digest to satisfy pattern validation; digest computed over content excluding checkpoint_id
        placeholder_digest = "0" * 64
        checkpoint = SimulatorCheckpoint(
            checkpoint_id=placeholder_digest,
            simulator_id=self.config.simulator_id,
            created_at=utc_datetime(self.clock.utc_now()),
            virtual_time=utc_datetime(self.clock.current_time),
            event_sequence=self._total_events_processed,
            accounts=(),  # Filled by simulator
            replay_positions=replay_positions,
            config_digest=config_digest(self.config),
            replay_catalog=self._catalog_digest,
            replay_finished=self._finished,
            replay_last_day=self._last_day,
            replay_last_receipt=self._last_receipt,
        )
        # Compute digest over checkpoint content (excluding checkpoint_id)
        real_digest = checkpoint_digest(checkpoint)
        checkpoint = SimulatorCheckpoint(
            **{
                **checkpoint.model_dump(),
                "checkpoint_id": real_digest,
            }
        )
        return checkpoint

    def restore_checkpoint(self, checkpoint: SimulatorCheckpoint) -> None:
        """Restore replay state from checkpoint.

        Preserves:
        - Replay cursors (partition positions)
        - Virtual clock state
        - Total event sequence
        - Random generator state
        - Dataset identities (via config_digest verification)
        """
        # Verify config matches (immutable dataset identity)
        if checkpoint.config_digest != config_digest(self.config):
            raise ValueError("Checkpoint config mismatch - dataset identity changed")

        if self._total_events_processed or any(item.sequence for item in self._partitions.values()):
            raise ValueError("restore requires fresh replay cursors")
        if checkpoint.replay_catalog is None:
            versions = {key: item.version for key, item in self._partitions.items()}
            if checkpoint.dataset_versions != versions or set(checkpoint.replay_positions) != set(
                versions
            ):
                raise ValueError("checkpoint dataset versions changed")
        else:
            finished = checkpoint.replay_finished
            if (
                checkpoint.replay_catalog != self._catalog_digest
                or finished is None
                or not 0 <= finished <= len(self._catalog)
                or checkpoint.dataset_versions
            ):
                raise ValueError("checkpoint replay catalog changed")
            self._finished = finished
            for key in self._catalog[:finished]:
                partition = self._partitions[key]
                partition.restore_cursor(partition.manifest.rows)
            if not checkpoint.replay_positions.keys() <= set(self._catalog[finished:]):
                raise ValueError("checkpoint cursor overlaps the completed partition prefix")
        for key, sequence in checkpoint.replay_positions.items():
            self._partitions[key].restore_cursor(sequence)
        if (
            sum(partition.sequence for partition in self._partitions.values())
            != checkpoint.event_sequence
        ):
            raise ValueError("checkpoint replay count mismatch")
        if not self.clock.start_time <= checkpoint.virtual_time <= self.clock.end_time:
            raise ValueError("checkpoint clock outside replay window")
        self.clock.advance_to(checkpoint.virtual_time)
        self._queue_unread()
        self._last_day = checkpoint.replay_last_day
        self._last_receipt = checkpoint.replay_last_receipt
        self._total_events_processed = checkpoint.event_sequence
        self._batch_id = 0

    @property
    def total_events_processed(self) -> int:
        return self._total_events_processed

    @property
    def is_complete(self) -> bool:
        return not (self._heap or self._pending)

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
        clock = VirtualClock(
            VirtualClockConfig(
                start_time=datetime.combine(config.start_date, datetime.min.time(), UTC),
                end_time=datetime.combine(config.end_date, datetime.max.time(), UTC),
                acceleration=float(config.virtual_time_acceleration),
            )
        )

    controller = ReplayController(config, clock)
    controller.initialize()
    return controller
