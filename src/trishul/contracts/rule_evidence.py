"""Phase 6.5B offline evidence wire contracts, isolated from active firm rules."""

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, field_validator, model_validator

from .identity import AccountIdentity
from .types import (
    Confidence,
    Contract,
    Counter,
    Currency,
    Digest,
    Fence,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
    canonical_bytes,
)

Family = Literal[
    "drawdown",
    "evaluation",
    "position_risk",
    "portfolio_risk",
    "consistency",
    "news",
    "sessions",
    "order_execution",
    "prohibited_strategies",
    "automation",
    "strategy_continuity",
    "multi_account",
    "instruments",
    "payout",
    "scaling",
    "lifecycle",
    "identity_compliance",
    "costs_adjustments",
    "enforcement",
    "policy_governance",
]
Status = Literal["known", "unknown", "conflict", "historical", "not_applicable", "disabled"]
EvidenceClass = Literal["deterministic", "external", "discretionary"]
Comparator = Literal["lt", "le", "eq", "ge", "gt"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]
HttpsLocator = Annotated[
    str,
    StringConstraints(
        pattern=r"^https://[A-Za-z0-9][A-Za-z0-9.-]*(?::443)?(?:[/?#][^\s]*)?$", max_length=2048
    ),
]
Minute = Annotated[int, Field(ge=0, lt=1440)]


def record_digest(record: Contract) -> str:
    return sha256(canonical_bytes(record)).hexdigest()


class ProductScope(Contract):
    firm: Identifier
    program: Identifier
    stage: Identifier
    tier: Identifier
    nominal_size: PositiveDecimal
    vendor: Identifier
    region: Identifier
    currency: Currency
    addons: tuple[Identifier, ...]

    @field_validator("nominal_size")
    @classmethod
    def canonical_nominal_size(cls, value: Decimal) -> Decimal:
        integral, sep, fraction = format(value, "f").partition(".")
        return Decimal((integral + sep + fraction.rstrip("0")).rstrip("."))

    @model_validator(mode="after")
    def canonical_addons(self) -> Self:
        if tuple(sorted(set(self.addons))) != self.addons:
            raise ValueError("Add-ons require sorted unique identities")
        return self


class Interval(Contract):
    start: UtcTime
    end: UtcTime | None

    @model_validator(mode="after")
    def positive_span(self) -> Self:
        if self.end is not None and self.end <= self.start:
            raise ValueError("Expected a nonempty half-open interval")
        return self

    def covers(self, at: datetime) -> bool:
        return self.start <= at and (self.end is None or at < self.end)

    def includes(self, other: Interval) -> bool:
        return self.covers(other.start) and (
            self.end is None or (other.end is not None and other.end <= self.end)
        )


class Cohort(Contract):
    cohort_id: Identifier
    purchased: Interval


class ResetClock(Contract):
    zone: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*$", max_length=128)
    ]
    cutoff_minute: Minute
    basis: Literal["fixed_utc", "iana_wall"]
    tzdata_revision: Identifier | None
    fold: Literal["first", "second", "reject"]
    gap: Literal["reject", "external_checkpoint"]

    @model_validator(mode="after")
    def explicit_clock_basis(self) -> Self:
        if self.basis == "fixed_utc":
            if (self.zone, self.tzdata_revision, self.fold, self.gap) != (
                "UTC",
                None,
                "reject",
                "reject",
            ):
                raise ValueError("Fixed UTC requires explicit UTC parameters")
        elif self.tzdata_revision is None or "/" not in self.zone:
            raise ValueError("Wall clock requires a named zone and pinned data")
        return self


class CashLimit(Contract):
    type: Literal["cash_limit"]
    amount: NonnegativeDecimal
    currency: Currency
    denominator: Literal["fixed_cash"]
    basis: Literal["balance", "equity", "higher_balance_equity", "net_profit", "open_risk"]
    comparator: Comparator


class FractionLimit(Contract):
    type: Literal["fraction_limit"]
    fraction: Confidence
    denominator: Literal[
        "initial_balance",
        "opening_balance",
        "opening_equity",
        "higher_opening_balance_equity",
        "peak_balance",
        "positive_days_profit",
        "cycle_net_profit",
        "marked_equity",
    ]
    basis: Literal["balance", "equity", "highest_day_profit", "open_risk", "closed_net_profit"]
    comparator: Comparator


class CountLimit(Contract):
    type: Literal["count_limit"]
    count: Counter
    unit: Literal[
        "contracts",
        "lots",
        "positions",
        "orders",
        "requests",
        "qualifying_days",
        "accounts",
        "payouts",
    ]
    comparator: Comparator


class EventWindow(Contract):
    type: Literal["event_window"]
    event: Literal[
        "news_release", "speech", "market_close", "position_open", "last_trade", "session_end"
    ]
    before_seconds: Counter
    after_seconds: Counter
    start_included: bool
    end_included: bool
    applies_to: tuple[
        Literal["entry", "exit", "pending_order", "modification", "open_position"], ...
    ]

    @model_validator(mode="after")
    def explicit_actions(self) -> Self:
        if not self.applies_to or len(self.applies_to) != len(set(self.applies_to)):
            raise ValueError("Window requires explicit distinct actions")
        return self


class Permission(Contract):
    type: Literal["permission"]
    action: Literal["automated_origin", "copy", "hedge", "hold", "scale", "trade_instrument"]
    disposition: Literal["allowed", "prohibited", "manual_review"]
    scope_reference: Identifier


class UnsupportedParameters(Contract):
    type: Literal["unsupported"]
    capability_id: Identifier
    required_version: Identifier
    reason: Text


Parameters = Annotated[
    CashLimit | FractionLimit | CountLimit | EventWindow | Permission | UnsupportedParameters,
    Field(discriminator="type"),
]
FAMILY_PARAMETERS: dict[Family, frozenset[str]] = {
    "drawdown": frozenset({"cash_limit", "fraction_limit"}),
    "evaluation": frozenset({"cash_limit", "fraction_limit", "count_limit"}),
    "position_risk": frozenset({"cash_limit", "fraction_limit", "count_limit"}),
    "portfolio_risk": frozenset({"cash_limit", "fraction_limit", "count_limit", "permission"}),
    "consistency": frozenset({"fraction_limit", "count_limit"}),
    "news": frozenset({"event_window"}),
    "sessions": frozenset({"event_window", "permission"}),
    "order_execution": frozenset({"event_window", "count_limit"}),
    "prohibited_strategies": frozenset({"permission"}),
    "automation": frozenset({"permission", "count_limit"}),
    "strategy_continuity": frozenset(),
    "multi_account": frozenset({"count_limit", "permission"}),
    "instruments": frozenset({"permission"}),
    "payout": frozenset({"cash_limit", "fraction_limit", "count_limit"}),
    "scaling": frozenset({"cash_limit", "count_limit", "permission"}),
    "lifecycle": frozenset({"event_window", "count_limit"}),
    "identity_compliance": frozenset(),
    "costs_adjustments": frozenset({"cash_limit", "fraction_limit"}),
    "enforcement": frozenset(),
    "policy_governance": frozenset(),
}


class FieldEvidence(Contract):
    field: Identifier
    capture_digest: Digest
    locator: Text
    assertion_digest: Digest
    evidence_class: EvidenceClass


class RuleDefinition(Contract):
    rule_type: Identifier
    family: Family
    status: Status
    mandatory: bool
    parameters: Parameters | None
    observation_clock: Literal[
        "continuous", "session_reset", "session_close", "event_time", "not_applicable", "unknown"
    ]
    reset: ResetClock | None
    exceptions: tuple[Identifier, ...]
    evidence: tuple[FieldEvidence, ...]
    provider_consequence: Literal[
        "hard_breach",
        "soft_pause",
        "adjust_profit",
        "withhold_payout",
        "deny_order",
        "review",
        "none",
        "unknown",
    ]
    internal_admission: Literal["not_authorized"]

    @model_validator(mode="after")
    def explicit_evidence_state(self) -> Self:
        if len({(e.field, e.capture_digest, e.locator) for e in self.evidence}) != len(
            self.evidence
        ):
            raise ValueError("Duplicate field evidence locator")
        if self.observation_clock in {"session_reset", "session_close"}:
            if self.reset is None:
                raise ValueError("A known reset boundary needs clock evidence")
        elif self.reset is not None:
            raise ValueError("Unexpected reset boundary")
        if self.status == "known":
            if self.parameters is None or not self.evidence:
                raise ValueError("Known rule requires typed parameters and evidence")
            if self.observation_clock == "unknown" or self.provider_consequence == "unknown":
                raise ValueError("Record unresolved mandatory semantics as unknown")
            if self.parameters.type != "unsupported":
                if self.parameters.type not in FAMILY_PARAMETERS[self.family]:
                    raise ValueError("Parameters are outside the family schema")
                fields = {item.field for item in self.evidence}
                if not {"parameters", "provider_consequence"} <= fields:
                    raise ValueError("Known rule requires evidence for parameters and consequence")
                if self.reset is not None and "reset" not in fields:
                    raise ValueError("Known cutoff requires field evidence")
                assertions = {
                    "parameters": record_digest(self.parameters),
                    "provider_consequence": sha256(
                        self.provider_consequence.encode("ascii")
                    ).hexdigest(),
                }
                if self.reset is not None:
                    assertions["reset"] = record_digest(self.reset)
                if any(
                    ref.field in assertions and ref.assertion_digest != assertions[ref.field]
                    for ref in self.evidence
                ):
                    raise ValueError("Evidence does not bind the exact typed field")
        elif self.parameters is not None and self.parameters.type != "unsupported":
            raise ValueError("Only known canonical values may carry concrete parameters")
        if (
            self.status in {"disabled", "not_applicable", "historical", "conflict"}
            and not self.evidence
        ):
            raise ValueError("This claim requires evidence; use unknown when unsubstantiated")
        if self.status in {"disabled", "not_applicable"} and (
            self.parameters is not None or self.provider_consequence != "none"
        ):
            raise ValueError("Explicit absence requires no parameter or consequence")
        if self.status in {"disabled", "not_applicable"}:
            claims = [item for item in self.evidence if item.field == "status"]
            digest = sha256(self.status.encode("ascii")).hexdigest()
            if not claims or any(item.assertion_digest != digest for item in claims):
                raise ValueError("Explicit absence requires evidence for the exact status")
        return self

    def blocks_new_risk(self) -> bool:
        return isinstance(self.parameters, UnsupportedParameters) or (
            self.mandatory and self.status in {"unknown", "conflict", "historical"}
        )


class SourceRevision(Contract):
    kind: Literal["source_revision"]
    source_id: Identifier
    revision: Fence
    predecessor: Digest | None
    issuer: Identifier
    public_url: HttpsLocator
    scope: ProductScope
    locale: Identifier
    known_at: UtcTime
    retention: Literal["metadata_only", "fingerprint_permitted", "bytes_permitted", "unknown"]
    provenance: Literal["synthetic_fixture", "public_research"]
    enabled_for_fetch: Literal[False]

    @model_validator(mode="after")
    def issuer_scope(self) -> Self:
        if self.issuer != self.scope.firm:
            raise ValueError("Source issuer must match scope")
        return self


class Capture(Contract):
    kind: Literal["capture"]
    capture_id: Identifier
    source_digest: Digest
    observed_at: UtcTime
    received_at: UtcTime
    resolved_url: HttpsLocator
    state: Literal["available", "unchanged", "missing", "denied", "error"]
    media_type: Literal["html", "pdf", "text", "unknown"]
    size_bytes: Counter | None
    content_digest: Digest | None
    validator: Text | None
    previous_capture: Digest | None

    @model_validator(mode="after")
    def coherent_capture(self) -> Self:
        if self.received_at < self.observed_at:
            raise ValueError("Capture received before observation")
        if self.state == "available":
            if self.media_type == "unknown" or not self.size_bytes:
                raise ValueError("Available evidence requires known media and nonempty size")
        elif self.content_digest is not None or self.size_bytes is not None:
            raise ValueError("Only an available capture supplies fresh body metadata")
        if self.state == "unchanged" and self.previous_capture is None:
            raise ValueError("Unchanged needs a capture predecessor")
        return self


class RuleProposal(Contract):
    kind: Literal["rule_proposal"]
    proposal_id: Identifier
    proposer: Identifier
    scope: ProductScope
    cohort: Cohort
    provider_effective: Interval
    known_at: UtcTime
    rules: tuple[RuleDefinition, ...]
    provenance: Literal["synthetic_fixture", "public_research"]

    @model_validator(mode="after")
    def distinct_rules(self) -> Self:
        if not self.rules or len({r.rule_type for r in self.rules}) != len(self.rules):
            raise ValueError("Proposal requires distinct scoped rules")
        if any(
            isinstance(r.parameters, CashLimit) and r.parameters.currency != self.scope.currency
            for r in self.rules
        ):
            raise ValueError("Cash threshold currency does not match scope")
        return self


class UnsupportedRule(Contract):
    kind: Literal["unsupported_rule"]
    entry_id: Identifier
    rule_type: Identifier
    family: Family
    scope: ProductScope
    proposal_digest: Digest
    source_capture: Digest
    reason: Text
    required_evidence: Text
    required_capability: Identifier
    required_version: Identifier
    review_state: Literal["unreviewed", "deferred", "needs_evidence"]
    affected_accounts: tuple[AccountIdentity, ...]
    authorizes_new_risk: Literal[False]


class AccountBinding(Contract):
    account: AccountIdentity
    scope: ProductScope
    purchased_at: UtcTime

    @model_validator(mode="after")
    def synthetic_only(self) -> Self:
        if self.account.environment != "offline":
            raise ValueError("Candidate bindings require offline identity")
        return self


class RevisionRequest(Contract):
    kind: Literal["revision_request"]
    operation_id: Identifier
    proposer: Identifier
    action: Literal["publish", "revoke", "rollback"]
    binding: AccountBinding
    interval: Interval
    proposal_digest: Digest | None
    predecessor: Digest | None
    rollback_target: Digest | None
    rationale: Text

    @model_validator(mode="after")
    def explicit_lineage(self) -> Self:
        match self.action:
            case "publish":
                valid = self.proposal_digest is not None and self.rollback_target is None
            case "revoke":
                valid = (
                    self.predecessor is not None
                    and self.proposal_digest is None
                    and self.rollback_target is None
                    and self.interval.end is None
                )
            case "rollback":
                valid = (
                    self.predecessor is not None
                    and self.proposal_digest is None
                    and self.rollback_target is not None
                    and self.rollback_target != self.predecessor
                )
        if not valid:
            raise ValueError("Revision action and lineage disagree")
        return self


class ReviewApproval(Contract):
    kind: Literal["review_approval"]
    approval_id: Identifier
    reviewer: Identifier
    request_digest: Digest
    scope_digest: Digest
    issued_at: UtcTime
    expires_at: UtcTime
    provenance: Literal["synthetic_fixture"]

    @model_validator(mode="after")
    def positive_lifetime(self) -> Self:
        if self.issued_at >= self.expires_at:
            raise ValueError("Approval requires a positive lifetime")
        return self


class RuleRevision(Contract):
    kind: Literal["rule_revision"]
    request: RevisionRequest
    approval_digest: Digest
    resolved_proposal: Digest | None
    known_at: UtcTime
    synthetic_only: Literal[True]
    authorizes_new_risk: Literal[False]

    @model_validator(mode="after")
    def coherent_transition(self) -> Self:
        if self.known_at > self.request.interval.start:
            raise ValueError("Revision cannot take effect before it was known")
        match self.request.action:
            case "publish":
                valid = self.resolved_proposal == self.request.proposal_digest
            case "revoke":
                valid = self.resolved_proposal is None
            case "rollback":
                valid = self.resolved_proposal is not None
        if not valid:
            raise ValueError("Revision does not resolve the requested action")
        return self


class ActorScope(Contract):
    actor: Identifier
    role: Literal["proposer", "reviewer"]
    scopes: tuple[Digest, ...]
    synthetic_only: Literal[True]


class MonitoringCadence(Contract):
    kind: Literal["monitoring_cadence"]
    active_hours: Fence
    other_hours: Fence
    discovery_days: Fence
    audit_days: Fence


class MonitoringBudget(Contract):
    kind: Literal["monitoring_budget"]
    attempts_per_day: Fence
    extracts_per_day: Counter
    retries_per_request: Counter


class SourceHealth(Contract):
    kind: Literal["source_health"]
    source_digest: Digest
    checked_at: UtcTime
    last_validated_at: UtcTime | None
    fresh_until: UtcTime | None
    state: Literal[
        "healthy", "pending_review", "stale", "missing", "blocked", "unknown", "budget_exhausted"
    ]

    @model_validator(mode="after")
    def evidence_window(self) -> Self:
        if self.last_validated_at is not None and self.last_validated_at > self.checked_at:
            raise ValueError("Evidence cannot be validated in the future")
        if self.state == "healthy" and (
            self.last_validated_at is None
            or self.fresh_until is None
            or self.checked_at >= self.fresh_until
        ):
            raise ValueError("Healthy source requires live validated freshness")
        return self


class StrategyCompatibility(Contract):
    kind: Literal["strategy_compatibility"]
    scope: ProductScope
    outcome: Literal["accept", "resize", "reject", "unknown"]
    strategy_profile_digest: Digest | None
    stress_drawdown_estimate: NonnegativeDecimal | None
    actual_headroom: NonnegativeDecimal | None
    proposed_order_risk: NonnegativeDecimal | None
    selected_validated_size: PositiveDecimal | None
    reason: Identifier
    authorizes_new_risk: Literal[False]

    @model_validator(mode="after")
    def validated_size_required(self) -> Self:
        inputs = (
            self.strategy_profile_digest,
            self.stress_drawdown_estimate,
            self.actual_headroom,
            self.proposed_order_risk,
            self.selected_validated_size,
        )
        if self.outcome in {"accept", "resize"} and None in inputs:
            raise ValueError(
                "Compatibility requires a validated discrete size and separate risk inputs"
            )
        if self.outcome in {"reject", "unknown"} and self.selected_validated_size is not None:
            raise ValueError("Ineligible outcomes cannot select size")
        return self


class ResearchCell(Contract):
    column: Identifier
    value: Annotated[str, StringConstraints(max_length=8192)]


class ResearchObservation(Contract):
    kind: Literal["research_observation"]
    observation_id: Identifier
    corpus_digest: Digest
    cells: tuple[ResearchCell, ...]
    approved: Literal[False]

    @model_validator(mode="after")
    def raw_identity(self) -> Self:
        mapped = {cell.column: cell.value for cell in self.cells}
        if len(mapped) != len(self.cells) or mapped.get("rule_id") != self.observation_id:
            raise ValueError("Research row identity or columns disagree")
        return self
