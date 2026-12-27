import subprocess
import sys
from pathlib import Path

import pytest

from trishul.offline.launcher_fixture import FixtureLauncher
from trishul.offline.startup import StartupLock


def test_launcher_respects_shared_cli_lock(tmp_path):
    lock = StartupLock(tmp_path / "trishul-launcher.lock")
    lock.acquire(tmp_path)
    owner = FixtureLauncher(tmp_path)
    try:
        assert owner.perform("op", "actor", "start", 0) == {"code": "instance_owned_elsewhere"}
        assert owner.view()["state"] == "stopped"
    finally:
        owner.close()
        lock.release()


def crash(root, after_spawn):
    import os

    launcher = FixtureLauncher(Path(root))
    if after_spawn == "yes":
        launcher._finish = lambda *_: os._exit(46)
    else:
        launcher._start = lambda *_: os._exit(46)
    launcher.perform("op", "actor", "start", 0)


@pytest.mark.parametrize("after_spawn", ["yes", "no"])
def test_crash_keeps_original_held_and_refuses_process_adoption(tmp_path, after_spawn, monkeypatch):
    script = "import runpy,sys;runpy.run_path(sys.argv[1])['crash'](*sys.argv[2:])"
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", script, __file__, str(tmp_path), after_spawn],
        timeout=10,
        capture_output=True,
    )
    assert result.returncode == 46, result.stderr
    reopened = FixtureLauncher(tmp_path)
    monkeypatch.setattr(reopened, "_start", lambda *_: pytest.fail("must not restart"))
    monkeypatch.setattr(reopened, "_stop", lambda: pytest.fail("must not adopt or stop"))
    assert reopened.view()["state"] == "recovery_required"
    assert reopened.lookup("op", "actor", "start") is None
    assert reopened.perform("new", "actor", "start", 1) is None
    assert reopened.perform("stop", "actor", "stop", 1) is None
    reopened.close()
