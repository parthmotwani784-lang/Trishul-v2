import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep

import pytest

from trishul.offline.startup import StartupLock, StartupLockHeld


def test_lock_file_identity_survives_release_and_successor(tmp_path: Path) -> None:
    path = tmp_path / "launcher.lock"
    first, successor = StartupLock(path), StartupLock(path)
    first.acquire(tmp_path)
    identity = path.stat().st_ino
    with pytest.raises(StartupLockHeld):
        successor.acquire(tmp_path)
    first.release()
    assert path.is_file(), "releasing ownership must keep the shared lock file"
    successor.acquire(tmp_path)
    try:
        assert path.stat().st_ino == identity
    finally:
        successor.release()
    assert path.stat().st_ino == identity


def test_successor_waits_for_owner_and_acquires_after_process_exit(tmp_path: Path) -> None:
    child = subprocess.Popen(
        [
            sys.executable,
            "-I",
            "-c",
            "import sys;from pathlib import Path;from trishul.offline.startup import StartupLock;"
            "p=Path(sys.argv[1]);lock=StartupLock(p/'launcher.lock');lock.acquire(p);"
            "print('held',flush=True);sys.stdin.read()",
            str(tmp_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        assert child.stdout is not None
        assert child.stdout.readline().strip() == b"held"
        lock = StartupLock(tmp_path / "launcher.lock")
        with pytest.raises(StartupLockHeld):
            lock.acquire(tmp_path)
    finally:
        child.kill()
        child.wait(timeout=5)
        if child.stdout:
            child.stdout.close()
        if child.stdin:
            child.stdin.close()
    deadline = monotonic() + 3
    while True:
        try:
            lock.acquire(tmp_path)
            break
        except StartupLockHeld:
            if monotonic() >= deadline:
                raise
            sleep(0.05)
    lock.release()
