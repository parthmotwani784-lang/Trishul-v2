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
    HistoryPoint,
    ModuleView,
    NotificationView,
    PerformanceView,
    ResearchJobView,
    StrategyView,
)


class SyntheticSource:
    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        return DashboardSnapshot(
            generated_at=at,
            evidence_as_of=at,
            read_freshness="fresh",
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
                    detail="Standalone fixture; process heartbeat unavailable",
                    provenance="unavailable",
                ),
                ModuleView(
                    name="Guardian",
                    health="unavailable",
                    detail="Account fixture state is separate from process heartbeat evidence",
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
                    detail="Illustrative fixture jobs; no running worker evidence",
                    provenance="unavailable",
                ),
                ModuleView(
                    name="SHIVA",
                    health="unavailable",
                    detail="Offline execution implementation accepted; standalone fixture has no receipts",
                    provenance="unavailable",
                ),
                ModuleView(
                    name="BRAHMA",
                    health="unavailable",
                    detail="A24 market-data coordination and rule context; no feed evidence in this fixture",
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
                    exposure_currency="USD",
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
                    exposure_currency="USD",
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
            account_history=tuple(
                HistoryPoint(
                    account_key=alias,
                    at=at - timedelta(hours=23 - index),
                    currency="USD",
                    balance=balance,
                    equity=balance + (delta * Decimal(index) / Decimal(23)),
                    drawdown=-delta * Decimal(index) / Decimal(23),
                    provenance="synthetic_fixture",
                )
                for alias, balance, delta in (
                    ("synthetic-alpha", Decimal("10000"), Decimal("-24.75")),
                    ("synthetic-beta", Decimal("8000"), Decimal("-100")),
                )
                for index in range(24)
            ),
            notifications=(
                NotificationView(
                    event_key="synthetic-notification-1",
                    at=at - timedelta(minutes=2),
                    account_key="synthetic-beta",
                    category="account_hold",
                    severity="P1",
                    state="delivered",
                    module="Guardian",
                    attempt_count=1,
                    provenance="synthetic_fixture",
                ),
            ),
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
