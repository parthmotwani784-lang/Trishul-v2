"""Durable credential metadata and operation persistence.

Non-secret credential metadata and operation state are persisted through
SQLite-backed stores so that credential lifecycle state survives process
restart.  The synthetic provider continues to hold secrets in test memory
only; metadata and operation records are durable.

These stores are shared infrastructure consumable by SHIVA, BRAHMA,
Notifications and future authorized modules without importing the dashboard
frontend or management HTTP service.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from typing import Literal, Protocol, runtime_checkable

from trishul.contracts.credential import (
    CredentialMetadata,
    CredentialPurpose,
    CredentialRef,
    CredentialVersion,
    Identifier,
)
from trishul.contracts.types import Contract, Digest, UtcTime


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(value: UtcTime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# Durable operation record
# ---------------------------------------------------------------------------


class CredentialOperationRecord(Contract):
    """Immutable durable record of a credential operation."""

    schema_version: Literal[1] = 1
    operation_id: Identifier
    kind: str  # "write", "replace", "rotate", "revoke", "verify"
    ref: CredentialRef | None = None
    new_ref: CredentialRef | None = None  # replacement reference for rotate operations
    account_key: Identifier
    purpose: CredentialPurpose | None = None
    status: str  # "staged", "provider_failed", "unavailable", "success", "uncertain", "rejected", "confirmed", "rolled_back"
    rotation_phase: str | None = (
        None  # "staged", "confirming", "confirmed", "rolled_back" for rotate operations
    )
    version: CredentialVersion | None = None
    created_at: UtcTime
    updated_at: UtcTime
    payload_digest: Digest | None = None
    error_reason: str | None = None

    @property
    def is_terminal(self) -> bool:
        return self.status in {"success", "rejected", "rolled_back", "confirmed"}

    @property
    def is_rotation(self) -> bool:
        return self.kind == "rotate"


# ---------------------------------------------------------------------------
# Durable metadata store protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class CredentialMetadataStore(Protocol):
    """Durable non-secret credential metadata store.

    Implementations persist CredentialMetadata so that credential lifecycle
    state survives process restart.  Secrets are never stored here.
    """

    def get(self, *, ref: CredentialRef) -> CredentialMetadata | None: ...
    def put(self, *, metadata: CredentialMetadata) -> None: ...
    def delete(self, *, ref: CredentialRef) -> bool: ...
    def all_for_account(self, *, account_key: Identifier) -> list[CredentialMetadata]: ...
    def record_operation(self, *, record: CredentialOperationRecord) -> None: ...
    def get_operation(self, *, operation_id: Identifier) -> CredentialOperationRecord | None: ...
    def update_operation(
        self,
        *,
        operation_id: Identifier,
        status: str,
        error_reason: str | None = None,
        rotation_phase: str | None = None,
    ) -> None: ...
    def list_operations(
        self,
        *,
        account_key: Identifier | None = None,
        kind: str | None = None,
        status: str | None = None,
    ) -> list[CredentialOperationRecord]: ...
    def close(self) -> None: ...
    def claim_confirmation(self, *, operation_id: Identifier) -> bool: ...


# ---------------------------------------------------------------------------
# SQLite implementation of the durable metadata store
# ---------------------------------------------------------------------------


class SQLiteCredentialMetadataStore:
    """SQLite-backed durable credential metadata and operation store.

    Uses a disposable file-backed database by default.  All mutations are
    transactional.  Schema migrations are atomic (schema change and version
    publication in the same transaction).

    Schema history:
    * Version 1: credential_metadata, credential_operations (without the
      rotation replant fields), credential_schema_meta.
    * Version 2: credential_operations gains new_ref and rotation_phase so an
      interrupted rotation can be reconstructed from the durable store after
      process restart (Correction 1).
    """

    SCHEMA_VERSION = 3

    _SCHEMA_V1 = """
    CREATE TABLE IF NOT EXISTS credential_metadata (
        ref TEXT PRIMARY KEY,
        purpose TEXT NOT NULL,
        provider TEXT NOT NULL,
        account_key TEXT NOT NULL,
        created_at TEXT NOT NULL,
        rotated_at TEXT,
        revoked_at TEXT,
        version INTEGER NOT NULL,
        authorization_scope TEXT NOT NULL DEFAULT '[]',
        notes TEXT
    );

    CREATE TABLE IF NOT EXISTS credential_operations (
        operation_id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        ref TEXT,
        account_key TEXT NOT NULL,
        purpose TEXT,
        status TEXT NOT NULL,
        version INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        payload_digest TEXT,
        error_reason TEXT
    );

    CREATE TABLE IF NOT EXISTS credential_schema_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );

    CREATE INDEX IF NOT EXISTS idx_credential_metadata_account
        ON credential_metadata(account_key);
    CREATE INDEX IF NOT EXISTS idx_credential_operations_account
        ON credential_operations(account_key);
    CREATE INDEX IF NOT EXISTS idx_credential_operations_status
        ON credential_operations(status);
    """

    _MIGRATION_TO_V2 = """
    ALTER TABLE credential_operations ADD COLUMN new_ref TEXT;
    ALTER TABLE credential_operations ADD COLUMN rotation_phase TEXT;
    """

    _SCHEMA = _SCHEMA_V1 + _MIGRATION_TO_V2

    _MIGRATION_TO_V3 = """
    CREATE TABLE credential_mutation_claims (ref TEXT PRIMARY KEY, operation_id TEXT NOT NULL);
    INSERT INTO credential_mutation_claims (ref, operation_id)
        SELECT ref, operation_id FROM credential_operations
        WHERE kind IN ('rotate', 'replace', 'revoke') AND ref IS NOT NULL
        AND status NOT IN ('success', 'confirmed', 'rejected', 'rolled_back');
    INSERT INTO credential_mutation_claims (ref, operation_id)
        SELECT new_ref, operation_id FROM credential_operations
        WHERE kind = 'rotate' AND new_ref IS NOT NULL
        AND status NOT IN ('success', 'confirmed', 'rejected', 'rolled_back');
    """
    _MIGRATIONS: list[tuple[int, str]] = [
        (1, _SCHEMA_V1),
        (2, _MIGRATION_TO_V2),
        (3, _MIGRATION_TO_V3),
    ]

    def __init__(self, *, database_path: str | None = None) -> None:
        import tempfile

        if database_path is None:
            database_path = tempfile.mktemp(suffix=".db", prefix="trishul-credential-")
        self._database_path = database_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(database_path, isolation_level=None, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._initialize_schema()

    def _initialize_schema(self) -> None:
        with self._lock:
            # Base tables first (CREATE TABLE IF NOT EXISTS is safe on existing
            # databases), then run migrations so an older database is upgraded
            # in place instead of failing on duplicate columns.
            self._conn.executescript(self._SCHEMA_V1)
            self.migrate(target_version=self.SCHEMA_VERSION)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def migrate(self, target_version: int = SCHEMA_VERSION) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM credential_schema_meta WHERE key = ?", ("schema_version",)
            ).fetchone()
            current = int(row["value"]) if row else 0
            if current >= target_version:
                return current
            pending = [(v, s) for v, s in self._MIGRATIONS if current < v <= target_version]
            if not pending:
                return current
            for version, sql in pending:
                # Split multi-statement SQL into individual executes so that
                # DDL and version publication run in a single atomic transaction.
                # executescript is NOT used because it implicitly commits.
                statements = [s.strip() for s in sql.split(";") if s.strip()]
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    for statement in statements:
                        self._conn.execute(statement)
                    self._conn.execute(
                        "INSERT OR REPLACE INTO credential_schema_meta (key, value) VALUES (?, ?)",
                        ("schema_version", str(version)),
                    )
                    self._conn.execute("COMMIT")
                except BaseException:
                    try:
                        self._conn.execute("ROLLBACK")
                    except sqlite3.OperationalError:
                        pass
                    raise
            return target_version

    # -- metadata -----------------------------------------------------------

    def get(self, *, ref: CredentialRef) -> CredentialMetadata | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM credential_metadata WHERE ref = ?", (str(ref),)
            ).fetchone()
            if row is None:
                return None
            return self._row_to_metadata(row)

    def put(self, *, metadata: CredentialMetadata) -> None:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    """
                    INSERT INTO credential_metadata
                    (ref, purpose, provider, account_key, created_at, rotated_at,
                     revoked_at, version, authorization_scope, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(ref) DO UPDATE SET
                        purpose = excluded.purpose,
                        provider = excluded.provider,
                        account_key = excluded.account_key,
                        created_at = excluded.created_at,
                        rotated_at = excluded.rotated_at,
                        revoked_at = excluded.revoked_at,
                        version = excluded.version,
                        authorization_scope = excluded.authorization_scope,
                        notes = excluded.notes
                    """,
                    (
                        str(metadata.ref),
                        metadata.purpose,
                        metadata.provider,
                        metadata.account_key,
                        _iso(metadata.created_at),
                        _iso(metadata.rotated_at) if metadata.rotated_at else None,
                        _iso(metadata.revoked_at) if metadata.revoked_at else None,
                        metadata.version,
                        json.dumps(list(metadata.authorization_scope), sort_keys=True),
                        metadata.notes,
                    ),
                )
                self._conn.execute("COMMIT")
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.OperationalError:
                    pass
                raise

    def delete(self, *, ref: CredentialRef) -> bool:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = self._conn.execute(
                    "DELETE FROM credential_metadata WHERE ref = ?", (str(ref),)
                )
                self._conn.execute("COMMIT")
                return cursor.rowcount > 0
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.OperationalError:
                    pass
                raise

    def all_for_account(self, *, account_key: Identifier) -> list[CredentialMetadata]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM credential_metadata WHERE account_key = ? ORDER BY created_at",
                (str(account_key),),
            ).fetchall()
            return [self._row_to_metadata(row) for row in rows]

    # -- operation log ------------------------------------------------------

    def record_operation(self, *, record: CredentialOperationRecord) -> None:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                if record.kind in {"rotate", "replace", "revoke"}:
                    current = self.get(ref=record.ref) if record.ref is not None else None
                    if (
                        current is None
                        or current.is_revoked
                        or current.account_key != record.account_key
                    ):
                        raise ValueError("credential metadata no longer permits this mutation")
                    for ref in (record.ref, record.new_ref):
                        if ref is not None:
                            self._conn.execute(
                                "INSERT INTO credential_mutation_claims (ref, operation_id) VALUES (?, ?)",
                                (str(ref), str(record.operation_id)),
                            )
                self._conn.execute(
                    """
                    INSERT INTO credential_operations
                    (operation_id, kind, ref, new_ref, account_key, purpose, status,
                     rotation_phase, version, created_at, updated_at, payload_digest,
                     error_reason)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(record.operation_id),
                        record.kind,
                        str(record.ref) if record.ref else None,
                        str(record.new_ref) if record.new_ref else None,
                        str(record.account_key),
                        record.purpose,
                        record.status,
                        record.rotation_phase,
                        record.version,
                        _iso(record.created_at),
                        _iso(record.updated_at),
                        record.payload_digest,
                        record.error_reason,
                    ),
                )
                self._conn.execute("COMMIT")
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.OperationalError:
                    pass
                raise

    def get_operation(self, *, operation_id: Identifier) -> CredentialOperationRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM credential_operations WHERE operation_id = ?", (str(operation_id),)
            ).fetchone()
            if row is None:
                return None
            return self._row_to_operation(row)

    def update_operation(
        self,
        *,
        operation_id: Identifier,
        status: str,
        error_reason: str | None = None,
        rotation_phase: str | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                # rotation_phase is only replaced when explicitly supplied so
                # callers that do not track a phase leave the durable value
                # untouched.
                self._conn.execute(
                    """
                    UPDATE credential_operations
                    SET status = ?, updated_at = ?, error_reason = ?,
                        rotation_phase = COALESCE(?, rotation_phase)
                    WHERE operation_id = ?
                    """,
                    (status, _iso(_utc_now()), error_reason, rotation_phase, str(operation_id)),
                )
                if status in {"confirmed", "success"}:
                    self._conn.execute(
                        "DELETE FROM credential_mutation_claims WHERE operation_id = ?",
                        (str(operation_id),),
                    )
                self._conn.execute("COMMIT")
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.OperationalError:
                    pass
                raise

    def claim_confirmation(self, *, operation_id: Identifier) -> bool:
        """Fence retirement across services/processes, including crash recovery."""
        with self._lock:
            cursor = self._conn.execute(
                """UPDATE credential_operations SET rotation_phase = 'confirming'
                WHERE operation_id = ? AND kind = 'rotate' AND status = 'staged'
                AND rotation_phase = 'staged'""",
                (str(operation_id),),
            )
            return cursor.rowcount == 1

    def claim_correlated_confirmation(self, *, operation_id: str, receipt_id: str) -> bool:
        """Bind the verified handover attempt and retirement fence in one transaction."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    """CREATE TABLE IF NOT EXISTS credential_confirmation_correlation (
                    operation_id TEXT PRIMARY KEY, receipt_id TEXT NOT NULL UNIQUE)"""
                )
                claimed = self.claim_confirmation(operation_id=operation_id)
                if claimed:
                    self._conn.execute(
                        "INSERT INTO credential_confirmation_correlation VALUES (?,?)",
                        (operation_id, receipt_id),
                    )
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            return claimed

    def confirmation_receipt(self, *, operation_id: str) -> str | None:
        """Read the bound handover receipt without migrating legacy stores."""
        with self._lock:
            table = self._conn.execute(
                """SELECT 1 FROM sqlite_master WHERE type='table'
                AND name='credential_confirmation_correlation'"""
            ).fetchone()
            if table is None:
                return None
            row = self._conn.execute(
                "SELECT receipt_id FROM credential_confirmation_correlation WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
            return str(row[0]) if row else None

    def list_operations(
        self,
        *,
        account_key: Identifier | None = None,
        kind: str | None = None,
        status: str | None = None,
    ) -> list[CredentialOperationRecord]:
        with self._lock:
            query = "SELECT * FROM credential_operations"
            clauses: list[str] = []
            params: list[object] = []
            if account_key is not None:
                clauses.append("account_key = ?")
                params.append(str(account_key))
            if kind is not None:
                clauses.append("kind = ?")
                params.append(kind)
            if status is not None:
                clauses.append("status = ?")
                params.append(status)
            if clauses:
                query += " WHERE " + " AND ".join(clauses)
            query += " ORDER BY created_at"
            rows = self._conn.execute(query, params).fetchall()
            return [self._row_to_operation(row) for row in rows]

    # -- helpers ------------------------------------------------------------

    def _row_to_metadata(self, row: sqlite3.Row) -> CredentialMetadata:
        return CredentialMetadata(
            schema_version=1,
            ref=row["ref"],
            purpose=row["purpose"],
            provider=row["provider"],
            account_key=row["account_key"],
            created_at=_parse_iso(row["created_at"]),
            rotated_at=_parse_iso(row["rotated_at"]) if row["rotated_at"] else None,
            revoked_at=_parse_iso(row["revoked_at"]) if row["revoked_at"] else None,
            version=row["version"],
            authorization_scope=tuple(json.loads(row["authorization_scope"] or "[]")),
            notes=row["notes"],
        )

    def _row_to_operation(self, row: sqlite3.Row) -> CredentialOperationRecord:
        return CredentialOperationRecord(
            schema_version=1,
            operation_id=row["operation_id"],
            kind=row["kind"],
            ref=row["ref"],
            new_ref=row["new_ref"],
            account_key=row["account_key"],
            purpose=row["purpose"],
            status=row["status"],
            rotation_phase=row["rotation_phase"],
            version=row["version"],
            created_at=_parse_iso(row["created_at"]),
            updated_at=_parse_iso(row["updated_at"]),
            payload_digest=row["payload_digest"],
            error_reason=row["error_reason"],
        )


__all__ = [
    "CredentialMetadataStore",
    "CredentialOperationRecord",
    "SQLiteCredentialMetadataStore",
]
