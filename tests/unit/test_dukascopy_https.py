import json
import lzma
import runpy
import struct
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from trishul.data_factory.calendar import Session, closed_bars
from trishul.data_factory.dukascopy import (
    BYTE_LIMIT,
    DUKASCOPY,
    DailyObject,
    HourlyObject,
    Transfer,
    hourly_coverage,
    read_verified_hour,
    run_pilot,
)
from trishul.data_factory.store import DatasetStore, Partition
from trishul.data_factory.ticks import normalize_quotes, resolve_symbol

DAY = date(2026, 1, 5)
START = datetime(2026, 1, 5, tzinfo=UTC)
END = START + timedelta(days=1)
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "dukascopy_pilot.py"
PLAN = tuple(HourlyObject("EURUSD", DAY, 1024, hour) for hour in range(24))
MAP = resolve_symbol(DUKASCOPY, "dukascopy", "EURUSD")


def sample(offset=0):
    return lzma.compress(
        struct.pack(">IIIff", offset, 100003, 100001, 2.0, 1.0)
        + struct.pack(">IIIff", offset, 100004, 100002, 3.0, 1.0)
    )


def pilot(root, fetch, plan=PLAN, *, clock=lambda: 0):
    return run_pilot(root, plan, fetch, now=lambda: END, monotonic=clock, sleep=lambda _: None)


def unexpected(*args, **kwargs):
    pytest.fail("Unexpected transport call")


def test_hourly_utc_offsets_gaps_and_parquet_handoff(tmp_path):
    calls = []

    def fetch(item, *, timeout):
        calls.append(item.hour)
        return Transfer("ok", sample()) if item.hour in {0, 7, 22} else Transfer("missing", b"")

    assert PLAN[7].key == "EURUSD/2026/00/05/07h_ticks.bi5"
    report = pilot(tmp_path, fetch)
    assert calls == list(range(24))
    assert pilot(tmp_path, unexpected) == report
    coverage = hourly_coverage(tmp_path, "EURUSD", DAY)
    assert coverage == {
        "verified": [0, 7, 22],
        "missing": [hour for hour in range(24) if hour not in {0, 7, 22}],
        "unresolved": [],
    }
    assert 6 in coverage["missing"] and 23 in coverage["missing"]
    ticks0, digest0 = read_verified_hour(tmp_path, PLAN[0], MAP)
    ticks7, digest7 = read_verified_hour(tmp_path, PLAN[7], MAP)
    assert ticks7[0].event_at == START + timedelta(hours=7)
    assert ticks7[0].bid == Decimal("1.00001")
    assert ticks0[0].tick_id != ticks7[0].tick_id
    assert len(normalize_quotes((*ticks0, *ticks7, *ticks7))) == 4
    with pytest.raises(ValueError, match="Conflicting"):
        normalize_quotes([ticks7[0], replace(ticks7[0], ask=Decimal("1.5"))])
    partition = Partition("dukascopy", "EURUSD", "EURUSD", DAY)
    store = DatasetStore(tmp_path / "normalized")
    manifest = store.publish(
        partition, (*ticks0, *ticks7), source_digests=(digest0, digest7), expected_parent=None
    )
    cutoff = START + timedelta(hours=7)
    selected = store.as_of(partition, manifest.version, cutoff)
    bars = closed_bars(selected, Session(START, END), "H1", "ask", cutoff)
    assert [(bar.start, bar.tick_count) for bar in bars] == [(START, 2)]


def test_hourly_rejects_out_of_hour_record_and_preserves_unattempted(tmp_path):
    def fetch(item, *, timeout):
        return Transfer("missing", b"") if item.hour == 0 else Transfer("ok", sample(3_600_000))

    with pytest.raises(ValueError, match="outside"):
        pilot(tmp_path, fetch)
    assert hourly_coverage(tmp_path, "EURUSD", DAY) == {
        "verified": [],
        "missing": [0],
        "unresolved": list(range(1, 24)),
    }
    with pytest.raises(ValueError, match="no verified"):
        read_verified_hour(tmp_path, PLAN[1], MAP)


def test_hourly_plan_rejects_incomplete_duplicate_and_mixed_partitions(tmp_path):
    for plan in (
        PLAN[:-1],
        (*PLAN[:-1], PLAN[22]),
        (*PLAN, DailyObject("EURUSD", DAY, 1024)),
        (*PLAN[:-1], replace(PLAN[-1], day=DAY - timedelta(days=3))),
    ):
        with pytest.raises(ValueError, match="completed UTC"):
            pilot(tmp_path, unexpected, plan)
    assert not (tmp_path / "pilot.json").exists()


def test_hourly_shared_budget_persists_on_retry_and_route_change(tmp_path):
    # One retry exhausts the global budget before the final object can start.
    base = BYTE_LIMIT // 24
    plan = tuple(
        replace(item, max_bytes=base + (BYTE_LIMIT % 24 if item.hour == 23 else 0)) for item in PLAN
    )
    calls = []

    def fetch(item, *, timeout):
        calls.append(item.hour)
        return Transfer("transient" if len(calls) == 1 else "missing", b"")

    with pytest.raises(ValueError, match="reserved transfer"):
        pilot(tmp_path, fetch, plan)
    assert calls[:2] == [0, 0]
    assert hourly_coverage(tmp_path, "EURUSD", DAY)["unresolved"] == [23]
    with pytest.raises(ValueError, match="reserved transfer"):
        pilot(tmp_path, unexpected, plan)
    with pytest.raises(ValueError, match="exact persisted"):
        pilot(tmp_path, unexpected, (DailyObject("EURUSD", DAY, 1024),))


def test_default_private_plan_requires_https_rights_and_scale_without_aws():
    prepare = runpy.run_path(str(SCRIPT))["prepare_plan"]
    data = {
        "confirmed_use_rights_reference": "fixture",
        "confirmed_attribution_reference": "fixture",
        "confirmed_instrument_date_coverage_reference": "fixture",
        "confirmed_https_access_reference": "fixture",
        "objects": [
            {
                "symbol": "EURUSD",
                "day": DAY.isoformat(),
                "max_hour_bytes": 1024,
                "verified_price_digits": 5,
                "scale_reference": "fixture",
            }
        ],
    }
    items, urls, scales = prepare(data, requester_pays=False)
    assert tuple(items) == PLAN and scales == {"EURUSD": 5}
    assert (
        urls[PLAN[7].key]
        == "https://datafeed.dukascopy.com/datafeed/EURUSD/2026/00/05/07h_ticks.bi5"
    )
    with pytest.raises(ValueError, match="evidence"):
        prepare(data, requester_pays=True)
    with pytest.raises(ValueError, match="evidence"):
        prepare({**data, "confirmed_https_access_reference": " "}, requester_pays=False)
    with pytest.raises(ValueError, match="scale"):
        prepare(
            {**data, "objects": [{**data["objects"][0], "scale_reference": ""}]},
            requester_pays=False,
        )


@pytest.mark.parametrize(
    ("code", "curl_exit", "body", "status"),
    [
        (200, 0, b"valid-shape", "ok"),
        (200, 0, b"", "denied"),
        (200, 63, b"", "over-limit"),
        (404, 22, b"", "missing"),
        (500, 22, b"", "transient"),
        (503, 22, b"", "denied"),
        (429, 22, b"", "denied"),
        (403, 22, b"", "denied"),
        (302, 0, b"", "denied"),
    ],
)
def test_https_transport_classifies_response_without_redirects_or_aws(
    tmp_path, monkeypatch, code, curl_exit, body, status
):
    fetch = runpy.run_path(str(SCRIPT))["curl_fetch"]
    monkeypatch.setitem(fetch.__globals__, "PRIVATE", tmp_path)
    url = "https://datafeed.dukascopy.com/datafeed/" + PLAN[0].key

    def execute(argv, **options):
        assert argv[:2] == ["curl", "--disable"]
        assert not any(flag in argv for flag in ("--location", "--header", "--insecure", "--retry"))
        assert argv[argv.index("--max-filesize") + 1] == "1024"
        assert options["timeout"] == 2
        assert options["input"] == f'url = "{url}"\n'
        Path(argv[argv.index("--output") + 1]).write_bytes(body)
        return subprocess.CompletedProcess(argv, curl_exit, str(code), "private diagnostic")

    monkeypatch.setattr(subprocess, "run", execute)
    assert fetch("curl", url, PLAN[0], 2).status == status


def test_over_limit_stops_and_reports_unknown_response_size(tmp_path):
    with pytest.raises(ValueError, match="response cap"):
        pilot(tmp_path, lambda *args, **kwargs: Transfer("over-limit", b""))
    last = json.loads((tmp_path / "pilot.json").read_bytes())["attempts"][-1]
    assert (last["result"], last["received"]) == ("over-limit", None)
    with pytest.raises(PermissionError, match="provider limits"):
        pilot(tmp_path, unexpected)
