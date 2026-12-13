"""Scoped offline Guardian evidence, state, controls and protective records."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .identity import SessionIdentity
from .policy_integration import PositionSide
from .rule_policy import PolicyScope
from .types import (
    Contract,
    Digest,
    Fence,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
)

GuardianMode = Literal["healthy", "hold", "breach", "kill", "recovery"]
ProtectiveKind = Literal["cancel", "reduce"]
ReceiptKind = Literal["applied", "partial", "unknown"]


class GuardianPolicy(Contract):
    scope: PolicyScope
    enrollment: Digest
    predecessor: Digest | None
    valid_until: UtcTime
    max_evidence_age_seconds: Annotated[int, Field(ge=1, le=300)]
    minimum_free_margin: NonnegativeDecimal
    drawdown_buffer: NonnegativeDecimal
    protection: Annotated[tuple[ProtectiveKind, ...], Field(max_length=2)]

    @model_validator(mode="after")
    def explicit_offline_policy(self) -> Self:
        if self.scope.binding.account.environment != "offline" or len(set(self.protection)) != len(
            self.protection
        ):
            raise ValueError("Expected distinct offline Guardian actions")
        return self


class GuardianQuote(Contract):
    instrument: Identifier
    observed_at: UtcTime
    expires_at: UtcTime
    bid: PositiveDecimal
    ask: PositiveDecimal

    @model_validator(mode="after")
    def valid_quote(self) -> Self:
        if self.ask < self.bid or self.expires_at <= self.observed_at:
            raise ValueError("Invalid quoted spread or lifetime")
        return self


class GuardianObservation(Contract):
    session: SessionIdentity
    feed: Identifier
    sequence: Fence
    predecessor: Digest | None
    event_at: UtcTime
    received_at: UtcTime
    expires_at: UtcTime
    checkpoint: Digest
    registry: Digest
    reconciliation: Digest
    connected: bool
    available_margin: NonnegativeDecimal | None
    quotes: Annotated[tuple[GuardianQuote, ...], Field(max_length=128)]

    @model_validator(mode="after")
    def exact_observation(self) -> Self:
        if (
            self.session.account.environment != "offline"
            or not self.event_at <= self.received_at < self.expires_at
            or len({q.instrument for q in self.quotes}) != len(self.quotes)
            or any(q.observed_at > self.received_at for q in self.quotes)
        ):
            raise ValueError("Unscoped, noncausal or duplicate Guardian evidence")
        return self


class GuardianState(Contract):
    session: SessionIdentity
    revision: Fence
    predecessor: Digest | None
    policy: Digest
    observation: Digest | None
    at: UtcTime
    valid_until: UtcTime
    shared_until: UtcTime
    mode: GuardianMode
    reason: Identifier
    evidence: Digest
    latch: Digest | None
    latched_at: UtcTime | None


class GuardianControl(Contract):
    session: SessionIdentity
    expected_state: Digest | None
    action: Literal["kill", "reset"]
    reason: Identifier


class GuardianProtection(Contract):
    session: SessionIdentity
    policy: Digest
    registry: Digest
    reconciliation: Digest
    request_id: Identifier
    obligation: Identifier
    target_id: Identifier
    side: PositionSide
    action: ProtectiveKind
    reduce_by: NonnegativeDecimal
    expires_at: UtcTime

    @model_validator(mode="after")
    def strictly_reducing(self) -> Self:
        if self.session.account.environment != "offline" or (self.action == "cancel") != (
            self.reduce_by == 0
        ):
            raise ValueError("Expected an offline cancel or an exact reduction")
        return self


class GuardianProtectiveIntent(Contract):
    request: GuardianProtection
    opening_quantity: PositiveDecimal
    quote_instrument: Identifier
    approval: Digest
    authorized_at: UtcTime
    expires_at: UtcTime
    adapter: Literal["synthetic_fixture"]


class GuardianReceipt(Contract):
    intent: Digest
    session: SessionIdentity
    target_id: Identifier
    outcome: ReceiptKind
    reduced_by: NonnegativeDecimal
    canceled: bool
    at: UtcTime

    @model_validator(mode="after")
    def coherent_effect(self) -> Self:
        if self.outcome == "unknown" and (self.reduced_by != 0 or self.canceled):
            raise ValueError("Unknown acknowledgement cannot certify an effect")
        return self


class GuardianResolution(Contract):
    intent: Digest
    receipt: GuardianReceipt
    registry: Digest
    reconciliation: Digest
