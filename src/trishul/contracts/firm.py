"""Versioned firm policy and account-scoped replay evidence."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .identity import AccountIdentity
from .types import (
    Contract,
    Currency,
    Digest,
    ExactDecimal,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
)

Basis = Literal["balance", "equity"]
HighWater = Literal["static", "intraday_trailing", "end_of_day_trailing"]


class FirmScope(Contract):
    firm_id: Identifier
    program_id: Identifier
    phase_id: Identifier


class RuleSource(Contract):
    reference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
    ]
    digest: Digest
    verification: Literal["synthetic", "unverified", "verified"]


class DrawdownLimit(Contract):
    basis: Basis
    high_water: HighWater
    unit: Literal["amount", "fraction"]
    threshold: PositiveDecimal
    equality: Literal["breach_on_equal", "breach_above"]

    @model_validator(mode="after")
    def fraction_range(self) -> Self:
        if self.unit == "fraction" and self.threshold > 1:
            raise ValueError("Fractional drawdown must be at most one")
        return self


class ResetSchedule(Contract):
    zone: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    tzdata_version: Identifier
    hour: Annotated[int, Field(ge=0, le=23)]
    minute: Annotated[int, Field(ge=0, le=59)]
    fold: Literal["first", "second", "reject"]
    gap: Literal["reject"]


class FirmRule(Contract):
    scope: FirmScope
    revision: Identifier
    source: RuleSource
    effective_from: UtcTime
    effective_until: UtcTime | None
    currency: Currency
    daily: DrawdownLimit | None
    overall: DrawdownLimit | None
    reset: ResetSchedule
    cash_flows: Literal["include", "neutralize"]
    fees: Literal["gross", "net"]
    max_age_seconds: Annotated[int, Field(gt=0)]

    @model_validator(mode="after")
    def supported_policy(self) -> Self:
        if self.effective_until is not None and self.effective_until <= self.effective_from:
            raise ValueError("Effective interval must have positive duration")
        if self.daily is None and self.overall is None:
            raise ValueError("At least one drawdown limit is required")
        if self.daily is not None and self.daily.high_water == "end_of_day_trailing":
            raise ValueError("Daily end-of-day trailing is unsupported")
        return self


class FirmBinding(Contract):
    account: AccountIdentity
    scope: FirmScope
    currency: Currency
    rule_digest: Digest
    opened_at: UtcTime


class FirmObservation(Contract):
    binding: FirmBinding
    sequence: Annotated[int, Field(gt=0)]
    event_at: UtcTime
    received_at: UtcTime
    gross_balance: ExactDecimal | None
    floating_pnl: ExactDecimal | None
    cumulative_cash_flow: ExactDecimal | None
    cumulative_fees: NonnegativeDecimal | None

    @model_validator(mode="after")
    def causal_receipt(self) -> Self:
        if self.received_at < self.event_at:
            raise ValueError("Receipt precedes observation")
        return self
