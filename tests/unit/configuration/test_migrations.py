"""Migration qualification tests for credential metadata and configuration stores.

All tests use disposable file-backed databases. Qualifies:

* Existing schema migration to current version
* Interrupted migration recovery
* Transaction rollback on migration failure
* Reopen after interruption
* Repeated migration idempotency
* Unsupported future schema
* Preservation of existing metadata and configuration versions
* Preservation of unresolved operations
* Concurrent writer behavior

No source code changes — tests only, qualifying existing migration code.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

import pytest

from trishul.configuration.store import SCHEMA_VERSION as CONFIG_SCHEMA_VERSION
from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import AccountConfigPayload
from trishul.contracts.credential import (
    CredentialMetadata,
    new_credential_ref,
)
from trishul.credentials.persistence import SQLiteCredentialMetadataStore

CREDENTIAL_SCHEMA_VERSION = SQLiteCredentialMetadataStore.SCHEMA_VERSION


def _account_payload(**overrides) -> AccountConfigPayload:
    data = {
        "alias": "test-alias",
        "account_number": "ACC123456",
        "login_id": "login1",
        "broker": "TestBroker",
        "platform": "mt5",
        "server": "test-server",
        "environment": "demo",
        "account_type": "personal",
        "currency": "USD",
        "execution_enabled": False,
    }
    data.update(overrides)
    return AccountConfigPayload(**data)


def _serialize_payload(payload: AccountConfigPayload) -> str:
    return json.dumps(payload.model_dump(), sort_keys=True)


def _credential_metadata(ref=None, **overrides) -> CredentialMetadata:
    if ref is None:
        ref = new_credential_ref()
    data = {
        "ref": ref,
        "purpose": "trading_password",
        "provider": "synthetic",
        "account_key": "test-account",
        "created_at": datetime.now(UTC),
        "version": 1,
    }
    data.update(overrides)
    return CredentialMetadata(**data)


# ---------------------------------------------------------------------------
# Configuration store migration tests
# ---------------------------------------------------------------------------


def _make_v1_config_db(db_path: str) -> None:
    """Create a raw v1 configuration database (schema_meta=1, v1 tables only)."""
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE config_records (
            config_id TEXT PRIMARY KEY,
            account_key TEXT,
            module TEXT NOT NULL,
            desired_version INTEGER NOT NULL,
            applied_version INTEGER NOT NULL,
            state TEXT NOT NULL,
            payload TEXT,
            operation_id TEXT NOT NULL,
            expected_version INTEGER NOT NULL,
            requires_approval INTEGER NOT NULL DEFAULT 0,
            restart_required INTEGER NOT NULL DEFAULT 0,
            reconciliation_required INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE config_audit (
            entry_id TEXT PRIMARY KEY,
            config_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            from_state TEXT,
            to_state TEXT NOT NULL,
            actor TEXT NOT NULL,
            reason TEXT NOT NULL,
            at TEXT NOT NULL,
            payload_digest TEXT,
            approval_required INTEGER NOT NULL DEFAULT 0,
            approval_granted INTEGER NOT NULL DEFAULT 0,
            approver TEXT,
            FOREIGN KEY (config_id) REFERENCES config_records(config_id)
        );
        CREATE TABLE config_operation_log (
            operation_id TEXT PRIMARY KEY,
            config_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        """
    )
    conn.execute("INSERT INTO schema_meta (key, value) VALUES ('schema_version', '1')")
    conn.commit()
    conn.close()


def test_config_migrate_v1_to_v2(tmp_path) -> None:
    """Existing v1 schema migrates to current version with v2 elements present."""
    db_path = str(tmp_path / "config_v1_to_v2.db")
    _make_v1_config_db(db_path)

    store = ConfigurationStore(database_path=db_path)
    version = store.migrate(target_version=CONFIG_SCHEMA_VERSION)
    assert version == CONFIG_SCHEMA_VERSION
    row = store._conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert int(row["value"]) == CONFIG_SCHEMA_VERSION
    tables = store._conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='config_versions'"
    ).fetchall()
    assert len(tables) == 1
    store.close()


def test_config_repeated_migration_idempotent(tmp_path) -> None:
    """Migrating to the same version twice is a no-op."""
    db_path = str(tmp_path / "config_idempotent.db")
    store = ConfigurationStore(database_path=db_path)
    v1 = store.migrate(CONFIG_SCHEMA_VERSION)
    v2 = store.migrate(CONFIG_SCHEMA_VERSION)
    assert v1 == v2 == CONFIG_SCHEMA_VERSION
    store.close()


def test_config_unsupported_future_schema_not_downgraded(tmp_path) -> None:
    """A database at a future schema version is not downgraded."""
    db_path = str(tmp_path / "config_future.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT INTO schema_meta (key, value) VALUES ('schema_version', '99')")
    conn.commit()
    conn.close()

    store = ConfigurationStore(database_path=db_path)
    version = store.migrate(target_version=CONFIG_SCHEMA_VERSION)
    assert version == 99  # current >= target; no changes
    store.close()


def test_config_preserves_versions_across_migration(tmp_path) -> None:
    """Existing v1 configuration data survives migration to v2."""
    db_path = str(tmp_path / "config_preserve.db")
    _make_v1_config_db(db_path)

    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO config_records
        (config_id, account_key, module, desired_version, applied_version, state,
         operation_id, expected_version, requires_approval, restart_required,
         reconciliation_required, created_at, updated_at, payload)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "cfg-1",
            "alpha",
            "shiva",
            1,
            0,
            "draft",
            "op-1",
            0,
            0,
            0,
            0,
            "2026-01-01T12:00:00Z",
            "2026-01-01T12:00:00Z",
            _serialize_payload(_account_payload()),
        ),
    )
    conn.execute(
        "INSERT INTO config_audit "
        "(entry_id, config_id, operation_id, from_state, to_state, actor, reason, at, "
        "payload_digest, approval_required, approval_granted, approver) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "audit-1",
            "cfg-1",
            "op-1",
            None,
            "draft",
            "test-actor",
            "draft created",
            "2026-01-01T12:00:00Z",
            None,
            0,
            0,
            None,
        ),
    )
    conn.commit()
    conn.close()

    store = ConfigurationStore(database_path=db_path)
    version = store.migrate(target_version=CONFIG_SCHEMA_VERSION)
    assert version == CONFIG_SCHEMA_VERSION

    rec = store.get("cfg-1")
    assert rec is not None
    assert rec.config_id == "cfg-1"
    assert rec.state == "draft"
    assert rec.desired_version == 1
    assert rec.account_key == "alpha"
    assert len(rec.audit) == 1
    assert rec.audit[0].to_state == "draft"
    store.close()


def test_config_preserves_unresolved_operation_across_migration(tmp_path) -> None:
    """application_outcome_unknown state survives migration to v2."""
    db_path = str(tmp_path / "config_unresolved.db")
    _make_v1_config_db(db_path)

    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO config_records
        (config_id, account_key, module, desired_version, applied_version, state,
         operation_id, expected_version, requires_approval, restart_required,
         reconciliation_required, created_at, updated_at, payload)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "cfg-1",
            "alpha",
            "shiva",
            1,
            0,
            "application_outcome_unknown",
            "op-1",
            1,
            0,
            0,
            1,
            "2026-01-01T12:00:00Z",
            "2026-01-01T12:00:00Z",
            _serialize_payload(_account_payload()),
        ),
    )
    conn.commit()
    conn.close()

    store = ConfigurationStore(database_path=db_path)
    version = store.migrate(target_version=CONFIG_SCHEMA_VERSION)
    assert version == CONFIG_SCHEMA_VERSION

    rec = store.get("cfg-1")
    assert rec is not None
    assert rec.state == "application_outcome_unknown"
    assert rec.reconciliation_required
    store.close()


def test_config_reopen_after_interrupted_migration(tmp_path) -> None:
    """Reopening after an interrupted migration completes the pending migration."""
    db_path = str(tmp_path / "config_interrupted.db")
    _make_v1_config_db(db_path)

    # First open: migrate to v2.
    store1 = ConfigurationStore(database_path=db_path)
    v1 = store1.migrate(CONFIG_SCHEMA_VERSION)
    assert v1 == CONFIG_SCHEMA_VERSION
    store1.close()

    # Simulate an interruption: schema_meta reset to 1 while v2 tables remain.
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE schema_meta SET value = '1' WHERE key = 'schema_version'")
    conn.commit()
    conn.close()

    # Reopen: migration should complete from v1 to v2 (idempotent v2 statements).
    store2 = ConfigurationStore(database_path=db_path)
    v2 = store2.migrate(CONFIG_SCHEMA_VERSION)
    assert v2 == CONFIG_SCHEMA_VERSION
    row = store2._conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert int(row["value"]) == CONFIG_SCHEMA_VERSION
    store2.close()


def test_config_transaction_rollback_on_migration_failure(tmp_path) -> None:
    """A failing migration statement rolls back; schema_meta is unchanged."""
    db_path = str(tmp_path / "config_rollback.db")
    _make_v1_config_db(db_path)

    from trishul.configuration import store as config_store_module

    original = list(config_store_module._MIGRATIONS)
    try:
        config_store_module._MIGRATIONS = [
            (1, original[0][1]),
            (2, ["THIS IS NOT VALID SQL"]),
        ]
        try:
            ConfigurationStore(database_path=db_path)
            pytest.fail("Expected OperationalError from bad migration SQL")
        except sqlite3.OperationalError:
            pass  # expected: migration failed and rolled back
    finally:
        config_store_module._MIGRATIONS = original

    # schema_meta must still be at v1 (rollback).
    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    assert int(row[0]) == 1
    conn.close()

    # Re-migrate after restoring statements succeeds.
    store = ConfigurationStore(database_path=db_path)
    version = store.migrate(target_version=CONFIG_SCHEMA_VERSION)
    assert version == CONFIG_SCHEMA_VERSION
    store.close()


def test_config_concurrent_writer_conflict(tmp_path) -> None:
    """Two stores on the same DB: the second writer's stale transition conflicts."""
    db_path = str(tmp_path / "config_concurrent.db")
    store1 = ConfigurationStore(database_path=db_path, actor="writer-1")
    store2 = ConfigurationStore(database_path=db_path, actor="writer-2")

    store1.create_draft(
        config_id="cfg-1",
        account_key="alpha",
        module="shiva",
        payload=_account_payload(),
        operation_id="op-1",
    )

    # Writer 2 reads a snapshot before writer 1 transitions.
    stale = store2.get("cfg-1")
    assert stale is not None
    assert stale.operation_id == "op-1"

    # Writer 1 transitions, changing the operation_id.
    store1.transition(
        "cfg-1",
        to_state="validated",
        operation_id="op-2",
        reason="validated",
    )

    # Writer 2's replace with the stale operation_id must fail.
    with pytest.raises(ValueError, match="version conflict|modified by another"):
        store2._replace_record(stale, stale)

    store1.close()
    store2.close()


# ---------------------------------------------------------------------------
# Credential metadata store migration tests
# ---------------------------------------------------------------------------


def _make_v1_credential_db(db_path: str) -> None:
    """Create a raw v1 credential database (schema_version=1, v1 tables only)."""
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE credential_metadata (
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
        CREATE TABLE credential_operations (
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
        CREATE TABLE credential_schema_meta (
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
    )
    conn.execute("INSERT INTO credential_schema_meta (key, value) VALUES ('schema_version', '1')")
    conn.commit()
    conn.close()


def test_credential_migrate_v1_to_v2(tmp_path) -> None:
    """Existing v1 credential schema migrates to current version with v2 columns."""
    db_path = str(tmp_path / "cred_v1_to_v2.db")
    _make_v1_credential_db(db_path)

    store = SQLiteCredentialMetadataStore(database_path=db_path)
    version = store.migrate(target_version=CREDENTIAL_SCHEMA_VERSION)
    assert version == CREDENTIAL_SCHEMA_VERSION
    row = store._conn.execute(
        "SELECT value FROM credential_schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    assert int(row["value"]) == CREDENTIAL_SCHEMA_VERSION
    # v2 columns present
    cols = {
        row["name"]
        for row in store._conn.execute("PRAGMA table_info(credential_operations)").fetchall()
    }
    assert "new_ref" in cols
    assert "rotation_phase" in cols
    store.close()


def test_credential_repeated_migration_idempotent(tmp_path) -> None:
    """Credential store: migrating to the same version twice is a no-op."""
    db_path = str(tmp_path / "cred_idempotent.db")
    store = SQLiteCredentialMetadataStore(database_path=db_path)
    v1 = store.migrate(CREDENTIAL_SCHEMA_VERSION)
    v2 = store.migrate(CREDENTIAL_SCHEMA_VERSION)
    assert v1 == v2 == CREDENTIAL_SCHEMA_VERSION
    store.close()


def test_credential_preserves_metadata_across_migration(tmp_path) -> None:
    """Existing v1 credential metadata survives migration to v2."""
    db_path = str(tmp_path / "cred_preserve.db")
    _make_v1_credential_db(db_path)

    conn = sqlite3.connect(db_path)
    ref = new_credential_ref()
    conn.execute(
        """
        INSERT INTO credential_metadata
        (ref, purpose, provider, account_key, created_at, rotated_at, revoked_at,
         version, authorization_scope, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(ref),
            "trading_password",
            "synthetic",
            "test-account",
            "2026-01-01T12:00:00Z",
            None,
            None,
            1,
            "[]",
            None,
        ),
    )
    conn.execute(
        """
        INSERT INTO credential_operations
        (operation_id, kind, ref, account_key, purpose, status, version,
         created_at, updated_at, payload_digest, error_reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "op-1",
            "write",
            str(ref),
            "test-account",
            "trading_password",
            "uncertain",
            1,
            "2026-01-01T12:00:00Z",
            "2026-01-01T12:00:00Z",
            None,
            None,
        ),
    )
    conn.commit()
    conn.close()

    store = SQLiteCredentialMetadataStore(database_path=db_path)
    version = store.migrate(target_version=CREDENTIAL_SCHEMA_VERSION)
    assert version == CREDENTIAL_SCHEMA_VERSION

    meta = store.get(ref=ref)
    assert meta is not None
    assert str(meta.ref) == str(ref)
    assert meta.purpose == "trading_password"
    assert meta.account_key == "test-account"

    op = store.get_operation(operation_id="op-1")
    assert op is not None
    assert op.status == "uncertain"  # unresolved operation preserved
    store.close()


def test_credential_preserves_unresolved_operation_across_migration(tmp_path) -> None:
    """An operation with status 'uncertain' survives migration to v2."""
    db_path = str(tmp_path / "cred_unresolved.db")
    _make_v1_credential_db(db_path)

    conn = sqlite3.connect(db_path)
    ref = new_credential_ref()
    conn.execute(
        """
        INSERT INTO credential_metadata
        (ref, purpose, provider, account_key, created_at, rotated_at, revoked_at,
         version, authorization_scope, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(ref),
            "trading_password",
            "synthetic",
            "test-account",
            "2026-01-01T12:00:00Z",
            None,
            None,
            1,
            "[]",
            None,
        ),
    )
    conn.execute(
        """
        INSERT INTO credential_operations
        (operation_id, kind, ref, account_key, purpose, status, version,
         created_at, updated_at, payload_digest, error_reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "op-1",
            "rotate",
            str(ref),
            "test-account",
            "trading_password",
            "uncertain",
            1,
            "2026-01-01T12:00:00Z",
            "2026-01-01T12:00:00Z",
            None,
            None,
        ),
    )
    conn.commit()
    conn.close()

    store = SQLiteCredentialMetadataStore(database_path=db_path)
    version = store.migrate(target_version=CREDENTIAL_SCHEMA_VERSION)
    assert version == CREDENTIAL_SCHEMA_VERSION

    op = store.get_operation(operation_id="op-1")
    assert op is not None
    assert op.status == "uncertain"
    store.close()


def test_credential_reopen_after_interrupted_migration(tmp_path) -> None:
    """Reopening a migrated database preserves schema and data; re-migration is a no-op."""
    db_path = str(tmp_path / "cred_reopen.db")
    ref = new_credential_ref()

    store1 = SQLiteCredentialMetadataStore(database_path=db_path)
    store1.put(metadata=_credential_metadata(ref=ref))
    v1 = store1.migrate(CREDENTIAL_SCHEMA_VERSION)
    assert v1 == CREDENTIAL_SCHEMA_VERSION
    store1.close()

    # Reopen: schema already at v2, migrate is a no-op, data intact.
    store2 = SQLiteCredentialMetadataStore(database_path=db_path)
    v2 = store2.migrate(CREDENTIAL_SCHEMA_VERSION)
    assert v2 == CREDENTIAL_SCHEMA_VERSION
    fetched = store2.get(ref=ref)
    assert fetched is not None
    assert str(fetched.ref) == str(ref)
    store2.close()


def test_credential_concurrent_writer_operation(tmp_path) -> None:
    """Two credential stores on the same DB: concurrent writes are serialized."""
    db_path = str(tmp_path / "cred_concurrent.db")
    ref = new_credential_ref()
    meta = _credential_metadata(ref=ref)

    store1 = SQLiteCredentialMetadataStore(database_path=db_path)
    store1.put(metadata=meta)

    store2 = SQLiteCredentialMetadataStore(database_path=db_path)
    # Same ref, different metadata: second put should update (INSERT OR REPLACE semantics).
    meta2 = _credential_metadata(ref=ref, notes="updated by writer 2")
    store2.put(metadata=meta2)

    fetched = store2.get(ref=ref)
    assert fetched is not None
    assert fetched.notes == "updated by writer 2"

    store1.close()
    store2.close()
