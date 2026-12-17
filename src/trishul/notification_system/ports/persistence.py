"""Notification persistence port - interface for durable storage."""

from typing import Literal, Protocol

from trishul.contracts.types import Identifier, UtcTime

from ..contracts.notification import (
    NotificationEnvelope,
    NotificationOutbox,
)
from ..contracts.types import (
    DeduplicationKey,
    DeliveryAttempt,
    NotificationStatus,
)

PersistResult = Literal["stored", "updated", "duplicate", "conflict", "not_found"]


class NotificationPersistencePort(Protocol):
    """Port for durable notification storage.

    Implementations provide ACID guarantees for notification lifecycle,
    including outbox pattern for reliable delivery.
    """

    # Envelope storage
    async def store_envelope(self, envelope: NotificationEnvelope) -> PersistResult:
        """Store a notification envelope.

        Args:
            envelope: The envelope to store

        Returns:
            PersistResult indicating outcome
        """
        ...

    async def get_envelope(
        self,
        environment: str,
        producer_id: Identifier,
        notification_id: Identifier,
    ) -> NotificationEnvelope | None:
        """Retrieve an envelope by identity.

        Args:
            environment: Environment (offline/demo/live)
            producer_id: Producer identifier
            notification_id: Notification identifier

        Returns:
            NotificationEnvelope if found
        """
        ...

    async def update_envelope_status(
        self,
        environment: str,
        producer_id: Identifier,
        notification_id: Identifier,
        status: NotificationStatus,
        *,
        delivery_attempt: DeliveryAttempt | None = None,
    ) -> PersistResult:
        """Update envelope delivery status and record attempt.

        Args:
            environment: Environment
            producer_id: Producer identifier
            notification_id: Notification identifier
            status: New delivery status
            delivery_attempt: Optional attempt record to append

        Returns:
            PersistResult indicating outcome
        """
        ...

    # Outbox pattern
    async def write_outbox(self, outbox: NotificationOutbox) -> PersistResult:
        """Write notification to durable outbox.

        Args:
            outbox: Outbox entry to persist

        Returns:
            PersistResult indicating outcome
        """
        ...

    async def read_outbox(
        self,
        outbox_id: Identifier,
    ) -> NotificationOutbox | None:
        """Read outbox entry by ID.

        Args:
            outbox_id: Outbox identifier

        Returns:
            NotificationOutbox if found
        """
        ...

    async def read_outbox_by_notification_id(
        self,
        notification_id: Identifier,
    ) -> NotificationOutbox | None:
        """Read outbox entry by notification ID.

        Args:
            notification_id: Notification identifier

        Returns:
            NotificationOutbox if found
        """
        ...

    async def update_outbox(self, outbox: NotificationOutbox) -> PersistResult:
        """Update outbox entry.

        Args:
            outbox: Updated outbox entry

        Returns:
            PersistResult indicating outcome
        """
        ...

    async def get_pending_outbox(
        self,
        *,
        limit: int = 100,
        priority: str | None = None,
        older_than: UtcTime | None = None,
    ) -> list[NotificationOutbox]:
        """Get pending outbox entries for dispatch.

        Args:
            limit: Maximum entries to return
            priority: Optional priority filter
            older_than: Only entries older than this timestamp

        Returns:
            List of pending outbox entries
        """
        ...

    async def get_oldest_pending_age(self) -> float | None:
        """Get age in seconds of oldest pending notification.

        Returns:
            Age in seconds, or None if no pending notifications
        """
        ...

    async def get_queue_depth(self, priority: str | None = None) -> int:
        """Get current pending queue depth.

        Args:
            priority: Optional priority filter

        Returns:
            Count of pending notifications
        """
        ...

    async def recover_stale_dispatching(
        self,
        *,
        stale_threshold_seconds: float = 300.0,
        limit: int = 100,
    ) -> int:
        """Recover entries stuck in dispatching state.

        Args:
            stale_threshold_seconds: Threshold to consider dispatching as stale
            limit: Maximum entries to recover

        Returns:
            Number of entries recovered
        """
        ...

    async def reset_stale_dispatching(self) -> int:
        """Reset stale dispatching entries back to pending for retry.

        Returns:
            Number of entries reset
        """
        ...

    async def get_expired_outbox(
        self,
        *,
        limit: int = 100,
        before: UtcTime,
    ) -> list[NotificationOutbox]:
        """Get expired outbox entries for cleanup.

        Args:
            limit: Maximum entries to return
            before: Entries expiring before this timestamp

        Returns:
            List of expired outbox entries
        """
        ...

    async def get_expired_outbox_auto(
        self,
        *,
        limit: int = 100,
    ) -> list[NotificationOutbox]:
        """Get expired outbox entries using current time.

        Args:
            limit: Maximum entries to return

        Returns:
            List of expired outbox entries
        """
        ...

    # Deduplication
    async def check_deduplication(
        self,
        key: DeduplicationKey,
        *,
        window_seconds: int,
    ) -> bool:
        """Check if a notification with this deduplication key exists in window.

        Args:
            key: Deduplication key to check
            window_seconds: Time window to check

        Returns:
            True if duplicate exists, False otherwise
        """
        ...

    async def record_deduplication(
        self,
        key: DeduplicationKey,
        notification_id: Identifier,
        *,
        expires_at: UtcTime,
    ) -> PersistResult:
        """Record a deduplication key for future checks.

        Args:
            key: Deduplication key
            notification_id: Associated notification ID
            expires_at: When this record expires

        Returns:
            PersistResult indicating outcome
        """
        ...

    # Dead letter
    async def move_to_dead_letter(
        self,
        outbox_id: Identifier,
        reason: str,
    ) -> PersistResult:
        """Move a failed notification to dead letter storage.

        Args:
            outbox_id: Outbox entry to move
            reason: Failure reason

        Returns:
            PersistResult indicating outcome
        """
        ...

    async def get_dead_letter(
        self,
        outbox_id: Identifier,
    ) -> NotificationOutbox | None:
        """Retrieve a dead letter entry.

        Args:
            outbox_id: Dead letter identifier

        Returns:
            NotificationOutbox if found
        """
        ...

    # Queries
    async def count_by_status(
        self,
        status: NotificationStatus,
        *,
        since: UtcTime | None = None,
        account_id: Identifier | None = None,
    ) -> int:
        """Count notifications by status.

        Args:
            status: Status to count
            since: Optional time filter
            account_id: Optional account filter

        Returns:
            Count of matching notifications
        """
        ...

    async def count_by_account(
        self,
        account_id: Identifier,
        *,
        since: UtcTime | None = None,
    ) -> dict[NotificationStatus, int]:
        """Get notification counts by status for an account.

        Args:
            account_id: Account identifier
            since: Optional time filter

        Returns:
            Dict mapping status to count
        """
        ...