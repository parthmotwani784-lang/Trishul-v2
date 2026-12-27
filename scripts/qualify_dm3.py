"""Build and test a committed DM-3 candidate using the existing locked bundle."""

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = "5f6f411c6fc47bc952d2520f9f0be9c538658afd"
TESTS = (
    "tests/unit/management_api",
    "tests/integration/management_api",
    "tests/unit/configuration",
    "tests/unit/credentials",
    "tests/unit/test_dashboard.py",
    "tests/contract",
)
PROBES = "tests/integration/test_installed.py::test_installed_wheel_imports_without_capabilities"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    assert sys.version_info[:3] == (3, 14, 11)
    bundle, work = args.bundle.resolve(), args.work.resolve()
    assert work.is_relative_to((ROOT / ".foundation").resolve())
    work.mkdir(parents=True)
    logs = work / "evidence"
    logs.mkdir()
    uv_path = shutil.which("uv")
    assert uv_path
    uv = [uv_path, "--offline", "--no-cache", "--no-python-downloads"]
    environment = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("PYTHON", "UV_", "PYTEST")) and k.upper() != "VIRTUAL_ENV"
    }
    environment.update(SOURCE_DATE_EPOCH="1767225600", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")

    def run(label: str, command: list[str], cwd: Path = work) -> None:
        print(label, flush=True)
        with (logs / (label + ".txt")).open("x", encoding="utf-8") as stream:
            stream.write(f"command: {command!r}\ncwd: {cwd}\n")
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
        result.check_returncode()

    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    archive = subprocess.check_output(["git", "archive", "--format=zip", head], cwd=ROOT)
    source = work / "source"
    with zipfile.ZipFile(io.BytesIO(archive)) as snapshot:
        snapshot.extractall(source)
    (logs / "source-commit.txt").write_text(head + "\n", encoding="ascii")
    run(
        "frozen-source",
        [
            "git",
            "diff",
            "--exit-code",
            FROZEN,
            head,
            "--",
            "src/trishul/configuration",
            "src/trishul/contracts",
            "src/trishul/dashboard",
            "tests/unit/configuration",
            "tests/unit/credentials",
            "pyproject.toml",
            "uv.lock",
            ".python-version",
        ],
        ROOT,
    )
    credentials_delta = subprocess.check_output(
        ["git", "diff", "--name-only", FROZEN, head, "--", "src/trishul/credentials"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    assert set(credentials_delta) == {
        "src/trishul/credentials/correlation.py",
        "src/trishul/credentials/persistence.py",
        "src/trishul/credentials/providers.py",
        "src/trishul/credentials/synthetic.py",
    }
    (logs / "authorized-credential-delta.txt").write_text(
        "\n".join(credentials_delta) + "\n", encoding="ascii"
    )
    dev = [sys.executable, "-I", "-B"]
    pytest = [
        "-m",
        "pytest",
        "-p",
        "pytest_asyncio.plugin",
        "-o",
        "cache_dir=" + str(work / "pytest-cache"),
        "-vv",
    ]
    run("source-tests", [*dev, *pytest, *TESTS], ROOT)
    target = [
        "src/trishul/management_api",
        "src/trishul/credentials/correlation.py",
        "src/trishul/credentials/persistence.py",
        "src/trishul/credentials/providers.py",
        "src/trishul/credentials/synthetic.py",
        "tests/unit/management_api",
        "tests/integration/management_api",
        "scripts/qualify_dm3.py",
    ]
    run("ruff", [*dev, "-m", "ruff", "check", *target], ROOT)
    run("format", [*dev, "-m", "ruff", "format", "--check", *target], ROOT)
    run(
        "mypy",
        [
            *dev,
            "-m",
            "mypy",
            "--strict",
            "src/trishul/management_api",
            "src/trishul/credentials/correlation.py",
            "src/trishul/credentials/persistence.py",
            "src/trishul/credentials/providers.py",
            "src/trishul/credentials/synthetic.py",
        ],
        ROOT,
    )
    run("bundle", [*dev, str(source / "scripts/wheel_bundle.py"), "verify", str(bundle)])
    venv = work / "venv"
    python = venv / "Scripts/python.exe"
    run("venv", [*uv, "venv", "--no-project", "--python", sys.executable, str(venv)])
    requirements = work / "locked-requirements.txt"
    run(
        "export",
        [
            *uv,
            "export",
            "--locked",
            "--all-groups",
            "--no-emit-project",
            "--python",
            str(python),
            "--output-file",
            str(requirements),
        ],
        source,
    )
    select = ["--python", str(python)]
    run(
        "sync",
        [
            *uv,
            "pip",
            "sync",
            *select,
            "--no-index",
            "--require-hashes",
            "--only-binary",
            ":all:",
            "--link-mode",
            "copy",
            str(requirements),
            "--find-links",
            str(bundle / "wheels"),
        ],
    )
    wheels: list[Path] = []
    for index in (1, 2):
        dest = work / f"wheel-{index}"
        run(
            f"build-{index}",
            [
                *uv,
                "build",
                "--wheel",
                "--no-build-isolation",
                "--force-pep517",
                *select,
                "--out-dir",
                str(dest),
                str(source),
            ],
        )
        (wheel,) = dest.glob("*.whl")
        wheels.append(wheel)
    first, second = (hashlib.sha256(w.read_bytes()).hexdigest() for w in wheels)
    assert first == second
    (logs / "wheel-sha256.txt").write_text(f"{first}  {wheels[0].name}\n", encoding="ascii")
    install = work / "candidate.txt"
    install.write_text(
        f"trishul-v2 @ {wheels[0].as_uri()} --hash=sha256:{first}\n", encoding="ascii"
    )
    run(
        "install",
        [
            *uv,
            "pip",
            "install",
            *select,
            "--no-index",
            "--no-deps",
            "--require-hashes",
            "-r",
            str(install),
        ],
    )
    run("pip-check", [*uv, "pip", "check", *select])
    pinned = [str(python), "-I", "-B"]
    probe = """
+from pathlib import Path
+import importlib
+import sys
+import zipfile
+assert sys.version_info[:3] == (3,14,11)
+print(sys.version, sys.executable, sys.prefix, sys.path)
+with zipfile.ZipFile(sys.argv[1]) as wheel:
+    for member in wheel.namelist():
+        if member.startswith(('trishul/management_api/', 'trishul/configuration/', 'trishul/credentials/')) and member.endswith('.py'):
+            name = member[:-3].replace('/', '.').removesuffix('.__init__')
+            path = Path(importlib.import_module(name).__file__).resolve()
+            assert path.is_relative_to(Path(sys.prefix).resolve())
+            assert path.read_bytes() == wheel.read(member)
+            print(name, path)
+""".replace("\n+", "\n")
    run("installed-provenance", [*pinned, "-c", probe, str(wheels[0])])
    installed_paths = [str(source / path) for path in TESTS]
    file, target_name = PROBES.split("::")
    run(
        "installed-tests",
        [
            *pinned,
            *pytest,
            "-c",
            str(source / "pyproject.toml"),
            *installed_paths,
            str(source / file) + "::" + target_name,
        ],
    )


if __name__ == "__main__":
    main()
