"""Notification dispatch service - handles delivery to providers."""

import asyncio
from collections import defaultdict

from trishul.contracts.types import Identifier
from trishul.ports.clock import Clock

from ..contracts.notification import (
    NotificationEnvelope,
)
from ..contracts.routing import RecipientConfig, RoutingResolution
from ..contracts.types import (
    DeliveryAttempt,
    DeliveryProvider,
)
from ..ports.dispatch import DispatchResult, NotificationDispatchPort
from ..ports.persistence import NotificationPersistencePort
from ..ports.provider import (
    DeliveryError,
    DeliveryProviderPort,
)
from ..ports.routing import NotificationRoutingPort


class NotificationDispatchService(NotificationDispatchPort):
    """Service for dispatching notifications to delivery providers."""

    def __init__(
        self,
        persistence: NotificationPersistencePort,
        routing: NotificationRoutingPort,
        providers: dict[DeliveryProvider, DeliveryProviderPort],
        clock: Clock,
        *,
        default_timeout: float = 30.0,
        max_concurrent_deliveries: int = 10,
    ):
        """Initialize the dispatch service.

        Args:
            persistence: Persistence port for outbox management
            routing: Routing port for recipient lookup
            providers: Map of provider type to provider implementation
            clock: Injected clock
            default_timeout: Default delivery timeout in seconds
            max_concurrent_deliveries: Max concurrent delivery tasks
        """
        self._persistence = persistence
        self._routing = routing
        self._providers = providers
        self._clock = clock
        self._default_timeout = default_timeout
        self._semaphore = asyncio.Semaphore(max_concurrent_deliveries)

        # Priority queues for pending notifications
        self._pending_queues: dict[str, asyncio.Queue[tuple[NotificationEnvelope, RoutingResolution]]] = defaultdict(
            lambda: asyncio.Queue[tuple[NotificationEnvelope, RoutingResolution]]()
        )
        self._dispatch_task: asyncio.Task[None] | None = None
        self._running = False

    async def start(self) -> None:
        """Start the dispatch background task."""
        if self._running:
            return
        self._running = True
        self._dispatch_task = asyncio.create_task(self._dispatch_loop())

    async def stop(self) -> None:
        """Stop the dispatch background task."""
        self._running = False
        if self._dispatch_task:
            self._dispatch_task.cancel()
            try:
                await self._dispatch_task
            except asyncio.CancelledError:
                pass

    async def _dispatch_loop(self) -> None:
        """Background loop to process pending notifications."""
        while self._running:
            try:
                # Process each priority level
                for priority in ["P0", "P1", "P2", "P3", "P4"]:
                    queue = self._pending_queues[priority]
                    if not queue.empty():
                        try:
                            envelope, resolution = queue.get_nowait()
                            await self._dispatch_single(envelope, resolution)
                        except asyncio.QueueEmpty:
                            pass
                await asyncio.sleep(0.1)  # Small delay to prevent busy loop
            except asyncio.CancelledError:
                break
            except Exception:
                # Log error but continue
                await asyncio.sleep(1.0)

    async def dispatch(
        self,
        envelope: NotificationEnvelope,
        resolution: RoutingResolution,
    ) -> DispatchResult:
        """Dispatch a notification immediately (bypassing queue)."""
        return await self._dispatch_single(envelope, resolution)

    async def _dispatch_single(
        self,
        envelope: NotificationEnvelope,
        resolution: RoutingResolution,
    ) -> DispatchResult:
        """Dispatch a single notification to all resolved recipients."""
        if not resolution.resolved_recipients:
            return "no_recipients"

        if resolution.suppressed:
            return "suppressed"


        # Get recipient configs
        recipients: list[RecipientConfig] = []
        for recipient_id in resolution.resolved_recipients:
            recipient = await self._routing.get_recipient(recipient_id)
            if recipient and recipient.enabled:
                recipients.append(recipient)

        if not recipients:
            return "no_recipients"

        # Deliver to each provider for each recipient
        delivery_tasks = []
        for provider_type in resolution.resolved_providers:
            provider = self._providers.get(provider_type)
            if not provider:
                continue

            for recipient in recipients:
                if provider_type != recipient.provider:
                    continue  # Skip if recipient doesn't use this provider

                delivery_tasks.append(
                    self._deliver_with_retry(envelope, recipient, provider, resolution)
                )

        if not delivery_tasks:
            return "no_recipients"

        # Execute deliveries concurrently with semaphore
        results = await asyncio.gather(*delivery_tasks, return_exceptions=True)

        # Check if any succeeded
        any_success = any(
            isinstance(r, DeliveryAttempt) and r.status == "success"
            for r in results
        )

        # Update outbox status
        await self._update_outbox_after_dispatch(envelope, results)

        return "dispatched" if any_success else "failed"

    async def _deliver_with_retry(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        provider: DeliveryProviderPort,
        resolution: RoutingResolution,
    ) -> DeliveryAttempt:
        """Deliver with retry logic."""
        payload = envelope.payload
        retry_policy = payload.retry_policy
        max_attempts = retry_policy.max_attempts

        last_attempt: DeliveryAttempt | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                async with self._semaphore:
                    attempt_result = await provider.deliver(
                        envelope,
                        recipient,
                        attempt=attempt,
                        timeout_seconds=self._default_timeout,
                    )
                last_attempt = attempt_result

                if attempt_result.status == "success":
                    return attempt_result

                # Check if we should retry
                if attempt < max_attempts:
                    delay = retry_policy.compute_delay(attempt - 1)
                    await asyncio.sleep(delay)

            except DeliveryError as e:
                last_attempt = DeliveryAttempt(
                    attempt_id=f"attempt-{attempt}-{envelope.notification_id}",
                    notification_id=envelope.notification_id,
                    provider=provider.provider_type,
                    recipient=recipient.recipient_id,
                    attempted_at=self._clock.now_utc(),
                    completed_at=self._clock.now_utc(),
                    status="failed",
                    error_message=str(e),
                )
                if not e.retryable or attempt >= max_attempts:
                    break
                delay = retry_policy.compute_delay(attempt - 1)
                await asyncio.sleep(delay)

            except Exception as e:
                last_attempt = DeliveryAttempt(
                    attempt_id=f"attempt-{attempt}-{envelope.notification_id}",
                    notification_id=envelope.notification_id,
                    provider=provider.provider_type,
                    recipient=recipient.recipient_id,
                    attempted_at=self._clock.now_utc(),
                    completed_at=self._clock.now_utc(),
                    status="failed",
                    error_message=f"Unexpected error: {type(e).__name__}: {e}",
                )
                if attempt >= max_attempts:
                    break
                delay = retry_policy.compute_delay(attempt - 1)
                await asyncio.sleep(delay)

        return last_attempt or DeliveryAttempt(
            attempt_id=f"failed-{envelope.notification_id}",
            notification_id=envelope.notification_id,
            provider=provider.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=self._clock.now_utc(),
            completed_at=self._clock.now_utc(),
            status="failed",
            error_message="All attempts failed",
        )

    async def _update_outbox_after_dispatch(
        self,
        envelope: NotificationEnvelope,
        results: list[DeliveryAttempt | BaseException],
    ) -> None:
        """Update outbox with delivery results."""
        notification_id = envelope.notification_id

        # Get current outbox
        outbox = await self._persistence.read_outbox(notification_id)
        if not outbox:
            return

        # Process results
        any_success = False
        for result in results:
            if isinstance(result, DeliveryAttempt):
                outbox.attempts.append(result)
                if result.status == "success":
                    any_success = True
            elif isinstance(result, Exception):
                outbox.attempts.append(DeliveryAttempt(
                    attempt_id=f"error-{notification_id}",
                    notification_id=notification_id,
                    provider=DeliveryProvider.IN_MEMORY,  # placeholder for unknown
                    recipient="unknown",
                    attempted_at=self._clock.now_utc(),
                    completed_at=self._clock.now_utc(),
                    status="failed",
                    error_message=str(result),
                ))

        # Update status
        if any_success:
            outbox.status = "delivered"
        elif all(
            isinstance(r, DeliveryAttempt) and r.status == "failed"
            for r in results
        ):
            outbox.status = "failed"
            # Check if we should move to dead letter
            if len(outbox.attempts) >= envelope.payload.retry_policy.max_attempts:
                await self._persistence.move_to_dead_letter(
                    outbox.outbox_id,
                    "Max retry attempts exhausted",
                )
                outbox.status = "dead_letter"
        else:
            outbox.status = "pending"

        outbox.updated_at = self._clock.now_utc()
        if outbox.attempts:
            outbox.next_retry_at = self._clock.now_utc()  # Would compute from retry policy

        await self._persistence.update_outbox(outbox)

    async def dispatch_priority_batch(
        self,
        envelopes: list[NotificationEnvelope],
        resolutions: list[RoutingResolution],
        *,
        priority: str,
    ) -> list[DispatchResult]:
        """Dispatch a batch of notifications of the same priority."""
        results = []
        for envelope, resolution in zip(envelopes, resolutions, strict=False):
            result = await self._dispatch_single(envelope, resolution)
            results.append(result)
        return results

    async def retry_failed(
        self,
        notification_id: Identifier,
        *,
        attempt: int,
    ) -> DispatchResult:
        """Retry delivery of a failed notification."""
        outbox = await self._persistence.read_outbox_by_notification_id(notification_id)
        if not outbox:
            return "failed"

        resolution = await self._routing.resolve_routing(outbox.envelope, now=self._clock.now_utc())
        return await self._dispatch_single(outbox.envelope, resolution)

    async def cancel_dispatch(
        self,
        notification_id: Identifier,
        *,
        reason: str,
    ) -> bool:
        """Cancel pending dispatch for a notification."""
        outbox = await self._persistence.read_outbox_by_notification_id(notification_id)
        if not outbox or outbox.status in ("delivered", "dead_letter", "expired"):
            return False

        outbox = outbox.model_copy(update={
            "status": "expired",
            "dead_letter_reason": f"Cancelled: {reason}",
            "updated_at": self._clock.now_utc(),
        })
        await self._persistence.update_outbox(outbox)
        return True

    async def get_pending_count(self, priority: str | None = None) -> int:
        """Get count of pending notifications."""
        if priority:
            return self._pending_queues[priority].qsize()
        return sum(q.qsize() for q in self._pending_queues.values())

    async def get_oldest_pending_age(self) -> float | None:
        """Get age of oldest pending notification."""
        # Would need to check outbox timestamps
        return None

    def queue_for_dispatch(
        self,
        envelope: NotificationEnvelope,
        resolution: RoutingResolution,
    ) -> None:
        """Queue a notification for background dispatch."""
        priority = resolution.priority.value
        self._pending_queues[priority].put_nowait((envelope, resolution))