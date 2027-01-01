"""Pure projections from accepted contracts; no ledger/store reads or writes."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from trishul.contracts.firm import DrawdownLimit, FirmRule
from trishul.contracts.guardian import GuardianState
from trishul.contracts.identity import AccountSnapshot
from trishul.contracts.policy_integration import Checkpoint, ExposureFeed
from trishul.contracts.ruleswatcher import SourceHealth
from trishul.contracts.types import utc_datetime

from .models import AccountView, DrawdownView, FirmRuleView, Health


def project_account(
    alias: str,
    snapshot: AccountSnapshot,
    *,
    at: datetime,
    guardian: GuardianState | None = None,
    exposure: ExposureFeed | None = None,
    checkpoint: Checkpoint | None = None,
    risk_state: str | None = None,
) -> AccountView:
    """Use an operator-supplied non-sensitive alias; never disclose native identity."""
    at = utc_datetime(at)
    if not alias or snapshot.session is None:
        raise ValueError("scoped account snapshot and alias required")
    if any(
        item is not None and item.session != snapshot.session for item in (guardian, exposure)
    ) or (checkpoint is not None and checkpoint.latest.session != snapshot.session):
        raise ValueError("cross-account or stale-session dashboard evidence")
    freshness = snapshot.freshness_at(at)
    known = freshness == "fresh"
    exposure_risk = (
        sum((member.risk for member in exposure.members), start=Decimal(0))
        if known
        and exposure is not None
        and exposure.complete
        and exposure.received_at <= at < exposure.expires_at
        else None
    )
    drawdowns = (
        tuple(
            DrawdownView(
                rule_key=policy.rule_key,
                loss=policy.loss,
                allowance=policy.allowance,
                breached=policy.breached_at is not None,
            )
            for policy in checkpoint.policies
        )
        if known and checkpoint is not None and checkpoint.known_at <= at
        else ()
    )
    guardian_mode = (
        guardian.mode if guardian is not None and guardian.at <= at < guardian.valid_until else None
    )
    return AccountView(
        key=alias,
        currency=snapshot.currency if known else None,
        balance=snapshot.balance if known else None,
        equity=snapshot.equity if known else None,
        floating_delta=(snapshot.equity - snapshot.balance)
        if known and snapshot.equity is not None and snapshot.balance is not None
        else None,
        available_margin=snapshot.available_margin if known else None,
        exposure_risk=exposure_risk,
        exposure_currency=exposure.currency if exposure_risk is not None and exposure else None,
        position_count=sum(member.kind == "position" for member in exposure.members)
        if exposure_risk is not None and exposure
        else None,
        reservation_count=sum(member.kind == "reservation" for member in exposure.members)
        if exposure_risk is not None and exposure
        else None,
        drawdowns=drawdowns,
        guardian_mode=guardian_mode,
        risk_state=risk_state if known else None,
        freshness=freshness,
        as_of=snapshot.observed_at,
        provenance="accepted_contract",
    )


def _limit(limit: DrawdownLimit | None) -> str | None:
    if limit is None:
        return None
    return f"{limit.basis} {limit.high_water}: {limit.threshold} {limit.unit} ({limit.equality})"


def project_firm_rule(
    label: str,
    rule: FirmRule,
    *,
    at: datetime,
    watcher: SourceHealth | None = None,
    watcher_source_digest: str | None = None,
) -> FirmRuleView:
    at = utc_datetime(at)
    if not label:
        raise ValueError("non-sensitive firm label required")
    if watcher is not None and watcher.source_digest != watcher_source_digest:
        raise ValueError("unverified RulesWatcher source binding")
    active = rule.effective_from <= at and (
        rule.effective_until is None or at < rule.effective_until
    )
    watcher_health: Health = "unavailable"
    if watcher is not None:
        watcher_health = (
            "blocked"
            if watcher.hold_recommended
            else "healthy"
            if watcher.fresh_until is not None and at < watcher.fresh_until
            else "stale"
        )
    source_health: Health = "healthy" if rule.source.verification == "verified" else "degraded"
    if not active:
        source_health = "stale"
    return FirmRuleView(
        label=label,
        revision=rule.revision,
        daily=_limit(rule.daily),
        overall=_limit(rule.overall),
        reset=f"{rule.reset.zone} {rule.reset.hour:02}:{rule.reset.minute:02}",
        watcher_health=watcher_health,
        source_health=source_health,
        provenance="accepted_contract",
    )
