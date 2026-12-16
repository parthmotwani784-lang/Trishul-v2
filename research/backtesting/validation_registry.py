"""Local validation journal with immutable identities and one-shot holdouts."""

import hashlib
import json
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
                CREATE TABLE IF NOT EXISTS source_identity (
                    dataset TEXT PRIMARY KEY REFERENCES datasets(digest),
                    source_digest TEXT NOT NULL,
                    partition TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS source_identity_digest ON source_identity(source_digest);
                CREATE TRIGGER IF NOT EXISTS source_identity_no_update BEFORE UPDATE ON source_identity
                BEGIN SELECT RAISE(ABORT, 'immutable source identity'); END;
                CREATE TRIGGER IF NOT EXISTS source_identity_no_delete BEFORE DELETE ON source_identity
                BEGIN SELECT RAISE(ABORT, 'immutable source identity'); END;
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

    @classmethod
    def holdout_manifest(cls, dataset: str, lineage: str, source_bytes: bytes) -> bytes:
        """Canonical synthetic identity; caller still controls source bytes and lineage."""
        if not dataset or not lineage or not isinstance(source_bytes, bytes):
            raise ValueError("dataset, lineage and source bytes required")
        return json.dumps({"dataset": dataset, "lineage": lineage,
                           "partition": "holdout", "source_digest": cls.digest(source_bytes)},
                          sort_keys=True, separators=(",", ":")).encode()

    def register_dataset(self, manifest: bytes, partition: str, *, source_bytes: bytes | None = None):
        """Bind a synthetic source byte hash when available, independently of its name."""
        if partition == "holdout":
            if source_bytes is None:
                raise ValueError("holdout source bytes are mandatory")
            try:
                decoded = json.loads(manifest)
                expected = self.holdout_manifest(decoded["dataset"], decoded["lineage"],
                                                 source_bytes)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("invalid canonical holdout manifest") from exc
            if expected != manifest:
                raise ValueError("noncanonical or mismatched holdout manifest")
        digest = self.digest(manifest)
        source_digest = self.digest(source_bytes) if source_bytes is not None else None
        with closing(sqlite3.connect(self.path)) as db, db:
            previous = db.execute(
                "SELECT manifest,partition FROM datasets WHERE digest=?", (digest,)
            ).fetchone()
            if previous is not None and previous != (manifest, partition):
                raise ValueError("dataset identity conflict")
            db.execute(
                "INSERT OR IGNORE INTO datasets VALUES(?,?,?)", (digest, manifest, partition)
            )
            if source_digest is not None:
                classifications = db.execute(
                    "SELECT DISTINCT partition FROM source_identity WHERE source_digest=?",
                    (source_digest,),
                ).fetchall()
                if classifications and any(row[0] != partition for row in classifications):
                    raise PermissionError("same source cannot change partition")
                previous_source = db.execute(
                    "SELECT source_digest,partition FROM source_identity WHERE dataset=?", (digest,)
                ).fetchone()
                if previous_source is not None and previous_source != (source_digest, partition):
                    raise ValueError("source identity conflict")
                db.execute("INSERT OR IGNORE INTO source_identity VALUES(?,?,?)",
                           (digest, source_digest, partition))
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
            source = db.execute("SELECT source_digest FROM source_identity WHERE dataset=?",
                                (dataset,)).fetchone()
            if source is not None:
                consumed = consumed or db.execute("""
                    SELECT 1 FROM attempts a JOIN source_identity s ON s.dataset=a.dataset
                    WHERE s.source_digest=? LIMIT 1
                """, source).fetchone()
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
