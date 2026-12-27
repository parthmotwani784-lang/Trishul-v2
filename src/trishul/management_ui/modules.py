"""Typed presentation inventory. Preview schemas never authorize a domain effect."""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, create_model

from night_backtester.contracts.research import ResearchJob
from trishul.contracts.accounts import AccountProfile
from trishul.contracts.guardian import GuardianPolicy
from trishul.contracts.risk import BudgetConfig
from trishul.contracts.ruleswatcher import Budget
from trishul.notification_system.contracts.routing import AccountRoutingPolicy


@dataclass(frozen=True)
class Module:
    title: str
    scope: Literal["account", "system"]
    observations: tuple[str, ...]
    limitation: str
    preview: type[BaseModel] | None = None


def preview(model: type[BaseModel], *names: str) -> type[BaseModel]:
    """Adapt only named scalars, keeping their shared contract field constraints."""
    fields: dict[str, Any] = {}
    for name in names:
        field = model.model_fields[name]
        fields[name] = (field.rebuild_annotation(), ...)
    return create_model(
        f"{model.__name__}Preview", __config__=ConfigDict(extra="forbid", strict=True), **fields
    )


MODULES = {
    "mam": Module(
        "Multi-Account Manager",
        "account",
        ("Account profile", "Strategy grants"),
        "Runtime eligibility and strategy assignment need an authority adapter.",
        preview(AccountProfile, "risk_ceiling"),
    ),
    "risk": Module(
        "Risk Authority",
        "account",
        ("Rule revision", "Available headroom"),
        "Portfolio evidence and admission decisions remain with Risk Authority.",
        preview(BudgetConfig, "account_limit", "portfolio_limit"),
    ),
    "guardian": Module(
        "Account Guardian",
        "account",
        ("Protective scope", "Evidence freshness"),
        "Guardian policy publication and hold clearance require separate authority.",
        preview(
            GuardianPolicy, "max_evidence_age_seconds", "minimum_free_margin", "drawdown_buffer"
        ),
    ),
    "shiva": Module(
        "SHIVA",
        "account",
        ("Credential metadata", "Execution adapter readiness"),
        "Use Account detail for scoped credential operations. Orders are unavailable.",
    ),
    "ruleswatcher": Module(
        "RulesWatcher",
        "system",
        ("Reviewed source revision", "Source freshness"),
        "Source admission, collection and rule publication are unavailable.",
        preview(
            Budget,
            "attempts_per_day",
            "extracts_per_day",
            "tokens_per_day",
            "currency_microunits_per_day",
        ),
    ),
    "data-factory": Module(
        "Data Factory",
        "system",
        ("Dataset manifest", "Coverage and lineage"),
        "No approved catalog projection or activation surface is connected.",
    ),
    "night-backtester": Module(
        "Night Backtester",
        "system",
        ("Dataset lineage", "Job status"),
        "Dispatch, scheduler changes and checkpoint controls are unavailable.",
        preview(ResearchJob, "priority", "max_retries", "timeout_seconds"),
    ),
    "notifications": Module(
        "Notifications",
        "account",
        ("Masked routing summary", "Delivery health"),
        "Recipient addresses and provider settings stay with Notifications.",
        preview(
            AccountRoutingPolicy,
            "default_priority_threshold",
            "quiet_hours_start",
            "quiet_hours_end",
        ),
    ),
    "brahma": Module(
        "BRAHMA",
        "system",
        ("Feed freshness", "Subscription readiness"),
        "Feed configuration, reconnect and adapter controls are unavailable.",
    ),
    "vishnu": Module(
        "VISHNU",
        "system",
        ("Strategy revision", "Qualification evidence"),
        "Strategy publishing and assignment remain with their owning authorities.",
    ),
    "prop-simulator": Module(
        "Prop Firm Simulator",
        "system",
        ("Scenario", "Checkpoint status"),
        "The separate simulator contract has no approved management adapter.",
    ),
}
