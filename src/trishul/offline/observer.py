"""Cold-path projections of verified fixture receipts for delivery and Dashboard."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection, connect
from sqlite3 import Error as SQLiteError
from threading import Lock

from ..a24.lifecycle import Authorization, Receipt, history
from ..contracts.identity import AccountIdentity, SessionIdentity
from ..contracts.rule_evidence import record_digest
from ..dashboard.models import (
    AccountView,
    AuditView,
    DashboardSnapshot,
    ExecutionEventView,
    ExecutionView,
    ModuleView,
    NotificationView,
    PerformanceView,
    ResearchJobView,
)
from ..notification_system.contracts.notification import NotificationEvent
from ..notification_system.contracts.routing import RecipientConfig
from ..notification_system.contracts.types import (
    DeliveryProvider,
    NotificationCategory,
    NotificationPriority,
)
from ..notification_system.services.manager import NotificationManager
from ..notification_system.services.sqlite_persistence import SQLiteNotificationPersistence
from ..ports.clock import Clock
from ..risk_authority.guardian import GuardianLedger


@dataclass(frozen=True, slots=True)
class Evidence:
    at: datetime
    audit: tuple[AuditView, ...]
    accounts: tuple[AccountView, ...]
    executions: tuple[ExecutionEventView, ...] = ()


class FixtureObserver:
    """Read committed evidence on the cold path; the HTTP handler reads only a snapshot."""

    def __init__(
        self,
        ledger: GuardianLedger,
        accounts: dict[str, AccountIdentity],
        clock: Clock,
        *,
        notifications: Path | None,
        operational_clock: Clock | None = None,
    ) -> None:
        self._ledger = ledger
        self._accounts = dict(accounts)
        self._clock = clock
        self._snapshot: DashboardSnapshot | None = None
        self._operational = operational_clock or clock
        self._last_fixture_at = clock.now_utc()
        self._last_activity = self._operational.monotonic_ns()
        self._last_operational_refresh = self._operational.now_utc()
        self._connection: Connection | None = None
        self._gate = Lock()
        self._cached: tuple[int, Evidence] | None = None
        self._projection: Evidence | None = None
        self._offset = 0
        self._intake_failed = False
        self._store = (
            SQLiteNotificationPersistence(notifications, clock=self._operational)
            if notifications is not None
            else None
        )
        self._manager = (
            NotificationManager(self._operational, persistence=self._store)
            if self._store is not None
            else None
        )

    async def start(self) -> None:
        if self._manager is not None:
            await self._manager.set_recipient(
                RecipientConfig(
                    schema_version=1,
                    recipient_id="local-review",
                    provider=DeliveryProvider.IN_MEMORY,
                    address="fixture",
                )
            )
            await self._manager.start()

    async def drain_notifications(self) -> int:
        if self._manager is None:
            return 0
        return await self._manager.drain_once()

    async def stop(self) -> None:
        try:
            if self._manager is not None:
                await self._manager.stop()
        finally:
            await asyncio.to_thread(self._close_reader)

    def _close_reader(self) -> None:
        with self._gate:
            if self._connection is not None:
                self._connection.close()
                self._connection = None
            self._cached = None

    def _read_if_changed(self) -> Evidence:
        with self._gate:
            if self._connection is None:
                self._connection = connect(
                    f"{self._ledger._uri}?mode=ro", uri=True, timeout=0.2, check_same_thread=False
                )
            db = self._connection
            generation = int(db.execute("PRAGMA data_version").fetchone()[0])
            if self._cached is not None and generation == self._cached[0]:
                return self._cached[1]
            self._cached = None
            evidence = self._read()
            if generation == db.execute("PRAGMA data_version").fetchone()[0]:
                self._cached = generation, evidence
            return evidence

    async def notification_health(self) -> str:
        if self._store is None:
            return "disabled"
        if self._intake_failed or (self._manager is not None and self._manager.delivery_failed):
            return "failed"
        try:
            result = await self._store.delivery_health("fixture-observer")
            if (
                result == "healthy"
                and self._projection
                and self._offset < len(self._projection.audit)
            ):
                return "pending"
            return result
        except OSError, ValueError, SQLiteError:
            return "failed"

    async def _publish_page(self, evidence: Evidence) -> None:
        if self._manager is None or self._store is None:
            return
        if self._projection is not evidence:
            if self._projection is None or self._projection.audit != evidence.audit:
                self._offset = 0
            self._projection = evidence
        self._intake_failed = False
        try:
            for audit in evidence.audit[self._offset : self._offset + 100]:
                key = "execution-" + audit.event_key
                saved = await self._store.read_outbox_by_notification_id(key)
                if saved is None:
                    result = await self._manager.notify(
                        NotificationEvent(
                            schema_version=1,
                            kind="notification_event",
                            source_module="a24",
                            source_event_id=key,
                            event_category=NotificationCategory.EXECUTION_RECONCILED,
                            priority=NotificationPriority.P2,
                            account_id=audit.account_key,
                            title="Reconciled synthetic execution",
                            message=audit.outcome,
                            deduplication_key=key,
                        ),
                        producer_id="fixture-observer",
                    )
                    if result not in {"accepted", "duplicate"}:
                        self._intake_failed = True
                        break
                self._offset += 1
        except OSError, ValueError, SQLiteError:
            self._intake_failed = True

    async def finish_notifications(self) -> None:
        """Flush the bounded verified backlog, leaving uncertain or due-later work durable."""
        for _ in range(165):
            if self._projection is None or self._intake_failed:
                break
            if self._offset == len(self._projection.audit):
                break
            await self.drain_notifications()
            await self._publish_page(self._projection)
        for _ in range(330):
            if not await self.drain_notifications():
                break

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        current = self._snapshot
        if current is None:
            return DashboardSnapshot(
                generated_at=at,
                source_mode="synthetic_runtime",
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(provenance="unavailable"),
            )
        return current

    def _read(self) -> Evidence:
        at = self._clock.now_utc()
        events = history(self._ledger, self._accounts)
        sessions: dict[str, SessionIdentity] = {}
        audits = []
        executions = []
        for item in events:
            phase: str
            if isinstance(item, Authorization):
                continue
            if isinstance(item, Receipt):
                auth = item.authorization
                report = item.evidence.report
                alias, session = auth.alias, report.session
                evidence, observed = item.evidence.evidence_digest, report.received_at
                phase = report.status
                intent = auth.intent
                quantity, price, protective = report.fill_quantity, report.fill_price, False
            else:
                alias, session = item.alias, item.resolution.receipt.session
                evidence, observed = record_digest(item.resolution), item.resolution.receipt.at
                phase = item.kind
                intent = item.intent
                quantity, price, protective = None, None, True
            identity = sha256(f"{alias}|{evidence}".encode()).hexdigest()
            executions.append(
                ExecutionEventView(
                    event_key=identity,
                    at=observed,
                    account_key=alias,
                    state=phase,
                    instrument=intent.instrument_id,
                    strategy_revision=intent.strategy.revision,
                    side=intent.side,
                    quantity=quantity,
                    fill_price=price,
                    protective=protective,
                    provenance="synthetic_fixture",
                )
            )
            audits.append(
                AuditView(
                    event_key=identity,
                    at=observed,
                    category="execution",
                    outcome=phase,
                    account_key=alias,
                    provenance="synthetic_fixture",
                )
            )
            sessions[alias] = session
        accounts = []
        for alias, session in sessions.items():
            state = self._ledger.guardian_state(session)
            exposure = self._ledger.balances(session.account)
            fresh = state is not None and state.at <= at < state.valid_until
            accounts.append(
                AccountView(
                    key=alias,
                    as_of=state.at if state is not None else None,
                    guardian_mode=state.mode if state is not None else None,
                    exposure_risk=exposure[0].total if exposure is not None and fresh else None,
                    freshness="fresh" if fresh else "unknown",
                    provenance="synthetic_fixture",
                )
            )
        return Evidence(at, tuple(audits), tuple(accounts), tuple(executions[-100:]))

    async def _notification_views(self, evidence: Evidence) -> tuple[NotificationView, ...]:
        """Only known observer-owned events; no recipients, credentials or free text."""
        if self._store is None:
            return ()
        views = []
        for audit in evidence.audit[-100:]:
            saved = await self._store.read_outbox_by_notification_id("execution-" + audit.event_key)
            if saved is None:
                continue
            payload = saved.envelope.payload
            if (
                saved.envelope.producer_id != "fixture-observer"
                or payload.account_id != audit.account_key
                or payload.account_id not in self._accounts
                or payload.source_event_id != "execution-" + audit.event_key
                or payload.source_module != "a24"
            ):
                continue
            views.append(
                NotificationView(
                    event_key=audit.event_key,
                    at=payload.event_timestamp,
                    account_key=audit.account_key,
                    category=payload.event_category.value,
                    severity=payload.priority.value,
                    state=saved.status,
                    module="a24",
                    attempt_count=len(saved.attempts),
                    next_retry_at=saved.next_retry_at,
                    provenance="synthetic_fixture",
                )
            )
        return tuple(views)

    async def refresh(self, research: ResearchJobView | None = None) -> DashboardSnapshot:
        at = self._operational.now_utc()
        tick = self._operational.monotonic_ns()
        fixture_at = self._clock.now_utc()
        if fixture_at != self._last_fixture_at:
            self._last_fixture_at = fixture_at
            self._last_activity = tick
            self._last_operational_refresh = at
        try:
            evidence = await asyncio.to_thread(self._read_if_changed)
        except OSError, ValueError, SQLiteError:
            evidence = Evidence(fixture_at, (), ())
            healthy = False
        else:
            healthy = True
            await self._publish_page(evidence)
        state = await self.notification_health()
        notification_projection_failed = False
        try:
            notifications = await self._notification_views(evidence)
        except OSError, ValueError, SQLiteError:
            notifications = ()
            notification_projection_failed = True
        idle = (
            tick - self._last_activity >= 30_000_000_000
            or at - self._last_operational_refresh >= timedelta(seconds=30)
        )
        latest = evidence.audit[-1] if evidence.audit else None
        self._snapshot = DashboardSnapshot(
            generated_at=at,
            source_mode="synthetic_runtime",
            evidence_as_of=evidence.at if healthy else None,
            read_freshness=("unknown" if not healthy else "stale" if idle else "fresh"),
            modules=(
                ModuleView(
                    name="A24 reconciliation",
                    provenance="synthetic_fixture",
                    health=("blocked" if not healthy else "stale" if idle else "healthy"),
                    as_of=at,
                    detail="Verified fixture history"
                    if healthy
                    else "Fixture evidence unavailable",
                ),
                ModuleView(
                    name="Notifications",
                    provenance="synthetic_fixture",
                    as_of=at,
                    health=(
                        "degraded"
                        if notification_projection_failed
                        else "unavailable"
                        if state == "disabled"
                        else "healthy"
                        if state == "healthy"
                        else "degraded"
                    ),
                    detail="Dashboard notification evidence projection unavailable"
                    if notification_projection_failed
                    else {
                        "disabled": "Delivery disabled",
                        "healthy": "Delivery reconciled",
                        "pending": "Delivery work pending",
                        "failed": "Delivery needs review",
                    }[state],
                ),
            ),
            accounts=tuple(
                account.model_copy(update={"freshness": "stale", "exposure_risk": None})
                if idle
                else account
                for account in evidence.accounts
            ),
            audit=evidence.audit[-100:],
            executions=evidence.executions,
            notifications=notifications,
            execution=ExecutionView(
                status="offline_fixture" if healthy else "unavailable",
                acknowledgement_state=latest.outcome if latest else None,
                provenance="synthetic_fixture",
            ),
            research_jobs=(research,) if research is not None else (),
            performance=PerformanceView(provenance="unavailable"),
        )
        return self._snapshot
