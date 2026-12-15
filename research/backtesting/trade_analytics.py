"""Descriptive close-fragment attribution, expressed exactly as Fractions."""

from collections import defaultdict
from fractions import Fraction


def summarize(account):
    """Summarize close fragments; open entry fees are excluded from closed net."""
    groups = defaultdict(lambda: {"gross": Fraction(0), "net": Fraction(0), "count": 0})
    net = Fraction(0)
    details = []
    for (
        symbol,
        opened,
        closed,
        quantity,
        gross,
        exit_fee,
        mae,
        mfe,
        entry_fee,
        swap,
        risk,
    ) in account.trades:
        value = gross - exit_fee - entry_fee - swap
        net += value
        group = groups[symbol]
        group["gross"] += gross
        group["net"] += value
        group["count"] += 1
        elapsed = closed - opened
        seconds = Fraction(elapsed.days * 86400 + elapsed.seconds) + Fraction(
            elapsed.microseconds, 1000000
        )
        details.append(
            {
                "symbol": symbol,
                "quantity": quantity,
                "opened": opened,
                "closed": closed,
                "gross": gross,
                "net": value,
                "entry_commission": entry_fee,
                "exit_commission": exit_fee,
                "swap": swap,
                "risk_multiple": value / risk if risk else None,
                "duration_seconds": seconds,
                "mae": mae,
                "mfe": mfe,
            }
        )
    return {"closed_net": net, "by_instrument": dict(groups), "fragments": details}


def portfolio(accounts):
    return {name: summarize(account) for name, account in sorted(accounts.items())}
