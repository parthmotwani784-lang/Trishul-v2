"""Final synthetic checks for validation boundaries and transport contracts."""

import json
from decimal import Decimal as D
from fractions import Fraction as F

import pytest
import validation_v8
from research_job import ResearchJob, run_research_job
from scalable_screen import ScreenWindow
from shared_features import FeatureSpec
from strategy_v6 import feature_combinations
from test_economic_v3 import account, instrument
from test_v5 import bars
from test_v6 import strategy
from test_v11_final import mixed_candidates
from validation_v8 import validate_actual, walk_forward_select


def test_mixed_higher_timeframe_walk_forward_uses_candidate_sources():
    base, multi, higher = mixed_candidates()
    result = walk_forward_select(
        (base, multi), bars(), instrument("XAUUSD"), account("a"),
        partition="research", spread=D("0.1"), max_fill=D("0.1"),
        portfolio_limit=D(500), train=6, test=3, step=3,
        higher_bars=higher, max_open_liability=F(500),
    )
    assert result["folds"] and len(result["folds"][0]["training"]) == 2
    sensitivity = validate_actual(
        base, bars(), instrument("XAUUSD"), account("a"),
        partition="research", spread=D("0.1"), max_fill=D("0.1"),
        portfolio_limit=D(500), train=6, test=3, step=3,
        sensitivity=(multi,), higher_bars=higher,
    )
    assert len(sensitivity["sensitivity"]) == 1
    with pytest.raises(ValueError, match="exact higher timeframe"):
        walk_forward_select(
            (base, multi), bars(), instrument("XAUUSD"), account("a"),
            partition="research", spread=D("0.1"), max_fill=D("0.1"),
            portfolio_limit=D(500), train=6, test=3, step=3,
            max_open_liability=F(500),
        )


def test_decision_start_excludes_predecision_bars_from_all_validation_scoring(monkeypatch):
    source = bars()
    captured = []

    def fake_replay(candidate, rows, instrument_config, account_config, spread,
                    max_fill, portfolio_limit, higher_bars, warmup_bars=(), session_gaps=()):
        captured.append((rows, warmup_bars))
        return {"marked_net": F(0), "max_equity_drawdown": F(0),
                "complete_trades": 0, "complete_trade_net": F(0),
                "open_liability": F(0), "signals": 0, "trade_profits": ()}

    monkeypatch.setattr(validation_v8, "_replay", fake_replay)
    report = validate_actual(
        strategy(), source, instrument("XAUUSD"), account("a"),
        partition="research", spread=D("0.1"), max_fill=D("0.1"),
        portfolio_limit=D(500), train=4, test=3, step=3,
        decision_start=2, sensitivity=(strategy(),), stress_spreads=(D("0.2"),),
    )
    assert report["decision_start"] == 2
    assert report["folds"][0]["bounds"] == (2, 6, 9)
    assert captured and all(rows[0].event_at >= source[2].event_at for rows, _ in captured)
    assert any(warmup == source[:2] for _, warmup in captured)
    selected = walk_forward_select(
        (strategy(),), source, instrument("XAUUSD"), account("a"),
        partition="research", spread=D("0.1"), max_fill=D("0.1"),
        portfolio_limit=D(500), train=4, test=3, step=3,
        decision_start=2, max_open_liability=F(500),
    )
    assert selected["decision_start"] == 2
    assert selected["folds"][0]["bounds"] == (2, 6, 6, 9)
    assert all(rows[0].event_at >= source[2].event_at for rows, _ in captured)


def test_job_and_results_have_versioned_exact_json_contracts(tmp_path):
    base, multi, higher = mixed_candidates()
    window = ScreenWindow("window", "XAUUSD", "M1", bars())
    def factory():
        return iter((base, multi))
    job = ResearchJob(
        "contract", window, factory, 2, instrument("XAUUSD"), account("a"),
        D("0.1"), D("0.1"), D(500), tmp_path / "contract.sqlite",
        6, 3, 3, higher_bars=higher, max_replays=1,
        candidate_source_id="synthetic-vishnu-grid-v1",
    )
    record = json.loads(json.dumps(job.to_record(), allow_nan=False))
    restored = ResearchJob.from_record(
        record, window=window, candidate_factory=factory,
        candidate_source_id="synthetic-vishnu-grid-v1",
        instrument=job.instrument, account=job.account,
        checkpoint_path=job.checkpoint_path, higher_bars=higher,
    )
    assert restored.to_record() == record
    results = tuple(run_research_job(restored))
    assert len(results) == 2
    assert results[0]["schema"] == "trishul.research.result.v1"
    assert isinstance(results[0]["economic"]["marked_net"], dict)
    assert "fraction" in results[0]["economic"]["marked_net"]
    assert results[1]["eligibility"] == "deferred"
    assert results[1]["deferred_reason"] == "economic_replay_budget"
    assert json.loads(json.dumps(results, allow_nan=False)) == list(results)
    changed = json.loads(json.dumps(record))
    changed["window"]["decision_start"] = 1
    with pytest.raises(ValueError, match="manifest or source mismatch"):
        ResearchJob.from_record(
            changed, window=window, candidate_factory=factory,
            candidate_source_id="synthetic-vishnu-grid-v1",
            instrument=job.instrument, account=job.account,
            checkpoint_path=job.checkpoint_path, higher_bars=higher,
        )
    with pytest.raises(ValueError, match="unsupported research job contract"):
        ResearchJob.from_record(
            record, window=window, candidate_factory=factory,
            candidate_source_id="wrong-generator",
            instrument=job.instrument, account=job.account,
            checkpoint_path=job.checkpoint_path, higher_bars=higher,
        )


def test_insufficient_warmup_remains_deferred_without_economic_rejection(tmp_path):
    item = tuple(feature_combinations(
        name="long", instrument="XAUUSD", timeframe="M1",
        specifications=(FeatureSpec("sma", 200),), thresholds=(D(2000),),
    ))[0]
    job = ResearchJob(
        "warmup", ScreenWindow("window", "XAUUSD", "M1", bars()),
        lambda: iter((item,)), 1, instrument("XAUUSD"), account("a"),
        D("0.1"), D("0.1"), D(500), tmp_path / "warmup.sqlite", 6, 3, 3,
    )
    row = tuple(run_research_job(job))[0]
    assert row["eligibility"] == "deferred"
    assert row["deferred_reason"] == "insufficient_feature_warmup"
    assert row["economic"] is None and row["validation"] is None
    assert tuple(run_research_job(job))[0]["screen"]["resumed"] is True
