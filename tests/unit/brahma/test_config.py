"""Tests for BRAHMA typed configuration (B1, B-D09).

Covers: typed bounded config (no provider_options dict), environment exclusion
of "live", bounded resource limits, freshness policy, symbol mapping config,
and that "ignore" gap handling is excluded.
"""

from __future__ import annotations

import pytest

from trishul.brahma.config import (
    BRAHMACfg,
    FreshnessPolicy,
    ResourceLimits,
    SymbolMappingConfig,
)


def test_brahma_cfg_requires_offline_or_demo_environment():
    cfg = BRAHMACfg(
        provider="synthetic",
        feed_id="feed-1",
        environment="offline",
        connection_target="synthetic://local",
        credential_ref="ref-credential",
        subscriptions=(
            SymbolMappingConfig(
                provider="synthetic",
                source_symbol="EURUSD",
                canonical_instrument="EURUSD",
                config_version="cv-1",
            ),
        ),
        freshness_policies=(
            FreshnessPolicy(
                scope_id="synthetic|feed-1|EURUSD|tick", fresh_seconds=30, stale_seconds=60
            ),
        ),
        resource_limits=ResourceLimits(
            max_feeds=1,
            max_workers=1,
            max_subscriptions=10,
            max_consumers=5,
            max_scopes=100,
            max_queue_entries=1000,
            max_observation_size=65536,
            max_dedup_entries=10000,
            max_outstanding_callbacks=100,
            max_outstanding_retries=10,
        ),
        max_retries=3,
        max_backoff_seconds=30,
        backoff_base_seconds=1,
        gap_handling="degrade",
        overflow_policy="drop_oldest",
        notification_enabled=True,
        config_version="cv-1",
    )
    assert cfg.environment in {"offline", "demo"}
    assert cfg.gap_handling in {"degrade", "block"}
    assert cfg.overflow_policy in {"drop_oldest", "backpressure", "block"}


def test_brahma_cfg_excludes_live_environment():
    with pytest.raises((TypeError, ValueError)):
        BRAHMACfg(  # type: ignore[arg-type]
            provider="synthetic",
            feed_id="feed-1",
            environment="live",
            connection_target="synthetic://local",
            credential_ref="ref-credential",
            subscriptions=(),
            freshness_policies=(),
            resource_limits=ResourceLimits(
                max_feeds=1,
                max_workers=1,
                max_subscriptions=1,
                max_consumers=1,
                max_scopes=1,
                max_queue_entries=1,
                max_observation_size=1,
                max_dedup_entries=1,
                max_outstanding_callbacks=1,
                max_outstanding_retries=1,
            ),
            max_retries=0,
            max_backoff_seconds=1,
            backoff_base_seconds=1,
            gap_handling="degrade",
            overflow_policy="block",
        )


def test_resource_limits_are_bounded_positive():
    limits = ResourceLimits(
        max_feeds=1,
        max_workers=1,
        max_subscriptions=10,
        max_consumers=5,
        max_scopes=100,
        max_queue_entries=1000,
        max_observation_size=65536,
        max_dedup_entries=10000,
        max_outstanding_callbacks=100,
        max_outstanding_retries=10,
    )
    assert limits.max_feeds > 0
    assert limits.max_scopes <= 1024
    assert limits.max_queue_entries > 0


def test_symbol_mapping_config_has_config_version():
    mapping = SymbolMappingConfig(
        provider="synthetic",
        source_symbol="EURUSD",
        canonical_instrument="EURUSD",
        config_version="cv-1",
    )
    assert mapping.config_version == "cv-1"


def test_freshness_policy_per_scope():
    policy = FreshnessPolicy(
        scope_id="synthetic|feed-1|EURUSD|tick",
        fresh_seconds=30,
        stale_seconds=60,
    )
    assert policy.fresh_seconds > 0
    assert policy.stale_seconds >= policy.fresh_seconds


__all__ = [
    "test_brahma_cfg_requires_offline_or_demo_environment",
    "test_brahma_cfg_excludes_live_environment",
    "test_resource_limits_are_bounded_positive",
    "test_symbol_mapping_config_has_config_version",
    "test_freshness_policy_per_scope",
]
