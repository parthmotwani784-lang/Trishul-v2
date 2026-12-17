"""Account-scoped synthetic feedback evidence for strategy recovery."""

from fractions import Fraction
from typing import Literal, Self

from pydantic import Field, model_validator

from .execution import ExecutionReport, OrderIntent
from .strategy_protection import StrategyProtection
from .types import Contract, Digest


class StrategyFeedback(Contract):
    """A sequenced fixture receipt; its digest alone does not authenticate a broker."""

    kind: Literal["strategy_feedback"]
    sequence: int = Field(gt=0, le=2**63 - 1)
    protection: StrategyProtection
    intent: OrderIntent
    report: ExecutionReport
    evidence_digest: Digest

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        signal = self.protection.signal
        report = self.report
        intent = self.intent
        report.validate_for(intent)
        if (
            report.session.account != self.protection.account
            or report.instrument_id != signal.instrument_id
            or report.side != signal.side
            or intent.signal_id != signal.signal_id
            or intent.strategy != signal.strategy
            or intent.purpose != "new_risk"
            or Fraction(intent.quantity)
            > Fraction(self.protection.quantity_numerator, self.protection.quantity_denominator)
            or report.status == "unknown"
            or report.broker_event_id is None
        ):
            raise ValueError("Confirmed account-scoped execution evidence required")
        return self
