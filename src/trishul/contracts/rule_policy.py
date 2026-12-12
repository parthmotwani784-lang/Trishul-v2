"""Offline policy v1 contracts, separate from the archived Phase 6.5B evidence wire."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .identity import StrategyIdentity
from .rule_evidence import (
    AccountBinding,
    Cohort,
    Comparator,
    EventWindow,
    Family,
    HttpsLocator,
    Interval,
    ResetClock,
    Text,
)
from .types import (
    Confidence,
    Contract,
    Counter,
    Currency,
    Digest,
    ExactDecimal,
    Fence,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
)

Basis = Literal["balance", "equity", "higher_balance_equity"]
ProviderConsequence = Literal["hard_breach", "soft_pause", "deny_order", "review", "none"]
RuleType = Literal[
    "daily_drawdown",
    "overall_drawdown",
    "trade_risk",
    "day_risk",
    "idea_risk",
    "portfolio_risk",
    "quantity",
    "profit_target",
    "consistency",
    "qualifying_days",
    "inactivity",
    "payout",
    "news",
    "session",
    "instrument",
    "automation",
    "copy",
    "hedge",
    "overnight",
    "weekend",
    "custom",
]
RuleState = Literal["known", "disabled", "not_applicable", "unknown", "unsupported"]
Topics = Literal[
    "trade_risk",
    "day_risk",
    "idea_risk",
    "portfolio_risk",
    "lots",
    "contracts",
    "positions",
    "profit_target",
    "inactivity_seconds",
    "payout",
    "qualifying_days",
    "custom",
]
Behavior = Literal[
    "session",
    "instrument",
    "automation",
    "copy",
    "hedge",
    "overnight",
    "weekend",
]


class PolicyScope(Contract):
    binding: AccountBinding
    cohort: Cohort

    @model_validator(mode="after")
    def cohort_applies(self) -> Self:
        if not self.cohort.purchased.covers(self.binding.purchased_at):
            raise ValueError("Account misses purchase cohort")
        return self


class Requirement(Contract):
    rule_id: Identifier
    family: Family
    rule_type: RuleType


class CoverageManifest(Contract):
    manifest_id: Identifier
    scope: PolicyScope
    effective: Interval
    requirements: Annotated[tuple[Requirement, ...], Field(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def unique_requirements(self) -> Self:
        if len({r.rule_id for r in self.requirements}) != len(self.requirements):
            raise ValueError("Duplicate required rule")
        return self


class Money(Contract):
    unit: Literal["cash"]
    currency: Currency
    amount: NonnegativeDecimal


class Rate(Contract):
    unit: Literal["fraction"]
    fraction: Confidence
    denominator: Literal["anchor", "initial_balance", "cycle_net", "positive_days"]


class Lots(Contract):
    unit: Literal["lots"]
    amount: NonnegativeDecimal


class QuantityCount(Contract):
    unit: Literal["contracts", "positions", "days", "seconds"]
    count: Counter


class DrawdownCheck(Contract):
    type: Literal["drawdown"]
    period: Literal["daily", "overall"]
    tracking: Literal["static", "intraday", "end_of_day"]
    basis: Basis
    anchor_basis: Basis
    limit: Annotated[Money | Rate, Field(discriminator="unit")]
    breach_when: Literal["ge", "gt"]
    reset: ResetClock | None
    fees: Literal["gross", "net"]
    cash_flow: Literal["include", "neutralize"]

    @model_validator(mode="after")
    def applicable_denominator_and_clock(self) -> Self:
        requires_reset = self.period == "daily" or self.tracking == "end_of_day"
        if requires_reset != (self.reset is not None):
            raise ValueError("Drawdown requires explicit applicable reset")
        if self.period == "daily" and self.tracking == "end_of_day":
            raise ValueError("Use an explicit unsupported rule for daily EOD trailing")
        if isinstance(self.limit, Rate) and self.limit.denominator not in {
            "anchor",
            "initial_balance",
        }:
            raise ValueError("Drawdown denominator is not supported")
        return self


class MeasurementCheck(Contract):
    type: Literal["measurement"]
    topic: Topics
    target: Identifier
    limit: Annotated[Money | Rate | Lots | QuantityCount, Field(discriminator="unit")]
    breach_when: Comparator

    @model_validator(mode="after")
    def compatible_metric(self) -> Self:
        expected = {
            "lots": "lots",
            "contracts": "contracts",
            "positions": "positions",
            "qualifying_days": "days",
            "inactivity_seconds": "seconds",
        }.get(self.topic)
        if expected is not None and self.limit.unit != expected:
            raise ValueError("Quantity or elapsed-time unit mismatch")
        if (
            self.topic != "custom"
            and expected is None
            and not (
                isinstance(self.limit, Money)
                or (isinstance(self.limit, Rate) and self.limit.denominator == "initial_balance")
            )
        ):
            raise ValueError("Amount requires money or an initial-balance fraction")
        return self


class ConsistencyCheck(Contract):
    type: Literal["consistency"]
    limit: Rate
    cycle: Identifier
    breach_when: Literal["ge", "gt"]

    @model_validator(mode="after")
    def explicit_cycle_denominator(self) -> Self:
        if self.limit.denominator not in {"cycle_net", "positive_days"}:
            raise ValueError("Consistency requires a cycle profit denominator")
        return self


class QualifyingDaysCheck(Contract):
    type: Literal["qualifying_days"]
    cycle: Identifier
    daily_profit: Money
    qualifies_when: Literal["ge", "gt"]
    minimum_days: Fence


class PermissionCheck(Contract):
    type: Literal["permission"]
    behavior: Behavior
    target: Identifier
    allowed: bool


class NewsCheck(Contract):
    type: Literal["news"]
    calendar: Identifier
    target: Identifier
    window: EventWindow

    @model_validator(mode="after")
    def supported_event(self) -> Self:
        if self.window.event not in {"news_release", "speech"}:
            raise ValueError("News requires a release or speech")
        return self


class UnsupportedCheck(Contract):
    type: Literal["unsupported"]
    capability: Identifier
    required_version: Fence
    reason: Text


Check = Annotated[
    DrawdownCheck
    | MeasurementCheck
    | ConsistencyCheck
    | PermissionCheck
    | QualifyingDaysCheck
    | NewsCheck
    | UnsupportedCheck,
    Field(discriminator="type"),
]


def matches_rule_type(rule_type: RuleType, check: Check) -> bool:
    if isinstance(check, DrawdownCheck):
        return rule_type == f"{check.period}_drawdown"
    if isinstance(check, MeasurementCheck):
        if check.topic in {"lots", "contracts", "positions"}:
            return rule_type == "quantity"
        if check.topic == "inactivity_seconds":
            return rule_type == "inactivity"
        return rule_type == check.topic
    if isinstance(check, PermissionCheck):
        return rule_type == check.behavior
    return rule_type == check.type or isinstance(check, UnsupportedCheck)


class RuleClaim(Contract):
    state: RuleState
    check: Check | None
    provider_consequence: ProviderConsequence | None

    @model_validator(mode="after")
    def coherent_claim(self) -> Self:
        match self.state:
            case "known":
                valid = self.check is not None and not isinstance(self.check, UnsupportedCheck)
            case "unsupported":
                valid = isinstance(self.check, UnsupportedCheck)
            case _:
                valid = self.check is None
        if not valid:
            raise ValueError("Claim state and semantics disagree")
        if self.state in {"disabled", "not_applicable"} and self.provider_consequence not in {
            None,
            "none",
        }:
            raise ValueError("Inactive claim cannot carry a provider penalty")
        return self


class Clause(Contract):
    locator: Identifier
    field: Identifier
    claim: RuleClaim


class RetainedExcerpt(Contract):
    scope: PolicyScope
    issuer: Identifier
    clauses: Annotated[tuple[Clause, ...], Field(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def unique_locators(self) -> Self:
        if len({c.locator for c in self.clauses}) != len(self.clauses):
            raise ValueError("Ambiguous excerpt locator")
        return self


EvidenceKind = Literal["official_baseline", "account_agreement", "owner_attestation"]


class SourceAuthority(Contract):
    authority_id: Identifier
    scope: PolicyScope
    issuer: Identifier
    kind: EvidenceKind
    destination: HttpsLocator | None
    permitted_content: Digest
    retention: Literal["synthetic_excerpt_permitted"]
    effective: Interval

    @model_validator(mode="after")
    def authority_matches_kind(self) -> Self:
        if self.kind != "owner_attestation" and self.issuer != self.scope.binding.scope.firm:
            raise ValueError("Provider issuer must match exact scope")
        if (self.kind == "official_baseline") != (self.destination is not None):
            raise ValueError("Only official evidence uses a pinned HTTPS destination")
        return self


class CaptureExcerpt(Contract):
    authority_digest: Digest
    destination: HttpsLocator | None
    observed_at: UtcTime
    received_at: UtcTime
    fresh_until: UtcTime
    content_sha256: Digest
    # Canonical synthetic excerpt JSON encoded as exact ASCII. No operational documents.
    retained_ascii: Annotated[str, StringConstraints(min_length=1, max_length=65536)]

    @model_validator(mode="after")
    def causal_retention(self) -> Self:
        if not self.retained_ascii.isascii() or not (
            self.observed_at <= self.received_at < self.fresh_until
        ):
            raise ValueError("Invalid retained evidence bytes or validity window")
        return self


class EvidenceLink(Contract):
    capture_digest: Digest
    locator: Identifier


class PolicyRule(Contract):
    requirement: Requirement
    claim: RuleClaim
    provenance: Literal["provider", "user_attested", "internal_limit"]
    evidence: EvidenceLink | None

    @model_validator(mode="after")
    def policy_matches_type(self) -> Self:
        if self.claim.check is not None and not matches_rule_type(
            self.requirement.rule_type, self.claim.check
        ):
            raise ValueError("Policy rule type and check disagree")
        if self.provenance == "internal_limit" and self.claim.provider_consequence is not None:
            raise ValueError("Internal rule cannot invent a provider consequence")
        return self


class PolicyDraft(Contract):
    draft_id: Identifier
    scope: PolicyScope
    manifest_digest: Digest
    mode: Literal["manual", "automatic", "hybrid"]
    baseline_digest: Digest | None
    interval: Interval
    author: Identifier
    previous_draft: Digest | None
    entries: Annotated[tuple[PolicyRule, ...], Field(max_length=200)]

    @model_validator(mode="after")
    def valid_mode_and_rules(self) -> Self:
        if (self.mode == "manual") != (self.baseline_digest is None):
            raise ValueError("Mode and approved baseline requirement disagree")
        if self.mode == "automatic" and self.entries:
            raise ValueError("Automatic mode takes the approved baseline only")
        if self.mode == "hybrid" and any(e.provenance != "internal_limit" for e in self.entries):
            raise ValueError("Hybrid cannot change verified provider terms")
        if len({(e.requirement.rule_id, e.provenance) for e in self.entries}) != len(self.entries):
            raise ValueError("Duplicate proposal rule")
        return self


class BaselinePolicy(Contract):
    baseline_id: Identifier
    scope: PolicyScope
    manifest_digest: Digest
    interval: Interval
    proposer: Identifier
    entries: Annotated[tuple[PolicyRule, ...], Field(min_length=1, max_length=200)]


class PolicyChange(Contract):
    change_id: Identifier
    scope: PolicyScope
    proposer: Identifier
    action: Literal[
        "publish", "replace", "revoke", "rollback", "approve_baseline", "supersede_baseline"
    ]
    draft_digest: Digest | None
    baseline_digest: Digest | None
    predecessor: Digest | None
    rollback_target: Digest | None
    effective_at: UtcTime

    @model_validator(mode="after")
    def action_arguments(self) -> Self:
        arguments = tuple(
            digest is not None
            for digest in (
                self.draft_digest,
                self.baseline_digest,
                self.predecessor,
                self.rollback_target,
            )
        )
        expected = {
            "publish": (True, False, False, False),
            "replace": (True, False, True, False),
            "revoke": (False, False, True, False),
            "rollback": (False, False, True, True),
            "approve_baseline": (False, True, False, False),
            "supersede_baseline": (False, True, True, False),
        }
        if arguments != expected[self.action]:
            raise ValueError("Policy action and its arguments disagree")
        return self


class PolicyRevision(Contract):
    change: PolicyChange
    approval_digest: Digest
    draft: PolicyDraft | None
    known_at: UtcTime
    authorizes_new_risk: Literal[False]

    @model_validator(mode="after")
    def synthetic_transition(self) -> Self:
        if self.known_at > self.change.effective_at:
            raise ValueError("Policy transition cannot predate knowledge")
        if self.change.action in {"publish", "replace", "rollback"}:
            if self.draft is None or self.draft.scope != self.change.scope:
                raise ValueError("Policy transition requires the original scoped draft")
        elif self.draft is not None:
            raise ValueError("This policy action has no draft")
        return self


class EquityPoint(Contract):
    sequence: Fence
    scope: PolicyScope
    currency: Currency
    event_at: UtcTime
    received_at: UtcTime
    gross_balance: ExactDecimal | None
    floating_pnl: ExactDecimal | None
    fees: NonnegativeDecimal | None
    cash_flow: ExactDecimal | None

    @model_validator(mode="after")
    def point_causality(self) -> Self:
        if self.received_at < self.event_at:
            raise ValueError("Receipt predates event")
        return self


class MeasuredValue(Contract):
    scope: PolicyScope
    topic: Topics
    target: Identifier
    unit: Literal["cash", "lots", "contracts", "positions", "days", "seconds"]
    currency: Currency | None
    value: ExactDecimal
    events_digest: Digest
    observed_at: UtcTime
    received_at: UtcTime
    fresh_until: UtcTime

    @model_validator(mode="after")
    def valid_value_and_causality(self) -> Self:
        if (self.unit == "cash") != (self.currency is not None):
            raise ValueError("Currency required for cash only")
        if self.value < 0 and self.topic not in {"profit_target", "payout"}:
            raise ValueError("Risk and quantity measurements cannot be negative")
        if self.unit not in {"cash", "lots"} and self.value != self.value.to_integral_value():
            raise ValueError("Measured count requires an integer")
        if not self.observed_at <= self.received_at < self.fresh_until:
            raise ValueError("Invalid measurement chronology")
        return self


RiskMetric = Literal["trade_risk", "day_risk", "idea_risk", "portfolio_risk"]


class ExposureMember(Contract):
    obligation: Identifier
    group: Identifier
    cash: Money
    attribution_digest: Digest


class GroupedExposure(Contract):
    scope: PolicyScope
    metric: RiskMetric
    group: Identifier
    currency: Currency
    observed_at: UtcTime
    received_at: UtcTime
    fresh_until: UtcTime
    complete: bool
    membership_digest: Digest
    members: Annotated[tuple[ExposureMember, ...], Field(max_length=4000)]

    @model_validator(mode="after")
    def unique_scoped_members(self) -> Self:
        if not self.observed_at <= self.received_at < self.fresh_until:
            raise ValueError("Exposure evidence violates causality")
        if len({member.obligation for member in self.members}) != len(self.members):
            raise ValueError("Ambiguous grouped obligation")
        if any(m.group != self.group or m.cash.currency != self.currency for m in self.members):
            raise ValueError("Invalid grouping or currency")
        return self


class BehaviorFact(Contract):
    scope: PolicyScope
    behavior: Behavior
    target: Identifier
    occurs: bool
    observed_at: UtcTime
    received_at: UtcTime
    fresh_until: UtcTime
    evidence_digest: Digest


class ProfitDay(Contract):
    closes_at: UtcTime
    net_profit: ExactDecimal


class CycleEvidence(Contract):
    scope: PolicyScope
    cycle: Identifier
    currency: Currency
    completed_days: Annotated[tuple[ProfitDay, ...], Field(max_length=3660)]
    opened_at: UtcTime
    through: UtcTime
    received_at: UtcTime
    fresh_until: UtcTime
    complete: bool
    journal_digest: Digest


class NewsEvidence(Contract):
    scope: PolicyScope
    calendar: Identifier
    target: Identifier
    event: Literal["news_release", "speech"]
    action: Literal["entry", "exit", "pending_order", "modification", "open_position"]
    event_times: Annotated[tuple[UtcTime, ...], Field(max_length=2000)]
    coverage: Interval
    received_at: UtcTime
    fresh_until: UtcTime
    complete: bool
    calendar_digest: Digest


class EvaluationInput(Contract):
    scope: PolicyScope
    observed_at: UtcTime
    known_at: UtcTime
    opened_at: UtcTime
    max_equity_age_seconds: Annotated[int, Field(gt=0, le=86400)]
    equity: Annotated[tuple[EquityPoint, ...], Field(max_length=50000)]
    measurements: Annotated[tuple[MeasuredValue, ...], Field(max_length=1000)]
    exposures: Annotated[tuple[GroupedExposure, ...], Field(max_length=100)]
    behaviors: Annotated[tuple[BehaviorFact, ...], Field(max_length=1000)]
    cycles: Annotated[tuple[CycleEvidence, ...], Field(max_length=100)]
    news: Annotated[tuple[NewsEvidence, ...], Field(max_length=100)]


class Assessment(Contract):
    rule_id: Identifier
    origin: Literal["provider", "user_attested", "internal_limit", "missing"]
    capability_version: Fence
    outcome: Literal["pass", "breach", "pending", "unknown", "unsupported", "not_applicable"]
    provider_consequence: ProviderConsequence | None
    evidence_digest: Digest
    reason: Identifier


class PolicyEvaluation(Contract):
    scope: PolicyScope
    observed_at: UtcTime
    known_at: UtcTime
    policy_digest: Digest | None
    input_digest: Digest
    assessments: tuple[Assessment, ...]
    blocks_new_risk: bool
    protective_authority: Literal["independent"]
    authorizes_new_risk: Literal[False]

    @model_validator(mode="after")
    def fail_closed_assessments(self) -> Self:
        blocked = not self.assessments or any(
            a.outcome in {"breach", "unknown", "unsupported"} for a in self.assessments
        )
        if blocked != self.blocks_new_risk:
            raise ValueError("Evaluation admission indicator conflicts with assessments")
        return self


class ValidatedSize(Contract):
    units: Literal["lots", "contracts"]
    quantity: PositiveDecimal
    evidence_digest: Digest

    @model_validator(mode="after")
    def integral_contracts(self) -> Self:
        if self.units == "contracts" and self.quantity != self.quantity.to_integral_value():
            raise ValueError("Futures contracts require whole units")
        return self


class Compatibility(Contract):
    scope: PolicyScope
    strategy: StrategyIdentity
    status: Literal["accept", "resize", "reject", "unknown"]
    stress_drawdown: Money | None
    actual_headroom: Money | None
    order_risk: Money | None
    validated_sizes: tuple[ValidatedSize, ...]
    selected_size: ValidatedSize | None
    authorizes_new_risk: Literal[False]

    @model_validator(mode="after")
    def valid_discrete_choice(self) -> Self:
        amounts = (self.stress_drawdown, self.actual_headroom, self.order_risk)
        if any(a and a.currency != self.scope.binding.scope.currency for a in amounts):
            raise ValueError("Compatibility monetary units must match account scope")
        if self.status in {"accept", "resize"}:
            if (
                None in amounts
                or self.selected_size is None
                or self.selected_size not in self.validated_sizes
            ):
                raise ValueError("Approval requires exact scoped inputs and a validated size")
        elif self.selected_size is not None:
            raise ValueError("Unapproved compatibility cannot select a size")
        return self
