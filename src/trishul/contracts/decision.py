"""Decision inputs and outcomes, without a prediction or risk policy."""

from datetime import datetime
from typing import Literal, Self

from pydantic import model_validator

from .identity import AccountIdentity, AccountSnapshot, SessionIdentity, StrategyIdentity
from .market import InstrumentSpec
from .types import (
    Confidence,
    Contract,
    DenialReason,
    Digest,
    Environment,
    ExactDecimal,
    Freshness,
    Identifier,
    PositiveDecimal,
    Side,
    UtcTime,
    classify_window,
)


class TradeSignal(Contract):
    kind: Literal["trade_signal"]
    signal_id: Identifier
    environment: Environment
    strategy: StrategyIdentity
    instrument_id: Identifier
    side: Side
    observed_at: UtcTime
    expires_at: UtcTime

    @model_validator(mode="after")
    def valid_window(self) -> Self:
        if self.expires_at <= self.observed_at:
            raise ValueError("Signal expiry must be after observation")
        return self

    def freshness_at(self, at: datetime) -> Freshness:
        return classify_window(self.observed_at, self.expires_at, at)


class Prediction(Contract):
    kind: Literal["prediction"]
    prediction_id: Identifier
    environment: Environment
    model_digest: Digest
    feature_digest: Digest
    instrument_id: Identifier
    target_id: Identifier
    produced_at: UtcTime
    horizon_end: UtcTime
    expires_at: UtcTime
    estimate: ExactDecimal | None
    confidence: Confidence | None

    @model_validator(mode="after")
    def coherent_prediction(self) -> Self:
        if not self.produced_at < self.expires_at <= self.horizon_end:
            raise ValueError(
                "Prediction expiry must follow production and precede or equal horizon"
            )
        if self.estimate is None and self.confidence is not None:
            raise ValueError("A missing estimate cannot have confidence")
        return self

    def freshness_at(self, at: datetime) -> Freshness:
        freshness = classify_window(self.produced_at, self.expires_at, at)
        return "unknown" if self.estimate is None or self.confidence is None else freshness


class RiskDecision(Contract):
    kind: Literal["risk_decision"]
    decision_id: Identifier
    account: AccountIdentity
    session: SessionIdentity | None
    signal: TradeSignal
    snapshot: AccountSnapshot | None
    instrument: InstrumentSpec | None
    rule_digest: Digest | None
    decided_at: UtcTime
    expires_at: UtcTime
    outcome: Literal["approved", "denied"]
    reason: DenialReason | None
    approved_quantity: PositiveDecimal | None

    @model_validator(mode="after")
    def coherent_decision(self) -> Self:
        if self.expires_at <= self.decided_at:
            raise ValueError("Decision expiry must follow the decision time")
        if self.signal.environment != self.account.environment:
            raise ValueError("Signal and decision environment must match")
        if self.session is not None and self.session.account != self.account:
            raise ValueError("Decision session belongs to a different account")
        if self.snapshot is not None and self.snapshot.account != self.account:
            raise ValueError("Decision snapshot belongs to a different account")
        if (
            self.instrument is not None
            and self.instrument.instrument_id != self.signal.instrument_id
        ):
            raise ValueError("Decision and signal instrument must match")

        if self.outcome == "denied":
            if self.reason is None or self.approved_quantity is not None:
                raise ValueError("Denial needs a reason and cannot approve quantity")
            return self

        if self.approved_quantity is None or self.reason is not None:
            raise ValueError("Approval needs positive quantity and no denial reason")
        if (
            self.session is None
            or self.snapshot is None
            or self.instrument is None
            or self.rule_digest is None
        ):
            raise ValueError("Approval requires session, snapshot, instrument and rule evidence")
        if self.snapshot.session != self.session:
            raise ValueError("Approval requires the same fenced session as its snapshot")
        if self.instrument.valuation_account != self.account:
            raise ValueError("Approval requires instrument valuation scoped to its account")
        evidence = (self.signal, self.snapshot, self.instrument)
        if any(item.freshness_at(self.decided_at) != "fresh" for item in evidence):
            raise ValueError("Approval requires complete, fresh evidence")
        if self.instrument.tick_value_currency != self.snapshot.currency:
            raise ValueError("Approval requires tick value in the account currency")
        if self.expires_at > min(item.expires_at for item in evidence):
            raise ValueError("Approval cannot outlive its evidence")
        return self


class GuardianState(Contract):
    kind: Literal["guardian_state"]
    guardian_state_id: Identifier
    account: AccountIdentity
    session: SessionIdentity | None
    rule_digest: Digest | None
    observed_at: UtcTime
    expires_at: UtcTime
    state: Literal["clear", "blocked", "unknown"]
    kill_latched: bool | None
    reason: DenialReason | None

    @model_validator(mode="after")
    def coherent_guardian(self) -> Self:
        if self.expires_at <= self.observed_at:
            raise ValueError("Guardian expiry must follow observation")
        if self.session is not None and self.session.account != self.account:
            raise ValueError("Guardian session belongs to a different account")
        if self.state == "clear":
            if (
                self.kill_latched is not False
                or self.reason is not None
                or self.session is None
                or self.rule_digest is None
            ):
                raise ValueError("Clear state requires known unlatched, scoped rule evidence")
        elif self.reason is None:
            raise ValueError("Blocked or unknown guardian state requires a reason")
        return self
