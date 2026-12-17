"""Notification event payload and envelope contracts."""

from __future__ import annotations

import json
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from trishul.contracts.types import (
    Contract,
    Counter,
    Digest,
    Environment,
    Identifier,
    UtcTime,
    canonical_bytes,
)

from .types import (
    DeduplicationKey,
    DeliveryAttempt,
    ExpirationPolicy,
    NotificationCategory,
    NotificationPriority,
    NotificationStatus,
    RetryPolicy,
    StatusLiteral,
)

# =============================================================================
# Notification Payload
# =============================================================================


class NotificationPayload(Contract):
    """Structured notification payload with domain-specific fields."""

    kind: Literal["notification_payload"]
    schema_version: Literal[1]

    # Core identification
    notification_id: Identifier
    source_event_id: Identifier
    correlation_id: Identifier
    causation_id: Identifier | None

    # Source tracking
    source_module: Identifier
    event_category: NotificationCategory

    # Priority and routing
    priority: NotificationPriority
    routing_policy_id: Identifier | None = None

    # Account/firm/strategy context
    account_id: Identifier | None = None
    firm_id: Identifier | None = None
    strategy_id: Identifier | None = None
    instrument_id: Identifier | None = None

    # Timestamps
    event_timestamp: UtcTime
    created_at: UtcTime

    # Message content
    title: str
    message: str
    structured_payload: dict[str, Any] = Field(default_factory=dict)

    # Deduplication and lifecycle
    deduplication_key: DeduplicationKey | None = None
    expiration_policy: ExpirationPolicy = Field(default_factory=ExpirationPolicy)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)

    # Delivery tracking
    delivery_status: NotificationStatus = NotificationStatus.PENDING
    delivery_attempts: Counter = 0
    last_attempt_at: UtcTime | None = None

    @model_validator(mode="after")
    def coherent_payload(self) -> Self:
        if self.created_at < self.event_timestamp:
            raise ValueError("Created timestamp must not precede event timestamp")
        if self.expiration_policy.expires_at is not None:
            if self.expiration_policy.expires_at <= self.created_at:
                raise ValueError("Expiration must be after creation")
        if self.deduplication_key is not None:
            expected = DeduplicationKey(
                source_module=self.source_module,
                event_category=self.event_category.value,
                account_id=self.account_id,
                firm_id=self.firm_id,
                strategy_id=self.strategy_id,
                instrument_id=self.instrument_id,
                custom_key=self.deduplication_key.custom_key,
            )
            if expected.to_string() != self.deduplication_key.to_string():
                raise ValueError("Deduplication key must match payload fields")
        return self


# =============================================================================
# Notification Envelope
# =============================================================================


class NotificationEnvelope(Contract):
    """Versioned notification envelope with producer/receiver metadata."""

    kind: Literal["notification_envelope"]
    schema_version: Literal[1]

    environment: Environment
    producer_id: Identifier
    notification_id: Identifier
    correlation_id: Identifier
    causation_id: Identifier | None
    event_at: UtcTime
    received_at: UtcTime
    processing_duration_ns: Counter | None = None
    payload: NotificationPayload

    @model_validator(mode="after")
    def coherent_envelope(self) -> Self:
        if self.received_at < self.event_at:
            raise ValueError("Envelope receipt must not precede the event")
        if self.notification_id == self.causation_id:
            raise ValueError("A notification cannot cause itself")
        return self

    @property
    def identity(self) -> tuple[Environment, str, str]:
        return self.environment, self.producer_id, self.notification_id

    def content_digest(self) -> Digest:
        """Compute content digest excluding variable receipt metadata."""
        checked = type(self).model_validate(self)
        checked.model_dump(
            mode="json",
            exclude={"received_at", "processing_duration_ns"}
        )
        return canonical_bytes(checked).hex()[:64]  # SHA256 hex


# =============================================================================
# Notification Outbox
# =============================================================================


class NotificationOutbox(Contract):
    """Durable outbox entry for notification persistence."""

    schema_version: Literal[1] = 1
    outbox_id: Identifier
    notification_id: Identifier
    envelope: NotificationEnvelope
    status: StatusLiteral = "pending"
    created_at: UtcTime
    updated_at: UtcTime
    attempts: list[DeliveryAttempt] = Field(default_factory=list)
    next_retry_at: UtcTime | None = None
    expires_at: UtcTime | None = None
    dead_letter_reason: str | None = None

    # Per-recipient delivery status tracking
    # Maps recipient_id -> delivery status ("pending", "delivered", "failed", "suppressed")
    recipient_status: dict[str, str] = Field(default_factory=dict)
    # Tracks which provider was used for each recipient
    recipient_provider: dict[str, str] = Field(default_factory=dict)

    def content_digest(self) -> Digest:
        """Compute content digest for deduplication."""
        checked = type(self).model_validate(self)
        document = checked.model_dump(
            mode="json", exclude={"created_at", "updated_at"}
        )
        canonical = json.dumps(
            document, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        import hashlib

        return hashlib.sha256(canonical.encode()).hexdigest()


# =============================================================================
# Notification Event (intake format)
# =============================================================================


class NotificationEvent(Contract):
    """Simplified intake event from upstream producers."""

    kind: Literal["notification_event"]
    schema_version: Literal[1]

    # Required fields
    source_module: Identifier
    event_category: NotificationCategory
    priority: NotificationPriority
    title: str
    message: str

    # Optional context
    source_event_id: Identifier | None = None
    correlation_id: Identifier | None = None
    causation_id: Identifier | None = None
    account_id: Identifier | None = None
    firm_id: Identifier | None = None
    strategy_id: Identifier | None = None
    instrument_id: Identifier | None = None

    # Optional structured data
    structured_payload: dict[str, Any] = Field(default_factory=dict)

    # Optional policy overrides
    routing_policy_id: Identifier | None = None
    deduplication_key: str | None = None
    expiration_policy: ExpirationPolicy | None = None
    retry_policy: RetryPolicy | None = None

    # Timestamp (injected by intake if not provided)
    event_timestamp: UtcTime | None = None

    def to_payload(self, notification_id: Identifier, created_at: UtcTime) -> NotificationPayload:
        """Convert intake event to full notification payload."""
        # Always generate deduplication key from event fields
        dedup_key = DeduplicationKey(
            schema_version=1,
            source_module=self.source_module,
            event_category=self.event_category.value,
            account_id=self.account_id,
            firm_id=self.firm_id,
            strategy_id=self.strategy_id,
            instrument_id=self.instrument_id,
            custom_key=self.deduplication_key,
        )

        return NotificationPayload(
            schema_version=1,
            kind="notification_payload",
            notification_id=notification_id,
            source_event_id=self.source_event_id or notification_id,
            correlation_id=self.correlation_id or notification_id,
            causation_id=self.causation_id,
            source_module=self.source_module,
            event_category=self.event_category,
            priority=self.priority,
            routing_policy_id=self.routing_policy_id,
            account_id=self.account_id,
            firm_id=self.firm_id,
            strategy_id=self.strategy_id,
            instrument_id=self.instrument_id,
            event_timestamp=self.event_timestamp or created_at,
            created_at=created_at,
            title=self.title,
            message=self.message,
            structured_payload=self.structured_payload,
            deduplication_key=dedup_key,
            expiration_policy=self.expiration_policy or ExpirationPolicy(schema_version=1),
            retry_policy=self.retry_policy or RetryPolicy(schema_version=1),
        )