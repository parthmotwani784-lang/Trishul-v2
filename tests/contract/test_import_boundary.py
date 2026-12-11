import subprocess
import sys
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[2] / "scripts" / "check_boundaries.py"


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("import socket as transport", "forbidden import socket"),
        ("from subprocess import run", "forbidden import subprocess"),
        ("import application_sdk", "forbidden import application_sdk"),
        ("from .terminal import submit", "unknown local module trishul.terminal"),
        ("loader = __import__", "dynamic loading via __import__"),
        ("from builtins import __import__ as load", "dynamic loading via builtins.__import__"),
        ("import builtins as b\nb.__import__('socket')", "dynamic loading via __import__"),
    ],
)
def test_forbidden_import_fixture(tmp_path: Path, code: str, message: str) -> None:
    (tmp_path / "__init__.py").write_text(code, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", str(CHECK), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 1
    assert message in result.stdout


def test_import_cycle_fixture(tmp_path: Path) -> None:
    (tmp_path / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "one.py").write_text("from . import two", encoding="utf-8")
    (tmp_path / "two.py").write_text("from .one import name", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", str(CHECK), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 1
    assert "Import cycle" in result.stdout
