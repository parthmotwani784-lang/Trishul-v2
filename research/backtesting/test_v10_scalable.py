"""Small synthetic checks for shared vector screening and resumable batches."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from itertools import islice

import pytest
from pipeline_v6 import simulate_composed
from research_factory import Bar
from scalable_screen import (
    FeatureTape,
    ScreenWindow,
    screen_batches,
    screen_windows,
    semantic_fingerprint,
    vector_screen_candidates,
)
from shared_features import FeatureSpec
from strategy_v6 import Expr, feature_combinations, leaf, parameter_search
from test_economic_v3 import account, instrument
from test_v5 import bars


def candidate(name, threshold=D(2000)):
    return tuple(
        feature_combinations(
            name=name,
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 2),),
            thresholds=(threshold,),
        )
    )[0]


def test_exact_arrow_vectors_share_one_feature_column_across_candidates():
    tape = FeatureTape(bars(), instrument="XAUUSD", timeframe="M1")
    first, second = candidate("first"), candidate("second", D(2001))
    rows = vector_screen_candidates((first, second), tape)
    assert all(
        row["engine"] == "arrow_decimal_exact" and row["status"] == "event_replay_required"
        for row in rows
    )
    assert tape.calculations[FeatureSpec("sma", 2)] == 1
    assert len(tape.series) == 1


def test_no_entry_exact_vector_rejection_and_complex_rule_deferral():
    tape = FeatureTape(bars(), instrument="XAUUSD", timeframe="M1")
    original = candidate("contradiction")
    contradiction = Expr("and", (leaf("entry_above_1"), leaf("entry_below_1")))
    impossible = replace(original, buy_when=contradiction, sell_when=contradiction)
    row = vector_screen_candidates((impossible,), tape)[0]
    assert row["status"] == "rejected" and row["reasons"] == ("no_entry_predicate",)
    _sim, _runtime, signals = simulate_composed(
        impossible,
        bars(),
        instrument("XAUUSD"),
        (account("a"),),
        spread=D("0.1"),
        max_fill=D("0.1"),
        portfolio_limit=D(500),
    )
    assert signals == ()
    from test_v6 import strategy

    deferred = vector_screen_candidates((strategy(),), tape)[0]
    assert deferred["status"] == "deferred" and deferred["reasons"] == (
        "unsupported_vector_predicate",
    )


def test_checkpoint_resume_and_semantic_duplicate_feedback(tmp_path):
    tape = FeatureTape(bars(), instrument="XAUUSD", timeframe="M1")
    first, duplicate, third = candidate("one"), candidate("two"), candidate("three", D(2001))
    path = tmp_path / "synthetic_checkpoint.sqlite"
    partial = screen_batches(
        (first, duplicate, third),
        tape,
        checkpoint_path=path,
        plan_id="plan-a",
        batch_size=1,
        expected_candidates=3,
    )
    head = next(partial)
    partial.close()
    assert head["status"] == "event_replay_required" and not head["resumed"]
    resumed = tuple(
        screen_batches(
            (first, duplicate, third),
            tape,
            checkpoint_path=path,
            plan_id="plan-a",
            batch_size=2,
            expected_candidates=3,
        )
    )
    assert resumed[0]["resumed"] is True
    assert resumed[1]["status"] == "rejected" and resumed[1]["reasons"] == ("duplicate_candidate",)
    assert resumed[2]["status"] == "event_replay_required"
    assert all(
        row["resumed"]
        for row in screen_batches(
            (first, duplicate, third),
            tape,
            checkpoint_path=path,
            plan_id="plan-a",
            batch_size=2,
            expected_candidates=3,
        )
    )
    with pytest.raises(ValueError, match="identity changed"):
        tuple(
            screen_batches(
                (first, third, duplicate),
                tape,
                checkpoint_path=path,
                plan_id="plan-a",
                batch_size=2,
                expected_candidates=3,
            )
        )
    with pytest.raises(ValueError, match="plan or dataset"):
        tuple(
            screen_batches(
                (first,),
                tape,
                checkpoint_path=path,
                plan_id="plan-b",
                batch_size=1,
                expected_candidates=1,
            )
        )


def test_generated_key_and_version_changes_do_not_evade_semantic_dedup():
    pair = tuple(
        parameter_search(
            name="grid",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 2), FeatureSpec("sma", 2)),
            thresholds=(D(2000),),
            modes=("level",),
            stops=(D(10),),
            takes=(D(20),),
        )
    )
    assert pair[0].identity != pair[1].identity
    assert semantic_fingerprint(pair[0]) == semantic_fingerprint(pair[1])


def test_bounded_lazy_candidate_batches_without_sustained_matrix(tmp_path):
    tape = FeatureTape(bars(), instrument="XAUUSD", timeframe="M1", max_series=2)

    def proposals():
        for index in range(70):
            yield candidate(f"synthetic_{index}", D(2000 + index))

    rows = tuple(
        screen_batches(
            proposals(),
            tape,
            checkpoint_path=tmp_path / "small.sqlite",
            plan_id="bounded",
            batch_size=16,
            max_candidates=70,
            expected_candidates=70,
        )
    )
    assert len(rows) == 70 and len(tape.series) <= 2
    assert rows[0]["status"] in {"event_replay_required", "rejected"}
    with pytest.raises(ValueError, match="bound"):
        tuple(
            screen_batches(
                proposals(),
                tape,
                checkpoint_path=tmp_path / "too_many.sqlite",
                plan_id="bounded",
                batch_size=16,
                max_candidates=64,
                expected_candidates=70,
            )
        )


def test_large_predeclared_grid_stays_lazy_and_bounded():
    grid = parameter_search(
        name="future_grid",
        instrument="XAUUSD",
        timeframe="M1",
        specifications=(FeatureSpec("sma", 2),),
        thresholds=tuple(D(1900 + i) for i in range(32)),
        modes=("level", "cross", "slope", "sequential"),
        stops=(D(5), D(10), D(15), D(20)),
        takes=(D(10), D(20), D(30), D(40)),
        limit=2048,
    )
    first = tuple(islice(grid, 3))
    assert len(first) == 3 and [item.version for item in first] == [1, 2, 3]


def test_volume_provenance_and_mixed_timeframe_stop_vector_screening():
    data = list(bars())
    data[0] = data[0].model_copy(update={"volume": D(10), "volume_kind": "real"})
    data[1] = data[1].model_copy(update={"volume": D(10), "volume_kind": "tick"})
    for index in range(2, len(data)):
        data[index] = data[index].model_copy(update={"volume": D(10), "volume_kind": "tick"})
    with pytest.raises(ValueError, match="volume provenance"):
        FeatureTape(tuple(data), instrument="XAUUSD", timeframe="M1")
    mixed = list(bars())
    mixed[1] = mixed[1].model_copy(update={"timeframe": "M5"})
    with pytest.raises(ValueError, match="timeframe"):
        FeatureTape(tuple(mixed), instrument="XAUUSD", timeframe="M1")


def test_decimal_overflow_is_deferred_and_never_rejected():
    start = bars()[0].event_at
    huge = D("1234567890" * 10)
    data = tuple(
        Bar(
            event_at=start + timedelta(minutes=i),
            available_at=start + timedelta(minutes=i),
            open=D(100),
            high=D(100),
            low=D(100),
            close=D(100),
            volume=huge,
            volume_kind="real",
        )
        for i in range(3)
    )
    tape = FeatureTape(data, instrument="XAUUSD", timeframe="M1")
    item = tuple(
        feature_combinations(
            name="huge",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("tick_volume", 2),),
            thresholds=(huge,),
        )
    )[0]
    result = vector_screen_candidates((item,), tape)[0]
    assert result["status"] == "deferred" and result["reasons"] == ("decimal_vector_unavailable",)


def test_insufficient_warmup_defers_without_false_rejection():
    tape = FeatureTape(bars(), instrument="XAUUSD", timeframe="M1")
    item = tuple(
        feature_combinations(
            name="long",
            instrument="XAUUSD",
            timeframe="M1",
            specifications=(FeatureSpec("sma", 200),),
            thresholds=(D(2000),),
        )
    )[0]
    row = vector_screen_candidates((item,), tape)[0]
    assert row["status"] == "deferred" and row["reasons"] == ("insufficient_feature_warmup",)


def test_window_interface_resumes_and_binds_decision_boundary(tmp_path):
    source = (
        ScreenWindow("w1", "XAUUSD", "M1", bars()[:4], decision_start=2),
        ScreenWindow("w2", "XAUUSD", "M1", bars()[4:8], decision_start=2),
    )

    def proposals(_window):
        return (candidate("synthetic"),)

    first = tuple(
        screen_windows(
            source,
            candidate_factory=proposals,
            checkpoint_dir=tmp_path,
            plan_id="window-plan",
            expected_candidates=1,
        )
    )
    assert len(first) == 2 and all(not row["resumed"] for _, row in first)
    replay = tuple(
        screen_windows(
            source,
            candidate_factory=proposals,
            checkpoint_dir=tmp_path,
            plan_id="window-plan",
            expected_candidates=1,
        )
    )
    assert len(replay) == 2 and all(row["resumed"] for _, row in replay)
    changed = (ScreenWindow("w1", "XAUUSD", "M1", bars()[:4], decision_start=1),)
    with pytest.raises(ValueError, match="plan or dataset"):
        tuple(
            screen_windows(
                changed,
                candidate_factory=proposals,
                checkpoint_dir=tmp_path,
                plan_id="window-plan",
                expected_candidates=1,
            )
        )
