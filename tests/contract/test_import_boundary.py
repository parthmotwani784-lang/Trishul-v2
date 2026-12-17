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


@pytest.mark.parametrize(
    ("file", "code", "expected", "message"),
    [
        ("contracts/model.py", "from pydantic import BaseModel", 0, "boundaries passed"),
        ("outside.py", "import pydantic", 1, "forbidden import pydantic"),
        ("ports/adapter.py", "import pydantic", 1, "forbidden import pydantic"),
        ("contracts/model.py", "import pydantic_core", 1, "forbidden import pydantic_core"),
        ("contracts/model.py", "from ..ports import adapter", 1, "forbidden layer import"),
        ("outside.py", "from .contracts import model", 1, "forbidden layer import"),
        ("data_factory/store.py", "import duckdb; import pyarrow", 0, "boundaries passed"),
        ("data_factory/ticks.py", "import duckdb", 1, "forbidden import duckdb"),
        ("data_factory/store.py", "import MetaTrader5", 1, "forbidden import MetaTrader5"),
        ("data_factory/store.py", "import socket", 1, "forbidden import socket"),
        (
            "data_factory/calendar.py",
            "from importlib.resources import files",
            0,
            "boundaries passed",
        ),
        ("data_factory/calendar.py", "import importlib", 1, "forbidden import importlib"),
        (
            "data_factory/ticks.py",
            "from importlib.resources import files",
            1,
            "forbidden import importlib",
        ),
        ("contracts/model.py", "from ..data_factory import store", 1, "forbidden layer import"),
        ("risk_authority/ledger.py", "import sqlite3", 0, "boundaries passed"),
        ("risk_authority/sizing.py", "import sqlite3", 1, "forbidden import sqlite3"),
        ("risk_authority/ledger.py", "import socket", 1, "forbidden import socket"),
        ("shiva/execution.py", "import sqlite3", 0, "boundaries passed"),
        ("shiva/execution.py", "import socket", 1, "forbidden import socket"),
        ("shiva/simulator.py", "import sqlite3", 1, "forbidden import sqlite3"),
        ("a24/features.py", "import sqlite3", 0, "boundaries passed"),
        ("a24/registry.py", "import sqlite3", 0, "boundaries passed"),
        ("a24/protected_reservation.py", "import sqlite3", 0, "boundaries passed"),
        ("a24/runtime.py", "import sqlite3", 1, "forbidden import sqlite3"),
        ("a24/runtime.py", "import socket", 1, "forbidden import socket"),
        ("a24/runtime.py", "import shared_features", 0, "boundaries passed"),
        ("shiva/simulator.py", "import shared_features", 1, "forbidden import shared_features"),
        ("contracts/model.py", "from ..shiva import execution", 1, "forbidden layer import"),
        (
            "risk_authority/sizing.py",
            "from ..data_factory.store import read",
            1,
            "forbidden layer import",
        ),
        (
            "firm_intelligence.py",
            "from .data_factory.calendar import wall_utc",
            0,
            "boundaries passed",
        ),
        (
            "firm_intelligence.py",
            "from .data_factory.store import open_store",
            1,
            "forbidden layer import",
        ),
        (
            "data_factory/store.py",
            "from ..firm_intelligence import evaluate",
            1,
            "forbidden layer import",
        ),
    ],
)
def test_phase_two_layer_fixture(
    tmp_path: Path,
    file: str,
    code: str,
    expected: int,
    message: str,
) -> None:
    for path in (
        "__init__.py",
        "contracts/__init__.py",
        "ports/__init__.py",
        "ports/adapter.py",
        "data_factory/__init__.py",
        "data_factory/store.py",
        "data_factory/calendar.py",
        "firm_intelligence.py",
        "risk_authority/__init__.py",
        "a24/__init__.py",
        "shiva/__init__.py",
        "shiva/execution.py",
        "shiva/simulator.py",
    ):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
    (tmp_path / file).write_text(code, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", str(CHECK), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == expected
    assert message in result.stdout
