"""Durable notifications read source. Read-only presentation of the notification store."""

from __future__ import annotations

from datetime import datetime

from trishul.notification_system.contracts.notification import (
    NotificationEnvelope,
    NotificationOutbox,
)

from ..models import (
    DashboardSnapshot,
    ExecutionView,
    Health,
    ModuleView,
    NotificationView,
    PerformanceView,
)

MAX_NOTIFICATIONS = 500


class NotificationsSource:
    """Durable notifications read source.

    Presents recent notifications, severity, module identity, account scope,
    event timestamps and bounded history. Duplicate-safe. Reads only — never
    acknowledges, consumes, deletes or changes authoritative notification
    delivery state.
    """

    def __init__(
        self,
        *,
        envelopes: tuple[NotificationEnvelope, ...] = (),
        outbox: tuple[NotificationOutbox, ...] = (),
    ) -> None:
        self._envelopes = envelopes[:MAX_NOTIFICATIONS]
        self._outbox = outbox[:MAX_NOTIFICATIONS]

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._envelopes and not self._outbox:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="Notifications",
                        health="unavailable",
                        as_of=None,
                        detail="No durable notification store connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Build notification views from envelopes (authoritative event data)
        notifications: list[NotificationView] = []
        seen_ids: set[str] = set()
        for envelope in self._envelopes:
            payload = envelope.payload
            if payload.notification_id in seen_ids:
                continue  # duplicate-safe presentation
            seen_ids.add(payload.notification_id)
            notifications.append(
                NotificationView(
                    notification_id=payload.notification_id,
                    source_module=payload.source_module,
                    event_category=str(payload.event_category),
                    priority=payload.priority,  # type: ignore[arg-type]
                    account_key=payload.account_id,
                    event_timestamp=payload.event_timestamp,
                    title=payload.title,
                    message=payload.message,
                    provenance="accepted_contract",
                )
            )

        # Stable ordering by event timestamp (newest first)
        notifications.sort(key=lambda n: n.event_timestamp or at, reverse=True)

        # Outbox delivery status enriches but does not mutate
        delivery_by_id: dict[str, str] = {}
        for entry in self._outbox:
            delivery_by_id[entry.notification_id] = entry.status

        latest_event: datetime | None = None
        for n in notifications:
            if n.event_timestamp is not None and (latest_event is None or n.event_timestamp > latest_event):
                latest_event = n.event_timestamp

        health: Health = "healthy" if self._envelopes else "unavailable"

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="Notifications",
                    health=health,
                    as_of=latest_event,
                    detail=f"{len(notifications)} notification(s) (duplicate-safe)",
                    provenance="accepted_contract",
                ),
            ),
            notifications=tuple(notifications),
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
