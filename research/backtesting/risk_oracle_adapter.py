"""Read-only bridge to the accepted pure sizing calculation."""

from trishul.risk_authority.sizing import size_position


def accepted_sizing(inputs, side, account_currency, cash_cap, as_of):
    """Call the existing sizing oracle; no order or risk authority is created."""
    return size_position(inputs, side, account_currency, cash_cap, as_of)
