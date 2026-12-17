"""Compare copied synthetic Guardian stores under DELETE/EXTRA and WAL/FULL."""

import argparse
import json
import os
import platform
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from copy import copy
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

from trishul.risk_authority import ledger as ledger_storage
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import UnsupportedLedger

ROOT = Path(__file__).resolve().parents[1]


class WalTrialLedger(GuardianLedger):
    """Disposable fixture subclass. Production ledger configuration stays unchanged."""

    @contextmanager
    def _connect(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        mode = "rwc" if create else "rw"
        with closing(
            sqlite3.connect(
                f"{self._uri}?mode={mode}", uri=True, autocommit=True, timeout=self._busy_ms / 1000
            )
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=FULL")
            if (
                db.execute("PRAGMA journal_mode").fetchone()[0] != "wal"
                or db.execute("PRAGMA synchronous").fetchone()[0] != 2
                or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1
            ):
                raise UnsupportedLedger("Expected WAL/FULL fixture")
            yield db


def crash_child(path: Path, mode: str, phase: str) -> None:
    db = sqlite3.connect(path, autocommit=True)
    db.execute("PRAGMA synchronous=" + ("FULL" if mode == "wal" else "EXTRA"))
    db.execute("BEGIN IMMEDIATE")
    db.execute("INSERT INTO p77_crash_probe VALUES (?)", (phase,))
    if phase == "committed":
        db.execute("COMMIT")
    os._exit(0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--path", type=Path)
    parser.add_argument("--mode", choices=("wal", "delete"), default="delete")
    parser.add_argument("--phase", choices=("committed", "uncommitted"), default="committed")
    args = parser.parse_args()
    if args.child:
        if args.path is None:
            raise ValueError("Child path required")
        crash_child(args.path, args.mode, args.phase)
        return
    bench = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
    trace = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
    sqlite3.connect = trace["connector"]
    print(
        json.dumps(
            {
                "isolation": "non-isolated",
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "system": platform.platform(),
                "description": "copied synthetic Guardian fixtures, shared 5 accounts, direct burst",
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="trishul-journal-") as folder:
        root = Path(folder)
        source = root / "seed.sqlite"
        parent, ready, books, initial, env = bench["seed"](source, 5, 0, True, "manual", False)
        fixture_at = parent._clock.now_utc()
        for mode in ("delete", "wal"):
            for repetition in range(3):
                parent._clock.at = fixture_at
                path = root / f"{mode}-{repetition}.sqlite"
                shutil.copyfile(source, path)
                with closing(sqlite3.connect(path, autocommit=True)) as db:
                    if mode == "wal":
                        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
                    db.execute("CREATE TABLE p77_crash_probe (state TEXT NOT NULL)")
                ledger = (
                    WalTrialLedger(path, parent._clock, parent.trust)
                    if mode == "wal"
                    else GuardianLedger(path, parent._clock, parent.trust)
                )
                with ledger._connect() as db:
                    pragmas = {
                        "journal_mode": db.execute("PRAGMA journal_mode").fetchone()[0],
                        "synchronous": db.execute("PRAGMA synchronous").fetchone()[0],
                        "foreign_keys": db.execute("PRAGMA foreign_keys").fetchone()[0],
                        "wal_autocheckpoint": db.execute("PRAGMA wal_autocheckpoint").fetchone()[0],
                    }
                waves = bench["exercise"](
                    ledger,
                    [copy(item) for item in ready],
                    books,
                    list(initial),
                    env,
                    trace,
                    waves=1,
                    path=path,
                    writer="direct",
                    traffic="burst",
                    maintenance=True,
                    profile=False,
                )
                trace["check_liabilities"](ledger)
                admission = env["FIXTURE"]["admission"](ready[0], initial[0][1])
                commit = ledger_storage._commit

                def lose_ack(
                    connection: sqlite3.Connection,
                    commit_function: Callable[[sqlite3.Connection], None] = commit,
                ) -> None:
                    commit_function(connection)
                    raise sqlite3.OperationalError("synthetic lost commit acknowledgement")

                with patch.object(ledger_storage, "_commit", lose_ack):
                    unknown = ledger.reserve_policy(admission)
                assert unknown.status == "unknown"
                reconciled = ledger.reconcile(admission.request)
                assert reconciled.status == "replayed" and reconciled.intent is None
                assert ledger.reserve_policy(admission).status == "replayed"
                before = perf_counter_ns()
                subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--child",
                        "--path",
                        str(path),
                        "--mode",
                        mode,
                        "--phase",
                        "uncommitted",
                    ],
                    check=True,
                    timeout=30,
                )
                subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--child",
                        "--path",
                        str(path),
                        "--mode",
                        mode,
                        "--phase",
                        "committed",
                    ],
                    check=True,
                    timeout=30,
                )
                crash_ns = perf_counter_ns() - before
                with ledger._connect() as db:
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    rows = [row[0] for row in db.execute("SELECT state FROM p77_crash_probe")]
                    assert rows == ["committed"]
                    checkpoint = (
                        tuple(db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone())
                        if mode == "wal"
                        else None
                    )
                    backup = root / f"{mode}-{repetition}-backup.sqlite"
                    with closing(sqlite3.connect(backup)) as target:
                        db.backup(target)
                    reservations = db.execute("SELECT count(*) FROM reservations").fetchone()[0]
                with closing(sqlite3.connect(backup)) as restored:
                    assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    assert (
                        restored.execute("SELECT count(*) FROM reservations").fetchone()[0]
                        == reservations
                    )
                reopened = (
                    WalTrialLedger(path, parent._clock, parent.trust)
                    if mode == "wal"
                    else GuardianLedger(path, parent._clock, parent.trust)
                )
                trace["check_liabilities"](reopened)
                print(
                    json.dumps(
                        {
                            "mode": mode,
                            "repetition": repetition + 1,
                            "pragmas": pragmas,
                            "waves": waves,
                            "crash_and_restart_ns": crash_ns,
                            "checkpoint": checkpoint,
                            "db_bytes": path.stat().st_size,
                            "wal_bytes_after_checkpoint": (
                                path.with_name(path.name + "-wal").stat().st_size
                                if path.with_name(path.name + "-wal").exists()
                                else 0
                            ),
                            "backup_bytes": backup.stat().st_size,
                            "unknown_commit": unknown.status,
                            "reconciled_commit": reconciled.status,
                            "replayed_intent": reconciled.intent is not None,
                            "uncommitted_probe_rolled_back": True,
                            "committed_probe_recovered": True,
                            "restored_reservations": reservations,
                            "liabilities_checked": True,
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    main()
