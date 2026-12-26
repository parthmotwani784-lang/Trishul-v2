"""OS lifetime guards and owned containment for ND-ADR-001 v2.

No PID-only recovery decisions. Unknown scope/API failures mean not quiescent.
Guard names contain an operation nonce, never a destination or credential.
"""

from __future__ import annotations

import ctypes
import os
import re
import signal
import socket
import sys
import threading
from hashlib import sha256
from pathlib import Path
from typing import Any

_held: set[str] = set()
_held_lock = threading.Lock()
_NONCE = re.compile(r"[a-f0-9]{32}\Z")


def _kernel() -> Any:
    factory = getattr(ctypes, "WinDLL", None)
    if factory is None:
        raise RuntimeError("Windows ownership API unavailable")
    kernel = factory("kernel32", use_last_error=True)
    for name in ("CreateMutexW", "CreateJobObjectW"):
        getattr(kernel, name).restype = ctypes.c_void_p
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.SetInformationJobObject.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    ]
    kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    return kernel


def ownership_scope() -> str:
    if sys.platform == "win32":
        session = ctypes.c_uint32()
        if not _kernel().ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
            raise RuntimeError("worker ownership scope unavailable")
        return f"win32-session-{session.value}"
    if sys.platform == "linux":
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        namespace = os.readlink("/proc/self/ns/net")
        return "linux-" + sha256(f"{boot}|{namespace}|{os.getuid()}".encode()).hexdigest()
    raise RuntimeError("unsupported worker ownership platform")


class OperationGuard:
    """An exclusive lifetime guard; release must occur on the acquiring thread."""

    def __init__(self, name: str, handle: int | socket.socket) -> None:
        self.name = name
        self.handle = handle
        self.closed = False

    @classmethod
    def acquire(cls, nonce: str, phase: str) -> OperationGuard | None:
        if not _NONCE.fullmatch(nonce) or phase not in {"preparation", "worker"}:
            return None
        name = f"trishul-nd-{nonce}-{phase}"
        with _held_lock:
            if name in _held:
                return None
            try:
                if sys.platform == "win32":
                    kernel = _kernel()
                    handle = kernel.CreateMutexW(None, False, "Local\\" + name)
                    if not handle:
                        return None
                    code = kernel.WaitForSingleObject(handle, 0)
                    if code not in (0, 0x80):  # acquired or abandoned owner
                        kernel.CloseHandle(handle)
                        return None
                    result = cls(name, int(handle))
                elif sys.platform == "linux":
                    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
                    try:
                        sock.bind("\0" + name)
                    except BaseException:
                        sock.close()
                        raise
                    result = cls(name, sock)
                else:
                    return None
            except Exception:
                return None
            _held.add(name)
            return result

    def close(self) -> None:
        if self.closed:
            return
        if isinstance(self.handle, int):
            kernel = _kernel()
            kernel.ReleaseMutex(self.handle)
            kernel.CloseHandle(self.handle)
        else:
            self.handle.close()
        self.closed = True
        with _held_lock:
            _held.discard(self.name)


def operation_quiescent(nonce: str, scope: str) -> bool:
    """Both lifetime guards must be free in the exact original OS scope."""
    try:
        if scope != ownership_scope():
            return False
    except Exception:
        return False
    preparation = OperationGuard.acquire(nonce, "preparation")
    if preparation is None:
        return False
    worker = None
    try:
        worker = OperationGuard.acquire(nonce, "worker")
        return worker is not None
    finally:
        if worker is not None:
            worker.close()
        preparation.close()


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64),
        ("job_time", ctypes.c_int64),
        ("flags", ctypes.c_uint32),
        ("min_working_set", ctypes.c_size_t),
        ("max_working_set", ctypes.c_size_t),
        ("active_processes", ctypes.c_uint32),
        ("affinity", ctypes.c_size_t),
        ("priority", ctypes.c_uint32),
        ("scheduling", ctypes.c_uint32),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", _BasicLimits),
        ("io_counters", ctypes.c_uint64 * 6),
        ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t),
        ("peak_job_memory", ctypes.c_size_t),
    ]


class OwnedContainment:
    """Parent-owned kill-on-close job, or Linux child parent-death containment."""

    def __init__(self) -> None:
        self.handle: int | None = None
        if sys.platform == "win32":
            kernel = _kernel()
            handle = kernel.CreateJobObjectW(None, None)
            if not handle:
                raise RuntimeError("worker containment unavailable")
            limits = _ExtendedLimits()
            limits.basic.flags = 0x2000 | 0x8 | 0x100
            limits.basic.active_processes = 1
            limits.process_memory = 512 * 1024 * 1024
            if not kernel.SetInformationJobObject(
                handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
            ):
                kernel.CloseHandle(handle)
                raise RuntimeError("worker limits unavailable")
            self.handle = int(handle)
        elif sys.platform != "linux":
            raise RuntimeError("worker containment unsupported")

    def assign(self, process_handle: int) -> None:
        if self.handle is not None:
            if not _kernel().AssignProcessToJobObject(self.handle, process_handle):
                raise RuntimeError("worker containment assignment failed")

    def terminate(self) -> None:
        if self.handle is not None:
            if not _kernel().TerminateJobObject(self.handle, 1):
                raise RuntimeError("worker termination request failed")

    def close(self) -> None:
        if self.handle is not None:
            _kernel().CloseHandle(self.handle)
            self.handle = None


def arm_child_containment(parent_pid: int, budget_seconds: float) -> None:
    if sys.platform == "linux":
        import resource

        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
            raise RuntimeError("parent-death containment unavailable")
        if os.getppid() != parent_pid:
            raise RuntimeError("supervisor already absent")
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
        cpu = max(1, int(budget_seconds) + 2)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
