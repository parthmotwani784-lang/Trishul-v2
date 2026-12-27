"""Shared external-provider boundary: authorization, diagnostics and accounting."""

from __future__ import annotations

import functools
import inspect
import threading
from collections.abc import Callable
from typing import Any

from ..contracts.notification import NotificationEnvelope
from ..contracts.routing import RecipientConfig
from ..contracts.types import DeliveryProvider
from ..ports.provider import (
    DeliveryError,
    PayloadTooLargeError,
    ProviderConfigurationError,
    ProviderUnavailableError,
    RecipientNotFoundError,
)

_HEALTH_SLOTS = threading.BoundedSemaphore(3)


def _sanitized(error: BaseException, provider: DeliveryProvider) -> Exception:
    # No raw text, exception object, reference, destination or chained cause.
    kind = next(
        (
            kind
            for kind in (
                PayloadTooLargeError,
                ProviderConfigurationError,
                RecipientNotFoundError,
                ProviderUnavailableError,
            )
            if isinstance(error, kind)
        ),
        None,
    )
    if kind is not None:
        message = "notification provider operation failed"
        if kind is ProviderUnavailableError:
            message = "notification provider unavailable: rate limited or connect timeout"
        return kind(message, provider=provider, recipient="redacted")
    if isinstance(error, DeliveryError):
        return DeliveryError(
            "notification provider rejected operation",
            provider=provider,
            recipient="redacted",
            retryable=error.retryable,
        )
    return RuntimeError("notification delivery outcome unknown")


def safe_constructor(function: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(function)
    def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
        failure = None
        try:
            return function(self, *args, **kwargs)
        except Exception as error:
            failure = (
                _sanitized(error, self.provider_type)
                if isinstance(error, DeliveryError)
                else ProviderConfigurationError(
                    "notification provider configuration unavailable",
                    provider=self.provider_type,
                    recipient="redacted",
                )
            )
        raise failure from None

    return wrapped


def raw_delivery(function: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(function)
    async def wrapped(
        self: Any, envelope: NotificationEnvelope, recipient: RecipientConfig, **kwargs: Any
    ) -> Any:
        failure = None
        result = None
        try:
            validate_filters(self, envelope, recipient)
            result = await function(self, envelope, recipient, **kwargs)
        except Exception as error:
            failure = _sanitized(error, self.provider_type)
        if failure is not None:
            self._record_terminal("failed" if isinstance(failure, DeliveryError) else "unknown")
            raise failure from None
        self._record_terminal("success")
        return result

    return wrapped


def validate_filters(
    provider: Any, envelope: NotificationEnvelope, recipient: RecipientConfig
) -> None:
    config = provider._config
    priority = envelope.payload.priority.value
    category = envelope.payload.event_category.value
    if (
        not provider._enabled
        or not recipient.enabled
        or recipient.provider != provider.provider_type
        or priority > config.min_severity
        or (config.categories and category not in config.categories)
        or (recipient.priority_filter and priority > recipient.priority_filter.value)
        or (
            recipient.category_filter
            and envelope.payload.event_category not in recipient.category_filter
        )
    ):
        raise ProviderConfigurationError(
            "notification route not authorized",
            provider=provider.provider_type,
            recipient="redacted",
        )


class ExternalProviderBoundary:
    """Public submission cannot bypass the durable dispatcher's isolated worker."""

    _lock: threading.Lock

    async def deliver(self, *args: Any, **kwargs: Any) -> Any:
        raise ProviderConfigurationError(
            "durable isolated dispatch required", provider=self.provider_type, recipient="redacted"
        )

    @property
    def provider_type(self) -> DeliveryProvider:
        raise NotImplementedError

    def _record_terminal(self, outcome: str) -> None:
        with self._lock:
            key = {"success": "_delivered", "failed": "_failures", "unknown": "_unknowns"}[outcome]
            setattr(self, key, getattr(self, key) + 1)
            self._healthy = outcome == "success"
            self._last_error = None if self._healthy else "notification provider operation failed"
            delay = getattr(self, "_safe_retry_after", None)
            if self._last_error is not None and type(delay) is int and 0 <= delay <= 86400:
                self._last_error += f"; retry_after={delay}"

    async def health_check(self) -> bool:
        from uuid import uuid4

        from ..contracts.worker import WorkerBinding
        from ..services.process_ownership import OperationGuard, ownership_scope
        from ..services.provider_worker import ProviderWorkerSupervisor

        if not getattr(self, "_enabled", False):
            self._healthy = False
            return False
        if not hasattr(self, "_health_supervisor"):
            self._health_supervisor = ProviderWorkerSupervisor(max_workers=1)
        if self._health_supervisor.blocked or not _HEALTH_SLOTS.acquire(blocking=False):
            self._healthy = False
            return False
        quiescent = True
        try:
            spec = self.worker_spec()
            spec["health"] = True
            binding = WorkerBinding(
                uuid4().hex,
                ownership_scope(),
                "health",
                "health",
                self.provider_type.value,
                "health",
                1,
                "health",
                "nonmutating",
            )
            guard = OperationGuard.acquire(binding.nonce, "preparation")
            if guard is None:
                return False

            async def permit() -> bool:
                return True

            async def accepted(evidence: dict[str, int | bool]) -> bool:
                return False

            quiescent = False
            result = await self._health_supervisor.execute(
                binding, guard, spec, budget_seconds=5, permit=permit, accepted=accepted
            )
            quiescent = result.quiescent
            healthy = result.outcome == "success" and result.quiescent
            with self._lock:
                self._healthy = healthy
                self._last_error = None if healthy else "provider health unavailable"
            return healthy
        except Exception:
            with self._lock:
                self._healthy = False
                self._last_error = "provider health unavailable"
            return False
        finally:
            if quiescent:
                _HEALTH_SLOTS.release()

    async def close_health(self) -> bool:
        if hasattr(self, "_health_supervisor"):
            return await self._health_supervisor.shutdown()
        return True

    def worker_spec(self) -> dict[str, Any]:
        resolver = self._credential_resolver  # type: ignore[attr-defined]
        # Reject arbitrary custom serialization hooks; trusted process-safe
        # resolver factories can be registered only after interface review.
        from .credentials import SyntheticCredentialResolver

        if type(resolver) is not SyntheticCredentialResolver:
            raise ProviderConfigurationError(
                "process-safe credential resolver required",
                provider=self.provider_type,
                recipient="redacted",
            )
        config = self._config  # type: ignore[attr-defined]
        references = tuple(
            value
            for name in (
                "bot_token_reference",
                "username_reference",
                "password_reference",
                "auth_credential_reference",
            )
            if (value := getattr(config, name, ""))
        )
        snapshot = None
        try:
            snapshot = resolver.worker_snapshot(references)
        except Exception:
            pass
        if snapshot is None:
            raise ProviderConfigurationError(
                "credential worker payload unavailable",
                provider=self.provider_type,
                recipient="redacted",
            )
        resolver = snapshot
        return {
            "provider": self.provider_type.value,
            "config": config,
            "resolver": resolver,
            "runner": run_provider,
        }


def run_provider(
    payload: dict[str, Any], accepted: Callable[[dict[str, int | bool]], None]
) -> dict[str, Any]:
    from .smtp_email import SmtpEmailProvider
    from .telegram import TelegramProvider
    from .webhook import WebhookProvider

    constructors = {
        "telegram": TelegramProvider,
        "email": SmtpEmailProvider,
        "webhook": WebhookProvider,
    }
    outcome = "unknown"
    evidence: dict[str, int | bool] = {}
    try:
        binding = payload.get("_binding")
        if not isinstance(binding, dict) or payload["provider"] != binding.get("provider"):
            raise RuntimeError("worker input binding mismatch")
        if not payload.get("health"):
            if (
                payload["envelope"].notification_id != binding.get("notification_id")
                or payload["recipient"].recipient_id != binding.get("recipient_id")
                or payload["recipient"].provider.value != binding.get("provider")
                or payload["attempt"] != binding.get("attempt")
            ):
                raise RuntimeError("worker operation binding mismatch")
        provider: Any = constructors[payload["provider"]](
            credential_resolver=payload["resolver"], config=payload["config"]
        )
        provider._acceptance_callback = accepted
        if payload.get("health"):
            healthy = provider._health_raw()
            if inspect.isawaitable(healthy):
                import asyncio

                healthy = asyncio.run(healthy)
            return {"outcome": "success" if healthy else "failed", "evidence": {}}
        import asyncio

        receipt = asyncio.run(
            provider._deliver_raw(
                payload["envelope"],
                payload["recipient"],
                attempt=payload["attempt"],
                timeout_seconds=payload["budget"],
            )
        )
        for key in ("status", "message_id", "tls"):
            value = (receipt.response_data or {}).get(key)
            if type(value) in (int, bool):
                evidence[key] = int(value) if type(value) is int else bool(value)
        accepted(evidence)
        outcome = "success"
    except ProviderUnavailableError:
        outcome = "unavailable"
    except DeliveryError:
        outcome = "failed"
    except Exception:
        pass
    return {"outcome": outcome, "evidence": evidence}
