import json
import lzma
import struct
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext

import pytest

from trishul.contracts.identity import AccountIdentity, SessionIdentity
from trishul.data_factory.calendar import PERIOD_MINUTES, Session, closed_bars, local_utc
from trishul.data_factory.comparison import compare_feeds
from trishul.data_factory.dukascopy import (
    BYTE_LIMIT,
    DailyObject,
    Transfer,
    read_verified_day,
    run_pilot,
)
from trishul.data_factory.mt5_history import HistoryBinding, HistoryQuote, collect_history
from trishul.data_factory.store import DatasetStore, Partition
from trishul.data_factory.ticks import (
    DUKASCOPY,
    EURUSD,
    GOLD,
    SymbolMapping,
    Tick,
    normalize_quotes,
    price_increment,
    resolve_symbol,
)

DAY = date(2026, 1, 5)
START = datetime.combine(DAY, time.min, UTC)
END = START + timedelta(days=1)
MINUTE = timedelta(minutes=1)
MAP = resolve_symbol(DUKASCOPY, "dukascopy", "EURUSD")
OBJECT = DailyObject("EURUSD", DAY, 1024)
DIGEST = "a" * 64
PARTITION = Partition("synthetic", "EURUSD", "EURUSD.test", DAY)


def quote(identity: str = "first", minute: int = 0, *, sequence: int = 0) -> Tick:
    event = START + minute * MINUTE
    return Tick(
        "synthetic",
        PARTITION.instrument,
        PARTITION.source_symbol,
        identity,
        sequence,
        event,
        event,
        "event_time_proxy",
        Decimal("1.00001"),
        Decimal("1.00002"),
    )


def payload(millis: int = 0, *, ask: int = 100002) -> bytes:
    return lzma.compress(struct.pack(">IIIff", millis, ask, 100001, 2.0, 1.0))


def pilot(root, fetch, items=(OBJECT,), *, now=END, monotonic=lambda: 0, sleep=lambda _: None):
    return run_pilot(root, items, fetch, now=lambda: now, monotonic=monotonic, sleep=sleep)


def unexpected_fetch(*args, **kwargs):
    pytest.fail("Unplanned transport invocation")


def test_exact_prices_and_separate_units():
    with localcontext() as context:
        context.prec = 2
        assert price_increment(100001, 5) == Decimal("1.00001")
        assert quote().spread == Decimal("0.00001")
    gold = resolve_symbol(DUKASCOPY, "dukascopy", "XAUUSD")
    assert gold.instrument is GOLD
    assert gold.instrument.display_pip == Decimal("0.10")
    assert (gold.encoded_price_digits, gold.tick_size, gold.point_size, gold.costs_reference) == (
        None,
        None,
        None,
        None,
    )


def test_identity_replays_and_distinct_same_time_quotes():
    first, second = quote(), quote("second", sequence=1)
    assert normalize_quotes([second, first, second]) == (first, second)
    with pytest.raises(ValueError, match="Conflicting"):
        normalize_quotes([first, replace(first, ask=Decimal("2"))])
    with pytest.raises(ValueError, match="Crossed"):
        replace(first, ask=Decimal("0.9"))
    with pytest.raises(ValueError, match="UTC"):
        replace(first, event_at=first.event_at.replace(tzinfo=None))


def test_pilot_retry_missing_resume_and_normalization(tmp_path):
    calls, waits = [], []
    second = DailyObject("GBPUSD", DAY, 1024)
    results = iter(
        [Transfer("transient", b""), Transfer("ok", payload()), Transfer("missing", b"")]
    )

    def fetch(item, *, timeout):
        assert 0 < timeout <= 900
        calls.append(item)
        return next(results)

    report = pilot(tmp_path, fetch, (OBJECT, second), sleep=waits.append)
    assert calls == [OBJECT, OBJECT, second]
    assert waits == [1.0]
    assert report == pilot(tmp_path, unexpected_fetch, (OBJECT, second))
    ticks, digest = read_verified_day(tmp_path, OBJECT, MAP)
    assert len(ticks) == 1
    assert (ticks[0].bid, ticks[0].ask, ticks[0].bid_size, ticks[0].event_at) == (
        Decimal("1.00001"),
        Decimal("1.00002"),
        Decimal("1"),
        START,
    )
    saved = json.loads((tmp_path / "pilot.json").read_bytes())
    assert saved["partitions"][OBJECT.key]["hours_without_observations"] == list(range(1, 24))
    assert saved["partitions"][second.key] == {"state": "missing"}
    assert sum(a["received"] for a in saved["attempts"]) == len(payload())
    partition = Partition("dukascopy", EURUSD.symbol, MAP.symbol, DAY)
    store = DatasetStore(tmp_path / "normalized")
    manifest = store.publish(partition, ticks, source_digests=(digest,), expected_parent=None)
    assert store.as_of(partition, manifest.version, START) == ticks
    (tmp_path / "blobs" / digest).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        read_verified_day(tmp_path, OBJECT, MAP)
    assert pilot(tmp_path, lambda *args, **kwargs: Transfer("ok", payload()), (OBJECT, second))
    assert read_verified_day(tmp_path, OBJECT, MAP) == (ticks, digest)


@pytest.mark.parametrize(
    "body",
    [b"corrupt", payload()[:-1], payload() + payload(), payload(86_400_000), payload(0, ask=1)],
)
def test_corrupt_or_crossed_archives_never_publish(tmp_path, body):
    with pytest.raises((ValueError, lzma.LZMAError)):
        pilot(tmp_path, lambda *args, **kwargs: Transfer("ok", body))
    assert json.loads((tmp_path / "pilot.json").read_bytes())["partitions"] == {}
    assert not (tmp_path / "blobs").exists()


def test_pilot_persists_budget_and_denials(tmp_path):
    item = replace(OBJECT, max_bytes=BYTE_LIMIT)
    with pytest.raises(ValueError, match="reserved transfer"):
        pilot(tmp_path / "retry", lambda *args, **kwargs: Transfer("transient", b""), (item,))
    with pytest.raises(ValueError, match="reserved transfer"):
        pilot(tmp_path / "retry", unexpected_fetch, (item,))
    with pytest.raises(PermissionError, match="uncertain"):
        pilot(tmp_path / "denial", lambda *args, **kwargs: Transfer("denied", b""))
    with pytest.raises(PermissionError, match="uncertain"):
        pilot(tmp_path / "denial", unexpected_fetch)


def test_pilot_time_and_plan_limits(tmp_path):
    elapsed = iter([0, 901])
    with pytest.raises(TimeoutError):
        pilot(tmp_path / "timeout", unexpected_fetch, monotonic=lambda: next(elapsed))
    with pytest.raises(TimeoutError):
        pilot(tmp_path / "timeout", unexpected_fetch, now=END + timedelta(minutes=15))
    for invalid in ((OBJECT, OBJECT), (replace(OBJECT, day=END.date()),), ()):
        with pytest.raises(ValueError, match="completed UTC weekday"):
            pilot(tmp_path / "plan", unexpected_fetch, invalid)
    with pytest.raises(ValueError, match="scales"):
        pilot(tmp_path / "unscaled", unexpected_fetch, (replace(OBJECT, symbol="XAUUSD"),))


def test_local_sessions_resolve_dst_without_guessing():
    zone = "America/New_York"
    with pytest.raises(ValueError, match="Nonexistent"):
        local_utc(date(2026, 3, 8), time(2, 30), zone)
    with pytest.raises(ValueError, match="Ambiguous"):
        local_utc(date(2026, 11, 1), time(1, 30), zone)
    assert local_utc(date(2026, 11, 1), time(1, 30), zone, fold=1) - local_utc(
        date(2026, 11, 1), time(1, 30), zone, fold=0
    ) == timedelta(hours=1)


@pytest.mark.parametrize("period", tuple(PERIOD_MINUTES))
def test_bars_close_on_session_boundaries(period):
    start = START + 3 * MINUTE
    session = Session(start, start + timedelta(hours=3))
    end = min(session.end, start + PERIOD_MINUTES[period] * MINUTE)
    opening = quote(minute=3)
    assert not closed_bars((opening,), session, period, "ask", end - timedelta(microseconds=1))
    (bar,) = closed_bars((opening,), session, period, "ask", end)
    assert (bar.start, bar.end, bar.open, bar.available_at) == (start, end, opening.ask, end)


def test_late_ticks_are_causal_and_empty_minutes_remain_empty():
    first = quote()
    late = replace(
        quote("late", sequence=1),
        availability="observed_receipt",
        available_at=START + 2 * MINUTE,
        bid=Decimal("1.00002"),
    )
    session = Session(START, END)
    (before,) = closed_bars((first, late), session, "M1", "bid", START + MINUTE)
    (after,) = closed_bars((first, late), session, "M1", "bid", START + 5 * MINUTE)
    assert before.tick_count == 1
    assert after.tick_count == 2 and after.close == late.bid
    assert after.available_at == START + 2 * MINUTE


def test_parquet_versions_as_of_restart_and_recovery(tmp_path):
    store = DatasetStore(tmp_path)
    first = quote()
    second = replace(
        quote("second", 1, sequence=1),
        availability="observed_receipt",
        available_at=START + 2 * MINUTE,
    )
    base = store.publish(PARTITION, [first], source_digests=(DIGEST,), expected_parent=None)
    assert base.rows == 1 and base.empty_utc_hours == tuple(range(1, 24))
    assert (
        store.publish(
            PARTITION, [first, first], source_digests=(DIGEST,), expected_parent=base.version
        )
        == base
    )
    current = DatasetStore(tmp_path)
    updated = current.append(
        PARTITION, [second], source_digest="b" * 64, expected_parent=base.version
    )
    assert updated.parent == base.version
    assert current.as_of(PARTITION, updated.version, START + MINUTE) == (first,)
    assert current.as_of(PARTITION, updated.version, END) == (first, second)
    assert current.as_of(PARTITION, base.version, END) == (first,)
    with pytest.raises(ValueError, match="Partition changed"):
        current.append(PARTITION, [second], source_digest="b" * 64, expected_parent=base.version)
    (tmp_path / "parquet" / (updated.parquet_sha256 + ".parquet")).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Parquet checksum"):
        current.as_of(PARTITION, updated.version, END)
    assert current.recover(PARTITION, base.version) == base
    assert store.current_version(PARTITION) == base.version


def test_manifest_identity_is_deterministic(tmp_path):
    first = replace(quote(), bid_size=Decimal("1.00"), size_basis="provider_quote_size")
    replay = replace(first, bid_size=Decimal("1"))
    second = quote("second", 1, sequence=10)
    left = DatasetStore(tmp_path / "left")
    right = DatasetStore(tmp_path / "right")
    a = left.publish(
        PARTITION, [first, second], source_digests=("b" * 64, DIGEST), expected_parent=None
    )
    b = right.publish(
        PARTITION, [second, replay], source_digests=(DIGEST, "b" * 64), expected_parent=None
    )
    assert a == b
    writer = left.root / "writers" / PARTITION.key
    writer.mkdir()
    with pytest.raises(ValueError, match="writer active"):
        left.recover(PARTITION, a.version)


def test_comparison_reports_exact_unmatched_and_ambiguous_times():
    left = [quote(), quote("two", 1), quote("three", 1, sequence=2), quote("four", 2)]
    right = [
        replace(
            quote(f"right-{minute}", minute),
            source="mt5",
            source_symbol="EURUSD.m",
            bid=Decimal("1"),
        )
        for minute in (0, 1, 3)
    ]
    result = compare_feeds(left, right)
    assert result.compared[0].bid_delta == Decimal("0.00001")
    assert result.ambiguous_times == (START + MINUTE,)
    assert result.left_only == (START + 2 * MINUTE,)
    assert result.right_only == (START + 3 * MINUTE,)
    assert result.compared[0].right.source_symbol == "EURUSD.m"


@pytest.mark.parametrize("wrong_stage", [None, "before", "after"])
def test_read_only_history_binding(wrong_stage):
    account = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="fixture",
        server_id="fixture",
        account_id="fixture",
    )
    binding = HistoryBinding(
        "fixture-terminal",
        SessionIdentity(
            schema_version=1, account=account, session_id="fixture-session", fencing_token=1
        ),
    )
    wrong = replace(binding, terminal_id="other-terminal")
    mapping = SymbolMapping("mt5", "EURUSD.m", EURUSD, None)
    item = HistoryQuote("fixture", 0, int(START.timestamp()) * 1_000, Decimal("1"), Decimal("2"))

    class FakeHistory:
        reads = 0

        def binding(self):
            return wrong if wrong_stage == ("after" if self.reads else "before") else binding

        def read_quotes(self, selected, symbol, start, end):
            assert (selected, symbol, start, end) == (binding, "EURUSD.m", START, END)
            self.reads += 1
            return [item]

    reader = FakeHistory()
    if wrong_stage is None:
        (tick,) = collect_history(reader, binding, mapping, START, END)
        assert (tick.source_symbol, tick.event_at, tick.bid_size) == ("EURUSD.m", START, None)
    else:
        with pytest.raises(ValueError, match=wrong_stage):
            collect_history(reader, binding, mapping, START, END)
        assert reader.reads == (wrong_stage == "after")
