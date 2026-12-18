"""Versioned read-model projections. Unknown values are null, never invented zeroes."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trishul.contracts.types import UtcTime

Provenance = Literal["accepted_contract", "synthetic_fixture", "unavailable"]
Health = Literal["healthy", "degraded", "blocked", "stale", "unavailable", "planned"]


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
    exposure_currency: str | None = None
    position_count: int | None = Field(default=None, ge=0)
    reservation_count: int | None = Field(default=None, ge=0)
    drawdowns: tuple[DrawdownView, ...] = ()
    guardian_mode: str | None = None
    risk_state: str | None = None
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
    evidence_digest: str | None = None
    provenance: Provenance


class ResearchJobView(ReadModel):
    key: str
    status: Literal["queued", "running", "completed", "failed", "unknown"]
    completed: int = Field(ge=0)
    total: int | None = Field(default=None, ge=0)
    morning_report_digest: str | None = None
    diagnostic: str | None = Field(default=None, max_length=160)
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
    provenance: Provenance


class CoverageView(ReadModel):
    dataset: str
    timeframe: str
    start: UtcTime | None = None
    end: UtcTime | None = None
    # Fraction of the declared interval covered by verified observations, not percent.
    completeness: Decimal | None = Field(default=None, ge=0, le=1)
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


class HistoryPoint(ReadModel):
    account_key: str
    at: UtcTime
    currency: str
    balance: Decimal | None = Field(default=None, allow_inf_nan=False)
    equity: Decimal | None = Field(default=None, allow_inf_nan=False)
    realized_pnl: Decimal | None = Field(default=None, allow_inf_nan=False)
    drawdown: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    provenance: Provenance


class ExecutionEventView(ReadModel):
    event_key: str
    at: UtcTime
    account_key: str
    state: str
    instrument: str | None = None
    strategy_revision: str | None = None
    side: str | None = None
    quantity: Decimal | None = None
    fill_price: Decimal | None = None
    protective: bool | None = None
    provenance: Provenance


class NotificationView(ReadModel):
    # Deliberately excludes recipients, addresses, provider payloads and free text.
    event_key: str
    at: UtcTime
    account_key: str | None = None
    category: str
    severity: Literal["P0", "P1", "P2", "P3", "P4"]
    state: str
    module: str
    attempt_count: int = Field(default=0, ge=0)
    next_retry_at: UtcTime | None = None
    provenance: Provenance


class DashboardSnapshot(ReadModel):
    # SnapshotSource can return a typed object assembled with model_copy; enforce
    # the response bounds again at DashboardService's validation boundary.
    model_config = ConfigDict(revalidate_instances="always")

    schema_version: Literal[1] = 1
    generated_at: UtcTime
    source_mode: Literal["synthetic_fixture", "synthetic_runtime"] = "synthetic_fixture"
    evidence_as_of: UtcTime | None = None
    read_freshness: Literal["fresh", "stale", "unknown"] = "unknown"
    # Cold-path response ceilings reject oversized sources rather than hiding rows.
    modules: tuple[ModuleView, ...] = Field(default=(), max_length=64)
    accounts: tuple[AccountView, ...] = Field(default=(), max_length=1000)
    portfolio_exposure_risk: Decimal | None = None
    rules: tuple[FirmRuleView, ...] = Field(default=(), max_length=500)
    strategies: tuple[StrategyView, ...] = Field(default=(), max_length=500)
    research_jobs: tuple[ResearchJobView, ...] = Field(default=(), max_length=100)
    execution: ExecutionView
    coverage: tuple[CoverageView, ...] = Field(default=(), max_length=500)
    performance: PerformanceView
    audit: tuple[AuditView, ...] = Field(default=(), max_length=1000)
    account_history: tuple[HistoryPoint, ...] = Field(default=(), max_length=480)
    executions: tuple[ExecutionEventView, ...] = Field(default=(), max_length=100)
    notifications: tuple[NotificationView, ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def unique_aliases(self) -> Self:
        keys = [account.key for account in self.accounts]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate account display aliases")
        if any(point.at > self.generated_at for point in self.account_history):
            raise ValueError("future account history evidence")
        previous: dict[str, HistoryPoint] = {}
        for point in self.account_history:
            last = previous.get(point.account_key)
            if last is not None and (point.at <= last.at or point.currency != last.currency):
                raise ValueError("account history must be ordered, unique and currency compatible")
            previous[point.account_key] = point
        return self
