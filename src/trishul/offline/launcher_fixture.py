"""Bounded Launcher ownership for a single inert process in a disposable root."""

import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Literal

from .startup import StartupLock, StartupLockHeld

Action = Literal["start", "stop"]
PROFILE = "offline"
_PROFILE_REVISION = "inert-stdin-worker-v1"
_WORKER = "import sys; sys.stdin.buffer.read(1)"


class FixtureLauncher:
    """Only this owner can address its own inert child through an OS handle."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve(strict=True)
        self._path = self._root / "dm7-launcher.db"
        self._mutex = RLock()
        self._lock = StartupLock(self._root / "trishul-launcher.lock")
        self._child: subprocess.Popen[bytes] | None = None
        self._generation: int | None = None
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """CREATE TABLE IF NOT EXISTS launcher_instance (
                    id INTEGER PRIMARY KEY CHECK(id=1), generation INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('stopped','starting','running','stopping'))
                ) STRICT"""
            )
            db.execute("INSERT OR IGNORE INTO launcher_instance VALUES(1,0,'stopped')")
            db.execute(
                """CREATE TABLE IF NOT EXISTS launcher_intent (
                    operation TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
                    profile TEXT NOT NULL, generation INTEGER NOT NULL, outcome TEXT
                ) STRICT"""
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=2)

    def diagnostics(self) -> dict[str, object]:
        interpreter = (
            sys.implementation.name == "cpython"
            and sys.version_info[:3] == (3, 14, 11)
            and Path(sys.executable).is_file()
        )
        storage = self._root.is_dir() and shutil.disk_usage(self._root).free >= 64 * 1024**2
        return {
            "profile": PROFILE,
            "profile_revision": _PROFILE_REVISION,
            "state": "ready" if interpreter and storage else "blocked",
            "checks": {"interpreter": interpreter, "fixture_storage": storage},
            "execution": "disabled",
            "protection": "runtime_out_of_scope",
            "observed_at": datetime.now(UTC).isoformat(),
        }

    def view(self) -> dict[str, object]:
        with self._mutex, closing(self._connect()) as db:
            generation, state = db.execute(
                "SELECT generation,state FROM launcher_instance WHERE id=1"
            ).fetchone()
            verified = (
                self._generation == generation
                and self._child is not None
                and self._lock.is_held
                and self._child.poll() is None
            )
            if state != "stopped" and (state != "running" or not verified):
                state = "recovery_required"
            return {
                "profile": PROFILE,
                "generation": generation,
                "state": state,
                "execution": "disabled",
                "protection": "runtime_out_of_scope",
                "observed_at": datetime.now(UTC).isoformat(),
            }

    def perform(
        self, operation: str, actor: str, action: Action, expected: int
    ) -> dict[str, object] | None:
        with self._mutex:
            current = self.view()
            if current["state"] == "recovery_required":
                return None
            if current["generation"] != expected:
                return {"code": "stale_instance"}
            if action == "start":
                if current["state"] != "stopped":
                    return {"code": "instance_running"}
                if self.diagnostics()["state"] != "ready" or expected >= 2**63 - 1:
                    return {"code": "preflight_blocked"}
                try:
                    self._lock.acquire(self._root)
                except StartupLockHeld:
                    return {"code": "instance_owned_elsewhere"}
                if self.diagnostics()["state"] != "ready":
                    self._lock.release()
                    return {"code": "preflight_blocked"}
            elif current["state"] != "running":
                return {"code": "instance_not_running"}
            generation = expected + 1 if action == "start" else expected
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "INSERT INTO launcher_intent VALUES(?,?,?,?,?,NULL)",
                    (operation, actor, action, _PROFILE_REVISION, generation),
                )
                db.execute(
                    "UPDATE launcher_instance SET generation=?,state=? WHERE id=1",
                    (generation, "starting" if action == "start" else "stopping"),
                )
            if action == "start":
                self._start(generation)
                state = "running"
            else:
                self._stop()
                state = "stopped"
            result = self._finish(operation, generation, state)
            if action == "stop":
                self._lock.release()
            return result

    def _start(self, generation: int) -> None:
        self._child = subprocess.Popen(
            [sys.executable, "-I", "-B", "-S", "-c", _WORKER],
            cwd=self._root,
            env={key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ},
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        self._generation = generation
        if self._child.poll() is not None:
            raise RuntimeError("Inert child exited during spawn")

    def _stop(self) -> None:
        child = self._child
        if child is None or child.stdin is None or not self._lock.is_held:
            raise RuntimeError("Original process handle is unavailable")
        child.stdin.close()
        if child.wait(timeout=3) != 0:
            raise RuntimeError("Inert child did not exit cleanly")
        self._child = None
        self._generation = None

    def _finish(self, operation: str, generation: int, state: str) -> dict[str, object]:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE launcher_intent SET outcome=? WHERE operation=?", (state, operation))
            db.execute("UPDATE launcher_instance SET state=? WHERE id=1", (state,))
        return {"code": state, "generation": generation}

    def lookup(self, operation: str, actor: str, action: Action) -> dict[str, object] | None:
        with self._mutex, closing(self._connect()) as db:
            result = db.execute(
                """SELECT generation,outcome FROM launcher_intent
                   WHERE operation=? AND actor=? AND action=? AND profile=?""",
                (operation, actor, action, _PROFILE_REVISION),
            ).fetchone()
        return {"code": result[1], "generation": result[0]} if result and result[1] else None

    def close(self) -> None:
        """Close an inert child at host exit; keep its durable state for review."""
        with self._mutex:
            if self._child is not None:
                try:
                    self._stop()
                except OSError, RuntimeError, subprocess.TimeoutExpired:
                    # This handle refers only to the privately spawned inert child.
                    self._child.kill()
                    self._child.wait(timeout=3)
                    self._child = None
            self._lock.release()
