"""Qualify a committed DM candidate wheel offline in a disposable environment."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = "98fd55a88b75e826de289ed6ef97160241da1e91"
BASELINE = "eb60f493d304a03419e8dfd3364adc8162a50f59"
EVIDENCE = ROOT / "docs/qualification/dm-wheel-packaging/accepted-run"

PROBE = r"""
import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import tomllib
import zipfile

prefix, source, wheel = map(Path, sys.argv[1:4])
assert platform.python_implementation() == "CPython"
assert sys.version_info[:3] == (3, 14, 11)
assert sys.flags.isolated and sys.dont_write_bytecode
assert Path(sys.prefix).resolve() == prefix.resolve()
assert sys.prefix != sys.base_prefix
assert "PYTHONPATH" not in os.environ and "PYTHONHOME" not in os.environ
for entry in sys.path:
    assert Path(entry).resolve() not in {(source / "src").resolve(), (source / "research/backtesting").resolve()}
print("version:", sys.version)
print("executable:", sys.executable)
print("prefix:", sys.prefix)
print("base_prefix:", sys.base_prefix)
print("sys.path:", json.dumps(sys.path))
import trishul
print("trishul.__file__:", trishul.__file__)
assert Path(trishul.__file__).resolve().is_relative_to(prefix.resolve())
site = prefix / "Lib/site-packages"
assert not list(site.glob("__editable__*"))
distribution = importlib.metadata.distribution("trishul-v2")
direct = json.loads(distribution.read_text("direct_url.json"))
assert not direct.get("dir_info", {}).get("editable", False)
digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
assert digest == sys.argv[4]
if "hashes" in direct["archive_info"]:
    assert direct["archive_info"]["hashes"]["sha256"] == digest
assert direct["url"] == wheel.resolve().as_uri()
print("wheel_sha256:", digest)
print("direct_url:", json.dumps(direct, sort_keys=True))
lock = tomllib.loads((source / "uv.lock").read_text(encoding="utf-8"))
pins = {p["name"].lower().replace("_", "-"): p["version"] for p in lock["package"]}
for item in sorted(importlib.metadata.distributions(), key=lambda d: d.metadata["Name"]):
    name = item.metadata["Name"].lower().replace("_", "-")
    assert pins[name] == item.version, (name, item.version)
    assert Path(item.locate_file("")).resolve().is_relative_to(prefix.resolve())
    print("locked_distribution:", name, item.version)
owned = sorted([*source.glob("src/trishul/configuration/*.py"),
                *source.glob("src/trishul/credentials/*.py"),
                source / "src/trishul/contracts/credential.py",
                source / "src/trishul/contracts/config_management.py"])
with zipfile.ZipFile(wheel) as archive:
    for original in owned:
        relative = original.relative_to(source / "src")
        installed = site / relative
        assert archive.read(relative.as_posix()) == original.read_bytes()
        assert installed.read_bytes() == original.read_bytes()
        name = relative.as_posix().removesuffix(".py").replace("/", ".")
        if name.endswith(".__init__"):
            name = name.removesuffix(".__init__")
        module = importlib.import_module(name)
        assert Path(module.__file__).resolve() == installed.resolve()
        print("verified_wheel_module:", name, installed, hashlib.sha256(installed.read_bytes()).hexdigest())
print("verified_DM_module_count:", len(owned))
print("installed_wheel_provenance: passed")
"""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*arguments: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *arguments])


def environment_inventory() -> dict[str, tuple[int, int]]:
    return {
        path.relative_to(ROOT / ".venv").as_posix(): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in (ROOT / ".venv").rglob("*")
        if path.is_file()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    work = args.work_dir.resolve()
    assert work.is_relative_to((ROOT / ".foundation").resolve())
    assert not work.exists() or args.resume, "preserve all earlier runs"
    assert platform.python_implementation() == "CPython" and sys.version_info[:3] == (3, 14, 11)
    current = git("rev-parse", "HEAD").decode().strip()
    subprocess.run(
        ["git", "-C", str(ROOT), "merge-base", "--is-ancestor", EXPECTED, current], check=True
    )
    assert not git(
        "diff",
        EXPECTED,
        current,
        "--",
        "src",
        "tests",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
    )
    assert (
        git("branch", "--show-current").decode().strip()
        == "feature/dashboard-configuration-management"
    )
    assert (
        git("rev-parse", "--show-toplevel").decode().strip().replace("\\", "/") == ROOT.as_posix()
    )
    subprocess.run(
        ["git", "-C", str(ROOT), "merge-base", "--is-ancestor", BASELINE, EXPECTED], check=True
    )
    before = environment_inventory()
    preserved_paths = [
        ROOT / name
        for name in (
            "pyproject.toml",
            "uv.lock",
            ".python-version",
            "docs/qualification/dm-authority-closure/dm-final.txt",
            "docs/qualification/dm-authority-closure/broader-final.txt",
            ".foundation/dm-authority-review/TRISHUL_V2_DM1_DM2_Authority_Closure_98fd55a88b75.zip",
        )
    ]
    preserved = {path.relative_to(ROOT).as_posix(): digest(path) for path in preserved_paths}
    work.mkdir(parents=True, exist_ok=args.resume)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    assert not (EVIDENCE / "setup-and-build.txt").exists() or args.resume, "preserve raw evidence"
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("PYTHON", "UV_", "PYTEST", "CONDA"))
        and key.upper() != "VIRTUAL_ENV"
    }
    environment.update(
        UV_OFFLINE="1",
        UV_NO_CACHE="1",
        UV_PYTHON_DOWNLOADS="never",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        SOURCE_DATE_EPOCH="1767225600",
    )
    uv = shutil.which("uv")
    assert uv is not None
    source = work / "source"
    if not args.resume:
        source.mkdir()
        with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", EXPECTED))) as archive:
            for name in archive.namelist():
                if name.startswith(
                    ("src/", "research/backtesting/", "tests/", "scripts/")
                ) or name in {
                    "pyproject.toml",
                    "uv.lock",
                    ".python-version",
                }:
                    target = source / name
                    assert target.resolve().is_relative_to(source)
                    if name.endswith("/"):
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(archive.read(name))
        source_files = {
            path.relative_to(source).as_posix(): digest(path)
            for path in source.rglob("*")
            if path.is_file()
        }
        (EVIDENCE / "committed-source-manifest.json").write_text(
            json.dumps({"commit": EXPECTED, "files": source_files}, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
    else:
        manifest = json.loads(
            (EVIDENCE / "committed-source-manifest.json").read_text(encoding="utf-8")
        )
        assert manifest["commit"] == EXPECTED
        assert all(
            digest(source / name) == expected for name, expected in manifest["files"].items()
        )
    venv = work / "wheel-env"
    python = venv / "Scripts/python.exe"
    run_dir = work / "run"
    run_dir.mkdir(exist_ok=args.resume)

    def run(
        label: str, command: list[str], *, output: str = "setup-and-build.txt", cwd: Path = run_dir
    ) -> None:
        print(label, flush=True)
        with (EVIDENCE / output).open("a", encoding="utf-8") as stream:
            stream.write(f"\n=== {label} ===\ncommand: {command!r}\ncwd: {cwd}\n")
            stream.write("PYTHONPATH/PYTHONHOME/VIRTUAL_ENV removed; isolated Python; offline uv\n")
            stream.flush()
            result = subprocess.run(
                command,
                cwd=cwd,
                env=environment,
                stdout=stream,
                stderr=subprocess.STDOUT,
                check=False,
            )
            stream.write(f"\nexit_code: {result.returncode}\n")
        if result.returncode:
            raise RuntimeError(f"{label} failed; see {EVIDENCE / output}")

    run("uv version", [uv, "--version"])
    run("development interpreter", [sys.executable, "-I", "-B", "--version"])
    run(
        "vetted locked bundle",
        [
            sys.executable,
            "-I",
            "-B",
            str(source / "scripts/wheel_bundle.py"),
            "verify",
            str(args.bundle.resolve()),
        ],
    )
    if not args.resume:
        run(
            "empty disposable environment",
            [
                uv,
                "--offline",
                "--no-cache",
                "venv",
                "--no-project",
                "--python",
                sys.executable,
                str(venv),
            ],
        )
        requirements = EVIDENCE / "locked-requirements.txt"
        run(
            "locked hashed export",
            [
                uv,
                "--offline",
                "--no-cache",
                "export",
                "--locked",
                "--python",
                str(python),
                "--all-groups",
                "--no-emit-project",
                "--no-annotate",
                "--quiet",
                "--format",
                "requirements.txt",
                "--output-file",
                str(requirements),
            ],
            cwd=source,
        )
        run(
            "install existing locked dependencies",
            [
                uv,
                "--offline",
                "--no-cache",
                "pip",
                "sync",
                "--python",
                str(python),
                "--no-index",
                "--require-hashes",
                "--only-binary",
                ":all:",
                "--link-mode",
                "copy",
                str(requirements),
                "--find-links",
                str(args.bundle.resolve() / "wheels"),
            ],
        )
        wheels = []
        for index in (1, 2):
            dest = work / f"wheel-{index}"
            run(
                f"candidate wheel build {index}",
                [
                    uv,
                    "--offline",
                    "--no-cache",
                    "build",
                    "--wheel",
                    "--no-build-isolation",
                    "--force-pep517",
                    "--python",
                    str(python),
                    "--out-dir",
                    str(dest),
                    str(source),
                ],
            )
            (wheel,) = dest.glob("*.whl")
            wheels.append(wheel)
        wheel = wheels[0]
        assert digest(wheel) == digest(wheels[1]), "wheel builds differ"
        candidate_req = EVIDENCE / "candidate-wheel-requirement.txt"
        candidate_req.write_text(
            f"trishul-v2 @ {wheel.as_uri()} --hash=sha256:{digest(wheel)}\n", encoding="utf-8"
        )
        run(
            "install actual hashed candidate wheel",
            [
                uv,
                "--offline",
                "--no-cache",
                "pip",
                "install",
                "--python",
                str(python),
                "--no-index",
                "--no-deps",
                "--require-hashes",
                "--link-mode",
                "copy",
                "-r",
                str(candidate_req),
            ],
        )
    else:
        wheels = [next((work / f"wheel-{index}").glob("*.whl")) for index in (1, 2)]
        wheel = wheels[0]
        assert digest(wheel) == digest(wheels[1])
        requirement = (EVIDENCE / "candidate-wheel-requirement.txt").read_text(encoding="utf-8")
        assert requirement == f"trishul-v2 @ {wheel.as_uri()} --hash=sha256:{digest(wheel)}\n"
    probe = EVIDENCE / "installed_probe_final.py"
    probe.write_text(PROBE.lstrip(), encoding="utf-8")
    run(
        "isolated installed provenance",
        [str(python), "-I", "-B", str(probe), str(venv), str(source), str(wheel), digest(wheel)],
        output="installed-provenance-final.txt",
    )
    run(
        "installed dependency check",
        [uv, "--offline", "--no-cache", "pip", "check", "--python", str(python)],
        output="dependency-check.txt",
    )
    target = (
        str(source / "tests/integration/test_installed.py")
        + "::test_installed_wheel_imports_without_capabilities"
    )
    pytest = [
        str(python),
        "-I",
        "-B",
        "-m",
        "pytest",
        "-p",
        "pytest_asyncio.plugin",
        "-c",
        str(source / "pyproject.toml"),
        "--cache-clear",
        "-o",
        "cache_dir=" + str(work / "pytest-cache"),
    ]
    run(
        "two unchanged installed-wheel tests",
        [*pytest, target, "-vv", "--tb=short"],
        output="installed-wheel-tests.txt",
    )
    run(
        "DM regressions on installed wheel",
        [
            *pytest,
            str(source / "tests/unit/configuration"),
            str(source / "tests/unit/credentials"),
            "-vv",
            "--tb=short",
        ],
        output="dm-installed-tests.txt",
    )
    assert re.search(
        r"collected 2 items", (EVIDENCE / "installed-wheel-tests.txt").read_text(encoding="utf-8")
    )
    assert re.search(
        r"2 passed", (EVIDENCE / "installed-wheel-tests.txt").read_text(encoding="utf-8")
    )
    assert re.search(
        r"collected 409 items", (EVIDENCE / "dm-installed-tests.txt").read_text(encoding="utf-8")
    )
    assert re.search(
        r"409 passed", (EVIDENCE / "dm-installed-tests.txt").read_text(encoding="utf-8")
    )
    assert before == environment_inventory(), "development environment changed"
    assert preserved == {
        path.relative_to(ROOT).as_posix(): digest(path) for path in preserved_paths
    }
    (EVIDENCE / "preservation.json").write_text(
        json.dumps(
            {
                "development_environment_file_count": len(before),
                "development_environment_inventory_unchanged": True,
                "preserved_sha256": preserved,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    result = {
        "source_commit": EXPECTED,
        "baseline": BASELINE,
        "wheel_path": wheel.relative_to(ROOT).as_posix(),
        "wheel_sha256": digest(wheel),
        "repeat_build_sha256": digest(wheels[1]),
        "python": platform.python_version(),
        "environment": venv.relative_to(ROOT).as_posix(),
        "installed_wheel_tests": "2 passed",
        "installed_dm_tests": "409 passed",
    }
    (EVIDENCE / "wheel-qualification.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
