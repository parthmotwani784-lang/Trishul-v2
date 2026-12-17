"""Notification dispatch port - interface for dispatching notifications."""

from typing import Literal, Protocol

from trishul.contracts.types import Identifier

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RoutingResolution

DispatchResult = Literal[
    "dispatched", "queued", "failed", "no_recipients", "suppressed", "delivered"
]


class NotificationDispatchPort(Protocol):
    """Port for dispatching notifications to delivery providers.

    Implementations handle priority-aware queue processing,
    provider selection, retry logic, and delivery tracking.
    """

    async def dispatch(
        self,
        envelope: NotificationEnvelope,
        resolution: RoutingResolution,
    ) -> DispatchResult:
        """Dispatch a notification to its resolved recipients.

        Args:
            envelope: The notification envelope to dispatch
            resolution: Routing resolution with providers and recipients

        Returns:
            DispatchResult indicating outcome
        """
        ...

    async def dispatch_priority_batch(
        self,
        envelopes: list[NotificationEnvelope],
        resolutions: list[RoutingResolution],
        *,
        priority: str,  # NotificationPriority value
    ) -> list[DispatchResult]:
        """Dispatch a batch of notifications of the same priority.

        Args:
            envelopes: List of notification envelopes
            resolutions: Corresponding routing resolutions
            priority: Priority level being dispatched

        Returns:
            List of dispatch results
        """
        ...

    async def retry_failed(
        self,
        notification_id: Identifier,
        *,
        attempt: int,
    ) -> DispatchResult:
        """Retry delivery of a previously failed notification.

        Args:
            notification_id: The notification to retry
            attempt: The attempt number (1-indexed)

        Returns:
            DispatchResult of the retry
        """
        ...

    async def cancel_dispatch(
        self,
        notification_id: Identifier,
        *,
        reason: str,
    ) -> bool:
        """Cancel pending dispatch for a notification.

        Args:
            notification_id: The notification to cancel
            reason: Cancellation reason

        Returns:
            True if dispatch was cancelled, False if already delivered
        """
        ...

    async def get_pending_count(self, priority: str | None = None) -> int:
        """Get count of pending notifications.

        Args:
            priority: Optional priority filter

        Returns:
            Count of pending notifications
        """
        ...

    async def get_oldest_pending_age(self) -> float | None:
        """Get age of oldest pending notification in seconds.

        Returns:
            Age in seconds, or None if no pending notifications
        """
        ...
