"""Typed, validated, bounded BRAHMA configuration.

No unrestricted ``provider_options`` dictionary (B-D09). All fields are
typed and bounded. No real credential resolution or native credential-store
mutation during B1-B6.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields
from typing import Literal

from trishul.contracts.types import Identifier


def _identifier(value: str) -> None:
    if (
        not isinstance(value, str)
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value) is None
    ):
        raise ValueError("invalid configuration identifier")


@dataclass(frozen=True, slots=True)
class FreshnessPolicy:
    """Per-feed/instrument freshness policy. No universal defaults invented."""

    scope_id: str
    fresh_seconds: int  # > 0, validated at load
    stale_seconds: int  # >= fresh_seconds, validated at load

    def __post_init__(self) -> None:
        if (
            type(self.fresh_seconds) is not int
            or type(self.stale_seconds) is not int
            or not 0 < self.fresh_seconds <= self.stale_seconds <= 2**31 - 1
        ):
            raise ValueError("invalid freshness bounds")


@dataclass(frozen=True, slots=True)
class ResourceLimits:
    """Validated hard resource bounds (B-D06)."""

    max_feeds: int  # > 0
    max_workers: int  # > 0
    max_subscriptions: int  # > 0
    max_consumers: int  # > 0
    max_scopes: int  # > 0, bounded [1, 1024]
    max_queue_entries: int  # > 0
    max_observation_size: int  # > 0, bytes
    max_dedup_entries: int  # > 0
    max_outstanding_callbacks: int  # > 0
    max_outstanding_retries: int  # > 0

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or not 1 <= value <= 2**31 - 1:
                raise ValueError(f"invalid resource bound: {field.name}")
        if self.max_scopes > 1024:
            raise ValueError("max_scopes must be <= 1024")


@dataclass(frozen=True, slots=True)
class SymbolMappingConfig:
    """Provider-specific symbol mapping configuration (reuses existing SymbolMapping
    concepts from trishul.data_factory.ticks without modifying it)."""

    provider: str
    source_symbol: str
    canonical_instrument: str
    config_version: Identifier

    def __post_init__(self) -> None:
        for value in (
            self.provider,
            self.source_symbol,
            self.canonical_instrument,
            self.config_version,
        ):
            _identifier(value)


@dataclass(frozen=True, slots=True)
class BRAHMACfg:
    """Typed BRAHMA feed configuration."""

    provider: str
    feed_id: str
    environment: str  # restricted to "offline" or "demo" at load; "live" excluded (B-D09)
    connection_target: str  # configuration reference only; no real terminal in offline
    credential_ref: Identifier  # reference to shared credential store; never stored here
    subscriptions: tuple[SymbolMappingConfig, ...]
    freshness_policies: tuple[FreshnessPolicy, ...]
    resource_limits: ResourceLimits
    max_retries: int  # >= 0, bounded
    max_backoff_seconds: int  # > 0, bounded
    backoff_base_seconds: int  # > 0, bounded
    gap_handling: Literal["degrade", "block"]  # "ignore" excluded (B-D08)
    overflow_policy: Literal["drop_oldest", "backpressure", "block"]
    notification_enabled: bool = True
    config_version: Identifier | None = None

    def __post_init__(self) -> None:
        for value in (self.provider, self.feed_id, self.credential_ref):
            _identifier(value)
        if self.config_version is not None:
            _identifier(self.config_version)
        if not self.connection_target or len(self.connection_target) > 4096:
            raise ValueError("invalid connection target reference")
        if any(m.provider != self.provider for m in self.subscriptions):
            raise ValueError("mapping provider mismatch")
        if self.environment not in {"offline", "demo"}:
            raise ValueError("BRAHMA environment must be offline or demo")
        if self.gap_handling not in {"degrade", "block"}:
            raise ValueError("invalid gap handling")
        if self.overflow_policy not in {"drop_oldest", "backpressure", "block"}:
            raise ValueError("invalid overflow policy")
        for name in ("max_retries", "max_backoff_seconds", "backoff_base_seconds"):
            value = getattr(self, name)
            minimum = 0 if name == "max_retries" else 1
            if type(value) is not int or not minimum <= value <= 2**31 - 1:
                raise ValueError(f"invalid retry bound: {name}")
        if self.backoff_base_seconds > self.max_backoff_seconds:
            raise ValueError("backoff base exceeds cap")
        if len(self.subscriptions) > self.resource_limits.max_subscriptions:
            raise ValueError("subscription capacity exceeded")
        if len(self.freshness_policies) > self.resource_limits.max_scopes:
            raise ValueError("freshness policy capacity exceeded")
        if len({p.scope_id for p in self.freshness_policies}) != len(self.freshness_policies):
            raise ValueError("duplicate freshness policy")


__all__ = [
    "BRAHMACfg",
    "FreshnessPolicy",
    "ResourceLimits",
    "SymbolMappingConfig",
]
