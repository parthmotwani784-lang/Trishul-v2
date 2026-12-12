"""Offline ingestion of local HistData Generic ASCII XAUUSD tick archives."""

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from itertools import chain, groupby
from pathlib import Path
from time import perf_counter
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from .calendar import PERIOD_MINUTES, Bar, Session, closed_bars
from .files import atomic_bytes, checked_digest, file_sha256, json_bytes
from .store import DatasetStore, Partition
from .ticks import Tick

SYMBOL = "XAUUSD"
SOURCE_ZONE = timezone(-timedelta(hours=5))
DAY = timedelta(days=1)
MAX_CSV_BYTES = 2 * 1024**3
MAX_STATUS_BYTES = 4 * 1024**2
MAX_LINE_BYTES = 256
PRICE = re.compile(rb"[0-9]{1,20}(?:\.[0-9]{1,18})?")
STAMP = re.compile(rb"[0-9]{8} [0-9]{9}")
DOWNLOAD_NAME = re.compile(
    r"HISTDATA_COM_ASCII_XAUUSD_T_?([0-9]{4})(0[1-9]|1[0-2])(?: \([1-9][0-9]*\))?\.zip",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Archive:
    month: date
    path: Path
    sha256: str

    def __post_init__(self) -> None:
        if type(self.month) is not date or self.month.day != 1:
            raise ValueError("Use a first-of-month source date")
        checked_digest(self.sha256)

    @property
    def member(self) -> str:
        return f"DAT_ASCII_{SYMBOL}_T_{self.month:%Y%m}.csv"

    def verify(self) -> None:
        if file_sha256(self.path) != self.sha256:
            raise ValueError("HistData archive SHA-256 mismatch")
        with ZipFile(self.path) as source:
            members = source.infolist()
            status = self.member.removesuffix(".csv") + ".txt"
            names = [member.filename for member in members]
            if self.member not in names or len(names) != len(set(names)):
                raise ValueError("Missing or duplicated HistData CSV")
            for member in members:
                maximum = MAX_CSV_BYTES if member.filename == self.member else MAX_STATUS_BYTES
                if (
                    member.filename not in {self.member, status}
                    or member.compress_type not in {ZIP_STORED, ZIP_DEFLATED}
                    or member.flag_bits & 1
                    or not 0 < member.file_size <= maximum
                ):
                    raise ValueError("Unexpected or oversized HistData ZIP member")
            if source.testzip() is not None:
                raise ValueError("HistData ZIP failed CRC validation")


def utc_stamp(stamp: bytes) -> datetime:
    if not STAMP.fullmatch(stamp):
        raise ValueError("Expected HistData millisecond timestamp")
    text = stamp.decode("ascii")
    iso = f"{text[:8]}T{text[9:15]}.{text[15:]}-05:00"
    return datetime.fromisoformat(iso).astimezone(UTC)


def months_needed(day: date) -> tuple[date, ...]:
    current = day.replace(day=1)
    if day.day == 1:
        return (day - DAY).replace(day=1), current
    return (current,)


def import_downloads(root: Path, start: date, stop: date) -> dict[str, object]:
    """Import official downloads from a local inbox, pinning each first successful digest."""
    if not start < stop:
        raise ValueError("Expected a nonempty half-open UTC day window")
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".histdata-inbox-sync"
    lock.mkdir()
    try:
        return _import_downloads(root, start, stop)
    finally:
        lock.rmdir()


def _import_downloads(root: Path, start: date, stop: date) -> dict[str, object]:
    inventory_path = root / "archive-inventory.json"
    hashes: dict[str, str] = {}
    if inventory_path.is_file():
        inventory = json.loads(inventory_path.read_bytes())
        if inventory["version"] != 1:
            raise ValueError("Unsupported HistData archive inventory")
        hashes = {
            month: checked_digest(digest) for month, digest in inventory["raw_sha256"].items()
        }

    required = [months_needed(start + offset * DAY) for offset in range((stop - start).days)]
    months = set(chain.from_iterable(required))
    inbox = root / "inbox"
    store_path = root / "store"
    if inbox.resolve() != inbox or store_path.resolve() != store_path:
        raise ValueError("Use real inbox and store directories inside the market-data root")
    inbox.mkdir(exist_ok=True)
    archives: dict[date, Archive] = {}
    names: dict[str, str] = {}
    for path in sorted(inbox.iterdir()):
        match = DOWNLOAD_NAME.fullmatch(path.name)
        if match is None:
            continue
        month = date(int(match[1]), int(match[2]), 1)
        if month not in months:
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular HistData download: {path.name}")
        key = month.strftime("%Y-%m")
        if month in archives:
            if file_sha256(path) != file_sha256(archives[month].path):
                raise ValueError(f"Conflicting copies of the HistData {key} archive")
            continue
        digest = hashes.get(key) or file_sha256(path)
        archives[month] = Archive(month, path, digest)
        names[key] = path.name

    used = set(chain.from_iterable(group for group in required if set(group) <= archives.keys()))
    for month in archives.keys() - used:
        archives[month].verify()
    store = DatasetStore(store_path)
    report = import_window(store, archives.values(), start, stop)
    hashes.update({month.strftime("%Y-%m"): archive.sha256 for month, archive in archives.items()})
    atomic_bytes(inventory_path, json_bytes({"version": 1, "raw_sha256": hashes}))
    report["archives_in_inbox"] = names
    report["missing_archive_months"] = [
        month.strftime("%Y-%m") for month in sorted(months - archives.keys())
    ]
    atomic_bytes(store.root / f"coverage-{start}-{stop}.json", json_bytes(report))
    return report


def read_quotes(
    archive: Archive, start: date, stop: date, selected_days: set[date]
) -> Iterator[Tick]:
    lower = datetime.combine(start, time.min, UTC).astimezone(SOURCE_ZONE)
    upper = datetime.combine(stop, time.min, UTC).astimezone(SOURCE_ZONE)
    lower_stamp, upper_stamp = (
        value.strftime("%Y%m%d %H%M%S000").encode("ascii") for value in (lower, upper)
    )
    month_prefix = archive.month.strftime("%Y%m").encode("ascii")
    previous = b""
    with ZipFile(archive.path) as source, source.open(archive.member) as csv_file:
        for sequence, line in enumerate(iter(lambda: csv_file.readline(MAX_LINE_BYTES), b""), 1):
            if len(line) == MAX_LINE_BYTES:
                raise ValueError(f"Oversized HistData CSV row {sequence}")
            fields = line.rstrip(b"\r\n").split(b",")
            if len(fields) != 4:
                raise ValueError(f"Invalid HistData CSV row {sequence}")
            stamp, bid, ask, volume = fields
            if not stamp.startswith(month_prefix) or stamp < previous or not STAMP.fullmatch(stamp):
                raise ValueError(f"Out-of-order or invalid source timestamp at row {sequence}")
            previous = stamp
            if not lower_stamp <= stamp < upper_stamp:
                continue
            at = utc_stamp(stamp)
            if at.date() not in selected_days:
                continue
            if not all(PRICE.fullmatch(value) for value in (bid, ask, volume)):
                raise ValueError(f"Malformed HistData price or volume field at row {sequence}")
            bid_price, ask_price = Decimal(bid.decode("ascii")), Decimal(ask.decode("ascii"))
            if not 0 < bid_price <= ask_price:
                raise ValueError(f"Nonpositive or crossed HistData quote at row {sequence}")
            yield Tick(
                "histdata",
                SYMBOL,
                SYMBOL,
                f"{archive.month:%Y%m}:{sequence}",
                sequence,
                at,
                at,
                "event_time_proxy",
                bid_price,
                ask_price,
            )


def quote_quality(quotes: tuple[Tick, ...]) -> dict[str, object]:
    previous = None
    simultaneous = repeats = gaps = 0
    longest = timedelta()
    one_minute = timedelta(minutes=1)
    prices: set[tuple[Decimal, Decimal]] = set()
    low = high = quotes[0].spread
    for tick in quotes:
        if previous is None or tick.event_at != previous:
            prices.clear()
        if previous is not None:
            gap = tick.event_at - previous
            if gap == timedelta():
                simultaneous += 1
            elif gap > one_minute:
                gaps += 1
            longest = max(longest, gap)
        pair = tick.bid, tick.ask
        if pair in prices:
            repeats += 1
        prices.add(pair)
        previous = tick.event_at
        spread = tick.spread
        low, high = min(low, spread), max(high, spread)
    return {
        "first": quotes[0].event_at.isoformat(),
        "last": quotes[-1].event_at.isoformat(),
        "same_timestamp_rows": simultaneous,
        "repeated_same_timestamp_quotes": repeats,
        "gaps_over_60_seconds": gaps,
        "max_interior_gap_seconds": longest.total_seconds(),
        "min_spread": str(low),
        "max_spread": str(high),
    }


def import_window(
    store: DatasetStore, archives: Iterable[Archive], start: date, stop: date
) -> dict[str, object]:
    """Publish complete UTC-day inputs, with explicit absent and no-observation days."""
    if not start < stop:
        raise ValueError("Expected a nonempty half-open UTC day window")
    by_month: dict[date, Archive] = {}
    for archive in archives:
        if archive.month in by_month:
            raise ValueError("Supply at most one archive for each source month")
        by_month[archive.month] = archive
    store.root.mkdir(parents=True, exist_ok=True)
    lock = store.root / ".histdata-importing"
    lock.mkdir()
    try:
        return _import_window(store, by_month, start, stop)
    finally:
        lock.rmdir()


def _import_window(
    store: DatasetStore, by_month: dict[date, Archive], start: date, stop: date
) -> dict[str, object]:
    days = tuple(start + count * DAY for count in range((stop - start).days))
    missing: dict[str, list[str]] = {}
    pending: dict[date, tuple[str, ...]] = {}
    results: dict[str, object] = {}
    unobserved = set()
    checkpoints = store.root / "histdata-checkpoints"
    needed: set[date] = set()
    for day in days:
        required = months_needed(day)
        unavailable = [m.strftime("%Y-%m") for m in required if m not in by_month]
        key = day.isoformat()
        if unavailable:
            missing[key] = unavailable
            continue
        inputs = tuple(sorted({by_month[m].sha256 for m in required}))
        needed.update(required)
        location = checkpoints / f"{key}.json"
        partition = Partition("histdata", SYMBOL, SYMBOL, day)
        if location.is_file():
            record = json.loads(location.read_bytes())
            version = record["version"]
            if record["sources"] == list(inputs) and store.current_version(partition) == version:
                if version is None:
                    if record["rows"] != 0:
                        raise ValueError("Invalid empty HistData checkpoint")
                    unobserved.add(key)
                    continue
                manifest = store.verified_manifest(partition, checked_digest(version))
                if manifest.source_digests != inputs or manifest.rows != record["rows"]:
                    raise ValueError("HistData checkpoint differs from the verified manifest")
                results[key] = record
                continue
        pending[day] = inputs

    # Even a resumed run checks raw digests. A pending source also receives full ZIP CRC validation.
    pending_months = {month for day in pending for month in months_needed(day)}
    for month in sorted(needed):
        archive = by_month[month]
        if month in pending_months:
            archive.verify()
        elif file_sha256(archive.path) != archive.sha256:
            raise ValueError("HistData archive SHA-256 mismatch")
    selected = set(pending)
    ticks = chain.from_iterable(
        read_quotes(by_month[month], start, stop, selected) for month in sorted(pending_months)
    )
    for day, group in groupby(ticks, key=lambda tick: tick.event_at.date()):
        quotes = tuple(group)
        inputs = pending.pop(day)
        partition = Partition("histdata", SYMBOL, SYMBOL, day)
        manifest = store.publish(
            partition,
            quotes,
            source_digests=inputs,
            expected_parent=store.current_version(partition),
        )
        record = {
            "version": manifest.version,
            "sources": list(inputs),
            "rows": manifest.rows,
            "empty_utc_hours": list(manifest.empty_utc_hours),
            **quote_quality(quotes),
        }
        key = day.isoformat()
        atomic_bytes(checkpoints / f"{key}.json", json_bytes(record))
        results[key] = record
    for day, inputs in pending.items():
        partition = Partition("histdata", SYMBOL, SYMBOL, day)
        if store.current_version(partition) is not None:
            raise ValueError(f"A previously published HistData day now has no observations: {day}")
        key = day.isoformat()
        atomic_bytes(
            checkpoints / f"{key}.json",
            json_bytes({"version": None, "sources": list(inputs), "rows": 0}),
        )
        unobserved.add(key)
    return {
        "start": start.isoformat(),
        "stop_exclusive": stop.isoformat(),
        "published": results,
        "missing_source_months": missing,
        "days_without_observations": sorted(unobserved),
    }


def validate_day(
    store: DatasetStore, day: date
) -> tuple[dict[str, object], dict[str, tuple[Bar, ...]]]:
    """Benchmark integrity-checked as-of queries and generate both sides of UTC-day bars."""
    partition = Partition("histdata", SYMBOL, SYMBOL, day)
    version = store.current_version(partition)
    if version is None:
        raise ValueError("HistData day has no published observations")
    start = datetime.combine(day, time.min, UTC)
    end = start + DAY
    query_start = perf_counter()
    quotes = store.as_of(partition, version, end)
    full_seconds = perf_counter() - query_start
    cutoff = start + DAY / 2
    samples = []
    for _ in range(3):
        query_start = perf_counter()
        as_of = store.as_of(partition, version, cutoff)
        samples.append(perf_counter() - query_start)
    expected = tuple(tick for tick in quotes if tick.available_at <= cutoff)
    if as_of != expected:
        raise ValueError("DuckDB cutoff does not match the verified Parquet observations")

    generated: dict[str, tuple[Bar, ...]] = {}
    session = Session(start, end)
    for period in PERIOD_MINUTES:
        for basis in ("bid", "ask"):
            bars = closed_bars(quotes, session, period, basis, end)
            if sum(bar.tick_count for bar in bars) != len(quotes):
                raise ValueError("Bar construction lost observed ticks")
            generated[f"{period}:{basis}"] = bars
    report = {
        "utc_day": day.isoformat(),
        "version": version,
        "full_query_rows": len(quotes),
        "full_query_seconds": full_seconds,
        "noon_query_rows": len(as_of),
        "noon_query_seconds": samples,
        "bar_counts": {key: len(bars) for key, bars in generated.items()},
        **quote_quality(quotes),
    }
    return report, generated
