"""Explicit trading sessions and causal bid/ask bars."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..contracts.types import utc_datetime
from .ticks import PriceBasis, Source, Tick, normalize_quotes

Period = Literal["M1", "M5", "M15", "M30", "H1", "H4", "D1"]
PERIOD_MINUTES: dict[Period, int] = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "M30": 30,
    "H1": 60,
    "H4": 240,
    "D1": 1440,
}


def pinned_zone(zone: str, *, tzdata_version: str | None = None) -> ZoneInfo:
    if tzdata_version is not None:
        try:
            installed_version = version("tzdata")
        except PackageNotFoundError as exc:
            raise ValueError("The pinned tzdata release is unavailable") from exc
        if installed_version != tzdata_version:
            raise ValueError("Installed tzdata does not match the pinned release")
    parts = zone.split("/")
    if any(
        not part or not all(char.isascii() and (char.isalnum() or char in "_+-") for char in part)
        for part in parts
    ):
        raise ValueError("Expected an IANA zone key")
    try:
        with files("tzdata.zoneinfo").joinpath(*parts).open("rb") as source:
            return ZoneInfo.from_file(source, key=zone)
    except (FileNotFoundError, IsADirectoryError) as exc:
        raise ZoneInfoNotFoundError(zone) from exc


def local_utc(day: date, wall_time: time, zone: str, *, fold: int | None = None) -> datetime:
    return wall_utc(day, wall_time, pinned_zone(zone), fold=fold)


def wall_utc(day: date, wall_time: time, tz: ZoneInfo, *, fold: int | None = None) -> datetime:
    if wall_time.tzinfo is not None or fold not in {None, 0, 1}:
        raise ValueError("Use local wall time and an explicit fold only when needed")
    local = datetime.combine(day, wall_time)
    candidates = {}
    for value in (0, 1):
        candidate = local.replace(tzinfo=tz, fold=value).astimezone(UTC)
        if candidate.astimezone(tz).replace(tzinfo=None) == local:
            candidates[value] = candidate
    if not candidates:
        raise ValueError("Nonexistent local session boundary")
    if fold is not None:
        if fold not in candidates:
            raise ValueError("Invalid fold for session boundary")
        return candidates[fold]
    if len(set(candidates.values())) != 1:
        raise ValueError("Ambiguous local session boundary requires explicit fold")
    return next(iter(candidates.values()))


@dataclass(frozen=True, slots=True)
class Session:
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        start, end = utc_datetime(self.start), utc_datetime(self.end)
        if start >= end:
            raise ValueError("Session must have positive duration")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)


@dataclass(frozen=True, slots=True)
class Bar:
    source: Source
    instrument: str
    source_symbol: str
    period: Period
    basis: PriceBasis
    start: datetime
    end: datetime
    available_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    tick_count: int
    session_truncated: bool


def closed_bars(
    ticks: Iterable[Tick],
    session: Session,
    period: Period,
    basis: PriceBasis,
    as_of: datetime,
) -> tuple[Bar, ...]:
    cutoff = utc_datetime(as_of)
    if basis not in {"bid", "ask"}:
        raise ValueError("Explicit bid or ask bar basis required")
    width = timedelta(minutes=PERIOD_MINUTES[period])
    ordered = normalize_quotes(ticks)
    feeds = {(tick.source, tick.instrument, tick.source_symbol) for tick in ordered}
    if len(feeds) > 1:
        raise ValueError("Build bars from one feed only")

    grouped: dict[datetime, list[Tick]] = defaultdict(list)
    for tick in ordered:
        if session.start <= tick.event_at < session.end and tick.available_at <= cutoff:
            start = session.start
            if period != "D1":
                start += ((tick.event_at - session.start) // width) * width
            grouped[start].append(tick)

    bars = []
    for start, members in sorted(grouped.items()):
        end = session.end if period == "D1" else min(session.end, start + width)
        if end > cutoff:
            continue
        first = members[0]
        prices = [tick.price(basis) for tick in members]
        bars.append(
            Bar(
                first.source,
                first.instrument,
                first.source_symbol,
                period,
                basis,
                start,
                end,
                max(end, max(tick.available_at for tick in members)),
                prices[0],
                max(prices),
                min(prices),
                prices[-1],
                len(prices),
                period != "D1" and end - start < width,
            )
        )
    return tuple(bars)
