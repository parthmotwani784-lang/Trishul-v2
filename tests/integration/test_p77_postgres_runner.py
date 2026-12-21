"""Deterministic checkpoint and resume tests; no database or timing runs."""

import base64
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def complete_attempt(scope, path, cell):
    path.mkdir(parents=True)
    (path / "cluster").mkdir()
    (path / "cluster/sqlite-fixtures").mkdir()
    shared = int(cell["portfolio"] == "shared")
    (path / f"cluster/sqlite-fixtures/seed-{cell['accounts']}-{shared}.sqlite").write_bytes(
        b"synthetic fixture"
    )
    offer = {
        "intent_id": "synthetic",
        "status": "committed",
        "reason": "reserved",
        "eligible_before_offer": True,
        "recovery": "replayed",
        "elapsed_ns": 1000000,
    }
    audit = {
        "intent_id": "synthetic",
        "request_digest": "synthetic-digest",
        "requested_at": "arrival",
        "expires_at": "deadline",
        "admission": {"synthetic": True},
        "proof": {},
        "duplicate": {"status": "replayed"},
    }
    wave = {
        "calls": [offer] * cell["accounts"],
        "durable_audit": [audit] * cell["accounts"],
        "protections": [
            {
                "status": "committed",
                "reason": "applied",
                "fixture_deadline_missed": False,
                "writer_deadline_missed": False,
                "protective_arrival_missed": False,
            }
        ]
        * 2,
        "protection_reconciliations": [{}, {}],
        "matched_inputs": {
            "offer_payloads": ["synthetic"] * cell["accounts"],
            "eligibility": [True] * cell["accounts"],
            "protective_payloads": ["a", "b"],
            "maintenance_payloads": [["c"]],
            "protective_inputs": [{}, {}],
            "maintenance_inputs": [[{}]],
        },
        "liabilities": {"accounts": [], "portfolios": []},
    }
    result = {
        "kind": "non-qualifying-matched-correctness",
        "accounts": cell["accounts"],
        "shared": cell["portfolio"] == "shared",
        "backend_order": cell["order"],
        "backends": {"sqlite": wave, "postgresql": wave},
        "liabilities_equal": True,
        "per_request_comparison": [
            {
                "intent_id": "synthetic",
                "sqlite": ["committed", "reserved", "replayed"],
                "postgresql": ["committed", "reserved", "replayed"],
                "proof_equal": True,
                "duplicate_equal": True,
            }
        ]
        * cell["accounts"],
    }
    header = {
        "postgres": "PostgreSQL 18.7 synthetic|127.0.0.1|on|on|on",
        "server_settings": "32|32MB|128MB|3s|1s|read committed",
        "trial_transaction_isolation": "SERIALIZABLE",
        "sqlite_journal": "DELETE/EXTRA",
        "driver": "3.3.10",
        "pool_capacity": 8,
    }
    order = (
        ["sqlite", "postgresql"] if cell["order"] == "sqlite-first" else ["postgresql", "sqlite"]
    )
    rows = [header, *({"kind": "backend-attempt", "backend": name} for name in order), result]
    (path / "result.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    (path / "telemetry.jsonl").write_text(
        '{"role":"client"}\n{"role":"server"}\n', encoding="utf-8"
    )
    (path / "host-telemetry.jsonl").write_text('{"synthetic":true}\n', encoding="utf-8")
    classification = {
        "classification": "no_observed_disturbance",
        "integrity_marker_isolation_claim": False,
        "host_clock_reliable": True,
        "setup": {"cluster": {"status": "no_observed_disturbance"}},
        "backends": {
            name: {"workload": {"status": "no_observed_disturbance"}}
            for name in ("sqlite", "postgresql")
        },
    }
    (path / "host-classification.json").write_text(json.dumps(classification), encoding="utf-8")
    for name in ("stderr.txt", "monitor-stderr.txt", "cluster/server.log"):
        (path / name).write_text("", encoding="utf-8")
    scope["check_result"](path, cell)
    names = scope["attempt_files"](cell)
    scope["checkpoint"](
        path / "done.json",
        {
            "cell": cell,
            "meaning": "integrity-only",
            "sha256": {name: scope["digest"](path / name) for name in names},
        },
    )


def test_failed_attempt_retained_and_resume_never_overwrites(tmp_path, monkeypatch):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    run = scope["main"]
    functions = run.__globals__
    evidence = tmp_path / "host.txt"
    evidence.write_text("confirmed isolated host", encoding="utf-8")
    output = tmp_path / "results"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "runner",
            "--fixture-root",
            str(tmp_path),
            "--bin",
            str(tmp_path),
            "--driver",
            str(tmp_path),
            "--revision",
            "fixed",
            "--output",
            str(output),
            "--repetitions",
            "1",
            "--execute",
            "--window-confirmed",
            "--host-evidence",
            str(evidence),
        ],
    )
    monkeypatch.setitem(functions, "environment", lambda *args: {"revision": "fixed"})
    calls = []

    def failed(path, cell, *args):
        path.mkdir(parents=True)
        (path / "partial.txt").write_text("interrupted", encoding="utf-8")
        raise RuntimeError("synthetic interruption")

    monkeypatch.setitem(functions, "run_cell", failed)
    with pytest.raises(RuntimeError, match="synthetic interruption"):
        run()
    partial = output / "cell-001/attempt-001/partial.txt"
    assert partial.read_text() == "interrupted"
    stopped_summary = json.loads((output / "summary-001.json").read_text(encoding="utf-8"))
    assert len(stopped_summary["incomplete_attempts"]) == 1

    def success(path, cell, *args):
        calls.append(path)
        complete_attempt(functions, path, cell)

    monkeypatch.setitem(functions, "run_cell", success)
    run()
    assert len(calls) == 5 and calls[0].name == "attempt-002"
    assert partial.read_text() == "interrupted"
    committed = (calls[0] / "result.jsonl").read_bytes()
    run()
    assert len(calls) == 5 and (calls[0] / "result.jsonl").read_bytes() == committed
    (calls[0] / "result.jsonl").write_text("damaged", encoding="utf-8")
    with pytest.raises(ValueError, match="failed verification"):
        run()
    assert len(calls) == 5
    assert (calls[0] / "result.jsonl").read_text() == "damaged"
    monkeypatch.setitem(functions, "environment", lambda *args: {"revision": "different"})
    with pytest.raises(ValueError, match="Resume identity"):
        run()
    assert len(calls) == 5


def test_execution_requires_explicit_isolation(tmp_path, monkeypatch):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "runner",
            "--fixture-root",
            str(tmp_path),
            "--bin",
            str(tmp_path),
            "--driver",
            str(tmp_path),
            "--revision",
            "fixed",
            "--output",
            str(tmp_path / "out"),
            "--execute",
        ],
    )
    with pytest.raises(SystemExit):
        scope["main"]()
    assert not (tmp_path / "out").exists()


def test_backend_refusal_is_retained_as_an_outcome(tmp_path):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    cell = {"accounts": 1, "portfolio": "independent", "repetition": 1, "order": "sqlite-first"}
    attempt = tmp_path / "attempt"
    complete_attempt(scope, attempt, cell)
    path = attempt / "result.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    record = rows[-1]
    postgres = record["backends"]["postgresql"]
    postgres["calls"][0].update(status="denied", reason="guardian_hold", recovery="absent")
    postgres["durable_audit"][0].update(proof=None, duplicate=None)
    record["per_request_comparison"][0].update(
        postgresql=["denied", "guardian_hold", "absent"], proof_equal=False, duplicate_equal=False
    )
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    scope["check_result"](attempt, cell)
    postgres["durable_audit"][0]["expires_at"] = "different"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(ValueError, match="deadline differs"):
        scope["check_result"](attempt, cell)


def test_host_classification_separates_setup_and_backend_disturbances():
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))

    def mark(name, at, backend=None):
        return {
            "kind": "phase",
            "phase": name,
            "backend": backend,
            "unix_ms": at,
            "monotonic_ns": at * 1000000,
        }

    rows = [
        mark("cluster_setup_start", 100),
        mark("cluster_setup_end", 200),
        mark("fixture_setup_start", 220),
        mark("fixture_setup_end", 240),
    ]
    for backend, start, end in (("sqlite", 300, 450), ("postgresql", 550, 750)):
        rows.extend(
            [
                mark("backend_workload_start", start, backend),
                mark("backend_workload_end", end, backend),
                mark("backend_audit_start", end + 5, backend),
                mark("backend_audit_end", end + 15, backend),
            ]
        )
    rows.append(
        {
            "kind": "non-qualifying-matched-correctness",
            "backends": {
                "sqlite": {"calls": [{"offer": 320000000, "end": 350000000}]},
                "postgresql": {"calls": [{"offer": 570000000, "end": 600000000}]},
            },
        }
    )

    def sample(start, end, *, foreign=None, paging=0):
        return {
            "interval_start_ms": start,
            "interval_end_ms": end,
            "sample_start_ms": end,
            "sample_monotonic_ms": end,
            "foreign": foreign or [],
            "page_input_per_sec": paging,
            "disk_bytes_per_sec": 0,
            "available_kib": 8 * 1024 * 1024,
        }

    samples = [
        sample(0, 250, foreign=[{"name": "Defender"}]),
        sample(250, 500),
        sample(500, 800, paging=101),
        sample(800, 1000),
    ]
    report = scope["classify_host"](rows, samples)
    assert report["integrity_marker_isolation_claim"] is False
    assert report["setup"]["cluster_setup"]["status"] == "disturbed"
    assert report["backends"]["sqlite"]["offers"]["status"] == "no_observed_disturbance"
    assert report["backends"]["postgresql"]["offers"]["status"] == "disturbed"
    assert report["classification"] == "disturbed"
    setup_only = [
        sample(0, 250, foreign=[{"name": "Defender"}]),
        sample(250, 500),
        sample(500, 800),
        sample(800, 1000),
    ]
    setup_report = scope["classify_host"](rows, setup_only)
    assert setup_report["classification"] == "disturbed"
    assert setup_report["backends"]["postgresql"]["workload"]["status"] == "no_observed_disturbance"
    assert scope["classify_interval"](samples[1:2], 100, 350)["status"] == "indeterminate"
    regressed = [dict(row) for row in samples]
    regressed[-1]["sample_monotonic_ms"] = 1
    assert (
        scope["classify_host"](rows, regressed)["backends"]["sqlite"]["offers"]["status"]
        == "indeterminate"
    )
    next(
        x for x in rows if x.get("phase") == "backend_workload_end" and x.get("backend") == "sqlite"
    )["unix_ms"] += 500
    assert (
        scope["classify_host"](rows, samples)["backends"]["sqlite"]["offers"]["status"]
        == "indeterminate"
    )


def test_integrity_marker_does_not_discard_disturbed_cells(tmp_path):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    cells = [
        {"accounts": 1, "portfolio": "independent", "repetition": 1, "order": "sqlite-first"},
        {"accounts": 1, "portfolio": "independent", "repetition": 2, "order": "postgresql-first"},
    ]
    for index, cell in enumerate(cells, 1):
        path = tmp_path / f"cell-{index:03d}" / "attempt-001"
        complete_attempt(scope, path, cell)
        if index == 2:
            classification_path = path / "host-classification.json"
            classification = json.loads(classification_path.read_text(encoding="utf-8"))
            classification["classification"] = "disturbed"
            for backend in classification["backends"].values():
                backend["workload"]["status"] = "disturbed"
            classification_path.write_text(json.dumps(classification), encoding="utf-8")
            done_path = path / "done.json"
            done = json.loads(done_path.read_text(encoding="utf-8"))
            done["sha256"]["host-classification.json"] = scope["digest"](classification_path)
            scope["checkpoint"](done_path, done)
            assert done["meaning"] == "integrity-only"
            assert scope["valid_attempt"](path, cell)
    summary = scope["summarize_completed"](tmp_path, cells)
    assert summary["completed_cells"] == 2
    for backend in ("sqlite", "postgresql"):
        groups = [x for x in summary["groups"] if x["backend"] == backend]
        assert {x["host_classification"] for x in groups} == {
            "disturbed",
            "no_observed_disturbance",
        }
        assert sum(x["eligible"] for x in groups) == 2
        assert sum(x["eligible_committed"] for x in groups) == 2


def test_stop_request_is_honored_after_current_completed_cell(tmp_path, monkeypatch):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    run = scope["main"]
    functions = run.__globals__
    evidence = tmp_path / "host.txt"
    evidence.write_text("synthetic host record", encoding="utf-8")
    output = tmp_path / "results"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "runner",
            "--fixture-root",
            str(tmp_path),
            "--bin",
            str(tmp_path),
            "--driver",
            str(tmp_path),
            "--revision",
            "fixed",
            "--output",
            str(output),
            "--repetitions",
            "1",
            "--execute",
            "--window-confirmed",
            "--host-evidence",
            str(evidence),
        ],
    )
    monkeypatch.setitem(functions, "environment", lambda *args: {"revision": "fixed"})

    def finish_then_stop(path, cell, *args):
        complete_attempt(functions, path, cell)
        (output / "stop.requested").write_text("unsafe synthetic resource", encoding="utf-8")

    monkeypatch.setitem(functions, "run_cell", finish_then_stop)
    run()
    assert (output / "cell-001/attempt-001/done.json").exists()
    assert not (output / "cell-002").exists()
    summary = json.loads((output / "summary-001.json").read_text(encoding="utf-8"))
    assert summary["stop_requested"] is True and summary["completed_cells"] == 1


def test_stalled_cell_requests_stop_without_killing_transaction(tmp_path):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))

    class SyntheticProcess:
        def __init__(self):
            self.calls = []

        def wait(self, timeout=None):
            self.calls.append(timeout)
            if timeout is not None:
                raise subprocess.TimeoutExpired("synthetic", timeout)
            return 0

    process = SyntheticProcess()
    stop = tmp_path / "stop.requested"
    assert scope["wait_for_cell"](process, stop, timeout=1) == 0
    assert process.calls == [1, None] and stop.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell host sampler targets Windows")
@pytest.mark.parametrize("scenario", ["ordinary", "unsafe", "monitor_error"])
def test_host_sampler_records_disturbance_and_stops_only_on_unsafe_resources(tmp_path, scenario):
    script = r"""
$script:iteration=0
function Get-Process { [CmdletBinding()] param([int]$Id)
    $script:iteration++
    if ($script:iteration -le 3) { return [pscustomobject]@{Id=$Id} }
}
function Get-CimInstance { [CmdletBinding()] param([string]$ClassName,[string]$Filter)
    if ($env:P77_SIM_ERROR -eq '1') { throw 'synthetic sampler failure' }
    switch ($ClassName) {
      'Win32_Process' {
        return @(
          [pscustomobject]@{ProcessId=1234;ParentProcessId=1;Name='client.exe';ExecutablePath='client.exe';UserModeTime=0;KernelModeTime=0;ReadTransferCount=0;WriteTransferCount=0;WorkingSetSize=1;PrivatePageCount=1;ReadOperationCount=0;WriteOperationCount=0},
          [pscustomobject]@{ProcessId=1235;ParentProcessId=1234;Name='postgres.exe';ExecutablePath=$env:P77_SIM_SERVER;UserModeTime=0;KernelModeTime=0;ReadTransferCount=0;WriteTransferCount=0;WorkingSetSize=1;PrivatePageCount=1;ReadOperationCount=0;WriteOperationCount=0},
          [pscustomobject]@{ProcessId=1236;ParentProcessId=1;Name='MsMpEng.exe';ExecutablePath='defender.exe';UserModeTime=($script:iteration * 10000000);KernelModeTime=0;ReadTransferCount=0;WriteTransferCount=0}
        )
      }
      'Win32_PerfFormattedData_PerfOS_Processor' { return [pscustomobject]@{PercentProcessorTime=10} }
      'Win32_PerfFormattedData_PerfOS_Memory' { return [pscustomobject]@{PagesInputPersec=0;PagesOutputPersec=0} }
      'Win32_PerfFormattedData_PerfDisk_PhysicalDisk' { return [pscustomobject]@{DiskBytesPersec=0;CurrentDiskQueueLength=0} }
      'Win32_OperatingSystem' { return [pscustomobject]@{FreePhysicalMemory=[int]$env:P77_SIM_FREE} }
    }
}
function Start-Sleep { [CmdletBinding()] param([int]$Milliseconds)
    Microsoft.PowerShell.Utility\Start-Sleep -Milliseconds 20
}
& $env:P77_SIM_SCRIPT -ClientProcessId 1234 -ServerExecutable $env:P77_SIM_SERVER -Output $env:P77_SIM_CLIENT -HostOutput $env:P77_SIM_HOST -StopFile $env:P77_SIM_STOP
"""
    server = tmp_path / "server.exe"
    server.write_bytes(b"synthetic")
    host = tmp_path / "host.jsonl"
    stop = tmp_path / "stop.requested"
    environment = dict(
        os.environ,
        P77_SIM_SERVER=str(server),
        P77_SIM_SCRIPT=str(ROOT / "scripts/measure_p77_postgres.ps1"),
        P77_SIM_CLIENT=str(tmp_path / "client.jsonl"),
        P77_SIM_HOST=str(host),
        P77_SIM_STOP=str(stop),
        P77_SIM_FREE="1000000" if scenario == "unsafe" else "8000000",
        P77_SIM_ERROR="1" if scenario == "monitor_error" else "0",
    )
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if scenario == "monitor_error":
        assert result.returncode != 0 and stop.exists()
        return
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line) for line in host.read_text(encoding="utf-8-sig").splitlines()]
    assert any(row["foreign"] for row in rows)
    assert stop.exists() is (scenario == "unsafe")
