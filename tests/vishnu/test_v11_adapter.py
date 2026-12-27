"""V2 — Frozen V11 integration adapter tests.

No frozen engine modification; provenance is read-only and bound to commit 16150c3.
"""

from __future__ import annotations

from decimal import Decimal

from strategy_v6 import Component, executable_combinations
from vishnu.adapters.v11_adapter import (
    FROZEN_V11_COMMIT,
    V11EngineDrift,
    V11FrozenEngine,
    compute_engine_provenance,
    verify_engine_provenance,
)


def test_compute_engine_provenance_structure():
    provenance = compute_engine_provenance()
    assert provenance.commit == FROZEN_V11_COMMIT
    assert len(provenance.module_hashes) == 19
    for digest in provenance.module_hashes.values():
        assert len(digest) == 64
    assert len(provenance.provenance_hash) == 64


def test_compute_engine_provenance_deterministic():
    first = compute_engine_provenance()
    second = compute_engine_provenance()
    assert first == second
    assert first.provenance_hash == second.provenance_hash


def test_verify_engine_provenance_no_drift():
    expected = compute_engine_provenance()
    # Verifying the provenance against itself must not raise (engine unchanged).
    verify_engine_provenance(expected)


def test_v11_frozen_engine_provenance_matches():
    engine = V11FrozenEngine()
    expected = compute_engine_provenance()
    assert engine.provenance == expected
    assert engine.provenance.identity == expected.provenance_hash


def test_experiment_identity_deterministic():
    engine = V11FrozenEngine()
    config = {"spread": "0.0001", "train": 30, "test": 15, "step": 5}
    first = engine.experiment_identity(
        strategy_digest="abc", dataset_manifest_hash="def", config=config, seed=7
    )
    second = engine.experiment_identity(
        strategy_digest="abc", dataset_manifest_hash="def", config=config, seed=7
    )
    assert first == second
    assert len(first) == 64


def test_experiment_identity_changes_with_input():
    engine = V11FrozenEngine()
    config = {"spread": "0.0001"}
    base = engine.experiment_identity(
        strategy_digest="abc", dataset_manifest_hash="def", config=config, seed=7
    )
    assert base != engine.experiment_identity(
        strategy_digest="abc", dataset_manifest_hash="def", config=config, seed=8
    )
    assert base != engine.experiment_identity(
        strategy_digest="abd", dataset_manifest_hash="def", config=config, seed=7
    )


def test_run_qualification_job_empty_strategies():
    engine = V11FrozenEngine()
    results = engine.run_qualification_job(
        job_id="vishnu-empty", strategies=[], bars=(), instrument="SYNTH", timeframe="M5", config={}
    )
    assert results == []


def test_v11_engine_drift_is_runtime_error():
    assert issubclass(V11EngineDrift, RuntimeError)


def test_engine_uses_authorized_commit():
    assert FROZEN_V11_COMMIT == "16150c3"
    provenance = compute_engine_provenance()
    assert provenance.commit == "16150c3"


def test_run_qualification_job_with_strategy(tmp_path):
    """End-to-end smoke: a single candidate through the frozen V11 adapter."""
    strategies = tuple(
        executable_combinations(
            name="synthetic",
            instrument="SYNTH",
            timeframe="M5",
            variants=(
                (
                    Component(
                        "above", "indicator", "close_above_mean", period=14, threshold=Decimal(0)
                    ),
                    Component(
                        "below", "indicator", "close_below_mean", period=14, threshold=Decimal(0)
                    ),
                ),
            ),
            limit=1,
        )
    )
    from vishnu.fixtures.synthetic import make_synthetic_bars

    bars = make_synthetic_bars(count=60, timeframe="M5")
    engine = V11FrozenEngine(checkpoint_dir=tmp_path / "checkpoints")
    results = engine.run_qualification_job(
        job_id="vishnu-smoke",
        strategies=list(strategies),
        bars=bars,
        instrument="SYNTH",
        timeframe="M5",
        config={"spread": "0.0001", "train": 30, "test": 15, "step": 5, "decision_start": 0},
        seed=0,
    )
    assert len(results) == 1
    assert results[0].experiment_id
    assert results[0].engine_provenance is not None
    assert results[0].engine_provenance.commit == "16150c3"
    assert results[0].state.value in {"qualified", "rejected", "deferred", "unverified"}
