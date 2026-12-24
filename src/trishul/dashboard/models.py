"""Versioned read-model projections. Unknown values are null, never invented zeroes."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trishul.contracts.types import UtcTime

Provenance = Literal["accepted_contract", "synthetic_fixture", "unavailable"]
Health = Literal["healthy", "degraded", "blocked", "stale", "unavailable", "planned"]

MAX_AUDIT_ENTRIES = 500
MAX_RESEARCH_JOBS = 200
MAX_NOTIFICATIONS = 500
MAX_COVERAGE_ENTRIES = 100
MAX_STRATEGIES = 200


class ReadModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ModuleView(ReadModel):
    name: str
    health: Health
    as_of: UtcTime | None = None
    detail: str
    provenance: Provenance


class DrawdownView(ReadModel):
    rule_key: str
    loss: Decimal
    allowance: Decimal
    breached: bool


class AccountView(ReadModel):
    key: str  # Operator-supplied display alias; never a broker/account identifier.
    currency: str | None = None
    balance: Decimal | None = None
    equity: Decimal | None = None
    floating_delta: Decimal | None = None
    realized_pnl: Decimal | None = None
    net_pnl: Decimal | None = None
    available_margin: Decimal | None = None
    exposure_risk: Decimal | None = None
    drawdowns: tuple[DrawdownView, ...] = ()
    guardian_mode: str | None = None
    risk_state: str | None = None
    trading_restricted: bool = False
    occupancy_available: bool | None = None
    freshness: Literal["fresh", "stale", "unknown"] = "unknown"
    as_of: UtcTime | None = None
    provenance: Provenance

    @model_validator(mode="after")
    def avoid_false_metrics(self) -> Self:
        if not self.key or (
            (self.balance is None or self.equity is None) and self.floating_delta is not None
        ):
            raise ValueError("account metrics require a display key and complete source values")
        return self


class FirmRuleView(ReadModel):
    label: str
    revision: str | None = None
    daily: str | None = None
    overall: str | None = None
    reset: str | None = None
    watcher_health: Health = "unavailable"
    source_health: Health = "unavailable"
    provenance: Provenance


class StrategyView(ReadModel):
    key: str
    revision: str
    research_status: str
    approval_status: Literal["awaiting_review", "rejected", "approved_research", "unknown"]
    screening_status: str | None = None
    validation_status: str | None = None
    evidence_digest: str | None = None
    provenance: Provenance


class ResearchJobView(ReadModel):
    key: str
    status: Literal["queued", "running", "completed", "failed", "unknown"]
    completed: int = Field(ge=0)
    total: int | None = Field(default=None, ge=0)
    morning_report_digest: str | None = None
    diagnostic: str | None = Field(default=None, max_length=160)
    checkpoint_status: str | None = None
    as_of: UtcTime | None = None
    provenance: Provenance

    @model_validator(mode="after")
    def bounded_progress(self) -> Self:
        if self.total is not None and self.completed > self.total:
            raise ValueError("job progress exceeds declared total")
        return self


class ExecutionView(ReadModel):
    status: Literal["planned", "unavailable", "offline_fixture"]
    submission_latency_ms: Decimal | None = None
    first_last_skew_ms: Decimal | None = None
    acknowledgement_state: str | None = None
    reconciliation_status: str | None = None
    position_count: int = Field(default=0, ge=0)
    order_count: int = Field(default=0, ge=0)
    provenance: Provenance


class CoverageView(ReadModel):
    dataset: str
    timeframe: str
    start: UtcTime | None = None
    end: UtcTime | None = None
    completeness: Decimal | None = None
    ingestion_status: str | None = None
    reconciliation_status: str | None = None
    missing_partitions: int = Field(default=0, ge=0)
    provenance: Provenance


class PerformanceView(ReadModel):
    cpu_percent: Decimal | None = None
    ram_bytes: int | None = Field(default=None, ge=0)
    disk_bytes: int | None = Field(default=None, ge=0)
    p95_ms: Decimal | None = None
    as_of: UtcTime | None = None
    provenance: Provenance


class AuditView(ReadModel):
    event_key: str
    at: UtcTime
    category: str
    outcome: str
    account_key: str | None = None
    correlation: str | None = None
    provenance: Provenance


class MarketView(ReadModel):
    """BRAHMA market feed read model. Unknown values are null, never zero."""

    instrument_id: str
    feed_status: Literal["running", "offline", "degraded", "unavailable", "not_integrated"]
    latest_observation: UtcTime | None = None
    feed_freshness: Literal["fresh", "stale", "unknown"] = "unknown"
    data_gaps: int = Field(default=0, ge=0)
    market_intelligence: Literal["available", "unavailable", "not_integrated"] = "unavailable"
    as_of: UtcTime | None = None
    provenance: Provenance


class NotificationView(ReadModel):
    """Durable notification read model. Read-only presentation only."""

    notification_id: str
    source_module: str
    event_category: str
    priority: Literal["P0", "P1", "P2", "P3", "P4"]
    account_key: str | None = None
    event_timestamp: UtcTime | None = None
    title: str
    message: str
    provenance: Provenance


class ModuleFragment(ReadModel):
    """Internal lightweight projection for one dashboard module.

    Sources return fragments; the service composes them into DashboardSnapshot.
    A fragment never contains unrelated fields owned by another module.
    """

    name: str
    health: Health
    as_of: UtcTime | None = None
    detail: str
    provenance: Provenance


class DashboardSnapshot(ReadModel):
    schema_version: Literal[1] = 1
    generated_at: UtcTime
    read_freshness: Literal["fresh", "stale", "unknown"] = "unknown"
    modules: tuple[ModuleView, ...] = ()
    accounts: tuple[AccountView, ...] = ()
    portfolio_exposure_risk: Decimal | None = None
    rules: tuple[FirmRuleView, ...] = ()
    strategies: tuple[StrategyView, ...] = ()
    research_jobs: tuple[ResearchJobView, ...] = ()
    execution: ExecutionView
    coverage: tuple[CoverageView, ...] = ()
    performance: PerformanceView
    audit: tuple[AuditView, ...] = ()
    notifications: tuple[NotificationView, ...] = ()

    @model_validator(mode="after")
    def unique_aliases(self) -> Self:
        keys = [account.key for account in self.accounts]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate account display aliases")
        return self
