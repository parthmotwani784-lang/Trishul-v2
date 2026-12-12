"""Additional offline risk inputs. Phase 2 wire records keep their accepted schemas."""

from typing import Literal, Self

from pydantic import model_validator

from .decision import TradeSignal
from .firm import FirmBinding, FirmObservation, FirmRule
from .identity import AccountSnapshot, SessionIdentity, StrategyIdentity
from .market import InstrumentSpec
from .types import (
    Contract,
    Currency,
    Digest,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
)


class CurrencyConversion(Contract):
    source_currency: Currency
    account_currency: Currency
    account_per_source: PositiveDecimal
    observed_at: UtcTime
    expires_at: UtcTime
    source_digest: Digest
    provenance: Literal["synthetic"]

    @model_validator(mode="after")
    def valid_conversion(self) -> Self:
        if self.source_currency == self.account_currency or self.expires_at <= self.observed_at:
            raise ValueError("Conversion requires distinct currencies and a valid window")
        return self


class SizingInputs(Contract):
    instrument: InstrumentSpec
    conversion: CurrencyConversion | None
    entry: PositiveDecimal
    stop: PositiveDecimal
    max_quantity: PositiveDecimal
    spread_buffer: NonnegativeDecimal
    slippage_buffer: NonnegativeDecimal
    round_trip_fee_per_lot: NonnegativeDecimal
    fixed_fee: NonnegativeDecimal
    observed_at: UtcTime
    expires_at: UtcTime
    source_digest: Digest
    provenance: Literal["synthetic"]

    @model_validator(mode="after")
    def valid_window(self) -> Self:
        if self.expires_at <= self.observed_at:
            raise ValueError("Sizing evidence requires a valid window")
        return self


class SyntheticApproval(Contract):
    approval_id: Identifier
    artifact_digest: Digest
    strategy: StrategyIdentity
    session: SessionIdentity
    rule_digest: Digest
    instrument_digest: Digest
    effective_from: UtcTime
    expires_at: UtcTime
    provenance: Literal["synthetic"]

    @model_validator(mode="after")
    def valid_window(self) -> Self:
        if self.expires_at <= self.effective_from:
            raise ValueError("Approval requires a valid window")
        return self


class RiskRequest(Contract):
    intent_id: Identifier
    session: SessionIdentity
    signal: TradeSignal
    snapshot: AccountSnapshot
    sizing: SizingInputs
    approval: SyntheticApproval
    rule: FirmRule
    binding: FirmBinding
    observations: tuple[FirmObservation, ...]
    risk_ceiling: PositiveDecimal
    requested_at: UtcTime
    expires_at: UtcTime

    @model_validator(mode="after")
    def valid_window(self) -> Self:
        if self.expires_at <= self.requested_at:
            raise ValueError("Request requires a valid window")
        return self


class BudgetConfig(Contract):
    session: SessionIdentity
    rule_digest: Digest
    currency: Currency
    account_revision: Identifier
    portfolio_id: Identifier
    portfolio_revision: Identifier
    account_limit: PositiveDecimal
    portfolio_limit: PositiveDecimal
