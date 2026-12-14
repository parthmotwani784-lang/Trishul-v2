"""Plan or run the complete matched P7.6/P7.7 synthetic benchmark matrix."""

import argparse
import hashlib
import itertools
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns

COUNTS = (1, 5, 8, 10, 25, 32, 50, 100)
POSITIONS = (0, 20, 100)
PORTFOLIOS = ("independent", "shared")
TRAFFIC = ("normal", "burst")
POLICIES = ("manual", "automatic", "hybrid", "news")
JOURNALS = ("delete", "wal")
BASELINE = "e3514c79cfa668af520a775876745d43460fc594"
TAIL_CASES = (
    (1, 0, "independent", "normal", "manual", "delete"),
    (100, 0, "shared", "burst", "manual", "delete"),
    (100, 100, "shared", "burst", "hybrid", "wal"),
    (50, 20, "independent", "burst", "news", "delete"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-root", type=Path, required=True)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--candidate-revision", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--cell-timeout-seconds", type=int, default=7200)
    args = parser.parse_args()
    if sys.version_info[:3] != (3, 14, 11):
        raise ValueError("Expected the approved standard CPython 3.14.11 interpreter")
    if not 60 <= args.cell_timeout_seconds <= 14400:
        raise ValueError("Cell timeout must be between one minute and four hours")
    baseline = args.baseline_root.resolve(strict=True)
    candidate = args.candidate_root.resolve(strict=True)
    runner_root = Path(__file__).resolve().parents[1]
    if runner_root != candidate:
        raise ValueError("Run the matrix from the candidate checkout")
    worker = runner_root / "scripts" / "benchmark_p77_cell.py"
    baseline_lock = hashlib.sha256((baseline / "uv.lock").read_bytes()).hexdigest()
    candidate_lock = hashlib.sha256((candidate / "uv.lock").read_bytes()).hexdigest()
    if baseline_lock != candidate_lock:
        raise ValueError("Matched workloads require identical locked dependencies")
    combinations = tuple(
        itertools.product(COUNTS, POSITIONS, PORTFOLIOS, TRAFFIC, POLICIES, JOURNALS)
    )
    cells = tuple((*item, 3, 4) for item in combinations) + tuple(
        (*item, 5, 20) for item in TAIL_CASES
    )
    plan = {
        "baseline": BASELINE,
        "lockfile_sha256": baseline_lock,
        "matrix_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "worker_sha256": hashlib.sha256(worker.read_bytes()).hexdigest(),
        "driver_sha256": hashlib.sha256(
            (runner_root / "scripts" / "benchmark_integrated_guardian.py").read_bytes()
        ).hexdigest(),
        "candidate": args.candidate_revision,
        "account_counts": COUNTS,
        "positions": POSITIONS,
        "portfolios": PORTFOLIOS,
        "traffic": TRAFFIC,
        "policies": POLICIES,
        "journals": JOURNALS,
        "variants_per_phase": len(combinations),
        "cells": len(cells) * 2,
        "tail_cases_per_phase": TAIL_CASES,
        "tail_repetitions_per_cell": 5,
        "tail_waves_per_repetition": 20,
        "independent_repetitions_per_cell": 3,
        "waves_per_repetition": 4,
        "simultaneous_protective_actions_per_repetition": 2,
        "auxiliary_protective_accounts_per_cell": 2,
        "protective_wave": 1,
        "observation_note": "100-account cells offer 1200 account observations",
    }
    print(json.dumps(plan), flush=True)
    if not args.execute:
        return
    if args.output is None:
        raise ValueError("An output directory outside both repositories is required")
    output = args.output.resolve()
    if (
        output == candidate
        or candidate in output.parents
        or output == baseline
        or baseline in output.parents
    ):
        raise ValueError("Benchmark output must be outside both source repositories")
    for source, revision in ((baseline, BASELINE), (candidate, args.candidate_revision)):
        current = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
        ).strip()
        status = subprocess.check_output(
            ["git", "-C", str(source), "status", "--porcelain"], text=True
        ).strip()
        if current != revision or status:
            raise ValueError("Controlled execution requires the exact clean source revisions")
    plan_file = output / "plan.json"
    if args.resume:
        previous = json.loads(plan_file.read_text(encoding="utf-8"))
        if previous != json.loads(json.dumps(plan)):
            raise ValueError("Saved plan differs from the requested sources or harness")
    else:
        output.mkdir(parents=True, exist_ok=False)
        plan_file.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    index = 0
    for cell, (
        count,
        positions,
        portfolio,
        traffic,
        policy,
        journal,
        repetitions,
        waves,
    ) in enumerate(cells):
        phases = (("p76", baseline, BASELINE), ("p77", candidate, args.candidate_revision))
        if cell % 2:
            phases = tuple(reversed(phases))
        for phase, source, revision in phases:
            index += 1
            prefix = f"cell-{index:04d}-{phase}-attempt-"
            attempts = sorted(output.glob(prefix + "*.jsonl"))
            complete = False
            for prior in attempts:
                try:
                    rows = [
                        json.loads(line) for line in prior.read_text(encoding="utf-8").splitlines()
                    ]
                    marker = json.loads(prior.with_suffix(".done.json").read_text(encoding="utf-8"))
                    complete = (
                        marker.get("exit_code") == 0
                        and marker.get("sha256") == hashlib.sha256(prior.read_bytes()).hexdigest()
                        and len(rows) == repetitions + 1
                        and rows[0].get("isolation") == "controlled"
                        and rows[0].get("revision") == revision
                        and rows[0].get("accounts") == count
                        and rows[0].get("positions") == positions
                        and rows[0].get("portfolio") == portfolio
                        and rows[0].get("traffic") == traffic
                        and rows[0].get("policy") == policy
                        and rows[0].get("journal") == journal
                        and rows[0].get("fixture_revision") == BASELINE
                        and rows[0].get("lockfile_sha256") == plan["lockfile_sha256"]
                        and rows[0].get("harness_revision") == args.candidate_revision
                        and rows[0].get("driver_sha256") == plan["driver_sha256"]
                        and rows[0].get("cell_runner_sha256") == plan["worker_sha256"]
                        and rows[0].get("repetitions") == repetitions
                        and rows[0].get("waves") == waves
                        and [row.get("repetition") for row in rows[1:]]
                        == list(range(1, repetitions + 1))
                    )
                except OSError, ValueError:
                    continue
                if complete:
                    break
            if complete:
                print(json.dumps({"cell": index, "phase": phase, "reused": prior.name}), flush=True)
                continue
            if (
                hashlib.sha256(worker.read_bytes()).hexdigest() != plan["worker_sha256"]
                or hashlib.sha256(
                    (runner_root / "scripts" / "benchmark_integrated_guardian.py").read_bytes()
                ).hexdigest()
                != plan["driver_sha256"]
                or hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != plan["matrix_sha256"]
            ):
                raise RuntimeError("The benchmark harness changed during the run")
            attempt = len(attempts) + 1
            result = output / f"{prefix}{attempt:03d}.jsonl"
            error = output / f"{prefix}{attempt:03d}.stderr"
            command = [
                sys.executable,
                "-I",
                "-B",
                str(worker),
                "--source-root",
                str(source),
                "--fixture-root",
                str(baseline),
                "--revision",
                revision,
                "--fixture-revision",
                BASELINE,
                "--phase",
                phase,
                "--accounts",
                str(count),
                "--positions",
                str(positions),
                "--portfolio",
                portfolio,
                "--traffic",
                traffic,
                "--policy",
                policy,
                "--journal",
                journal,
                "--waves",
                str(waves),
                "--repetitions",
                str(repetitions),
                "--label",
                "controlled",
            ]
            began = perf_counter_ns()
            with result.open("x", encoding="utf-8", newline="\n") as stdout:
                with error.open("x", encoding="utf-8", newline="\n") as stderr:
                    completed = subprocess.run(
                        command,
                        stdout=stdout,
                        stderr=stderr,
                        timeout=args.cell_timeout_seconds,
                        check=False,
                        text=True,
                    )
            print(
                json.dumps(
                    {
                        "cell": index,
                        "phase": phase,
                        "accounts": count,
                        "positions": positions,
                        "portfolio": portfolio,
                        "traffic": traffic,
                        "policy": policy,
                        "journal": journal,
                        "repetitions": repetitions,
                        "waves_per_repetition": waves,
                        "elapsed_ns": perf_counter_ns() - began,
                        "exit_code": completed.returncode,
                        "output": result.name,
                    }
                ),
                flush=True,
            )
            if completed.returncode != 0:
                raise RuntimeError(f"Cell {index} failed; inspect {error}")
            marker = result.with_suffix(".done.json")
            with marker.open("x", encoding="utf-8", newline="\n") as done:
                json.dump(
                    {
                        "exit_code": completed.returncode,
                        "sha256": hashlib.sha256(result.read_bytes()).hexdigest(),
                    },
                    done,
                )
                done.write("\n")


if __name__ == "__main__":
    main()
