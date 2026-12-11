"""Exact-time overlap diagnostics without filling gaps or merging distinct feeds."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from .ticks import Tick, exact_difference, normalize_quotes


@dataclass(frozen=True, slots=True)
class QuoteDifference:
    at: datetime
    left: Tick
    right: Tick
    bid_delta: Decimal
    ask_delta: Decimal
    spread_delta: Decimal


@dataclass(frozen=True, slots=True)
class Overlap:
    compared: tuple[QuoteDifference, ...]
    ambiguous_times: tuple[datetime, ...]
    left_only: tuple[datetime, ...]
    right_only: tuple[datetime, ...]


def by_time(ticks: Iterable[Tick]) -> dict[datetime, list[Tick]]:
    grouped: dict[datetime, list[Tick]] = defaultdict(list)
    for tick in normalize_quotes(ticks):
        grouped[tick.event_at].append(tick)
    return grouped


def compare_feeds(left: Iterable[Tick], right: Iterable[Tick]) -> Overlap:
    left_ticks, right_ticks = normalize_quotes(left), normalize_quotes(right)
    feed_ids = [
        {(tick.source, tick.instrument, tick.source_symbol) for tick in side}
        for side in (left_ticks, right_ticks)
    ]
    if any(len(feed) > 1 for feed in feed_ids):
        raise ValueError("Comparison accepts one feed per side")
    if left_ticks and right_ticks:
        if left_ticks[0].instrument != right_ticks[0].instrument or feed_ids[0] == feed_ids[1]:
            raise ValueError("Distinct feeds must reference the same canonical instrument")
    lhs, rhs = by_time(left_ticks), by_time(right_ticks)
    compared, ambiguous = [], []
    for stamp in sorted(lhs.keys() & rhs.keys()):
        if len(lhs[stamp]) != 1 or len(rhs[stamp]) != 1:
            ambiguous.append(stamp)
            continue
        a, b = lhs[stamp][0], rhs[stamp][0]
        compared.append(
            QuoteDifference(
                stamp,
                a,
                b,
                exact_difference(a.bid, b.bid),
                exact_difference(a.ask, b.ask),
                exact_difference(a.spread, b.spread),
            )
        )
    return Overlap(
        tuple(compared),
        tuple(ambiguous),
        tuple(sorted(lhs.keys() - rhs.keys())),
        tuple(sorted(rhs.keys() - lhs.keys())),
    )
