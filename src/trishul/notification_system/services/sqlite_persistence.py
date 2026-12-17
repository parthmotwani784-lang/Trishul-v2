"""SQLite-based durable notification persistence with restart recovery."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

from trishul.contracts.types import Identifier, UtcTime
from trishul.ports.clock import Clock

from ..contracts.notification import (
    NotificationEnvelope,
    NotificationOutbox,
)
from ..contracts.types import (
    DeduplicationKey,
    DeliveryAttempt,
    NotificationStatus,
    PersistResult,
)
from ..ports.persistence import NotificationPersistencePort

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;

-- Envelopes table
CREATE TABLE IF NOT EXISTS envelopes (
    environment TEXT NOT NULL,
    producer_id TEXT NOT NULL,
    notification_id TEXT NOT NULL,
    envelope_json TEXT NOT NULL,
    content_digest TEXT NOT NULL,
    delivery_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (environment, producer_id, notification_id)
);

CREATE INDEX IF NOT EXISTS idx_envelopes_status ON envelopes(delivery_status);
CREATE INDEX IF NOT EXISTS idx_envelopes_account ON envelopes(
    json_extract(envelope_json, '$.payload.account_id')
);
CREATE INDEX IF NOT EXISTS idx_envelopes_created ON envelopes(created_at);

-- Outbox table
CREATE TABLE IF NOT EXISTS outbox (
    outbox_id TEXT PRIMARY KEY,
    notification_id TEXT NOT NULL UNIQUE,
    envelope_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts_json TEXT NOT NULL DEFAULT '[]',
    next_retry_at TEXT,
    expires_at TEXT,
    dead_letter_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_outbox_status ON outbox(status);
CREATE INDEX IF NOT EXISTS idx_outbox_priority ON outbox(
    json_extract(envelope_json, '$.payload.priority')
);
CREATE INDEX IF NOT EXISTS idx_outbox_next_retry ON outbox(next_retry_at);
CREATE INDEX IF NOT EXISTS idx_outbox_expires ON outbox(expires_at);

-- Deduplication table
CREATE TABLE IF NOT EXISTS deduplication (
    key_hash TEXT PRIMARY KEY,
    key_json TEXT NOT NULL,
    notification_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_dedup_expires ON deduplication(expires_at);

-- Dead letter table
CREATE TABLE IF NOT EXISTS dead_letter (
    outbox_id TEXT PRIMARY KEY,
    envelope_json TEXT NOT NULL,
    attempts_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    moved_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Metrics table
CREATE TABLE IF NOT EXISTS metrics (
    metric_name TEXT NOT NULL,
    metric_labels TEXT NOT NULL DEFAULT '{}',
    metric_value REAL NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (metric_name, metric_labels, recorded_at)
);
"""


class SQLiteNotificationPersistence(NotificationPersistencePort):
    """SQLite-backed durable persistence for notification system.

    Provides ACID guarantees for notification lifecycle with outbox pattern
    for reliable delivery. Survives process restarts.
    """

    def __init__(
        self,
        db_path: str | Path = "./notification_data/notification.db",
        *,
        clock: Clock | None = None,
        max_queue_size: int = 10000,
    ):
        """Initialize SQLite persistence.

        Args:
            db_path: Path to SQLite database file
            clock: Optional clock for deterministic time operations
            max_queue_size: Maximum pending outbox entries (backpressure)
        """
        self.db_path = Path(db_path)
        self._clock = clock
        self._max_queue_size = max_queue_size
        self._lock = asyncio.Lock()
        self._conn: aiosqlite.Connection | None = None
        self._initialized = False

    async def _ensure_initialized(self) -> aiosqlite.Connection:
        """Lazy initialization of database connection and schema.

        Returns:
            The database connection (guaranteed non-None after initialization)
        """
        if self._initialized:
            assert self._conn is not None
            return self._conn

        async with self._lock:
            if self._initialized:
                assert self._conn is not None
                return self._conn

            # Ensure directory exists
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

            # Open connection
            self._conn = await aiosqlite.connect(
                self.db_path,
                timeout=30.0,
                isolation_level=None,  # autocommit mode
            )
            self._conn.row_factory = aiosqlite.Row

            # Apply schema
            await self._conn.executescript(SCHEMA)
            await self._conn.commit()

            self._initialized = True
            assert self._conn is not None
            return self._conn

    def _now(self) -> datetime:
        """Get current UTC time using injected clock or system clock."""
        if self._clock:
            return self._clock.now_utc()
        return datetime.now(UTC)

    def _now_iso(self) -> str:
        """Get current time as ISO string."""
        return self._now().isoformat()

    async def close(self) -> None:
        """Close database connection."""
        if self._conn:
            await self._conn.close()
            self._conn = None
            self._initialized = False

    # Envelope storage
    async def store_envelope(self, envelope: NotificationEnvelope) -> PersistResult:
        """Store a notification envelope with content deduplication."""
        conn = await self._ensure_initialized()

        key = envelope.identity
        content_digest = envelope.content_digest()
        delivery_status = envelope.payload.delivery_status.value
        created_at = envelope.received_at.isoformat()

        async with self._lock:
            # Check for existing
            async with conn.execute(
                "SELECT content_digest FROM envelopes WHERE environment = ? AND producer_id = ? AND notification_id = ?",
                (key[0], key[1], key[2]),
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    if row["content_digest"] == content_digest:
                        return "duplicate"
                    return "conflict"

            # Insert new envelope
            await conn.execute(
                """
                INSERT INTO envelopes (environment, producer_id, notification_id, envelope_json, content_digest, delivery_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key[0],
                    key[1],
                    key[2],
                    envelope.model_dump_json(),
                    content_digest,
                    delivery_status,
                    created_at,
                ),
            )
            await conn.commit()
            return "stored"

    async def get_envelope(
        self,
        environment: str,
        producer_id: Identifier,
        notification_id: Identifier,
    ) -> NotificationEnvelope | None:
        """Retrieve an envelope by identity."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            "SELECT envelope_json FROM envelopes WHERE environment = ? AND producer_id = ? AND notification_id = ?",
            (environment, producer_id, notification_id),
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            return NotificationEnvelope.model_validate_json(row["envelope_json"])

    async def update_envelope_status(
        self,
        environment: str,
        producer_id: Identifier,
        notification_id: Identifier,
        status: NotificationStatus,
        *,
        delivery_attempt: DeliveryAttempt | None = None,
    ) -> PersistResult:
        """Update envelope delivery status and record attempt."""
        conn = await self._ensure_initialized()

        async with self._lock:
            # Get current envelope
            async with conn.execute(
                "SELECT envelope_json FROM envelopes WHERE environment = ? AND producer_id = ? AND notification_id = ?",
                (environment, producer_id, notification_id),
            ) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return "not_found"

            envelope = NotificationEnvelope.model_validate_json(row["envelope_json"])

            # Update payload status immutably
            new_payload = envelope.payload.model_copy(update={"delivery_status": status})
            if delivery_attempt:
                new_payload = new_payload.model_copy(update={
                    "delivery_attempts": envelope.payload.delivery_attempts + 1,
                    "last_attempt_at": delivery_attempt.completed_at,
                })

            new_envelope = envelope.model_copy(update={"payload": new_payload})
            new_digest = new_envelope.content_digest()

            await conn.execute(
                """
                UPDATE envelopes
                SET envelope_json = ?, content_digest = ?, delivery_status = ?
                WHERE environment = ? AND producer_id = ? AND notification_id = ?
                """,
                (
                    new_envelope.model_dump_json(),
                    new_digest,
                    status.value,
                    environment,
                    producer_id,
                    notification_id,
                ),
            )
            await conn.commit()
            return "updated"

    # Outbox pattern
    async def write_outbox(self, outbox: NotificationOutbox) -> PersistResult:
        """Write notification to durable outbox with backpressure."""
        conn = await self._ensure_initialized()

        async with self._lock:
            # Check backpressure
            async with conn.execute(
                "SELECT COUNT(*) as cnt FROM outbox WHERE status = 'pending'"
            ) as cursor:
                row = await cursor.fetchone()
                if row and row["cnt"] >= self._max_queue_size:
                    return "conflict"  # Backpressure signal

            # Check for existing
            async with conn.execute(
                "SELECT envelope_json FROM outbox WHERE outbox_id = ?",
                (outbox.outbox_id,),
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    existing = NotificationOutbox.model_validate_json(row["envelope_json"])
                    if existing.content_digest() == outbox.content_digest():
                        return "duplicate"
                    return "conflict"

            # Insert new outbox entry
            await conn.execute(
                """
                INSERT INTO outbox (outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    outbox.outbox_id,
                    outbox.notification_id,
                    outbox.envelope.model_dump_json(),
                    outbox.status,
                    json.dumps([a.model_dump(mode="json") for a in outbox.attempts]),
                    outbox.next_retry_at.isoformat() if outbox.next_retry_at else None,
                    outbox.expires_at.isoformat() if outbox.expires_at else None,
                    outbox.created_at.isoformat(),
                    outbox.updated_at.isoformat(),
                ),
            )
            await conn.commit()
            return "stored"

    async def read_outbox(self, outbox_id: Identifier) -> NotificationOutbox | None:
        """Read outbox entry by ID."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            "SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at FROM outbox WHERE outbox_id = ?",
            (outbox_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            return self._row_to_outbox(row)

    async def read_outbox_by_notification_id(
        self,
        notification_id: Identifier,
    ) -> NotificationOutbox | None:
        """Read outbox entry by notification ID."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            "SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at FROM outbox WHERE notification_id = ?",
            (notification_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            return self._row_to_outbox(row)

    def _row_to_outbox(self, row: aiosqlite.Row) -> NotificationOutbox:
        """Convert database row to NotificationOutbox."""
        attempts = []
        if row["attempts_json"]:
            for a in json.loads(row["attempts_json"]):
                attempts.append(DeliveryAttempt(**a))

        return NotificationOutbox(
            schema_version=1,
            outbox_id=row["outbox_id"],
            notification_id=row["notification_id"],
            envelope=NotificationEnvelope.model_validate_json(row["envelope_json"]),
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            attempts=attempts,
            next_retry_at=datetime.fromisoformat(row["next_retry_at"]) if row["next_retry_at"] else None,
            expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
            dead_letter_reason=row["dead_letter_reason"],
        )

    async def update_outbox(self, outbox: NotificationOutbox) -> PersistResult:
        """Update outbox entry with immutable copy semantics."""
        conn = await self._ensure_initialized()

        async with self._lock:
            # Verify exists
            async with conn.execute(
                "SELECT outbox_id FROM outbox WHERE outbox_id = ?",
                (outbox.outbox_id,),
            ) as cursor:
                if not await cursor.fetchone():
                    return "not_found"

            await conn.execute(
                """
                UPDATE outbox
                SET envelope_json = ?, status = ?, attempts_json = ?, next_retry_at = ?,
                    expires_at = ?, dead_letter_reason = ?, updated_at = ?
                WHERE outbox_id = ?
                """,
                (
                    outbox.envelope.model_dump_json(),
                    outbox.status,
                    json.dumps([a.model_dump(mode="json") for a in outbox.attempts]),
                    outbox.next_retry_at.isoformat() if outbox.next_retry_at else None,
                    outbox.expires_at.isoformat() if outbox.expires_at else None,
                    outbox.dead_letter_reason,
                    outbox.updated_at.isoformat(),
                    outbox.outbox_id,
                ),
            )
            await conn.commit()
            return "updated"

    async def get_pending_outbox(
        self,
        *,
        limit: int = 100,
        priority: str | None = None,
        older_than: UtcTime | None = None,
    ) -> list[NotificationOutbox]:
        """Get pending outbox entries for dispatch, ordered by priority and age."""
        conn = await self._ensure_initialized()

        query = """
            SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at
            FROM outbox
            WHERE status = 'pending'
        """
        params: list[Any] = []

        if older_than:
            query += " AND created_at < ?"
            params.append(older_than.isoformat())

        if priority:
            query += " AND json_extract(envelope_json, '$.payload.priority') = ?"
            params.append(priority)

        # Order by priority (P0 first) then by created_at (oldest first)
        query += """
            ORDER BY
                CASE json_extract(envelope_json, '$.payload.priority')
                    WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 WHEN 'P2' THEN 2
                    WHEN 'P3' THEN 3 WHEN 'P4' THEN 4 ELSE 5 END,
                created_at ASC
            LIMIT ?
        """
        params.append(limit)

        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_outbox(row) for row in rows]

    async def get_oldest_pending_age(self) -> float | None:
        """Get age in seconds of oldest pending notification."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            "SELECT created_at FROM outbox WHERE status = 'pending' ORDER BY created_at ASC LIMIT 1"
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None

        created = datetime.fromisoformat(row["created_at"])
        now = self._now()
        return (now - created).total_seconds()

    async def get_expired_outbox(
        self,
        *,
        limit: int = 100,
        before: UtcTime,
    ) -> list[NotificationOutbox]:
        """Get expired outbox entries for cleanup."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            """
            SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at
            FROM outbox
            WHERE expires_at IS NOT NULL AND expires_at < ? AND status IN ('pending', 'queued', 'dispatching')
            ORDER BY expires_at ASC
            LIMIT ?
            """,
            (before.isoformat(), limit),
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_outbox(row) for row in rows]

    async def get_expired_outbox_auto(
        self,
        *,
        limit: int = 100,
    ) -> list[NotificationOutbox]:
        """Get expired outbox entries using current clock time."""
        return await self.get_expired_outbox(limit=limit, before=self._now())

    # Deduplication with atomic check-and-set
    async def check_deduplication(
        self,
        key: DeduplicationKey,
        *,
        window_seconds: int,
    ) -> bool:
        """Check if a notification with this deduplication key exists in window."""
        conn = await self._ensure_initialized()

        key_hash = self._hash_key(key)

        async with self._lock:
            # Clean expired entries first
            await conn.execute(
                "DELETE FROM deduplication WHERE expires_at < ?",
                (self._now_iso(),),
            )

            async with conn.execute(
                "SELECT notification_id FROM deduplication WHERE key_hash = ?",
                (key_hash,),
            ) as cursor:
                row = await cursor.fetchone()
                return row is not None

    async def record_deduplication(
        self,
        key: DeduplicationKey,
        notification_id: Identifier,
        *,
        expires_at: UtcTime,
    ) -> PersistResult:
        """Record a deduplication key atomically."""
        conn = await self._ensure_initialized()

        key_hash = self._hash_key(key)
        key_json = key.model_dump_json()

        async with self._lock:
            # Use INSERT OR IGNORE for atomic deduplication
            result = await conn.execute(
                """
                INSERT OR IGNORE INTO deduplication (key_hash, key_json, notification_id, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (key_hash, key_json, notification_id, expires_at.isoformat()),
            )
            await conn.commit()

            if result.rowcount == 0:
                return "duplicate"
            return "stored"

    def _hash_key(self, key: DeduplicationKey) -> str:
        """Generate SHA-256 hash of deduplication key."""
        import hashlib
        return hashlib.sha256(key.to_string().encode()).hexdigest()

    # Dead letter
    async def move_to_dead_letter(
        self,
        outbox_id: Identifier,
        reason: str,
    ) -> PersistResult:
        """Move a failed notification to dead letter storage atomically."""
        conn = await self._ensure_initialized()

        async with self._lock:
            # Get outbox entry
            async with conn.execute(
                "SELECT outbox_id, notification_id, envelope_json, attempts_json, created_at FROM outbox WHERE outbox_id = ?",
                (outbox_id,),
            ) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return "not_found"

            # Insert into dead letter
            await conn.execute(
                """
                INSERT INTO dead_letter (outbox_id, envelope_json, attempts_json, reason, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    row["outbox_id"],
                    row["envelope_json"],
                    row["attempts_json"],
                    reason,
                    row["created_at"],
                ),
            )

            # Delete from outbox
            await conn.execute(
                "DELETE FROM outbox WHERE outbox_id = ?",
                (outbox_id,),
            )
            await conn.commit()
            return "stored"

    async def get_dead_letter(self, outbox_id: Identifier) -> NotificationOutbox | None:
        """Retrieve a dead letter entry."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            "SELECT outbox_id, envelope_json, attempts_json, reason, created_at, moved_at FROM dead_letter WHERE outbox_id = ?",
            (outbox_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None

            attempts = []
            if row["attempts_json"]:
                for a in json.loads(row["attempts_json"]):
                    attempts.append(DeliveryAttempt(**a))

            return NotificationOutbox(
                schema_version=1,
                outbox_id=row["outbox_id"],
                notification_id="",  # Will be extracted from envelope
                envelope=NotificationEnvelope.model_validate_json(row["envelope_json"]),
                status="dead_letter",
                created_at=datetime.fromisoformat(row["created_at"]),
                updated_at=datetime.fromisoformat(row["moved_at"]),
                attempts=attempts,
                dead_letter_reason=row["reason"],
            )

    # Queries
    async def count_by_status(
        self,
        status: NotificationStatus,
        *,
        since: UtcTime | None = None,
        account_id: Identifier | None = None,
    ) -> int:
        """Count notifications by status with optional filters."""
        conn = await self._ensure_initialized()

        query = "SELECT COUNT(*) as cnt FROM envelopes WHERE delivery_status = ?"
        params: list[Any] = [status.value]

        if since:
            query += " AND created_at >= ?"
            params.append(since.isoformat())

        if account_id:
            query += " AND json_extract(envelope_json, '$.payload.account_id') = ?"
            params.append(account_id)

        async with conn.execute(query, params) as cursor:
            row = await cursor.fetchone()
            return row["cnt"] if row else 0

    async def count_by_account(
        self,
        account_id: Identifier,
        *,
        since: UtcTime | None = None,
    ) -> dict[NotificationStatus, int]:
        """Get notification counts by status for an account."""
        conn = await self._ensure_initialized()

        query = "SELECT delivery_status, COUNT(*) as cnt FROM envelopes WHERE json_extract(envelope_json, '$.payload.account_id') = ?"
        params: list[Any] = [account_id]

        if since:
            query += " AND created_at >= ?"
            params.append(since.isoformat())

        query += " GROUP BY delivery_status"

        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return {NotificationStatus(row["delivery_status"]): row["cnt"] for row in rows}

    # Recovery methods for restart
    async def recover_pending_outbox(
        self,
        *,
        limit: int = 1000,
    ) -> list[NotificationOutbox]:
        """Recover pending/queued/dispatching outbox entries after restart."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            """
            SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at
            FROM outbox
            WHERE status IN ('pending', 'queued', 'dispatching')
            ORDER BY
                CASE json_extract(envelope_json, '$.payload.priority')
                    WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 WHEN 'P2' THEN 2
                    WHEN 'P3' THEN 3 WHEN 'P4' THEN 4 ELSE 5 END,
                created_at ASC
            LIMIT ?
            """,
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_outbox(row) for row in rows]

    async def recover_stale_dispatching(
        self,
        *,
        stale_threshold_seconds: float = 300.0,
        limit: int = 100,
    ) -> int:
        """Recover entries stuck in dispatching state (crashed mid-delivery) by resetting to pending."""
        conn = await self._ensure_initialized()

        cutoff = self._now().timestamp() - stale_threshold_seconds
        cutoff_iso = datetime.fromtimestamp(cutoff, UTC).isoformat()

        async with self._lock:
            result = await conn.execute(
                """
                UPDATE outbox
                SET status = 'pending', updated_at = ?
                WHERE status = 'dispatching' AND updated_at < ?
                LIMIT ?
                """,
                (self._now_iso(), cutoff_iso, limit),
            )
            await conn.commit()
            return result.rowcount

    async def reset_stale_dispatching(self) -> int:
        """Reset stale dispatching entries back to pending for retry."""
        conn = await self._ensure_initialized()

        cutoff = self._now().timestamp() - 300.0  # 5 minutes
        cutoff_iso = datetime.fromtimestamp(cutoff, UTC).isoformat()

        async with self._lock:
            result = await conn.execute(
                """
                UPDATE outbox
                SET status = 'pending', updated_at = ?
                WHERE status = 'dispatching' AND updated_at < ?
                """,
                (self._now_iso(), cutoff_iso),
            )
            await conn.commit()
            return result.rowcount

    # Queue depth for monitoring
    async def get_queue_depth(self, priority: str | None = None) -> int:
        """Get current pending queue depth."""
        conn = await self._ensure_initialized()

        if priority:
            async with conn.execute(
                "SELECT COUNT(*) as cnt FROM outbox WHERE status = 'pending' AND json_extract(envelope_json, '$.payload.priority') = ?",
                (priority,),
            ) as cursor:
                row = await cursor.fetchone()
                return row["cnt"] if row else 0

        async with conn.execute(
            "SELECT COUNT(*) as cnt FROM outbox WHERE status = 'pending'"
        ) as cursor:
            row = await cursor.fetchone()
            return row["cnt"] if row else 0

    # Vacuum for maintenance
    async def vacuum(self) -> None:
        """Vacuum database to reclaim space."""
        conn = await self._ensure_initialized()
        await conn.execute("VACUUM")
        await conn.commit()