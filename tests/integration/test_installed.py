import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

import pytest

PROBE = Path(__file__).resolve().parents[1] / "support" / "import_probe.py"


@pytest.mark.integration
@pytest.mark.security
def test_installed_wheel_imports_without_capabilities(tmp_path: Path) -> None:
    package = distribution("trishul-v2")
    assert not package.requires
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(PROBE)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
