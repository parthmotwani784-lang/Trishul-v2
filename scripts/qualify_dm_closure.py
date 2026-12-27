"""Capture raw offline DM checks without installing or changing environments."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    label, *arguments = sys.argv[1:]
    root = Path(__file__).resolve().parents[1]
    evidence = root / "docs" / "qualification" / "dm-authority-closure"
    evidence.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(root / "src"), str(root / "research" / "backtesting")]
    )
    environment["PYTHONIOENCODING"] = "utf-8"
    command = [sys.executable, *arguments]
    with (evidence / f"{label}.txt").open("w", encoding="utf-8") as stream:
        stream.write(
            f"command: {command!r}\ncwd: {root}\nPYTHONPATH: {environment['PYTHONPATH']}\n"
        )
        stream.flush()
        result = subprocess.run(
            command, cwd=root, env=environment, stdout=stream, stderr=subprocess.STDOUT, check=False
        )
        stream.write(f"\nexit_code: {result.returncode}\n")
    print(f"{label}: exit_code={result.returncode}; {evidence / (label + '.txt')}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
