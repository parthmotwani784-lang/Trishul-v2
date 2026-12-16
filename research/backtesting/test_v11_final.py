"""Focused synthetic final-remediation regressions."""

import hashlib
import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from economic_simulator import AccountConfig
from pipeline_v6 import screen_composed, simulate_composed, validate_completed_batch
from research_factory import Bar, Dataset, ParquetResearchView, SessionGap
from research_job import ResearchJob, run_research_job
from scalable_screen import FeatureTape, ScreenWindow, screen_batches
from strategy_v6 import Component, executable_combinations, leaf
from test_economic_v3 import account, instrument
from test_v5 import bars
from test_v6 import strategy
from validation_v8 import validate_actual


def mixed_candidates():
    base = strategy("single")
    higher = Component("higher", "indicator", "higher_mean_above", period=2,
                       source_timeframe="M5")
    multi = replace(base, name="multi", components=tuple(sorted(
        (*base.components, higher), key=lambda component: component.key)))
    source = bars()
    return base, multi, {"M5": (source[0], source[5], source[10])}


def test_mixed_single_and_multi_timeframe_economic_batch():
    base, multi, high = mixed_candidates()
    rows = screen_composed(
        (base, multi), bars(), instrument("XAUUSD"), account("a"),
        spread=D("0.1"), max_fill=D("0.1"), portfolio_limit=D(500),
        higher_bars=high,
    )
    assert {row["strategy"] for row in rows} == {base.identity, multi.identity}
    with pytest.raises(ValueError, match="exact higher timeframe"):
        screen_composed(
            (base, multi), bars(), instrument("XAUUSD"), account("a"),
            spread=D("0.1"), max_fill=D("0.1"), portfolio_limit=D(500),
        )


def test_checkpoint_binds_config_engine_and_payload(tmp_path):
    from test_v10_scalable import candidate

    item = candidate("one")
    tape = FeatureTape(bars(), instrument="XAUUSD", timeframe="M1")
    path = tmp_path / "checkpoint.sqlite"

    def run(config="fixed"):
        return tuple(screen_batches((item,), tape, checkpoint_path=path,
                                    plan_id="plan", expected_candidates=1,
                                    configuration_id=config))

    assert run()[0]["resumed"] is False
    assert run()[0]["resumed"] is True
    with pytest.raises(ValueError, match="plan or dataset"):
        run("changed")
    with sqlite3.connect(path) as db:
        db.execute("UPDATE plan SET engine_version='older'")
    with pytest.raises(ValueError, match="plan or dataset"):
        run()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE plan SET engine_version='research-screen-v11.1'")
        db.execute("UPDATE outcome SET payload='{}'")
    with pytest.raises(ValueError, match="integrity"):
        run()
    with sqlite3.connect(path) as db:
        payload = json.dumps({"candidate": item.identity, "fingerprint": "forged"})
        db.execute("UPDATE outcome SET payload=?,payload_digest=?",
                   (payload, hashlib.sha256(payload.encode()).hexdigest()))
    with pytest.raises(ValueError, match="integrity"):
        run()


def test_legacy_checkpoint_requires_reviewed_migration(tmp_path):
    from test_v10_scalable import candidate

    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE plan (id TEXT PRIMARY KEY, dataset_digest TEXT, candidate_count INTEGER)")
    tape = FeatureTape(bars(), instrument="XAUUSD", timeframe="M1")
    with pytest.raises(ValueError, match="schema incompatible"):
        tuple(screen_batches((candidate("one"),), tape, checkpoint_path=path,
                             plan_id="legacy", expected_candidates=1))


def session_rows():
    friday = datetime(2026, 1, 9, 21, 58, tzinfo=UTC)
    monday = datetime(2026, 1, 12, tzinfo=UTC)
    times = (friday, friday + timedelta(minutes=1),
             *(monday + timedelta(minutes=i) for i in range(4)))
    rows = tuple(Bar(event_at=at, available_at=at, open=D(100 + index),
                     high=D(100 + index), low=D(100 + index), close=D(100 + index))
                 for index, at in enumerate(times))
    return rows, SessionGap(times[1], times[2], "market_closed")


def test_explicit_session_gap_flows_through_screen_replay_validation():
    rows, gap = session_rows()
    with pytest.raises(ValueError, match="missing"):
        validate_completed_batch(rows, "M1")
    validate_completed_batch(rows, "M1", session_gaps=(gap,))
    FeatureTape(rows, instrument="XAUUSD", timeframe="M1", session_gaps=(gap,))
    simulate_composed(strategy(), rows, instrument("XAUUSD"), (account("a"),),
                      spread=D("0.1"), max_fill=D("0.1"), portfolio_limit=D(500),
                      session_gaps=(gap,))
    validate_actual(strategy(), rows, instrument("XAUUSD"), account("a"),
                    partition="research", spread=D("0.1"), max_fill=D("0.1"),
                    portfolio_limit=D(500), train=3, test=3, step=3,
                    session_gaps=(gap,))
    with pytest.raises(ValueError, match="missing"):
        validate_completed_batch(rows, "M1", session_gaps=(
            SessionGap(rows[0].event_at, rows[2].event_at, "market_closed"),))


def test_parquet_projection_requires_the_same_declared_gap(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    rows, gap = session_rows()
    path = tmp_path / "synthetic_session.parquet"
    pq.write_table(pa.Table.from_pylist([row.model_dump() for row in rows]), path)
    dataset = Dataset(version="synthetic", instrument="XAUUSD", timeframe="M1",
                      partition="research", start=rows[0].event_at,
                      end=rows[-1].event_at + timedelta(minutes=1),
                      availability_cutoff=rows[-1].available_at, lineage="fixture")
    view = ParquetResearchView(path)
    with pytest.raises(ValueError, match="missing"):
        tuple(view.bars(dataset, batch_size=1))
    loaded = tuple(row for batch in view.bars(dataset, batch_size=1,
                                             session_gaps=(gap,)) for row in batch)
    assert loaded == rows


def test_research_job_connects_generation_screen_replay_and_validation(tmp_path):
    base, multi, high = mixed_candidates()
    source = bars()
    job = ResearchJob(
        "synthetic-job", ScreenWindow("window", "XAUUSD", "M1", source),
        lambda: iter((base, multi)), 2, instrument("XAUUSD"), account("a"),
        D("0.1"), D("0.1"), D(500), tmp_path / "job.sqlite", 6, 3, 3,
        higher_bars=high,
    )
    results = tuple(run_research_job(job))
    assert len(results) == 2
    assert {row["candidate"] for row in results} == {base.identity, multi.identity}
    assert all(row["economic"] is not None for row in results)
    assert all(row["eligibility"] in {"rejected", "awaiting_independent_review"}
               for row in results)
    assert all(row["screen"]["resumed"] for row in run_research_job(job))


def test_research_job_reaches_actual_validation_without_promotion(tmp_path):
    start = datetime(2026, 1, 5, 12, tzinfo=UTC)
    prices = (2000, 2001, 2002, 2003, 2000, 1999, 1998, 1997,
              1999, 2001, 2003, 2004)
    source = tuple(Bar(event_at=start + timedelta(minutes=i),
                       available_at=start + timedelta(minutes=i),
                       open=D(price), high=D(price), low=D(price), close=D(price))
                   for i, price in enumerate(prices))
    components = (Component("above", "indicator", "close_above_mean"),
                  Component("below", "indicator", "close_below_mean"))
    base = next(executable_combinations(name="job", instrument="XAUUSD",
                                        timeframe="M1", variants=(components,)))
    positive = replace(base, name="opposite", buy_when=leaf("below"),
                       sell_when=leaf("above"), exit_buy_when=leaf("above"),
                       exit_sell_when=leaf("below"))
    account_config = AccountConfig("a", "USD", D(10000), D(100), D(250))
    job = ResearchJob("positive-job", ScreenWindow("fixture", "XAUUSD", "M1", source),
                      lambda: iter((positive,)), 1, instrument("XAUUSD"),
                      account_config, D("0.1"), D("0.1"), D(1000),
                      tmp_path / "positive.sqlite", 6, 3, 3)
    result = tuple(run_research_job(job))[0]
    assert result["economic"]["status"] == "screened"
    assert result["validation"] is not None
    assert result["validation"]["partition"] == "research"
    assert result["eligibility"] == "deferred"
    assert result["deferred_reason"] == "insufficient_validation_trades"
