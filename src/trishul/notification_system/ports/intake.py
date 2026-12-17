"""Notification intake port - interface for receiving notifications from producers."""

from typing import Literal, Protocol

from trishul.contracts.types import Identifier, UtcTime

from ..contracts.notification import NotificationEnvelope, NotificationEvent
from ..contracts.types import NotificationStatus

IntakeResult = Literal["accepted", "duplicate", "rejected", "error"]


class NotificationIntakePort(Protocol):
    """Port for receiving notification events from upstream producers.

    Implementations must provide idempotent intake with deduplication,
    validation, and durable persistence.
    """

    async def intake_event(
        self,
        event: NotificationEvent,
        *,
        producer_id: Identifier,
        received_at: UtcTime | None = None,
    ) -> IntakeResult:
        """Accept a notification event from a producer.

        Args:
            event: The notification event to intake
            producer_id: Identity of the producing module
            received_at: Receipt timestamp (injected if not provided)

        Returns:
            IntakeResult indicating acceptance, duplication, rejection, or error

        Raises:
            ValueError: If event validation fails
        """
        ...

    async def intake_batch(
        self,
        events: list[NotificationEvent],
        *,
        producer_id: Identifier,
        received_at: UtcTime | None = None,
    ) -> list[IntakeResult]:
        """Accept multiple notification events atomically where possible.

        Args:
            events: List of notification events
            producer_id: Identity of the producing module
            received_at: Receipt timestamp

        Returns:
            List of results corresponding to each event
        """
        ...

    async def get_notification(
        self,
        notification_id: Identifier,
    ) -> NotificationEnvelope | None:
        """Retrieve a notification by ID.

        Args:
            notification_id: The notification identifier

        Returns:
            NotificationEnvelope if found, None otherwise
        """
        ...

    async def get_notification_status(
        self,
        notification_id: Identifier,
    ) -> NotificationStatus | None:
        """Get current delivery status of a notification.

        Args:
            notification_id: The notification identifier

        Returns:
            Current status or None if not found
        """
        ...
