"""SQLite-based durable notification persistence with restart recovery."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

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
    DeliveryProvider,
    NotificationPriority,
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
    updated_at TEXT NOT NULL,
    recipient_status_json TEXT NOT NULL DEFAULT '{}',
    recipient_provider_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS dispatch_leases (
    outbox_id TEXT PRIMARY KEY, token TEXT NOT NULL, expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_workers (
    operation_id TEXT PRIMARY KEY,
    outbox_id TEXT NOT NULL,
    claim_token TEXT NOT NULL,
    binding_json TEXT NOT NULL,
    state TEXT NOT NULL,
    acceptance_json TEXT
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
                timeout=2.0,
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

    async def execute_atomic(
        self, operations: list[tuple[str, tuple[Any, ...]]]
    ) -> list[PersistResult]:
        """Execute multiple operations atomically in a single transaction.

        Args:
            operations: List of (sql, params) tuples to execute

        Returns:
            List of PersistResult for each operation
        """
        conn = await self._ensure_initialized()

        async with self._lock:
            results: list[PersistResult] = []
            try:
                await conn.execute("BEGIN IMMEDIATE")
                for sql, params in operations:
                    cursor = await conn.execute(sql, params)
                    if cursor.rowcount > 0:
                        results.append("stored")
                    else:
                        results.append("not_found")
                await conn.commit()
            except Exception:
                await conn.rollback()
                raise
            return results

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
                new_payload = new_payload.model_copy(
                    update={
                        "delivery_attempts": envelope.payload.delivery_attempts + 1,
                        "last_attempt_at": delivery_attempt.completed_at,
                    }
                )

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
                INSERT INTO outbox (outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, created_at, updated_at, recipient_status_json, recipient_provider_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    json.dumps(outbox.recipient_status),
                    json.dumps(outbox.recipient_provider),
                ),
            )
            await conn.commit()
            return "stored"

    async def intake_event_atomic(
        self,
        envelope: NotificationEnvelope,
        outbox: NotificationOutbox,
        dedup_key: DeduplicationKey | None,
        received_at: UtcTime,
        priority: NotificationPriority,
        *,
        bypass_p0_queue_protection: bool = False,
    ) -> tuple[PersistResult, PersistResult, PersistResult]:
        """Atomically persist envelope, deduplication, and outbox in a single transaction.

        This ensures that all three are persisted together, or none are (rolled back on failure).
        This prevents the inconsistency where an envelope is accepted but the outbox entry is missing,
        which would cause the dispatch system to never deliver the notification.

        Returns:
            Tuple of (envelope_result, dedup_result, outbox_result)
        """
        conn = await self._ensure_initialized()

        content_digest = envelope.content_digest()
        content_digest_hex = (
            content_digest.hex() if hasattr(content_digest, "hex") else content_digest
        )

        env_result: PersistResult = "stored"
        dedup_result: PersistResult = "stored"
        outbox_result: PersistResult = "stored"

        async with self._lock:
            try:
                await conn.execute("BEGIN IMMEDIATE")

                # 1. Check for existing envelope (dedup)
                key_tuple = (envelope.identity[0], envelope.identity[1], envelope.identity[2])
                async with conn.execute(
                    "SELECT content_digest FROM envelopes WHERE environment = ? AND producer_id = ? AND notification_id = ?",
                    (key_tuple[0], key_tuple[1], key_tuple[2]),
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        if row["content_digest"] == content_digest_hex:
                            env_result = "duplicate"
                        else:
                            env_result = "conflict"
                    else:
                        # Insert new envelope
                        await conn.execute(
                            """
                            INSERT INTO envelopes (environment, producer_id, notification_id, envelope_json, content_digest, delivery_status, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                key_tuple[0],
                                key_tuple[1],
                                key_tuple[2],
                                envelope.model_dump_json(),
                                content_digest_hex,
                                envelope.payload.delivery_status.value,
                                received_at.isoformat(),
                            ),
                        )
                        env_result = "stored"

                # If envelope was duplicate/conflict, don't proceed
                if env_result != "stored":
                    await conn.rollback()
                    return (env_result, "duplicate", "not_attempted")

                # 2. Record deduplication key (if provided)
                if dedup_key:
                    key_hash = self._hash_key(dedup_key)
                    key_json = dedup_key.model_dump_json()
                    expires_at = received_at
                    if envelope.payload.expiration_policy.expires_at:
                        expires_at = envelope.payload.expiration_policy.expires_at

                    dedup_cursor = await conn.execute(
                        """
                        INSERT OR IGNORE INTO deduplication (key_hash, key_json, notification_id, expires_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (key_hash, key_json, envelope.notification_id, expires_at.isoformat()),
                    )
                    if dedup_cursor.rowcount > 0:
                        dedup_result = "stored"
                    else:
                        dedup_result = "duplicate"
                        await conn.rollback()
                        return (env_result, dedup_result, "not_attempted")

                # 3. Write to outbox with backpressure check
                # For P0 notifications, skip queue saturation check
                # Reserve finite headroom for P0 above the routine capacity.
                capacity = self._max_queue_size
                if priority.value == "P0":
                    capacity += max(1, min(capacity // 10, 100))
                async with conn.execute(
                    "SELECT COUNT(*) AS cnt FROM outbox WHERE status IN ('pending','failed','dispatching')"
                ) as cursor:
                    row = await cursor.fetchone()
                    if row and row["cnt"] >= capacity:
                        await conn.rollback()
                        return (env_result, dedup_result, "backpressure")

                # Check for existing outbox by outbox_id
                async with conn.execute(
                    "SELECT envelope_json FROM outbox WHERE outbox_id = ?",
                    (outbox.outbox_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        existing = NotificationOutbox.model_validate_json(row["envelope_json"])
                        if existing.content_digest() == outbox.content_digest():
                            outbox_result = "duplicate"
                        else:
                            outbox_result = "conflict"
                        await conn.rollback()
                        return (env_result, dedup_result, outbox_result)

                # Check for existing notification_id in outbox (UNIQUE constraint)
                async with conn.execute(
                    "SELECT notification_id FROM outbox WHERE notification_id = ?",
                    (outbox.notification_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        outbox_result = "conflict"  # notification_id already exists
                        await conn.rollback()
                        return (env_result, dedup_result, outbox_result)

                # Insert new outbox entry
                await conn.execute(
                    """
                    INSERT INTO outbox (outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, created_at, updated_at, recipient_status_json, recipient_provider_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                        json.dumps(outbox.recipient_status),
                        json.dumps(outbox.recipient_provider),
                    ),
                )
                outbox_result = "stored"

                await conn.commit()
                return (env_result, dedup_result, outbox_result)

            except Exception:
                await conn.rollback()
                raise

    async def claim_outbox(self, outbox_id: Identifier) -> NotificationOutbox | None:
        """Claim either new or due work exactly once, including its recipient evidence."""
        conn = await self._ensure_initialized()
        async with self._lock:
            now = self._now()
            await conn.execute("BEGIN IMMEDIATE")
            try:
                async with conn.execute(
                    """SELECT * FROM outbox WHERE outbox_id=? AND status IN ('pending','failed')
                       AND (next_retry_at IS NULL OR next_retry_at<=?)
                       AND (expires_at IS NULL OR expires_at>?)""",
                    (outbox_id, now.isoformat(), now.isoformat()),
                ) as cursor:
                    row = await cursor.fetchone()
                if row is None:
                    await conn.rollback()
                    return None
                token = uuid4().hex
                expiry = now + timedelta(minutes=5)
                await conn.execute(
                    "INSERT INTO dispatch_leases VALUES (?,?,?) ON CONFLICT(outbox_id) "
                    "DO UPDATE SET token=excluded.token, expires_at=excluded.expires_at",
                    (outbox_id, token, expiry.isoformat()),
                )
                await conn.execute(
                    "UPDATE outbox SET status='dispatching',updated_at=? WHERE outbox_id=?",
                    (now.isoformat(), outbox_id),
                )
                await conn.commit()
                return self._row_to_outbox(row).model_copy(
                    update={"status": "dispatching", "dispatch_token": token, "updated_at": now}
                )
            except BaseException:
                await conn.rollback()
                raise

    async def save_claimed(self, outbox: NotificationOutbox) -> bool:
        """Fence recipient attempts and completion with the current unexpired claim."""
        if outbox.dispatch_token is None:
            return False
        conn = await self._ensure_initialized()
        async with self._lock:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                now = self._now_iso()
                async with conn.execute(
                    "SELECT attempts_json,recipient_status_json FROM outbox WHERE outbox_id=?",
                    (outbox.outbox_id,),
                ) as cursor:
                    current = await cursor.fetchone()
                if current is not None:
                    confirmed = {
                        item["attempt_id"]: DeliveryAttempt.model_validate_json(json.dumps(item))
                        for item in json.loads(current[0])
                        if item.get("status") == "success"
                    }
                    merged_attempts = [
                        confirmed.get(item.attempt_id, item) for item in outbox.attempts
                    ]
                    known = {item.attempt_id for item in merged_attempts}
                    merged_attempts.extend(
                        item for key, item in confirmed.items() if key not in known
                    )
                    merged_status = dict(outbox.recipient_status)
                    merged_status.update(
                        {
                            key: value
                            for key, value in json.loads(current[1]).items()
                            if value == "success"
                        }
                    )
                    final_status = outbox.status
                    if (
                        final_status != "dispatching"
                        and merged_status
                        and all(value == "success" for value in merged_status.values())
                    ):
                        final_status = "delivered"
                    updates: dict[str, Any] = {
                        "attempts": merged_attempts,
                        "recipient_status": merged_status,
                        "status": final_status,
                    }
                    if final_status == "delivered":
                        updates.update(dead_letter_reason=None, next_retry_at=None)
                    outbox = outbox.model_copy(update=updates)
                async with conn.execute(
                    """UPDATE outbox SET status=?,attempts_json=?,next_retry_at=?,updated_at=?,
                       recipient_status_json=?,recipient_provider_json=?,dead_letter_reason=?
                       WHERE outbox_id=? AND status='dispatching' AND EXISTS (
                           SELECT 1 FROM dispatch_leases WHERE outbox_id=? AND token=? AND expires_at>?
                       )""",
                    (
                        outbox.status,
                        json.dumps([a.model_dump(mode="json") for a in outbox.attempts]),
                        outbox.next_retry_at.isoformat() if outbox.next_retry_at else None,
                        now,
                        json.dumps(outbox.recipient_status),
                        json.dumps(outbox.recipient_provider),
                        outbox.dead_letter_reason,
                        outbox.outbox_id,
                        outbox.outbox_id,
                        outbox.dispatch_token,
                        now,
                    ),
                ) as cursor:
                    changed = cursor.rowcount == 1
                if changed and outbox.status != "dispatching":
                    await conn.execute(
                        "DELETE FROM dispatch_leases WHERE outbox_id=?", (outbox.outbox_id,)
                    )
                    if outbox.status == "dead_letter":
                        await conn.execute(
                            """INSERT OR REPLACE INTO dead_letter
                               (outbox_id,envelope_json,attempts_json,reason,created_at)
                               SELECT outbox_id,envelope_json,attempts_json,dead_letter_reason,created_at
                               FROM outbox WHERE outbox_id=?""",
                            (outbox.outbox_id,),
                        )
                await conn.commit()
                return changed
            except BaseException:
                await conn.rollback()
                raise

    async def prepare_worker(self, binding: Any, *, capacity: int = 2) -> bool:
        """Reserve bounded execution capacity against the already persisted intent."""
        conn = await self._ensure_initialized()
        async with self._lock:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                async with conn.execute(
                    "SELECT COUNT(*) FROM notification_workers WHERE state!='quiescent'"
                ) as cursor:
                    count = await cursor.fetchone()
                if count is None or count[0] >= capacity:
                    await conn.rollback()
                    return False
                async with conn.execute(
                    """SELECT o.attempts_json FROM outbox o JOIN dispatch_leases d
                       ON o.outbox_id=d.outbox_id WHERE o.outbox_id=?
                       AND o.status='dispatching' AND d.token=? AND d.expires_at>?""",
                    (binding.outbox_id, binding.claim_token, self._now_iso()),
                ) as cursor:
                    row = await cursor.fetchone()
                if row is None or not any(
                    a.get("attempt_id") == binding.attempt_id
                    and a.get("status") == "pending"
                    and a.get("recipient") == binding.recipient_id
                    and a.get("provider") == binding.provider
                    for a in json.loads(row[0])
                ):
                    await conn.rollback()
                    return False
                await conn.execute(
                    "INSERT INTO notification_workers VALUES (?,?,?,?,?,NULL)",
                    (
                        binding.nonce,
                        binding.outbox_id,
                        binding.claim_token,
                        json.dumps(binding.wire()),
                        "prepared",
                    ),
                )
                await conn.commit()
                return True
            except BaseException:
                await conn.rollback()
                raise

    async def permit_worker(self, binding: Any) -> bool:
        conn = await self._ensure_initialized()
        async with self._lock:
            async with conn.execute(
                """SELECT 1 FROM notification_workers w JOIN dispatch_leases d
                   ON w.outbox_id=d.outbox_id JOIN outbox o ON o.outbox_id=w.outbox_id
                   WHERE w.operation_id=? AND w.claim_token=? AND d.token=?
                   AND d.expires_at>? AND o.status='dispatching' AND w.state='prepared'
                   AND w.binding_json=?""",
                (
                    binding.nonce,
                    binding.claim_token,
                    binding.claim_token,
                    self._now_iso(),
                    json.dumps(binding.wire()),
                ),
            ) as cursor:
                return await cursor.fetchone() is not None

    async def accept_worker(self, binding: Any, evidence: dict[str, int | bool]) -> bool:
        """Preserve authoritative acceptance under exact ownership, even during cleanup."""
        conn = await self._ensure_initialized()
        async with self._lock:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                async with conn.execute(
                    """SELECT o.attempts_json,o.recipient_status_json FROM outbox o
                       JOIN dispatch_leases d ON o.outbox_id=d.outbox_id
                       JOIN notification_workers w ON w.outbox_id=o.outbox_id
                       WHERE w.operation_id=? AND w.claim_token=? AND d.token=?
                       AND o.status='dispatching' AND w.binding_json=?""",
                    (
                        binding.nonce,
                        binding.claim_token,
                        binding.claim_token,
                        json.dumps(binding.wire()),
                    ),
                ) as cursor:
                    row = await cursor.fetchone()
                if row is None:
                    await conn.rollback()
                    return False
                attempts = json.loads(row[0])
                matched = False
                for attempt in attempts:
                    if attempt["attempt_id"] == binding.attempt_id:
                        attempt.update(
                            status="success",
                            completed_at=self._now_iso(),
                            retryable=False,
                            response_data={"acceptance": evidence},
                        )
                        matched = True
                if not matched:
                    await conn.rollback()
                    return False
                status = json.loads(row[1])
                status[binding.recipient_id] = "success"
                await conn.execute(
                    "UPDATE outbox SET attempts_json=?,recipient_status_json=? WHERE outbox_id=?",
                    (json.dumps(attempts), json.dumps(status), binding.outbox_id),
                )
                await conn.execute(
                    "UPDATE notification_workers SET acceptance_json=? WHERE operation_id=?",
                    (json.dumps(evidence), binding.nonce),
                )
                await conn.commit()
                return True
            except BaseException:
                await conn.rollback()
                raise

    async def finish_worker(self, binding: Any, *, quiescent: bool) -> bool:
        conn = await self._ensure_initialized()
        async with self._lock:
            async with conn.execute(
                """UPDATE notification_workers SET state=? WHERE operation_id=? AND claim_token=?
                   AND state!='quiescent' AND EXISTS (SELECT 1 FROM dispatch_leases d
                   WHERE d.outbox_id=notification_workers.outbox_id AND d.token=?)""",
                (
                    "quiescent" if quiescent else "quarantined",
                    binding.nonce,
                    binding.claim_token,
                    binding.claim_token,
                ),
            ) as cursor:
                changed = cursor.rowcount == 1
            await conn.commit()
            return changed

    async def worker_still_owned(self, binding: Any) -> bool:
        conn = await self._ensure_initialized()
        async with conn.execute(
            """SELECT 1 FROM notification_workers w JOIN dispatch_leases d
               ON w.outbox_id=d.outbox_id WHERE w.operation_id=? AND w.claim_token=?
               AND d.token=?""",
            (binding.nonce, binding.claim_token, binding.claim_token),
        ) as cursor:
            return await cursor.fetchone() is not None

    async def worker_acceptance(self, binding: Any) -> dict[str, int | bool] | None:
        conn = await self._ensure_initialized()
        async with conn.execute(
            """SELECT w.acceptance_json FROM notification_workers w JOIN dispatch_leases d
               ON w.outbox_id=d.outbox_id WHERE w.operation_id=? AND w.claim_token=? AND d.token=?""",
            (binding.nonce, binding.claim_token, binding.claim_token),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None or row[0] is None:
            return None
        value: dict[str, int | bool] = json.loads(row[0])
        return value

    async def worker_quarantine_count(self) -> int:
        conn = await self._ensure_initialized()
        async with conn.execute(
            "SELECT COUNT(*) FROM notification_workers WHERE state='quarantined'"
        ) as cursor:
            row = await cursor.fetchone()
        return int(row[0]) if row else 0

    async def read_outbox(self, outbox_id: Identifier) -> NotificationOutbox | None:
        """Read outbox entry by ID."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            "SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at, recipient_status_json, recipient_provider_json FROM outbox WHERE outbox_id = ?",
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
            "SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at, recipient_status_json, recipient_provider_json FROM outbox WHERE notification_id = ?",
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
                # Convert provider string to DeliveryProvider enum
                if "provider" in a and isinstance(a["provider"], str):
                    a["provider"] = DeliveryProvider(a["provider"])
                attempts.append(DeliveryAttempt.model_validate_json(json.dumps(a)))

        # Parse recipient status and provider if present
        recipient_status = {}
        recipient_provider = {}
        if "recipient_status_json" in row.keys() and row["recipient_status_json"]:
            recipient_status = json.loads(row["recipient_status_json"])
        if "recipient_provider_json" in row.keys() and row["recipient_provider_json"]:
            recipient_provider = json.loads(row["recipient_provider_json"])

        return NotificationOutbox(
            schema_version=1,
            outbox_id=row["outbox_id"],
            notification_id=row["notification_id"],
            envelope=NotificationEnvelope.model_validate_json(row["envelope_json"]),
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            attempts=attempts,
            next_retry_at=datetime.fromisoformat(row["next_retry_at"])
            if row["next_retry_at"]
            else None,
            expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
            dead_letter_reason=row["dead_letter_reason"],
            recipient_status=recipient_status,
            recipient_provider=recipient_provider,
        )

    async def update_outbox(self, outbox: NotificationOutbox) -> PersistResult:
        """Update outbox entry with immutable copy semantics."""
        conn = await self._ensure_initialized()

        async with self._lock:
            async with conn.execute(
                """
                UPDATE outbox
                SET envelope_json = ?, status = ?, attempts_json = ?, next_retry_at = ?,
                    expires_at = ?, dead_letter_reason = ?, updated_at = ?,
                    recipient_status_json = ?, recipient_provider_json = ?
                WHERE outbox_id = ? AND NOT EXISTS (
                    SELECT 1 FROM dispatch_leases d WHERE d.outbox_id=outbox.outbox_id
                    AND d.expires_at>?
                )
                """,
                (
                    outbox.envelope.model_dump_json(),
                    outbox.status,
                    json.dumps([a.model_dump(mode="json") for a in outbox.attempts]),
                    outbox.next_retry_at.isoformat() if outbox.next_retry_at else None,
                    outbox.expires_at.isoformat() if outbox.expires_at else None,
                    outbox.dead_letter_reason,
                    outbox.updated_at.isoformat(),
                    json.dumps(outbox.recipient_status),
                    json.dumps(outbox.recipient_provider),
                    outbox.outbox_id,
                    self._now_iso(),
                ),
            ) as cursor:
                return "updated" if cursor.rowcount == 1 else "not_found"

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
            WHERE status = 'pending' AND (next_retry_at IS NULL OR next_retry_at<=?)
        """
        params: list[Any] = [self._now_iso()]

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

    async def expire_unclaimed(self, outbox_id: Identifier, *, reason: str, due_only: bool) -> bool:
        """Expire or cancel without rewriting recipient receipts or racing a live claim."""
        conn = await self._ensure_initialized()
        async with self._lock:
            now = self._now_iso()
            async with conn.execute(
                """UPDATE outbox SET status='expired',dead_letter_reason=?,updated_at=?
                   WHERE outbox_id=? AND status IN ('pending','queued','failed')
                   AND (?=0 OR expires_at<=?)
                   AND NOT EXISTS (
                       SELECT 1 FROM dispatch_leases d WHERE d.outbox_id=outbox.outbox_id
                       AND d.expires_at>?
                   )""",
                (reason, now, outbox_id, due_only, now, now),
            ) as cursor:
                return cursor.rowcount == 1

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
            WHERE expires_at IS NOT NULL AND expires_at <= ? AND status IN ('pending', 'queued', 'failed')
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

    async def get_retry_ready_outbox(
        self,
        *,
        limit: int = 100,
    ) -> list[NotificationOutbox]:
        """Get outbox entries ready for retry (failed status with next_retry_at in past)."""
        conn = await self._ensure_initialized()

        async with conn.execute(
            """
            SELECT outbox_id, notification_id, envelope_json, status, attempts_json, next_retry_at, expires_at, dead_letter_reason, created_at, updated_at
            FROM outbox
            WHERE status = 'failed' AND next_retry_at IS NOT NULL AND next_retry_at < ?
            ORDER BY next_retry_at ASC
            LIMIT ?
            """,
            (self._now_iso(), limit),
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_outbox(row) for row in rows]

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
        current = await self.read_outbox(outbox_id)
        if current is not None and current.status == "dead_letter":
            return current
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
                    attempts.append(DeliveryAttempt.model_validate_json(json.dumps(a)))

            envelope = NotificationEnvelope.model_validate_json(row["envelope_json"])
            moved = datetime.fromisoformat(row["moved_at"])
            return NotificationOutbox(
                schema_version=1,
                outbox_id=row["outbox_id"],
                notification_id=envelope.notification_id,
                envelope=envelope,
                status="dead_letter",
                created_at=datetime.fromisoformat(row["created_at"]),
                updated_at=moved if moved.tzinfo is not None else moved.replace(tzinfo=UTC),
                attempts=attempts,
                dead_letter_reason=row["reason"],
            )

    # Queries
    async def delivery_health(self, producer: str) -> Literal["healthy", "pending", "failed"]:
        """Report durable outcomes separately from intake success."""
        conn = await self._ensure_initialized()
        async with (
            self._lock,
            conn.execute(
                """SELECT
                 COALESCE(MAX(status IN ('dead_letter','expired','suppressed')),0),
                 COALESCE(MAX(status IN ('pending','failed','dispatching')),0)
               FROM outbox WHERE json_extract(envelope_json,'$.producer_id')=?""",
                (producer,),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row and row[0]:
            return "failed"
        return "pending" if row and row[1] else "healthy"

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
        """Recover only after both OS lifetime guards prove local quiescence."""
        from .process_ownership import operation_quiescent

        conn = await self._ensure_initialized()

        cutoff = self._now().timestamp() - stale_threshold_seconds
        cutoff_iso = datetime.fromtimestamp(cutoff, UTC).isoformat()

        async with self._lock:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                async with conn.execute(
                    """SELECT o.outbox_id FROM outbox o LEFT JOIN dispatch_leases d
                       ON o.outbox_id=d.outbox_id WHERE o.status='dispatching'
                       AND (d.expires_at<=? OR (d.token IS NULL AND o.updated_at<?))
                       ORDER BY o.updated_at LIMIT ?""",
                    (self._now_iso(), cutoff_iso, limit),
                ) as cursor:
                    candidates = await cursor.fetchall()
                recovered = 0
                for candidate in candidates:
                    key = candidate[0]
                    async with conn.execute(
                        "SELECT binding_json FROM notification_workers WHERE outbox_id=?", (key,)
                    ) as cursor:
                        operations = await cursor.fetchall()
                    safe = True
                    for operation in operations:
                        try:
                            data = json.loads(operation[0])
                            safe = operation_quiescent(data["nonce"], data["scope"])
                        except Exception:
                            safe = False
                        if not safe:
                            break
                    if not safe:
                        continue
                    await conn.execute(
                        "UPDATE notification_workers SET state='quiescent' WHERE outbox_id=?",
                        (key,),
                    )
                    await conn.execute(
                        "UPDATE outbox SET status='pending',updated_at=? WHERE outbox_id=?",
                        (self._now_iso(), key),
                    )
                    recovered += 1
                await conn.commit()
                return recovered
            except BaseException:
                await conn.rollback()
                raise

    async def reset_stale_dispatching(self) -> int:
        """Reset stale dispatching entries back to pending for retry."""
        return await self.recover_stale_dispatching()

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
