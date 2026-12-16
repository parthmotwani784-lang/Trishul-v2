"""Failure injection provider for testing resilience."""

import asyncio
import random
from datetime import UTC, datetime
from enum import Enum

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryAttempt, DeliveryProvider
from ..ports.provider import (
    DeliveryProviderPort,
    ProviderUnavailableError,
)


class FailureMode(Enum):
    """Types of failures to inject."""
    NONE = "none"
    ALWAYS_FAIL = "always_fail"
    RANDOM_FAIL = "random_fail"
    TIMEOUT = "timeout"
    SLOW_RESPONSE = "slow_response"
    INTERMITTENT = "intermittent"
    FIRST_N_SUCCEED = "first_n_succeed"
    ALTERNATE = "alternate"


class FailureInjectionProvider(DeliveryProviderPort):
    """Provider that injects configurable failures for testing.

    Allows deterministic testing of retry logic, circuit breakers,
    dead letter handling, and other resilience patterns.
    """

    def __init__(
        self,
        mode: FailureMode = FailureMode.NONE,
        *,
        failure_rate: float = 0.5,
        fail_after: int = 3,
        timeout_seconds: float = 30.0,
        slow_delay_seconds: float = 5.0,
        error_message: str = "Injected failure",
        retryable: bool = True,
        seed: int | None = None,
    ):
        """Initialize the failure injection provider.

        Args:
            mode: Failure injection mode
            failure_rate: Probability of failure for random mode (0.0-1.0)
            fail_after: Number of successes before failing (for FIRST_N_SUCCEED)
            timeout_seconds: Timeout for timeout mode
            slow_delay_seconds: Delay for slow response mode
            error_message: Error message to return
            retryable: Whether failures are retryable
            seed: Random seed for deterministic behavior
        """
        self.mode = mode
        self.failure_rate = failure_rate
        self.fail_after = fail_after
        self.timeout_seconds = timeout_seconds
        self.slow_delay_seconds = slow_delay_seconds
        self.error_message = error_message
        self.retryable = retryable
        self._rng = random.Random(seed)
        self._delivery_count = 0
        self._success_count = 0
        self._lock = asyncio.Lock()
        self._healthy = True

    @property
    def provider_type(self) -> DeliveryProvider:
        return DeliveryProvider.FAILURE_INJECTION

    @property
    def supports_async(self) -> bool:
        return True

    @property
    def max_payload_size(self) -> int:
        return 1024 * 1024  # 1 MB

    async def deliver(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        *,
        attempt: int,
        timeout_seconds: float = 30.0,
    ) -> DeliveryAttempt:
        """Deliver with injected failure behavior."""
        async with self._lock:
            if not self._healthy:
                raise ProviderUnavailableError(
                    f"Provider {self.provider_type.value} marked unhealthy for recipient {recipient.recipient_id}",
                    provider=self.provider_type,
                    recipient=recipient.recipient_id,
                )

            self._delivery_count += 1

            # Determine if this attempt should fail
            should_fail = self._should_fail(attempt)

            if should_fail:
                return await self._create_failed_attempt(envelope, recipient, attempt)
            else:
                self._success_count += 1
                return await self._create_successful_attempt(envelope, recipient, attempt)

    def _should_fail(self, attempt: int) -> bool:
        """Determine if this attempt should fail based on mode."""
        match self.mode:
            case FailureMode.NONE:
                return False
            case FailureMode.ALWAYS_FAIL:
                return True
            case FailureMode.RANDOM_FAIL:
                return self._rng.random() < self.failure_rate
            case FailureMode.TIMEOUT:
                return True  # Will timeout
            case FailureMode.SLOW_RESPONSE:
                return False  # Will succeed but slowly
            case FailureMode.INTERMITTENT:
                return self._delivery_count % 2 == 0
            case FailureMode.FIRST_N_SUCCEED:
                return self._success_count >= self.fail_after
            case FailureMode.ALTERNATE:
                return self._delivery_count % 2 == 0
            case _:
                return False

    async def _create_failed_attempt(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        attempt: int,
    ) -> DeliveryAttempt:
        """Create a failed delivery attempt."""
        match self.mode:
            case FailureMode.TIMEOUT:
                # Simulate timeout by sleeping longer than timeout
                await asyncio.sleep(self.timeout_seconds + 1)
                error = f"Timeout after {self.timeout_seconds}s"
            case FailureMode.SLOW_RESPONSE:
                # Should not reach here for slow response (it succeeds)
                await asyncio.sleep(self.slow_delay_seconds)
                error = self.error_message
            case _:
                error = self.error_message

        return DeliveryAttempt(
            attempt_id=f"fail-{self._delivery_count}",
            notification_id=envelope.notification_id,
            provider=self.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            status="failed",
            error_message=error,
            latency_ms=int(self.timeout_seconds * 1000) if self.mode == FailureMode.TIMEOUT else 1,
        )

    async def _create_successful_attempt(
        self,
        envelope: NotificationEnvelope,
        recipient: RecipientConfig,
        attempt: int,
    ) -> DeliveryAttempt:
        """Create a successful delivery attempt."""
        if self.mode == FailureMode.SLOW_RESPONSE:
            await asyncio.sleep(self.slow_delay_seconds)
            latency = int(self.slow_delay_seconds * 1000)
        else:
            latency = 1

        return DeliveryAttempt(
            attempt_id=f"success-{self._delivery_count}",
            notification_id=envelope.notification_id,
            provider=self.provider_type,
            recipient=recipient.recipient_id,
            attempted_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            status="success",
            response_data={"mode": self.mode.value, "attempt": attempt},
            latency_ms=latency,
        )

    async def validate_recipient(self, recipient: RecipientConfig) -> bool:
        """Validate recipient."""
        if self.mode == FailureMode.ALWAYS_FAIL:
            return False
        return bool(recipient.address.strip())

    async def health_check(self) -> bool:
        """Health check - fails if in always-fail mode."""
        if self.mode == FailureMode.ALWAYS_FAIL:
            return False
        return self._healthy

    async def get_delivery_metrics(self) -> dict[str, float]:
        """Get metrics."""
        async with self._lock:
            return {
                "total_attempts": float(self._delivery_count),
                "successful": float(self._success_count),
                "failed": float(self._delivery_count - self._success_count),
                "success_rate": (
                    self._success_count / self._delivery_count
                    if self._delivery_count > 0 else 1.0
                ),
            }

    # Configuration methods for testing
    def set_mode(self, mode: FailureMode) -> None:
        """Change failure mode."""
        self.mode = mode

    def set_failure_rate(self, rate: float) -> None:
        """Change failure rate."""
        self.failure_rate = max(0.0, min(1.0, rate))

    def set_seed(self, seed: int | None) -> None:
        """Change random seed."""
        self._rng = random.Random(seed)

    def reset_counters(self) -> None:
        """Reset delivery counters."""
        self._delivery_count = 0
        self._success_count = 0

    def set_healthy(self, healthy: bool) -> None:
        """Set health state."""
        self._healthy = healthy