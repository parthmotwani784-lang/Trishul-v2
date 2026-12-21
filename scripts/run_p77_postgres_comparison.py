"""Plan or run serial, resumable matched synthetic Guardian comparison cells."""

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import sqlite3
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "e3514c79cfa668af520a775876745d43460fc594"
CELLS = ((1, "independent"), (5, "independent"), (5, "shared"), (10, "independent"), (10, "shared"))
VERSIONS = {"pydantic": "2.14.4", "duckdb": "2.0.1", "pyarrow": "26.0.1", "tzdata": "2026.6"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(path: Path) -> str:
    state = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        state.update(item.relative_to(path).as_posix().encode("utf-8") + b"\0")
        state.update(bytes.fromhex(digest(item)))
    return state.hexdigest()


def git(path: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def environment(fixture: Path, binary: Path, driver: Path, revision: str) -> dict[str, Any]:
    if git(ROOT, "rev-parse", "HEAD") != revision or git(ROOT, "status", "--porcelain"):
        raise ValueError("Comparison source must be clean and at the pinned revision")
    if git(fixture, "rev-parse", "HEAD") != FIXTURE or git(fixture, "status", "--porcelain"):
        raise ValueError("Fixture must be clean and at the pinned P7.6 revision")
    versions = {name: importlib.metadata.version(name) for name in VERSIONS}
    if sys.version_info[:3] != (3, 14, 11) or versions != VERSIONS or sys.platform != "win32":
        raise ValueError("Expected locked Python 3.14.11 Windows environment")
    listing = subprocess.check_output(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-CimInstance Win32_Process -Filter \"Name='postgres.exe'\" | "
            "Select-Object -ExpandProperty ExecutablePath | ConvertTo-Json -Compress",
        ],
        text=True,
    ).strip()
    if listing:
        running = json.loads(listing)
        paths = running if isinstance(running, list) else [running]
        if any(p and Path(p).resolve() == (binary / "postgres.exe").resolve() for p in paths):
            raise ValueError("A server using the trial binary is already running; inspect it first")
    return {
        "source_revision": revision,
        "fixture_revision": FIXTURE,
        "fixture_path": str(fixture),
        "binary_path": str(binary),
        "driver_path": str(driver),
        "python": sys.version,
        "python_executable": str(Path(sys.executable).resolve()),
        "python_sha256": digest(Path(sys.executable)),
        "python_base_executable": str(Path(sys.__dict__["_base_executable"]).resolve()),
        "python_base_sha256": digest(Path(sys.__dict__["_base_executable"])),
        "sqlite": sqlite3.sqlite_version,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "power_scheme": subprocess.check_output(
            ["powercfg", "/GETACTIVESCHEME"], text=True
        ).strip(),
        "dependencies": versions,
        "lock_sha256": digest(ROOT / "uv.lock"),
        "driver_tree_sha256": tree_digest(driver),
        "server_sha256": {
            name: digest(binary / name)
            for name in ("postgres.exe", "pg_ctl.exe", "initdb.exe", "psql.exe")
        },
        "monitor_sha256": digest(ROOT / "scripts/measure_p77_postgres.ps1"),
    }


def checkpoint(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(".pending")
    with temporary.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, sort_keys=True, indent=2)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(path)


def attempt_files(cell: dict[str, Any]) -> tuple[str, ...]:
    shared = int(cell["portfolio"] == "shared")
    return (
        "result.jsonl",
        "stderr.txt",
        "telemetry.jsonl",
        "host-telemetry.jsonl",
        "host-classification.json",
        "monitor-stderr.txt",
        "cluster/server.log",
        f"cluster/sqlite-fixtures/seed-{cell['accounts']}-{shared}.sqlite",
    )


def classify_interval(samples: list[dict[str, Any]], start: int, end: int) -> dict[str, Any]:
    """Conservatively classify sampled intervals; absence of evidence is not isolation proof."""
    if end < start:
        return {"status": "indeterminate", "coverage_complete": False, "disturbances": []}
    intervals = []
    disturbances = []
    for sample in samples:
        begin, finish = sample.get("interval_start_ms"), sample.get("interval_end_ms")
        if begin is None or finish is None or finish <= begin:
            continue
        if finish < start or begin > end:
            continue
        intervals.append((begin, finish))
        reasons = []
        if sample.get("foreign"):
            reasons.append("foreign_process_activity")
        if sample["page_input_per_sec"] >= 100:
            reasons.append("page_input_at_least_100_per_second")
        if sample["disk_bytes_per_sec"] >= 50 * 1024 * 1024:
            reasons.append("disk_activity_at_least_50_mib_per_second")
        if sample["available_kib"] < 4 * 1024 * 1024:
            reasons.append("available_memory_below_4_gib")
        if reasons:
            disturbances.append(
                {
                    "start_ms": begin,
                    "end_ms": finish,
                    "reasons": reasons,
                    "foreign": sample.get("foreign", []),
                }
            )
    cursor = start
    complete = True
    for begin, finish in sorted(intervals):
        if begin > cursor or finish - begin > 5000:
            complete = False
        cursor = max(cursor, finish)
    complete = complete and cursor >= end
    return {
        "status": "disturbed"
        if disturbances
        else "no_observed_disturbance"
        if complete
        else "indeterminate",
        "coverage_complete": complete,
        "disturbances": disturbances,
    }


def classify_host(rows: list[dict[str, Any]], samples: list[dict[str, Any]]) -> dict[str, Any]:
    host_clock_reliable = len(samples) >= 2
    for previous, current in zip(samples, samples[1:], strict=False):
        before_wall, after_wall = previous.get("sample_start_ms"), current.get("sample_start_ms")
        before_mono = previous.get("sample_monotonic_ms")
        after_mono = current.get("sample_monotonic_ms")
        if before_wall is None or after_wall is None or before_mono is None or after_mono is None:
            host_clock_reliable = False
            break
        wall_delta, mono_delta = after_wall - before_wall, after_mono - before_mono
        if wall_delta < 0 or mono_delta <= 0 or abs(wall_delta - mono_delta) > 100:
            host_clock_reliable = False
            break
    phases: dict[tuple[str, str | None], dict[str, Any]] = {}
    for row in rows:
        if row.get("kind") == "phase":
            key = (row["phase"], row.get("backend"))
            if key in phases:
                raise ValueError("Duplicate phase marker")
            phases[key] = row
    result = next(row for row in rows if row.get("kind") == "non-qualifying-matched-correctness")

    def interval(prefix: str, backend: str | None = None) -> dict[str, Any]:
        start, end = phases[(prefix + "_start", backend)], phases[(prefix + "_end", backend)]
        wall_ms = end["unix_ms"] - start["unix_ms"]
        mono_ms = (end["monotonic_ns"] - start["monotonic_ns"]) / 1_000_000
        uncertainty = max(
            start.get("anchor_uncertainty_ns", 0), end.get("anchor_uncertainty_ns", 0)
        )
        if wall_ms < 0 or mono_ms < 0 or abs(wall_ms - mono_ms) > 100 or uncertainty > 100_000_000:
            measured = {
                "status": "indeterminate",
                "coverage_complete": False,
                "disturbances": [],
                "reason": "wall_clock_regression_or_jump",
            }
        else:
            margin = math.ceil(uncertainty / 1_000_000) + 2
            measured = classify_interval(
                samples, start["unix_ms"] - margin, end["unix_ms"] + margin
            )
        measured.update(
            start_ms=start["unix_ms"],
            end_ms=end["unix_ms"],
            elapsed_monotonic_ms=mono_ms if mono_ms >= 0 else None,
        )
        return measured

    setup = {name: interval(name) for name in ("cluster_setup", "fixture_setup")}
    backends = {}
    for name, wave in result["backends"].items():
        workload = interval("backend_workload", name)
        anchor = phases[("backend_workload_start", name)]
        closing = phases[("backend_workload_end", name)]
        wall_ms = closing["unix_ms"] - anchor["unix_ms"]
        mono_ms = (closing["monotonic_ns"] - anchor["monotonic_ns"]) / 1_000_000
        uncertainty = max(
            anchor.get("anchor_uncertainty_ns", 0), closing.get("anchor_uncertainty_ns", 0)
        )
        if wall_ms < 0 or mono_ms < 0 or abs(wall_ms - mono_ms) > 100 or uncertainty > 100_000_000:
            offers = {
                "status": "indeterminate",
                "coverage_complete": False,
                "disturbances": [],
                "reason": "wall_clock_regression_or_jump",
            }
        else:
            begin = (
                anchor["unix_ms"]
                + (min(row["offer"] for row in wave["calls"]) - anchor["monotonic_ns"]) // 1_000_000
                - math.ceil(uncertainty / 1_000_000)
                - 2
            )
            finish = (
                anchor["unix_ms"]
                + (max(row["end"] for row in wave["calls"]) - anchor["monotonic_ns"]) // 1_000_000
                + math.ceil(uncertainty / 1_000_000)
                + 2
            )
            offers = classify_interval(samples, begin, finish)
            offers.update(start_ms=begin, end_ms=finish)
        backends[name] = {
            "workload": workload,
            "offers": offers,
            "audit": interval("backend_audit", name),
        }
    if not host_clock_reliable:
        for entry in (
            *setup.values(),
            *(phase for value in backends.values() for phase in value.values()),
        ):
            if entry["status"] != "disturbed":
                entry["status"] = "indeterminate"
            entry["coverage_complete"] = False
            entry["host_clock_reason"] = "missing_or_regressed_host_clock"
    statuses = [item["status"] for item in setup.values()]
    statuses.extend(item["status"] for backend in backends.values() for item in backend.values())
    overall = (
        "disturbed"
        if "disturbed" in statuses
        else "indeterminate"
        if "indeterminate" in statuses
        else "no_observed_disturbance"
    )
    return {
        "classification": overall,
        "integrity_marker_isolation_claim": False,
        "host_clock_reliable": host_clock_reliable,
        "setup": setup,
        "backends": backends,
        "meaning": "sampled screening, not proof of strict isolation",
    }


def valid_attempt(path: Path, expected: dict[str, Any]) -> bool:
    try:
        done = json.loads((path / "done.json").read_text(encoding="utf-8"))
        if done["cell"] != expected or done.get("meaning") != "integrity-only":
            return False
        for name, checksum in done["sha256"].items():
            if digest(path / name) != checksum:
                return False
        if set(done["sha256"]) != set(attempt_files(expected)):
            return False
        check_result(path, expected)
        classification = json.loads((path / "host-classification.json").read_text(encoding="utf-8"))
        if (
            classification.get("classification")
            not in {"disturbed", "indeterminate", "no_observed_disturbance"}
            or classification.get("integrity_marker_isolation_claim") is not False
            or not isinstance(classification.get("host_clock_reliable"), bool)
        ):
            return False
        return True
    except OSError, ValueError, KeyError, TypeError, IndexError:
        return False


def check_result(path: Path, cell: dict[str, Any]) -> None:
    rows = [
        json.loads(line)
        for line in (path / "result.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    headers = [row for row in rows if "postgres" in row]
    if len(headers) != 1:
        raise ValueError("Missing or duplicate server configuration")
    header = headers[0]
    if (
        not header["postgres"].startswith("PostgreSQL 18.7 ")
        or not header["postgres"].endswith("|127.0.0.1|on|on|on")
        or header["server_settings"] != "32|32MB|128MB|3s|1s|read committed"
        or header["trial_transaction_isolation"] != "SERIALIZABLE"
        or header["sqlite_journal"] != "DELETE/EXTRA"
        or header["driver"] != "3.3.10"
        or header["pool_capacity"] != 8
    ):
        raise ValueError("Server, durability, isolation or driver configuration differs")
    attempted = [row["backend"] for row in rows if row.get("kind") == "backend-attempt"]
    expected_order = (
        ["sqlite", "postgresql"] if cell["order"] == "sqlite-first" else ["postgresql", "sqlite"]
    )
    if attempted != expected_order:
        raise ValueError("Backend execution order differs")
    complete = [row for row in rows if row.get("kind") == "non-qualifying-matched-correctness"]
    if len(complete) != 1:
        raise ValueError("Expected exactly one complete paired cohort")
    row = complete[0]
    if (row["accounts"], row["shared"], row["backend_order"]) != (
        cell["accounts"],
        cell["portfolio"] == "shared",
        cell["order"],
    ):
        raise ValueError("Completed cohort does not match its immutable cell")
    if set(row["backends"]) != {"sqlite", "postgresql"}:
        raise ValueError("Missing backend result")
    if len(row["per_request_comparison"]) != cell["accounts"]:
        raise ValueError("Per-request comparison denominator differs")
    waves = list(row["backends"].values())
    if waves[0]["matched_inputs"] != waves[1]["matched_inputs"]:
        raise ValueError("Original offers, eligibility, maintenance or protection inputs differ")
    inputs = waves[0]["matched_inputs"]
    if (
        len(inputs["eligibility"]) != cell["accounts"]
        or len(inputs["offer_payloads"]) != cell["accounts"]
        or len(inputs["protective_payloads"]) != 2
        or not inputs["maintenance_payloads"]
        or len(inputs["protective_inputs"]) != 2
        or not inputs["maintenance_inputs"]
    ):
        raise ValueError("Input denominator or maintenance/protective evidence is incomplete")
    for first, second in zip(waves[0]["durable_audit"], waves[1]["durable_audit"], strict=True):
        for key in ("intent_id", "request_digest", "requested_at", "expires_at", "admission"):
            if first[key] != second[key]:
                raise ValueError("Original request identity, payload or deadline differs")
    sqlite, postgres = row["backends"]["sqlite"], row["backends"]["postgresql"]
    if row["liabilities_equal"] != (sqlite["liabilities"] == postgres["liabilities"]):
        raise ValueError("Recorded liability comparison disagrees with retained data")
    for compared, left, right, left_audit, right_audit in zip(
        row["per_request_comparison"],
        sqlite["calls"],
        postgres["calls"],
        sqlite["durable_audit"],
        postgres["durable_audit"],
        strict=True,
    ):
        if (
            compared["intent_id"] != left_audit["intent_id"]
            or compared["sqlite"] != [left["status"], left["reason"], left["recovery"]]
            or compared["postgresql"] != [right["status"], right["reason"], right["recovery"]]
            or compared["proof_equal"] != (left_audit["proof"] == right_audit["proof"])
            or compared["duplicate_equal"] != (left_audit["duplicate"] == right_audit["duplicate"])
        ):
            raise ValueError("Recorded per-request comparison disagrees with retained data")
    for wave in waves:
        if set(wave["liabilities"]) != {"accounts", "portfolios"}:
            raise ValueError("Account or portfolio liabilities are missing")
        if len(wave["calls"]) != cell["accounts"] or len(wave["durable_audit"]) != cell["accounts"]:
            raise ValueError("An original offer or its durable audit is missing")
        if len(wave["protections"]) != 2 or len(wave["protection_reconciliations"]) != 2:
            raise ValueError("A protective action or reconciliation is missing")
        for protection in wave["protections"]:
            if (
                not {
                    "status",
                    "reason",
                    "fixture_deadline_missed",
                    "writer_deadline_missed",
                    "protective_arrival_missed",
                }
                <= protection.keys()
            ):
                raise ValueError("A protective outcome or deadline measurement is missing")
        for offer, audit in zip(wave["calls"], wave["durable_audit"], strict=True):
            if not {"status", "reason", "eligible_before_offer", "recovery"} <= offer.keys():
                raise ValueError("An original offer is missing its outcome or eligibility")
            if offer["intent_id"] != audit["intent_id"] or not audit["expires_at"]:
                raise ValueError("Original identity or deadline was not retained")
            if offer["status"] == "committed" and (
                offer["recovery"] != "replayed"
                or audit["proof"] is None
                or audit["duplicate"]["status"] != "replayed"
            ):
                raise ValueError("Committed original failed proof, replay or recovery verification")
    telemetry = [
        json.loads(line)
        for line in (path / "telemetry.jsonl").read_text(encoding="utf-8-sig").splitlines()
    ]
    if {row["role"] for row in telemetry} != {"client", "server"}:
        raise ValueError("Missing client or server telemetry")
    if (path / "monitor-stderr.txt").stat().st_size:
        raise ValueError("Sampler reported an error; attempt retained")


def wait_for_cell(process: Any, stop_file: Path, timeout: int = 300) -> int:
    """Request a boundary stop for a stalled cell; do not kill an uncertain transaction."""
    try:
        return int(process.wait(timeout=timeout))
    except subprocess.TimeoutExpired:
        try:
            with stop_file.open("x", encoding="utf-8") as handle:
                handle.write("Cell exceeded the 300-second watchdog; stop at the safe boundary.\n")
        except FileExistsError:
            pass
        return int(process.wait())


def run_cell(path: Path, cell: dict[str, Any], fixture: Path, binary: Path, driver: Path) -> None:
    path.mkdir(parents=True, exist_ok=False)
    command = [
        sys.executable,
        "-s",
        "-B",
        str(ROOT / "scripts/trial_guardian_postgres.py"),
        "--bin",
        str(binary),
        "--driver",
        str(driver),
        "--scratch",
        str(path / "cluster"),
        "--accounts",
        str(cell["accounts"]),
        "--repetitions",
        "1",
        "--matched-correctness",
        "--fixture-root",
        str(fixture),
        "--portfolio",
        cell["portfolio"],
        "--backend-order",
        cell["order"],
    ]
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1")
    flags = subprocess.__dict__["CREATE_NO_WINDOW"] if sys.platform == "win32" else 0
    with (path / "result.jsonl").open("xb") as output, (path / "stderr.txt").open("xb") as error:
        process = subprocess.Popen(
            command, cwd=ROOT, env=env, stdout=output, stderr=error, creationflags=flags
        )
        with (path / "monitor-stderr.txt").open("xb") as monitor_error:
            try:
                monitor = subprocess.Popen(
                    [
                        "powershell",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ROOT / "scripts/measure_p77_postgres.ps1"),
                        "-ClientProcessId",
                        str(process.pid),
                        "-ServerExecutable",
                        str(binary / "postgres.exe"),
                        "-Output",
                        str(path / "telemetry.jsonl"),
                        "-HostOutput",
                        str(path / "host-telemetry.jsonl"),
                        "-StopFile",
                        str(path.parent.parent / "stop.requested"),
                    ],
                    cwd=ROOT,
                    stdout=subprocess.DEVNULL,
                    stderr=monitor_error,
                    creationflags=flags,
                )
            except OSError:
                process.wait()
                raise
            try:
                code = wait_for_cell(process, path.parent.parent / "stop.requested")
                try:
                    monitor_code = monitor.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    monitor.kill()
                    monitor.wait()
                    raise RuntimeError("Host sampler did not terminate; attempt retained") from None
            except KeyboardInterrupt:
                # Finish the in-flight transaction and cluster shutdown at a safe boundary.
                process.wait()
                monitor.wait()
                raise
    if code or monitor_code:
        raise RuntimeError(
            f"Cell or sampler failed: {code}, {monitor_code}; attempt retained at {path}"
        )
    check_result(path, cell)
    rows = [
        json.loads(line)
        for line in (path / "result.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    host = [
        json.loads(line)
        for line in (path / "host-telemetry.jsonl").read_text(encoding="utf-8-sig").splitlines()
    ]
    if not host:
        raise ValueError("No host samples; attempt retained")
    checkpoint(path / "host-classification.json", classify_host(rows, host))
    names = attempt_files(cell)
    checkpoint(
        path / "done.json",
        {
            "cell": cell,
            "meaning": "integrity-only",
            "sha256": {name: digest(path / name) for name in names},
        },
    )


def latency_summary(values: list[int]) -> dict[str, Any]:
    ordered = sorted(values)

    def percentile(fraction: float) -> float | None:
        return (
            None if not ordered else ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] / 1e6
        )

    return {
        "count": len(ordered),
        "p50_ms": percentile(0.50),
        "p95_ms": percentile(0.95),
        "p99_ms": percentile(0.99),
        "max_ms": None if not ordered else ordered[-1] / 1e6,
    }


def summarize_completed(output: Path, cells: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[int, str, str, str], dict[str, Any]] = {}
    complete_cells = 0
    integrity_failures: list[str] = []
    incomplete_attempts: list[str] = []
    for index, cell in enumerate(cells, 1):
        directory = output / f"cell-{index:03d}"
        attempts = sorted(p for p in directory.glob("attempt-*") if p.is_dir())
        incomplete_attempts.extend(str(p) for p in attempts if not (p / "done.json").exists())
        completed = [p for p in attempts if valid_attempt(p, cell)]
        integrity_failures.extend(
            str(p) for p in attempts if (p / "done.json").exists() and p not in completed
        )
        if len(completed) > 1:
            integrity_failures.extend(str(p) for p in completed)
            continue
        if not completed:
            continue
        selected = completed[0]
        complete_cells += 1
        rows = [
            json.loads(line)
            for line in (selected / "result.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        result = next(
            row for row in rows if row.get("kind") == "non-qualifying-matched-correctness"
        )
        classification = json.loads(
            (selected / "host-classification.json").read_text(encoding="utf-8")
        )
        for name, wave in result["backends"].items():
            status = classification["backends"][name]["workload"]["status"]
            key = (cell["accounts"], cell["portfolio"], name, status)
            group = groups.setdefault(
                key,
                {
                    "cells": 0,
                    "offered": 0,
                    "eligible": 0,
                    "eligible_committed": 0,
                    "complete_waves": 0,
                    "outcomes": Counter(),
                    "recovery": Counter(),
                    "successful_ns": [],
                    "terminal_ns": [],
                    "protective_claim_ns": [],
                    "protective_outcomes": Counter(),
                    "successful_latency_missing": 0,
                    "protective_claim_missing": 0,
                    "protective_deadline_misses": 0,
                    "protective_deadline_unknown": 0,
                    "writer_deadline_misses": 0,
                    "writer_deadline_unknown": 0,
                    "protective_arrival_misses": 0,
                    "setup_disturbed_cells": 0,
                    "liability_mismatch_cells": 0,
                    "proof_difference_offers": 0,
                    "duplicate_difference_offers": 0,
                    "backend_outcome_difference_offers": 0,
                },
            )
            group["cells"] += 1
            calls = wave["calls"]
            group["offered"] += len(calls)
            group["eligible"] += sum(bool(row["eligible_before_offer"]) for row in calls)
            group["eligible_committed"] += sum(
                row["status"] == "committed" and bool(row["eligible_before_offer"]) for row in calls
            )
            group["complete_waves"] += int(all(row["status"] == "committed" for row in calls))
            group["setup_disturbed_cells"] += int(
                any(x["status"] == "disturbed" for x in classification["setup"].values())
            )
            group["liability_mismatch_cells"] += int(not result["liabilities_equal"])
            group["proof_difference_offers"] += sum(
                not x["proof_equal"] for x in result["per_request_comparison"]
            )
            group["duplicate_difference_offers"] += sum(
                not x["duplicate_equal"] for x in result["per_request_comparison"]
            )
            group["backend_outcome_difference_offers"] += sum(
                x["sqlite"] != x["postgresql"] for x in result["per_request_comparison"]
            )
            for row in calls:
                group["outcomes"][row["status"] + ":" + row["reason"]] += 1
                group["recovery"][row["recovery"]] += 1
                group["terminal_ns"].append(row["elapsed_ns"])
                if row["status"] == "committed" and row.get("offer_to_commit_ns") is not None:
                    group["successful_ns"].append(row["offer_to_commit_ns"])
                elif row["status"] == "committed":
                    group["successful_latency_missing"] += 1
            for item in wave["protections"]:
                group["protective_outcomes"][item["status"] + ":" + item["reason"]] += 1
                if item.get("durable_claim_ns") is not None:
                    group["protective_claim_ns"].append(item["durable_claim_ns"])
                else:
                    group["protective_claim_missing"] += 1
                miss = item["fixture_deadline_missed"]
                group["protective_deadline_misses"] += int(miss is True)
                group["protective_deadline_unknown"] += int(miss is None)
                writer_miss = item["writer_deadline_missed"]
                group["writer_deadline_misses"] += int(writer_miss is True)
                group["writer_deadline_unknown"] += int(writer_miss is None)
                group["protective_arrival_misses"] += int(item["protective_arrival_missed"] is True)
    summaries = []
    for (count, portfolio, backend, classification), group in sorted(groups.items()):
        for metric in ("successful_ns", "terminal_ns", "protective_claim_ns"):
            group[metric.replace("_ns", "_latency")] = latency_summary(group.pop(metric))
        group["eligible_admission_percent"] = (
            100 * group["eligible_committed"] / group["eligible"] if group["eligible"] else None
        )
        group["complete_wave_percent"] = 100 * group["complete_waves"] / group["cells"]
        summaries.append(
            {
                "accounts": count,
                "portfolio": portfolio,
                "backend": backend,
                "host_classification": classification,
                **group,
            }
        )
    return {
        "completed_cells": complete_cells,
        "planned_cells": len(cells),
        "integrity_failures": integrity_failures,
        "incomplete_attempts": incomplete_attempts,
        "groups": summaries,
        "classification_note": "No observed disturbance is sampled evidence, not proof of isolation.",
        "percentile_method": "nearest rank; all original offers remain in denominators",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-root", type=Path, required=True)
    parser.add_argument("--bin", type=Path, required=True)
    parser.add_argument("--driver", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, choices=range(1, 21), default=10)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--window-confirmed", action="store_true")
    parser.add_argument("--host-evidence", type=Path)
    args = parser.parse_args()
    cells = [
        {
            "accounts": n,
            "portfolio": portfolio,
            "repetition": repetition,
            "order": "sqlite-first" if repetition % 2 else "postgresql-first",
        }
        for repetition in range(1, args.repetitions + 1)
        for n, portfolio in CELLS
    ]
    if not args.execute:
        print(json.dumps({"execute": False, "cells": cells}, indent=2))
        return
    if not args.window_confirmed or args.host_evidence is None:
        parser.error("Execution requires an owner-confirmed window and recorded host evidence")
    evidence = args.host_evidence.resolve(strict=True)
    if not evidence.is_file() or not evidence.read_bytes().strip():
        raise ValueError("Isolation evidence must be a nonempty file")
    fixture, binary, driver = (
        p.resolve(strict=True) for p in (args.fixture_root, args.bin, args.driver)
    )
    identity = environment(fixture, binary, driver, args.revision)
    plan = {"environment": identity, "cells": cells}
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / "manifest.json"
    if manifest.exists():
        if json.loads(manifest.read_text(encoding="utf-8")) != plan:
            raise ValueError("Resume identity or isolation evidence differs")
    else:
        checkpoint(manifest, plan)
    evidence_dir = output / "host-checks"
    evidence_dir.mkdir(exist_ok=True)
    evidence_hash = digest(evidence)
    saved = evidence_dir / f"{evidence_hash}.txt"
    if saved.exists():
        if digest(saved) != evidence_hash:
            raise ValueError("Retained isolation evidence differs")
    else:
        with saved.open("xb") as retained:
            retained.write(evidence.read_bytes())
            retained.flush()
            os.fsync(retained.fileno())
    lock = output / "runner.lock"
    with lock.open("x", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
    try:
        # Inspect every existing checkpoint before starting any further cell.
        for index, cell in enumerate(cells, 1):
            existing = sorted(
                p for p in (output / f"cell-{index:03d}").glob("attempt-*") if p.is_dir()
            )
            verified = [attempt for attempt in existing if valid_attempt(attempt, cell)]
            if any(
                (attempt / "done.json").exists() and attempt not in verified for attempt in existing
            ):
                raise ValueError(
                    "Integrity-complete marker failed verification; retain and review the attempt"
                )
            if len(verified) > 1:
                raise ValueError("Multiple integrity-complete attempts; retain and review all")
        for index, cell in enumerate(cells, 1):
            if (output / "stop.requested").exists():
                print("Stop requested; completed cells and attempts retained.", flush=True)
                return
            if environment(fixture, binary, driver, args.revision) != identity:
                raise ValueError("Pinned environment changed between cells")
            directory = output / f"cell-{index:03d}"
            directory.mkdir(exist_ok=True)
            attempts = sorted(p for p in directory.glob("attempt-*") if p.is_dir())
            completed = [attempt for attempt in attempts if valid_attempt(attempt, cell)]
            if any(
                (attempt / "done.json").exists() and attempt not in completed
                for attempt in attempts
            ):
                raise ValueError(
                    "Integrity-complete marker failed verification; retain and review the attempt"
                )
            if len(completed) > 1:
                raise ValueError("Multiple integrity-complete attempts; retain and review all")
            if completed:
                continue
            next_attempt = 1
            while (directory / f"attempt-{next_attempt:03d}").exists():
                next_attempt += 1
            attempt = directory / f"attempt-{next_attempt:03d}"
            print(
                json.dumps(
                    {
                        "cell": index,
                        "attempt": str(attempt),
                        "started_utc": datetime.now(UTC).isoformat(),
                    }
                ),
                flush=True,
            )
            run_cell(attempt, cell, fixture, binary, driver)
            result = json.loads((attempt / "host-classification.json").read_text(encoding="utf-8"))
            print(
                json.dumps(
                    {
                        "cell": index,
                        "integrity": "complete",
                        "host_classification": result["classification"],
                    }
                ),
                flush=True,
            )
    finally:
        try:
            summary = summarize_completed(output, cells)
            summary["stop_requested"] = (output / "stop.requested").exists()
            number = 1
            while (output / f"summary-{number:03d}.json").exists():
                number += 1
            checkpoint(output / f"summary-{number:03d}.json", summary)
        finally:
            lock.unlink()


if __name__ == "__main__":
    main()
