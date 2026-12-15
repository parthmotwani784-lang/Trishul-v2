"""Local validation journal with immutable identities and one-shot holdouts."""

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path


class ValidationRegistry:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS datasets (
                    digest TEXT PRIMARY KEY, manifest BLOB NOT NULL,
                    partition TEXT NOT NULL CHECK(partition IN ('research','validation','holdout'))
                );
                CREATE TABLE IF NOT EXISTS strategies (
                    digest TEXT PRIMARY KEY, config BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY, dataset TEXT NOT NULL REFERENCES datasets(digest),
                    strategy TEXT NOT NULL REFERENCES strategies(digest),
                    status TEXT NOT NULL CHECK(status IN ('started','completed')),
                    result_digest TEXT,
                    UNIQUE(dataset, strategy)
                );
                CREATE TRIGGER IF NOT EXISTS datasets_no_update BEFORE UPDATE ON datasets
                BEGIN SELECT RAISE(ABORT, 'immutable dataset'); END;
                CREATE TRIGGER IF NOT EXISTS datasets_no_delete BEFORE DELETE ON datasets
                BEGIN SELECT RAISE(ABORT, 'immutable dataset'); END;
                CREATE TRIGGER IF NOT EXISTS strategies_no_update BEFORE UPDATE ON strategies
                BEGIN SELECT RAISE(ABORT, 'immutable strategy'); END;
                CREATE TRIGGER IF NOT EXISTS strategies_no_delete BEFORE DELETE ON strategies
                BEGIN SELECT RAISE(ABORT, 'immutable strategy'); END;
            """)

    @staticmethod
    def digest(value: bytes) -> str:
        return hashlib.sha256(value).hexdigest()

    def register_dataset(self, manifest: bytes, partition: str):
        digest = self.digest(manifest)
        with closing(sqlite3.connect(self.path)) as db, db:
            previous = db.execute(
                "SELECT manifest,partition FROM datasets WHERE digest=?", (digest,)
            ).fetchone()
            if previous is not None and previous != (manifest, partition):
                raise ValueError("dataset identity conflict")
            db.execute(
                "INSERT OR IGNORE INTO datasets VALUES(?,?,?)", (digest, manifest, partition)
            )
        return digest

    def register_strategy(self, config: bytes):
        digest = self.digest(config)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO strategies VALUES(?,?)", (digest, config))
        return digest

    def view(self, dataset: str, *, consumer: str):
        if consumer not in {"vishnu", "screening", "validation"}:
            raise PermissionError("unknown consumer")
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT manifest,partition FROM datasets WHERE digest=?", (dataset,)
            ).fetchone()
            if row is None:
                raise ValueError("unknown dataset")
            if row[1] == "holdout":
                raise PermissionError("holdout requires sealed validation attempt")
            return row[0]

    def begin_holdout(self, dataset: str, strategy: str):
        """Consume the dataset globally before evaluating; failures remain consumed."""
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT partition FROM datasets WHERE digest=?", (dataset,)).fetchone()
            exists = db.execute("SELECT 1 FROM strategies WHERE digest=?", (strategy,)).fetchone()
            consumed = db.execute("SELECT 1 FROM attempts WHERE dataset=?", (dataset,)).fetchone()
            if row != ("holdout",) or exists is None or consumed:
                db.rollback()
                raise PermissionError("holdout unavailable, unregistered or already consumed")
            cursor = db.execute(
                "INSERT INTO attempts(dataset,strategy,status) VALUES(?,?,'started')",
                (dataset, strategy),
            )
            db.commit()
            return cursor.lastrowid

    def finish(self, attempt: int, result: bytes):
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute(
                "UPDATE attempts SET status='completed',result_digest=? WHERE id=? AND status='started'",
                (self.digest(result), attempt),
            )
            if changed.rowcount != 1:
                raise ValueError("attempt not available")
