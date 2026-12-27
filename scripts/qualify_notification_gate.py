"""Reproduce the blocked ND-V offline gate using the existing dedicated venv.

No installation, network client, worktree change, or production data access.
Command failures are evidence and make this runner exit nonzero.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/notifications/evidence/nd-v-gate"


def provenance() -> bool:
    sys.path.insert(0, str(ROOT / "src"))
    modules = [
        "trishul.notification_system.providers.telegram",
        "trishul.notification_system.providers.smtp_email",
        "trishul.notification_system.providers.webhook",
        "trishul.notification_system.contracts.notification",
        "trishul.notification_system.ports.provider",
        "trishul.notification_system.services.manager",
        "trishul.notification_system.services.routing",
        "trishul.notification_system.services.dispatch",
        "trishul.notification_system.services.sqlite_persistence",
    ]
    imports = {}
    for name in modules:
        module_file = importlib.import_module(name).__file__
        if module_file is None:
            raise RuntimeError(f"Qualification module has no source file: {name}")
        imports[name] = str(Path(module_file).resolve())
    lock_path = ROOT / "uv.lock"
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    packages = []
    for item in lock["package"]:
        if item["name"] == "trishul-v2":
            continue
        try:
            installed = importlib.metadata.version(item["name"])
        except importlib.metadata.PackageNotFoundError:
            installed = None
        packages.append(
            {
                "name": item["name"],
                "locked": item["version"],
                "installed": installed,
                "matches": installed == item["version"],
            }
        )
    python_matches = platform.python_version() == "3.14.11"
    imports_in_worktree = all(Path(path).is_relative_to(ROOT / "src") for path in imports.values())
    result = {
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "executable": sys.executable,
        "version": sys.version,
        "implementation": platform.python_implementation(),
        "expected_python": "3.14.11",
        "python_matches": python_matches,
        "worktree": str(ROOT),
        "imports": imports,
        "imports_in_worktree": imports_in_worktree,
        "uv_lock_sha256": hashlib.sha256(lock_path.read_bytes()).hexdigest(),
        "packages": packages,
    }
    try:
        result["project_distribution_version"] = importlib.metadata.version("trishul-v2")
    except importlib.metadata.PackageNotFoundError:
        result["project_distribution_version"] = None
    (EVIDENCE / "provenance.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Python {platform.python_version()}; worktree imports: {result['imports_in_worktree']}")
    print(f"Dependency matches: {sum(p['matches'] for p in packages)}/{len(packages)}")
    return python_matches and imports_in_worktree and all(p["matches"] for p in packages)


def run(name: str, arguments: list[str]) -> int:
    command = [sys.executable, *arguments]
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)
    env["PYTHONPATH"] = str(ROOT / "src")
    if name == "pytest-application":
        env["PYTHONPATH"] += os.pathsep + str(ROOT / "research/backtesting")
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
    record = (
        f"UTC: {datetime.now(UTC).isoformat()}\n"
        f"CWD: {ROOT}\nCOMMAND: {json.dumps(command)}\n"
        f"PYTHONPATH: {env['PYTHONPATH']}; VIRTUAL_ENV removed\n"
        f"EXIT: {result.returncode}\n\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
    (EVIDENCE / f"{name}.txt").write_text(record, encoding="utf-8")
    print(f"{name}: exit {result.returncode}", flush=True)
    if result.returncode:
        print((result.stdout + result.stderr)[-1400:], flush=True)
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["counterexamples", "verification", "application"])
    mode = parser.parse_args().mode
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    if mode == "counterexamples":
        ok = provenance()
        code = run(
            "failing-before-5e7c717",
            ["-m", "pytest", "-q", "tests/qualification/notification_system", "--tb=short"],
        )
        return int(not ok or code != 0)
    commands = {
        "pytest-unit": ["-m", "pytest", "-q", "tests/unit/notification_system", "--tb=short"],
        "pytest-integration": [
            "-m",
            "pytest",
            "-q",
            "tests/integration/notification_system",
            "--tb=short",
        ],
        "pytest-application": [
            "-m",
            "pytest",
            "-q",
            "tests/unit/test_offline_review.py",
            "--tb=short",
        ],
        "mypy-notification": [
            "-m",
            "mypy",
            "--strict",
            "--python-version",
            "3.14",
            "src/trishul/notification_system",
        ],
        "ruff-source-tests": [
            "-m",
            "ruff",
            "check",
            "src/trishul/notification_system",
            "tests/unit/notification_system",
            "tests/integration/notification_system",
            "tests/qualification/notification_system",
            "scripts/qualify_notification_gate.py",
        ],
        "ruff-format-source-tests": [
            "-m",
            "ruff",
            "format",
            "--check",
            "src/trishul/notification_system",
            "tests/unit/notification_system",
            "tests/integration/notification_system",
            "tests/qualification/notification_system",
            "scripts/qualify_notification_gate.py",
        ],
        "pip-check": ["-m", "pip", "check"],
    }
    if mode == "application":
        return run("pytest-application", commands["pytest-application"])
    return int(any([run(name, args) != 0 for name, args in commands.items()]))


if __name__ == "__main__":
    raise SystemExit(main())
