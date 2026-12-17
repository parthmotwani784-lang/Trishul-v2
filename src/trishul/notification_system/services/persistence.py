"""Notification persistence service - in-memory implementation for offline use."""

import asyncio
from collections import defaultdict
from datetime import UTC, datetime

from trishul.contracts.events import EventKey
from trishul.contracts.types import Identifier, UtcTime
from trishul.ports.clock import Clock

from ..contracts.notification import (
    NotificationEnvelope,
    NotificationOutbox,
)
from ..contracts.types import (
    DeduplicationKey,
    DeliveryAttempt,
    NotificationPriority,
    NotificationStatus,
    PersistResult,
)
from ..ports.persistence import NotificationPersistencePort


class NotificationPersistenceService(NotificationPersistencePort):
    """In-memory persistence service for offline testing and development.

    Provides all persistence operations with in-memory storage.
    Not durable across restarts.
    """

    def __init__(self, clock: Clock | None = None):
        """Initialize the persistence service.

        Args:
            clock: Optional clock for deterministic time operations. Uses real clock if not provided.
        """
        self._clock = clock
        self._envelopes: dict[EventKey, NotificationEnvelope] = {}
        self._outbox: dict[Identifier, NotificationOutbox] = {}
        self._dead_letter: dict[Identifier, NotificationOutbox] = {}
        self._deduplication: dict[
            str, tuple[Identifier, datetime]
        ] = {}  # key -> (notification_id, expires_at)
        self._lock = asyncio.Lock()
        self._status_index: dict[NotificationStatus, set[Identifier]] = defaultdict(set)

    def _now(self) -> datetime:
        """Get current UTC time using injected clock or system clock."""
        if self._clock:
            return self._clock.now_utc()
        return datetime.now(UTC)

    # Envelope storage
    async def store_envelope(self, envelope: NotificationEnvelope) -> PersistResult:
        """Store a notification envelope."""
        async with self._lock:
            key = envelope.identity
            existing = self._envelopes.get(key)

            if existing:
                if existing.content_digest() == envelope.content_digest():
                    return "duplicate"
                return "conflict"

            self._envelopes[key] = envelope
            self._status_index[envelope.payload.delivery_status].add(envelope.notification_id)
            return "stored"

    async def get_envelope(
        self,
        environment: str,
        producer_id: Identifier,
        notification_id: Identifier,
    ) -> NotificationEnvelope | None:
        """Retrieve an envelope by identity."""
        async with self._lock:
            key: EventKey = (environment, producer_id, notification_id)  # type: ignore[assignment]
            return self._envelopes.get(key)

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
        async with self._lock:
            key: EventKey = (environment, producer_id, notification_id)  # type: ignore[assignment]
            envelope = self._envelopes.get(key)
            if not envelope:
                return "not_found"

            # Remove from old status index
            self._status_index[envelope.payload.delivery_status].discard(notification_id)

            # Update payload status
            new_payload = envelope.payload.model_copy(update={"delivery_status": status})
            if delivery_attempt:
                new_payload = new_payload.model_copy(
                    update={
                        "delivery_attempts": envelope.payload.delivery_attempts + 1,
                        "last_attempt_at": delivery_attempt.completed_at,
                    }
                )

            new_envelope = envelope.model_copy(update={"payload": new_payload})
            self._envelopes[key] = new_envelope

            # Add to new status index
            self._status_index[status].add(notification_id)

            return "updated"

    # Outbox pattern
    async def write_outbox(self, outbox: NotificationOutbox) -> PersistResult:
        """Write notification to durable outbox."""
        async with self._lock:
            if outbox.outbox_id in self._outbox:
                existing = self._outbox[outbox.outbox_id]
                if existing.content_digest() == outbox.content_digest():
                    return "duplicate"
                return "conflict"
            self._outbox[outbox.outbox_id] = outbox
            return "stored"

    async def read_outbox(self, outbox_id: Identifier) -> NotificationOutbox | None:
        """Read outbox entry by ID."""
        async with self._lock:
            return self._outbox.get(outbox_id)

    async def read_outbox_by_notification_id(
        self,
        notification_id: Identifier,
    ) -> NotificationOutbox | None:
        """Read outbox entry by notification ID."""
        async with self._lock:
            for outbox in self._outbox.values():
                if outbox.notification_id == notification_id:
                    return outbox
            return None

    async def update_outbox(self, outbox: NotificationOutbox) -> PersistResult:
        """Update outbox entry."""
        async with self._lock:
            if outbox.outbox_id not in self._outbox:
                return "not_found"
            self._outbox[outbox.outbox_id] = outbox
            return "updated"

    async def get_pending_outbox(
        self,
        *,
        limit: int = 100,
        priority: str | None = None,
        older_than: UtcTime | None = None,
    ) -> list[NotificationOutbox]:
        """Get pending outbox entries for dispatch."""
        async with self._lock:
            datetime.now(UTC)
            results = []

            for outbox in self._outbox.values():
                if outbox.status != "pending":
                    continue
                if older_than and outbox.created_at >= older_than:
                    continue
                if priority and outbox.envelope.payload.priority.value != priority:
                    continue
                results.append(outbox)
                if len(results) >= limit:
                    break

            return results

    async def get_oldest_pending_age(self) -> float | None:
        """Get age in seconds of oldest pending notification."""
        async with self._lock:
            now = self._now()
            oldest = None
            for outbox in self._outbox.values():
                if outbox.status != "pending":
                    continue
                age = (now - outbox.created_at).total_seconds()
                if oldest is None or age > oldest:
                    oldest = age
            return oldest

    async def get_expired_outbox(
        self,
        *,
        limit: int = 100,
        before: UtcTime,
    ) -> list[NotificationOutbox]:
        """Get expired outbox entries for cleanup."""
        async with self._lock:
            results = []
            for outbox in self._outbox.values():
                if outbox.expires_at and outbox.expires_at < before:
                    results.append(outbox)
                    if len(results) >= limit:
                        break
            return results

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
        async with self._lock:
            now = self._now()
            results = []
            for outbox in self._outbox.values():
                if outbox.status != "failed":
                    continue
                if outbox.next_retry_at is None or outbox.next_retry_at >= now:
                    continue
                results.append(outbox)
                if len(results) >= limit:
                    break
            return results

    # Deduplication
    async def check_deduplication(
        self,
        key: DeduplicationKey,
        *,
        window_seconds: int,
    ) -> bool:
        """Check if a notification with this deduplication key exists in window."""
        async with self._lock:
            dedup_str = key.to_string()
            if dedup_str not in self._deduplication:
                return False

            _, expires_at = self._deduplication[dedup_str]
            if expires_at < self._now():
                del self._deduplication[dedup_str]
                return False

            return True

    async def record_deduplication(
        self,
        key: DeduplicationKey,
        notification_id: Identifier,
        *,
        expires_at: UtcTime,
    ) -> PersistResult:
        """Record a deduplication key for future checks."""
        async with self._lock:
            dedup_str = key.to_string()
            existing = self._deduplication.get(dedup_str)
            if existing:
                existing_notification_id, existing_expires = existing
                if existing_expires >= self._now():
                    return "duplicate"
            self._deduplication[dedup_str] = (notification_id, expires_at)
            return "stored"

    # Dead letter
    async def move_to_dead_letter(
        self,
        outbox_id: Identifier,
        reason: str,
    ) -> PersistResult:
        """Move a failed notification to dead letter storage."""
        async with self._lock:
            outbox = self._outbox.pop(outbox_id, None)
            if not outbox:
                return "not_found"

            outbox = outbox.model_copy(
                update={
                    "status": "dead_letter",
                    "dead_letter_reason": reason,
                    "updated_at": self._now(),
                }
            )
            self._dead_letter[outbox_id] = outbox
            return "stored"

    async def get_dead_letter(self, outbox_id: Identifier) -> NotificationOutbox | None:
        """Retrieve a dead letter entry."""
        async with self._lock:
            return self._dead_letter.get(outbox_id)

    # Queries
    async def count_by_status(
        self,
        status: NotificationStatus,
        *,
        since: UtcTime | None = None,
        account_id: Identifier | None = None,
    ) -> int:
        """Count notifications by status."""
        async with self._lock:
            ids = self._status_index.get(status, set())
            if not since and not account_id:
                return len(ids)

            count = 0
            for notif_id in ids:
                # Find envelope
                for envelope in self._envelopes.values():
                    if envelope.notification_id == notif_id:
                        if since and envelope.received_at < since:
                            continue
                        if account_id and envelope.payload.account_id != account_id:
                            continue
                        count += 1
                        break
            return count

    async def count_by_account(
        self,
        account_id: Identifier,
        *,
        since: UtcTime | None = None,
    ) -> dict[NotificationStatus, int]:
        """Get notification counts by status for an account."""
        async with self._lock:
            counts: dict[NotificationStatus, int] = defaultdict(int)
            for envelope in self._envelopes.values():
                if envelope.payload.account_id != account_id:
                    continue
                if since and envelope.received_at < since:
                    continue
                counts[envelope.payload.delivery_status] += 1
            return dict(counts)

    # Queue depth for monitoring
    async def get_queue_depth(self, priority: str | None = None) -> int:
        """Get current pending queue depth."""
        async with self._lock:
            count = 0
            for outbox in self._outbox.values():
                if outbox.status != "pending":
                    continue
                if priority and outbox.envelope.payload.priority.value != priority:
                    continue
                count += 1
            return count

    # Recovery methods for restart (no-op for in-memory)
    async def recover_stale_dispatching(
        self,
        *,
        stale_threshold_seconds: float = 300.0,
        limit: int = 100,
    ) -> int:
        """Recover entries stuck in dispatching state (no-op for in-memory)."""
        async with self._lock:
            now = self._now()
            cutoff = now.timestamp() - stale_threshold_seconds
            cutoff_dt = datetime.fromtimestamp(cutoff, UTC)
            count = 0
            for outbox in self._outbox.values():
                if outbox.status == "dispatching" and outbox.updated_at < cutoff_dt:
                    outbox = outbox.model_copy(
                        update={
                            "status": "pending",
                            "updated_at": now,
                        }
                    )
                    self._outbox[outbox.outbox_id] = outbox
                    count += 1
            return count

    async def reset_stale_dispatching(self) -> int:
        """Reset stale dispatching entries back to pending for retry (no-op for in-memory)."""
        return await self.recover_stale_dispatching()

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
        """Atomically persist envelope, deduplication, and outbox (in-memory implementation).

        For in-memory, this just calls the individual methods sequentially.
        SQLite implementation provides true ACID transactions.
        """
        # For in-memory, we don't have true atomicity but we can simulate the logic
        # Check envelope
        env_result = await self.store_envelope(envelope)
        if env_result != "stored":
            return (env_result, "not_attempted", "not_attempted")

        # Record dedup
        if dedup_key:
            expires_at = received_at
            if envelope.payload.expiration_policy.expires_at:
                expires_at = envelope.payload.expiration_policy.expires_at
            dedup_result = await self.record_deduplication(
                dedup_key, envelope.notification_id, expires_at=expires_at
            )
        else:
            dedup_result = "stored"

        # Write outbox with backpressure check
        if bypass_p0_queue_protection or priority.value != "P0":
            pending_count = await self.get_queue_depth()
            if pending_count >= 10000:  # default max_queue_size
                return (env_result, dedup_result, "backpressure")

        outbox_result = await self.write_outbox(outbox)
        return (env_result, dedup_result, outbox_result)
