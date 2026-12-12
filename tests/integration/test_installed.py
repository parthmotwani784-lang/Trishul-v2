import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

import pytest

PROBE = Path(__file__).resolve().parents[1] / "support" / "import_probe.py"
PILOT = Path(__file__).resolve().parents[2] / "scripts/dukascopy_pilot.py"


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize("surface", ["foundation", "contracts"])
def test_installed_wheel_imports_without_capabilities(tmp_path: Path, surface: str) -> None:
    package = distribution("trishul-v2")
    assert package.requires == [
        "duckdb==2.0.1",
        "pyarrow==26.0.1",
        "pydantic==2.14.4",
        "tzdata==2026.6",
    ]
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(PROBE), surface],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.integration
@pytest.mark.security
def test_pilot_denies_plan_outside_ignored_storage(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    marker = "synthetic-private-plan-content"
    plan.write_text(marker, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(PILOT), "--execute", "--approved-private-plan", str(plan)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 2
    assert "ignored private plan" in result.stderr
    assert marker not in result.stdout + result.stderr
