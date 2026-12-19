"""Exercise bounded catalog scheduling and receipt-time restart."""

import tracemalloc
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from trishul.data_factory.files import file_sha256, sha256
from trishul.data_factory.store import DatasetStore, Partition, arrow_table
from trishul.data_factory.ticks import Tick
from trishul.simulator.contracts import SimulatorConfig
from trishul.simulator.multi_account import STANDARD_PROFILES, create_account_binding
from trishul.simulator.replay import ReplayPartition, create_replay_controller_from_config


def quote(partition, index, at, receipt):
    return Tick(
        partition.source,
        partition.instrument,
        partition.source_symbol,
        f"{partition.instrument}-{partition.day}-{index}",
        index,
        at,
        receipt,
        "observed_receipt",
        Decimal("1.12001"),
        Decimal("1.12005"),
    )


def test_thousands_of_partitions_open_only_when_due(tmp_path, monkeypatch):
    import json

    store = DatasetStore(tmp_path)
    for dirname in ("heads", "manifests", "parquet"):
        (tmp_path / dirname).mkdir()
    start = date(2020, 1, 1)
    expected = []
    for offset in range(1024):
        day = start + timedelta(days=offset)
        at = datetime.combine(day, time.min, UTC)
        for instrument in ("EURUSD", "GBPUSD"):
            part = Partition("synthetic", instrument, instrument, day)
            ticks = tuple(
                quote(part, i, at + timedelta(seconds=i), at + timedelta(seconds=i, microseconds=1))
                for i in range(3)
            )
            # Write the same content-addressed layout as DatasetStore.publish.
            path = tmp_path / "staged.parquet"
            pq.write_table(arrow_table(ticks), path, row_group_size=2)
            digest = file_sha256(path)
            path.replace(tmp_path / "parquet" / f"{digest}.parquet")
            manifest = json.dumps(
                {
                    "schema_version": 1,
                    "partition": part.descriptor,
                    "parent": None,
                    "parquet_sha256": digest,
                    "source_digests": ["a" * 64],
                    "rows": len(ticks),
                    "empty_utc_hours": list(range(1, 24)),
                }
            ).encode()
            version = sha256(manifest)
            (tmp_path / "manifests" / f"{version}.json").write_bytes(manifest)
            (tmp_path / "heads" / part.key).write_text(version, encoding="ascii")
            expected.extend((tick.available_at, part.key, tick.tick_id) for tick in ticks)
    config = SimulatorConfig(
        simulator_id="streaming",
        name="bounded synthetic stream",
        start_date=start,
        end_date=start + timedelta(days=1023),
        instruments=("GBPUSD", "EURUSD"),
        accounts=(create_account_binding("stream", STANDARD_PROFILES["one_step_10k"], "stream"),),
        data_root=store.root,
        output_root=tmp_path / "out",
        replay_batch_size=41,
    )
    opens = []
    real_open = pq.ParquetFile

    def track(path: Path, *args, **kwargs):
        opens.append(path)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(pq, "ParquetFile", track)
    replay = create_replay_controller_from_config(config)
    assert len(replay.partitions) == 2048
    assert opens == []
    first = []
    for _ in range(50):
        batch = replay.next_batch()
        first.extend((e.tick.available_at, e.partition_key, e.tick.tick_id) for e in batch.events)
    checkpoint = replay.get_checkpoint()
    assert checkpoint.replay_finished == 682
    assert len(checkpoint.replay_positions) == 2
    assert len(checkpoint.model_dump_json()) < 2048
    replay.close()
    resumed = create_replay_controller_from_config(config)
    resumed.restore_checkpoint(checkpoint)
    assert len(opens) == 684
    remaining = []
    max_batch = 0
    tracemalloc.start()
    try:
        for batch in resumed.replay_all():
            max_batch = max(max_batch, len(batch.events))
            remaining.extend(
                (e.tick.available_at, e.partition_key, e.tick.tick_id) for e in batch.events
            )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 8 * 1024 * 1024
    print(f"streaming fixture peak traced Python memory: {peak} bytes")
    assert first + remaining == sorted(expected)
    assert replay.peak_open_readers == resumed.peak_open_readers == 2
    assert len(opens) == 2050
    assert max_batch == 41
    assert ReplayPartition.BATCH_ROWS == 512
    assert all(
        item._pf is None and item._current_batch is None for item in resumed.partitions.values()
    )


def test_late_receipt_and_resume_inside_large_row_group(tmp_path, monkeypatch):
    store = DatasetStore(tmp_path)
    day = date(2025, 1, 2)
    start = datetime.combine(day, time.min, UTC)
    first = Partition("synthetic", "EURUSD", "EURUSD", day)
    second = Partition("synthetic", "GBPUSD", "GBPUSD", day + timedelta(days=1))
    next_day = start + timedelta(days=1)
    early = tuple(
        quote(first, i, start + timedelta(seconds=i), start + timedelta(seconds=i))
        for i in range(1400)
    )
    late = quote(first, 1400, next_day - timedelta(seconds=1), next_day + timedelta(seconds=2))
    interleaved = quote(second, 0, next_day, next_day + timedelta(seconds=1))
    manifest = store.publish(
        first, (*early, late), source_digests=("a" * 64,), expected_parent=None
    )
    store.publish(second, (interleaved,), source_digests=("b" * 64,), expected_parent=None)
    with pq.ParquetFile(store.verified_parquet(manifest)) as reader:
        assert reader.num_row_groups == 1
    config = SimulatorConfig(
        simulator_id="receipt-order",
        name="bounded synthetic stream",
        start_date=day,
        end_date=second.day,
        instruments=("GBPUSD", "EURUSD"),
        accounts=(create_account_binding("stream", STANDARD_PROFILES["one_step_10k"], "stream"),),
        data_root=store.root,
        output_root=tmp_path / "out",
        replay_batch_size=31,
    )
    batch_reads = []
    original = pq.ParquetFile.iter_batches

    def observed(self, *args, **kwargs):
        for batch in original(self, *args, **kwargs):
            batch_reads.append(batch.num_rows)
            yield batch

    monkeypatch.setattr(pq.ParquetFile, "iter_batches", observed)
    replay = create_replay_controller_from_config(config)
    batch = replay.next_batch(1000)
    assert batch is not None
    checkpoint = replay.get_checkpoint()
    replay.close()
    resumed = create_replay_controller_from_config(config)
    resumed.restore_checkpoint(checkpoint)
    ticks = [event.tick for batch in resumed.replay_all() for event in batch.events]
    assert ticks == [*early[1000:], interleaved, late]
    assert max(batch_reads) == ReplayPartition.BATCH_ROWS
    assert resumed.peak_open_readers == 2
    parquet = store.verified_parquet(manifest)
    parquet.write_bytes(b"corrupt synthetic parquet")
    lazy = create_replay_controller_from_config(config)
    assert lazy.partitions_opened == 0
    with pytest.raises(ValueError, match="Parquet checksum mismatch"):
        lazy.next_batch()
