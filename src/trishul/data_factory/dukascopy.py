"""Dukascopy daily archive codec and a bounded, resumable acquisition coordinator."""

import json
import lzma
import struct
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Protocol

from ..contracts.types import utc_datetime
from .files import atomic_bytes, checked_digest, file_sha256, json_bytes, sha256
from .ticks import DUKASCOPY, PRIORITY, SymbolMapping, Tick, price_increment, resolve_symbol

__all__ = [
    "DailyObject",
    "Transfer",
    "FetchDaily",
    "read_verified_day",
    "run_pilot",
    "DUKASCOPY",
]

BYTE_LIMIT = 100 * 1024 * 1024
TIME_LIMIT = timedelta(minutes=15)
MAX_ATTEMPTS = 3
RECORD = struct.Struct(">IIIff")
MAX_DECODED = 128 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class DailyObject:
    symbol: str
    day: date
    max_bytes: int

    def __post_init__(self) -> None:
        if self.symbol not in PRIORITY:
            raise ValueError("Object is outside the four pilot instruments")
        if type(self.max_bytes) is not int or not 0 < self.max_bytes <= BYTE_LIMIT:
            raise ValueError("Invalid maximum response size")

    @property
    def key(self) -> str:
        return f"{self.symbol}/{self.day.year:04d}/{self.day.month - 1:02d}/{self.day.day:02d}_ticks.bi5"


@dataclass(frozen=True, slots=True)
class Transfer:
    status: Literal["ok", "missing", "transient", "denied"]
    body: bytes


class FetchDaily(Protocol):
    def __call__(self, item: DailyObject, *, timeout: float) -> Transfer: ...


def decode_day(
    body: bytes,
    item: DailyObject,
    mapping: SymbolMapping,
) -> tuple[tuple[Tick, ...], tuple[int, ...]]:
    if mapping.source != "dukascopy" or item.symbol != mapping.symbol:
        raise ValueError("Archive and source symbol mapping disagree")
    if mapping.encoded_price_digits is None:
        raise ValueError("Confirm the instrument encoding scale before decoding")
    decoder = lzma.LZMADecompressor(memlimit=MAX_DECODED)
    decoded = decoder.decompress(body, max_length=MAX_DECODED + 1)
    if not decoder.eof or decoder.unused_data or len(decoded) > MAX_DECODED:
        raise ValueError("Incomplete, concatenated or oversized BI5 archive")
    if not decoded or len(decoded) % RECORD.size:
        raise ValueError("BI5 archive has no complete tick payload")
    day_start = datetime.combine(item.day, time.min, UTC)
    ticks = []
    hours: set[int] = set()
    for sequence, (millis, ask, bid, ask_size, bid_size) in enumerate(RECORD.iter_unpack(decoded)):
        if millis >= 86_400_000:
            raise ValueError("BI5 record lies outside its UTC day")
        at = day_start + timedelta(milliseconds=millis)
        hours.add(at.hour)
        ticks.append(
            Tick(
                "dukascopy",
                mapping.instrument.symbol,
                item.symbol,
                f"{item.day}:{sequence}",
                sequence,
                at,
                at,
                "event_time_proxy",
                price_increment(bid, mapping.encoded_price_digits),
                price_increment(ask, mapping.encoded_price_digits),
                Decimal.from_float(bid_size),
                Decimal.from_float(ask_size),
                "provider_quote_size",
            )
        )
    return tuple(ticks), tuple(hour for hour in range(24) if hour not in hours)


def read_verified_day(
    root: Path, item: DailyObject, mapping: SymbolMapping
) -> tuple[tuple[Tick, ...], str]:
    """Read normalized inputs and source digest for an already verified pilot day."""
    journal = json.loads((root / "pilot.json").read_bytes())
    if (
        journal["version"] != 1
        or {
            "key": item.key,
            "cap": item.max_bytes,
            "price_digits": mapping.encoded_price_digits,
        }
        not in journal["plan"]
    ):
        raise ValueError("Object and scale must match the persisted pilot plan")
    record = journal["partitions"].get(item.key)
    if record is None or record["state"] != "verified":
        raise ValueError("Pilot day has no verified data")
    digest = checked_digest(record["sha256"])
    blob = root / "blobs" / digest
    if blob.stat().st_size > item.max_bytes:
        raise ValueError("Pilot blob exceeds its size cap")
    body = blob.read_bytes()
    if len(body) != record["bytes"] or sha256(body) != digest:
        raise ValueError("Pilot blob size or checksum mismatch")
    ticks, hours = decode_day(body, item, mapping)
    if len(ticks) != record["rows"] or list(hours) != record["hours_without_observations"]:
        raise ValueError("Pilot coverage differs from its journal")
    return ticks, digest


def run_pilot(
    root: Path,
    items: Iterable[DailyObject],
    fetch: FetchDaily,
    *,
    now: Callable[[], datetime],
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
    mappings: Iterable[SymbolMapping] = DUKASCOPY,
) -> dict[str, object]:
    """One explicit bounded plan per root; persist the budget before each transfer."""
    plan = tuple(items)
    present = utc_datetime(now())
    if (
        not plan
        or len(plan) != len({item.symbol for item in plan})
        or any(item.day >= present.date() or item.day.weekday() >= 5 for item in plan)
        or sum(item.max_bytes for item in plan) > BYTE_LIMIT
    ):
        raise ValueError("Plan requires at most one completed UTC weekday per supported symbol")
    mapping_by_symbol = {
        item.symbol: resolve_symbol(mappings, "dukascopy", item.symbol) for item in plan
    }
    if any(mapping.encoded_price_digits is None for mapping in mapping_by_symbol.values()):
        raise ValueError("All pilot encoding scales must be confirmed before acquiring data")

    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".acquiring"
    lock.mkdir()  # Reject concurrent writers; a crash leaves a lock for explicit operator recovery.
    try:
        return _run_locked(root, plan, fetch, now, monotonic, sleep, mapping_by_symbol)
    finally:
        lock.rmdir()


def _run_locked(
    root: Path,
    plan: tuple[DailyObject, ...],
    fetch: FetchDaily,
    now: Callable[[], datetime],
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
    mappings: dict[str, SymbolMapping],
) -> dict[str, Any]:
    path = root / "pilot.json"
    descriptors = [
        {
            "key": item.key,
            "cap": item.max_bytes,
            "price_digits": mappings[item.symbol].encoded_price_digits,
        }
        for item in plan
    ]
    started = utc_datetime(now())
    journal: dict[str, Any]
    if path.exists():
        journal = json.loads(path.read_bytes())
        if journal.get("version") != 1 or journal.get("plan") != descriptors:
            raise ValueError("Resume requires the exact persisted object plan")
    else:
        journal = {
            "version": 1,
            "plan": descriptors,
            "deadline": (started + TIME_LIMIT).isoformat(),
            "attempts": [],
            "partitions": {},
        }
        atomic_bytes(path, json_bytes(journal))

    deadline = utc_datetime(journal["deadline"])
    monotonic_end = monotonic() + min(
        TIME_LIMIT.total_seconds(), (deadline - started).total_seconds()
    )
    attempts = journal["attempts"]
    caps = {item.key: item.max_bytes for item in plan}
    if any(entry["key"] not in caps or entry["cap"] != caps[entry["key"]] for entry in attempts):
        raise ValueError("Invalid pilot budget history")
    if any(entry["result"] in {"denied", "over-limit"} for entry in attempts):
        raise PermissionError("Pilot stopped on uncertain access or provider limits")
    used = sum(caps[entry["key"]] for entry in attempts)
    counts = Counter(entry["key"] for entry in attempts)
    partitions = journal["partitions"]

    def remaining() -> float:
        limit = min(monotonic_end - monotonic(), (deadline - utc_datetime(now())).total_seconds())
        if limit <= 0:
            raise TimeoutError("Pilot acquisition deadline reached")
        return limit

    for item in plan:
        if item.key in partitions:
            previous = partitions[item.key]
            if previous["state"] == "missing":
                continue
            digest = checked_digest(previous["sha256"])
            blob = root / "blobs" / digest
            if blob.is_file() and file_sha256(blob) == previous["sha256"]:
                continue

        for retry in range(counts[item.key], MAX_ATTEMPTS):
            left = remaining()
            if used + item.max_bytes > BYTE_LIMIT:
                raise ValueError("Pilot reserved transfer cap reached")
            attempt = {
                "key": item.key,
                "cap": item.max_bytes,
                "received": None,
                "result": "interrupted",
            }
            attempts.append(attempt)
            used += item.max_bytes
            atomic_bytes(path, json_bytes(journal))
            response = fetch(item, timeout=min(remaining(), left))
            attempt["received"] = len(response.body)
            attempt["result"] = (
                "over-limit" if len(response.body) > item.max_bytes else response.status
            )
            atomic_bytes(path, json_bytes(journal))
            remaining()
            if len(response.body) > item.max_bytes:
                raise ValueError("Transport violated the reserved response cap")
            if response.status == "denied":
                raise PermissionError("Pilot stopped on uncertain access or provider limits")
            if response.status == "missing":
                partitions[item.key] = {"state": "missing"}
                atomic_bytes(path, json_bytes(journal))
                break
            if response.status == "ok":
                ticks, empty_hours = decode_day(response.body, item, mappings[item.symbol])
                remaining()
                digest = sha256(response.body)
                atomic_bytes(root / "blobs" / digest, response.body)
                partitions[item.key] = {
                    "state": "verified",
                    "sha256": digest,
                    "bytes": len(response.body),
                    "rows": len(ticks),
                    "hours_without_observations": list(empty_hours),
                }
                atomic_bytes(path, json_bytes(journal))
                break
            if retry < MAX_ATTEMPTS - 1:
                sleep(min(2.0**retry, remaining()))
        else:
            raise OSError("Pilot object has exhausted its retry budget")

    return journal
