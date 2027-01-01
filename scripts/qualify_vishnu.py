"""Run the bounded Windows offline qualification and installed-wheel checks."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence/independent-review"
EVIDENCE.mkdir(parents=True, exist_ok=True)
RESULTS: list[dict[str, object]] = []
START = sys.argv[1] if len(sys.argv) > 1 else None


def run(name: str, command: list[str], *, cwd: Path = ROOT) -> None:
    global START
    if START is not None and START != name:
        assert "\nEXIT: 0\n" in (EVIDENCE / f"{name}.txt").read_text(encoding="utf-8")
        RESULTS.append({"name": name, "exit": 0, "reused_successful_log": True})
        return
    START = None
    completed = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "SOURCE_DATE_EPOCH": "1798329600", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    (EVIDENCE / f"{name}.txt").write_text(
        f"COMMAND: {command!r}\nEXIT: {completed.returncode}\n"
        + completed.stdout
        + completed.stderr,
        encoding="utf-8",
    )
    RESULTS.append({"name": name, "exit": completed.returncode})
    print(name, completed.returncode, flush=True)
    if completed.returncode:
        print((completed.stdout + completed.stderr)[-6000:])
        raise SystemExit(completed.returncode)


assert sys.version_info[:3] == (3, 14, 11)
assert Path(sys.prefix).name == ".venv-vishnu"
locked = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
versions = {}
for package in locked["package"]:
    if package["name"] != "trishul-v2":
        actual = importlib.metadata.version(package["name"])
        assert actual == package["version"], (package["name"], actual)
        versions[package["name"]] = actual
(EVIDENCE / "environment.json").write_text(
    json.dumps(
        {
            "python": sys.version,
            "executable": sys.executable,
            "dependencies": versions,
            "lock_sha256": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        },
        indent=2,
        sort_keys=True,
    ),
    encoding="utf-8",
)

python = sys.executable
run(
    "source-tests",
    [
        python,
        "-m",
        "pytest",
        "tests/vishnu",
        "research/backtesting",
        "tests/unit/test_a24_registry.py",
        "tests/contract/test_import_boundary.py",
        "-q",
    ],
)
run("mypy", [python, "-m", "mypy", "--strict", "src/vishnu"])
run(
    "ruff",
    [
        python,
        "-m",
        "ruff",
        "check",
        "src/vishnu",
        "tests/vishnu",
        "scripts/qualify_vishnu.py",
        "scripts/pin_vishnu_engine.py",
        "scripts/vishnu_environment.py",
    ],
)
run("dependency-check", ["uv", "pip", "check", "--python", python])
run("lock-check", ["uv", "lock", "--check", "--offline", "--python", python])
run("boundaries", [python, "scripts/check_boundaries.py", "src/trishul"])
for suffix in ("one", "two"):
    run(
        f"wheel-build-{suffix}",
        [
            "uv",
            "build",
            "--wheel",
            "--offline",
            "--no-build-isolation",
            "--python",
            python,
            "--out-dir",
            f".foundation/vishnu-wheel-{suffix}",
        ],
    )
wheel_one = ROOT / ".foundation/vishnu-wheel-one/trishul_v2-0.1.0-py3-none-any.whl"
wheel_two = ROOT / ".foundation/vishnu-wheel-two/trishul_v2-0.1.0-py3-none-any.whl"
assert wheel_one.read_bytes() == wheel_two.read_bytes(), "wheel reproducibility failure"
(EVIDENCE / "wheel-sha256.txt").write_text(
    hashlib.sha256(wheel_one.read_bytes()).hexdigest() + "\n", encoding="utf-8"
)
run(
    "wheel-install",
    [
        "uv",
        "pip",
        "install",
        "--offline",
        "--no-deps",
        "--reinstall",
        "--python",
        python,
        str(wheel_one),
    ],
)
sandbox = ROOT / ".foundation/installed-vishnu-review"
sandbox.mkdir(parents=True, exist_ok=True)
shutil.copytree(
    ROOT / "tests/vishnu",
    sandbox / "tests/vishnu",
    dirs_exist_ok=True,
    ignore=shutil.ignore_patterns("__pycache__"),
)
shutil.copy(ROOT / "tests/conftest.py", sandbox / "tests/conftest.py")
shutil.copy(ROOT / "pyproject.toml", sandbox / "pyproject.toml")
run(
    "installed-imports",
    [
        python,
        "-I",
        "-c",
        "import vishnu, research_job; from pathlib import Path; "
        "from vishnu.adapters.v11_adapter import compute_engine_provenance; "
        "assert 'site-packages' in vishnu.__file__; assert 'site-packages' in research_job.__file__; "
        "print(vishnu.__file__); print(research_job.__file__); print(compute_engine_provenance())",
    ],
    cwd=sandbox,
)
run("installed-tests", [python, "-I", "-m", "pytest", "tests/vishnu", "-q"], cwd=sandbox)
fixture = "fixture-" + hashlib.sha256(wheel_one.read_bytes()).hexdigest()[:16]
run("installed-cli", [python, "-I", "-m", "vishnu.offline", "--root", fixture], cwd=sandbox)
run("installed-cli-resume", [python, "-I", "-m", "vishnu.offline", "--root", fixture], cwd=sandbox)
(EVIDENCE / "qualification.json").write_text(json.dumps(RESULTS, indent=2), encoding="utf-8")
print("All offline qualification steps passed.")
