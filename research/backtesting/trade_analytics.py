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


def lifecycle_summary(account):
    """Group partial close fragments by originating order and mark open equity."""
    closed_by_origin = defaultdict(list)
    for row in account.close_records:
        closed_by_origin[row.lifecycle_id].append(row)
    open_origins = {lot.source_order_id for lot in account.lots}
    completed = []
    partial = []
    for origin, rows in sorted(closed_by_origin.items()):
        net = sum((r.gross - r.entry_fee - r.exit_fee - r.swap for r in rows), Fraction(0))
        record = {"lifecycle_id": origin, "net": net,
                  "quantity_closed": sum((r.quantity for r in rows), Fraction(0)),
                  "fragments": len(rows),
                  "opened": min(r.opened for r in rows),
                  "closed": max(r.closed for r in rows)}
        (partial if origin in open_origins else completed).append(record)
    path = [value[2] for value in account.history]
    balance_path = [value[1] for value in account.history]

    def drawdown(values):
        peak = Fraction(account.config.starting_balance)
        largest = Fraction(0)
        for value in values:
            peak = max(peak, value)
            largest = max(largest, peak - value)
        return largest

    equity = path[-1] if path else Fraction(account.config.starting_balance)
    profits = [row["net"] for row in completed]
    gains = sum((v for v in profits if v > 0), Fraction(0))
    losses = -sum((v for v in profits if v < 0), Fraction(0))
    return {
        "complete_trades": tuple(completed),
        "partial_lifecycles": tuple(partial),
        "open_lifecycles": len(open_origins),
        "complete_trade_count": len(completed),
        "complete_trade_net": sum(profits, Fraction(0)),
        "profit_factor": gains / losses if losses else None,
        "equity": equity,
        "balance": account.balance,
        "unrealized": equity - account.balance,
        "marked_net": equity - Fraction(account.config.starting_balance),
        "max_equity_drawdown": drawdown(path),
        "max_balance_drawdown": drawdown(balance_path),
        "commission_total": account.commissions,
        "swap_total": account.swap,
    }
