"""Risk Authority read source. Authoritative for risk calculations and eligibility."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from trishul.contracts.firm import FirmRule
from trishul.contracts.policy_integration import Checkpoint, ExposureFeed

from ..models import (
    AccountView,
    DashboardSnapshot,
    DrawdownView,
    ExecutionView,
    FirmRuleView,
    Health,
    ModuleView,
    PerformanceView,
)

MAX_CHECKPOINTS = 50
MAX_EXPOSURE_FEEDS = 50
MAX_RULES = 100


class RiskSource:
    """Risk Authority read source.

    Authoritative for drawdown calculations, remaining allowance, exposure,
    risk limits, prop firm rule status, account eligibility and rejection
    summaries. Never recomputes financial state from incomplete observations.
    """

    def __init__(
        self,
        *,
        checkpoints: tuple[Checkpoint, ...] = (),
        exposure_feeds: tuple[ExposureFeed, ...] = (),
        firm_rules: tuple[FirmRule, ...] = (),
    ) -> None:
        self._checkpoints = checkpoints[:MAX_CHECKPOINTS]
        self._exposure_feeds = exposure_feeds[:MAX_EXPOSURE_FEEDS]
        self._firm_rules = firm_rules[:MAX_RULES]

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._checkpoints and not self._firm_rules:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="Risk Authority",
                        health="unavailable",
                        as_of=None,
                        detail="No risk evidence connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Build firm rule views (limits owned by Risk Authority)
        rule_views: list[FirmRuleView] = []
        for rule in self._firm_rules:
            daily = None
            overall = None
            if rule.daily is not None:
                daily = (
                    f"{rule.daily.basis} {rule.daily.high_water}: "
                    f"{rule.daily.threshold} {rule.daily.unit}"
                )
            if rule.overall is not None:
                overall = (
                    f"{rule.overall.basis} {rule.overall.high_water}: "
                    f"{rule.overall.threshold} {rule.overall.unit}"
                )
            reset = f"{rule.reset.zone} {rule.reset.hour:02d}:{rule.reset.minute:02d}"
            rule_views.append(
                FirmRuleView(
                    label=f"{rule.scope.firm_id}:{rule.scope.program_id}",
                    revision=rule.revision,
                    daily=daily,
                    overall=overall,
                    reset=reset,
                    watcher_health="unavailable",
                    source_health="unavailable",
                    provenance="accepted_contract",
                )
            )

        # Build drawdown views and account risk state from checkpoints
        drawdowns_by_account: dict[str, list[DrawdownView]] = {}
        checkpoint_as_of: datetime | None = None
        any_breached = False
        for cp in self._checkpoints:
            account_key = cp.latest.session.account.account_id
            checkpoint_as_of = cp.known_at
            for policy in cp.policies:
                if policy.equality_breaches:
                    any_breached = True
                drawdowns_by_account.setdefault(account_key, []).append(
                    DrawdownView(
                        rule_key=policy.rule_key,
                        loss=policy.loss,
                        allowance=policy.allowance,
                        breached=policy.equality_breaches,
                    )
                )

        # Build account views with risk-only fields (owned by Risk Authority).
        # Balance/equity/currency are intentionally absent — owned by MAM.
        accounts: list[AccountView] = []
        for account_key, drawdowns in drawdowns_by_account.items():
            total_loss = sum((d.loss for d in drawdowns), Decimal("0"))
            total_allowance = sum((d.allowance for d in drawdowns), Decimal("0"))
            remaining = total_allowance - total_loss
            account_breached = any(d.breached for d in drawdowns)
            accounts.append(
                AccountView(
                    key=account_key,
                    balance=None,
                    equity=None,
                    currency=None,
                    floating_delta=None,
                    realized_pnl=None,
                    net_pnl=None,
                    available_margin=None,
                    exposure_risk=None,
                    drawdowns=tuple(drawdowns),
                    guardian_mode=None,
                    risk_state=(
                        "breached" if account_breached else ("degraded" if remaining <= 0 else "clear")
                    ),
                    trading_restricted=account_breached,
                    occupancy_available=None,
                    freshness="unknown",
                    as_of=checkpoint_as_of,
                    provenance="accepted_contract",
                )
            )

        # Exposure totals from exposure feeds (information only; not financial totals)
        exposure_member_count = sum(len(feed.members) for feed in self._exposure_feeds)

        health: Health = "degraded" if any_breached else "healthy"

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="Risk Authority",
                    health=health,
                    as_of=checkpoint_as_of,
                    detail=(
                        f"{len(rule_views)} rule(s), {len(accounts)} account(s) "
                        f"with risk state, {exposure_member_count} exposure member(s)"
                    ),
                    provenance="accepted_contract",
                ),
            ),
            accounts=tuple(accounts),
            rules=tuple(rule_views),
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
