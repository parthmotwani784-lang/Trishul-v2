"""Delivery provider port - interface for notification delivery providers."""

from typing import Protocol

from trishul.contracts.types import Identifier

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryAttempt, DeliveryProvider


class DeliveryProviderPort(Protocol):
    """Port for delivering notifications via a specific channel.

    Implementations handle provider-specific delivery logic,
    including authentication, formatting, and error handling.
    """

    @property
    def provider_type(self) -> DeliveryProvider:
        """Return the provider type identifier."""
        ...

    @property
    def supports_async(self) -> bool:
        """Whether the provider supports async delivery."""
        ...

    @property
    def max_payload_size(self) -> int:
        """Maximum payload size in bytes."""
        ...

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Deliver a notification to a recipient.

        Args:
            envelope: The notification envelope
            recipient: Recipient configuration
            attempt: Attempt number (1-indexed)
            timeout_seconds: Delivery timeout

        Returns:
            DeliveryAttempt with outcome and metadata

        Raises:
            DeliveryError: For provider-specific errors
        """
        ...

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate a recipient configuration for this provider.

        Args:
            recipient: Recipient to validate

        Returns:
            True if valid, False otherwise
        """
        ...

    async def health_check(self) -> bool:
        """Check provider health/availability.

        Returns:
            True if healthy, False otherwise
        """
        ...

    async def get_delivery_metrics(self) -> dict[str, float]:
        """Get provider-specific metrics.

        Returns:
            Dict of metric names to values
        """
        ...


class DeliveryError(Exception):
    """Base exception for delivery failures."""

    def __init__(
        self,
        message: str,
        *,
        provider: DeliveryProvider,
        recipient: Identifier,
        retryable: bool = True,
        original_error: Exception | None = None,
    ):
        super().__init__(message)
        self.provider = provider
        self.recipient = recipient
        self.retryable = retryable
        self.original_error = original_error


class ProviderUnavailableError(DeliveryError):
    """Provider is temporarily unavailable."""

    def __init__(
        self,
        message: str,
        *,
        provider: DeliveryProvider,
        recipient: Identifier,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            recipient=recipient,
            retryable=True,
            original_error=original_error,
        )


class ProviderConfigurationError(DeliveryError):
    """Provider configuration is invalid."""

    def __init__(
        self,
        message: str,
        *,
        provider: DeliveryProvider,
        recipient: Identifier,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            recipient=recipient,
            retryable=False,
            original_error=original_error,
        )


class RecipientNotFoundError(DeliveryError):
    """Recipient not found or invalid."""

    def __init__(
        self,
        message: str,
        *,
        provider: DeliveryProvider,
        recipient: Identifier,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            recipient=recipient,
            retryable=False,
            original_error=original_error,
        )


class PayloadTooLargeError(DeliveryError):
    """Notification payload exceeds provider limits."""

    def __init__(
        self,
        message: str,
        *,
        provider: DeliveryProvider,
        recipient: Identifier,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            recipient=recipient,
            retryable=False,
            original_error=original_error,
        )
