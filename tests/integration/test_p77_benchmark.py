"""Exercise the common offline P7.7 benchmark harness end to end."""

import json
import runpy
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("field", "target"),
    [
        ("session", "observation"),
        ("enrollment", "policy"),
        ("checkpoint", "observation"),
        ("registry", "observation"),
        ("reconciliation", "observation"),
        ("available_margin", "observation"),
        ("connected", "observation"),
    ],
)
def test_guardian_diagnostic_names_each_evidence_mismatch(field, target):
    bench = runpy.run_path(str(ROOT / "scripts" / "benchmark_integrated_guardian.py"))
    observation = SimpleNamespace(
        session="session",
        checkpoint="checkpoint",
        registry="registry",
        reconciliation="reconciliation",
        available_margin=100,
        connected=True,
    )
    policy = SimpleNamespace(enrollment="enrollment")
    request = SimpleNamespace(session="session", snapshot=SimpleNamespace(available_margin=100))
    admission = SimpleNamespace(
        enrollment="enrollment",
        checkpoint="checkpoint",
        registry="registry",
        reconciliation="reconciliation",
    )
    assert bench["guardian_mismatches"](observation, policy, request, admission) == []
    setattr(
        observation if target == "observation" else policy,
        field,
        False if field == "connected" else "changed",
    )
    expected = "connectivity" if field == "connected" else field
    assert bench["guardian_mismatches"](observation, policy, request, admission) == [expected]


@pytest.mark.integration
@pytest.mark.parametrize("portfolio", ["independent", "shared"])
def test_matched_replay_fixes_inputs_and_retains_actual_outcomes(portfolio):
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
        "5",
        "--positions",
        "0",
        "--portfolio",
        portfolio,
        "--traffic",
        "burst",
        "--journal",
        "delete",
        "--waves",
        "1",
        "--repetitions",
        "1",
        "--fixture-timing",
        "coherent",
        "--matched-offset-ms",
        "1",
        "--instrument",
        "--guardian-diagnostics",
        "--arm",
    ]
    pairs = []
    for arm in ("baseline", "scoped", "guarded", "fused"):
        output = subprocess.check_output([*command, arm], text=True, timeout=90, cwd=ROOT)
        meta, record = map(json.loads, output.splitlines())
        assert meta["instrumented"] and record["exact_liability_checked_after_reopen"]
        assert meta["guardian_diagnostics"] and isinstance(record["guardian_mismatches"], dict)
        assert record["instrumentation"]["sql"]["outside_select_calls"] > 0
        assert record["exposure_cache"]["misses"] > 0
        profiles = record["instrumentation"]["threads"]
        assert any(p["thread"] == "guardian-priority-fixture" for p in profiles)
        for function in ("canonical_bytes", "record_digest"):
            rows = [row for p in profiles for row in p["functions"] if row[1] == function]
            assert rows and all(
                0 <= exclusive <= inclusive for _, _, _, exclusive, inclusive in rows
            )
        (wave,) = record["waves"]
        if arm in {"guarded", "fused"}:
            assert wave["preparation"]["before_signal_ns"] > 0
            assert len(wave["preparation"]["readiness"]) == 5
        frozen = wave["matched_inputs"]
        assert [c["admission_digest"] for c in wave["calls"]] == frozen["offer_payloads"]
        assert [c["eligible_before_offer"] for c in wave["calls"]] == frozen["eligibility"]
        assert len(frozen["maintenance_payloads"][0]) == 4
        assert len(frozen["protective_payloads"]) == 2
        assert wave["maintenance"]["updates"] == 1
        assert wave["maintenance"]["started_ns"] >= wave["maintenance"]["scheduled_ns"]
        assert [s["stage"] for s in wave["maintenance"]["stages"]] == [
            "assemble",
            "checkpoint",
            "exposure",
            "exposure",
            "guardian",
        ]
        assert all(
            c["restart_outcome"] == "replayed" for c in wave["calls"] if c["status"] == "committed"
        )
        assert all("writer_deadline_missed" in p for p in wave["protections"])
        pairs.append(frozen)
    assert pairs[0] == pairs[1] == pairs[2] == pairs[3]

    parallel = [x for x in command if x not in {"--instrument", "--guardian-diagnostics"}]
    for options in ([], ["--reuse-writer"]):
        args = [*parallel, "fused", "--eligibility-workers", "2", *options]
        output = subprocess.check_output(args, text=True, timeout=120, cwd=ROOT)
        meta, record = map(json.loads, output.splitlines())
        assert meta["reuse_writer"] is bool(options)
        assert record["reader_setup_ns"] > 0
        assert record["exact_liability_checked_after_reopen"]
        assert record["waves"][0]["matched_inputs"] == pairs[0]


@pytest.mark.integration
@pytest.mark.parametrize("coherent", [False, True])
def test_maintenance_evidence_for_future_offers(tmp_path, coherent):
    bench = runpy.run_path(str(ROOT / "scripts" / "benchmark_integrated_guardian.py"))
    ledger, items, books, parts, env = bench["seed"](
        tmp_path / "timing.sqlite", 1, 0, False, "manual", False
    )
    item = items[0]
    admission = env["FIXTURE"]["admission"]
    old = admission(item, parts[0][1])
    assert bench["offered_eligible"](ledger, old)

    env["coherent_fixture"] = coherent
    item.clock.at += timedelta(seconds=2)
    stages = bench["maintain"](ledger, items, books, parts, env)
    assert all(stage["status"] == "committed" for stage in stages)
    fresh = admission(item, parts[0][1])
    latest = item.checkpoint.latest.observation.event_at
    assert tuple(feed.as_of for feed in parts[0][1]) == (latest, latest)
    assert parts[0][2].event_at == latest
    assert (fresh.request.snapshot.observed_at == latest) is coherent
    assert (item.frame.facts.observed_at == latest) is coherent
    assert old.checkpoint != fresh.checkpoint
    assert (old.frame != fresh.frame) is coherent
    from trishul.risk_authority.ledger import _account_key

    with ledger._connect() as connection:
        mismatches = bench["diagnose_guardian"](
            connection, _account_key(old.request.session.account), old.request, old
        )
    assert set(mismatches) == {"checkpoint", "registry", "reconciliation"}
    assert ledger.reserve_policy(old).reason == "guardian_evidence_changed"
    assert ledger.reserve_policy(fresh).status == ("committed" if coherent else "denied")


@pytest.mark.integration
@pytest.mark.parametrize(
    ("traffic", "journal", "sustained", "uncontended", "arm"),
    [
        ("normal", "wal", False, False, "baseline"),
        ("burst", "delete", False, False, "baseline"),
        ("burst", "wal", True, False, "baseline"),
        ("normal", "delete", False, True, "baseline"),
        ("normal", "delete", False, True, "scoped"),
        ("normal", "delete", False, True, "shadow"),
        ("normal", "delete", False, True, "grouped"),
        ("normal", "delete", False, True, "readiness"),
    ],
)
def test_cell_records_updates_protection_and_resources(
    traffic, journal, sustained, uncontended, arm
):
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
        "1" if sustained else "0",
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
        "--arm",
        arm,
    ]
    if sustained:
        command.append("--sustained")
    if uncontended:
        command.append("--uncontended")
    if arm == "grouped":
        command.extend(("--group-cap", "2"))
    output = subprocess.check_output(command, text=True, timeout=90, cwd=ROOT)
    metadata, observation = (json.loads(line) for line in output.splitlines())
    assert metadata["isolation"] == "non-isolated"
    assert metadata["revision"] == revision
    assert metadata["auxiliary_protection_accounts"] == (
        8 if sustained else 0 if uncontended else 2
    )
    assert observation["pragmas"]["journal_mode"] == journal
    assert observation["pragmas"]["synchronous"] == (2 if journal == "wal" else 3)
    assert observation["process_cpu_ns"] > 0 and observation["sampled_peaks"]["rss"] > 0
    assert observation["seed_cpu_ns"] > 0 and observation["seed_peaks"]["rss"] > 0
    assert observation["seed_process_io"] and "seed_page_faults" in observation
    assert "process_page_faults" in observation and observation["process_io"]
    if sustained:
        load = observation["sustained"]
        assert [item["status"] for item in load["regular"]] == ["committed"]
        assert len(load["protections"]) == len(load["reconciliations"]) == 8
        assert all(item["status"] == "committed" for item in load["reconciliations"]), load
        assert all(
            item["offered_ns"] <= item["durable_claim_at_ns"] <= item["fake_effect_at_ns"]
            for item in load["protections"]
        )
        return
    wave = observation["waves"][0]
    assert len(wave["calls"]) == 1
    if uncontended:
        assert metadata["workload"] == "uncontended"
        assert wave["maintenance"] is None and wave["protections"] == []
        (call,) = wave["calls"]
        assert call["eligible_before_offer"] and call["status"] == "committed"
        assert call["restart_outcome"] == "replayed"
        assert wave["complete_signal_commit_ns"] == call["signal_to_commit_ns"]
        assert metadata["arm"] == arm
        if arm == "scoped":
            assert observation["scoped_preflight"]["context_reused"] == 1
        elif arm == "shadow":
            assert call["shadow"]["original_terminal"]["status"] == "committed"
            assert call["shadow"]["comparison"]["outcome"] == "withheld"
            assert call["shadow"]["comparison"]["reason"] == "original_effect_already_recorded"
            assert observation["shadow_replay_ns"] > 0
        elif arm == "grouped":
            (batch,) = wave["writer_samples"]
            assert batch["operation"] == "bounded_cohort" and batch["write_transactions"] == 1
            assert batch["returned_ns"] == call["durable_commit_ns"]
        elif arm == "readiness":
            (readiness,) = wave["preparation"]["readiness"]
            assert readiness["prepared"] and readiness["plan_supplied"]
        summarize = runpy.run_path(str(ROOT / "scripts" / "summarize_p77_matrix.py"))["summarize"]
        summary = summarize(Path("synthetic-cell.jsonl"), [metadata, observation])
        assert summary["offered"] == summary["complete_durable_waves"] == 1
        if arm == "shadow":
            assert summary["shadow_outcomes"] == {"withheld": 1}
        return
    for call in wave["calls"]:
        if call["status"] == "committed":
            assert call["offer"] <= call["durable_commit_ns"] <= call["end"]
            assert call["offer_to_commit_ns"] == call["durable_commit_ns"] - call["offer"]
    assert wave["maintenance"]["updates"] >= 1
    assert len(wave["protections"]) == 2
    assert all(item["status"] == "committed" for item in wave["protections"]), {
        "protections": wave["protections"],
        "reconciliations": wave["protection_reconciliations"],
        "maintenance": wave["maintenance"],
        "calls": wave["calls"],
        "writer_samples": wave["writer_samples"],
    }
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


def test_stages_partition_factorial_matrix_and_preserve_tail_cases():
    matrix = runpy.run_path(str(ROOT / "scripts" / "run_p77_matrix.py"))
    select = matrix["stage_cells"]
    stages = [select(name) for name in ("A", "B", "C", "E")]
    assert [len(items) for items in stages] == [6, 4, 4, 758]
    assert set().union(*map(set, stages)) == set(select("all"))
    assert sum(map(len, stages)) == len(select("all"))
    assert all(cell[-2:] == (3, 4) for stage in stages[:3] for cell in stage)
    assert sum(cell[-2:] == (5, 20) for cell in stages[3]) == 4
    assert [item[-3:] for item in select("D")] == [("delete", 3, 20), ("wal", 3, 20)]


def test_focused_comparison_manifest_and_execute_gate(monkeypatch, capsys):
    matrix = runpy.run_path(str(ROOT / "scripts" / "run_p77_matrix.py"))
    args = [
        "run_p77_matrix.py",
        "--baseline-root",
        str(ROOT),
        "--candidate-root",
        str(ROOT),
        "--candidate-revision",
        "synthetic",
        "--focused-comparison",
    ]
    monkeypatch.setattr(sys, "argv", args)
    matrix["main"]()
    plan = json.loads(capsys.readouterr().out)
    assert plan["cells"] == len(plan["manifest"]) == 44
    for count in (1, 5, 10):
        rows = [r for r in plan["manifest"] if r["accounts"] == count]
        assert {r["arm"] for r in rows} == {"baseline", "scoped", "shadow", "grouped"}
        assert {r["workload"] for r in rows} == {"matrix", "uncontended"}
        assert all(r["fixture_timing"] == "coherent" and r["repetitions"] == 3 for r in rows)
    shared = [r for r in plan["manifest"] if r["portfolio"] == "shared" and r["arm"] == "grouped"]
    assert {(r["accounts"], r["group_cap"]) for r in shared} == {(5, 2), (5, 5), (10, 2), (10, 10)}
    monkeypatch.setattr(sys, "argv", [*args, "--execute"])
    with pytest.raises(SystemExit, match="2"):
        matrix["main"]()
    assert "requires explicit isolation" in capsys.readouterr().err


def test_focused_runner_routes_all_arms_and_reuses_verified_output(tmp_path, monkeypatch):
    main = runpy.run_path(str(ROOT / "scripts" / "run_p77_matrix.py"))["main"]
    scope = main.__globals__
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "uv.lock").write_text("fixture provenance only", encoding="utf8")
    output = tmp_path / "focused"
    calls = []

    def git(command, **_):
        if command[-1] == "HEAD":
            return scope["BASELINE"] if Path(command[2]) == fixture else "candidate"
        return "reviewed-src" if command[-1].endswith(":src") else ""

    def fixture_worker(command, *, stdout, **_):
        plan = json.loads((output / "plan.json").read_bytes())
        expected = plan["manifest"][len(calls)]
        calls.append(expected)
        assert "--isolation-confirmed" in command
        assert command[command.index("--source-root") + 1] == str(ROOT)
        assert command[command.index("--arm") + 1] == expected["arm"]
        assert ("--uncontended" in command) == (expected["workload"] == "uncontended")
        assert ("--group-cap" in command) == bool(expected["group_cap"])
        if expected["group_cap"]:
            assert int(command[command.index("--group-cap") + 1]) == expected["group_cap"]
        stdout.write(json.dumps(expected) + "\n")
        for repetition in range(1, expected["repetitions"] + 1):
            rows = [{"calls": [None] * expected["accounts"]}] * expected["waves"]
            stdout.write(json.dumps({"repetition": repetition, "waves": rows}) + "\n")
        return SimpleNamespace(returncode=0)

    monkeypatch.setitem(scope, "subprocess", SimpleNamespace(check_output=git, run=fixture_worker))
    monkeypatch.setitem(
        scope,
        "runpy",
        SimpleNamespace(
            run_path=lambda _: {"summarize": lambda path, rows: {"arm": rows[0]["arm"]}}
        ),
    )
    args = [
        "matrix",
        "--baseline-root",
        str(fixture),
        "--candidate-root",
        str(ROOT),
        "--candidate-revision",
        "candidate",
        "--focused-comparison",
        "--output",
        str(output),
        "--execute",
        "--isolation-confirmed",
    ]
    monkeypatch.setattr(sys, "argv", args)
    main()
    assert len(calls) == len(list(output.glob("*.done.json"))) == 44
    assert [row["arm"] for row in json.loads((output / "summary.json").read_bytes())["cells"]] == [
        row["arm"] for row in calls
    ]
    monkeypatch.setattr(sys, "argv", [*args, "--resume"])
    main()
    assert len(calls) == 44


@pytest.mark.integration
def test_stage_checkpoint_retains_failed_attempt_and_reuses_verified_cell(tmp_path, monkeypatch):
    main = runpy.run_path(str(ROOT / "scripts" / "run_p77_matrix.py"))["main"]
    scope = main.__globals__
    baseline = tmp_path / "baseline"
    baseline.mkdir()
    (baseline / "uv.lock").write_bytes((ROOT / "uv.lock").read_bytes())
    output = tmp_path / "results"
    calls = []

    def git(command, **_):
        if command[-1] == "HEAD":
            return scope["BASELINE"] if Path(command[2]) == baseline else "candidate"
        return ""

    def worker(command, *, stdout, stderr, **_):
        plan = json.loads((output / "plan.json").read_bytes())
        calls.append(command[command.index("--phase") + 1])
        workload = plan["manifest"][0 if calls[-1] == "p76" else 1]
        if len(calls) == 2:
            stdout.write('{"partial":')
            stderr.write("interrupted worker\n")
            return SimpleNamespace(returncode=9)
        stdout.write(json.dumps(workload) + "\n")
        for i in range(workload["repetitions"]):
            waves = [{"calls": [None] * workload["accounts"]}] * workload["waves"]
            stdout.write(json.dumps({"repetition": i + 1, "waves": waves}) + "\n")
        if len(calls) in (1, 3):
            (output / "PAUSE").touch()
        return SimpleNamespace(returncode=0)

    monkeypatch.setitem(scope, "subprocess", SimpleNamespace(check_output=git, run=worker))
    arguments = [
        "matrix",
        "--baseline-root",
        str(baseline),
        "--candidate-root",
        str(ROOT),
        "--candidate-revision",
        "candidate",
        "--stage",
        "A",
        "--execute",
        "--output",
        str(output),
    ]
    monkeypatch.setattr(sys, "argv", arguments)
    main()
    assert calls == ["p76"]
    (output / "PAUSE").unlink()
    monkeypatch.setattr(sys, "argv", [*arguments, "--resume"])
    with pytest.raises(RuntimeError, match="Cell 2 failed"):
        main()
    main()
    assert calls == ["p76", "p77", "p77"]
    assert (output / "cell-0002-p77-attempt-001.jsonl").read_text() == '{"partial":'
    assert (output / "cell-0002-p77-attempt-001.stderr").read_text() == "interrupted worker\n"
    completed = output / "cell-0002-p77-attempt-002.jsonl"
    expected = json.loads((output / "plan.json").read_bytes())["manifest"][1]
    assert scope["verified_rows"](completed, expected) is not None
    assert scope["verified_rows"](completed, {**expected, "journal": "wal"}) is None
    completed.write_bytes(completed.read_bytes() + b"\n")
    assert scope["verified_rows"](completed, expected) is None


def test_guarded_restart_distinguishes_unknown_from_absence():
    check = runpy.run_path(str(ROOT / "scripts/benchmark_p77_cell.py"))["check_guarded_restart"]
    for result in ("absent", "replayed"):
        row = {"status": "unknown", "reason": "priority_started_result_unknown"}
        check(row, result, "reopened")
        assert row["status"] == "unknown"
        assert (row["restart_outcome"], row["restart_reason"]) == (result, "reopened")
    for original, result in (
        ("unknown", "unknown"),
        ("unknown", "conflict"),
        ("busy", "replayed"),
        ("committed", "absent"),
        ("denied", "replayed"),
    ):
        with pytest.raises(AssertionError):
            check({"status": original, "reason": "synthetic"}, result, "reopened")
