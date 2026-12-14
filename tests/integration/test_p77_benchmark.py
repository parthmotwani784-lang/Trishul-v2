"""Exercise the common offline P7.7 benchmark harness end to end."""

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
@pytest.mark.parametrize(("traffic", "journal"), [("normal", "wal"), ("burst", "delete")])
def test_cell_records_updates_protection_and_resources(traffic, journal):
    revision = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    command = [
        sys.executable,
        "-I",
        "-B",
        str(ROOT / "scripts" / "benchmark_p77_cell.py"),
        "--source-root",
        str(ROOT),
        "--fixture-root",
        str(ROOT),
        "--revision",
        revision,
        "--fixture-revision",
        revision,
        "--phase",
        "p77",
        "--accounts",
        "1",
        "--positions",
        "0",
        "--portfolio",
        "independent",
        "--traffic",
        traffic,
        "--journal",
        journal,
        "--waves",
        "1",
        "--repetitions",
        "1",
    ]
    output = subprocess.check_output(command, text=True, timeout=90, cwd=ROOT)
    metadata, observation = (json.loads(line) for line in output.splitlines())
    assert metadata["isolation"] == "non-isolated"
    assert metadata["revision"] == revision
    assert metadata["auxiliary_protection_accounts"] == 2
    assert observation["pragmas"]["journal_mode"] == journal
    assert observation["pragmas"]["synchronous"] == (2 if journal == "wal" else 3)
    assert observation["process_cpu_ns"] > 0 and observation["sampled_peaks"]["rss"] > 0
    assert observation["seed_cpu_ns"] > 0 and observation["seed_peaks"]["rss"] > 0
    assert observation["seed_process_io"] and "seed_page_faults" in observation
    assert "process_page_faults" in observation and observation["process_io"]
    wave = observation["waves"][0]
    assert len(wave["calls"]) == 1
    for call in wave["calls"]:
        if call["status"] == "committed":
            assert call["offer"] <= call["durable_commit_ns"] <= call["end"]
            assert call["offer_to_commit_ns"] == call["durable_commit_ns"] - call["offer"]
    assert wave["maintenance"]["updates"] >= 1
    assert len(wave["protections"]) == 2
    assert all(item["status"] == "committed" for item in wave["protections"])
    assert all(item["durable_claim_ns"] >= 0 for item in wave["protections"])
    summarize = runpy.run_path(str(ROOT / "scripts" / "summarize_p77_matrix.py"))["summarize"]
    summary = summarize(Path("synthetic-cell.jsonl"), [metadata, observation])
    assert summary["offered"] == 1 and summary["protection_offered"] == 2
    assert summary["maintenance_updates"] >= 1
    assert summary["all_terminal_ms"]["max"] >= 0
    assert summary["claim_ms"]["max"] >= 0
    assert sum(summary["all_outcomes"].values()) == summary["offered"]


@pytest.mark.integration
def test_matrix_summary_reports_missing_and_corrupt_cells(tmp_path):
    plan = {
        "cells": 2,
        "baseline": "baseline",
        "candidate": "candidate",
        "driver_sha256": "driver",
        "worker_sha256": "worker",
    }
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (tmp_path / "cell-0001-p76-attempt-001.jsonl").write_text("{incomplete", encoding="utf-8")
    output = subprocess.check_output(
        [sys.executable, "-B", str(ROOT / "scripts" / "summarize_p77_matrix.py"), str(tmp_path)],
        text=True,
        timeout=15,
        cwd=ROOT,
    )
    completion = json.loads(output)
    assert completion == {
        "type": "matrix_completion",
        "expected": 2,
        "completed": 0,
        "missing": [1, 2],
        "conflicts": [],
    }


@pytest.mark.integration
def test_matrix_plan_covers_all_requested_dimensions():
    revision = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    output = subprocess.check_output(
        [
            sys.executable,
            "-B",
            str(ROOT / "scripts" / "run_p77_matrix.py"),
            "--baseline-root",
            str(ROOT),
            "--candidate-root",
            str(ROOT),
            "--candidate-revision",
            revision,
        ],
        text=True,
        timeout=15,
        cwd=ROOT,
    )
    plan = json.loads(output)
    assert plan["account_counts"] == [1, 5, 8, 10, 25, 32, 50, 100]
    assert plan["positions"] == [0, 20, 100]
    assert set(plan["portfolios"]) == {"shared", "independent"}
    assert set(plan["traffic"]) == {"normal", "burst"}
    assert set(plan["journals"]) == {"delete", "wal"}
    assert set(plan["policies"]) == {"manual", "automatic", "hybrid", "news"}
    assert plan["cells"] == 1544
    assert plan["tail_repetitions_per_cell"] * plan["tail_waves_per_repetition"] == 100
