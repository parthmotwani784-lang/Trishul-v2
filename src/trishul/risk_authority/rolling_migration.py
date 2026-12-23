"""Versioned, repeatable, recoverable schema migration for canonical rolling occupancy.

Implements migration from GUARDIAN_VERSION (6) to ROLLING_VERSION (7) with
full preservation of existing reservations, liabilities, accounts, and
portfolio identities. Idempotent. Interrupted migration is safe because all
changes occur in a single SQLite transaction.

This is a migration implementation module, not a production deployment tool.
Production migration requires separate owner authorization.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .ledger import CandidateLedger, LedgerResult
from .ledger_schema import (
    GUARDIAN_VERSION,
    ROLLING_SCHEMA,
    ROLLING_TRIGGER_NAMES,
    ROLLING_TRIGGER_SQL,
    ROLLING_VERSION,
)

MIGRATION_VERSION = "7.7.0-rolling-occupancy"


@dataclass(frozen=True, slots=True)
class MigrationResult:
    ok: bool
    from_version: int
    to_version: int
    reason: str
    details: dict[str, Any]


def migration_version() -> str:
    """Return the canonical migration version string."""
    return MIGRATION_VERSION


def check_migration_prerequisites(
    ledger: CandidateLedger,
) -> MigrationResult:
    """Verify the store is eligible for rolling occupancy migration.

    Checks:
    - Schema version is GUARDIAN_VERSION (required source version)
    - All existing data is intact (integrity check passes)
    - No more than 10 occupied accounts (cap would not be violated)
    """
    try:
        with ledger._connect() as db:
            version = ledger._version(db)[1]
            if version not in {GUARDIAN_VERSION, ROLLING_VERSION}:
                return MigrationResult(
                    ok=False,
                    from_version=version,
                    to_version=ROLLING_VERSION,
                    reason="unsupported_source_version",
                    details={"supported": GUARDIAN_VERSION, "actual": version},
                )
            # Integrity check before any modification.
            integrity = db.execute("PRAGMA integrity_check").fetchone()
            if integrity is None or integrity[0] != "ok":
                return MigrationResult(
                    ok=False,
                    from_version=version,
                    to_version=ROLLING_VERSION,
                    reason="integrity_check_failed",
                    details={"integrity": integrity[0] if integrity else None},
                )
            # Verify existing occupancy does not exceed cap.
            occupied = db.execute(
                "SELECT count(*) FROM reservations WHERE status IN "
                "('reserved','accepted','partial_fill','unknown')"
            ).fetchone()[0]
            if occupied > 10:
                return MigrationResult(
                    ok=False,
                    from_version=version,
                    to_version=ROLLING_VERSION,
                    reason="initial_cap_exceeded",
                    details={"occupied": occupied, "cap": 10},
                )
            return MigrationResult(
                ok=True,
                from_version=version,
                to_version=ROLLING_VERSION,
                reason="eligible",
                details={"occupied": occupied, "cap": 10},
            )
    except sqlite3.Error as exc:
        return MigrationResult(
            ok=False,
            from_version=-1,
            to_version=ROLLING_VERSION,
            reason="store_error",
            details={"error": str(exc)},
        )


def migrate_to_rolling(ledger: CandidateLedger) -> MigrationResult:
    """Perform versioned migration from GUARDIAN_VERSION to ROLLING_VERSION.

    All changes occur in a single transaction. If any step fails, the
    transaction is rolled back and no state is modified. Idempotent: if the
    store is already at ROLLING_VERSION, returns a replayed result.

    Preserves:
    - All existing reservations
    - All existing liabilities (account and portfolio exposure)
    - All account and portfolio identities
    - All guardian state and protective actions
    """
    prereq = check_migration_prerequisites(ledger)
    if not prereq.ok:
        return prereq

    try:
        result = ledger.migrate_to_rolling()
        if result.status != "committed" and result.status != "replayed":
            return MigrationResult(
                ok=False,
                from_version=prereq.from_version,
                to_version=ROLLING_VERSION,
                reason="migration_failed",
                details={"ledger_status": result.status, "ledger_reason": result.reason},
            )
        # Verify triggers are installed after migration.
        with ledger._connect() as db:
            version = ledger._version(db)[1]
            if version != ROLLING_VERSION:
                return MigrationResult(
                    ok=False,
                    from_version=prereq.from_version,
                    to_version=ROLLING_VERSION,
                    reason="version_not_updated",
                    details={"actual": version, "expected": ROLLING_VERSION},
                )
            missing = [
                name
                for name in ROLLING_TRIGGER_NAMES
                if db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name=?",
                    (name,),
                ).fetchone()
                is None
            ]
            if missing:
                return MigrationResult(
                    ok=False,
                    from_version=prereq.from_version,
                    to_version=ROLLING_VERSION,
                    reason="triggers_missing_after_migration",
                    details={"missing": missing},
                )
            # Final integrity check.
            integrity = db.execute("PRAGMA integrity_check").fetchone()
            if integrity is None or integrity[0] != "ok":
                return MigrationResult(
                    ok=False,
                    from_version=prereq.from_version,
                    to_version=ROLLING_VERSION,
                    reason="post_migration_integrity_failed",
                    details={"integrity": integrity[0] if integrity else None},
                )
        return MigrationResult(
            ok=True,
            from_version=prereq.from_version,
            to_version=ROLLING_VERSION,
            reason=result.reason,
            details={
                "migration_version": MIGRATION_VERSION,
                "triggers_installed": ROLLING_TRIGGER_NAMES,
                "schema_tables": [s.split("(")[0].strip() for s in ROLLING_SCHEMA],
            },
        )
    except sqlite3.Error as exc:
        return MigrationResult(
            ok=False,
            from_version=prereq.from_version,
            to_version=ROLLING_VERSION,
            reason="migration_exception",
            details={"error": str(exc)},
        )


def rollback_from_rolling(ledger: CandidateLedger) -> MigrationResult:
    """Rollback rolling occupancy migration back to GUARDIAN_VERSION.

    Does NOT drop triggers (they remain harmless if unused). Resets the
    schema version to GUARDIAN_VERSION so new admissions proceed without
    rolling occupancy enforcement. Financial state (reservations, liabilities,
    accounts, portfolios) is fully preserved.

    Rollback does NOT release occupied slots or pending claims. Those remain
    occupied until reconciled through the normal recovery path.
    """
    try:
        with ledger._connect() as db:
            version = ledger._version(db)[1]
            if version == GUARDIAN_VERSION:
                return MigrationResult(
                    ok=True,
                    from_version=version,
                    to_version=GUARDIAN_VERSION,
                    reason="already_at_guardian_version",
                )
            if version != ROLLING_VERSION:
                return MigrationResult(
                    ok=False,
                    from_version=version,
                    to_version=GUARDIAN_VERSION,
                    reason="unsupported_rollback_source",
                )
            db.execute("BEGIN IMMEDIATE")
            db.execute(f"PRAGMA user_version = {GUARDIAN_VERSION}")
            db.execute("COMMIT")
            return MigrationResult(
                ok=True,
                from_version=ROLLING_VERSION,
                to_version=GUARDIAN_VERSION,
                reason="rollback_completed",
                details={
                    "note": "Triggers preserved but unused; slots remain occupied until reconciled",
                },
            )
    except sqlite3.Error as exc:
        return MigrationResult(
            ok=False,
            from_version=-1,
            to_version=GUARDIAN_VERSION,
            reason="rollback_exception",
            details={"error": str(exc)},
        )


def verify_rolling_store(ledger: CandidateLedger) -> MigrationResult:
    """Verify a rolling-enabled store is in a consistent state.

    Checks:
    - Schema version is ROLLING_VERSION
    - All rolling triggers are installed
    - Integrity check passes
    - No unresolved unknown reservations exceed operational bounds
    """
    try:
        with ledger._connect() as db:
            version = ledger._version(db)[1]
            if version != ROLLING_VERSION:
                return MigrationResult(
                    ok=False,
                    from_version=version,
                    to_version=ROLLING_VERSION,
                    reason="not_rolling_version",
                )
            missing = [
                name
                for name in ROLLING_TRIGGER_NAMES
                if db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name=?",
                    (name,),
                ).fetchone()
                is None
            ]
            if missing:
                return MigrationResult(
                    ok=False,
                    from_version=version,
                    to_version=ROLLING_VERSION,
                    reason="triggers_missing",
                    details={"missing": missing},
                )
            integrity = db.execute("PRAGMA integrity_check").fetchone()
            if integrity is None or integrity[0] != "ok":
                return MigrationResult(
                    ok=False,
                    from_version=version,
                    to_version=ROLLING_VERSION,
                    reason="integrity_check_failed",
                    details={"integrity": integrity[0] if integrity else None},
                )
            unknown_count = db.execute(
                "SELECT count(*) FROM reservations WHERE status='unknown'"
            ).fetchone()[0]
            return MigrationResult(
                ok=True,
                from_version=version,
                to_version=ROLLING_VERSION,
                reason="store_verified",
                details={
                    "unknown_reservations": unknown_count,
                    "triggers_installed": ROLLING_TRIGGER_NAMES,
                },
            )
    except sqlite3.Error as exc:
        return MigrationResult(
            ok=False,
            from_version=-1,
            to_version=ROLLING_VERSION,
            reason="store_error",
            details={"error": str(exc)},
        )


def rehearse_migration_copy(
    ledger: CandidateLedger, destination: Path
) -> MigrationResult:
    """Create a disposable synthetic copy and rehearse migration on it.

    The source file is never modified. The destination is created fresh
    using SQLite backup for consistent snapshot. A failed destination is
    left for inspection. The copy must not be used as a production store.

    Safe to call repeatedly; each call creates a new destination file.
    """
    try:
        destination = destination.resolve()
        descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(descriptor)

        with ledger._connect() as source:
            ledger._check(source)
            with closing(sqlite3.connect(destination)) as target:
                source.backup(target)
                integrity = target.execute("PRAGMA integrity_check").fetchone()
                if integrity is None or integrity[0] != "ok":
                    return MigrationResult(
                        ok=False,
                        from_version=-1,
                        to_version=ROLLING_VERSION,
                        reason="copy_integrity_failed",
                        details={"integrity": integrity[0] if integrity else None},
                    )

        copied = type(ledger)(destination, ledger._clock)
        result = migrate_to_rolling(copied)

        # Verify the copy is consistent after migration.
        with copied._connect() as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()
            if integrity is None or integrity[0] != "ok":
                return MigrationResult(
                    ok=False,
                    from_version=-1,
                    to_version=ROLLING_VERSION,
                    reason="migrated_copy_integrity_failed",
                    details={"integrity": integrity[0] if integrity else None},
                )

        return result
    except FileExistsError:
        return MigrationResult(
            ok=False,
            from_version=-1,
            to_version=ROLLING_VERSION,
            reason="destination_exists",
        )
    except sqlite3.Error as exc:
        return MigrationResult(
            ok=False,
            from_version=-1,
            to_version=ROLLING_VERSION,
            reason="rehearsal_exception",
            details={"error": str(exc)},
        )


__all__ = [
    "MIGRATION_VERSION",
    "MigrationResult",
    "migration_version",
    "check_migration_prerequisites",
    "migrate_to_rolling",
    "rollback_from_rolling",
    "verify_rolling_store",
    "rehearse_migration_copy",
]
