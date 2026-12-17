"""Compare equivalent SQLite portfolio lookups over synthetic identities."""

import json
import platform
import sqlite3
import statistics
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter_ns


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="trishul-lookup-") as temporary:
        path = Path(temporary) / "lookup.sqlite"
        with closing(sqlite3.connect(path, autocommit=True)) as db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute("CREATE TABLE accounts (id TEXT PRIMARY KEY, portfolio_id TEXT NOT NULL)")
            keys = tuple(f"fixture-{index:03d}" for index in range(100))
            db.executemany(
                "INSERT INTO accounts VALUES (?,?)",
                (
                    (key, "shared" if index % 2 else f"portfolio-{index:03d}")
                    for index, key in enumerate(keys)
                ),
            )
            expected = tuple(
                db.execute("SELECT portfolio_id FROM accounts WHERE id=?", (key,)).fetchone()[0]
                for key in keys
            )
            placeholders = ",".join("?" for _ in keys)
            samples = {}
            for name in ("individual", "batched"):
                repetitions = []
                for _ in range(3):
                    timings = []
                    for _ in range(200):
                        db.execute("BEGIN")
                        started = perf_counter_ns()
                        if name == "individual":
                            result = tuple(
                                db.execute(
                                    "SELECT portfolio_id FROM accounts WHERE id=?", (key,)
                                ).fetchone()[0]
                                for key in keys
                            )
                        else:
                            rows = db.execute(
                                f"SELECT id,portfolio_id FROM accounts WHERE id IN ({placeholders})",
                                keys,
                            )
                            values = {str(row[0]): str(row[1]) for row in rows}
                            result = tuple(values.get(key) for key in keys)
                        timings.append(perf_counter_ns() - started)
                        db.execute("COMMIT")
                        if result != expected:
                            raise RuntimeError("Portfolio lookup parity failed")
                    repetitions.append(
                        {
                            "median_ns": int(statistics.median(timings)),
                            "max_ns": max(timings),
                            "iterations": len(timings),
                        }
                    )
                samples[name] = repetitions
            print(
                json.dumps(
                    {
                        "isolation": "non-isolated",
                        "python": platform.python_version(),
                        "sqlite": sqlite3.sqlite_version,
                        "accounts": len(keys),
                        "journal": "delete",
                        "synchronous": "extra",
                        "selects_per_iteration": {"individual": 100, "batched": 1},
                        "identical_results": True,
                        "samples": samples,
                    }
                )
            )


if __name__ == "__main__":
    main()
