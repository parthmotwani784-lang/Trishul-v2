"""Transactional DM-2 extension for module-scoped immutable versions."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from trishul.contracts.module_configuration import ModuleApproval, ModuleIntent, ModuleVersion
from trishul.contracts.types import canonical_bytes, decode_contract

_BASE_SCHEMA_VERSION = "3"
_EXTENSION_VERSION = "1"
_MIGRATION = (
    """CREATE TABLE module_versions (
        scope TEXT NOT NULL, version INTEGER NOT NULL, body BLOB NOT NULL,
        PRIMARY KEY(scope, version)
    ) STRICT""",
    """CREATE TABLE module_heads (
        scope TEXT PRIMARY KEY,
        desired INTEGER NOT NULL, applied INTEGER,
        FOREIGN KEY(scope, desired) REFERENCES module_versions(scope, version),
        FOREIGN KEY(scope, applied) REFERENCES module_versions(scope, version)
    ) STRICT""",
    """CREATE TABLE module_approvals (
        scope TEXT NOT NULL, version INTEGER NOT NULL, body BLOB NOT NULL,
        PRIMARY KEY(scope, version),
        FOREIGN KEY(scope, version) REFERENCES module_versions(scope, version)
    ) STRICT""",
    """CREATE TABLE module_intents (
        operation TEXT PRIMARY KEY, scope TEXT NOT NULL, version INTEGER NOT NULL,
        body BLOB NOT NULL, evidence TEXT,
        UNIQUE(scope, version),
        FOREIGN KEY(scope, version) REFERENCES module_versions(scope, version)
    ) STRICT""",
    """CREATE UNIQUE INDEX module_active_intent ON module_intents(scope) WHERE evidence IS NULL""",
)


class ModuleConflict(ValueError):
    """An exact shared precondition or original binding did not match."""


def _base_schema(db: sqlite3.Connection) -> None:
    if db.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchall() != [
        (_BASE_SCHEMA_VERSION,)
    ]:
        raise ValueError("Unsupported base configuration schema")


def _extension(db: sqlite3.Connection) -> str | None:
    row = db.execute("SELECT value FROM schema_meta WHERE key='module_schema_version'").fetchone()
    return str(row[0]) if row else None


class ModuleStore:
    def __init__(self, path: Path) -> None:
        self._path = path.resolve().as_uri() + "?mode=rw"
        with self.transaction(write=True, migrate=True) as db:
            version = _extension(db)
            if version is None:
                for statement in _MIGRATION:
                    db.execute(statement)
                db.execute(
                    "INSERT INTO schema_meta VALUES('module_schema_version',?)",
                    (_EXTENSION_VERSION,),
                )
            elif version != _EXTENSION_VERSION:
                raise ValueError("Unsupported module configuration schema")

    @contextmanager
    def transaction(
        self, *, write: bool = False, migrate: bool = False
    ) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, uri=True, timeout=2)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            if not write:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            _base_schema(db)
            if not migrate and _extension(db) != _EXTENSION_VERSION:
                raise ValueError("Unsupported module configuration schema")
            yield db

    @staticmethod
    def heads(db: sqlite3.Connection, scope: str) -> tuple[int, int]:
        row = db.execute(
            "SELECT desired,applied FROM module_heads WHERE scope=?", (scope,)
        ).fetchone()
        return (int(row[0]), int(row[1] or 0)) if row else (0, 0)

    @staticmethod
    def version(db: sqlite3.Connection, scope: str, version: int) -> ModuleVersion:
        row = db.execute(
            "SELECT body FROM module_versions WHERE scope=? AND version=?", (scope, version)
        ).fetchone()
        if row is None:
            raise ModuleConflict("Unknown version")
        result = decode_contract(ModuleVersion, row[0])
        if result.version != version or result.scope.key != scope:
            raise ModuleConflict("Version binding mismatch")
        return result

    @staticmethod
    def approval(db: sqlite3.Connection, scope: str, version: int) -> ModuleApproval | None:
        row = db.execute(
            "SELECT body FROM module_approvals WHERE scope=? AND version=?", (scope, version)
        ).fetchone()
        return decode_contract(ModuleApproval, row[0]) if row else None

    @staticmethod
    def intent(
        db: sqlite3.Connection, scope: str, version: int
    ) -> tuple[ModuleIntent, str | None] | None:
        row = db.execute(
            "SELECT operation,body,evidence FROM module_intents WHERE scope=? AND version=?",
            (scope, version),
        ).fetchone()
        if row is None:
            return None
        result = decode_contract(ModuleIntent, row[1])
        if (result.scope_key, result.version, result.review.operation) != (scope, version, row[0]):
            raise ModuleConflict("Intent binding mismatch")
        return result, row[2]

    @staticmethod
    def require_unheld(db: sqlite3.Connection, scope: str) -> None:
        if db.execute(
            "SELECT 1 FROM module_intents WHERE scope=? AND evidence IS NULL", (scope,)
        ).fetchone():
            raise ModuleConflict("Original application outcome unresolved")

    @staticmethod
    def insert_version(db: sqlite3.Connection, record: ModuleVersion) -> None:
        db.execute(
            "INSERT INTO module_versions VALUES(?,?,?)",
            (record.scope.key, record.version, canonical_bytes(record)),
        )
        db.execute(
            """INSERT INTO module_heads VALUES(?,?,NULL)
               ON CONFLICT(scope) DO UPDATE SET desired=excluded.desired""",
            (record.scope.key, record.version),
        )

    @staticmethod
    def insert_approval(db: sqlite3.Connection, approval: ModuleApproval) -> None:
        db.execute(
            "INSERT INTO module_approvals VALUES(?,?,?)",
            (approval.scope_key, approval.version, canonical_bytes(approval)),
        )

    @staticmethod
    def insert_intent(db: sqlite3.Connection, intent: ModuleIntent) -> None:
        db.execute(
            "INSERT INTO module_intents VALUES(?,?,?,?,NULL)",
            (intent.review.operation, intent.scope_key, intent.version, canonical_bytes(intent)),
        )

    @staticmethod
    def complete(db: sqlite3.Connection, intent: ModuleIntent, evidence: str) -> None:
        if (
            db.execute(
                "UPDATE module_intents SET evidence=? WHERE operation=? AND evidence IS NULL",
                (evidence, intent.review.operation),
            ).rowcount
            != 1
        ):
            raise ModuleConflict("Original intent changed")
        if (
            db.execute(
                "UPDATE module_heads SET applied=? WHERE scope=? AND desired=?",
                (intent.version, intent.scope_key, intent.version),
            ).rowcount
            != 1
        ):
            raise ModuleConflict("Desired version changed")
