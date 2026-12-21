"""Offline sizing-policy experiments without reservation or execution authority."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import model_validator

from trishul.contracts.identity import AccountIdentity, StrategyIdentity
from trishul.contracts.risk import SizingInputs
from trishul.contracts.rule_evidence import Interval, ReviewApproval, record_digest
from trishul.contracts.rule_policy import PolicyScope
from trishul.contracts.types import (
    Contract,
    Currency,
    Digest,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
    utc_datetime,
)
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult
from trishul.risk_authority.sizing import SizingOutcome, size_position


class ExperimentalSizingPolicy(Contract):
    """Synthetic proposal for differential calculation; it does not grant authority."""

    policy_id: Identifier
    revision: Identifier
    account: AccountIdentity
    firm_scope_digest: Digest
    strategy: StrategyIdentity
    instrument_digest: Digest
    currency: Currency
    valid: Interval
    revoked_at: UtcTime | None
    max_quantity: PositiveDecimal
    min_stop_distance: PositiveDecimal
    max_stop_distance: PositiveDecimal
    max_fee_per_lot: NonnegativeDecimal
    max_fixed_fee: NonnegativeDecimal
    max_slippage_buffer: NonnegativeDecimal
    margin_per_lot: PositiveDecimal
    max_stress_loss: PositiveDecimal
    provenance: Literal["synthetic_fixture"]

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if self.account.environment != "offline":
            raise ValueError("experimental policy requires an offline account")
        if self.min_stop_distance > self.max_stop_distance:
            raise ValueError("minimum stop distance exceeds maximum")
        if self.revoked_at is not None and self.revoked_at < self.valid.start:
            raise ValueError("revocation precedes policy effective time")
        return self


def register_reviewed_policy(
    ledger: GuardianLedger,
    scope: PolicyScope,
    policy: ExperimentalSizingPolicy,
    approval: ReviewApproval,
    proposer: str,
) -> LedgerResult:
    """Store reviewed offline policy evidence through the existing review transaction."""
    policy = ExperimentalSizingPolicy.model_validate(policy)
    scope = PolicyScope.model_validate(scope)
    if (
        policy.account.environment != "offline"
        or scope.binding.account != policy.account
        or record_digest(scope) != policy.firm_scope_digest
    ):
        return LedgerResult("denied", "experimental_policy_scope_mismatch")
    return ledger._reviewed_record(policy, scope, approval, proposer)


def compare_quote_sizing(
    policy: ExperimentalSizingPolicy,
    account: AccountIdentity,
    firm_scope_digest: str,
    strategy: StrategyIdentity,
    sizing: SizingInputs,
    side: Literal["buy", "sell"],
    desired_quantity: Decimal,
    available_margin: Decimal,
    at: datetime,
) -> SizingOutcome:
    """Check candidate bounds and invoke the unchanged reference sizing calculation."""

    policy = ExperimentalSizingPolicy.model_validate(policy)
    sizing = SizingInputs.model_validate(sizing)
    at = utc_datetime(at)
    distance = sizing.entry - sizing.stop if side == "buy" else sizing.stop - sizing.entry
    if (
        policy.account.environment != "offline"
        or account != policy.account
        or firm_scope_digest != policy.firm_scope_digest
        or strategy != policy.strategy
        or sizing.instrument.valuation_account != account
        or record_digest(sizing.instrument) != policy.instrument_digest
        or not policy.valid.covers(at)
        or (policy.revoked_at is not None and at >= utc_datetime(policy.revoked_at))
        or not sizing.observed_at <= at < sizing.expires_at
        or not sizing.instrument.freshness_at(at) == "fresh"
        or not policy.min_stop_distance <= distance <= policy.max_stop_distance
        or not Decimal(0) < desired_quantity <= policy.max_quantity
        or sizing.max_quantity > policy.max_quantity
        or min(policy.max_fee_per_lot, policy.max_fixed_fee, policy.max_slippage_buffer) < 0
        or sizing.round_trip_fee_per_lot > policy.max_fee_per_lot
        or sizing.fixed_fee > policy.max_fixed_fee
        or sizing.slippage_buffer > policy.max_slippage_buffer
        or available_margin < desired_quantity * policy.margin_per_lot
    ):
        return SizingOutcome(None, "missing_metadata")
    if desired_quantity > sizing.max_quantity:
        return SizingOutcome(None, "headroom")
    exact_sizing = sizing.model_copy(update={"max_quantity": desired_quantity})
    outcome = size_position(exact_sizing, side, policy.currency, policy.max_stress_loss, at)
    if outcome.size is None or outcome.size.quantity != desired_quantity:
        return SizingOutcome(None, outcome.reason if outcome.size is None else "headroom")
    return outcome
