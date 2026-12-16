"""Notification intake service - handles event ingestion and validation."""

from uuid import uuid4

from trishul.contracts.types import Identifier, UtcTime
from trishul.ports.clock import Clock

from ..contracts.notification import (
    NotificationEnvelope,
    NotificationEvent,
    NotificationOutbox,
)
from ..contracts.types import (
    DeduplicationKey,
    NotificationStatus,
)
from ..ports.intake import IntakeResult, NotificationIntakePort
from ..ports.persistence import NotificationPersistencePort
from ..ports.routing import NotificationRoutingPort


class NotificationIntakeService(NotificationIntakePort):
    """Service for receiving and validating notification events from producers."""

    def __init__(
        self,
        persistence: NotificationPersistencePort,
        routing: NotificationRoutingPort,
        clock: Clock,
        *,
        default_producer_id: Identifier = "notification-system",
    ):
        """Initialize the intake service.

        Args:
            persistence: Persistence port for durable storage
            routing: Routing port for policy resolution
            clock: Injected clock for deterministic timestamps
            default_producer_id: Default producer ID if not provided
        """
        self._persistence = persistence
        self._routing = routing
        self._clock = clock
        self._default_producer_id = default_producer_id

    async def intake_event(
        self,
        event: NotificationEvent,
        *,
        producer_id: Identifier,
        received_at: UtcTime | None = None,
    ) -> IntakeResult:
        """Accept and validate a single notification event."""
        received = received_at or self._clock.now_utc()
        producer = producer_id or self._default_producer_id

        # Generate notification ID if not provided via source_event_id
        notification_id = event.source_event_id or f"notif-{uuid4().hex[:16]}"

        # Check deduplication
        if event.deduplication_key:
            dedup_key = DeduplicationKey(
                source_module=event.source_module,
                event_category=event.event_category.value,
                account_id=event.account_id,
                firm_id=event.firm_id,
                strategy_id=event.strategy_id,
                instrument_id=event.instrument_id,
                custom_key=event.deduplication_key,
            )
            exists = await self._persistence.check_deduplication(
                dedup_key,
                window_seconds=event.expiration_policy.ttl_seconds if event.expiration_policy else 86400,
            )
            if exists:
                return "duplicate"

        # Build full payload
        payload = event.to_payload(notification_id, received)

        # Create envelope
        envelope = NotificationEnvelope(
            schema_version=1,
            kind="notification_envelope",
            environment=payload.event_category.value.startswith("risk") and "offline" or "offline",  # Default
            producer_id=producer,
            notification_id=notification_id,
            correlation_id=payload.correlation_id,
            causation_id=payload.causation_id,
            event_at=payload.event_timestamp,
            received_at=received,
            processing_duration_ns=self._clock.monotonic_ns(),
            payload=payload,
        )

        # Validate envelope
        try:
            envelope.model_validate(envelope)
        except Exception:
            return "rejected"

        # Check suppression
        suppressed, reason = await self._routing.check_suppression(envelope, now=received)
        if suppressed:
            payload.delivery_status = NotificationStatus.SUPPRESSED
            # Still store for audit
            await self._persistence.store_envelope(envelope)
            return "rejected"

        # Check rate limit
        rate_limited, limit_key = await self._routing.check_rate_limit(envelope, now=received)
        if rate_limited:
            payload.delivery_status = NotificationStatus.SUPPRESSED
            await self._persistence.store_envelope(envelope)
            return "rejected"

        # Store envelope
        result = await self._persistence.store_envelope(envelope)
        if result == "duplicate":
            return "duplicate"
        elif result in ("conflict", "unknown"):
            return "rejected"

        # Record deduplication key
        if event.deduplication_key:
            dedup_key = DeduplicationKey(
                source_module=event.source_module,
                event_category=event.event_category.value,
                account_id=event.account_id,
                firm_id=event.firm_id,
                strategy_id=event.strategy_id,
                instrument_id=event.instrument_id,
                custom_key=event.deduplication_key,
            )
            expires_at = received
            if payload.expiration_policy.expires_at:
                expires_at = payload.expiration_policy.expires_at
            await self._persistence.record_deduplication(dedup_key, notification_id, expires_at=expires_at)

        # Write to outbox for dispatch
        outbox = NotificationOutbox(
            schema_version=1,
            outbox_id=f"outbox-{uuid4().hex[:16]}",
            notification_id=notification_id,
            envelope=envelope,
            status=NotificationStatus.PENDING.value,
            created_at=received,
            updated_at=received,
            expires_at=payload.expiration_policy.expires_at,
        )
        await self._persistence.write_outbox(outbox)

        return "accepted"

    async def intake_batch(
        self,
        events: list[NotificationEvent],
        *,
        producer_id: Identifier,
        received_at: UtcTime | None = None,
    ) -> list[IntakeResult]:
        """Accept multiple notification events."""
        results = []
        for event in events:
            try:
                result = await self.intake_event(event, producer_id=producer_id, received_at=received_at)
                results.append(result)
            except Exception:
                results.append("error")
        return results

    async def get_notification(
        self,
        notification_id: Identifier,
    ) -> NotificationEnvelope | None:
        """Retrieve a notification by ID."""
        # This would need a proper query implementation in persistence
        # For now, return None (would be implemented with proper indexing)
        return None

    async def get_notification_status(
        self,
        notification_id: Identifier,
    ) -> NotificationStatus | None:
        """Get current delivery status of a notification."""
        # Would query persistence
        return None