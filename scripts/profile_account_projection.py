"""Profile projection rebuilding on synthetic offline accounts."""

import cProfile
import json
import platform
import pstats
import runpy
import sqlite3
import tempfile
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

from trishul.risk_authority.continuous_state import ContinuousRisk

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    bench = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
    with tempfile.TemporaryDirectory(prefix="trishul-projection-") as temporary:
        db, ready, _, pairs, fixture = bench["seed"](
            Path(temporary) / "fixture.sqlite", 5, 0, False, "manual", False
        )
        owner = ContinuousRisk(db)
        samples = []
        profile = cProfile.Profile()
        profile.enable()
        for repetition in range(3):
            for item in ready:
                start = perf_counter_ns()
                success = owner.register(item.request.session.account)
                elapsed = perf_counter_ns() - start
                assert success
                snapshot = owner.snapshot(item.request.session.account)
                assert snapshot is not None
                samples.append({"repetition": repetition + 1, "refresh_ns": elapsed})
        replay_samples = []
        for _ in range(3):
            for _, _, observation in pairs:
                start = perf_counter_ns()
                result = owner.observe_guardian(observation)
                replay_samples.append(perf_counter_ns() - start)
                assert result.status == "replayed"
        forced_replay_samples = []
        with patch.object(owner._states, "current", return_value=None):
            for _ in range(3):
                for _, _, observation in pairs:
                    start = perf_counter_ns()
                    result = owner.observe_guardian(observation)
                    forced_replay_samples.append(perf_counter_ns() - start)
                    assert result.status == "replayed"
        profile.disable()
        for item, (_, reports, _) in zip(ready, pairs, strict=True):
            request = fixture["FIXTURE"]["admission"](item, reports)
            oracle = db._prepare_admission(request)
            assert oracle is not None
        stats = vars(pstats.Stats(profile))["stats"]
        top = [
            (Path(filename).name, name, values[1], values[2], values[3])
            for (filename, _, name), values in sorted(
                stats.items(), key=lambda row: row[1][3], reverse=True
            )[:50]
        ]
        print(
            json.dumps(
                {
                    "isolation": "non-isolated",
                    "workload": "five independent accounts, 3 serial refreshes",
                    "python": platform.python_version(),
                    "sqlite": sqlite3.sqlite_version,
                    "samples": samples,
                    "replay_event_ns": replay_samples,
                    "forced_rebuild_replay_event_ns": forced_replay_samples,
                    "cprofile": top,
                    "oracle_preparations": len(ready),
                }
            )
        )


if __name__ == "__main__":
    main()
