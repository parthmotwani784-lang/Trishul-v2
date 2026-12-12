import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

import pytest

from trishul.data_factory import histdata
from trishul.data_factory.files import file_sha256
from trishul.data_factory.histdata import (
    Archive,
    import_downloads,
    import_window,
    utc_stamp,
    validate_day,
)
from trishul.data_factory.store import DatasetStore, Partition

JAN1 = date(2021, 1, 1)
JAN2 = date(2021, 1, 2)
JAN3 = date(2021, 1, 3)
DEC = date(2020, 12, 1)
PARTITION = Partition("histdata", "XAUUSD", "XAUUSD", JAN1)


def make_archive(root: Path, month: date, data: bytes, *, extra: str | None = None) -> Archive:
    path = root / f"{month:%Y%m}.zip"
    with ZipFile(path, "w", compression=ZIP_STORED) as target:
        target.writestr(f"DAT_ASCII_XAUUSD_T_{month:%Y%m}.csv", data)
        if extra:
            target.writestr(extra, b"unexpected")
    return Archive(month, path, file_sha256(path))


def test_fixed_est_does_not_follow_dst():
    assert utc_stamp(b"20210701 000000123") == datetime(2021, 7, 1, 5, 0, 0, 123000, UTC)
    assert utc_stamp(b"20201231 190000000") == datetime(2021, 1, 1, tzinfo=UTC)


def test_boundary_requires_both_months_and_checkpoints_empty_days(tmp_path):
    dec = make_archive(
        tmp_path,
        DEC,
        b"20201231 190000000,1900.000001,1900.000002,0\n",
    )
    jan = make_archive(
        tmp_path,
        JAN1,
        b"20210101 000000000,1901,1901.1,0\n"
        b"20210101 000000000,1901,1901.2,0\n"
        b"20210101 000000000,1901,1901.1,0\n",
    )
    store = DatasetStore(tmp_path / "store")
    partial = import_window(store, [jan], JAN1, JAN3)
    assert partial["missing_source_months"] == {"2021-01-01": ["2020-12"]}
    assert partial["days_without_observations"] == ["2021-01-02"]
    assert store.current_version(PARTITION) is None
    report = import_window(store, [jan, dec], JAN1, JAN3)
    day = report["published"]["2021-01-01"]
    assert day["rows"] == 4
    assert day["same_timestamp_rows"] == 2
    assert day["repeated_same_timestamp_quotes"] == 1
    assert day["gaps_over_60_seconds"] == 1
    assert day["min_spread"] == "0.000001"
    assert day["sources"] == sorted([dec.sha256, jan.sha256])
    assert import_window(store, [dec, jan], JAN1, JAN3) == report
    metrics, candles = validate_day(store, JAN1)
    assert len(candles) == 14
    assert metrics["noon_query_rows"] == 4
    assert candles["D1:bid"][0].open == Decimal("1900.000001")
    assert candles["D1:ask"][0].high == Decimal("1901.2")


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"20210102 000000000,1901,1900,0\n", "crossed"),
        (b"20210102 000000000,nan,1901,0\n", "Malformed"),
        (b"20210102 000000000,1901,1902,-1\n", "Malformed"),
        (b"20210102 000000000,0,1,0\n", "Nonpositive"),
        (b"20210202 000000000,1901,1902,0\n", "timestamp"),
        (b"20210102 00000000,1901,1902,0\n", "timestamp"),
        (b"20210102 000001000,1901,1902,0\n20210102 000000000,1901,1902,0\n", "Out-of-order"),
        (b"x" * 256 + b"\n", "Oversized"),
    ],
)
def test_bad_records_fail_before_publishing_the_day(tmp_path, data, message):
    jan = make_archive(tmp_path, JAN1, data)
    store = DatasetStore(tmp_path / "store")
    with pytest.raises(ValueError, match=message):
        import_window(store, [jan], JAN2, JAN3)
    assert not (store.root / ".histdata-importing").exists()
    assert store.current_version(Partition("histdata", "XAUUSD", "XAUUSD", JAN2)) is None


def test_archive_crc_and_paths_fail_closed(tmp_path):
    archive = make_archive(tmp_path, JAN1, b"20210102 000000000,1901,1902,0\n", extra="../outside")
    store = DatasetStore(tmp_path / "store")
    with pytest.raises(ValueError, match="ZIP member"):
        import_window(store, [archive], JAN2, JAN3)
    assert not (tmp_path.parent / "outside").exists()
    archive = make_archive(tmp_path, JAN1, b"20210102 000000000,1901,1902,0\n")
    archive.path.write_bytes(archive.path.read_bytes().replace(b"1901,1902", b"1901,1903"))
    with pytest.raises(ValueError, match="SHA-256"):
        import_window(store, [archive], JAN2, JAN3)
    recataloged = Archive(archive.month, archive.path, file_sha256(archive.path))
    with pytest.raises(ValueError, match="CRC"):
        import_window(store, [recataloged], JAN2, JAN3)


def test_incremental_revision_and_stale_checkpoint_recover(tmp_path):
    dec = make_archive(tmp_path, DEC, b"20201231 200000000,1900,1900.1,0\n")
    jan = make_archive(tmp_path, JAN1, b"20210101 010000000,1901,1901.1,0\n")
    store = DatasetStore(tmp_path / "store")
    import_window(store, [dec, jan], JAN1, JAN2)
    original = store.current_version(PARTITION)
    jan = make_archive(tmp_path, JAN1, b"20210101 010000000,1901,1901.2,0\n")
    updated = import_window(store, [dec, jan], JAN1, JAN2)["published"]["2021-01-01"]
    assert store.verified_manifest(PARTITION, updated["version"]).parent == original
    assert store.recover(PARTITION, original).rows == 2
    renewed = import_window(store, [dec, jan], JAN1, JAN2)
    assert renewed["published"]["2021-01-01"] == updated
    path = store.root / "histdata-checkpoints" / "2021-01-01.json"
    checkpoint = json.loads(path.read_bytes())
    checkpoint["rows"] = 999
    path.write_text(json.dumps(checkpoint), encoding="utf-8")
    with pytest.raises(ValueError, match="checkpoint"):
        import_window(store, [dec, jan], JAN1, JAN2)


def test_manual_download_detection_updates_coverage_and_skips_published_days(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    dec = make_archive(tmp_path, DEC, b"20201231 190000000,1900,1901,0\n")
    dec.path.replace(inbox / "HISTDATA_COM_ASCII_XAUUSD_T202012.zip")
    (inbox / "HISTDATA_COM_ASCII_XAUUSD_T_202101.zip.crdownload").touch()
    first = import_downloads(tmp_path, JAN1, JAN3)
    assert first["missing_archive_months"] == ["2021-01"]
    assert first["published"] == {}
    jan = make_archive(
        tmp_path, JAN1, b"20210101 000000000,1900,1901,0\n20210102 000000000,1901,1902,0\n"
    )
    finished = inbox / "HISTDATA_COM_ASCII_XAUUSD_T_202101.zip"
    jan.path.replace(finished)
    (inbox / "HISTDATA_COM_ASCII_XAUUSD_T_202101 (1).zip").write_bytes(finished.read_bytes())
    second = import_downloads(tmp_path, JAN1, JAN3)
    assert second["missing_archive_months"] == []
    assert list(second["published"]) == ["2021-01-01", "2021-01-02"]
    assert (tmp_path / "store" / "coverage-2021-01-01-2021-01-03.json").is_file()

    def do_not_parse(*args, **kwargs):
        pytest.fail("Already imported archives must not be reprocessed")

    monkeypatch.setattr(histdata, "read_quotes", do_not_parse)
    assert import_downloads(tmp_path, JAN1, JAN3) == second
    (inbox / "HISTDATA_COM_ASCII_XAUUSD_T_202101 (1).zip").write_bytes(b"different")
    with pytest.raises(ValueError, match="Conflicting copies"):
        import_downloads(tmp_path, JAN1, JAN3)


def test_changed_manual_archive_cannot_replace_verified_catalog(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    archive = make_archive(tmp_path, JAN1, b"20210102 000000000,1900,1901,0\n")
    path = archive.path.replace(inbox / "HISTDATA_COM_ASCII_XAUUSD_T_202101.zip")
    import_downloads(tmp_path, JAN2, JAN3)
    replacement = make_archive(tmp_path, JAN1, b"20210102 000000000,1900,1902,0\n")
    replacement.path.replace(path)
    with pytest.raises(ValueError, match="SHA-256"):
        import_downloads(tmp_path, JAN2, JAN3)
