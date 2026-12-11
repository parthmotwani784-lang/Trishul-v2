import json
from datetime import UTC, datetime
from typing import cast

import pytest

from trishul.environment import OfflineConfig, select_environment
from trishul.structured_logging import Event, encode_event

FIXTURE_UTC = datetime(2026, 1, 1, 12, tzinfo=UTC)


@pytest.mark.parametrize("mode", [None, "", "live", "demo", "Offline", "offline "])
def test_environment_fails_closed(mode: str | None) -> None:
    with pytest.raises(ValueError, match="offline environment"):
        select_environment(mode)


def test_explicit_offline() -> None:
    assert select_environment("offline") == OfflineConfig()


@pytest.mark.security
def test_log_has_only_allowlisted_fields() -> None:
    event = json.loads(encode_event("capability_denied", FIXTURE_UTC, 7, duration_ns=12))
    assert event == {
        "timestamp": "2026-01-01T12:00:00Z",
        "level": "WARNING",
        "event": "capability_denied",
        "schema_revision": 1,
        "component": "foundation",
        "environment": "offline",
        "correlation_id": "fixture-000007",
        "outcome": "denied",
        "reason": "offline_only",
        "duration_ns": 12,
    }


@pytest.mark.security
def test_invalid_event_is_redacted_from_error() -> None:
    synthetic_payload = "fixture-only-external-payload"
    with pytest.raises(ValueError, match="^Unknown foundation event$") as result:
        encode_event(cast(Event, synthetic_payload), FIXTURE_UTC, 1)
    assert synthetic_payload not in str(result.value)


def test_logging_requires_utc_and_synthetic_id() -> None:
    with pytest.raises(ValueError, match="UTC"):
        encode_event("foundation_started", FIXTURE_UTC.replace(tzinfo=None), 1)
    with pytest.raises(ValueError, match="synthetic"):
        encode_event("foundation_started", FIXTURE_UTC, -1)
    with pytest.raises(ValueError, match="nonnegative"):
        encode_event("foundation_started", FIXTURE_UTC, 1, duration_ns=-1)
