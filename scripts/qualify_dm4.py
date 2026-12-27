"""Run the frozen qualification with the account workspace fixtures."""

import argparse
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FREEZE = "4a9cb6785cdfc2e253b5e36275a633f8bad780a6"
UI_TESTS = "tests/integration/management_ui"
UI = "src/trishul/management_ui"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    assert sys.version_info[:3] == (3, 14, 11)
    assert work.is_relative_to(ROOT / ".foundation")
    frozen_paths = [
        "src/trishul/credentials",
        "src/trishul/configuration",
        "src/trishul/contracts",
        "src/trishul/management_api",
        "src/trishul/dashboard",
        "tests/unit/credentials",
        "tests/unit/configuration",
        "tests/unit/management_api",
        "tests/integration/management_api",
        "scripts/qualify_dm3.py",
        "pyproject.toml",
        "uv.lock",
    ]
    delta = subprocess.check_output(
        ["git", "diff", "--name-only", FREEZE, "HEAD", "--", *frozen_paths],
        cwd=ROOT,
        text=True,
    ).splitlines()
    assert set(delta) <= {
        "src/trishul/management_api/domain.py",
        "src/trishul/management_api/receipts.py",
        "src/trishul/management_api/routes.py",
        "src/trishul/management_api/service.py",
    }, delta
    frozen = runpy.run_path(str(ROOT / "scripts/qualify_dm3.py"))
    qualify = frozen["main"]
    qualify.__globals__["TESTS"] = (*frozen["TESTS"], UI_TESTS)
    qualify()
    evidence = work / "evidence"
    (evidence / "narrow-registry-extension.txt").write_text(
        "\n".join(delta) + "\n", encoding="ascii"
    )
    dev = [sys.executable, "-I", "-B", "-m"]
    targets = [UI, UI_TESTS, "scripts/qualify_dm4.py"]
    checks = {
        "dm4-mypy": [*dev, "mypy", "--strict", UI],
        "dm4-ruff": [*dev, "ruff", "check", *targets],
        "dm4-format": [*dev, "ruff", "format", "--check", *targets],
    }
    for filename, command in checks.items():
        with (evidence / (filename + ".txt")).open("w", encoding="utf-8") as log:
            log.write(repr(command) + "\n")
            log.flush()
            subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    (wheel,) = (work / "wheel-1").glob("*.whl")
    probe = """
import importlib
import sys
import zipfile
from pathlib import Path
for name in ('trishul', 'trishul.management_ui', 'trishul.management_ui.client',
             'trishul.management_ui.page', 'trishul.management_ui.workspace'):
    module = importlib.import_module(name)
    path = Path(module.__file__).resolve()
    package = Path(sys.prefix).resolve() / 'Lib' / 'site-packages'
    relative = path.relative_to(package).as_posix()
    with zipfile.ZipFile(sys.argv[1]) as wheel:
        assert path.read_bytes() == wheel.read(relative)
    print(sys.version.split()[0], name, path)
"""
    with (evidence / "dm4-wheel-provenance.txt").open("w", encoding="utf-8") as log:
        subprocess.run(
            [str(work / "venv/Scripts/python.exe"), "-I", "-B", "-c", probe, str(wheel)],
            cwd=work,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )


if __name__ == "__main__":
    main()
