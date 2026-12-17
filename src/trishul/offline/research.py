"""Supervise one bounded local V11 research process with separate storage."""

import asyncio
import json
import sys
from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

from ..dashboard.models import ResearchJobView
from ..ports.clock import Clock


class ResearchWorker:
    def __init__(self, path: Path, clock: Clock, *, target: int) -> None:
        if not 1 <= target <= 64:
            raise ValueError("offline research target must be in [1, 64]")
        self._path = path
        self._clock = clock
        self._target = target
        self._cycle = uuid4().hex
        self._process: asyncio.subprocess.Process | None = None
        self._started = 0.0
        self._unavailable = False

    async def start(self) -> None:
        if self._process is not None:
            raise RuntimeError("local research worker already started")
        self._path.mkdir(parents=True, exist_ok=True)
        self._started = asyncio.get_running_loop().time()
        try:
            self._process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-m",
                "night_backtester.cli",
                "run",
                "--work-dir",
                str(self._path),
                "--cycle-id",
                self._cycle,
                "--target",
                str(self._target),
                cwd=self._path,
                env={
                    key: environ[key]
                    for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR")
                    if key in environ
                },
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            self._unavailable = True

    async def stop(self) -> None:
        process = self._process
        if process is not None and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
                await process.wait()

    async def view(self) -> ResearchJobView:
        if self._process is None:
            status = "failed" if self._unavailable else "queued"
        elif (
            self._process.returncode is None
            and asyncio.get_running_loop().time() - self._started < 300
        ):
            status = "running"
        elif self._process.returncode == 0:
            status = "completed"
        else:
            await self.stop()
            status = "failed"
        completed = 0
        digest = None
        if status == "completed":
            reports = tuple((self._path / "reports").glob(f"report_{self._cycle}_*.json"))
            if len(reports) == 1:
                try:
                    payload = await asyncio.to_thread(self._report_bytes, reports[0])
                    report = json.loads(payload)
                except OSError, ValueError:
                    report = {}
                    payload = b""
                if not isinstance(report, dict):
                    report = {}
                count = report.get("candidates_tested")
                if (
                    report.get("report_id") == reports[0].stem
                    and type(count) is int
                    and 0 <= count <= self._target
                ):
                    completed, digest = count, sha256(payload).hexdigest()
            if digest is None:
                status = "failed"
        return ResearchJobView.model_validate(
            {
                "key": self._cycle,
                "status": status,
                "completed": completed,
                "total": self._target,
                "as_of": self._clock.now_utc(),
                "morning_report_digest": digest,
                "provenance": "synthetic_fixture",
            }
        )

    @staticmethod
    def _report_bytes(path: Path) -> bytes:
        with path.open("rb") as stream:
            payload = stream.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ValueError("research report exceeds Dashboard read bound")
        return payload
