"""Notification dispatch service - handles delivery to providers."""

import asyncio
import logging
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from trishul.contracts.types import Identifier
from trishul.ports.clock import Clock

from ..contracts.notification import (
    NotificationEnvelope,
    NotificationOutbox,
)
from ..contracts.routing import RecipientConfig, RoutingResolution
from ..contracts.types import (
    DeliveryAttempt,
    DeliveryProvider,
    NotificationPriority,
    RetryPolicy,
)
from ..contracts.worker import WorkerBinding, WorkerQuarantinedError, WorkerResult
from ..ports.dispatch import DispatchResult, NotificationDispatchPort
from ..ports.persistence import NotificationPersistencePort
from ..ports.provider import (
    DeliveryError,
    DeliveryProviderPort,
)
from ..ports.routing import NotificationRoutingPort
from ..providers.external import ExternalProviderBoundary, validate_filters
from .process_ownership import OperationGuard, ownership_scope
from .provider_worker import ProviderWorkerSupervisor
from .sqlite_persistence import SQLiteNotificationPersistence

logger = logging.getLogger(__name__)


class NotificationDispatchService(NotificationDispatchPort):
    """Service for dispatching notifications to delivery providers.

    Pulls from durable outbox, processes with priority-aware scheduling,
    implements retry with exponential backoff + jitter, and handles
    partial delivery, expiry, cancellation, and dead-letter transitions.
    """

    def __init__(
        self,
        persistence: NotificationPersistencePort,
        routing: NotificationRoutingPort,
        providers: dict[DeliveryProvider, DeliveryProviderPort],
        clock: Clock,
        *,
        default_timeout: float = 30.0,
        max_concurrent_deliveries: int = 10,
        poll_interval_seconds: float = 1.0,
        batch_size: int = 50,
        stale_dispatching_threshold_seconds: float = 300.0,
    ):
        """Initialize the dispatch service.

        Args:
            persistence: Persistence port for outbox management
            routing: Routing port for recipient lookup
            providers: Map of provider type to provider implementation
            clock: Injected clock
            default_timeout: Default delivery timeout in seconds
            max_concurrent_deliveries: Max concurrent delivery tasks
            poll_interval_seconds: Interval between outbox polls
            batch_size: Max entries to process per poll cycle
            stale_dispatching_threshold_seconds: Threshold to consider dispatching as stale
        """
        self._persistence = persistence
        self._routing = routing
        self._providers = providers
        self._clock = clock
        self._default_timeout = default_timeout
        self._poll_interval = poll_interval_seconds
        self._batch_size = batch_size
        self._stale_threshold = stale_dispatching_threshold_seconds
        self._semaphore = asyncio.Semaphore(max_concurrent_deliveries)

        self._dispatch_task: asyncio.Task[None] | None = None
        self._running = False
        self._shutdown_event = asyncio.Event()
        self._drain_lock = asyncio.Lock()
        self.delivery_failed = False
        self._worker_supervisor = ProviderWorkerSupervisor()
        self._external_tasks: set[asyncio.Task[object]] = set()

    async def start(self) -> None:
        """Start the dispatch background task and recover stale entries."""
        if self._running:
            return

        # Recover stale dispatching entries from previous runs
        await self._recover_stale_dispatching()

        self._running = True
        self._shutdown_event.clear()
        self._dispatch_task = asyncio.create_task(self._dispatch_loop())

    async def stop(self) -> None:
        """Stop the dispatch background task gracefully."""
        await self._worker_supervisor.shutdown()
        for provider in self._providers.values():
            if isinstance(provider, ExternalProviderBoundary):
                await provider.close_health()
        if self._external_tasks:
            await asyncio.gather(*self._external_tasks, return_exceptions=True)
        if not self._running:
            async with self._drain_lock:
                pass
            return

        self._running = False
        self._shutdown_event.set()

        if self._dispatch_task:
            self._dispatch_task.cancel()
            try:
                await self._dispatch_task
            except asyncio.CancelledError:
                pass

    async def _recover_stale_dispatching(self) -> int:
        """Recover entries stuck in dispatching state from previous run."""
        try:
            # Check if persistence supports recovery (SQLite does)
            if hasattr(self._persistence, "recover_stale_dispatching"):
                count = await self._persistence.recover_stale_dispatching()
                if count > 0:
                    logger.info("Recovered %d stale dispatching entries to pending", count)
                return count
            elif hasattr(self._persistence, "reset_stale_dispatching"):
                count = await self._persistence.reset_stale_dispatching()
                if count > 0:
                    logger.info("Reset %d stale dispatching entries to pending", count)
                return count
        except Exception as e:
            logger.warning("Failed to recover stale dispatching entries: %s", e)
        return 0

    async def _dispatch_loop(self) -> None:
        """Background loop to process pending notifications from outbox."""
        while self._running:
            try:
                # Wait for poll interval or shutdown
                try:
                    await asyncio.wait_for(
                        self._shutdown_event.wait(),
                        timeout=self._poll_interval,
                    )
                    break  # Shutdown requested
                except TimeoutError:
                    pass  # Normal poll cycle

                await self.drain_once()
                self.delivery_failed = self._worker_supervisor.blocked

            except asyncio.CancelledError:
                break
            except Exception:
                self.delivery_failed = True
                logger.error("Notification dispatch iteration failed")
                await asyncio.sleep(self._poll_interval * 2)

    async def drain_once(self) -> int:
        """Deliver one bounded batch, with durable claim fencing for SQLite."""
        async with self._drain_lock:
            return await self._drain_batch()

    async def _drain_batch(self) -> int:
        store = self._persistence
        if not isinstance(store, SQLiteNotificationPersistence):
            return await self._process_pending_batch()
        await store.recover_stale_dispatching(
            stale_threshold_seconds=self._stale_threshold, limit=self._batch_size
        )
        await self.process_expired(limit=self._batch_size)
        items = await store.get_pending_outbox(limit=self._batch_size)
        seen = {item.outbox_id for item in items}
        for item in await store.get_retry_ready_outbox(limit=self._batch_size):
            if item.outbox_id not in seen:
                items.append(item)
        items.sort(key=lambda item: (item.envelope.payload.priority.value, item.created_at))
        processed = 0
        for item in items[: self._batch_size]:
            claim = await store.claim_outbox(item.outbox_id)
            if claim is not None:
                await self._deliver_claim(store, claim)
                processed += 1
        return processed

    @staticmethod
    def _due(attempt: DeliveryAttempt, policy: RetryPolicy, number: int) -> datetime:
        assert attempt.completed_at is not None
        delay = min(
            policy.base_delay_seconds * policy.exponential_base ** (number - 1),
            policy.max_delay_seconds,
        )
        seed = int(sha256(attempt.attempt_id.encode()).hexdigest()[:8], 16) / (2**32 - 1)
        jitter = (2 * seed - 1) * policy.jitter_factor
        return attempt.completed_at + timedelta(seconds=max(0, delay * (1 + jitter)))

    async def _deliver_claim(
        self, store: SQLiteNotificationPersistence, claim: NotificationOutbox
    ) -> None:
        envelope = claim.envelope
        policy = envelope.payload.retry_policy
        resolution = await self._routing.resolve_routing(envelope, now=self._clock.now_utc())
        status = dict(claim.recipient_status)
        providers = dict(claim.recipient_provider)
        attempts = list(claim.attempts)
        due: list[datetime] = []
        routing = tuple(dict.fromkeys(resolution.resolved_recipients))
        intended = tuple(dict.fromkeys((*providers, *status))) or routing
        if not intended or (
            resolution.suppressed and envelope.payload.priority != NotificationPriority.P0
        ):
            final = "suppressed" if intended else "dead_letter"
            await store.save_claimed(
                claim.model_copy(
                    update={
                        "status": final,
                        "next_retry_at": None,
                        "dead_letter_reason": "no enabled recipients" if not intended else None,
                    }
                )
            )
            return

        for key in intended:
            status.setdefault(key, "pending")
        if not await store.save_claimed(claim.model_copy(update={"recipient_status": status})):
            return

        for key in intended:
            if status.get(key) in {"success", "dead_letter", "unknown"}:
                continue
            previous = [attempt for attempt in attempts if attempt.recipient == key]
            if previous and previous[-1].status == "pending":
                # The provider could have acted before the process lost the receipt.
                status[key] = "unknown"
                continue
            recipient = await self._routing.get_recipient(key)
            provider = self._providers.get(recipient.provider) if recipient else None
            if (
                key not in routing
                or recipient is None
                or not recipient.enabled
                or provider is None
                or recipient.provider not in resolution.resolved_providers
                or (key in providers and providers[key] != recipient.provider.value)
                or (
                    recipient.provider
                    in {DeliveryProvider.TELEGRAM, DeliveryProvider.EMAIL, DeliveryProvider.WEBHOOK}
                    and not isinstance(provider, ExternalProviderBoundary)
                )
            ):
                status[key] = "dead_letter"
                continue
            route = sha256(recipient.address.encode()).hexdigest()
            if previous and (previous[-1].response_data or {}).get("fixture_route", route) != route:
                status[key] = "dead_letter"
                continue
            providers[key] = recipient.provider.value
            number = len(previous) + 1
            if number > policy.max_attempts or (previous and not previous[-1].retryable):
                status[key] = "dead_letter"
                continue
            now = self._clock.now_utc()
            if claim.expires_at is not None and now >= claim.expires_at:
                await store.save_claimed(
                    claim.model_copy(
                        update={
                            "status": "expired",
                            "recipient_status": status,
                            "recipient_provider": providers,
                            "attempts": attempts,
                            "next_retry_at": None,
                            "dead_letter_reason": "TTL expired",
                        }
                    )
                )
                return
            if previous and previous[-1].completed_at is not None:
                scheduled = self._due(previous[-1], policy, number - 1)
                if scheduled > now:
                    due.append(scheduled)
                    continue
            # Record a deterministic attempt identity before asking the provider to act.
            identity = sha256(
                f"{claim.outbox_id}|{key}|{recipient.provider.value}|{number}".encode()
            ).hexdigest()
            pending = DeliveryAttempt(
                attempt_id=identity,
                notification_id=envelope.notification_id,
                recipient=key,
                provider=recipient.provider,
                attempted_at=now,
                response_data={"fixture_route": route},
            )
            attempts.append(pending)
            if not await store.save_claimed(
                claim.model_copy(
                    update={
                        "recipient_provider": providers,
                        "recipient_status": status,
                        "attempts": attempts,
                    }
                )
            ):
                return
            try:
                if isinstance(provider, ExternalProviderBoundary):
                    receipt = await self._deliver_external(
                        store, claim, pending, provider, recipient, number
                    )
                else:
                    async with asyncio.timeout(min(self._default_timeout, 30.0)):
                        receipt = await provider.deliver(
                            envelope,
                            recipient,
                            attempt=number,
                            timeout_seconds=self._default_timeout,
                        )
                if (receipt.notification_id, receipt.recipient, receipt.provider) != (
                    envelope.notification_id,
                    key,
                    recipient.provider,
                ) or receipt.status not in {"failed", "success"}:
                    raise ValueError("unverifiable fixture receipt")
                saved = pending.model_copy(
                    update={
                        "status": receipt.status,
                        "completed_at": self._clock.now_utc(),
                        "retryable": receipt.retryable,
                    }
                )
            except WorkerQuarantinedError:
                self.delivery_failed = True
                return
            except DeliveryError as error:
                saved = pending.model_copy(
                    update={
                        "status": "failed",
                        "completed_at": self._clock.now_utc(),
                        "retryable": error.retryable,
                    }
                )
            except Exception:
                status[key] = "unknown"
                continue
            attempts[-1] = saved
            if saved.status == "success":
                status[key] = "success"
            elif saved.retryable and number < policy.max_attempts:
                status[key] = "failed"
                due.append(self._due(saved, policy, number))
            else:
                status[key] = "dead_letter"
            if not await store.save_claimed(
                claim.model_copy(
                    update={
                        "recipient_provider": providers,
                        "recipient_status": status,
                        "attempts": attempts,
                    }
                )
            ):
                return

        delivered = all(status.get(key) == "success" for key in intended)
        final = "delivered" if delivered else "failed" if due else "dead_letter"
        await store.save_claimed(
            claim.model_copy(
                update={
                    "status": final,
                    "recipient_status": status,
                    "recipient_provider": providers,
                    "attempts": attempts,
                    "next_retry_at": min(due) if due else None,
                    "dead_letter_reason": "recipient failed, changed or unconfirmed"
                    if final == "dead_letter"
                    else None,
                }
            )
        )

    async def _deliver_external(
        self,
        store: SQLiteNotificationPersistence,
        claim: NotificationOutbox,
        pending: DeliveryAttempt,
        provider: ExternalProviderBoundary,
        recipient: RecipientConfig,
        number: int,
    ) -> DeliveryAttempt:
        from ..ports.provider import ProviderConfigurationError, ProviderUnavailableError

        try:
            validate_filters(provider, claim.envelope, recipient)
            spec = provider.worker_spec()
        except DeliveryError:
            provider._record_terminal("failed")
            raise
        binding = WorkerBinding(
            uuid4().hex,
            ownership_scope(),
            claim.notification_id,
            recipient.recipient_id,
            recipient.provider.value,
            pending.attempt_id,
            number,
            claim.outbox_id,
            claim.dispatch_token or "",
        )
        preparation = OperationGuard.acquire(binding.nonce, "preparation")
        if preparation is None:
            provider._record_terminal("failed")
            raise ProviderUnavailableError(
                "worker guard unavailable", provider=recipient.provider, recipient="redacted"
            )
        try:
            reserved = await store.prepare_worker(
                binding, capacity=self._worker_supervisor.max_workers
            )
        except BaseException:
            preparation.close()
            raise
        if not reserved:
            preparation.close()
            provider._record_terminal("failed")
            raise ProviderUnavailableError(
                "worker capacity unavailable", provider=recipient.provider, recipient="redacted"
            )
        spec.update(
            envelope=claim.envelope,
            recipient=recipient,
            attempt=number,
            budget=self._default_timeout,
        )

        async def permit() -> bool:
            return await store.permit_worker(binding)

        async def accepted(evidence: dict[str, int | bool]) -> bool:
            return await store.accept_worker(binding, evidence)

        task = asyncio.create_task(
            self._worker_supervisor.execute(
                binding,
                preparation,
                spec,
                budget_seconds=self._default_timeout,
                permit=permit,
                accepted=accepted,
            )
        )
        self._external_tasks.add(task)
        try:
            while True:
                try:
                    result = await asyncio.shield(task)
                    break
                except asyncio.CancelledError:
                    if task.done() and task.cancelled():
                        # The execution coroutine never started: no process or
                        # permission exists. Close the preparation guard here.
                        preparation.close()
                        result = WorkerResult("unavailable", {}, True, True)
                        break
                    task.cancel()
            owned_result = await store.finish_worker(binding, quiescent=result.quiescent)
            if not owned_result:
                raise WorkerQuarantinedError("worker result no longer owned")
            persisted_acceptance = await store.worker_acceptance(binding)
            if persisted_acceptance is not None:
                result = WorkerResult(
                    "success" if result.quiescent else "quarantined",
                    persisted_acceptance,
                    result.quiescent,
                    result.cancelled,
                )
            if not result.quiescent:
                provider._record_terminal("success" if result.evidence else "unknown")
                with provider._lock:
                    provider._healthy = False
                    provider._last_error = "worker termination unconfirmed"
                raise WorkerQuarantinedError("worker termination unconfirmed")
            if result.outcome == "success":
                provider._record_terminal("success")
                return pending.model_copy(
                    update={
                        "status": "success",
                        "retryable": False,
                        "completed_at": self._clock.now_utc(),
                        "response_data": result.evidence,
                    }
                )
            provider._record_terminal(
                "failed" if result.outcome in {"failed", "unavailable"} else "unknown"
            )
            if result.outcome == "failed":
                raise ProviderConfigurationError(
                    "provider rejected operation", provider=recipient.provider, recipient="redacted"
                )
            if result.outcome == "unavailable":
                raise ProviderUnavailableError(
                    "provider unavailable before effect",
                    provider=recipient.provider,
                    recipient="redacted",
                )
            raise RuntimeError("notification outcome unknown")
        finally:
            self._external_tasks.discard(task)

    async def _claim_outbox_atomic(self, outbox_id: Identifier) -> NotificationOutbox | None:
        """Atomically claim an outbox entry for dispatching.

        Uses database-level locking (SELECT FOR UPDATE equivalent) to prevent
        multiple dispatch workers from processing the same entry.
        """
        # Try to use atomic claim if persistence supports it
        if hasattr(self._persistence, "claim_outbox"):
            return await self._persistence.claim_outbox(outbox_id)

        # Fallback: read and update (race condition possible)
        outbox = await self._persistence.read_outbox(outbox_id)
        if not outbox or outbox.status != "pending":
            return None

        outbox = outbox.model_copy(
            update={
                "status": "dispatching",
                "updated_at": self._clock.now_utc(),
            }
        )
        result = await self._persistence.update_outbox(outbox)
        if result != "updated":
            return None
        return outbox

    async def _process_pending_batch(self) -> int:
        """Fetch and process a batch of pending outbox entries."""
        # Get pending entries ordered by priority (P0 first) then age
        pending = await self._persistence.get_pending_outbox(
            limit=self._batch_size,
            older_than=None,  # Process all pending
        )

        if not pending:
            return 0

        processed = 0
        for outbox in pending:
            if not self._running:
                break

            # Atomically claim this outbox entry
            claimed = await self._claim_outbox_atomic(outbox.outbox_id)
            if not claimed:
                # Another worker claimed it, skip
                continue

            try:
                # Resolve routing (may have changed since intake)
                resolution = await self._routing.resolve_routing(
                    claimed.envelope,
                    now=self._clock.now_utc(),
                )

                # P0 bypasses suppression and rate limiting
                if claimed.envelope.payload.priority == NotificationPriority.P0:
                    resolution = resolution.__class__(
                        notification_id=resolution.notification_id,
                        matched_policies=resolution.matched_policies,
                        resolved_providers=resolution.resolved_providers,
                        resolved_recipients=resolution.resolved_recipients,
                        priority=resolution.priority,
                        escalation_rules=resolution.escalation_rules,
                        rate_limit_key=None,  # Bypass rate limiting
                        deduplication_key=resolution.deduplication_key,
                        suppressed=False,  # Bypass suppression
                        suppression_reason=None,
                    )

                await self._dispatch_single(claimed.envelope, resolution, claimed.outbox_id)
                processed += 1

            except Exception as e:
                logger.exception("Failed to process outbox entry %s: %s", claimed.outbox_id, e)
                # Reset to pending for retry
                claimed = claimed.model_copy(
                    update={
                        "status": "pending",
                        "updated_at": self._clock.now_utc(),
                    }
                )
                await self._persistence.update_outbox(claimed)

        return processed

    async def dispatch(
        self,
        envelope: NotificationEnvelope,
        resolution: RoutingResolution,
    ) -> DispatchResult:
        """Dispatch a notification immediately (bypassing queue).

        Used for testing and high-priority direct delivery.
        """
        if isinstance(self._persistence, SQLiteNotificationPersistence):
            outbox = await self._persistence.read_outbox_by_notification_id(
                envelope.notification_id
            )
            if outbox is None or outbox.envelope != envelope:
                return "failed"
            return await self.retry_failed(envelope.notification_id, attempt=1)
        return await self._dispatch_single(envelope, resolution, None)

    async def _dispatch_single(
        self,
        envelope: NotificationEnvelope,
        resolution: RoutingResolution,
        outbox_id: Identifier | None,
    ) -> DispatchResult:
        """Dispatch a single notification to all resolved recipients.

        For retries, only sends to recipients that haven't succeeded yet
        (based on outbox.recipient_status).
        """
        if not resolution.resolved_recipients:
            if outbox_id:
                await self._mark_outbox_failed(outbox_id, "No recipients resolved")
            return "no_recipients"

        if resolution.suppressed:
            if outbox_id:
                await self._mark_outbox_suppressed(
                    outbox_id, resolution.suppression_reason or "suppressed"
                )
            return "suppressed"

        # Load outbox to check per-recipient status (for retries)
        existing_recipient_status: dict[str, str] = {}
        if outbox_id:
            outbox = await self._persistence.read_outbox(outbox_id)
            if outbox:
                existing_recipient_status = dict(outbox.recipient_status)

        # Get recipient configs, filtering out already-succeeded recipients
        recipients: list[RecipientConfig] = []
        for recipient_id in resolution.resolved_recipients:
            # Skip recipients that already succeeded
            if existing_recipient_status.get(recipient_id) == "success":
                logger.debug(
                    "Skipping already-delivered recipient %s for notification %s",
                    recipient_id,
                    envelope.notification_id,
                )
                continue
            recipient = await self._routing.get_recipient(recipient_id)
            if recipient and recipient.enabled:
                recipients.append(recipient)

        if not recipients:
            # All recipients already succeeded
            if outbox_id:
                # Update status to delivered
                outbox = await self._persistence.read_outbox(outbox_id)
                if outbox:
                    outbox = outbox.model_copy(
                        update={
                            "status": "delivered",
                            "updated_at": self._clock.now_utc(),
                        }
                    )
                    await self._persistence.update_outbox(outbox)
            return "delivered"

        # Deliver to each provider for each matching recipient
        delivery_tasks = []
        for provider_type in resolution.resolved_providers:
            provider = self._providers.get(provider_type)
            if not provider:
                logger.warning("Provider %s not available", provider_type)
                continue
            if isinstance(provider, ExternalProviderBoundary) or provider_type in {
                DeliveryProvider.TELEGRAM,
                DeliveryProvider.EMAIL,
                DeliveryProvider.WEBHOOK,
            }:
                # In-memory/direct fallback has no durable claim authority.
                continue

            for recipient in recipients:
                if provider_type != recipient.provider:
                    continue

                delivery_tasks.append(
                    self._deliver_with_retry(envelope, recipient, provider, resolution)
                )

        if not delivery_tasks:
            if outbox_id:
                await self._mark_outbox_failed(outbox_id, "No matching provider/recipient pairs")
            return "no_recipients"

        # Execute deliveries concurrently with semaphore
        results = await asyncio.gather(*delivery_tasks, return_exceptions=True)

        # Process results and update outbox
        if outbox_id:
            await self._update_outbox_after_dispatch(outbox_id, envelope, results)

        # Check if any succeeded
        any_success = any(isinstance(r, DeliveryAttempt) and r.status == "success" for r in results)

        return "dispatched" if any_success else "failed"

    async def _deliver_with_retry(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        provider: DeliveryProviderPort,
        resolution: RoutingResolution,
    ) -> DeliveryAttempt:
        """Deliver with retry logic and proper error handling."""
        payload = envelope.payload
        retry_policy = payload.retry_policy
        max_attempts = retry_policy.max_attempts

        last_attempt: DeliveryAttempt | None = None
        last_exception: Exception | None = None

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

                # Non-retryable failure
                if not attempt_result.retryable:
                    break

            except DeliveryError as e:
                last_exception = e
                last_attempt = DeliveryAttempt(
                    attempt_id=f"attempt-{attempt}-{envelope.notification_id}",
                    notification_id=envelope.notification_id,
                    provider=provider.provider_type,
                    recipient=recipient.recipient_id,
                    attempted_at=self._clock.now_utc(),
                    completed_at=self._clock.now_utc(),
                    status="failed",
                    error_message=str(e),
                    retryable=e.retryable,
                )
                if not e.retryable or attempt >= max_attempts:
                    break

            except Exception as e:
                last_exception = e
                last_attempt = DeliveryAttempt(
                    attempt_id=f"attempt-{attempt}-{envelope.notification_id}",
                    notification_id=envelope.notification_id,
                    provider=provider.provider_type,
                    recipient=recipient.recipient_id,
                    attempted_at=self._clock.now_utc(),
                    completed_at=self._clock.now_utc(),
                    status="failed",
                    error_message=f"Unexpected error: {type(e).__name__}: {e}",
                    retryable=True,
                )
                if attempt >= max_attempts:
                    break

            # Compute delay before next attempt
            if attempt < max_attempts:
                delay = retry_policy.compute_delay(attempt - 1)
                await asyncio.sleep(delay)

        # All attempts failed
        if last_attempt is None and last_exception:
            last_attempt = DeliveryAttempt(
                attempt_id=f"failed-{envelope.notification_id}",
                notification_id=envelope.notification_id,
                provider=provider.provider_type,
                recipient=recipient.recipient_id,
                attempted_at=self._clock.now_utc(),
                completed_at=self._clock.now_utc(),
                status="failed",
                error_message=str(last_exception),
                retryable=True,
            )

        return last_attempt or DeliveryAttempt(
            attempt_id=f"failed-{envelope.notification_id}",
            notification_id=envelope.notification_id,
            provider=provider.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=self._clock.now_utc(),
            completed_at=self._clock.now_utc(),
            status="failed",
            error_message="All attempts failed",
            retryable=True,
        )

    async def _update_outbox_after_dispatch(
        self,
        outbox_id: Identifier,
        envelope: NotificationEnvelope,
        results: list[DeliveryAttempt | BaseException],
    ) -> None:
        """Update outbox with delivery results using immutable updates.

        Per-recipient tracking:
        - Overall status "delivered" only if ALL resolved recipients succeeded
        - Overall status "failed" if ALL recipients failed and max retries exhausted
        - Overall status "pending" if some recipients still need retry
        - Failed recipients are retried independently; successful ones are not resent
        """
        outbox = await self._persistence.read_outbox(outbox_id)
        if not outbox:
            return

        # Process results and track per-recipient status
        attempts = list(outbox.attempts)
        recipient_status = dict(outbox.recipient_status)
        recipient_provider = dict(outbox.recipient_provider)

        for result in results:
            if isinstance(result, DeliveryAttempt):
                attempts.append(result)
                # Track per-recipient status
                recipient_status[result.recipient] = result.status
                recipient_provider[result.recipient] = result.provider.value
            elif isinstance(result, Exception):
                attempts.append(
                    DeliveryAttempt(
                        attempt_id=f"error-{envelope.notification_id}",
                        notification_id=envelope.notification_id,
                        provider=DeliveryProvider.IN_MEMORY,
                        recipient="unknown",
                        attempted_at=self._clock.now_utc(),
                        completed_at=self._clock.now_utc(),
                        status="failed",
                        error_message=str(result),
                        retryable=True,
                    )
                )

        # Determine overall status based on per-recipient status
        # Get all resolved recipients for this notification
        resolution = await self._routing.resolve_routing(
            envelope,
            now=self._clock.now_utc(),
        )
        all_recipients = resolution.resolved_recipients

        # Check per-recipient status
        all_succeeded = all(recipient_status.get(rid) == "success" for rid in all_recipients)
        any_pending = any(
            recipient_status.get(rid) in ("pending", "", None) for rid in all_recipients
        )
        all_failed_or_dead = all(
            recipient_status.get(rid) in ("failed", "dead_letter") for rid in all_recipients
        )

        new_status = outbox.status
        next_retry = outbox.next_retry_at

        if all_succeeded:
            new_status = "delivered"
        elif all_failed_or_dead:
            # Check if we should move to dead letter
            max_attempts = envelope.payload.retry_policy.max_attempts
            total_attempts = len(attempts)
            if total_attempts >= max_attempts:
                await self._persistence.move_to_dead_letter(
                    outbox_id,
                    f"Max retry attempts ({max_attempts}) exhausted after {total_attempts} total attempts",
                )
                new_status = "dead_letter"
            else:
                new_status = "failed"
                # Schedule next retry - compute from retry policy
                next_retry = self._clock.now_utc()
        elif any_pending:
            new_status = "pending"
            next_retry = self._clock.now_utc()
        else:
            # Some succeeded, some failed - keep as pending for failed recipients to retry
            new_status = "pending"
            next_retry = self._clock.now_utc()

        outbox = outbox.model_copy(
            update={
                "status": new_status,
                "attempts": attempts,
                "next_retry_at": next_retry,
                "updated_at": self._clock.now_utc(),
                "recipient_status": recipient_status,
                "recipient_provider": recipient_provider,
            }
        )
        await self._persistence.update_outbox(outbox)

    async def _mark_outbox_failed(self, outbox_id: Identifier, reason: str) -> None:
        """Mark outbox as failed with reason."""
        outbox = await self._persistence.read_outbox(outbox_id)
        if not outbox:
            return

        outbox = outbox.model_copy(
            update={
                "status": "failed",
                "dead_letter_reason": reason,
                "updated_at": self._clock.now_utc(),
            }
        )
        await self._persistence.update_outbox(outbox)

    async def _mark_outbox_suppressed(self, outbox_id: Identifier, reason: str) -> None:
        """Mark outbox as suppressed."""
        outbox = await self._persistence.read_outbox(outbox_id)
        if not outbox:
            return

        outbox = outbox.model_copy(
            update={
                "status": "suppressed",
                "dead_letter_reason": f"Suppressed: {reason}",
                "updated_at": self._clock.now_utc(),
            }
        )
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
            result = await self.dispatch(envelope, resolution)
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

        if isinstance(self._persistence, SQLiteNotificationPersistence):
            claimed = await self._persistence.claim_outbox(outbox.outbox_id)
            if claimed is None:
                return "failed"
            await self._deliver_claim(self._persistence, claimed)
            latest = await self._persistence.read_outbox(outbox.outbox_id)
            return "delivered" if latest is not None and latest.status == "delivered" else "failed"

        # Reset to pending for retry
        outbox = outbox.model_copy(
            update={
                "status": "pending",
                "updated_at": self._clock.now_utc(),
            }
        )
        await self._persistence.update_outbox(outbox)

        resolution = await self._routing.resolve_routing(outbox.envelope, now=self._clock.now_utc())
        return await self._dispatch_single(outbox.envelope, resolution, outbox.outbox_id)

    async def cancel_dispatch(
        self,
        notification_id: Identifier,
        *,
        reason: str,
    ) -> bool:
        """Cancel pending dispatch for a notification."""
        outbox = await self._persistence.read_outbox_by_notification_id(notification_id)
        if not outbox or outbox.status in ("delivered", "dead_letter", "expired", "suppressed"):
            return False

        if isinstance(self._persistence, SQLiteNotificationPersistence):
            return await self._persistence.expire_unclaimed(
                outbox.outbox_id, reason="Cancelled", due_only=False
            )

        outbox = outbox.model_copy(
            update={
                "status": "expired",
                "dead_letter_reason": f"Cancelled: {reason}",
                "updated_at": self._clock.now_utc(),
            }
        )
        await self._persistence.update_outbox(outbox)
        return True

    async def get_pending_count(self, priority: str | None = None) -> int:
        """Get count of pending notifications from persistence."""
        if hasattr(self._persistence, "get_queue_depth"):
            return await self._persistence.get_queue_depth(priority)
        return 0

    async def get_oldest_pending_age(self) -> float | None:
        """Get age of oldest pending notification from persistence."""
        return await self._persistence.get_oldest_pending_age()

    async def process_expired(self, limit: int = 100) -> int:
        """Process expired outbox entries. Returns count processed."""
        expired = await self._persistence.get_expired_outbox(
            limit=limit,
            before=self._clock.now_utc(),
        )
        processed = 0

        for outbox in expired:
            if isinstance(self._persistence, SQLiteNotificationPersistence):
                processed += await self._persistence.expire_unclaimed(
                    outbox.outbox_id, reason="TTL expired", due_only=True
                )
                continue
            outbox = outbox.model_copy(
                update={
                    "status": "expired",
                    "dead_letter_reason": "TTL expired",
                    "updated_at": self._clock.now_utc(),
                }
            )
            await self._persistence.update_outbox(outbox)
            processed += 1

        return processed
