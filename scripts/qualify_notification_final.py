"""Reproducible offline ND-ADR-001 v2 qualification; preserves prior evidence."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import qualify_notification_gate as previous

ROOT = Path(__file__).resolve().parents[1]
FINAL = ROOT / "docs/notifications/evidence/nd-v-final"
previous.EVIDENCE = FINAL


def historical() -> int:
    """Run unchanged historical assertions on the exact original source snapshot."""
    archive = subprocess.check_output(
        ["git", "archive", "5e7c7171a689935d86a39d0c5cadc85cee8892bb", "src/trishul"], cwd=ROOT
    )
    with tempfile.TemporaryDirectory(prefix="nd-original-") as directory:
        destination = Path(directory).resolve()
        with tarfile.open(fileobj=io.BytesIO(archive)) as source:
            for member in source.getmembers():
                assert (destination / member.name).resolve().is_relative_to(destination)
            source.extractall(destination, filter="data")
        env = os.environ.copy()
        env.pop("VIRTUAL_ENV", None)
        env["PYTHONPATH"] = str(destination / "src")
        command = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            str(ROOT / "tests/qualification/notification_system/test_nd_v_counterexamples.py"),
            "--tb=short",
        ]
        result = subprocess.run(
            command, cwd=destination, env=env, capture_output=True, text=True, timeout=60
        )
        (FINAL / "historical-unchanged-counterexamples.txt").write_text(
            "Source: exact git archive 5e7c7171a689935d86a39d0c5cadc85cee8892bb src/trishul\n"
            + "Command: "
            + json.dumps(command)
            + "\nExit: "
            + str(result.returncode)
            + "\n\n"
            + result.stdout
            + "\n"
            + result.stderr,
            encoding="utf-8",
        )
        # Failing-before is expected; the gate requires the exact defect count.
        return int(not (result.returncode == 1 and "17 failed, 2 passed" in result.stdout))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["source", "historical", "wheel"])
    mode = parser.parse_args().mode
    FINAL.mkdir(parents=True, exist_ok=True)
    if mode == "historical":
        return historical()
    if mode == "wheel":
        wheels = ROOT / ".qualification/wheels"
        build_exit = previous.run(
            "wheel-build",
            [
                "-m",
                "pip",
                "wheel",
                "--no-build-isolation",
                "--no-deps",
                "--no-index",
                "--wheel-dir",
                str(wheels),
                str(ROOT),
            ],
        )
        if build_exit:
            return build_exit
        wheel = wheels / "trishul_v2-0.1.0-py3-none-any.whl"
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        install = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--no-deps",
                "--no-index",
                "--force-reinstall",
                str(wheel),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        (FINAL / "wheel-install.txt").write_text(
            install.stdout
            + install.stderr
            + f"\nExit: {install.returncode}\nWheel SHA256: {digest}\n",
            encoding="utf-8",
        )
        if install.returncode:
            return install.returncode
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)
        with tempfile.TemporaryDirectory(prefix="nd-wheel-") as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(ROOT / "scripts/check_notification_installed_wheel.py"),
                    str(ROOT),
                ],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
        (FINAL / "installed-wheel.txt").write_text(
            result.stdout
            + result.stderr
            + f"\nExit: {result.returncode}\nWheel SHA256: {digest}\n",
            encoding="utf-8",
        )
        print(f"Installed-wheel exit {result.returncode}; SHA256 {digest}", flush=True)
        return result.returncode
    provenance_ok = previous.provenance()
    tests = [
        "tests/unit/notification_system",
        "tests/integration/notification_system",
        "tests/qualification/notification_system/test_provider_corrections.py",
        "tests/qualification/notification_system/test_process_boundary.py",
        "tests/qualification/notification_system/test_managed_process_delivery.py",
        "tests/qualification/notification_system/test_native_tls.py",
    ]
    results = [previous.run("pytest-corrected-full", ["-m", "pytest", "-q", *tests, "--tb=short"])]
    results.append(
        previous.run(
            "pytest-application",
            ["-m", "pytest", "-q", "tests/unit/test_offline_review.py", "--tb=short"],
        )
    )
    results.append(
        previous.run("mypy-complete", ["-m", "mypy", "--strict", "src/trishul/notification_system"])
    )
    paths = [
        "src/trishul/notification_system",
        "tests/unit/notification_system",
        "tests/integration/notification_system",
        "tests/qualification/notification_system",
        "scripts/qualify_notification_final.py",
        "scripts/check_notification_installed_wheel.py",
        "scripts/package_notification_review.py",
        "scripts/package_notification_final_review.py",
    ]
    results.append(previous.run("ruff-complete", ["-m", "ruff", "check", *paths]))
    results.append(
        previous.run("ruff-format-complete", ["-m", "ruff", "format", "--check", *paths])
    )
    results.append(previous.run("pip-check", ["-m", "pip", "check"]))
    return int(not provenance_ok or any(results))


if __name__ == "__main__":
    raise SystemExit(main())
