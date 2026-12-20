"""Offline sizing-policy experiments without reservation or execution authority."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from trishul.contracts.identity import AccountIdentity, StrategyIdentity
from trishul.contracts.risk import SizingInputs
from trishul.contracts.rule_evidence import Interval, record_digest
from trishul.contracts.types import (
    Contract,
    Currency,
    Digest,
    Identifier,
    PositiveDecimal,
    utc_datetime,
)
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
    revoked_at: datetime | None
    max_quantity: PositiveDecimal
    min_stop_distance: PositiveDecimal
    max_stop_distance: PositiveDecimal
    max_fee_per_lot: Decimal
    max_fixed_fee: Decimal
    max_slippage_buffer: Decimal
    margin_per_lot: PositiveDecimal
    max_stress_loss: PositiveDecimal
    provenance: Literal["synthetic_fixture"]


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
    outcome = size_position(sizing, side, policy.currency, policy.max_stress_loss, at)
    if outcome.size is None or outcome.size.quantity < desired_quantity:
        return SizingOutcome(None, outcome.reason if outcome.size is None else "headroom")
    return outcome
