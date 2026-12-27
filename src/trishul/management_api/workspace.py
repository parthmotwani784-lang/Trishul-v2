"""Exclusive ownership for management-created synthetic workspaces."""

import hashlib
import hmac
import json
import re
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .errors import Denied

_PREFIX = "trishul-dm3-offline-"
_NAME = re.compile(r"[a-f0-9]{32}")


def _marker(identifier: str, accounts: tuple[str, ...], key: bytes) -> str:
    if len(key) < 32:
        raise ValueError("workspace key must be at least 32 bytes")
    payload = json.dumps([identifier, sorted(accounts)], separators=(",", ":")).encode()
    return hmac.digest(key, payload, hashlib.sha256).hex()


def create_workspace(accounts: tuple[str, ...], key: bytes) -> str:
    identifier = uuid4().hex
    token = _marker(identifier, accounts, key)
    path = Path(tempfile.gettempdir()) / (_PREFIX + identifier)
    path.mkdir(mode=0o700)
    with (path / "owner").open("x", encoding="ascii") as stream:
        stream.write(token)
    return identifier


@contextmanager
def own_workspace(identifier: str, accounts: tuple[str, ...], key: bytes) -> Iterator[Path]:
    if not _NAME.fullmatch(identifier):
        raise Denied(503, "workspace_unverified")
    path = Path(tempfile.gettempdir()).resolve() / (_PREFIX + identifier)
    if path.resolve() != path or not path.is_dir():
        raise Denied(503, "workspace_unverified")
    allowed = {"owner", "writer.lock", "trishul-launcher.lock"}
    for stem in (
        "security.db",
        "configuration.db",
        "credentials.db",
        "correlation.db",
        "dm6-ruleswatcher.db",
        "dm7-launcher.db",
    ):
        allowed.update({stem, stem + "-shm", stem + "-wal", stem + "-journal"})
    for member in path.iterdir():
        if member.name not in allowed or member.is_symlink() or not member.is_file():
            raise Denied(503, "workspace_unverified")
    marker = path / "owner"
    if not marker.is_file() or marker.stat().st_size != 64:
        raise Denied(503, "workspace_unverified")
    if not hmac.compare_digest(
        marker.read_text(encoding="ascii"), _marker(identifier, accounts, key)
    ):
        raise Denied(503, "workspace_unverified")
    with (path / "writer.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as failure:
            raise Denied(409, "workspace_occupied") from failure
        yield path
