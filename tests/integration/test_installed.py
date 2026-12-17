import asyncio
import hashlib
import importlib.util
import json
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

import pytest

from trishul.offline.research import ResearchWorker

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
        "aiofiles==25.1.0",
        "aiosqlite==0.21.0",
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


@pytest.mark.integration
def test_installed_research_cli_reuses_frozen_engine(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "-I",
        "-B",
        "-m",
        "night_backtester.cli",
        "run",
        "--target",
        "1",
        "--work-dir",
        str(tmp_path),
    ]
    result = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert list((tmp_path / "reports").glob("*.json"))


@pytest.mark.integration
def test_all_installed_v11_sources_match_the_frozen_manifest() -> None:
    root = Path(__file__).resolve().parents[2]
    pins = json.loads((root / "tests/fixtures/v11_sha256.json").read_text(encoding="utf-8"))
    assert pins["commit"] == "16150c3154144ebf5f742bc2393002f19b0be392"
    folder = root / "research/backtesting"
    assert set(pins["files"]) == {path.name for path in folder.glob("*.py")}
    for name, expected in pins["files"].items():
        raw = (folder / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == expected, name
        if not name.startswith("test_"):
            installed = importlib.util.find_spec(name.removesuffix(".py"))
            assert installed and installed.origin, name
            source = Path(installed.origin).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(source).hexdigest() == expected, name


@pytest.mark.integration
async def test_supervised_research_runs_in_a_child_and_publishes_report(tmp_path, mock_clock):
    worker = ResearchWorker(tmp_path / "research", mock_clock, target=1)
    await worker.start()
    try:
        async with asyncio.timeout(45):
            while (view := await worker.view()).status in {"queued", "running"}:
                await asyncio.sleep(0.05)
        assert view.status == "completed"
        assert view.completed == 1
        assert view.morning_report_digest is not None
    finally:
        await worker.stop()
