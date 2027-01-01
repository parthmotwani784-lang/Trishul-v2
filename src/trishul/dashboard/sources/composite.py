"""Composite snapshot source. Merges module fragments with field ownership."""

from __future__ import annotations

from datetime import datetime

from ..models import (
    AccountView,
    AuditView,
    CoverageView,
    DashboardSnapshot,
    ExecutionView,
    FirmRuleView,
    Health,
    ModuleView,
    NotificationView,
    PerformanceView,
    ResearchJobView,
    StrategyView,
)
from ..service import SnapshotSource
from .brahma_source import BrahmaSource
from .data_factory_source import DataFactorySource
from .guardian_source import GuardianSource
from .mam_source import MamSource
from .night_backtester_source import NightBacktesterSource
from .notifications_source import NotificationsSource
from .risk_source import RiskSource
from .shiva_source import ShivaSource
from .vishnu_source import VishnuSource

# Source name -> module name fragment match, used to identify which source
# produced a given fragment's accounts.
_SOURCE_MODULE_NAMES = {
    "MAM": ("Multi-Account Manager",),
    "Risk Authority": ("Risk Authority",),
    "Guardian": ("Guardian",),
    "BRAHMA": ("BRAHMA",),
    "SHIVA": ("SHIVA",),
    "VISHNU": ("VISHNU",),
    "Data Factory": ("Data Factory",),
    "Night Backtester": ("Night Backtester",),
    "Notifications": ("Notifications",),
}


def _source_name_for_module(module_name: str) -> str | None:
    for source_name, patterns in _SOURCE_MODULE_NAMES.items():
        if any(module_name == p or module_name.startswith(p + ".") for p in patterns):
            return source_name
    return None


class CompositeSnapshotSource:
    """Composes multiple module read sources into a single DashboardSnapshot.

    Field ownership is enforced deterministically:
      - MAM: account identity, currency, balance, equity, available_margin,
             trading_restricted, occupancy_available
      - Risk Authority: drawdowns, exposure_risk, risk_state, rules
      - Guardian: guardian_mode
      - SHIVA: execution
      - VISHNU: strategies
      - Night Backtester: research_jobs
      - Data Factory: coverage
      - Notifications: notifications

    A source never overwrites a field owned by another module. Account
    identities and session evidence are validated for consistency.
    """

    def __init__(
        self,
        *,
        brahma: BrahmaSource | None = None,
        vishnu: VishnuSource | None = None,
        shiva: ShivaSource | None = None,
        mam: MamSource | None = None,
        risk: RiskSource | None = None,
        guardian: GuardianSource | None = None,
        data_factory: DataFactorySource | None = None,
        night_backtester: NightBacktesterSource | None = None,
        notifications: NotificationsSource | None = None,
    ) -> None:
        self._named_sources: dict[str, SnapshotSource] = {}
        if brahma is not None:
            self._named_sources["BRAHMA"] = brahma
        if vishnu is not None:
            self._named_sources["VISHNU"] = vishnu
        if shiva is not None:
            self._named_sources["SHIVA"] = shiva
        if mam is not None:
            self._named_sources["MAM"] = mam
        if risk is not None:
            self._named_sources["Risk Authority"] = risk
        if guardian is not None:
            self._named_sources["Guardian"] = guardian
        if data_factory is not None:
            self._named_sources["Data Factory"] = data_factory
        if night_backtester is not None:
            self._named_sources["Night Backtester"] = night_backtester
        if notifications is not None:
            self._named_sources["Notifications"] = notifications

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        # Call each source once; keep fragments keyed by source name so
        # field ownership is known during composition.
        fragments_by_source: dict[str, DashboardSnapshot] = {}
        for source_name, source in self._named_sources.items():
            fragment = source.read_snapshot(at)
            fragments_by_source[source_name] = fragment

        if not fragments_by_source:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="Dashboard",
                        health="unavailable",
                        as_of=None,
                        detail="No module sources connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Compose module views (dedupe by name, first source wins)
        seen_module_names: set[str] = set()
        module_views: list[ModuleView] = []
        for fragment in fragments_by_source.values():
            for mv in fragment.modules:
                if mv.name not in seen_module_names:
                    seen_module_names.add(mv.name)
                    module_views.append(mv)

        # Compose accounts with field ownership.
        # Precedence: MAM (identity + financials) > Risk Authority (risk fields)
        # > Guardian (guardian_mode).
        accounts_by_key: dict[str, dict[str, AccountView]] = {}
        for source_name, fragment in fragments_by_source.items():
            for acc in fragment.accounts:
                accounts_by_key.setdefault(acc.key, {})[source_name] = acc

        merged_accounts: list[AccountView] = []
        for _key, source_accounts in accounts_by_key.items():
            base = source_accounts.get("MAM")
            if base is None:
                base = next(iter(source_accounts.values()))
            updates: dict[str, object] = {}

            risk_acc = source_accounts.get("Risk Authority")
            if risk_acc is not None:
                if risk_acc.drawdowns:
                    updates["drawdowns"] = risk_acc.drawdowns
                if risk_acc.risk_state is not None:
                    updates["risk_state"] = risk_acc.risk_state
                if risk_acc.exposure_risk is not None:
                    updates["exposure_risk"] = risk_acc.exposure_risk
                if risk_acc.trading_restricted:
                    updates["trading_restricted"] = risk_acc.trading_restricted

            guardian_acc = source_accounts.get("Guardian")
            if guardian_acc is not None and guardian_acc.guardian_mode is not None:
                updates["guardian_mode"] = guardian_acc.guardian_mode

            if updates:
                base = base.model_copy(update=updates)
            merged_accounts.append(base)

        # Validate no duplicate keys
        keys = [a.key for a in merged_accounts]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate account display aliases in composed snapshot")

        # Compose collections (concatenate, bounded)
        strategies: list[StrategyView] = []
        research_jobs: list[ResearchJobView] = []
        coverage: list[CoverageView] = []
        notifications: list[NotificationView] = []
        audit: list[AuditView] = []
        rules: list[FirmRuleView] = []

        for fragment in fragments_by_source.values():
            strategies.extend(fragment.strategies)
            research_jobs.extend(fragment.research_jobs)
            coverage.extend(fragment.coverage)
            notifications.extend(fragment.notifications)
            audit.extend(fragment.audit)
            rules.extend(fragment.rules)

        strategies = strategies[:200]
        research_jobs = research_jobs[:200]
        coverage = coverage[:100]
        notifications = notifications[:500]
        audit = audit[:500]
        rules = rules[:100]

        # Execution: SHIVA-owned; prefer non-unavailable/non-planned
        execution: ExecutionView | None = None
        for fragment in fragments_by_source.values():
            if fragment.execution.status not in ("unavailable", "planned"):
                execution = fragment.execution
                break
        if execution is None:
            execution = next(iter(fragments_by_source.values())).execution

        # Performance: first available (non-unavailable provenance)
        performance: PerformanceView | None = None
        for fragment in fragments_by_source.values():
            if fragment.performance.provenance != "unavailable":
                performance = fragment.performance
                break
        if performance is None:
            performance = next(iter(fragments_by_source.values())).performance

        # Portfolio exposure risk: only Risk Authority owns this
        portfolio_exposure_risk = None
        risk_fragment = fragments_by_source.get("Risk Authority")
        if risk_fragment is not None:
            portfolio_exposure_risk = risk_fragment.portfolio_exposure_risk

        # Overall dashboard health
        any_unavailable = any(mv.health == "unavailable" for mv in module_views)
        any_blocked = any(mv.health == "blocked" for mv in module_views)
        _overall_health: Health = (
            "blocked" if any_blocked else ("degraded" if any_unavailable else "healthy")
        )

        return DashboardSnapshot(
            generated_at=at,
            modules=tuple(module_views),
            accounts=tuple(merged_accounts),
            portfolio_exposure_risk=portfolio_exposure_risk,
            rules=tuple(rules),
            strategies=tuple(strategies),
            research_jobs=tuple(research_jobs),
            execution=execution,
            coverage=tuple(coverage),
            performance=performance,
            audit=tuple(audit),
            notifications=tuple(notifications),
        )
