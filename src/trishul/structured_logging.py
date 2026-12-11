"""Encode foundation events with fixed fields and synthetic correlation IDs."""

import json
from datetime import UTC, datetime, timedelta
from typing import Literal

Event = Literal["foundation_started", "capability_denied"]
Level = Literal["INFO", "WARNING"]
EVENTS: dict[Event, tuple[Level, str, str]] = {
    "foundation_started": ("INFO", "ready", "offline_selected"),
    "capability_denied": ("WARNING", "denied", "offline_only"),
}


def encode_event(
    event: Event,
    occurred_at: datetime,
    correlation_id: int,
    *,
    duration_ns: int | None = None,
) -> str:
    """Return JSON containing only validated, explicitly supported telemetry."""
    if occurred_at.utcoffset() != timedelta(0):
        raise ValueError("A UTC event timestamp is required")
    if type(correlation_id) is not int or not 0 <= correlation_id < 1_000_000:
        raise ValueError("A synthetic correlation ID is required")
    if duration_ns is not None and (type(duration_ns) is not int or duration_ns < 0):
        raise ValueError("Duration must be nonnegative monotonic nanoseconds")
    try:
        level, outcome, reason = EVENTS[event]
    except KeyError:
        raise ValueError("Unknown foundation event") from None

    fields: dict[str, object] = {
        "timestamp": occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "level": level,
        "event": event,
        "schema_revision": 1,
        "component": "foundation",
        "environment": "offline",
        "correlation_id": f"fixture-{correlation_id:06d}",
        "outcome": outcome,
        "reason": reason,
    }
    if duration_ns is not None:
        fields["duration_ns"] = duration_ns
    return json.dumps(fields, sort_keys=True, separators=(",", ":"))
