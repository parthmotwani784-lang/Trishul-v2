"""Plan or run the complete matched P7.6/P7.7 synthetic benchmark matrix."""

import argparse
import hashlib
import itertools
import json
import os
import runpy
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter_ns
from typing import Any

COUNTS = (1, 5, 8, 10, 25, 32, 50, 100)
POSITIONS = (0, 20, 100)
PORTFOLIOS = ("independent", "shared")
TRAFFIC = ("normal", "burst")
POLICIES = ("manual", "automatic", "hybrid", "news")
JOURNALS = ("delete", "wal")
BASELINE = "e3514c79cfa668af520a775876745d43460fc594"
FOCUSED_RUNTIME = "dd23844cbd771d2708f196fd2c12f061f3ac1940"
FOCUSED = tuple(
    (count, 0, portfolio, traffic, "manual", "delete", 3, 4)
    for count, portfolio, traffic in (
        (1, "independent", "normal"),
        (5, "independent", "burst"),
        (5, "shared", "burst"),
        (10, "independent", "burst"),
        (10, "shared", "burst"),
    )
)
TAIL_CASES = (
    (1, 0, "independent", "normal", "manual", "delete"),
    (100, 0, "shared", "burst", "manual", "delete"),
    (100, 100, "shared", "burst", "hybrid", "wal"),
    (50, 20, "independent", "burst", "news", "delete"),
)

STAGES = {
    "A": (
        (1, 0, "independent", "normal", "manual", "delete"),
        (1, 20, "shared", "burst", "hybrid", "wal"),
        (5, 20, "independent", "normal", "automatic", "wal"),
        (5, 20, "shared", "burst", "manual", "delete"),
        (10, 20, "independent", "burst", "news", "delete"),
        (10, 20, "shared", "normal", "hybrid", "wal"),
    ),
    "B": (
        (10, 20, "shared", "burst", "hybrid", "delete"),
        (10, 20, "independent", "normal", "automatic", "wal"),
        (25, 20, "shared", "burst", "hybrid", "wal"),
        (25, 20, "independent", "normal", "automatic", "delete"),
    ),
    "C": (
        (50, 100, "shared", "burst", "hybrid", "delete"),
        (50, 100, "independent", "burst", "news", "wal"),
        (100, 100, "shared", "burst", "hybrid", "wal"),
        (100, 100, "independent", "burst", "manual", "delete"),
    ),
}


def stage_cells(stage: str) -> tuple[tuple[int, int, str, str, str, str, int, int], ...]:
    if stage == "D":
        return tuple(
            (1, 1, "independent", "burst", "manual", journal, 3, 20) for journal in JOURNALS
        )
    combinations = tuple(
        itertools.product(COUNTS, POSITIONS, PORTFOLIOS, TRAFFIC, POLICIES, JOURNALS)
    )
    if stage in STAGES:
        return tuple((*item, 3, 4) for item in STAGES[stage])
    selected = set(itertools.chain.from_iterable(STAGES.values())) if stage == "E" else set()
    return tuple((*item, 3, 4) for item in combinations if item not in selected) + tuple(
        (*item, 5, 20) for item in TAIL_CASES
    )


def verified_rows(path: Path, expected: dict[str, Any]) -> list[dict[str, Any]] | None:
    try:
        raw = path.read_bytes()
        marker = json.loads(path.with_suffix(".done.json").read_text(encoding="utf-8"))
        if marker != {"exit_code": 0, "sha256": hashlib.sha256(raw).hexdigest()}:
            return None
        rows = [json.loads(line) for line in raw.splitlines()]
        if not rows or not all(isinstance(row, dict) for row in rows):
            return None
        repetitions = expected["repetitions"]
        if (
            any(rows[0].get(key) != value for key, value in expected.items())
            or len(rows) != repetitions + 1
            or [row.get("repetition") for row in rows[1:]] != list(range(1, repetitions + 1))
        ):
            return None
        waves = expected["waves"]
        for row in rows[1:]:
            if expected["workload"] == "sustained":
                load = row["sustained"]
                if (
                    len(load["regular"]) != waves
                    or len(load["protections"]) != waves * 8
                    or len(load["reconciliations"]) != waves * 8
                ):
                    return None
            elif len(row["waves"]) != waves or any(
                len(wave["calls"]) != expected["accounts"] for wave in row["waves"]
            ):
                return None
        return rows
    except OSError, ValueError, KeyError, TypeError:
        return None


def checkpoint_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(".pending")
    with temporary.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def treatments(
    focused: bool, index: int, count: int, portfolio: str
) -> tuple[tuple[str, str, int, bool], ...]:
    if not focused:
        old = (("p76", "baseline", 0, False), ("p77", "baseline", 0, False))
        return tuple(reversed(old)) if index % 2 else old
    cap = count if portfolio == "shared" else 2
    arms: tuple[tuple[str, int], ...] = (
        ("baseline", 0),
        ("scoped", 0),
        ("shadow", 0),
        ("grouped", cap),
    )
    if portfolio == "shared":
        arms += (("grouped", 2),)
    rotated = arms[index % len(arms) :] + arms[: index % len(arms)]
    return tuple(
        ("p77", arm, bound, uncontended) for uncontended in (False, True) for arm, bound in rotated
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-root", type=Path, required=True)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--candidate-revision", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--focused-comparison", action="store_true")
    parser.add_argument("--isolation-confirmed", action="store_true")
    parser.add_argument("--stage", choices=("A", "B", "C", "D", "E", "all"), default="all")
    parser.add_argument("--cell-timeout-seconds", type=int, default=7200)
    args = parser.parse_args()
    if args.focused_comparison and args.stage != "all":
        parser.error("The focused comparison has a fixed cohort list")
    if args.focused_comparison and args.execute and not args.isolation_confirmed:
        parser.error("Controlled execution requires explicit isolation confirmation")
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
    fixture_lock = hashlib.sha256((baseline / "uv.lock").read_bytes()).hexdigest()
    candidate_lock = hashlib.sha256((candidate / "uv.lock").read_bytes()).hexdigest()
    if not args.focused_comparison and fixture_lock != candidate_lock:
        raise ValueError("Matched workloads require identical locked dependencies")
    combinations = tuple(
        itertools.product(COUNTS, POSITIONS, PORTFOLIOS, TRAFFIC, POLICIES, JOURNALS)
    )
    cells = FOCUSED if args.focused_comparison else stage_cells(args.stage)
    harness = tuple(
        runner_root / "scripts" / name
        for name in (
            "benchmark_integrated_guardian.py",
            "benchmark_p77_protection.py",
            "benchmark_risk_storage.py",
            "benchmark_policy_integration.py",
        )
    )
    if args.focused_comparison:
        harness += (
            runner_root / "scripts" / "benchmark_p77_arms.py",
            runner_root / "scripts" / "p77_guardian_shadow.py",
            runner_root / "scripts" / "summarize_p77_matrix.py",
        )
    harness_hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in harness}
    plan = {
        "stage": "focused-comparison" if args.focused_comparison else args.stage,
        "workloads": cells,
        "harness_sha256": harness_hashes,
        "baseline": BASELINE,
        "lockfile_sha256": candidate_lock,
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
        "selected_workloads_per_phase": len(cells),
        "cells": len(cells) * 2,
        "tail_cases_per_phase": TAIL_CASES,
        "tail_repetitions_per_cell": 5,
        "tail_waves_per_repetition": 20,
        "independent_repetitions_per_cell": 3,
        "waves_per_repetition": 4,
        "simultaneous_protective_actions_per_repetition": 8 if args.stage == "D" else 2,
        "auxiliary_protective_accounts_per_cell": 160 if args.stage == "D" else 2,
        "protective_wave": 1,
        "observation_note": "100-account cells offer 1200 account observations",
    }
    manifest = []
    for idx, workload in enumerate(cells):
        for phase, arm, cap, uncontended in treatments(
            args.focused_comparison, idx, workload[0], workload[2]
        ):
            manifest.append(
                {
                    **dict(
                        zip(
                            (
                                "accounts",
                                "positions",
                                "portfolio",
                                "traffic",
                                "policy",
                                "journal",
                                "repetitions",
                                "waves",
                            ),
                            workload,
                            strict=True,
                        )
                    ),
                    "phase": phase,
                    "revision": BASELINE if phase == "p76" else args.candidate_revision,
                    "isolation": "controlled",
                    "fixture_revision": BASELINE,
                    "lockfile_sha256": candidate_lock,
                    "harness_revision": args.candidate_revision,
                    "driver_sha256": plan["driver_sha256"],
                    "cell_runner_sha256": plan["worker_sha256"],
                    "workload": "sustained"
                    if args.stage == "D"
                    else "uncontended"
                    if uncontended
                    else "matrix",
                }
            )
            if args.focused_comparison:
                manifest[-1].update(
                    {
                        "arm": arm,
                        "group_cap": cap,
                        "fixture_timing": "coherent",
                        "arms_sha256": harness_hashes["benchmark_p77_arms.py"],
                        "shadow_sha256": harness_hashes["p77_guardian_shadow.py"],
                    }
                )
    plan["manifest"] = manifest
    plan["cells"] = len(manifest)
    if args.focused_comparison:
        plan.update(
            {
                "runtime_anchor": FOCUSED_RUNTIME,
                "fixture_lockfile_sha256": fixture_lock,
                "account_counts": (1, 5, 10),
                "positions": (0,),
                "policies": ("manual",),
                "journals": ("delete",),
                "variants_per_phase": len(cells),
                "tail_cases_per_phase": (),
            }
        )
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
    if args.focused_comparison:
        trees = [
            subprocess.check_output(
                ["git", "-C", str(candidate), "rev-parse", f"{revision}:src"], text=True
            ).strip()
            for revision in (FOCUSED_RUNTIME, args.candidate_revision)
        ]
        if trees[0] != trees[1]:
            raise ValueError("The focused arms require the reviewed runtime source tree")
    plan_file = output / "plan.json"
    if args.resume:
        previous = json.loads(plan_file.read_text(encoding="utf-8"))
        if previous != json.loads(json.dumps(plan)):
            raise ValueError("Saved plan differs from the requested sources or harness")
    else:
        output.mkdir(parents=True, exist_ok=False)
        checkpoint_json(plan_file, plan)
    summarize = (
        runpy.run_path(str(worker.with_name("summarize_p77_matrix.py")))["summarize"]
        if args.focused_comparison
        else None
    )
    summaries = []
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
        for phase, arm, cap, uncontended in treatments(
            args.focused_comparison, cell, count, portfolio
        ):
            source, revision = (
                (baseline, BASELINE) if phase == "p76" else (candidate, args.candidate_revision)
            )
            index += 1
            if (output / "PAUSE").exists():
                print(json.dumps({"paused_before_cell": index}), flush=True)
                return
            prefix = f"cell-{index:04d}-{phase}-attempt-"
            attempts = sorted(output.glob(prefix + "*.jsonl"))
            prior = next(
                (
                    (path, rows)
                    for path in attempts
                    if (rows := verified_rows(path, manifest[index - 1])) is not None
                ),
                None,
            )
            if prior is not None:
                path, rows = prior
                if summarize is not None:
                    summaries.append({"cell": index, **summarize(path, rows)})
                print(json.dumps({"cell": index, "phase": phase, "reused": path.name}), flush=True)
                continue
            if (
                hashlib.sha256(worker.read_bytes()).hexdigest() != plan["worker_sha256"]
                or hashlib.sha256(
                    (runner_root / "scripts" / "benchmark_integrated_guardian.py").read_bytes()
                ).hexdigest()
                != plan["driver_sha256"]
                or hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != plan["matrix_sha256"]
                or any(
                    hashlib.sha256(path.read_bytes()).hexdigest() != harness_hashes[path.name]
                    for path in harness
                )
                or hashlib.sha256((candidate / "uv.lock").read_bytes()).hexdigest()
                != candidate_lock
                or hashlib.sha256((baseline / "uv.lock").read_bytes()).hexdigest() != fixture_lock
            ):
                raise RuntimeError("The benchmark harness changed during the run")
            attempt = max((int(path.stem.rsplit("-", 1)[1]) for path in attempts), default=0) + 1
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
            if args.stage == "D":
                command.append("--sustained")
            if args.focused_comparison:
                command.extend(
                    ("--fixture-timing", "coherent", "--arm", arm, "--isolation-confirmed")
                )
                if cap:
                    command.extend(("--group-cap", str(cap)))
                if uncontended:
                    command.append("--uncontended")
            print(
                json.dumps(
                    {
                        "started_cell": index,
                        "phase": phase,
                        "output": result.name,
                        "at_utc": datetime.now(UTC).isoformat(),
                    }
                ),
                flush=True,
            )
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
                    os.fsync(stdout.fileno())
                    os.fsync(stderr.fileno())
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
            checkpoint_json(
                marker,
                {
                    "exit_code": completed.returncode,
                    "sha256": hashlib.sha256(result.read_bytes()).hexdigest(),
                },
            )
            rows = verified_rows(result, manifest[index - 1])
            if rows is None:
                marker.rename(marker.with_suffix(".invalid"))
                raise RuntimeError(f"Cell {index} returned invalid evidence")
            if summarize is not None:
                summaries.append({"cell": index, **summarize(result, rows)})
    if summarize is not None:
        checkpoint_json(output / "summary.json", {"cells": summaries})


if __name__ == "__main__":
    main()
