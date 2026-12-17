"""Small deterministic end-to-end research demonstration, with explicit mock authority."""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from economic_simulator import AccountConfig, Instrument, Order, Quote, Simulation
from research_factory import (
    Dataset,
    ParquetResearchView,
    Registry,
    combinations,
    discover_mock,
    features,
    screen,
)
from validation_registry import ValidationRegistry


def run():
    now = datetime(2026, 1, 5, 12, tzinfo=UTC)
    dataset = Dataset(
        version="v1",
        instrument="XAUUSD",
        timeframe="M1",
        partition="research",
        start=now,
        end=now + timedelta(minutes=5),
        availability_cutoff=now + timedelta(minutes=5),
        lineage="synthetic",
    )
    from research_factory import Bar

    bars = [
        Bar(
            event_at=now + timedelta(minutes=i),
            available_at=now + timedelta(minutes=i),
            open=Decimal(2000 + i),
            high=Decimal(2000 + i),
            low=Decimal(2000 + i),
            close=Decimal(2000 + i),
        )
        for i in range(3)
    ]
    import pyarrow as pa
    import pyarrow.parquet as pq

    with TemporaryDirectory() as directory:
        path = Path(directory) / "research.parquet"
        pq.write_table(pa.Table.from_pylist([bar.model_dump() for bar in bars]), path)
        view = ParquetResearchView(path, max_rows=10)
        streamed = [bar for batch in view.bars(dataset, batch_size=2) for bar in batch]
    calculated = list(features(streamed, period=2))
    rule = next(
        combinations(
            {"screen_model": ("buy_hold",)},
            instrument="XAUUSD",
            timeframe="M1",
            compatible=lambda _: True,
        )
    )
    data_candidate = discover_mock(dataset, bars)
    registry = Registry()
    registry.add(rule, dataset)
    registry.add(data_candidate, dataset)
    screened = screen(
        rule,
        tuple(bar.close for bar in bars),
        cost=Decimal("0.001"),
        minimum_return=Decimal(0),
        minimum_trades=1,
    )
    rejected = screen(
        rule,
        tuple(bar.close for bar in bars),
        cost=Decimal("0.1"),
        minimum_return=Decimal(0),
        minimum_trades=1,
    )
    deferred = screen(
        data_candidate,
        tuple(bar.close for bar in bars),
        cost=Decimal(0),
        minimum_return=Decimal(0),
        minimum_trades=1,
    )
    spec = Instrument(
        "XAUUSD",
        "USD",
        Decimal(100),
        Decimal("0.01"),
        Decimal(1),
        "USD",
        Decimal("0.01"),
        Decimal("0.1"),
        Decimal("0.01"),
        Decimal(10),
        Decimal("0.01"),
        time(0),
        time(23, 59),
        time(23),
    )
    account = AccountConfig("synthetic", "USD", Decimal(10000), Decimal(100), Decimal(200))
    simulation = Simulation((spec,), (account,), Decimal(200), lambda *_: "allow")
    first = Quote(
        "XAUUSD",
        now,
        now,
        Decimal(2000),
        Decimal("2000.1"),
        Decimal(1),
        now,
        now + timedelta(hours=1),
    )
    simulation.on_quote(first, max_fill=Decimal("0.1"))
    invalid = Order(
        "invalid",
        "synthetic",
        "XAUUSD",
        "buy",
        Decimal("0.015"),
        "market",
        now,
        now + timedelta(minutes=5),
        Decimal(0),
        stop_loss=Decimal(1990),
    )
    try:
        simulation.offer(invalid)
    except ValueError:
        financial_failure = "invalid_volume"
    approved = Order(
        "entry",
        "synthetic",
        "XAUUSD",
        "buy",
        Decimal("0.1"),
        "market",
        now,
        now + timedelta(minutes=5),
        Decimal(0),
        stop_loss=Decimal(1990),
    )
    simulation.offer(approved)
    later = now + timedelta(minutes=1)
    simulation.on_quote(
        Quote(
            "XAUUSD",
            later,
            later,
            Decimal(2001),
            Decimal("2001.1"),
            Decimal(1),
            now,
            now + timedelta(hours=1),
        ),
        max_fill=Decimal("0.1"),
    )
    from contracts_v2 import MockPolicy
    from trade_analytics import summarize

    unknown = MockPolicy().evaluate(
        account="synthetic", instrument="XAUUSD", as_of=later, exposure=Decimal(0)
    )
    simulation.offer(
        Order(
            "exit",
            "synthetic",
            "XAUUSD",
            "sell",
            Decimal("0.1"),
            "close",
            later,
            later + timedelta(minutes=5),
            Decimal(0),
        )
    )
    final = now + timedelta(minutes=2)
    simulation.on_quote(
        Quote(
            "XAUUSD",
            final,
            final,
            Decimal("2002"),
            Decimal("2002.1"),
            Decimal(1),
            now,
            now + timedelta(hours=1),
        ),
        max_fill=Decimal("0.1"),
    )
    result = summarize(simulation.accounts["synthetic"])
    assert unknown.status == "unknown" and result["fragments"]
    with TemporaryDirectory() as tmp:
        ledger = ValidationRegistry(Path(tmp) / "validation.sqlite")
        source = b"synthetic sealed data"
        holdout = ledger.register_dataset(
            ledger.holdout_manifest("v4-fixture", "synthetic", source),
            "holdout", source_bytes=source)
        strategy = ledger.register_strategy(rule.model_dump_json().encode())
        try:
            ledger.view(holdout, consumer="vishnu")
        except PermissionError:
            denied = True
        attempt = ledger.begin_holdout(holdout, strategy)
        ledger.finish(attempt, b"completed synthetic validation")
        try:
            ledger.begin_holdout(holdout, strategy)
        except PermissionError:
            repeat_denied = True
    state = simulation.accounts["synthetic"]
    assert screened["status"] == "screened" and rejected["status"] == "rejected"
    assert deferred["status"] == "deferred" and denied and repeat_denied
    assert simulation.liabilities(state) == Fraction(0)
    return {
        "rule_id": rule.id,
        "data_id": data_candidate.id,
        "features": len(calculated),
        "screened": screened["status"],
        "rejected": rejected["status"],
        "unsupported": deferred["reason"],
        "financial_failure": financial_failure,
        "unsupported_policy": unknown.reasons[0],
        "closed_net": str(result["closed_net"]),
        "holdout_denied": denied,
        "repeat_denied": repeat_denied,
        "eligibility": "awaiting_independent_review",
    }


if __name__ == "__main__":
    import json

    print(json.dumps(run(), sort_keys=True))
