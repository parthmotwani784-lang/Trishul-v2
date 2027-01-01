"""Behavioral identity and checkpoint isolation probes against unchanged V11."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from research_factory import SessionGap
from tests.vishnu.test_screening import _strategy
from vishnu.adapters.v11_adapter import V11FrozenEngine
from vishnu.fixtures.synthetic import make_synthetic_bars


def inputs():
    original = make_synthetic_bars(count=62, timeframe="M5")
    bars = tuple(bar for index, bar in enumerate(original) if index not in (10, 25))
    gaps = (
        SessionGap(original[9].event_at, original[11].event_at, "market_closed"),
        SessionGap(original[24].event_at, original[26].event_at, "market_closed"),
    )
    extra = SessionGap(original[40].event_at, original[42].event_at, "market_closed")
    return bars, gaps, extra


def run(engine, *, job="synthetic-identity", gaps=None, config=None, strategies=None, bars=None):
    source, defaults, _ = inputs()
    return engine.run_qualification_job(
        job_id=job,
        strategies=[_strategy()] if strategies is None else strategies,
        bars=source if bars is None else bars,
        instrument="SYNTH",
        timeframe="M5",
        config={"train": 30, "test": 15, "step": 5} if config is None else config,
        session_gaps=defaults if gaps is None else gaps,
    )


def checkpoint_rows(path):
    with sqlite3.connect(path) as db:
        return {
            table: db.execute(f"SELECT * FROM {table}").fetchall() for table in ("plan", "outcome")
        }


def test_changed_gap_evidence_changes_identity_with_same_bars_and_job(tmp_path):
    _, gaps, extra = inputs()
    first = run(V11FrozenEngine(checkpoint_dir=tmp_path / "first"), gaps=gaps)
    second = run(V11FrozenEngine(checkpoint_dir=tmp_path / "second"), gaps=(*gaps, extra))
    assert first[0].experiment_id != second[0].experiment_id


def test_gap_order_is_canonical_for_identity_and_frozen_checkpoint_resume(tmp_path):
    _, gaps, _ = inputs()
    engine = V11FrozenEngine(checkpoint_dir=tmp_path)
    first = run(engine, gaps=gaps)
    before = checkpoint_rows(tmp_path / "synthetic-identity.sqlite")
    reopened = run(V11FrozenEngine(checkpoint_dir=tmp_path), gaps=tuple(reversed(gaps)))
    assert first[0].experiment_id == reopened[0].experiment_id
    assert reopened[0].screening["resumed"] is True
    assert checkpoint_rows(tmp_path / "synthetic-identity.sqlite") == before


def test_changed_gaps_cannot_reuse_original_checkpoint_and_new_job_is_isolated(tmp_path):
    _, gaps, extra = inputs()
    engine = V11FrozenEngine(checkpoint_dir=tmp_path)
    original = run(engine, gaps=gaps)
    original_path = tmp_path / "synthetic-identity.sqlite"
    before = checkpoint_rows(original_path)
    with pytest.raises(ValueError, match="checkpoint plan or dataset identity mismatch"):
        run(engine, gaps=(*gaps, extra))
    assert checkpoint_rows(original_path) == before
    changed = run(engine, job="synthetic-changed", gaps=(*gaps, extra))
    assert changed[0].experiment_id != original[0].experiment_id
    other = checkpoint_rows(tmp_path / "synthetic-changed.sqlite")
    assert other["plan"][0][1] != before["plan"][0][1]
    assert checkpoint_rows(original_path) == before
    assert run(engine, gaps=gaps)[0].screening["resumed"] is True


def test_identity_payload_contains_resolved_job_and_canonical_gap_evidence(tmp_path, monkeypatch):
    engine = V11FrozenEngine(checkpoint_dir=tmp_path)
    captured = []
    original = engine.experiment_identity

    def capture(**kwargs):
        captured.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(engine, "experiment_identity", capture)
    _, gaps, _ = inputs()
    run(engine, gaps=tuple(reversed(gaps)))
    payload = captured[0]
    assert payload["session_gaps"] == gaps
    plan = payload["execution_plan"]
    assert "id" not in plan and "id" not in plan["window"]
    assert plan["window"]["instrument"] == "SYNTH"
    assert plan["window"]["timeframe"] == "M5"
    assert plan["window"]["decision_start"] == 0
    assert plan["expected_candidates"] == 1
    assert plan["economics"] == {"spread": "0.0001", "max_fill": "0.01", "portfolio_limit": "1"}
    assert plan["validation"] == {"partition": "research", "train": 30, "test": 15, "step": 5}
    assert plan["max_replays"] == 8
    assert plan["higher_stream_digests"] == {}
    assert len(plan["instrument_digest"]) == len(plan["account_digest"]) == 64


def test_fixed_economic_inputs_cannot_change_without_changing_identity(tmp_path, monkeypatch):
    import economic_simulator

    first = run(V11FrozenEngine(checkpoint_dir=tmp_path / "first"))
    account_config = economic_simulator.AccountConfig

    def changed_account(**kwargs):
        return replace(account_config(**kwargs), starting_balance=Decimal("11000"))

    monkeypatch.setattr(economic_simulator, "AccountConfig", changed_account)
    second = run(V11FrozenEngine(checkpoint_dir=tmp_path / "second"))
    assert first[0].experiment_id != second[0].experiment_id


@pytest.mark.parametrize(
    "change",
    [
        "spread",
        "max_fill",
        "portfolio_limit",
        "train",
        "test",
        "step",
        "decision_start",
        "bar_payload",
        "candidate_order",
    ],
)
def test_other_effective_input_changes_change_identity(tmp_path, change):
    bars, gaps, _ = inputs()
    config = {"train": 30, "test": 15, "step": 5}
    strategies = [_strategy(), replace(_strategy(), name="synthetic-second")]
    first = run(V11FrozenEngine(checkpoint_dir=tmp_path / "first"), strategies=strategies)
    if change in {"spread", "max_fill", "portfolio_limit"}:
        config[change] = {"spread": "0.0002", "max_fill": "0.02", "portfolio_limit": "2"}[change]
    elif change in {"train", "test", "step", "decision_start"}:
        config[change] = {"train": 29, "test": 14, "step": 6, "decision_start": 1}[change]
    elif change == "bar_payload":
        bars = tuple(bar.model_copy(update={"volume": bar.volume + 1}) for bar in bars)
    else:
        strategies.reverse()
    second = run(
        V11FrozenEngine(checkpoint_dir=tmp_path / "second"),
        strategies=strategies,
        bars=bars,
        gaps=gaps,
        config=config,
    )
    assert first[0].experiment_id != second[0].experiment_id


def test_job_and_checkpoint_location_are_routing_not_experiment_inputs(tmp_path):
    first = run(V11FrozenEngine(checkpoint_dir=tmp_path / "first"), job="synthetic-first")
    second = run(V11FrozenEngine(checkpoint_dir=tmp_path / "second"), job="synthetic-second")
    assert first[0].experiment_id == second[0].experiment_id


@pytest.mark.parametrize("kind", ["duplicate", "non_utc", "invalid_reason", "too_many", "untyped"])
def test_invalid_gap_evidence_refused_before_checkpoint_creation(tmp_path, kind):
    _, gaps, _ = inputs()
    if kind == "duplicate":
        evidence = (*gaps, gaps[0])
    elif kind == "too_many":
        evidence = tuple(
            SessionGap(
                gaps[0].previous_at + timedelta(days=i),
                gaps[0].next_at + timedelta(days=i),
                "market_closed",
            )
            for i in range(65)
        )
    elif kind == "untyped":
        evidence = (json.loads(json.dumps({"reason": "market_closed"})),)
    else:
        forged = object.__new__(SessionGap)
        object.__setattr__(
            forged,
            "previous_at",
            gaps[0].previous_at.replace(tzinfo=None) if kind == "non_utc" else gaps[0].previous_at,
        )
        object.__setattr__(forged, "next_at", gaps[0].next_at)
        object.__setattr__(
            forged, "reason", "invented" if kind == "invalid_reason" else "market_closed"
        )
        evidence = (forged,)
    with pytest.raises((ValueError, TypeError)):
        run(V11FrozenEngine(checkpoint_dir=tmp_path), gaps=evidence)
    assert not list(tmp_path.rglob("*.sqlite"))
