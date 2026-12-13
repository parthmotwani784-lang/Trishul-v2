"""Exact synthetic policy, evidence and admission records for Phase 6.5E."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .firm import FirmBinding, FirmRule
from .identity import SessionIdentity, StrategyIdentity
from .risk import RiskRequest
from .rule_evidence import ActorScope, Interval, record_digest
from .rule_policy import EquityPoint, EvaluationInput, PolicyScope
from .types import (
    Confidence,
    Contract,
    Currency,
    Digest,
    ExactDecimal,
    Fence,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
)

Units = Literal["lots", "contracts"]
Feed = Literal["registry", "reconciliation"]
PositionSide = Literal["long", "short"]


class IntegrationTrust(Contract):
    actors: tuple[ActorScope, ...]
    manifests: tuple[Digest, ...]
    authorities: tuple[Digest, ...]
    registry_actor: Identifier
    reconciliation_actor: Identifier
    checkpoint_actor: Identifier
    archive_scope: Digest

    @model_validator(mode="after")
    def distinct_feeds(self) -> Self:
        if len({self.registry_actor, self.reconciliation_actor, self.checkpoint_actor}) != 3:
            raise ValueError("Independent fixture evidence feed identities required")
        return self


class Enrollment(Contract):
    scope: PolicyScope
    registry_profile_digest: Digest
    venue: Identifier
    units: Units
    legacy_rule: FirmRule
    legacy_binding: FirmBinding
    watcher_sources: Annotated[tuple[Digest, ...], Field(max_length=100)]
    effective: Interval
    equity_age_seconds: Annotated[int, Field(gt=0, le=86400)]
    predecessor: Digest | None

    @model_validator(mode="after")
    def exact_binding(self) -> Self:
        if (
            self.legacy_rule.source.verification != "synthetic"
            or self.legacy_binding.rule_digest != record_digest(self.legacy_rule)
            or self.legacy_binding.account != self.scope.binding.account
            or self.legacy_binding.currency != self.scope.binding.scope.currency
            or self.legacy_binding.currency != self.legacy_rule.currency
            or self.legacy_binding.scope != self.legacy_rule.scope
            or self.legacy_binding.opened_at < self.scope.binding.purchased_at
            or len(set(self.watcher_sources)) != len(self.watcher_sources)
        ):
            raise ValueError("Policy and legacy enrollment must represent the same offline account")
        return self


class EquityEvent(Contract):
    feed: Identifier
    session: SessionIdentity
    event_id: Identifier
    observation: EquityPoint
    predecessor: Digest | None
    boundary_at: UtcTime | None
    boundary_id: Digest | None

    @model_validator(mode="after")
    def scoped_event(self) -> Self:
        if self.session.account != self.observation.scope.binding.account:
            raise ValueError("Checkpoint event session belongs to another account")
        if (self.boundary_at is None) != (self.boundary_id is None) or (
            self.boundary_at is not None and self.boundary_at != self.observation.event_at
        ):
            raise ValueError("Boundary evidence must match exact event time")
        return self


class DrawdownState(Contract):
    rule_key: Digest
    day_start: UtcTime | None
    anchor_boundary: Digest
    anchor: ExactDecimal
    marked: ExactDecimal
    allowance: NonnegativeDecimal
    loss: NonnegativeDecimal
    equality_breaches: bool
    breached_at: UtcTime | None


class Checkpoint(Contract):
    enrollment_digest: Digest
    policy_digest: Digest
    effective: Interval
    policy_approval_digest: Digest
    predecessor: Digest | None
    event_digest: Digest
    opening_digest: Digest
    opening_balance: ExactDecimal
    latest: EquityEvent
    known_at: UtcTime
    latched: bool
    next_boundary_before: UtcTime | None
    policies: tuple[DrawdownState, ...]
    legacy_daily: DrawdownState | None
    legacy_overall: DrawdownState | None


class ExposureMember(Contract):
    obligation: Identifier
    kind: Literal["position", "reservation"]
    group: Identifier
    instrument_id: Identifier
    side: PositionSide
    quantity: PositiveDecimal
    risk: NonnegativeDecimal
    origin_intent: Identifier | None = None


class ExposureFeed(Contract):
    feed: Feed
    authority: Identifier
    scope: PolicyScope
    session: SessionIdentity
    venue: Identifier
    currency: Currency
    units: Units
    sequence: Fence
    as_of: UtcTime
    received_at: UtcTime
    expires_at: UtcTime
    members: Annotated[tuple[ExposureMember, ...], Field(max_length=400)]
    complete: bool
    day_boundary: UtcTime | None = None
    day_loss_charged: NonnegativeDecimal | None = None

    @model_validator(mode="after")
    def checked_membership(self) -> Self:
        if (
            self.session.account != self.scope.binding.account
            or not self.as_of <= self.received_at < self.expires_at
            or self.currency != self.scope.binding.scope.currency
            or (self.day_boundary is None) != (self.day_loss_charged is None)
            or len({m.obligation for m in self.members}) != len(self.members)
            or (
                self.units == "contracts"
                and any(m.quantity != m.quantity.to_integral_value() for m in self.members)
            )
        ):
            raise ValueError("Invalid exposure snapshot scope or membership")
        return self


class StrategyProfile(Contract):
    scope: PolicyScope
    strategy: StrategyIdentity
    venue: Identifier
    instrument_digest: Digest
    config_digest: Digest
    group: Identifier
    currency: Currency
    units: Units
    quantity: PositiveDecimal
    stress_drawdown_cash: NonnegativeDecimal
    historical_drawdowns_cash: Annotated[
        tuple[NonnegativeDecimal, ...], Field(min_length=1, max_length=128)
    ]
    confidence: Confidence
    per_order_loss_bound: PositiveDecimal
    margin_required: PositiveDecimal
    fee_per_unit_bound: NonnegativeDecimal
    slippage_bound: NonnegativeDecimal
    valid: Interval
    provenance: Literal["synthetic_validated_fixture"]

    @model_validator(mode="after")
    def scoped_discrete_profile(self) -> Self:
        if self.currency != self.scope.binding.scope.currency or (
            self.units == "contracts" and self.quantity != self.quantity.to_integral_value()
        ):
            raise ValueError("Profile requires exact currency and quantity units")
        if self.stress_drawdown_cash < max(self.historical_drawdowns_cash):
            raise ValueError("Stress fixture cannot understate its sample maximum")
        return self


class CompatibilityResult(Contract):
    outcome: Literal["accept", "resize", "reject", "unknown"]
    reason: Identifier
    selected_profile: Digest | None
    quantity: PositiveDecimal | None
    stressed_drawdown: NonnegativeDecimal | None
    current_headroom: NonnegativeDecimal
    per_order_stop_risk: NonnegativeDecimal | None
    expires_at: UtcTime | None
    authorizes_dispatch: Literal[False]


class EvidenceFrame(Contract):
    facts: EvaluationInput
    instrument_digest: Digest
    session: SessionIdentity
    expires_at: UtcTime

    @model_validator(mode="after")
    def no_unverified_event_or_membership(self) -> Self:
        if (
            self.facts.scope.binding.account != self.session.account
            or self.facts.equity
            or self.facts.exposures
            or self.facts.known_at >= self.expires_at
            or any(
                f.received_at > self.facts.known_at
                for facts in (
                    self.facts.measurements,
                    self.facts.behaviors,
                    self.facts.cycles,
                    self.facts.news,
                )
                for f in facts
            )
        ):
            raise ValueError("Facts must be causal and contain neither replay nor caller exposure")
        return self


class PolicyAdmission(Contract):
    request: RiskRequest
    enrollment: Digest
    policy: Digest
    checkpoint: Digest
    registry: Digest
    reconciliation: Digest
    frame: Digest
    profiles: Annotated[tuple[Digest, ...], Field(min_length=1, max_length=25)]
    desired_quantity: PositiveDecimal
    group: Identifier

    @model_validator(mode="after")
    def bounded_admission(self) -> Self:
        if self.request.observations or len(set(self.profiles)) != len(self.profiles):
            raise ValueError(
                "Integrated admission requires checkpoint evidence and distinct profiles"
            )
        return self


class AdmissionProof(Contract):
    request_digest: Digest
    policy: Digest
    policy_approval: Digest
    legacy_approval: Digest
    checkpoint: Digest
    equity_event: Digest
    registry: Digest
    reconciliation: Digest
    frame: Digest
    assessment: Digest
    selected_profile: Digest
    session: SessionIdentity
    expires_at: UtcTime
    authorizes_dispatch: Literal[False]


class HoldReset(Contract):
    enrollment_digest: Digest
    checkpoint_digest: Digest
    previous_hold_digest: Digest
    reason: Identifier


class ProtectiveRequest(Contract):
    session: SessionIdentity
    enrollment_digest: Digest
    registry_digest: Digest
    reconciliation_digest: Digest
    obligation: Identifier
    action: Literal["cancel", "reduce"]
    reduce_by: NonnegativeDecimal
    request_id: Identifier

    @model_validator(mode="after")
    def exact_direction(self) -> Self:
        if (self.action == "cancel") != (self.reduce_by == 0):
            raise ValueError("Cancel and reduce have different quantity semantics")
        return self


class RejectionEntry(Contract):
    reason: Identifier
    at: UtcTime
    fingerprint: Digest


class RejectionArchive(Contract):
    scope: Digest
    predecessor: Digest | None
    entries: Annotated[tuple[RejectionEntry, ...], Field(min_length=1, max_length=4096)]
    exported_at: UtcTime
    redacted: Literal[True]
