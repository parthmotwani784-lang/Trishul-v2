"""OS-backed exclusive startup ownership and mode dispatch for the launcher.

Uses platform-native advisory file locks (fcntl.flock on Linux,
msvcrt.locking on Windows) held via an open file descriptor for the
entire lifetime of ownership. PID metadata in the lock file is
informational only — never used to determine ownership.
"""

from __future__ import annotations

import os
import stat
import sys
from enum import StrEnum
from pathlib import Path
from types import TracebackType


class StartupMode(StrEnum):
    DIAGNOSTIC = "diagnostic"
    OFFLINE = "offline"


class StartupLockHeld(RuntimeError):
    """Raised when a concurrent startup attempt cannot acquire the lock."""


class StartupLock:
    """OS-backed exclusive startup ownership lock.

    The lock file has a stable identity derived from the resolved canonical
    root path. Ownership is established by an OS-level advisory lock held on
    an open file descriptor, not by PID-file inspection. The fd is held for
    the entire lifetime of ownership (runtime construction, recovery,
    operation, shutdown). The file survives release and handoff.
    """

    def __init__(self, lock_path: Path) -> None:
        self._lock_path = lock_path
        self._fd: int | None = None
        self._owned = False

    @property
    def lock_path(self) -> Path:
        return self._lock_path

    @property
    def is_held(self) -> bool:
        return self._owned and self._fd is not None

    def acquire(self, root: Path) -> None:
        """Acquire exclusive ownership for the given root.

        Raises StartupLockHeld if another process already holds the lock.
        Raises ValueError for unsafe or ambiguous root paths.
        """
        if self._owned:
            raise RuntimeError("this StartupLock already holds ownership")

        canonical = self._canonical_root(root)
        path = canonical / self._lock_path.name
        if self._lock_path.parent.resolve() != canonical or path.is_symlink():
            raise ValueError("Unsafe startup lock path")

        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        fd = os.open(path, flags, 0o600)

        try:
            self._try_lock(fd)
        except OSError, PermissionError:
            os.close(fd)
            raise StartupLockHeld(
                f"exclusive startup lock already held for root {canonical}"
            ) from None
        try:
            held = os.fstat(fd)
            current = path.stat(follow_symlinks=False)
            if (
                not stat.S_ISREG(held.st_mode)
                or held.st_nlink != 1
                or not os.path.samestat(held, current)
            ):
                raise ValueError("Unsafe startup lock identity")
        except BaseException:
            os.close(fd)
            raise

        self._fd = fd
        self._owned = True
        self._write_metadata()

    def _canonical_root(self, root: Path) -> Path:
        resolved = root.resolve(strict=False)
        if not resolved.exists():
            raise ValueError(f"root does not exist: {resolved}")
        if not resolved.is_dir():
            raise ValueError(f"root is not a directory: {resolved}")
        return resolved

    def _try_lock(self, fd: int) -> None:
        if sys.platform == "win32":
            import msvcrt

            # Lock one byte non-blockingly; failure means another process holds it.
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _write_metadata(self) -> None:
        """Write informational PID metadata. Never used for ownership decisions."""
        if self._fd is None:
            return
        try:
            payload = f"{os.getpid()}\n".encode()
            os.lseek(self._fd, 0, os.SEEK_SET)
            os.ftruncate(self._fd, 0)
            os.write(self._fd, payload)
            os.fsync(self._fd)
        except OSError:
            # Metadata is informational only; failure does not affect ownership.
            pass

    def release(self) -> None:
        """Release ownership while preserving the shared lock object's identity."""
        if not self._owned or self._fd is None:
            return

        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
            self._owned = False

    def __enter__(self) -> StartupLock:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()

    def __del__(self) -> None:
        # Best-effort release on garbage collection; prefer explicit release().
        if self._owned and self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass


def parse_mode(value: str | None) -> StartupMode:
    """Parse a CLI --mode value into a StartupMode.

    None or absent defaults to OFFLINE. Unrecognized values raise ValueError.
    """
    if value is None:
        return StartupMode.OFFLINE
    try:
        return StartupMode(value)
    except ValueError:
        raise ValueError(
            f"unsupported operating mode: {value!r}; "
            f"supported modes: {', '.join(m.value for m in StartupMode)}"
        ) from None
