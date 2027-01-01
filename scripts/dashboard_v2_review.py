"""Local Dashboard review harness using existing accepted synthetic lifecycle fixtures.

Run with an already provisioned development interpreter. This harness never opens
historical archives or external services. Its stores belong solely to the selected
review directory. A stop marker shuts down only this harness.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import runpy
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
from threading import Event, Thread
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "backtesting"))

from trishul.dashboard.service import (  # noqa: E402
    ALL_SCOPES,
    DashboardService,
    Principal,
    SnapshotSource,
)
from trishul.dashboard.synthetic import SyntheticSource  # noqa: E402
from trishul.dashboard.web import CredentialStore, make_server  # noqa: E402
from trishul.offline.__main__ import OperationalClock  # noqa: E402
from trishul.offline.observer import FixtureObserver  # noqa: E402


def own_working_set() -> int | None:
    """Sample only this review process; never enumerate unrelated processes."""
    if sys.platform != "win32":
        return None
    return int(
        subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(Get-Process -Id {os.getpid()}).WorkingSet64",
            ],
            text=True,
        ).strip()
    )


async def contention_probe(args: argparse.Namespace) -> None:
    """Compare three small matched lifecycle runs, with and without monitoring."""
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    fixture = runpy.run_path(str(ROOT / "tests/unit/test_a24_lifecycle.py"))
    token = os.environ.get("TRISHUL_DASHBOARD_TOKEN", "")
    if len(token) < 16:
        raise ValueError("external local review token required")
    principal = Principal("local-reviewer", ALL_SCOPES, frozenset({"*"}))
    records: list[dict[str, Any]] = []
    for repetition in range(3):
        for loaded in (False, True) if repetition % 2 == 0 else (True, False):
            directory = root / f"r{repetition}-{'loaded' if loaded else 'idle'}"
            directory.mkdir()
            with ThreadPoolExecutor(max_workers=1) as owner:
                loop = asyncio.get_running_loop()
                kit = await loop.run_in_executor(owner, fixture["setup"], directory)
                db, clock, ready, _, _, _, _, engine, candidate, intent, _ = kit
                observer = FixtureObserver(
                    db,
                    {"primary": ready.request.session.account},
                    clock,
                    notifications=None,
                    operational_clock=OperationalClock(),
                )
                await observer.start()
                await observer.refresh()
                server = make_server(
                    DashboardService(observer),
                    CredentialStore({principal.name: (token, principal)}),
                    port=0,
                )
                server_thread = Thread(target=server.serve_forever, daemon=True)
                server_thread.start()
                finish = Event()
                requests: list[dict[str, Any]] = []
                refreshes: list[float] = []
                errors: list[str] = []
                authorization = (
                    "Basic " + base64.b64encode(f"local-reviewer:{token}".encode()).decode()
                )

                def request_load(
                    finish: Event = finish,
                    server: HTTPServer = server,
                    authorization: str = authorization,
                    requests: list[dict[str, Any]] = requests,
                    errors: list[str] = errors,
                ) -> None:
                    index = 0
                    while not finish.is_set() and index < 1000:
                        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                        endpoint = "/" if index % 2 == 0 else "/api/v1/snapshot"
                        started = time.perf_counter()
                        try:
                            connection.request(
                                "GET", endpoint, headers={"Authorization": authorization}
                            )
                            response = connection.getresponse()
                            payload = response.read()
                            requests.append(
                                {
                                    "endpoint": endpoint,
                                    "started_monotonic_s": started,
                                    "ms": (time.perf_counter() - started) * 1000,
                                    "status": response.status,
                                    "bytes": len(payload),
                                }
                            )
                        except OSError as error:
                            errors.append(type(error).__name__)
                        finally:
                            connection.close()
                        index += 1

                async def refresh_load(
                    finish: Event = finish,
                    observer: FixtureObserver = observer,
                    refreshes: list[float] = refreshes,
                ) -> None:
                    while not finish.is_set():
                        started = time.perf_counter()
                        await observer.refresh()
                        refreshes.append((time.perf_counter() - started) * 1000)
                        await asyncio.sleep(0.005)

                loader = Thread(target=request_load, daemon=True)
                task = None
                rss_before = own_working_set()
                cpu = time.process_time()
                wall = time.perf_counter()
                if loaded:
                    loader.start()
                    task = asyncio.create_task(refresh_load())
                operations = []

                def apply(
                    index: int,
                    engine: Any = engine,
                    candidate: Any = candidate,
                    clock: Any = clock,
                    intent: str = intent,
                    ready: Any = ready,
                ) -> str:
                    if index == 0:
                        return str(engine.route((candidate,), at=clock.at)[0].status)
                    return str(
                        engine.advance(
                            "primary",
                            intent,
                            "filled" if index == 10 else "partial_fill",
                            cumulative=Decimal(index) / 10,
                            fill_price=ready.request.sizing.entry,
                        ).status
                    )

                try:
                    for index in range(11):
                        started = time.perf_counter()
                        outcome = await loop.run_in_executor(owner, apply, index)
                        operations.append(
                            {
                                "operation": "entry" if index == 0 else "fill",
                                "started_monotonic_s": started,
                                "ms": (time.perf_counter() - started) * 1000,
                                "outcome": outcome,
                            }
                        )
                        if outcome != "committed":
                            raise RuntimeError(f"synthetic contention operation {index}: {outcome}")
                    elapsed = time.perf_counter() - wall
                    cpu_seconds = time.process_time() - cpu
                    finish.set()
                    rss_after = own_working_set()
                    position = await loop.run_in_executor(
                        owner, engine.runtime.position, "primary", candidate.strategy
                    )
                    if position != Decimal(1):
                        raise RuntimeError("synthetic contention final position mismatch")
                finally:
                    finish.set()
                    if loaded:
                        await asyncio.to_thread(loader.join, 4)
                    if task:
                        await task
                    await asyncio.to_thread(server.shutdown)
                    server.server_close()
                    server_thread.join(timeout=2)
                    await observer.stop()
                records.append(
                    {
                        "repetition": repetition,
                        "loaded": loaded,
                        "elapsed_seconds": elapsed,
                        "cpu_seconds": cpu_seconds,
                        "mean_one_core_cpu_percent": cpu_seconds / elapsed * 100,
                        "working_set_before_bytes": rss_before,
                        "working_set_after_bytes": rss_after,
                        "operations": operations,
                        "requests": requests,
                        "refresh_ms": refreshes,
                        "errors": errors,
                        "final_position": str(position),
                    }
                )
    result = {
        "workload": "Three matched one-account synthetic lifecycles in alternating idle/loaded order; each commits one entry and ten cumulative fills, ending at quantity 1. Loaded trials run one serial HTTP reader capped at 1000 requests plus 5 ms observer-refresh loop against the same synthetic ledger. Owner-thread writes remain serial. Fresh fixture directory per trial.",
        "limitations": "Small non-isolated host probe; includes fixture/validation/SQLite and scheduling costs. CPU is whole review process including HTTP/observer. Working set sampled before/after; not continuous peak. Not a P7.7 benchmark, SLO qualification, durability proof or production isolation proof.",
        "records": records,
    }
    (root / "contention.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "trials": len(records),
                "committed_operations": sum(len(r["operations"]) for r in records),
                "http_requests": sum(len(r["requests"]) for r in records),
                "errors": sum(len(r["errors"]) for r in records),
            },
            indent=2,
        )
    )


async def run(args: argparse.Namespace) -> None:
    directory = args.root.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stop = directory / "stop"
    if stop.exists():
        raise ValueError("choose a fresh review directory or remove its stop marker")
    token = os.environ.get("TRISHUL_DASHBOARD_TOKEN", "")
    if len(token) < 16:
        raise ValueError("set an external TRISHUL_DASHBOARD_TOKEN of at least 16 characters")
    observer = None
    source: SnapshotSource
    if args.mode == "runtime":
        fixture = runpy.run_path(str(ROOT / "tests/unit/test_a24_lifecycle.py"))
        db, clock, ready, _, _, _, _, engine, candidate, intent, _ = fixture["setup"](directory)
        result = engine.route((candidate,), at=clock.at)[0]
        if result.status != "committed":
            raise RuntimeError("accepted synthetic entry did not commit")
        result = engine.advance(
            "primary",
            intent,
            "filled",
            cumulative=Decimal(1),
            fill_price=ready.request.sizing.entry,
        )
        if result.status != "committed":
            raise RuntimeError("accepted synthetic fill did not reconcile")
        observer = FixtureObserver(
            db,
            {"primary": ready.request.session.account},
            clock,
            notifications=directory / "notifications.sqlite",
            operational_clock=OperationalClock(),
        )
        await observer.start()
        await observer.refresh()
        await observer.finish_notifications()
        await observer.refresh()
        source = observer
    else:
        source = SyntheticSource()
    principal = Principal("local-reviewer", ALL_SCOPES, frozenset({"*"}))
    server = make_server(
        DashboardService(source),
        CredentialStore({principal.name: (token, principal)}),
        port=args.port,
    )
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    thread.start()
    (directory / "service.json").write_text(
        json.dumps({"pid": os.getpid(), "port": server.server_port, "mode": args.mode}),
        encoding="utf-8",
    )
    print(f"Dashboard {args.mode} review: http://127.0.0.1:{server.server_port}/", flush=True)
    try:
        while not stop.exists():
            if observer:
                await observer.refresh()
            snapshot = source.read_snapshot(datetime.now(UTC))
            (directory / "snapshot.json").write_text(
                snapshot.model_dump_json(indent=2), encoding="utf-8"
            )
            await asyncio.sleep(2)
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()
        thread.join(timeout=2)
        if observer:
            await observer.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("fixture", "runtime"), required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--contention-probe", action="store_true")
    args = parser.parse_args()
    asyncio.run(contention_probe(args) if args.contention_probe else run(args))


if __name__ == "__main__":
    main()
