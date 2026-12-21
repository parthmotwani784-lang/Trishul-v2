"""Plan or run serial, resumable matched synthetic Guardian comparison cells."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import sqlite3
import subprocess
import sys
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
        "monitor-stderr.txt",
        "cluster/server.log",
        f"cluster/sqlite-fixtures/seed-{cell['accounts']}-{shared}.sqlite",
    )


def valid_attempt(path: Path, expected: dict[str, Any]) -> bool:
    try:
        done = json.loads((path / "done.json").read_text(encoding="utf-8"))
        if done["cell"] != expected:
            return False
        for name, checksum in done["sha256"].items():
            if digest(path / name) != checksum:
                return False
        if set(done["sha256"]) != set(attempt_files(expected)):
            return False
        check_result(path, expected)
        return True
    except OSError, ValueError, KeyError, TypeError, IndexError:
        return False


def check_result(path: Path, cell: dict[str, Any]) -> None:
    rows = [
        json.loads(line)
        for line in (path / "result.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    header = rows[0]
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
                code = process.wait()
                monitor_code = monitor.wait()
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
    names = attempt_files(cell)
    checkpoint(
        path / "done.json", {"cell": cell, "sha256": {name: digest(path / name) for name in names}}
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-root", type=Path, required=True)
    parser.add_argument("--bin", type=Path, required=True)
    parser.add_argument("--driver", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, choices=range(1, 21), default=10)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--isolation-confirmed", action="store_true")
    parser.add_argument("--isolation-evidence", type=Path)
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
    if not args.isolation_confirmed or args.isolation_evidence is None:
        parser.error("Execution requires owner-confirmed isolation and recorded host evidence")
    evidence = args.isolation_evidence.resolve(strict=True)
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
    evidence_dir = output / "isolation-checks"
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
        for index, cell in enumerate(cells, 1):
            if (output / "stop.requested").exists():
                print("Stop requested; completed cells and attempts retained.", flush=True)
                return
            if environment(fixture, binary, driver, args.revision) != identity:
                raise ValueError("Pinned environment changed between cells")
            directory = output / f"cell-{index:03d}"
            directory.mkdir(exist_ok=True)
            attempts = sorted(p for p in directory.glob("attempt-*") if p.is_dir())
            if any(valid_attempt(attempt, cell) for attempt in attempts):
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
    finally:
        lock.unlink()


if __name__ == "__main__":
    main()
