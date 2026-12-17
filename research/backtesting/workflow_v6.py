"""Small deterministic V6 synthetic composition and feedback demonstration."""

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal as D

from economic_simulator import AccountConfig, Instrument
from pipeline_v6 import screen_composed, simulate_composed, validate_composed
from research_factory import Bar
from strategy_v6 import Component, executable_combinations, leaf
from trade_analytics import portfolio


def run():
    start = datetime(2026, 1, 5, 12, tzinfo=UTC)
    prices = (2000, 2001, 2002, 2003, 2000, 1999, 1998, 1997,
              1999, 2001, 2003, 2004)
    bars = tuple(Bar(event_at=start + timedelta(minutes=i),
                     available_at=start + timedelta(minutes=i),
                     open=D(price), high=D(price), low=D(price), close=D(price))
                 for i, price in enumerate(prices))
    components = (
        Component("above", "indicator", "close_above_mean"),
        Component("below", "indicator", "close_below_mean"),
    )
    base = next(executable_combinations(name="synthetic", instrument="XAUUSD",
                                        timeframe="M1", variants=(components,)))
    opposite = replace(base, name="synthetic_opposite", buy_when=leaf("below"),
                       sell_when=leaf("above"), exit_buy_when=leaf("above"),
                       exit_sell_when=leaf("below"))
    spec = Instrument("XAUUSD", "USD", D(100), D("0.01"), D(1), "USD",
                      D("0.01"), D("0.1"), D("0.01"), D(10), D("0.01"),
                      time(0), time(23, 59), time(23))
    accounts = (AccountConfig("synthetic_a", "USD", D(10000), D(100), D(250)),
                AccountConfig("synthetic_b", "USD", D(8000), D(80), D(200)))
    screen = screen_composed((base, opposite), bars, spec, accounts[0],
                             spread=D("0.1"), max_fill=D("0.1"), portfolio_limit=D(1000))
    histories = {}
    for item in (base, opposite):
        sim, rt, signals = simulate_composed(item, bars, spec, accounts,
                                             spread=D("0.1"), max_fill=D("0.1"),
                                             portfolio_limit=D(1000))
        histories[item.identity] = {
            "signals": [(s.account, s.action) for s in signals],
            "closed_net": {account: str(result["closed_net"])
                           for account, result in portfolio(sim.accounts).items()},
            "actual": {account: str(rt.states[item.identity, account].actual)
                       for account in sim.accounts},
            "liability": {account: str(sim.liabilities(state))
                          for account, state in sim.accounts.items()},
        }
    report, report_digest = validate_composed(
        base, bars[:6], bars[6:], spec, accounts[0], spread=D("0.1"),
        max_fill=D("0.1"), portfolio_limit=D(1000))
    return {"screen": screen, "histories": histories,
            "validation_digest": report_digest,
            "validation_report": report,
            "eligibility": "awaiting_independent_review"}


if __name__ == "__main__":
    import json

    print(json.dumps(run(), sort_keys=True, default=str))
