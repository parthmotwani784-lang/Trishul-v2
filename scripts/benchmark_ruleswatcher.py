"""Measure the offline watcher cold path on deterministic 43/78-source fixture loads."""

import json
import math
import platform
import sqlite3
import tempfile
import time
import tracemalloc
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trishul.contracts.rule_evidence import ActorScope, Interval, record_digest
from trishul.contracts.ruleswatcher import (
    CaptureRecord,
    CaptureResult,
    Destination,
    Scope,
    Source,
    WatchReview,
)
from trishul.ruleswatcher.store import WatchStore, review_payload
from trishul.ruleswatcher.transport import ControlledTransport, Request, Response
from trishul.ruleswatcher.worker import OfflineWatcher

START = datetime(2026, 12, 13, tzinfo=UTC)
SCOPE = "e" * 64
PAYLOAD = b"<p>RULE daily_drawdown.amount = 55.00</p><p>RULE automation.allowed = false</p>"


class FixtureClock:
    def __init__(self) -> None:
        self._at = START
        self._ns = 0

    def now_utc(self) -> datetime:
        return self._at

    def monotonic_ns(self) -> int:
        return self._ns

    def step(self, seconds: float) -> None:
        self._at += timedelta(seconds=seconds)
        self._ns += round(seconds * 1_000_000_000)


class FixtureResolver:
    def lookup(self, hostname: str, deadline_ns: int) -> tuple[str, ...]:
        return ("93.184.216.34",)


class FixtureHTTP:
    def __init__(self, clock: FixtureClock) -> None:
        self._clock = clock

    def request(self, request: Request) -> Response:
        return Response(
            200,
            (("content-type", "text/html"),),
            (PAYLOAD,),
            request.pinned_ip,
            request.target.host,
            True,
            self._clock.monotonic_ns(),
        )


def register(store: WatchStore, count: int) -> None:
    scope = Scope(
        schema_version=1,
        issuer="Offline Fixture",
        policy_scope=SCOPE,
        locale="en",
        rights_id="bench",
    )
    interval = Interval(schema_version=1, start=START - timedelta(days=60), end=None)
    for i in range(count):
        host = f"s{i}.fixture.test"
        source = Source(
            schema_version=1,
            source_id=f"fixture-{i}",
            revision=1,
            predecessor=None,
            scope=scope,
            url=f"https://{host}/",
            format="html",
            destinations=(
                Destination(
                    schema_version=1, host=host, path="/", allow_descendants=False, query_keys=()
                ),
            ),
            role="official_root",
            effective=interval,
            rights="synthetic_bytes",
            priority="active_mandatory" if i < 15 else "daily",
            enabled=True,
            fresh_seconds=86400,
            authored_by="bench-proposer",
        )
        review = WatchReview(
            schema_version=1,
            operation=f"reg-{i}",
            subject=record_digest(source),
            scope=SCOPE,
            proposer=source.authored_by,
            reviewer="bench-reviewer",
            request_digest="0" * 64,
            predecessor=None,
            action="register",
            rollback_target=None,
            issued_at=START,
            expires_at=START + timedelta(hours=1),
        )
        store.register(source, review.model_copy(update={"request_digest": review_payload(review)}))


def measure(path: Path, count: int) -> dict[str, object]:
    clock = FixtureClock()
    actors = (
        ActorScope(
            schema_version=1,
            actor="bench-proposer",
            role="proposer",
            scopes=(SCOPE,),
            synthetic_only=True,
        ),
        ActorScope(
            schema_version=1,
            actor="bench-reviewer",
            role="reviewer",
            scopes=(SCOPE,),
            synthetic_only=True,
        ),
    )
    db = WatchStore(path, clock, actors)
    db.initialize()
    db.enable_watcher()
    register(db, count)
    worker = OfflineWatcher(
        db,
        ControlledTransport(FixtureResolver(), FixtureHTTP(clock), clock),
        clock,
        wait_fixture=clock.step,
    )
    times = []
    outcomes: Counter[CaptureResult] = Counter()
    tracemalloc.start()
    start_cpu = time.process_time()
    start = time.perf_counter()
    queued = db.enqueue()
    for _ in range(queued):
        tick = time.perf_counter()
        result = worker.run_once("bench-worker")
        times.append((time.perf_counter() - tick) * 1000)
        capture = db.get(result, CaptureRecord) if result else None
        if capture is None:
            raise RuntimeError("Missing benchmark capture")
        outcomes[capture.result] += 1
    wall = time.perf_counter() - start
    cpu = time.process_time() - start_cpu
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    ordered = sorted(times)
    usage = db.usage(clock.now_utc())
    if queued != count * 3 or usage != (100, 20, 0, 0):
        raise RuntimeError(f"Unexpected benchmark coverage or budget: {queued}, {usage}")
    return {
        "sources": count,
        "active_fixtures": 15,
        "slots": queued,
        "attempts": usage[0],
        "extractions": usage[1],
        "outcomes": dict(outcomes),
        "wall_ms": round(wall * 1000, 3),
        "cpu_ms": round(cpu * 1000, 3),
        "slot_p50_ms": round(ordered[math.ceil(len(ordered) * 0.50) - 1], 3),
        "slot_p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 3),
        "peak_traced_python_bytes": peak,
        "database_bytes": path.stat().st_size,
    }


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="trishul-watcher-bench-") as temp:
        result = [measure(Path(temp) / f"{count}.sqlite", count) for count in (43, 78)]
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "scenarios": result,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
