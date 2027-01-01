"""Feed lifecycle: owned synthetic workers, bounded reconnect, epoch fencing (B4).

Every worker is explicitly owned by FeedManager, cooperatively cancellable,
and shutdown requires confirmed termination acknowledgement. Callbacks from
retired epochs are rejected. Reconnects establish new connection epochs; old
worker state never bleeds into the new epoch (B-D04, B-D05, B-D07).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from math import isfinite, log2
from threading import BoundedSemaphore, Condition, Event, Thread
from typing import Literal

from .capabilities import FeedCapabilities
from .clock import ClockIntegrity
from .config import BRAHMACfg, ResourceLimits
from .dedup import DedupTable
from .errors import FeedError, FeedRejected
from .ingest import ObservationValidator
from .observation import Observation
from .ports import Subscription
from .queue import BoundedFeedQueue, QueueFull
from .sequence import SequenceGapDetector
from .state import FeedHealth, ScopeKey

ConnectionState = Literal[
    "disconnected", "connecting", "connected", "acknowledged", "reconnecting", "failed", "shutdown"
]


@dataclass(frozen=True, slots=True)
class WorkerIdentity:
    """Opaque worker identity bound to a connection epoch (B-D04 fencing)."""

    worker_id: str
    connection_epoch: int

    def matches_epoch(self, epoch: int) -> bool:
        return self.connection_epoch == epoch


class FeedWorker:
    """Cooperatively cancellable synthetic provider worker with termination acknowledgement.

    ``run()`` delivers a deterministic script of observations through the
    callback. Cancellation is checked between observations; shutdown waits
    for the terminated event before returning.
    """

    def __init__(
        self,
        identity: WorkerIdentity,
        script: list[Observation],
        on_observation: Callable[[Observation], None],
    ) -> None:
        self._identity = identity
        self._script = script
        self._on_observation = on_observation
        self._cancel = Event()
        self._terminated = Event()
        self._thread: Thread | None = None
        self._index = 0
        self._delivered = 0
        self._state: ConnectionState = "disconnected"
        self._lock = Condition()
        self._running = False

    @property
    def identity(self) -> WorkerIdentity:
        return self._identity

    @property
    def state(self) -> ConnectionState:
        with self._lock:
            return self._state

    @property
    def is_terminated(self) -> bool:
        return self._terminated.is_set()

    @property
    def delivered_count(self) -> int:
        with self._lock:
            return self._delivered

    def connect(self) -> None:
        with self._lock:
            self._state = "connected"

    def acknowledge(self) -> None:
        with self._lock:
            self._state = "acknowledged"

    def cancel(self) -> None:
        self._cancel.set()

    def _deliver_one(self, observation: Observation) -> None:
        try:
            self._on_observation(observation)
        except QueueFull:
            # Overflow is evidence, not a worker failure; the queue records it.
            pass
        with self._lock:
            self._delivered += 1

    def run(self) -> None:
        """Synchronous delivery loop: cancellable between observations."""
        with self._lock:
            if self._running or self._terminated.is_set():
                raise FeedError(scope=self._identity.worker_id, reason="worker_already_started")
            self._running = True
            self._terminated.clear()
        try:
            with self._lock:
                self._state = "connected"
            while self._index < len(self._script):
                if self._cancel.is_set():
                    return
                observation = self._script[self._index]
                self._index += 1
                self._deliver_one(observation)
        finally:
            with self._lock:
                self._state = "shutdown"
                self._running = False
            self._terminated.set()

    def start(self) -> None:
        """Run the delivery loop in an owned thread."""
        with self._lock:
            if self._thread is not None or self._terminated.is_set() or self._running:
                raise FeedError(scope=self._identity.worker_id, reason="worker_already_started")
            self._thread = Thread(
                target=self.run, daemon=True, name=f"brahma-worker-{self._identity.worker_id}"
            )
            self._thread.start()

    def join(self, deadline_seconds: float) -> bool:
        """Wait for termination acknowledgement within a bounded budget."""
        if not isfinite(deadline_seconds) or deadline_seconds < 0:
            raise ValueError("invalid join deadline")
        thread = self._thread
        if thread is None:
            with self._lock:
                return not self._running
        thread.join(timeout=deadline_seconds)
        return not thread.is_alive() and self._terminated.is_set()


class ResourceTracker:
    """Enforces BRAHMACfg.resource_limits (B-D06 hard bounds)."""

    def __init__(self, limits: ResourceLimits) -> None:
        self._limits = limits
        self._feeds: set[str] = set()
        self._scopes: set[str] = set()
        self._subscriptions: set[str] = set()
        self._workers: set[str] = set()

    def admit_connection(self, scope_id: str, feed_id: str) -> None:
        """Check both bounds before retaining either identity; caller holds the lock."""
        if scope_id not in self._scopes and len(self._scopes) >= self._limits.max_scopes:
            raise FeedError(scope=scope_id, reason="scope_capacity_exceeded")
        if feed_id not in self._feeds and len(self._feeds) >= self._limits.max_feeds:
            raise FeedError(scope=feed_id, reason="feed_capacity_exceeded")
        self._scopes.add(scope_id)
        self._feeds.add(feed_id)

    def check_feed(self, feed_id: str) -> None:
        if feed_id in self._feeds:
            return
        if len(self._feeds) >= self._limits.max_feeds:
            raise FeedError(scope=feed_id, reason="feed_capacity_exceeded")
        self._feeds.add(feed_id)

    def check_scope(self, scope_id: str) -> None:
        if scope_id in self._scopes:
            return
        if len(self._scopes) >= self._limits.max_scopes:
            raise FeedError(scope=scope_id, reason="scope_capacity_exceeded")
        self._scopes.add(scope_id)

    def check_subscription(self, subscription_id: str) -> None:
        if subscription_id in self._subscriptions:
            return
        if len(self._subscriptions) >= self._limits.max_subscriptions:
            raise FeedError(scope=subscription_id, reason="subscription_capacity_exceeded")
        self._subscriptions.add(subscription_id)

    def check_worker(self, worker_id: str) -> None:
        if worker_id in self._workers:
            return
        if len(self._workers) >= self._limits.max_workers:
            raise FeedError(scope=worker_id, reason="worker_capacity_exceeded")
        self._workers.add(worker_id)

    def release(self, worker_id: str, subscription_id: str, scope_id: str, feed_id: str) -> None:
        self._workers.discard(worker_id)
        self._subscriptions.discard(subscription_id)
        # Feeds/scopes remain registered (reconnect may reuse them); only
        # worker/subscription ownership is released.


class FeedManager:
    """Owns feed workers, subscriptions and bounded queues per scope.

    Scope-keyed fencing: different feeds, accounts, epochs or instruments
    never share workers, queues or dedup state (B-D04).
    """

    def __init__(
        self,
        cfg: BRAHMACfg,
        *,
        now: Callable[[], float],
        wall_now: Callable[[], datetime] | None = None,
    ) -> None:
        self._cfg = cfg
        self._now = now
        self._limits = cfg.resource_limits
        self._tracker = ResourceTracker(self._limits)
        self._epoch_by_scope: dict[str, int] = {}
        self._workers: dict[str, FeedWorker] = {}  # subscription_id -> worker
        self._queues: dict[str, BoundedFeedQueue[Observation]] = {}  # subscription_id -> queue
        self._subscriptions: dict[str, Subscription] = {}
        self._overflows: dict[str, int] = {}  # scope_id -> dropped count
        self._state: ConnectionState = "disconnected"
        self._shutdown = False
        self._reconnect_attempts: dict[str, int] = {}
        self._lock = Condition()
        self._wall_now = wall_now or (lambda: datetime.now(UTC))
        self._validator = ObservationValidator(now=self._wall_now)
        self._latest: dict[str, Observation] = {}
        self._sequence: dict[str, SequenceGapDetector] = {}
        self._sequence_keys: dict[str, str] = {}
        self._sequence_groups: dict[str, SequenceGapDetector] = {}
        self._capabilities_by_scope: dict[str, FeedCapabilities] = {}
        self._dedup = DedupTable(max_entries=self._limits.max_dedup_entries, ttl_seconds=300)
        self._clock = ClockIntegrity(now=self._wall_now, max_skew_seconds=0)
        self._invalid: set[str] = set()
        self._callbacks: dict[str, Callable[[Observation], None]] = {}
        self._callback_slots = BoundedSemaphore(self._limits.max_outstanding_callbacks)
        self._retry_slots = BoundedSemaphore(self._limits.max_outstanding_retries)
        self._active_callbacks: dict[str, int] = {}

    # -- connection ---------------------------------------------------------

    def connect(self, scope_key: ScopeKey) -> int:
        with self._lock:
            if self._shutdown:
                raise FeedError(scope=scope_key.scope_id, reason="manager_shutdown")
            if any(
                sub.scope_key.connection_id == scope_key.connection_id
                for sub in self._subscriptions.values()
            ):
                raise FeedRejected(
                    scope=scope_key.scope_id, reason="active_scope_requires_reconnect"
                )
            self._tracker.admit_connection(scope_key.connection_id, scope_key.feed_id)
            epoch = self._epoch_by_scope.get(scope_key.connection_id, 0) + 1
            self._epoch_by_scope[scope_key.connection_id] = epoch
            self._state = "connected"
            self._reconnect_attempts.setdefault(scope_key.connection_id, 0)
            return epoch

    def current_epoch(self, scope_id: str) -> int:
        with self._lock:
            parts = json.loads(scope_id)
            parts[5] = 0
            return self._epoch_by_scope.get(json.dumps(parts, separators=(",", ":")), 0)

    # -- subscription lifecycle --------------------------------------------

    def subscribe(
        self,
        scope_key: ScopeKey,
        capabilities: object,
        on_observation: Callable[[Observation], None],
    ) -> Subscription:
        with self._lock:
            if self._shutdown:
                raise FeedError(scope=scope_key.scope_id, reason="manager_shutdown")
            epoch = self.current_epoch(scope_key.scope_id)
            if epoch == 0:
                raise FeedRejected(scope=scope_key.scope_id, reason="feed_not_connected")
            if scope_key.connection_epoch != epoch:
                raise FeedRejected(scope=scope_key.scope_id, reason="retired_scope_epoch")
            if scope_key.subscription_id in self._subscriptions:
                raise FeedRejected(scope=scope_key.scope_id, reason="duplicate_subscription")
            if len(self._callbacks) >= self._limits.max_consumers:
                raise FeedRejected(scope=scope_key.scope_id, reason="consumer_capacity_exceeded")
            self._tracker.check_subscription(scope_key.subscription_id)
            try:
                self._tracker.check_worker(scope_key.subscription_id)
            except FeedError:
                self._tracker._subscriptions.discard(scope_key.subscription_id)
                raise
            subscription = Subscription(scope_key.subscription_id, scope_key)
            queue: BoundedFeedQueue[Observation] = BoundedFeedQueue[Observation](
                scope_id=scope_key.scope_id,
                max_entries=self._limits.max_queue_entries,
                overflow_policy=self._cfg.overflow_policy,
            )
            self._subscriptions[scope_key.subscription_id] = subscription
            caps = (
                capabilities
                if isinstance(capabilities, FeedCapabilities)
                else self.capabilities(scope_key.provider, scope_key.feed_id)
            )
            previous_caps = self._capabilities_by_scope.get(scope_key.connection_id)
            if (
                caps.provider != scope_key.provider
                or caps.feed_id != scope_key.feed_id
                or previous_caps is not None
                and previous_caps != caps
            ):
                self._subscriptions.pop(scope_key.subscription_id)
                self._tracker.release(
                    scope_key.subscription_id,
                    scope_key.subscription_id,
                    scope_key.scope_id,
                    scope_key.feed_id,
                )
                raise FeedRejected(scope=scope_key.scope_id, reason="capability_scope_mismatch")
            self._capabilities_by_scope[scope_key.connection_id] = caps
            if scope_key.connection_id not in self._sequence:
                sequence_key = (
                    json.dumps(
                        (
                            scope_key.provider,
                            scope_key.feed_id,
                            scope_key.account_id,
                            scope_key.session_id,
                            scope_key.runtime_instance,
                            scope_key.config_version,
                        )
                    )
                    if caps.sequence_scope == "feed"
                    else scope_key.connection_id
                )
                self._sequence_keys[scope_key.connection_id] = sequence_key
                if sequence_key not in self._sequence_groups:
                    self._sequence_groups[sequence_key] = SequenceGapDetector(
                        caps, now=self._wall_now, max_scopes=1
                    )
                self._sequence[scope_key.connection_id] = self._sequence_groups[sequence_key]
            self._queues[scope_key.subscription_id] = queue
            worker = FeedWorker(
                WorkerIdentity(scope_key.subscription_id, epoch),
                [],
                lambda obs: self._deliver(epoch, scope_key.subscription_id, obs),
            )
            self._workers[scope_key.subscription_id] = worker
            self._callbacks[scope_key.subscription_id] = on_observation
            worker.connect()
            return subscription

    def acknowledge(self, subscription: Subscription) -> None:
        with self._lock:
            sub = self._subscriptions.get(subscription.subscription_id)
            if sub is not subscription:
                raise FeedRejected(
                    scope=subscription.scope_key.scope_id, reason="unknown_subscription"
                )
            sub._acknowledged = True

    def subscription(self, subscription_id: str) -> Subscription | None:
        with self._lock:
            return self._subscriptions.get(subscription_id)

    # -- delivery with epoch fencing ---------------------------------------

    def _deliver(self, epoch: int, subscription_id: str, observation: Observation) -> None:
        with self._lock:
            if self._shutdown:
                return
            subscription = self._subscriptions.get(subscription_id)
            if subscription is None:
                return
            # Retired-epoch fencing: callbacks from old workers are rejected.
            if self._epoch_by_scope.get(subscription.scope_key.connection_id, 0) != epoch:
                return
            queue = self._queues.get(subscription_id)
            if queue is None:
                return
            key = subscription.scope_key
            if (
                observation.identity.provider != key.provider
                or observation.identity.feed_id != key.feed_id
                or observation.instrument != key.canonical_instrument
                or observation.identity.source_symbol != key.source_symbol
                or observation.identity.data_type != key.data_type
                or observation.identity.timeframe != key.timeframe
                or observation.identity.price_basis != key.price_basis
                or observation.config_version != key.config_version
                or (observation.account.account_id if observation.account else None)
                != key.account_id
                or (observation.session.session_id if observation.session else None)
                != key.session_id
            ):
                self._invalid.add(key.connection_id)
                raise FeedRejected(scope=key.scope_id, reason="observation_scope_mismatch")
            if len(repr(observation).encode("utf-8")) > self._limits.max_observation_size:
                self._invalid.add(key.connection_id)
                raise FeedRejected(scope=key.scope_id, reason="observation_size_exceeded")
            try:
                self._validator.validate(observation)
                dedup_scope = self._sequence_keys[key.connection_id]
                verdict = self._dedup.check(observation, self._wall_now(), scope_id=dedup_scope)
                if verdict == "conflict":
                    self._invalid.add(dedup_scope)
                    raise FeedRejected(scope=key.scope_id, reason="conflicting_observation")
                if verdict == "duplicate":
                    previous = self._latest.get(subscription_id)
                    if previous is not None and previous.identity == observation.identity:
                        return
                self._dedup.record(observation, self._wall_now(), scope_id=dedup_scope)
            except FeedRejected:
                self._invalid.add(key.connection_id)
                raise
            self._sequence[key.connection_id].observe(
                self._sequence_keys[key.connection_id], observation.source_sequence
            )
            self._latest[subscription_id] = observation
            before = queue.overflow_count()
            try:
                queue.put(observation)
                dropped = queue.overflow_count() - before
            except QueueFull:
                dropped = 1
            self._overflows[key.connection_id] = self._overflows.get(key.connection_id, 0) + dropped

    def drain(self, subscription_id: str, timeout: float = 0.0) -> list[Observation]:
        """Bounded consumer work on the caller's thread, outside the feed lock."""
        with self._lock:
            queue = self._queues.get(subscription_id)
            callback = self._callbacks.get(subscription_id)
        if queue is None:
            return []
        collected: list[Observation] = []
        for _ in range(self._limits.max_queue_entries):
            item = queue.get(timeout=timeout if not collected else 0)
            if item is None:
                break
            collected.append(item)
            if callback is not None:
                with self._lock:
                    if self._shutdown or self._queues.get(subscription_id) is not queue:
                        raise FeedError(scope=subscription_id, reason="consumer_retired")
                    if not self._callback_slots.acquire(blocking=False):
                        self._invalid.add(
                            self._subscriptions[subscription_id].scope_key.connection_id
                        )
                        raise FeedError(scope=subscription_id, reason="callback_capacity_exceeded")
                    self._active_callbacks[subscription_id] = (
                        self._active_callbacks.get(subscription_id, 0) + 1
                    )
                try:
                    callback(item)
                except Exception:
                    with self._lock:
                        sub = self._subscriptions.get(subscription_id)
                        if sub is not None:
                            self._invalid.add(sub.scope_key.connection_id)
                    raise FeedError(
                        scope=subscription_id, reason="consumer_callback_failed"
                    ) from None
                finally:
                    with self._lock:
                        remaining = self._active_callbacks[subscription_id] - 1
                        if remaining:
                            self._active_callbacks[subscription_id] = remaining
                        else:
                            self._active_callbacks.pop(subscription_id)
                    self._callback_slots.release()
        return collected

    def overflow_count(self, scope_id: str) -> int:
        with self._lock:
            parts = json.loads(scope_id)
            parts[5] = 0
            return self._overflows.get(json.dumps(parts, separators=(",", ":")), 0)

    def ingest(self, subscription_id: str, observation: Observation) -> None:
        """Deliver one observation with the worker's current connection epoch."""
        with self._lock:
            worker = self._workers.get(subscription_id)
            if worker is None or self._shutdown:
                return
            epoch = worker.identity.connection_epoch
        self._deliver(epoch, subscription_id, observation)

    def unsubscribe(self, subscription_id: str | Subscription) -> None:
        """End a subscription; no auto-resubscribe after shutdown (FeedPort)."""
        with self._lock:
            if isinstance(subscription_id, Subscription):
                handle = subscription_id
                subscription_id = handle.subscription_id
                if self._subscriptions.get(subscription_id) is not handle:
                    raise FeedRejected(scope=subscription_id, reason="retired_subscription")
            worker = self._workers.get(subscription_id)
            sub = self._subscriptions.get(subscription_id)
            if self._active_callbacks.get(subscription_id, 0):
                raise FeedError(scope=subscription_id, reason="consumer_termination_blocked")
        if sub is None:
            raise FeedRejected(scope=subscription_id, reason="unknown_subscription")
        if worker is not None:
            worker.cancel()
            if not worker.join(deadline_seconds=2.0):
                self._state = "failed"
                raise FeedError(scope=subscription_id, reason="worker_termination_blocked")
            with self._lock:
                if self._workers.get(subscription_id) is not worker:
                    return
                if self._active_callbacks.get(subscription_id, 0):
                    raise FeedError(scope=subscription_id, reason="consumer_termination_blocked")
                self._workers.pop(subscription_id, None)
                self._queues.pop(subscription_id, None)
                self._subscriptions.pop(subscription_id, None)
                self._latest.pop(subscription_id, None)
                self._callbacks.pop(subscription_id, None)
                self._tracker.release(
                    worker.identity.worker_id,
                    subscription_id,
                    sub.scope_key.scope_id,
                    sub.scope_key.feed_id,
                )

    def capabilities(self, provider: str, feed_id: str) -> FeedCapabilities:
        """Advertise feed capabilities. Synthetic providers declare no
        source sequence by default; callers override per provider (B-D03)."""
        return FeedCapabilities(provider=provider, feed_id=feed_id)

    def status(self, scope_key: ScopeKey) -> FeedHealth | None:
        """Read-time, fail-closed evidence from the current owned subscription."""
        with self._lock:
            sub = self._subscriptions.get(scope_key.subscription_id)
            if sub is None or sub.scope_key != scope_key:
                return None
            obs = self._latest.get(scope_key.subscription_id)
            policy = next(
                (p for p in self._cfg.freshness_policies if p.scope_id == scope_key.scope_id), None
            )
            until = (
                obs.event_at + timedelta(seconds=policy.fresh_seconds)
                if obs is not None and policy is not None
                else None
            )
            seq = self._sequence[scope_key.connection_id].status(
                self._sequence_keys[scope_key.connection_id]
            )
            stamp = self._wall_now()
            health = FeedHealth(
                scope_key=scope_key,
                state="healthy",
                freshness="fresh" if until else "unknown",
                sequence_status=seq,
                clock_status=self._clock.check(obs.event_at, obs.received_at)
                if obs
                else "untrusted",
                connection_epoch=self.current_epoch(scope_key.scope_id),
                last_valid_at=obs.event_at if obs else None,
                fresh_until=until,
                received_at=obs.received_at if obs else stamp,
                gap_evidence="unresolved_sequence_gap" if seq == "gap" else None,
            ).at(stamp)
            mapping_verified = (
                self._cfg.config_version is not None
                and scope_key.config_version == self._cfg.config_version
                and any(
                    m.provider == scope_key.provider
                    and m.source_symbol == scope_key.source_symbol
                    and m.canonical_instrument == scope_key.canonical_instrument
                    and m.config_version == scope_key.config_version
                    for m in self._cfg.subscriptions
                )
            )
            if not mapping_verified:
                health = replace(health, state="unknown")
            if (
                self._shutdown
                or self._state == "failed"
                or scope_key.connection_id in self._invalid
                or self._sequence_keys[scope_key.connection_id] in self._invalid
            ):
                return replace(health, state="failed")
            if not sub.acknowledged or self._overflows.get(scope_key.connection_id, 0):
                return replace(health, state="degraded")
            return health

    # -- reconnect ----------------------------------------------------------

    def backoff_deadline(self, scope_id: str, attempt: int) -> float:
        """Pure backoff delay in seconds (no sleeping): bounded by config."""
        base = float(self._cfg.backoff_base_seconds)
        cap = float(self._cfg.max_backoff_seconds)
        if type(attempt) is not int or attempt < 0:
            raise ValueError("invalid retry attempt")
        if attempt >= max(0, log2(cap / base)):
            return cap
        return float(min(cap, base * (2**attempt)))

    def reconnect(self, scope_key: ScopeKey) -> int:
        """Establish a new connection epoch; old worker is terminated first."""
        if not self._retry_slots.acquire(blocking=False):
            raise FeedError(scope=scope_key.scope_id, reason="retry_capacity_exceeded")
        try:
            return self._reconnect(scope_key)
        finally:
            self._retry_slots.release()

    def _reconnect(self, scope_key: ScopeKey) -> int:
        with self._lock:
            if self._shutdown:
                raise FeedError(scope=scope_key.scope_id, reason="manager_shutdown")
            # Admission precedes *all* per-request retention, including exhausted
            # retries. Refused identities must never grow the retry dictionary.
            self._tracker.admit_connection(scope_key.connection_id, scope_key.feed_id)
            attempts = min(
                self._reconnect_attempts.get(scope_key.connection_id, 0) + 1,
                self._cfg.max_retries + 1,
            )
            if attempts > self._cfg.max_retries:
                self._state = "failed"
                self._reconnect_attempts[scope_key.connection_id] = attempts
                raise FeedError(
                    scope=scope_key.scope_id,
                    reason="reconnect_retries_exhausted",
                    retryable=False,
                )
            self._reconnect_attempts[scope_key.connection_id] = attempts
            self._state = "reconnecting"

        # Terminate the old worker for this scope's subscriptions outside the lock.
        self._retire_scope_workers(scope_key.connection_id)

        epoch = self.connect(scope_key)
        return epoch

    def _retire_scope_workers(self, scope_id: str) -> None:
        with self._lock:
            to_stop = [
                (sid, worker, self._subscriptions[sid])
                for sid, worker in self._workers.items()
                if self._subscriptions[sid].scope_key.connection_id == scope_id
            ]
            if any(self._active_callbacks.get(sid, 0) for sid, _, _ in to_stop):
                raise FeedError(scope=scope_id, reason="consumer_termination_blocked")
        for subscription_id, worker, sub in to_stop:
            worker.cancel()
            terminated = worker.join(deadline_seconds=5.0)
            if not terminated:
                # Blocked/degraded: ownership cannot be released.
                with self._lock:
                    self._state = "failed"
                raise FeedError(
                    scope=scope_id,
                    reason="worker_termination_blocked",
                    retryable=False,
                )
            with self._lock:
                if self._workers.get(subscription_id) is not worker:
                    continue
                if self._active_callbacks.get(subscription_id, 0):
                    raise FeedError(scope=subscription_id, reason="consumer_termination_blocked")
                self._tracker.release(
                    worker.identity.worker_id,
                    subscription_id,
                    scope_id,
                    sub.scope_key.feed_id,
                )
                self._workers.pop(subscription_id, None)
                self._queues.pop(subscription_id, None)
                self._subscriptions.pop(subscription_id, None)
                self._latest.pop(subscription_id, None)
                self._callbacks.pop(subscription_id, None)

    # -- shutdown -----------------------------------------------------------

    def shutdown(self) -> None:
        """Cancel all workers and require confirmed termination acknowledgement."""
        with self._lock:
            if self._shutdown and not self._workers:
                return
            self._shutdown = True
            workers = list(self._workers.values())
        for worker in workers:
            worker.cancel()
        with self._lock:
            blocked = bool(self._active_callbacks)
        for worker in workers:
            terminated = worker.join(deadline_seconds=5.0)
            if not terminated:
                blocked = True
        if blocked:
            self._state = "failed"
            raise FeedError(scope="feed_manager", reason="shutdown_blocked", retryable=False)
        with self._lock:
            self._workers.clear()
            self._queues.clear()
            self._subscriptions.clear()
            self._callbacks.clear()
            self._latest.clear()
            self._state = "shutdown"

    def workers(self) -> list[str]:
        with self._lock:
            return list(self._workers.keys())

    def state(self) -> ConnectionState:
        with self._lock:
            return self._state


__all__ = [
    "ConnectionState",
    "FeedManager",
    "FeedWorker",
    "ResourceTracker",
    "WorkerIdentity",
]
