"""Bounded process execution adapter owned by the existing durable dispatcher.

This module has no queue, persistence or retry authority. Only the dispatcher
may provide a persisted binding and the fenced permission/acceptance callbacks.
"""

from __future__ import annotations

import asyncio
import json
import os
import pickle
import queue
import signal
import site
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..contracts.worker import WorkerBinding, WorkerResult
from .process_ownership import OperationGuard, OwnedContainment

MAX_INPUT = 1024 * 1024
MAX_FRAME = 16 * 1024
MAX_FRAMES = 8


@dataclass
class _Operation:
    binding: WorkerBinding
    preparation: OperationGuard
    job: OwnedContainment
    cancel: asyncio.Event = field(default_factory=asyncio.Event)
    process: subprocess.Popen[bytes] | None = None
    startup: asyncio.Task[subprocess.Popen[bytes]] | None = None
    accepted: dict[str, int | bool] | None = None


def _environment() -> dict[str, str]:
    # No inherited token/credential variables. Fixed interpreter, private pipes.
    env = {
        key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ
    }
    packages = list(
        dict.fromkeys(
            [
                *site.getsitepackages(),
                *(entry for entry in sys.path if Path(entry).name == "site-packages"),
            ]
        )
    )
    env["PYTHONPATH"] = os.pathsep.join([str(Path(__file__).resolve().parents[3]), *packages])
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _spawn() -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [
            getattr(sys, "_base_executable", sys.executable),
            "-X",
            "utf8",
            "-m",
            "trishul.notification_system.services.worker_child",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=_environment(),
        close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _reader(process: subprocess.Popen[bytes], frames: queue.Queue[bytes | None]) -> None:
    assert process.stdout is not None
    try:
        while True:
            line = process.stdout.readline(MAX_FRAME + 1)
            if not line or len(line) > MAX_FRAME or not line.endswith(b"\n"):
                break
            frames.put_nowait(line)
    except Exception:
        pass
    finally:
        try:
            frames.put_nowait(None)
        except queue.Full:
            pass


def _write(process: subprocess.Popen[bytes], content: bytes) -> None:
    assert process.stdin is not None
    try:
        process.stdin.write(content)
        process.stdin.flush()
    except Exception:
        pass


def _evidence(value: object) -> dict[str, int | bool] | None:
    if not isinstance(value, dict) or not set(value).issubset({"status", "message_id", "tls"}):
        return None
    if any(type(item) not in (int, bool) for item in value.values()):
        return None
    return dict(value)


class ProviderWorkerSupervisor:
    def __init__(self, *, max_workers: int = 2, termination_wait: float = 2.0) -> None:
        if not 1 <= max_workers <= 16 or not 0 < termination_wait <= 10:
            raise ValueError("invalid worker resource limits")
        self.max_workers = max_workers
        self.termination_wait = termination_wait
        self._active: dict[str, _Operation] = {}
        self._quarantine: dict[str, _Operation] = {}
        self._closed = False

    @property
    def blocked(self) -> bool:
        return bool(self._quarantine)

    async def execute(
        self,
        binding: WorkerBinding,
        preparation: OperationGuard,
        payload: object,
        *,
        budget_seconds: float,
        permit: Callable[[], Awaitable[bool]],
        accepted: Callable[[dict[str, int | bool]], Awaitable[bool]],
    ) -> WorkerResult:
        started = time.monotonic()
        if self._closed or self.blocked or len(self._active) >= self.max_workers:
            preparation.close()
            return WorkerResult("unavailable", {}, True)
        if not 0 < budget_seconds <= 120:
            preparation.close()
            return WorkerResult("failed", {}, True)
        try:
            job = OwnedContainment()
        except Exception:
            preparation.close()
            return WorkerResult("unavailable", {}, True)
        operation = _Operation(binding, preparation, job)
        self._active[binding.nonce] = operation
        task = asyncio.create_task(
            self._execute(operation, payload, started + budget_seconds, permit, accepted)
        )
        watchdog = asyncio.create_task(
            self._watch_deadline(operation, task, started + budget_seconds)
        )
        cancelled = False
        while True:
            try:
                result = await asyncio.shield(task)
                break
            except asyncio.CancelledError:
                cancelled = True
                operation.cancel.set()
        watchdog.cancel()
        await asyncio.gather(watchdog, return_exceptions=True)
        return WorkerResult(result.outcome, result.evidence, result.quiescent, cancelled)

    async def _watch_deadline(
        self, operation: _Operation, task: asyncio.Task[WorkerResult], deadline: float
    ) -> None:
        # Separate from SQLite permission/acceptance callbacks: a busy store must
        # not postpone the request to terminate an already permitted worker.
        while not task.done() and not operation.cancel.is_set() and time.monotonic() < deadline:
            await asyncio.sleep(0.005)
        if task.done():
            return
        operation.cancel.set()
        process = operation.process
        if process is not None and process.poll() is None:
            try:
                if sys.platform == "win32":
                    operation.job.terminate()
                else:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        process.kill()
            except Exception:
                pass  # Confirmation/continued ownership is handled by _execute.

    async def _execute(
        self,
        operation: _Operation,
        payload: object,
        deadline: float,
        permit: Callable[[], Awaitable[bool]],
        accepted: Callable[[dict[str, int | bool]], Awaitable[bool]],
    ) -> WorkerResult:
        outcome = "unknown"
        evidence: dict[str, int | bool] = {}
        ready = False
        permitted = False
        process: subprocess.Popen[bytes] | None = None
        frames: queue.Queue[bytes | None] = queue.Queue(MAX_FRAMES)
        try:
            # Serialization is trusted input only. It runs off the event loop;
            # a stuck trusted serializer quarantines its finite admission slot.
            serialization = asyncio.create_task(asyncio.to_thread(pickle.dumps, payload, 5))
            while (
                not serialization.done()
                and time.monotonic() < deadline
                and not operation.cancel.is_set()
            ):
                await asyncio.sleep(0.005)
            if not serialization.done():
                # No process can transmit. Keep the preparation reservation until
                # this startup activity is quiescent; do not cancel its thread.
                operation.startup = None
                self._quarantine[operation.binding.nonce] = operation
                return WorkerResult("quarantined", {}, False)
            content = serialization.result()
            if len(content) > MAX_INPUT:
                outcome = "failed"
                return WorkerResult("failed", {}, True)
            operation.startup = asyncio.create_task(asyncio.to_thread(_spawn))
            while (
                not operation.startup.done()
                and time.monotonic() < deadline
                and not operation.cancel.is_set()
            ):
                await asyncio.sleep(0.005)
            if not operation.startup.done():
                self._quarantine[operation.binding.nonce] = operation
                return WorkerResult("quarantined", {}, False)
            operation.process = operation.startup.result()
            process = operation.process
            if sys.platform == "win32":
                native_process: Any = process
                operation.job.assign(int(native_process._handle))
            threading.Thread(target=_reader, args=(process, frames), daemon=True).start()
            initial = {
                "binding": operation.binding.wire(),
                "parent_pid": os.getpid(),
                "budget": max(0.001, deadline - time.monotonic()),
            }
            threading.Thread(
                target=_write, args=(process, json.dumps(initial).encode() + b"\n"), daemon=True
            ).start()
            while time.monotonic() < deadline and not operation.cancel.is_set():
                try:
                    line = frames.get_nowait()
                except queue.Empty:
                    if process.poll() is not None:
                        # Consume already queued final frames before concluding.
                        await asyncio.sleep(0.01)
                        if frames.empty():
                            break
                    await asyncio.sleep(0.005)
                    continue
                if line is None:
                    break
                message = json.loads(line)
                if (
                    not isinstance(message, dict)
                    or message.get("binding") != operation.binding.wire()
                ):
                    break
                event = message.get("event")
                if event == "ready" and not ready:
                    ready = True
                    if not await permit():
                        break
                    if time.monotonic() >= deadline or operation.cancel.is_set():
                        break
                    permitted = True
                    # Worker lifetime guard now covers parent preparation release.
                    operation.preparation.close()
                    packet = len(content).to_bytes(4, "big") + content
                    threading.Thread(target=_write, args=(process, packet), daemon=True).start()
                elif event == "accepted" and permitted:
                    checked = _evidence(message.get("evidence"))
                    if checked is None:
                        break
                    if await accepted(checked):
                        operation.accepted = checked
                elif event == "result" and permitted:
                    checked = _evidence(message.get("evidence", {}))
                    classification = message.get("outcome")
                    if checked is None or classification not in {
                        "success",
                        "failed",
                        "unavailable",
                        "unknown",
                    }:
                        break
                    outcome = classification
                    evidence = checked
                    break
                else:
                    break
        except Exception:
            outcome = "unknown" if permitted else "unavailable"
        finally:
            process = operation.process
            quiescent = process is None and (operation.startup is None or operation.startup.done())
            if process is not None:
                if process.poll() is None:
                    try:
                        if sys.platform == "win32":
                            operation.job.terminate()
                        elif ready:
                            os.killpg(process.pid, signal.SIGKILL)
                        else:
                            process.kill()
                    except Exception:
                        pass
                    until = time.monotonic() + self.termination_wait
                    while process.poll() is None and time.monotonic() < until:
                        await asyncio.sleep(0.005)
                quiescent = process.poll() is not None
                if quiescent:
                    for stream in (process.stdin, process.stdout):
                        if stream is not None:
                            try:
                                stream.close()
                            except Exception:
                                pass  # Process exit is already confirmed.
            if operation.binding.nonce in self._quarantine:
                quiescent = False
            if quiescent:
                operation.job.close()
                operation.preparation.close()
                self._active.pop(operation.binding.nonce, None)
            else:
                self._quarantine[operation.binding.nonce] = operation
        if not quiescent:
            return WorkerResult("quarantined", operation.accepted or {}, False)
        if operation.accepted is not None:
            return WorkerResult("success", operation.accepted, True)
        if not permitted and outcome == "unknown":
            outcome = "unavailable"
        # Literal validation above keeps output taxonomy closed.
        return WorkerResult(outcome, evidence, True)  # type: ignore[arg-type]

    async def shutdown(self) -> bool:
        self._closed = True
        for operation in self._active.values():
            operation.cancel.set()
        until = time.monotonic() + self.termination_wait + 0.5
        while self._active and not self.blocked and time.monotonic() < until:
            await asyncio.sleep(0.01)
        return not self._active
