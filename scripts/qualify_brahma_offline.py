"""Bounded local BRAHMA wheel qualification; reuse the existing locked venv."""

from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import json
import os
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qualification/brahma-independent"
REGRESSIONS = [
    "tests/unit/test_data_factory.py",
    "tests/unit/test_dashboard.py",
    "tests/unit/notification_system",
    "tests/unit/test_a24_features.py",
    "tests/unit/test_a24_lifecycle.py",
    "tests/unit/test_a24_protected_reservation.py",
    "tests/unit/test_a24_registry.py",
    "tests/unit/test_rule_evidence.py",
    "tests/unit/test_ruleswatcher.py",
    "tests/unit/test_policy_integration.py",
    "tests/unit/test_risk_authority.py",
    "tests/unit/test_shiva.py",
    "tests/unit/test_guardian.py",
    "tests/unit/test_multi_account.py",
    "tests/contract",
]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    assert sys.version_info[:3] == (3, 14, 11), sys.version
    assert Path(sys.prefix).resolve() == ROOT / ".venv", "dedicated BRAHMA venv required"
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict[str, object] = {
        "python": sys.version,
        "executable": sys.executable,
        "base_prefix": sys.base_prefix,
        "uv_lock_sha256": sha((ROOT / "uv.lock").read_bytes()),
        "pyproject_sha256": sha((ROOT / "pyproject.toml").read_bytes()),
    }
    snapshot_files = [
        *(ROOT / "src/trishul/brahma").glob("*.py"),
        *(ROOT / "tests/unit/brahma").glob("*.py"),
        ROOT / "scripts/check_boundaries.py",
        ROOT / "pyproject.toml",
        ROOT / "uv.lock",
    ]
    snapshot = {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in snapshot_files}
    env = dict(os.environ, SOURCE_DATE_EPOCH="1800000000", PIP_NO_INDEX="1")
    steps: list[dict[str, object]] = []

    def run(name: str, args: list[str], *, python: bool = True) -> None:
        command = [sys.executable, *args] if python else args
        with (OUT / f"{name}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(
                command,
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=600,
                check=False,
            )
        steps.append({"name": name, "command": command, "exit_code": result.returncode})
        print(f"{name}: exit {result.returncode}", flush=True)
        (OUT / "steps.json").write_text(json.dumps(steps, indent=2), encoding="utf-8")
        assert result.returncode == 0, f"see {name}.log"

    for name in ("build-a", "build-b"):
        run(
            name,
            [
                "-m",
                "pip",
                "wheel",
                "--no-build-isolation",
                "--no-deps",
                "--no-index",
                "--wheel-dir",
                str(OUT / name),
                ".",
            ],
        )
    wheel = OUT / "build-a/trishul_v2-0.1.0-py3-none-any.whl"
    assert wheel.read_bytes() == (OUT / "build-b" / wheel.name).read_bytes()
    report["wheel_sha256"] = sha(wheel.read_bytes())
    run(
        "install",
        ["-m", "pip", "install", "--no-deps", "--no-index", "--force-reinstall", str(wheel)],
    )
    run("pip-check", ["-m", "pip", "check"])
    run(
        "ruff",
        [
            "-m",
            "ruff",
            "check",
            "src/trishul/brahma",
            "tests/unit/brahma",
            "scripts/qualify_brahma_offline.py",
        ],
    )
    run(
        "format",
        [
            "-m",
            "ruff",
            "format",
            "--check",
            "src/trishul/brahma",
            "tests/unit/brahma",
            "scripts/qualify_brahma_offline.py",
        ],
    )
    run("mypy", ["-m", "mypy", "--strict", "src/trishul/brahma"])
    run("boundaries", ["scripts/check_boundaries.py", "src/trishul"])
    run("lock-check", ["uv", "lock", "--check", "--offline"], python=False)
    locked = {
        p["name"].lower().replace("_", "-"): p["version"]
        for p in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    }
    installed = {
        d.metadata["Name"].lower().replace("_", "-"): d.version for d in metadata.distributions()
    }
    for name, version in installed.items():
        if name != "pip":
            assert locked.get(name) == version, (name, version, locked.get(name))
    report["installed_versions"] = installed
    direct = json.loads(metadata.distribution("trishul-v2").read_text("direct_url.json") or "{}")
    assert "dir_info" not in direct and direct.get("archive_info"), direct
    report["direct_url"] = direct
    import trishul.brahma

    package = Path(trishul.brahma.__file__).resolve().parent
    assert package.is_relative_to(ROOT / ".venv/Lib/site-packages")
    report["import_path"] = str(package)
    with ZipFile(wheel) as archive:
        for source in (ROOT / "src/trishul/brahma").glob("*.py"):
            member = "trishul/brahma/" + source.name
            assert (
                source.read_bytes() == archive.read(member) == (package / source.name).read_bytes()
            )
    run(
        "tests",
        [
            "-m",
            "pytest",
            "tests/unit/brahma",
            *REGRESSIONS,
            "-vv",
            "-o",
            "faulthandler_timeout=30",
            "--tb=short",
            "--junitxml=" + str(OUT / "final-tests.xml"),
        ],
    )
    suites = ET.parse(OUT / "final-tests.xml").getroot()
    counts = {
        key: sum(int(s.get(key, "0")) for s in suites.iter("testsuite"))
        for key in ("tests", "failures", "errors", "skipped")
    }
    assert counts["tests"] == 740 and not any(counts[k] for k in ("failures", "errors", "skipped"))
    baseline = ET.parse(OUT / "checkpoint-38e7ed6-final-tests.xml").getroot()

    def identity(case: ET.Element) -> tuple[str | None, str | None]:
        return case.get("classname"), case.get("name")

    original_cases = {identity(case) for case in baseline.iter("testcase")}
    current_cases = {identity(case) for case in suites.iter("testcase")}
    assert len(original_cases) == 725 and original_cases <= current_cases
    report["preserved_checkpoint"] = "38e7ed6"
    report["preserved_product_anchor"] = "f65ff6fe87a16eb4e02154f8ff7a758f33eb4572"
    report["prior_test_cases_retained"] = len(original_cases)
    report["tests"] = counts
    assert snapshot == {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in snapshot_files}, (
        "source changed during qualification"
    )
    report["source_snapshot"] = snapshot
    report["steps"] = steps
    (OUT / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(counts), flush=True)


if __name__ == "__main__":
    main()
