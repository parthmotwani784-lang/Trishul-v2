"""V7 synthetic local handover and V8 repeatable review evidence; no activation port."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from validation_registry import ValidationRegistry

from research_factory import Dataset
from shared_features import FeatureSpec
from strategy_v6 import Component, executable_combinations

from .adapters.v11_adapter import V11FrozenEngine
from .contracts import QualificationState
from .dashboard import summarize_states
from .dataset_qualification import DatasetQualifier
from .feature_qualification import FeatureQualifier
from .fixtures.synthetic import make_synthetic_bars
from .readiness import build_readiness_report


def run_synthetic_review(root: Path) -> dict[str, Any]:
    """Run one bounded fixture with resumable frozen checkpoints and immutable evidence.

    This fixture selects no production policy, reviewers, accounts or thresholds.
    Existing checkpoints are reused by the unchanged frozen job interface.
    """
    root.mkdir(parents=True, exist_ok=True)
    bars = make_synthetic_bars(count=60, timeframe="M5")
    ds = Dataset(
        version="vishnu-offline-v1",
        instrument="SYNTH",
        timeframe="M5",
        partition="research",
        start=bars[0].event_at,
        end=bars[-1].event_at + timedelta(minutes=5),
        availability_cutoff=bars[-1].available_at,
        lineage="synthetic",
    )
    qualified = DatasetQualifier(ValidationRegistry(root / "datasets.sqlite")).qualify(
        bars, **ds.model_dump()
    )
    feature = FeatureQualifier().qualify(FeatureSpec(name="sma", period=14), ds, bars=bars)
    if (
        qualified.state != QualificationState.QUALIFIED
        or feature.state != QualificationState.QUALIFIED
    ):
        raise ValueError("synthetic dataset and feature integrity must pass before research")
    strategies = list(
        executable_combinations(
            name="synthetic",
            instrument="SYNTH",
            timeframe="M5",
            limit=1,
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
        )
    )
    engine = V11FrozenEngine(checkpoint_dir=root / "checkpoints")
    results = engine.run_qualification_job(
        job_id="vishnu-offline-v1",
        strategies=strategies,
        bars=bars,
        instrument="SYNTH",
        timeframe="M5",
        config={"train": 30, "test": 15, "step": 5},
        seed=0,
    )
    report = {
        "schema": "vishnu-offline-review-v1",
        "dataset_manifest_hash": qualified.identity.manifest_hash,
        "dataset_scope": qualified.evidence["qualification_scope"],
        "timestamp_basis": "abstract synthetic completed events; not market bar-open timestamps",
        "frozen_timing_limit": "contiguous bar-open data available at close is refused by frozen V11",
        "feature_fingerprint": feature.identity.fingerprint,
        "engine_provenance": engine.provenance.provenance_hash,
        "candidates": [
            {
                "id": r.candidate_id,
                "experiment_id": r.experiment_id,
                "state": r.state.value,
                "reason": r.rejection_reason,
            }
            for r in results
        ],
        "dashboard": asdict(summarize_states(results)),
        "readiness": asdict(build_readiness_report()),
        "approval": "not_requested",
        "activation": "unavailable",
        "night_backtester_orchestration": "separate",
        "kaggle": "optional_disabled",
        "compatibility": "unverified_pending_owner_rules_and_fixtures",
        "notification_delivery": "unavailable; local evidence only",
    }
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    digest = hashlib.sha256(payload).hexdigest()
    path = root / f"review-{digest}.json"
    try:
        with path.open("xb") as stream:
            stream.write(payload)
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError("immutable review evidence corrupted") from None
    return {"digest": digest, "report": report}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, required=True, help="Disposable synthetic fixture directory"
    )
    args = parser.parse_args()
    print(json.dumps(run_synthetic_review(args.root), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
