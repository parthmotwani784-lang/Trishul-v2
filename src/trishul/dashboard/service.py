"""Replaceable, bounded read-only source and scoped projection service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from trishul.contracts.types import utc_datetime

from .models import DashboardSnapshot

Scope = Literal[
    "overview",
    "accounts",
    "portfolio",
    "rules",
    "guardian",
    "risk",
    "research",
    "jobs",
    "execution",
    "coverage",
    "performance",
    "audit",
    "notifications",
]
ALL_SCOPES: frozenset[Scope] = frozenset(
    (
        "overview",
        "accounts",
        "portfolio",
        "rules",
        "guardian",
        "risk",
        "research",
        "jobs",
        "execution",
        "coverage",
        "performance",
        "audit",
        "notifications",
    )
)


@dataclass(frozen=True)
class Principal:
    name: str
    scopes: frozenset[Scope]
    account_keys: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not self.name or not self.scopes or not self.scopes <= ALL_SCOPES:
            raise ValueError("explicit dashboard identity and scopes required")
        if "*" in self.account_keys and len(self.account_keys) != 1:
            raise ValueError("wildcard account access cannot be combined with aliases")

    def permits_account(self, key: str) -> bool:
        return "*" in self.account_keys or key in self.account_keys


class SnapshotSource(Protocol):
    """Cold-path adapter: returns a bounded immutable read model, never mutations."""

    def read_snapshot(self, at: datetime) -> DashboardSnapshot: ...


class DashboardService:
    def __init__(self, source: SnapshotSource, *, max_age: timedelta = timedelta(seconds=30)):
        if not timedelta(0) < max_age <= timedelta(minutes=5):
            raise ValueError("bounded dashboard snapshot age required")
        self.source = source
        self.max_age = max_age

    def view(self, principal: Principal, *, at: datetime) -> DashboardSnapshot:
        at = utc_datetime(at)
        snapshot = DashboardSnapshot.model_validate(self.source.read_snapshot(at))
        if snapshot.generated_at > at:
            raise ValueError("future dashboard snapshot")

        def visible(key: str) -> bool:
            return principal.permits_account(key)

        accounts = tuple(account for account in snapshot.accounts if visible(account.key))
        if "guardian" not in principal.scopes or "risk" not in principal.scopes:
            accounts = tuple(
                account.model_copy(
                    update={
                        "guardian_mode": account.guardian_mode
                        if "guardian" in principal.scopes
                        else None,
                        "risk_state": account.risk_state if "risk" in principal.scopes else None,
                        "exposure_risk": account.exposure_risk
                        if "risk" in principal.scopes
                        else None,
                        "exposure_currency": account.exposure_currency
                        if "risk" in principal.scopes
                        else None,
                        "reservation_count": account.reservation_count
                        if "risk" in principal.scopes
                        else None,
                        "drawdowns": account.drawdowns if "risk" in principal.scopes else (),
                    }
                )
                for account in accounts
            )
        if "accounts" not in principal.scopes:
            accounts = ()
        audit = tuple(
            event
            for event in snapshot.audit
            if event.account_key is None or visible(event.account_key)
        )
        execution = snapshot.execution
        if execution.status == "offline_fixture" and "*" not in principal.account_keys:
            latest = next(
                (
                    event
                    for event in reversed(audit)
                    if event.account_key is not None and event.category == "execution"
                ),
                None,
            )
            execution = execution.model_copy(
                update={
                    "acknowledgement_state": latest.outcome if latest else None,
                    "submission_latency_ms": None,
                    "first_last_skew_ms": None,
                }
            )
        freshness = snapshot.read_freshness
        if at - snapshot.generated_at >= self.max_age:
            freshness = "stale"
        if freshness == "stale":
            accounts = tuple(
                item.model_copy(
                    update={
                        "freshness": "stale",
                        "exposure_risk": None,
                        "exposure_currency": None,
                        "position_count": None,
                        "reservation_count": None,
                    }
                )
                for item in accounts
            )
        return snapshot.model_copy(
            update={
                "read_freshness": freshness,
                "modules": snapshot.modules if "overview" in principal.scopes else (),
                "accounts": accounts,
                "portfolio_exposure_risk": (
                    snapshot.portfolio_exposure_risk
                    if "portfolio" in principal.scopes and "*" in principal.account_keys
                    else None
                ),
                "rules": snapshot.rules if "rules" in principal.scopes else (),
                "strategies": snapshot.strategies if "research" in principal.scopes else (),
                "research_jobs": snapshot.research_jobs if "jobs" in principal.scopes else (),
                "execution": execution
                if "execution" in principal.scopes
                else snapshot.execution.model_copy(
                    update={
                        "status": "unavailable",
                        "submission_latency_ms": None,
                        "first_last_skew_ms": None,
                        "acknowledgement_state": None,
                        "provenance": "unavailable",
                    }
                ),
                "coverage": snapshot.coverage if "coverage" in principal.scopes else (),
                "performance": snapshot.performance
                if "performance" in principal.scopes
                else snapshot.performance.model_copy(
                    update={
                        "cpu_percent": None,
                        "ram_bytes": None,
                        "disk_bytes": None,
                        "p95_ms": None,
                        "as_of": None,
                        "provenance": "unavailable",
                    }
                ),
                "audit": audit if "audit" in principal.scopes else (),
                "account_history": tuple(
                    point
                    if "risk" in principal.scopes
                    else point.model_copy(update={"drawdown": None})
                    for point in snapshot.account_history
                    if visible(point.account_key)
                )
                if "accounts" in principal.scopes
                else (),
                "executions": tuple(
                    event for event in snapshot.executions if visible(event.account_key)
                )
                if "execution" in principal.scopes
                else (),
                "notifications": tuple(
                    event
                    for event in snapshot.notifications
                    if event.account_key is None or visible(event.account_key)
                )
                if "notifications" in principal.scopes
                else (),
            }
        )
