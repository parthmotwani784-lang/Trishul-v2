"""Immutable Zstandard Parquet partitions and opt-in local DuckDB research queries."""

import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from ..contracts.types import utc_datetime
from .files import atomic_bytes, checked_digest, file_sha256, json_bytes, sha256
from .ticks import Source, Tick, normalize_quotes

TIMESTAMP = pa.timestamp("us", tz="UTC")
PRICE = pa.decimal128(38, 18)
PARQUET_SCHEMA = pa.schema(
    [
        pa.field("source", pa.string(), nullable=False),
        pa.field("instrument", pa.string(), nullable=False),
        pa.field("source_symbol", pa.string(), nullable=False),
        pa.field("tick_id", pa.string(), nullable=False),
        pa.field("sequence", pa.int64(), nullable=False),
        pa.field("event_at", TIMESTAMP, nullable=False),
        pa.field("available_at", TIMESTAMP, nullable=False),
        pa.field("availability", pa.string(), nullable=False),
        pa.field("bid", PRICE, nullable=False),
        pa.field("ask", PRICE, nullable=False),
        pa.field("bid_size", pa.string()),
        pa.field("ask_size", pa.string()),
        pa.field("size_basis", pa.string(), nullable=False),
    ]
)


@dataclass(frozen=True, slots=True)
class Partition:
    source: Source
    instrument: str
    source_symbol: str
    day: date

    def __post_init__(self) -> None:
        if (
            self.source not in {"dukascopy", "histdata", "mt5", "synthetic"}
            or not self.instrument
            or not self.source_symbol
            or type(self.day) is not date
        ):
            raise ValueError("Invalid partition lineage")

    @property
    def descriptor(self) -> dict[str, object]:
        return {
            "source": self.source,
            "instrument": self.instrument,
            "source_symbol": self.source_symbol,
            "day": self.day.isoformat(),
        }

    @property
    def key(self) -> str:
        return sha256(json_bytes(self.descriptor))


@dataclass(frozen=True, slots=True)
class Manifest:
    version: str
    parent: str | None
    parquet_sha256: str
    source_digests: tuple[str, ...]
    rows: int
    empty_utc_hours: tuple[int, ...]


def size_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    if value.is_zero():
        return "0"
    sign, digits, exponent = value.as_tuple()
    assert isinstance(exponent, int)  # Tick rejects nonfinite sizes.
    end = len(digits)
    while digits[end - 1] == 0:
        end -= 1
    return str(Decimal((sign, digits[:end], exponent + len(digits) - end)))


def arrow_table(ticks: tuple[Tick, ...]) -> pa.Table:
    columns = []
    for field in PARQUET_SCHEMA:
        column = [getattr(tick, field.name) for tick in ticks]
        if field.name in {"bid_size", "ask_size"}:
            column = [size_text(value) for value in column]
        columns.append(pa.array(column, type=field.type))
    return pa.Table.from_arrays(columns, schema=PARQUET_SCHEMA)


class DatasetStore:
    """One writer per partition; readers pin immutable versions across updates."""

    def __init__(self, root: Path) -> None:
        self.root = root

    @contextmanager
    def _writer(self, partition: Partition) -> Iterator[None]:
        lock = self.root / "writers" / partition.key
        lock.parent.mkdir(parents=True, exist_ok=True)
        try:
            lock.mkdir()
        except FileExistsError as exc:
            raise ValueError("Partition writer active or recovery required") from exc
        try:
            yield
        finally:
            lock.rmdir()

    def current_version(self, partition: Partition) -> str | None:
        pointer = self.root / "heads" / partition.key
        if not pointer.exists():
            return None
        return checked_digest(pointer.read_text(encoding="ascii"))

    def verified_manifest(self, partition: Partition, version: str) -> Manifest:
        """Verify the pinned manifest and Parquet digest without materializing quotes."""
        return self._read(partition, version)[0]

    def partition_manifest(self, version: str) -> tuple[Partition, Manifest]:
        """Read and validate catalog metadata without opening the quote file."""
        path = self.root / "manifests" / (checked_digest(version) + ".json")
        data = path.read_bytes()
        if sha256(data) != version:
            raise ValueError("Manifest checksum mismatch")
        record = json.loads(data)
        descriptor = record["partition"]
        if record["schema_version"] != 1 or not isinstance(descriptor, dict):
            raise ValueError("Unsupported partition manifest")
        partition = Partition(
            source=descriptor["source"],
            instrument=descriptor["instrument"],
            source_symbol=descriptor["source_symbol"],
            day=date.fromisoformat(descriptor["day"]),
        )
        rows = record["rows"]
        if descriptor != partition.descriptor or type(rows) is not int or rows < 0:
            raise ValueError("Invalid partition descriptor or row count")
        return partition, Manifest(
            version,
            record["parent"],
            checked_digest(record["parquet_sha256"]),
            tuple(checked_digest(value) for value in record["source_digests"]),
            rows,
            tuple(record["empty_utc_hours"]),
        )

    def verified_parquet(self, manifest: Manifest) -> Path:
        digest = checked_digest(manifest.parquet_sha256)
        parquet = self.root / "parquet" / (digest + ".parquet")
        if file_sha256(parquet) != digest:
            raise ValueError("Parquet checksum mismatch")
        return parquet

    def _read(self, partition: Partition, version: str) -> tuple[Manifest, Path]:
        described, manifest = self.partition_manifest(version)
        if described != partition:
            raise ValueError("Manifest does not describe the requested partition")
        return manifest, self.verified_parquet(manifest)

    def publish(
        self,
        partition: Partition,
        ticks: Iterable[Tick],
        *,
        source_digests: tuple[str, ...],
        expected_parent: str | None,
    ) -> Manifest:
        """Write one complete day snapshot. Null/empty hours never imply a market closure."""
        with self._writer(partition):
            return self._publish(partition, ticks, source_digests, expected_parent)

    def _publish(
        self,
        partition: Partition,
        ticks: Iterable[Tick],
        source_digests: tuple[str, ...],
        expected_parent: str | None,
    ) -> Manifest:
        if not source_digests:
            raise ValueError("At least one input digest is required")
        inputs = tuple(sorted({checked_digest(value) for value in source_digests}))
        parent = self.current_version(partition)
        if parent != expected_parent:
            raise ValueError("Partition changed since the update was prepared")
        previous = self._read(partition, parent)[0] if parent is not None else None
        ordered = normalize_quotes(ticks)
        start = datetime.combine(partition.day, time.min, UTC)
        if any(
            (tick.source, tick.instrument, tick.source_symbol)
            != (partition.source, partition.instrument, partition.source_symbol)
            or not start <= tick.event_at < start + timedelta(days=1)
            for tick in ordered
        ):
            raise ValueError("Quotes do not belong to the requested source partition")

        table = arrow_table(ordered)
        directory = self.root / "parquet"
        directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=directory) as temporary:
            staged = Path(temporary) / "ready.parquet"
            pq.write_table(table, staged, compression="zstd", version="2.6")
            parquet_digest = file_sha256(staged)
            if previous and (parquet_digest, inputs) == (
                previous.parquet_sha256,
                previous.source_digests,
            ):
                return previous
            blob = directory / (parquet_digest + ".parquet")
            if blob.exists():
                if file_sha256(blob) != parquet_digest:
                    raise ValueError("Existing Parquet blob is corrupted")
            else:
                staged.replace(blob)

        seen_hours = {tick.event_at.hour for tick in ordered}
        manifest_bytes = json_bytes(
            {
                "schema_version": 1,
                "partition": partition.descriptor,
                "parent": parent,
                "parquet_sha256": parquet_digest,
                "source_digests": list(inputs),
                "rows": len(ordered),
                "empty_utc_hours": [hour for hour in range(24) if hour not in seen_hours],
            }
        )
        version = sha256(manifest_bytes)
        manifest_path = self.root / "manifests" / (version + ".json")
        if manifest_path.exists():
            if file_sha256(manifest_path) != version:
                raise ValueError("Existing manifest is corrupted")
        else:
            atomic_bytes(manifest_path, manifest_bytes)
        result, _ = self._read(partition, version)
        atomic_bytes(self.root / "heads" / partition.key, version.encode("ascii"))
        return result

    def append(
        self,
        partition: Partition,
        ticks: Iterable[Tick],
        *,
        source_digest: str,
        expected_parent: str,
    ) -> Manifest:
        previous, _ = self._read(partition, expected_parent)
        existing = self.as_of(partition, expected_parent, datetime.max.replace(tzinfo=UTC))
        return self.publish(
            partition,
            (*existing, *ticks),
            source_digests=(*previous.source_digests, source_digest),
            expected_parent=expected_parent,
        )

    def recover(self, partition: Partition, version: str) -> Manifest:
        """Explicitly repoint to a known-good version; leave immutable records intact."""
        with self._writer(partition):
            manifest, _ = self._read(partition, version)
            atomic_bytes(self.root / "heads" / partition.key, version.encode("ascii"))
            return manifest

    def as_of(self, partition: Partition, version: str, at: datetime) -> tuple[Tick, ...]:
        """Query an explicit version with both event and availability cutoffs."""
        cutoff = utc_datetime(at)
        manifest, path = self._read(partition, version)
        table = pq.ParquetFile(path).read()
        if table.schema != PARQUET_SCHEMA or table.num_rows != manifest.rows:
            raise ValueError("Parquet schema or row count differs from its manifest")
        with duckdb.connect(
            ":memory:",
            config={
                "enable_external_access": "false",
                "autoload_known_extensions": "false",
                "autoinstall_known_extensions": "false",
                "threads": "1",
            },
        ) as connection:
            connection.register("quotes", table)
            rows = connection.execute(
                """SELECT source, instrument, source_symbol, tick_id, sequence,
                          event_at, available_at, availability, bid, ask, bid_size, ask_size,
                          size_basis
                   FROM quotes
                   WHERE event_at <= ? AND available_at <= ?
                   ORDER BY event_at, sequence, tick_id""",
                [cutoff, cutoff],
            ).fetchall()
        return tuple(
            Tick(
                source,
                instrument,
                symbol,
                identity,
                sequence,
                event.astimezone(UTC),
                available.astimezone(UTC),
                availability,
                bid,
                ask,
                None if bid_size is None else Decimal(bid_size),
                None if ask_size is None else Decimal(ask_size),
                size_basis,
            )
            for (
                source,
                instrument,
                symbol,
                identity,
                sequence,
                event,
                available,
                availability,
                bid,
                ask,
                bid_size,
                ask_size,
                size_basis,
            ) in rows
        )
