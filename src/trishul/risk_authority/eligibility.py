"""Deterministic identifiers and financial consistency checks for managed accounts."""

from datetime import datetime
from decimal import Context, localcontext
from hashlib import sha256

from ..contracts.decision import TradeSignal
from ..contracts.identity import AccountIdentity
from ..contracts.risk import RiskRequest
from ..contracts.types import canonical_bytes


def allocation_intent_id(signal: TradeSignal, account: AccountIdentity) -> str:
    # Reuse the original key even when a caller changes content under the signal ID.
    key = canonical_bytes(account) + signal.signal_id.encode("ascii")
    return "allocation-" + sha256(key).hexdigest()


def matches_firm_finances(request: RiskRequest, at: datetime) -> bool:
    # Replay has already validated contiguity, conflicting redeliveries and chronology.
    latest = max(
        (item for item in request.observations if item.received_at <= at),
        key=lambda item: item.sequence,
    )
    if (
        latest.gross_balance is None
        or latest.cumulative_fees is None
        or latest.floating_pnl is None
    ):
        return False
    # A broker-style balance includes external cash flows and is already net of fees.
    # Firm-neutralization affects drawdown, while the account snapshot reflects actual funds.
    with localcontext(Context(prec=512)):
        balance = latest.gross_balance - latest.cumulative_fees
        return (
            request.snapshot.balance == balance
            and request.snapshot.equity == balance + latest.floating_pnl
        )
