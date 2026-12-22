"""Summarize complete matched benchmark cells without omitting outcomes."""

import argparse
import hashlib
import json
import math
import runpy
from collections import Counter
from pathlib import Path
from typing import Any


def percentiles(values: list[int]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)
    return {
        label: round(ordered[math.ceil(q * len(ordered)) - 1] / 1_000_000, 3)
        for label, q in (("p50", 0.5), ("p95", 0.95), ("p99", 0.99), ("max", 1))
    }


def summarize(path: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    meta, repetitions = rows[0], rows[1:]
    if meta.get("workload") == "sustained":
        load = [rep["sustained"] for rep in repetitions]
        protections = [item for rep in load for item in rep["protections"]]
        regular = [item for rep in load for item in rep["regular"]]
        reconciled = [item for rep in load for item in rep["reconciliations"]]
        claims = [
            item["durable_claim_ns"] for item in protections if item["durable_claim_ns"] is not None
        ]
        return {
            "file": path.name,
            "configuration": meta,
            "protection_offered": len(protections),
            "regular_offered": len(regular),
            "protection_outcomes": dict(Counter(item["status"] for item in protections)),
            "regular_outcomes": dict(Counter(item["status"] for item in regular)),
            "reconciliation_outcomes": dict(Counter(item["status"] for item in reconciled)),
            "claims_missing": len(protections) - len(claims),
            "claims_over_500ms": sum(ns > 500_000_000 for ns in claims),
            "protection_deadline_misses": sum(item["deadline_missed"] for item in protections),
            "claim_ms": percentiles(claims),
            "regular_elapsed_ms": percentiles(
                [item["terminal_ns"] - item["offered_ns"] for item in regular]
            ),
            "regular_queue_ms": percentiles(
                [item["queue_ns"] for item in regular if item["queue_ns"] is not None]
            ),
            "regular_max_protection_streak": max(
                rep["longest_protection_streak_between_regular_commits"] for rep in load
            ),
            "actual_offer_span_ns": [rep["actual_offer_span_ns"] for rep in load],
            "protections_started_with_regular_waiting": sum(
                rep["protections_started_with_regular_waiting"] for rep in load
            ),
        }
    waves = [wave for repetition in repetitions for wave in repetition["waves"]]
    calls = [call for wave in waves for call in wave["calls"]]
    eligible = [call for call in calls if call["eligible_before_offer"]]
    eligible_committed = [call for call in eligible if call["status"] == "committed"]
    committed = [call for call in calls if call["status"] == "committed"]
    protections = [item for wave in waves for item in wave["protections"]]
    claims = [item["durable_claim_ns"] for item in protections if "durable_claim_ns" in item]
    effects = [item["fake_effect_ns"] for item in protections if "fake_effect_ns" in item]
    reconciliations = [item for wave in waves for item in wave["protection_reconciliations"]]
    signal = [wave["signal_ns"] for wave in waves]
    durable_skew = []
    for wave in waves:
        timestamps = [
            call["durable_commit_ns"] for call in wave["calls"] if "durable_commit_ns" in call
        ]
        if len(timestamps) >= 2:
            durable_skew.append(max(timestamps) - min(timestamps))
    first_seed = repetitions[0]["seed_ns"]
    elapsed = sum(rep["elapsed_ns"] for rep in repetitions)
    shadow = [call["shadow"]["comparison"] for call in calls if "shadow" in call]
    scoped: Counter[str] = Counter()
    for repetition in repetitions:
        scoped.update(repetition.get("scoped_preflight", {}))
    writes = [
        sample["write_hold_ns"]
        for wave in waves
        for sample in wave.get("writer_samples", [])
        if "write_hold_ns" in sample
    ]
    return {
        "file": path.name,
        "configuration": meta,
        "repetitions": len(repetitions),
        "waves": len(waves),
        "offered": len(calls),
        "eligible": len(eligible),
        "eligible_committed": len(eligible_committed),
        "eligible_outcomes": dict(Counter(call["status"] for call in eligible)),
        "all_outcomes": dict(Counter(call["status"] for call in calls)),
        "reasons": dict(Counter(call["reason"] for call in calls)),
        "fully_eligible_waves": sum(
            all(call["eligible_before_offer"] for call in wave["calls"]) for wave in waves
        ),
        "fully_eligible_complete_waves": sum(
            all(
                call["eligible_before_offer"] and call["status"] == "committed"
                for call in wave["calls"]
            )
            for wave in waves
        ),
        "eligible_complete_waves": sum(
            any(call["eligible_before_offer"] for call in wave["calls"])
            and all(
                call["status"] == "committed"
                for call in wave["calls"]
                if call["eligible_before_offer"]
            )
            for wave in waves
        ),
        "all_terminal_ms": percentiles([call["elapsed_ns"] for call in calls]),
        "committed_terminal_ms": percentiles([call["elapsed_ns"] for call in committed]),
        "offer_to_durable_ms": percentiles(
            [call["offer_to_commit_ns"] for call in committed if "offer_to_commit_ns" in call]
        ),
        "durable_commit_skew_ms": percentiles(durable_skew),
        "durable_commit_skew_samples": len(durable_skew),
        "durable_commits_observed": sum("offer_to_commit_ns" in call for call in committed),
        "signal_ms": percentiles(signal),
        "complete_durable_signal_ms": percentiles(
            [
                wave["complete_signal_commit_ns"]
                for wave in waves
                if wave.get("complete_signal_commit_ns") is not None
            ]
        ),
        "complete_durable_waves": sum(
            wave.get("complete_signal_commit_ns") is not None for wave in waves
        ),
        "writer_hold_ms": percentiles(writes),
        "scoped_preflight": dict(scoped),
        "shadow_outcomes": dict(Counter(item["outcome"] for item in shadow)),
        "shadow_reasons": dict(Counter(item["reason"] for item in shadow)),
        "signal_window_commits_per_second": (
            len(eligible_committed) * 1_000_000_000 / sum(signal) if sum(signal) else None
        ),
        "end_to_end_commits_per_second_including_seed": (
            len(eligible_committed) * 1_000_000_000 / (elapsed + first_seed)
            if elapsed + first_seed
            else None
        ),
        "protection_offered": len(protections),
        "protection_outcomes": dict(Counter(item["status"] for item in protections)),
        "claim_ms": percentiles(claims),
        "claims_observed": len(claims),
        "claims_unobserved": len(protections) - len(claims),
        "claims_over_500ms": sum(value > 500_000_000 for value in claims),
        "fake_effect_ms": percentiles(effects),
        "fake_effects_observed": len(effects),
        "reconciliation_ms": percentiles(
            [item["elapsed_ns"] for item in reconciliations if "elapsed_ns" in item]
        ),
        "reconciliation_outcomes": dict(Counter(item["status"] for item in reconciliations)),
        "maintenance_updates": sum(
            wave["maintenance"]["updates"] for wave in waves if wave["maintenance"]
        ),
        "maintenance_limit_hits": sum(
            bool(wave["maintenance"]["limit_reached"]) for wave in waves if wave["maintenance"]
        ),
        "refresh_ms": percentiles(
            [wave["preparation"]["refresh_ns"] for wave in waves if wave["preparation"] is not None]
        ),
        "reopen_ms": percentiles([rep["reopen_ns"] for rep in repetitions]),
        "checkpoint_ms": percentiles(
            [rep["checkpoint_ns"] for rep in repetitions if rep["checkpoint"] is not None]
        ),
        "max_rss_bytes": max(
            repetitions[0]["seed_peaks"]["rss"],
            *(rep["sampled_peaks"]["rss"] for rep in repetitions),
        ),
        "seed_cpu_ns": repetitions[0]["seed_cpu_ns"],
        "seed_page_faults": repetitions[0]["seed_page_faults"],
        "seed_process_io": repetitions[0]["seed_process_io"],
        "seed_peaks": repetitions[0]["seed_peaks"],
        "max_process_pagefile_or_swap_bytes": max(
            rep["sampled_peaks"]["process_pagefile"] for rep in repetitions
        ),
        "max_database_bytes": max(rep["sampled_peaks"]["db"] for rep in repetitions),
        "max_journal_bytes": max(rep["sampled_peaks"]["journal"] for rep in repetitions),
        "max_wal_bytes": max(rep["sampled_peaks"]["wal"] for rep in repetitions),
        "process_page_faults": sum(rep["process_page_faults"] for rep in repetitions),
        "process_cpu_ns": sum(rep["process_cpu_ns"] for rep in repetitions),
        "process_io": {
            key: sum(rep["process_io"][key] for rep in repetitions)
            for key in repetitions[0]["process_io"]
        },
        "min_system_available_physical": min(
            (
                rep["sampled_peaks"]["min_available_physical"]
                for rep in repetitions
                if rep["sampled_peaks"]["min_available_physical"] is not None
            ),
            default=None,
        ),
        "min_system_available_pagefile_or_swap": min(
            (
                rep["sampled_peaks"]["min_available_pagefile"]
                for rep in repetitions
                if rep["sampled_peaks"]["min_available_pagefile"] is not None
            ),
            default=None,
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve(strict=True)
    plan = json.loads((directory / "plan.json").read_text(encoding="utf-8"))
    if "manifest" in plan:
        verify = runpy.run_path(str(Path(__file__).with_name("run_p77_matrix.py")))["verified_rows"]
        missing_workloads = []
        conflicts = []
        completed = 0
        for cell, workload in enumerate(plan["manifest"], 1):
            paths = sorted(directory.glob(f"cell-{cell:04d}-{workload['phase']}-attempt-*.jsonl"))
            valid = [(path, rows) for path in paths if (rows := verify(path, workload)) is not None]
            if len(valid) == 1:
                completed += 1
                print(json.dumps(summarize(*valid[0])), flush=True)
            else:
                missing_workloads.append({"cell": cell, "attempts": len(paths), **workload})
                if valid:
                    conflicts.append(cell)
        print(
            json.dumps(
                {
                    "type": "matrix_completion",
                    "expected": len(plan["manifest"]),
                    "completed": completed,
                    "stage": plan["stage"],
                    "missing_workloads": missing_workloads,
                    "conflicts": conflicts,
                }
            ),
            flush=True,
        )
        return
    expected = int(plan["cells"])
    missing = []
    conflicts = []
    completed = 0
    for cell in range(1, expected + 1):
        candidates = []
        for phase in ("p76", "p77"):
            paths = sorted(directory.glob(f"cell-{cell:04d}-{phase}-attempt-*.jsonl"), reverse=True)
            for path in paths:
                try:
                    rows = [
                        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                    ]
                    metadata = rows[0] if rows else {}
                    marker = json.loads(path.with_suffix(".done.json").read_text(encoding="utf-8"))
                    repetitions = metadata.get("repetitions")
                    revision = plan["baseline"] if phase == "p76" else plan["candidate"]
                    if (
                        marker.get("exit_code") != 0
                        or marker.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest()
                        or type(repetitions) is not int
                        or len(rows) != repetitions + 1
                        or [row.get("repetition") for row in rows[1:]]
                        != list(range(1, repetitions + 1))
                        or metadata.get("phase") != phase
                        or metadata.get("isolation") != "controlled"
                        or metadata.get("revision") != revision
                        or metadata.get("fixture_revision") != plan["baseline"]
                        or metadata.get("lockfile_sha256") != plan["lockfile_sha256"]
                        or metadata.get("harness_revision") != plan["candidate"]
                        or metadata.get("driver_sha256") != plan["driver_sha256"]
                        or metadata.get("cell_runner_sha256") != plan["worker_sha256"]
                    ):
                        continue
                    candidates.append(summarize(path, rows))
                    break
                except OSError, ValueError, KeyError, TypeError:
                    continue
        if len(candidates) == 1:
            completed += 1
            print(json.dumps(candidates[0]), flush=True)
        elif candidates:
            conflicts.append(cell)
        else:
            missing.append(cell)
    print(
        json.dumps(
            {
                "type": "matrix_completion",
                "expected": expected,
                "completed": completed,
                "missing": missing,
                "conflicts": conflicts,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
