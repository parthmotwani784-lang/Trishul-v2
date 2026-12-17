"""Explicitly synthetic, replaceable dashboard fixture. No application stores touched."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from .models import (
    AccountView,
    AuditView,
    CoverageView,
    DashboardSnapshot,
    DrawdownView,
    ExecutionView,
    FirmRuleView,
    ModuleView,
    PerformanceView,
    ResearchJobView,
    StrategyView,
)


class SyntheticSource:
    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="Control Plane",
                    health="healthy",
                    as_of=at,
                    detail="Local read-only synthetic fixture",
                    provenance="synthetic_fixture",
                ),
                ModuleView(
                    name="Risk Authority",
                    health="unavailable",
                    detail="Live adapter not connected",
                    provenance="unavailable",
                ),
                ModuleView(
                    name="Guardian",
                    health="unavailable",
                    detail="Live adapter not connected",
                    provenance="unavailable",
                ),
                ModuleView(
                    name="RulesWatcher",
                    health="unavailable",
                    detail="Background worker not connected",
                    provenance="unavailable",
                ),
                ModuleView(
                    name="Night Backtester",
                    health="unavailable",
                    detail="External job adapter pending",
                    provenance="unavailable",
                ),
                ModuleView(
                    name="SHIVA",
                    health="planned",
                    detail="Monitoring placeholder only",
                    provenance="unavailable",
                ),
            ),
            accounts=(
                AccountView(
                    key="synthetic-alpha",
                    currency="USD",
                    balance=Decimal("10000"),
                    equity=Decimal("9975.25"),
                    floating_delta=Decimal("-24.75"),
                    realized_pnl=Decimal("35"),
                    net_pnl=Decimal("10.25"),
                    available_margin=Decimal("8890"),
                    exposure_risk=Decimal("120"),
                    drawdowns=(
                        DrawdownView(
                            rule_key="synthetic-daily",
                            loss=Decimal("24.75"),
                            allowance=Decimal("500"),
                            breached=False,
                        ),
                    ),
                    guardian_mode="healthy",
                    risk_state="synthetic_only",
                    freshness="fresh",
                    as_of=at,
                    provenance="synthetic_fixture",
                ),
                AccountView(
                    key="synthetic-beta",
                    currency="USD",
                    balance=Decimal("8000"),
                    equity=Decimal("7900"),
                    floating_delta=Decimal("-100"),
                    realized_pnl=Decimal("-20"),
                    net_pnl=Decimal("-120"),
                    available_margin=Decimal("7500"),
                    exposure_risk=Decimal("80"),
                    drawdowns=(
                        DrawdownView(
                            rule_key="synthetic-overall",
                            loss=Decimal("100"),
                            allowance=Decimal("800"),
                            breached=False,
                        ),
                    ),
                    guardian_mode="hold",
                    risk_state="synthetic_hold",
                    freshness="fresh",
                    as_of=at,
                    provenance="synthetic_fixture",
                ),
            ),
            portfolio_exposure_risk=Decimal("200"),
            rules=(
                FirmRuleView(
                    label="Synthetic firm",
                    revision="fixture-r1",
                    daily="equity static: 500 amount",
                    overall="equity static: 800 amount",
                    reset="UTC 00:00",
                    watcher_health="unavailable",
                    source_health="degraded",
                    provenance="synthetic_fixture",
                ),
            ),
            strategies=(
                StrategyView(
                    key="synthetic-strategy",
                    revision="fixture-r1",
                    research_status="validating",
                    approval_status="awaiting_review",
                    provenance="synthetic_fixture",
                ),
            ),
            research_jobs=(
                ResearchJobView(
                    key="synthetic-night-job",
                    status="running",
                    completed=3,
                    total=10,
                    as_of=at,
                    provenance="synthetic_fixture",
                ),
                ResearchJobView(
                    key="synthetic-morning-report",
                    status="completed",
                    completed=10,
                    total=10,
                    morning_report_digest="f" * 64,
                    as_of=at - timedelta(hours=1),
                    provenance="synthetic_fixture",
                ),
            ),
            execution=ExecutionView(status="planned", provenance="unavailable"),
            coverage=(
                CoverageView(
                    dataset="synthetic-XAUUSD",
                    timeframe="M1",
                    start=at - timedelta(hours=1),
                    end=at,
                    completeness=Decimal("1"),
                    provenance="synthetic_fixture",
                ),
            ),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
            audit=(
                AuditView(
                    event_key="synthetic-event-1",
                    at=at,
                    category="research_review",
                    outcome="awaiting_review",
                    account_key="synthetic-alpha",
                    provenance="synthetic_fixture",
                ),
            ),
        )
