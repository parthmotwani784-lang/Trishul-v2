"""Run offline acceptance from a vetted wheel bundle and a fresh environment."""

import argparse
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_PIN = (ROOT / ".python-version").read_text(encoding="utf-8").strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--uv", required=True)
    parser.add_argument("--linux-netns", action="store_true")
    args = parser.parse_args()
    if args.linux_netns and any(name != "lo" for _, name in socket.if_nameindex()):
        raise RuntimeError("Acceptance requires an isolated Linux network namespace")
    if ".".join(map(str, sys.version_info[:3])) != PYTHON_PIN or sys.prefix == sys.base_prefix:
        raise RuntimeError("Use a fresh acceptance virtual environment with the pinned Python")
    if any(distributions()):
        raise RuntimeError("The acceptance virtual environment must start empty")
    bundle = args.bundle.resolve()
    uv = str(Path(args.uv).resolve())
    env = {
        **os.environ,
        "UV_OFFLINE": "1",
        "UV_NO_CACHE": "1",
        "UV_PYTHON_DOWNLOADS": "never",
        "SOURCE_DATE_EPOCH": "1767225600",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }

    def run(label: str, command: list[str], cwd: Path = ROOT, *, expected: int = 0) -> None:
        print(f"=== {label} ===", flush=True)
        result = subprocess.run(command, check=False, cwd=cwd, env=env)
        print(f"{label}: exit {result.returncode}", flush=True)
        if result.returncode != expected:
            raise RuntimeError(f"{label}: expected exit {expected}, got {result.returncode}")

    py = [sys.executable, "-I", "-B"]
    uv_offline = [uv, "--offline", "--no-cache", "--no-python-downloads"]
    selection = ["--python", sys.executable]
    with tempfile.TemporaryDirectory(prefix="trishul-accept-") as temp:
        work = Path(temp)
        req = work / "requirements.txt"
        run("toolchain", [uv, "--version"])
        run("venv interpreter", [*py, "--version"])
        run(
            "bundle verification",
            [*py, str(ROOT / "scripts/wheel_bundle.py"), "verify", str(bundle)],
        )
        run(
            "locked export",
            [
                *uv_offline,
                "export",
                "--locked",
                *selection,
                "--group",
                "build",
                "--no-emit-project",
                "--no-annotate",
                "--quiet",
                "--format",
                "requirements.txt",
                "--output-file",
                str(req),
            ],
        )
        sync = [
            *uv_offline,
            "pip",
            "sync",
            *selection,
            "--no-index",
            "--require-hashes",
            "--only-binary",
            ":all:",
            str(req),
            "--find-links",
        ]
        empty = work / "empty-wheelhouse"
        empty.mkdir()
        run("empty wheelhouse denial", [*sync, str(empty)], expected=1)
        run("hashed wheel sync", [*sync, str(bundle / "wheels")])
        run("format", [*py, "-m", "ruff", "format", "--check", "src", "scripts", "tests"])
        run("lint", [*py, "-m", "ruff", "check", "src", "scripts", "tests"])
        run("types", [*py, "-m", "mypy", "src", "scripts"])
        run("import boundaries", [*py, str(ROOT / "scripts/check_boundaries.py"), "src/trishul"])
        builds = []
        for index in (1, 2):
            dest = work / f"wheel-{index}"
            source = work / f"source-{index}"
            shutil.copytree(
                ROOT / "src",
                source / "src",
                ignore=shutil.ignore_patterns(
                    "*.egg-info",
                    "__pycache__",
                ),
            )
            if (ROOT / "research").is_dir():
                shutil.copytree(
                    ROOT / "research",
                    source / "research",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"),
                )
            shutil.copy2(ROOT / "pyproject.toml", source)
            run(
                f"wheel build {index}",
                [
                    *uv_offline,
                    "build",
                    "--wheel",
                    "--no-build-isolation",
                    "--force-pep517",
                    *selection,
                    "--out-dir",
                    str(dest),
                    str(source),
                ],
            )
            (wheel,) = dest.glob("*.whl")
            builds.append(wheel)
        hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in builds]
        print(f"Repeated wheel SHA-256: {hashes}", flush=True)
        if hashes[0] != hashes[1]:
            raise RuntimeError("Repeated wheel builds are not byte-identical")
        run(
            "wheel install",
            [*uv_offline, "pip", "install", *selection, "--no-index", "--no-deps", str(builds[0])],
        )
        run("installed dependency check", [*uv_offline, "pip", "check", *selection])
        run(
            "installed schema reproducibility",
            [*py, str(ROOT / "scripts/generate_contract_schemas.py"), "--check"],
            work,
        )
        run(
            "installed rule evidence schema",
            [*py, str(ROOT / "scripts/generate_rule_evidence.py"), "--check"],
            work,
        )
        run(
            "installed rule policy schema",
            [*py, str(ROOT / "scripts/generate_rule_policy.py"), "--check"],
            work,
        )
        run(
            "installed RulesWatcher schema",
            [*py, str(ROOT / "scripts/generate_ruleswatcher.py"), "--check"],
            work,
        )
        run(
            "installed policy integration schema",
            [*py, str(ROOT / "scripts/generate_policy_integration.py"), "--check"],
            work,
        )
        run(
            "installed Guardian schema",
            [*py, str(ROOT / "scripts/generate_guardian.py"), "--check"],
            work,
        )
        run(
            "test collection",
            [
                *py,
                "-m",
                "pytest",
                "-p",
                "pytest_asyncio.plugin",
                "--collect-only",
                str(ROOT / "tests"),
            ],
            work,
        )
        run(
            "installed wheel tests",
            [*py, "-m", "pytest", "-p", "pytest_asyncio.plugin", "-ra", str(ROOT / "tests")],
            work,
        )
        frozen_tests = work / "frozen-v11-tests"
        frozen_tests.mkdir()
        for test in sorted((ROOT / "research/backtesting").glob("test_*.py")):
            shutil.copyfile(test, frozen_tests / test.name)
        if not list(frozen_tests.iterdir()):
            raise RuntimeError("Frozen V11 tests unavailable")
        oracle = work / "tests/unit/test_risk_authority.py"
        oracle.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "tests/unit/test_risk_authority.py", oracle)
        run(
            "installed frozen V11 tests",
            [*py, "-m", "pytest", "--import-mode=prepend", "-q", str(frozen_tests)],
            work,
        )


if __name__ == "__main__":
    main()
