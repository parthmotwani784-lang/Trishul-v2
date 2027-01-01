"""Populate the dedicated venv offline from unchanged uv.lock, requiring artifact hashes."""

import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
assert sys.version_info[:3] == (3, 14, 11)
assert Path(sys.prefix).name == ".venv-vishnu"
requirements = root / ".foundation/locked-requirements.txt"
requirements.parent.mkdir(parents=True, exist_ok=True)
subprocess.run(
    [
        "uv",
        "export",
        "--frozen",
        "--offline",
        "--no-emit-project",
        "--all-groups",
        "--output-file",
        str(requirements),
    ],
    cwd=root,
    check=True,
    stdout=subprocess.DEVNULL,
)
command = [
    "uv",
    "pip",
    "install",
    "--offline",
    "--require-hashes",
    "--no-deps",
    "--python",
    sys.executable,
    "-r",
    str(requirements),
]
for directory in sys.argv[1:]:
    command.extend(["--find-links", str(Path(directory).resolve())])
subprocess.run(command, cwd=root, check=True)
