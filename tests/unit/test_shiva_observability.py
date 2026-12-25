"""Observability tests: notification deduplication key and read-only dashboard views."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from trishul.contracts.types import utc_datetime
from trishul.dashboard.models import AccountView, ModuleView
from trishul.notification_system.contracts.notification import (
    NotificationCategory,
    NotificationEvent,
    NotificationPriority,
)

UTC = timezone.utc


def _event(*, account_id: str = "acct-alpha", custom_key: str | None = None) -> NotificationEvent:
    return NotificationEvent(
        kind="notification_event",
        schema_version=1,
        source_module="trishul.shiva.execution",
        event_category=NotificationCategory.EXECUTION_RECONCILED,
        priority=NotificationPriority.P3,
        title="execution reconciled",
        message="order filled",
        account_id=account_id,
        deduplication_key=custom_key,
        event_timestamp=utc_datetime(datetime(2026, 12, 25, 10, 0, 0, tzinfo=UTC)),
    )


def test_notification_deduplication_key_is_stable_for_same_event():
    now = utc_datetime(datetime(2026, 12, 25, 10, 0, 1, tzinfo=UTC))
    first = _event().to_payload(notification_id="n-1", created_at=now)
    second = _event().to_payload(notification_id="n-2", created_at=now)
    assert first.deduplication_key is not None
    assert second.deduplication_key is not None
    # Same event fields => identical deduplication key, regardless of notification id.
    assert first.deduplication_key.to_string() == second.deduplication_key.to_string()


def test_notification_deduplication_key_differs_by_account():
    alpha = _event(account_id="acct-alpha").to_payload(
        notification_id="n-1",
        created_at=utc_datetime(datetime(2026, 12, 25, 10, 0, 1, tzinfo=UTC)),
    )
    beta = _event(account_id="acct-beta").to_payload(
        notification_id="n-2",
        created_at=utc_datetime(datetime(2026, 12, 25, 10, 0, 1, tzinfo=UTC)),
    )
    assert alpha.deduplication_key is not None
    assert beta.deduplication_key is not None
    assert alpha.deduplication_key.to_string() != beta.deduplication_key.to_string()


def test_custom_deduplication_key_is_honored():
    now = utc_datetime(datetime(2026, 12, 25, 10, 0, 1, tzinfo=UTC))
    event = _event(custom_key="shiva-exec-1")
    payload = event.to_payload(notification_id="n-1", created_at=now)
    assert payload.deduplication_key is not None
    assert payload.deduplication_key.custom_key == "shiva-exec-1"


def test_module_view_is_read_only_with_provenance():
    view = ModuleView(
        name="shiva",
        health="healthy",
        detail="offline-only execution port",
        provenance="synthetic_fixture",
    )
    assert view.provenance == "synthetic_fixture"
    assert view.health == "healthy"
    # Frozen: mutation is rejected.
    with pytest.raises(Exception):
        view.health = "blocked"  # type: ignore[misc]


def test_account_view_emits_null_never_invented_zeroes():
    view = AccountView(
        key="acct-alpha",
        currency="USD",
        balance=None,
        equity=None,
        floating_delta=None,
        realized_pnl=None,
        provenance="unavailable",
    )
    assert view.provenance == "unavailable"
    assert view.balance is None
    assert view.equity is None
    assert view.freshness == "unknown"
