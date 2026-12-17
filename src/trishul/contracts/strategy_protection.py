"""Additive offline strategy protection evidence; never an execution authorization."""

from typing import Literal, Self

from pydantic import Field, model_validator

from .decision import TradeSignal
from .identity import AccountIdentity
from .types import Contract, Digest, PositiveDecimal, UtcTime


class StrategyProtection(Contract):
    """Exact source proposal bound to an account-scoped, immutable signal."""

    kind: Literal["strategy_protection"]
    account: AccountIdentity
    signal: TradeSignal
    source_sequence: int = Field(gt=0, le=2**63 - 1)
    source_at: UtcTime
    feature_digest: Digest
    reference_price: PositiveDecimal
    stop: PositiveDecimal
    take: PositiveDecimal
    quantity_numerator: int = Field(gt=0, le=2**63 - 1)
    quantity_denominator: int = Field(gt=0, le=2**63 - 1)

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if self.account.environment != "offline" or self.signal.environment != "offline":
            raise ValueError("Offline evidence only")
        if self.source_at > self.signal.observed_at:
            raise ValueError("Source event cannot follow signal availability")
        if self.signal.side == "buy":
            valid = self.stop < self.reference_price < self.take
        else:
            valid = self.take < self.reference_price < self.stop
        if not valid:
            raise ValueError("Protective prices must bracket the reference price")
        return self
