"""SQLite configuration store for DM-2.

Separate configuration database — not the active risk or execution ledger.
All mutations are transactional.  Optimistic concurrency is enforced in
SQLite (not only through Python locks).  Application intent is persisted
before calling an authorized delegate.  Unknown application outcomes remain
unresolved until authoritative reconciliation.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from typing import Any

from trishul.configuration.lifecycle import ConfigurationLifecycle
from trishul.contracts.config_management import (
    AccountConfigPayload,
    ApplicationConfirmation,
    ApprovalEvidence,
    ConfigAuditEntry,
    ConfigPayload,
    ConfigRecord,
    ConfigState,
    SyntheticApplicationDelegate,
    SyntheticApprovalAuthority,
    is_legal_transition,
)
from trishul.contracts.types import UtcTime

SCHEMA_VERSION = 3

_SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS schema_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS config_records (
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
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS config_audit (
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
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS config_operation_log (
        operation_id TEXT PRIMARY KEY,
        config_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_config_account_module
        ON config_records(account_key, module)
        WHERE account_key IS NOT NULL
    """,
    "CREATE INDEX IF NOT EXISTS idx_config_state ON config_records(state)",
    "CREATE INDEX IF NOT EXISTS idx_config_operation ON config_records(operation_id)",
    "CREATE INDEX IF NOT EXISTS idx_config_audit_config ON config_audit(config_id)",
    "CREATE INDEX IF NOT EXISTS idx_config_operation_log_config ON config_operation_log(config_id)",
]

# Migration to schema version 2: immutable configuration version snapshots.
# Payload history is moved out of config_records into a separate
# config_versions table keyed by (config_id, version) so that transitions
# never overwrite a historical payload.  config_records.payload is retained
# only as a legacy column for pre-v2 databases; new writes go to
# config_versions and _row_to_record reads payload from there.
_MIGRATION_TO_V2: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS config_versions (
        config_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        payload TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (config_id, version),
        FOREIGN KEY (config_id) REFERENCES config_records(config_id)
    )
    """,
    """
    INSERT OR IGNORE INTO config_versions (config_id, version, payload, created_at)
    SELECT config_id, desired_version, payload, updated_at
    FROM config_records
    WHERE payload IS NOT NULL AND payload != ''
    """,
    "CREATE INDEX IF NOT EXISTS idx_config_versions_config ON config_versions(config_id, version)",
]

_MIGRATIONS: list[tuple[int, list[str]]] = [
    # (target_schema_version, list of SQL statements applied atomically)
    (1, _SCHEMA_STATEMENTS),
    (2, _MIGRATION_TO_V2),
    (
        3,
        [
            "ALTER TABLE config_records ADD COLUMN safety_context TEXT NOT NULL DEFAULT '{}'",
            "ALTER TABLE config_records ADD COLUMN revision INTEGER NOT NULL DEFAULT 0",
            """UPDATE config_records SET revision =
            (SELECT COUNT(*) - 1 FROM config_audit WHERE config_audit.config_id = config_records.config_id)""",
            """CREATE TABLE IF NOT EXISTS config_application_intents (
            operation_id TEXT PRIMARY KEY, config_id TEXT NOT NULL, version INTEGER NOT NULL,
            payload_digest TEXT NOT NULL, delegate TEXT NOT NULL, authority TEXT NOT NULL,
            FOREIGN KEY (config_id, version) REFERENCES config_versions(config_id, version))""",
        ],
    ),
]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(value: UtcTime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _serialize_payload(payload: Any) -> str:
    """Serialize a configuration payload to stable JSON for storage.

    Accepts either a pydantic model (with model_dump) or a plain dict.
    """
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump()
    return json.dumps(payload, sort_keys=True)


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _serialize_audit_entry(entry: ConfigAuditEntry) -> dict[str, Any]:
    return {
        "entry_id": entry.entry_id,
        "operation_id": entry.operation_id,
        "from_state": entry.from_state,
        "to_state": entry.to_state,
        "actor": entry.actor,
        "reason": entry.reason,
        "at": _iso(entry.at),
        "payload_digest": entry.payload_digest,
        "approval_required": entry.approval_required,
        "approval_granted": entry.approval_granted,
        "approver": entry.approver,
    }


def _deserialize_audit_entry(data: dict[str, Any]) -> ConfigAuditEntry:
    return ConfigAuditEntry(
        entry_id=data["entry_id"],
        operation_id=data["operation_id"],
        from_state=data["from_state"],
        to_state=data["to_state"],
        actor=data["actor"],
        reason=data["reason"],
        at=_parse_iso(data["at"]),
        payload_digest=data["payload_digest"],
        approval_required=bool(data["approval_required"]),
        approval_granted=bool(data["approval_granted"]),
        approver=data["approver"],
    )


def _serialize_record(record: ConfigRecord) -> dict[str, Any]:
    return {
        "config_id": record.config_id,
        "account_key": record.account_key,
        "module": record.module,
        "desired_version": record.desired_version,
        "applied_version": record.applied_version,
        "state": record.state,
        "payload": record.payload.model_dump(),
        "operation_id": record.operation_id,
        "expected_version": record.expected_version,
        "requires_approval": record.requires_approval,
        "restart_required": record.restart_required,
        "reconciliation_required": record.reconciliation_required,
        "created_at": _iso(record.created_at),
        "updated_at": _iso(record.updated_at),
        "audit": [_serialize_audit_entry(e) for e in record.audit],
        "application_intent": record.application_intent.model_dump()
        if record.application_intent
        else None,
        "approval_evidence": record.approval_evidence.model_dump(mode="json")
        if record.approval_evidence
        else None,
        "rollback_version": record.rollback_version,
    }


def _deserialize_record(data: dict[str, Any]) -> ConfigRecord:
    audit = tuple(_deserialize_audit_entry(e) for e in data.get("audit", []))
    return ConfigRecord(
        schema_version=1,
        config_id=data["config_id"],
        account_key=data["account_key"],
        module=data["module"],
        desired_version=data["desired_version"],
        applied_version=data["applied_version"],
        state=data["state"],
        payload=data["payload"],
        operation_id=data["operation_id"],
        expected_version=data["expected_version"],
        audit=audit,
        created_at=_parse_iso(data["created_at"]),
        updated_at=_parse_iso(data["updated_at"]),
        requires_approval=bool(data["requires_approval"]),
        restart_required=bool(data["restart_required"]),
        reconciliation_required=bool(data["reconciliation_required"]),
        application_intent=data.get("application_intent"),
        approval_evidence=data.get("approval_evidence"),
        rollback_version=data.get("rollback_version"),
    )


class ConfigurationStore:
    """Transactional SQLite configuration store.

    Uses a disposable file-backed database by default (temp file), suitable
    for tests.  All mutations are transactional with optimistic concurrency
    enforced via expected_version checks in SQL.
    """

    def __init__(
        self,
        *,
        database_path: str | None = None,
        actor: str = "dashboard-management",
        approval_authority: SyntheticApprovalAuthority | None = None,
        application_delegate: SyntheticApplicationDelegate | None = None,
    ) -> None:
        if database_path is None:
            import tempfile

            database_path = tempfile.mktemp(suffix=".db", prefix="trishul-config-")
        self._database_path = database_path
        self._actor = actor
        self._lock = threading.RLock()
        self._lifecycle = ConfigurationLifecycle(actor=actor)
        self._approval_authority = approval_authority or SyntheticApprovalAuthority(
            authority_id=actor
        )
        self._application_delegate = application_delegate or SyntheticApplicationDelegate(
            delegate_id="shiva"
        )
        self._conn = sqlite3.connect(database_path, isolation_level=None, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._initialize_schema()

    def _initialize_schema(self) -> None:
        with self._lock:
            # WAL pragma set once outside transaction; schema statements run
            # atomically inside each migration transaction.
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                self._conn.execute("COMMIT")
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.OperationalError:
                    pass
                raise
        # Apply migrations up to SCHEMA_VERSION.  On a fresh database this runs
        # v1 (_SCHEMA_STATEMENTS) then v2 (_MIGRATION_TO_V2) in separate atomic
        # transactions; on an existing database it applies only pending migrations.
        self.migrate(target_version=SCHEMA_VERSION)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- migration ---------------------------------------------------------

    def migrate(self, target_version: int = SCHEMA_VERSION) -> int:
        """Apply transactional migrations up to target_version.

        Returns the version after migration.

        Each migration's schema statements and the version publication run
        in a single transaction — atomic schema change + version bump.
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM schema_meta WHERE key = ?", ("schema_version",)
            ).fetchone()
            current = int(row["value"]) if row else 0
            if current >= target_version:
                return current
            pending = [(v, stmts) for v, stmts in _MIGRATIONS if current < v <= target_version]
            if not pending:
                return current
            for version, statements in pending:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    for statement in statements:
                        if version == 3 and statement.startswith(
                            "ALTER TABLE config_records ADD COLUMN"
                        ):
                            column = statement.split()[5]
                            columns = {
                                r["name"]
                                for r in self._conn.execute("PRAGMA table_info(config_records)")
                            }
                            if column in columns:
                                continue
                        self._conn.execute(statement)
                    self._conn.execute(
                        "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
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

    # -- write path: create draft ------------------------------------------

    def create_draft(
        self,
        *,
        config_id: str,
        account_key: str | None,
        module: str,
        payload: ConfigPayload,
        operation_id: str,
        expected_version: int = 0,
        requires_approval: bool = False,
        restart_required: bool = False,
    ) -> ConfigRecord:
        """Create a draft configuration record.

        Account aliases are normalized (stripped, lowercased) and enforced
        unique per (account_key, module).
        """
        normalized_key = self._normalize_alias(account_key) if account_key is not None else None
        # DM-R11: reject execution-enabled configurations for investor-only
        # connections. New accounts remain execution-disabled.
        if isinstance(payload, AccountConfigPayload):
            if payload.investor_read_only and payload.execution_enabled:
                raise ValueError(
                    "execution-enabled configuration rejected for investor-only "
                    "connection; investor accounts must not enable execution"
                )
        record = self._lifecycle.create_draft(
            config_id=config_id,
            account_key=normalized_key,
            module=module,
            payload=payload,
            operation_id=operation_id,
            expected_version=expected_version,
            requires_approval=requires_approval,
            restart_required=restart_required,
        )
        self._insert_record(
            record,
            operation_id=operation_id,
            kind="create_draft",
            status="success",
            payload={"config_id": config_id, "module": module},
        )
        return record

    def _insert_record(
        self,
        record: ConfigRecord,
        *,
        operation_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """Insert record, audit, and operation log atomically in one transaction.

        Configuration state, audit entries, and durable operation records
        commit together — none is visible without the others.

        Enforces global account alias uniqueness and rejects cross-account
        operation identity reuse.
        """
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                # Reject cross-account operation identity reuse: the same
                # operation_id must not be used for a different account.
                if operation_id is not None and record.account_key is not None:
                    existing_op = self._conn.execute(
                        "SELECT account_key FROM config_records WHERE operation_id = ? LIMIT 1",
                        (operation_id,),
                    ).fetchone()
                    if existing_op is not None and existing_op["account_key"] != record.account_key:
                        raise ValueError(
                            f"operation_id {operation_id} already used for a different "
                            f"account; cross-account operation identity reuse is rejected"
                        )
                # DM-S08: Globally unique normalized account alias for
                # AccountConfigPayload.  The immutable internal account_key is
                # distinct from the mutable operator-facing alias carried in the
                # payload.  The alias must be unique across the installation,
                # independently of module, to prevent duplicate account
                # onboarding or authority transfer.  Multiple module
                # configurations for the same immutable account_key are allowed.
                if isinstance(record.payload, AccountConfigPayload):
                    normalized_alias = record.payload.alias.strip().lower()
                    # Payloads live in config_versions (latest version per config),
                    # not in config_records.payload (legacy column, never populated
                    # by new writes).  Scan the latest version of every other config.
                    for row in self._conn.execute(
                        """
                        SELECT cv.config_id, cv.payload
                        FROM config_versions cv
                        INNER JOIN (
                            SELECT config_id, MAX(version) AS max_version
                            FROM config_versions
                            GROUP BY config_id
                        ) mv ON cv.config_id = mv.config_id AND cv.version = mv.max_version
                        WHERE cv.config_id != ?
                        """,
                        (record.config_id,),
                    ).fetchall():
                        payload_text = row["payload"]
                        if payload_text is None:
                            continue
                        try:
                            existing_payload = json.loads(payload_text)
                            if (
                                isinstance(existing_payload, dict)
                                and existing_payload.get("type") == "account"
                                and existing_payload.get("alias", "").strip().lower()
                                == normalized_alias
                            ):
                                raise ValueError(
                                    f"account alias {normalized_alias} already "
                                    f"onboarded for config {row['config_id']}; "
                                    "normalized account aliases are globally unique"
                                )
                        except json.JSONDecodeError, KeyError, TypeError:
                            continue
                self._conn.execute(
                    """
                    INSERT INTO config_records
                    (config_id, account_key, module, desired_version, applied_version, state,
                     operation_id, expected_version, requires_approval,
                     restart_required, reconciliation_required, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.config_id,
                        record.account_key,
                        record.module,
                        record.desired_version,
                        record.applied_version,
                        record.state,
                        record.operation_id,
                        record.expected_version,
                        int(record.requires_approval),
                        int(record.restart_required),
                        int(record.reconciliation_required),
                        _iso(record.created_at),
                        _iso(record.updated_at),
                    ),
                )
                # Persist an immutable payload snapshot for the initial version.
                # Payload history lives in config_versions, not config_records,
                # so transitions never overwrite a historical payload.
                self._conn.execute(
                    """
                    INSERT INTO config_versions
                    (config_id, version, payload, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        record.config_id,
                        record.desired_version,
                        _serialize_payload(record.payload),
                        _iso(record.created_at),
                    ),
                )
                for entry in record.audit:
                    self._conn.execute(
                        """
                        INSERT INTO config_audit
                        (entry_id, config_id, operation_id, from_state, to_state, actor, reason, at,
                         payload_digest, approval_required, approval_granted, approver)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            entry.entry_id,
                            record.config_id,
                            entry.operation_id,
                            entry.from_state,
                            entry.to_state,
                            entry.actor,
                            entry.reason,
                            _iso(entry.at),
                            entry.payload_digest,
                            int(entry.approval_required),
                            int(entry.approval_granted),
                            entry.approver,
                        ),
                    )
                # Durable operation log entry in the same transaction.
                if operation_id is not None and kind is not None and status is not None:
                    self._log_operation_in_txn(
                        operation_id=operation_id,
                        config_id=record.config_id,
                        kind=kind,
                        status=status,
                        payload=payload or {},
                    )
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    # -- read path ----------------------------------------------------------

    def get(self, config_id: str) -> ConfigRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM config_records WHERE config_id = ?", (config_id,)
            ).fetchone()
            if row is None:
                return None
            return self._row_to_record(row)

    def get_by_operation(self, operation_id: str) -> ConfigRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM config_records WHERE operation_id = ?", (operation_id,)
            ).fetchone()
            if row is None:
                return None
            return self._row_to_record(row)

    def list_by_account(self, account_key: str) -> list[ConfigRecord]:
        normalized = self._normalize_alias(account_key)
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM config_records WHERE account_key = ? ORDER BY updated_at",
                (normalized,),
            ).fetchall()
            return [self._row_to_record(row) for row in rows]

    def list_by_module(self, module: str) -> list[ConfigRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM config_records WHERE module = ? ORDER BY updated_at", (module,)
            ).fetchall()
            return [self._row_to_record(row) for row in rows]

    def list_by_state(self, state: ConfigState) -> list[ConfigRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM config_records WHERE state = ? ORDER BY updated_at", (state,)
            ).fetchall()
            return [self._row_to_record(row) for row in rows]

    def _row_to_record(self, row: sqlite3.Row) -> ConfigRecord:
        audit_rows = self._conn.execute(
            "SELECT * FROM config_audit WHERE config_id = ? ORDER BY at", (row["config_id"],)
        ).fetchall()
        context = json.loads(row["safety_context"])
        return ConfigRecord(
            schema_version=1,
            config_id=row["config_id"],
            account_key=row["account_key"],
            module=row["module"],
            desired_version=row["desired_version"],
            applied_version=row["applied_version"],
            state=row["state"],
            payload=self._payload_for_version(row["config_id"], row["desired_version"]),
            operation_id=row["operation_id"],
            expected_version=row["expected_version"],
            audit=tuple(
                ConfigAuditEntry(
                    entry_id=ar["entry_id"],
                    operation_id=ar["operation_id"],
                    from_state=ar["from_state"],
                    to_state=ar["to_state"],
                    actor=ar["actor"],
                    reason=ar["reason"],
                    at=_parse_iso(ar["at"]),
                    payload_digest=ar["payload_digest"],
                    approval_required=bool(ar["approval_required"]),
                    approval_granted=bool(ar["approval_granted"]),
                    approver=ar["approver"],
                )
                for ar in audit_rows
            ),
            created_at=_parse_iso(row["created_at"]),
            updated_at=_parse_iso(row["updated_at"]),
            requires_approval=bool(row["requires_approval"]),
            restart_required=bool(row["restart_required"]),
            reconciliation_required=bool(row["reconciliation_required"]),
            application_intent=context.get("application_intent"),
            approval_evidence=context.get("approval_evidence"),
            rollback_version=context.get("rollback_version"),
        )

    def _payload_for_version(self, config_id: str, version: int) -> Any:
        """Return the immutable payload snapshot for (config_id, version).

        Reads only from config_versions (the authoritative version history).
        No legacy fallback: version integrity requires that every readable
        payload comes from an immutable snapshot, never from a mutable
        config_records column that could be overwritten by a later transition.
        """
        row = self._conn.execute(
            "SELECT payload FROM config_versions WHERE config_id = ? AND version = ?",
            (config_id, version),
        ).fetchone()
        if row is not None:
            return json.loads(row["payload"])
        return {}

    # -- transition operations (with optimistic concurrency) -------------

    def transition(
        self,
        config_id: str,
        *,
        to_state: ConfigState,
        operation_id: str,
        reason: str,
        expected_version: int | None = None,
        approval_evidence: ApprovalEvidence | None = None,
        application_confirmation: ApplicationConfirmation | None = None,
        payload: ConfigPayload | None = None,
        desired_version: int | None = None,
        applied_version: int | None = None,
        restart_required: bool | None = None,
        reconciliation_required: bool | None = None,
        requires_approval: bool | None = None,
        allow_from_unknown: bool = False,
        at: str | None = None,
    ) -> ConfigRecord:
        """Apply a lifecycle transition with optimistic concurrency.

        expected_version, when provided, must match the record's current
        desired_version.  The update is enforced transactionally in SQLite.

        Transitioning to "approved" when requires_approval is true requires
        valid ApprovalEvidence issued by the trusted authority.  A
        caller-supplied boolean or arbitrary approver string does not
        establish authorization.

        Transitioning from application_outcome_unknown to applied requires
        valid ApplicationConfirmation issued by the trusted delegate.  A
        caller-supplied boolean cannot resolve an unknown outcome.
        """
        at_dt = _parse_iso(at) if at is not None else None
        with self._lock:
            current = self.get(config_id)
            if current is None:
                raise ValueError(f"configuration {config_id} not found")
            if expected_version is not None and current.desired_version != expected_version:
                raise ValueError(
                    f"version conflict: expected {expected_version}, current {current.desired_version}"
                )
            if not is_legal_transition(current.state, to_state):
                raise ValueError(
                    f"illegal transition {current.state} -> {to_state} for config {config_id}"
                )
            if allow_from_unknown:
                raise ValueError("caller-controlled unknown-state overrides are forbidden")
            if requires_approval is not None and requires_approval != current.requires_approval:
                raise ValueError("approval requirements are immutable for this configuration")
            self._lifecycle._approval_authority = self._approval_authority
            self._lifecycle._application_delegate = self._application_delegate
            new_record = self._lifecycle._transition(
                current,
                to_state=to_state,
                reason=reason,
                operation_id=operation_id,
                at=at_dt,
                approval_evidence=approval_evidence,
                application_confirmation=application_confirmation,
                payload=payload,
                desired_version=desired_version,
                applied_version=applied_version,
                restart_required=restart_required,
                reconciliation_required=reconciliation_required,
            )
            # DM-R11: reject execution-enabled configurations for investor-only
            # connections on any payload change.
            if isinstance(new_record.payload, AccountConfigPayload):
                if new_record.payload.investor_read_only and new_record.payload.execution_enabled:
                    raise ValueError(
                        "execution-enabled configuration rejected for investor-only "
                        "connection; investor accounts must not enable execution"
                    )
            self._replace_record(
                current,
                new_record,
                operation_id=operation_id,
                kind=f"transition_{to_state}",
                status="success",
                payload={"from_state": current.state, "to_state": to_state, "reason": reason},
            )
            return new_record

    @staticmethod
    def _digest(payload: Any) -> str:
        if hasattr(payload, "model_dump"):
            payload = payload.model_dump()
        if not payload:
            return "0" * 64
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        import hashlib

        return hashlib.sha256(encoded).hexdigest()[:64]

    def _replace_record(
        self,
        old: ConfigRecord,
        new: ConfigRecord,
        *,
        operation_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """Optimistic concurrency replace with append-only audit.

        Historical payloads and audit entries are never overwritten or
        deleted; only the new audit entry is appended.  The operation_id
        check enforces optimistic concurrency transactionally in SQLite.
        Configuration state, audit entries, and durable operation records
        commit together — none is visible without the others.
        """
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = self._conn.execute(
                    """
                    UPDATE config_records
                    SET state = ?, desired_version = ?, applied_version = ?,
                        operation_id = ?, expected_version = ?,
                        requires_approval = ?, restart_required = ?,
                        reconciliation_required = ?, updated_at = ?, safety_context = ?,
                        revision = revision + 1
                    WHERE config_id = ? AND operation_id = ? AND revision = ?
                    """,
                    (
                        new.state,
                        new.desired_version,
                        new.applied_version,
                        new.operation_id,
                        new.expected_version,
                        int(new.requires_approval),
                        int(new.restart_required),
                        int(new.reconciliation_required),
                        _iso(new.updated_at),
                        json.dumps(
                            {
                                "application_intent": new.application_intent.model_dump()
                                if new.application_intent
                                else None,
                                "approval_evidence": new.approval_evidence.model_dump(mode="json")
                                if new.approval_evidence
                                else None,
                                "rollback_version": new.rollback_version,
                            },
                            sort_keys=True,
                        ),
                        old.config_id,
                        old.operation_id,
                        len(old.audit) - 1,
                    ),
                )
                if cursor.rowcount == 0:
                    self._conn.execute("ROLLBACK")
                    raise ValueError(
                        f"version conflict: config {old.config_id} was modified by another operation"
                    )
                if new.application_intent is not None and (
                    old.application_intent is None
                    or new.application_intent.operation_id != old.application_intent.operation_id
                ):
                    intent = new.application_intent
                    self._conn.execute(
                        """INSERT INTO config_application_intents
                        (operation_id, config_id, version, payload_digest, delegate, authority)
                        VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            intent.operation_id,
                            intent.config_id,
                            intent.version,
                            intent.payload_digest,
                            intent.delegate,
                            intent.authority,
                        ),
                    )
                # DM-S08: Globally unique normalized account alias for
                # AccountConfigPayload on transitions.  The new payload's alias
                # must not conflict with any other record's alias.
                if isinstance(new.payload, AccountConfigPayload):
                    normalized_alias = new.payload.alias.strip().lower()
                    for row in self._conn.execute(
                        """
                        SELECT cv.config_id, cv.payload
                        FROM config_versions cv
                        INNER JOIN (
                            SELECT config_id, MAX(version) AS max_version
                            FROM config_versions
                            GROUP BY config_id
                        ) mv ON cv.config_id = mv.config_id AND cv.version = mv.max_version
                        WHERE cv.config_id != ?
                        """,
                        (old.config_id,),
                    ).fetchall():
                        try:
                            existing_payload = json.loads(row["payload"])
                            if (
                                isinstance(existing_payload, dict)
                                and existing_payload.get("type") == "account"
                                and existing_payload.get("alias", "").strip().lower()
                                == normalized_alias
                            ):
                                self._conn.execute("ROLLBACK")
                                raise ValueError(
                                    f"account alias {normalized_alias} already "
                                    f"onboarded for config {row['config_id']}; "
                                    "normalized account aliases are globally unique"
                                )
                        except json.JSONDecodeError, KeyError:
                            continue
                # When a transition introduces a new desired version (e.g. supersede),
                # persist an immutable payload snapshot for that version.  The live
                # config_records row no longer holds a mutable payload, so history
                # can never be overwritten by a later transition.
                if new.desired_version != old.desired_version:
                    self._conn.execute(
                        """
                        INSERT INTO config_versions
                        (config_id, version, payload, created_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            new.config_id,
                            new.desired_version,
                            _serialize_payload(new.payload),
                            _iso(new.updated_at),
                        ),
                    )
                else:
                    # Same version: the payload must be identical to the stored
                    # snapshot for that version.  Same-version payload changes are
                    # rejected to preserve immutable configuration history.
                    stored = self._conn.execute(
                        "SELECT payload FROM config_versions WHERE config_id = ? AND version = ?",
                        (new.config_id, new.desired_version),
                    ).fetchone()
                    if stored is not None:
                        if _serialize_payload(new.payload) != _serialize_payload(
                            json.loads(stored["payload"])
                        ):
                            self._conn.execute("ROLLBACK")
                            raise ValueError(
                                f"same-version payload change rejected for config {new.config_id} "
                                f"version {new.desired_version}; payload history is immutable"
                            )
                # Append-only audit: insert only new entries not already persisted.
                existing_entry_ids = {
                    row["entry_id"]
                    for row in self._conn.execute(
                        "SELECT entry_id FROM config_audit WHERE config_id = ?", (old.config_id,)
                    )
                }
                for entry in new.audit:
                    if entry.entry_id in existing_entry_ids:
                        continue
                    self._conn.execute(
                        """
                        INSERT INTO config_audit
                        (entry_id, config_id, operation_id, from_state, to_state, actor, reason, at,
                         payload_digest, approval_required, approval_granted, approver)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            entry.entry_id,
                            old.config_id,
                            entry.operation_id,
                            entry.from_state,
                            entry.to_state,
                            entry.actor,
                            entry.reason,
                            _iso(entry.at),
                            entry.payload_digest,
                            int(entry.approval_required),
                            int(entry.approval_granted),
                            entry.approver,
                        ),
                    )
                # Durable operation log entry in the same transaction.
                if operation_id is not None and kind is not None and status is not None:
                    self._log_operation_in_txn(
                        operation_id=operation_id,
                        config_id=old.config_id,
                        kind=kind,
                        status=status,
                        payload=payload or {},
                    )
                self._conn.execute("COMMIT")
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.OperationalError:
                    pass
                raise

    def _log_operation_in_txn(
        self,
        *,
        operation_id: str,
        config_id: str,
        kind: str,
        status: str,
        payload: dict[str, Any],
        at: str | None = None,
    ) -> None:
        """Insert an operation log entry within an already-open transaction.

        Assumes the caller holds BEGIN IMMEDIATE.  Never overwrites existing
        operation identity — INSERT OR REPLACE is prohibited.
        """
        at_dt = _parse_iso(at) if at is not None else _utc_now()
        existing = self._conn.execute(
            "SELECT config_id, kind, payload FROM config_operation_log WHERE operation_id = ?",
            (operation_id,),
        ).fetchone()
        if existing is not None:
            # Same operation_id on a different config is a conflicting scope — reject.
            if existing["config_id"] != config_id:
                raise ValueError(
                    f"operation_id {operation_id} already exists with conflicting "
                    f"scope or payload; duplicate operation identity is rejected"
                )
            # Same config, same operation: idempotent re-log (state progression),
            # no-op regardless of kind/payload changes.
            return
        self._conn.execute(
            """
            INSERT INTO config_operation_log
            (operation_id, config_id, kind, status, created_at, updated_at, payload)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                operation_id,
                config_id,
                kind,
                status,
                _iso(at_dt),
                _iso(at_dt),
                json.dumps(payload, sort_keys=True),
            ),
        )

    # -- application intent ------------------------------------------------

    def record_application_intent(
        self,
        *,
        config_id: str,
        operation_id: str,
        delegate: str,
        at: str | None = None,
    ) -> ConfigRecord:
        """Persist application intent before calling an authorized delegate.

        This is the durable record that an application was attempted.  The
        delegate's authoritative confirmation (or failure) arrives through
        application_confirmed / application_failed / application_outcome_unknown.

        Rejected when the record is in application_outcome_unknown: an
        unresolved outcome must be reconciled before a new application can
        be recorded.
        """
        if delegate != self._application_delegate.delegate_id:
            raise ValueError("delegate does not match the actual authorized delegate")
        return self.transition(
            config_id,
            to_state="applying",
            operation_id=operation_id,
            reason=f"application intent recorded for delegate {delegate}",
            at=at,
        )

    def application_confirmed(
        self,
        *,
        config_id: str,
        operation_id: str,
        applied_version: int,
        delegate: str,
        confirmation: ApplicationConfirmation | None = None,
        allow_from_unknown: bool = False,
        at: str | None = None,
    ) -> ConfigRecord:
        """Mark applied only with authoritative confirmation from the delegate.

        When the current state is application_outcome_unknown,
        valid ApplicationConfirmation must be supplied — authoritative
        reconciliation must establish the result before the record can be
        marked applied.  A caller-supplied boolean cannot resolve uncertainty.
        """
        current = self.get(config_id)
        if current is None or delegate != current.module:
            raise ValueError(
                "application confirmation was not issued by this delegate for the configuration module"
            )
        return self.transition(
            config_id,
            to_state="rolled_back" if current.rollback_version == applied_version else "applied",
            operation_id=operation_id,
            reason=f"application confirmed by delegate {delegate}",
            applied_version=applied_version,
            application_confirmation=confirmation,
            allow_from_unknown=allow_from_unknown,
            at=at,
        )

    def apply_configuration(
        self,
        *,
        config_id: str,
        operation_id: str,
        delegate: str,
        applied_version: int,
        at: str | None = None,
    ) -> ConfigRecord:
        """Persist application intent and invoke the authoritative delegate.

        The intent is persisted (state -> applying) before calling the
        delegate.  The delegate's authoritative outcome determines the
        final state: applied, application_failed, or application_outcome_unknown.
        """
        current = self.get(config_id)
        if current is None:
            raise ValueError(f"configuration {config_id} not found")
        if (
            current.state in {"applied", "rolled_back"}
            and current.application_intent is not None
            and current.application_intent.operation_id == operation_id
            and current.application_intent.delegate == delegate
            and current.applied_version == applied_version == current.desired_version
        ):
            return current
        if current.state not in {"approved", "application_failed", "restart_required"}:
            raise ValueError(
                f"application can only start from approved, application_failed or restart_required, "
                f"not {current.state}.  Application outcome unknown requires reconciliation first."
            )
        # Persist intent before calling the delegate (durable record).
        if applied_version != current.desired_version:
            raise ValueError("requested applied_version must be the exact existing payload version")
        self.record_application_intent(
            config_id=config_id, operation_id=operation_id, delegate=delegate, at=at
        )
        # Invoke the authoritative delegate.
        payload_digest = self._digest(current.payload)
        confirmation = self._application_delegate.apply(
            config_id=config_id,
            version=current.desired_version,
            payload_digest=payload_digest,
            delegate=delegate,
            operation_id=operation_id,
        )
        if confirmation is None:
            # Lost acknowledgement: unknown outcome, must be reconciled.
            return self.application_outcome_unknown(
                config_id=config_id,
                operation_id=operation_id,
                reason="delegate acknowledgement lost; reconciliation required",
                at=at,
            )
        if confirmation.outcome == "applied":
            # Authoritative confirmation: mark applied.  Use the same operation
            # identity — the operation log allows same-config state progression
            # (DM-R08 only rejects conflicting scope/payload).
            return self.application_confirmed(
                config_id=config_id,
                operation_id=operation_id,
                applied_version=applied_version,
                delegate=delegate,
                confirmation=confirmation,
                at=at,
            )
        # Rejected: definitive rejection.  Requires the delegate's
        # authoritative rejection confirmation — no blind failure classification.
        return self.application_failed(
            config_id=config_id,
            operation_id=operation_id,
            reason=f"application rejected by delegate {delegate}",
            delegate=delegate,
            delegate_confirmation=confirmation,
            at=at,
        )

    def reconcile_application(
        self,
        *,
        config_id: str,
        operation_id: str,
        confirmation: ApplicationConfirmation,
        at: str | None = None,
    ) -> ConfigRecord:
        """Reconcile an unknown application outcome with authoritative evidence.

        The confirmation is bound to the ORIGINAL durable application operation
        (current.operation_id), the configuration version, the payload digest,
        and the trusted delegate.  A caller cannot reconcile with a fresh
        operation_id and a fresh confirmation.
        """
        current = self.get(config_id)
        if current is None or current.state not in {"applying", "application_outcome_unknown"}:
            raise ValueError("reconciliation requires the original unresolved application")
        if confirmation.outcome == "applied":
            return self.application_confirmed(
                config_id=config_id,
                operation_id=operation_id,
                applied_version=confirmation.version,
                delegate=confirmation.delegate,
                confirmation=confirmation,
                at=at,
            )
        return self.application_failed(
            config_id=config_id,
            operation_id=operation_id,
            reason="authoritative reconciliation established non-application",
            delegate=confirmation.delegate,
            delegate_confirmation=confirmation,
            at=at,
        )

    def application_failed(
        self,
        *,
        config_id: str,
        operation_id: str,
        reason: str,
        delegate: str,
        delegate_confirmation: ApplicationConfirmation | None = None,
        at: str | None = None,
    ) -> ConfigRecord:
        """Mark application as definitively failed only with authoritative
        non-application evidence from the delegate.

        A caller cannot unilaterally classify an uncertain application as
        failed.  Valid ApplicationConfirmation with outcome "rejected" from
        the trusted delegate is required.  This prevents blind retry after
        lost acknowledgements, exceptions, or uncertain delegate effects.
        """
        if delegate_confirmation is None:
            raise ValueError(
                "application_failed requires authoritative delegate rejection "
                "evidence; caller-supplied failure claims are not accepted"
            )
        current = self.get(config_id)
        if current is None or delegate != current.module:
            raise ValueError("application delegate does not match configuration module")
        if delegate_confirmation.outcome not in {"rejected", "not_applied"}:
            raise ValueError(
                "delegate confirmation outcome is not rejection; "
                "cannot classify as definitive failure"
            )
        return self.transition(
            config_id,
            to_state="application_failed",
            operation_id=operation_id,
            reason=f"application failed: {reason} (delegate {delegate})",
            application_confirmation=delegate_confirmation,
            at=at,
        )

    def application_outcome_unknown(
        self,
        *,
        config_id: str,
        operation_id: str,
        reason: str = "application outcome unknown",
        at: str | None = None,
    ) -> ConfigRecord:
        """Mark an unknown outcome.  Does NOT auto-reapply."""
        return self.transition(
            config_id,
            to_state="application_outcome_unknown",
            operation_id=operation_id,
            reason=reason,
            at=at,
            reconciliation_required=True,
        )

    # -- rollback ----------------------------------------------------------

    def rollback_pending(
        self,
        *,
        config_id: str,
        operation_id: str,
        reason: str = "rollback requested",
        at: str | None = None,
    ) -> ConfigRecord:
        return self.transition(
            config_id,
            to_state="rollback_pending",
            operation_id=operation_id,
            reason=reason,
            at=at,
            reconciliation_required=True,
        )

    def rollback_completed(
        self,
        *,
        config_id: str,
        operation_id: str,
        reason: str = "rollback completed as new validated version",
        at: str | None = None,
        approval_evidence: ApprovalEvidence | None = None,
    ) -> ConfigRecord:
        """Rollback creates a new validated+authorized version.

        Never restores obsolete credentials, obsolete permissions or unsafe
        risk settings.  Never reverses broker executions.  Requires valid
        ApprovalEvidence for the new version and increments desired_version.
        """
        current = self.get(config_id)
        if current is None:
            raise ValueError(f"configuration {config_id} not found")
        if current.state != "rollback_pending":
            raise ValueError("rollback can only be completed from rollback_pending")
        if approval_evidence is None:
            raise ValueError(
                "rollback to a new version requires valid approval evidence; "
                "caller-supplied flags are not accepted"
            )
        new_version = current.desired_version + 1
        # Validate approval evidence for the new rollback version.
        self._approval_authority.verify(
            evidence=approval_evidence,
            config_id=config_id,
            version=new_version,
            payload_digest=self._digest(current.payload),
            account_key=current.account_key,
            module=current.module,
            operation_id=operation_id,
        )
        self.transition(
            config_id,
            to_state="approved",
            operation_id=operation_id,
            reason=reason,
            desired_version=new_version,
            approval_evidence=approval_evidence,
            at=at,
        )
        return self.apply_configuration(
            config_id=config_id,
            operation_id=f"{operation_id}-application",
            delegate=current.module,
            applied_version=new_version,
            at=at,
        )

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _normalize_alias(alias: str) -> str:
        """Normalize an account alias: strip whitespace, lowercase.

        Globally unique within one installation under this normalization.
        """
        normalized = alias.strip().lower()
        if not normalized:
            raise ValueError("account alias must not be empty")
        return normalized

    def _log_operation(
        self,
        *,
        operation_id: str,
        config_id: str,
        kind: str,
        status: str,
        payload: dict[str, Any],
        at: str | None = None,
    ) -> None:
        """Insert an operation log entry.  Never overwrites existing operation identity.

        INSERT OR REPLACE is prohibited: a duplicate operation_id must be
        rejected, not silently overwrite the original scope or payload.
        """
        at_dt = _parse_iso(at) if at is not None else _utc_now()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                # Check for duplicate operation_id before inserting.
                existing = self._conn.execute(
                    "SELECT config_id, kind, payload FROM config_operation_log WHERE operation_id = ?",
                    (operation_id,),
                ).fetchone()
                if existing is not None:
                    existing_payload = json.loads(existing["payload"])
                    new_payload = json.dumps(payload, sort_keys=True)
                    if (
                        existing["config_id"] != config_id
                        or existing["kind"] != kind
                        or existing_payload != json.loads(new_payload)
                    ):
                        self._conn.execute("ROLLBACK")
                        raise ValueError(
                            f"operation_id {operation_id} already exists with conflicting "
                            f"scope or payload; duplicate operation identity is rejected"
                        )
                    # Same operation, same scope and payload: idempotent re-log, no-op.
                    self._conn.execute("COMMIT")
                    return
                self._conn.execute(
                    """
                    INSERT INTO config_operation_log
                    (operation_id, config_id, kind, status, created_at, updated_at, payload)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        operation_id,
                        config_id,
                        kind,
                        status,
                        _iso(at_dt),
                        _iso(at_dt),
                        json.dumps(payload, sort_keys=True),
                    ),
                )
                self._conn.execute("COMMIT")
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.OperationalError:
                    pass
                raise

    def get_operation(self, operation_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM config_operation_log WHERE operation_id = ?", (operation_id,)
            ).fetchone()
            if row is None:
                return None
            return {
                "operation_id": row["operation_id"],
                "config_id": row["config_id"],
                "kind": row["kind"],
                "status": row["status"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "payload": json.loads(row["payload"]),
            }

    # -- compatibility -----------------------------------------------------

    @property
    def lifecycle(self) -> ConfigurationLifecycle:
        return self._lifecycle


__all__ = [
    "ConfigurationStore",
    "SCHEMA_VERSION",
    "SyntheticApprovalAuthority",
    "SyntheticApplicationDelegate",
]
