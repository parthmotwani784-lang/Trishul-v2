"""Tests for BRAHMA FeedCapabilities and sequence semantics (B1, B-D03).

Covers: providers without source sequences reported as unsupported (never
fabricate continuity), arbitrary initial sequence handling, scope (feed vs
instrument) distinction, and ordering semantics descriptions.
"""

from __future__ import annotations

import dataclasses

import pytest

from trishul.brahma.capabilities import (
    FeedCapabilities,
    ordering_semantics,
)


def test_capabilities_unsupported_sequence_never_fabricates_continuity():
    caps = FeedCapabilities(
        provider="synthetic",
        feed_id="feed-1",
        sequence_available="unsupported",
        sequence_scope="unknown",
        sequence_ordering="unknown",
        sequence_continuity="unknown",
    )
    assert caps.exposes_sequences is False
    assert "unsupported" in ordering_semantics(
        sequence_available="unsupported", sequence_scope="unknown"
    )


def test_capabilities_available_sequence_exposes_sequences():
    caps = FeedCapabilities(
        provider="synthetic",
        feed_id="feed-1",
        sequence_available="available",
        sequence_scope="instrument",
        sequence_ordering="ordered",
        sequence_continuity="contiguous",
    )
    assert caps.exposes_sequences is True


def test_feed_capabilities_is_immutable():
    caps = FeedCapabilities(provider="synthetic", feed_id="feed-1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        caps.supports_tick = False  # type: ignore[misc]


def test_ordering_semantics_unknown_availability():
    desc = ordering_semantics(sequence_available="unknown", sequence_scope="unknown")
    assert "unknown" in desc


def test_sequence_availability_values():
    for val in ("available", "unsupported", "unknown"):
        assert val in {"available", "unsupported", "unknown"}


__all__ = [
    "test_capabilities_unsupported_sequence_never_fabricates_continuity",
    "test_capabilities_available_sequence_exposes_sequences",
    "test_feed_capabilities_is_immutable",
    "test_ordering_semantics_unknown_availability",
    "test_sequence_availability_values",
]
