"""Pure account-currency loss math and conservative volume quantization."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from math import ceil, floor
from typing import Literal

from ..contracts.risk import SizingInputs
from ..contracts.types import Currency, Side, classify_window, exact_decimal, utc_datetime

# Ledger money uses an explicit candidate quantum of 10^-8 account currency units.
MONEY_SCALE = 100_000_000


@dataclass(frozen=True, slots=True)
class PositionSize:
    quantity: Decimal
    reserved_amount: Decimal


@dataclass(frozen=True, slots=True)
class SizingOutcome:
    size: PositionSize | None
    reason: Literal["clear", "missing_metadata", "missing_conversion", "invalid_stop", "headroom"]


def money_from_units(units: int) -> Decimal:
    with localcontext(Context(prec=512)):
        return exact_decimal(Decimal(units) / MONEY_SCALE)


def size_position(
    inputs: SizingInputs,
    side: Side,
    account_currency: Currency,
    cash_cap: Decimal,
    as_of: datetime,
    *,
    exclusive: bool = False,
) -> SizingOutcome:
    at = utc_datetime(as_of)
    metadata = SizingInputs.model_validate(inputs)
    instrument = metadata.instrument
    tick_size, tick_value = instrument.tick_size, instrument.tick_value
    step, minimum = instrument.quantity_step, instrument.minimum_quantity
    if (
        instrument.freshness_at(at) != "fresh"
        or classify_window(metadata.observed_at, metadata.expires_at, at) != "fresh"
        or tick_size is None
        or tick_value is None
        or step is None
        or minimum is None
        or metadata.max_quantity < minimum
    ):
        return SizingOutcome(None, "missing_metadata")
    if side == "buy":
        distance = Fraction(metadata.entry) - Fraction(metadata.stop)
    elif side == "sell":
        distance = Fraction(metadata.stop) - Fraction(metadata.entry)
    else:
        return SizingOutcome(None, "invalid_stop")
    if distance <= 0:
        return SizingOutcome(None, "invalid_stop")

    rate = Fraction(1)
    conversion = metadata.conversion
    if instrument.tick_value_currency != account_currency:
        if (
            conversion is None
            or instrument.tick_value_currency != instrument.quote_currency
            or conversion.source_currency != instrument.tick_value_currency
            or conversion.account_currency != account_currency
            or classify_window(conversion.observed_at, conversion.expires_at, at) != "fresh"
        ):
            return SizingOutcome(None, "missing_conversion")
        rate = Fraction(conversion.account_per_source)
    elif conversion is not None:
        return SizingOutcome(None, "missing_conversion")

    distance += Fraction(metadata.spread_buffer) + Fraction(metadata.slippage_buffer)
    loss_ticks = ceil(distance / Fraction(tick_size))
    per_lot = loss_ticks * Fraction(tick_value) * rate + Fraction(metadata.round_trip_fee_per_lot)
    cash_units = Fraction(exact_decimal(cash_cap)) * MONEY_SCALE
    max_units = ceil(cash_units) - 1 if exclusive else floor(cash_units)
    fixed = Fraction(metadata.fixed_fee)
    volume_step = Fraction(step)
    affordable = (Fraction(max_units, MONEY_SCALE) - fixed) / per_lot
    steps = floor(min(affordable, Fraction(metadata.max_quantity)) / volume_step)
    if steps <= 0 or steps * volume_step < Fraction(minimum):
        return SizingOutcome(None, "headroom")
    with localcontext(Context(prec=512)):
        quantity = exact_decimal(steps * step)
    cost_units = ceil((steps * volume_step * per_lot + fixed) * MONEY_SCALE)
    return SizingOutcome(PositionSize(quantity, money_from_units(cost_units)), "clear")
