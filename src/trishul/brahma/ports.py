"""Provider-independent FeedPort protocol.

Defines subscribe/unsubscribe/capabilities/status. Implementations are owned
by BRAHMA; synthetic providers are offline-only and explicitly injected.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

from .capabilities import FeedCapabilities
from .state import FeedHealth, ScopeKey


class Subscription:
    """Opaque subscription handle returned by FeedPort.subscribe."""

    def __init__(self, subscription_id: str, scope_key: ScopeKey) -> None:
        self._subscription_id = subscription_id
        self._scope_key = scope_key
        self._acknowledged = False

    @property
    def subscription_id(self) -> str:
        return self._subscription_id

    @property
    def scope_key(self) -> ScopeKey:
        return self._scope_key

    @property
    def acknowledged(self) -> bool:
        return self._acknowledged


@runtime_checkable
class FeedPort(Protocol):
    """Provider-independent ingestion port."""

    def subscribe(
        self,
        scope_key: ScopeKey,
        capabilities: FeedCapabilities,
        on_observation: Callable[..., Any],
    ) -> Subscription:  # noqa: ANN001 — protocol callback typed loosely by design
        """Request a subscription. Returns a Subscription handle.

        Subscription request is distinct from provider acknowledgement
        (B-D11). ``acknowledged`` is False until the provider acknowledges.
        """
        ...

    def unsubscribe(self, subscription: Subscription) -> None:
        """End a subscription; no auto-resubscribe after shutdown."""
        ...

    def capabilities(self, provider: str, feed_id: str) -> FeedCapabilities:
        """Advertise feed capabilities (sequence availability, scope, etc.)."""
        ...

    def status(self, scope_key: ScopeKey) -> FeedHealth | None:
        """Current per-scope feed health, or None if never observed."""
        ...


__all__ = [
    "FeedPort",
    "Subscription",
]
