"""Cold-path projections of verified fixture receipts for delivery and Dashboard."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from sqlite3 import Error as SQLiteError

from ..a24.lifecycle import Authorization, Receipt, history
from ..contracts.identity import AccountIdentity, SessionIdentity
from ..contracts.rule_evidence import record_digest
from ..dashboard.models import (
    AccountView,
    AuditView,
    DashboardSnapshot,
    ExecutionView,
    ModuleView,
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


class FixtureObserver:
    """Read committed evidence on the cold path; the HTTP handler reads only a snapshot."""

    def __init__(
        self,
        ledger: GuardianLedger,
        accounts: dict[str, AccountIdentity],
        clock: Clock,
        *,
        notifications: Path | None,
    ) -> None:
        self._ledger = ledger
        self._accounts = dict(accounts)
        self._clock = clock
        self._snapshot: DashboardSnapshot | None = None
        self._seen: set[str] = set()
        self._store = (
            SQLiteNotificationPersistence(notifications, clock=clock)
            if notifications is not None
            else None
        )
        self._manager = (
            NotificationManager(clock, persistence=self._store) if self._store is not None else None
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
        if self._manager is not None:
            await self._manager.stop()

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        current = self._snapshot
        if current is None:
            return DashboardSnapshot(
                generated_at=at,
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(provenance="unavailable"),
            )
        return current

    def _read(self) -> Evidence:
        at = self._clock.now_utc()
        events = history(self._ledger, self._accounts)
        sessions: dict[str, SessionIdentity] = {}
        audits = []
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
            else:
                alias, session = item.alias, item.resolution.receipt.session
                evidence, observed = record_digest(item.resolution), item.resolution.receipt.at
                phase = item.kind
            identity = sha256(f"{alias}|{evidence}".encode()).hexdigest()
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
        return Evidence(at, tuple(audits), tuple(accounts))

    async def refresh(self, research: ResearchJobView | None = None) -> DashboardSnapshot:
        at = self._clock.now_utc()
        try:
            evidence = await asyncio.to_thread(self._read)
        except OSError, ValueError, SQLiteError:
            evidence = Evidence(at, (), ())
            healthy = False
        else:
            healthy = True
        notices = 0
        notification_error = False
        if self._manager is not None and self._store is not None:
            try:
                for audit in evidence.audit:
                    key = "execution-" + audit.event_key
                    if key not in self._seen:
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
                                notification_error = True
                                break
                        self._seen.add(key)
                    notices += 1
            except OSError, ValueError, SQLiteError:
                notification_error = True
        latest = evidence.audit[-1] if evidence.audit else None
        self._snapshot = DashboardSnapshot(
            generated_at=at,
            read_freshness="fresh" if healthy else "unknown",
            modules=(
                ModuleView(
                    name="A24 reconciliation",
                    provenance="synthetic_fixture",
                    health="healthy" if healthy else "blocked",
                    as_of=at,
                    detail="Verified fixture history"
                    if healthy
                    else "Fixture evidence unavailable",
                ),
                ModuleView(
                    name="Notifications",
                    provenance="synthetic_fixture",
                    as_of=at,
                    health="unavailable"
                    if self._manager is None
                    else "degraded"
                    if notification_error
                    else "healthy",
                    detail=f"{notices} execution events admitted to the durable outbox",
                ),
            ),
            accounts=evidence.accounts,
            audit=evidence.audit[-100:],
            execution=ExecutionView(
                status="offline_fixture" if healthy else "unavailable",
                acknowledgement_state=latest.outcome if latest else None,
                provenance="synthetic_fixture",
            ),
            research_jobs=(research,) if research is not None else (),
            performance=PerformanceView(provenance="unavailable"),
        )
        return self._snapshot
