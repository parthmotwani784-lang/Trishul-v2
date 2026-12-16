"""Reproducible, strictly synthetic V5 research and offline-runtime demonstration."""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.parquet as pq
from economic_simulator import AccountConfig, Instrument
from pipeline_v5 import screen_batch, simulate_strategy, validate_strategy
from research_factory import Bar, Dataset, ParquetResearchView
from strategy_v5 import CandidateRegistry, calibrated_candidate, rule_candidates
from trade_analytics import portfolio
from validation_registry import ValidationRegistry


def run():
    start = datetime(2026, 1, 5, 12, tzinfo=UTC)
    prices = (2000, 2001, 2002, 2003, 2000, 1999, 1998, 1997,
              1999, 2001, 2003, 2004)
    bars = tuple(Bar(event_at=start + timedelta(minutes=i),
                     available_at=start + timedelta(minutes=i),
                     open=D(value), high=D(value), low=D(value), close=D(value))
                 for i, value in enumerate(prices))
    dataset = Dataset(version="synthetic-v5", instrument="XAUUSD", timeframe="M1",
                      partition="research", start=start,
                      end=start + timedelta(minutes=len(bars)),
                      availability_cutoff=start + timedelta(minutes=len(bars)),
                      lineage="in_memory_fixture")
    instrument = Instrument("XAUUSD", "USD", D(100), D("0.01"), D(1), "USD",
                            D("0.01"), D("0.1"), D("0.01"), D(10), D("0.01"),
                            time(0), time(23, 59), time(23))
    accounts = (AccountConfig("synthetic_a", "USD", D(10000), D(100), D(250)),
                AccountConfig("synthetic_b", "USD", D(8000), D(80), D(200)))
    with TemporaryDirectory() as temporary:
        path = Path(temporary) / "research.parquet"
        pq.write_table(pa.Table.from_pylist([b.model_dump() for b in bars]), path)
        viewed = tuple(b for batch in ParquetResearchView(path, max_rows=32).bars(
            dataset, batch_size=4) for b in batch)
        rule = tuple(rule_candidates(name="synthetic_rule", instrument="XAUUSD",
                                     timeframe="M1", modes=("momentum", "mean_reversion"),
                                     periods=(2,)))
        calibrated = calibrated_candidate(dataset, viewed[:6], name="synthetic_calibrated")
        registry = CandidateRegistry()
        for strategy in (*rule, calibrated):
            registry.add(strategy)
        screen = screen_batch(registry.records.values(), viewed, cost_per_side=D("0.1"))
        for result in screen:
            if result["status"] != "screened":
                registry.reject(result["strategy"], ",".join(result["reasons"]))
        simulations = {}
        for strategy in rule:
            sim, signals = simulate_strategy(strategy, viewed, instrument, accounts,
                                              spread=D("0.1"), portfolio_limit=D(1000),
                                              max_fill=D("0.1"))
            simulations[strategy.identity] = {
                "actions": [s.action for s in signals],
                "closed_net": {name: str(report["closed_net"])
                               for name, report in portfolio(sim.accounts).items()},
                "liability": str(sum(sim.liabilities(a) for a in sim.accounts.values())),
            }
        validation = validate_strategy(rule[0], viewed[:6], viewed[6:], cost=D("0.1"))
        ledger = ValidationRegistry(Path(temporary) / "validation.sqlite")
        source = b"sealed synthetic holdout bytes"
        holdout = ledger.register_dataset(
            ledger.holdout_manifest("v5-fixture", "synthetic", source),
            "holdout", source_bytes=source)
        changed_manifest = ledger.register_dataset(
            ledger.holdout_manifest("renamed-v5-fixture", "synthetic", source),
            "holdout", source_bytes=source)
        identity = ledger.register_strategy(rule[0].configuration_digest.encode())
        denied = False
        try:
            ledger.view(holdout, consumer="vishnu")
        except PermissionError:
            denied = True
        ledger.begin_holdout(holdout, identity)
        repeat_denied = False
        try:
            ValidationRegistry(ledger.path).begin_holdout(changed_manifest, identity)
        except PermissionError:
            repeat_denied = True
        if not denied or not repeat_denied:
            raise AssertionError("synthetic holdout boundary failed")
    return {"candidate_ids": list(registry.records), "screen": screen,
            "research_feedback": registry.feedback, "simulations": simulations,
            "validation_digest": validation[1], "holdout_denied": denied,
            "renamed_repeat_denied": repeat_denied,
            "eligibility": "awaiting_independent_review"}


if __name__ == "__main__":
    import json

    print(json.dumps(run(), sort_keys=True, default=str))
