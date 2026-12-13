"""Measure synthetic Guardian update, admission and protection capacity."""

import argparse
import json
import platform
import runpy
import shutil
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import Barrier, Event, Thread
from time import perf_counter_ns, process_time_ns
from typing import Any

from trishul.contracts.guardian import GuardianProtection
from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
from trishul.risk_authority.guardian_scheduler import GuardianScheduler
from trishul.risk_authority.ledger import LedgerResult

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (1, 5, 8, 10, 25, 32, 50, 100)


class TracedGuardian(GuardianLedger):
    def __init__(self, path: Path, clock: Any, trust: Any, local: Any) -> None:
        super().__init__(path, clock, trust)
        self.local = local
        self.worker_transactions: list[dict[str, object]] = []

    def _write(self, operation: Callable[[sqlite3.Connection], LedgerResult]) -> LedgerResult:
        if getattr(self.local, "metrics", None) is not None:
            return super()._write(operation)
        before = perf_counter_ns()
        metrics: Counter[str] = Counter()
        self.local.metrics, self.local.lock_at = metrics, None
        try:
            return super()._write(operation)
        finally:
            self.local.metrics, self.local.lock_at = None, None
            self.worker_transactions.append(
                {
                    "started_ns": before,
                    "ended_ns": perf_counter_ns(),
                    **metrics,
                }
            )


def run_wave(
    label: str, tasks: Sequence[Callable[[], LedgerResult]], local: Any, database: Path, rss: Any
) -> dict[str, object]:
    gate = Barrier(len(tasks), timeout=20)
    stop = Event()
    peaks = [database.stat().st_size, 0, rss() or 0]

    def sample() -> None:
        journal = database.with_name(database.name + "-journal")
        while not stop.wait(0.005):
            peaks[0] = max(peaks[0], database.stat().st_size)
            try:
                peaks[1] = max(peaks[1], journal.stat().st_size)
            except FileNotFoundError:
                pass
            peaks[2] = max(peaks[2], rss() or 0)

    def timed(task: Callable[[], LedgerResult]) -> dict[str, object]:
        offered = perf_counter_ns()
        gate.wait()
        start = perf_counter_ns()
        metrics: Counter[str] = Counter()
        local.metrics, local.lock_at = metrics, None
        try:
            result = task()
        finally:
            local.metrics, local.lock_at = None, None
        return {
            "scheduled_ns": offered,
            "started_ns": start,
            "ended_ns": perf_counter_ns(),
            "launch_queue_ns": start - offered,
            "status": result.status,
            "reason": result.reason,
            **metrics,
        }

    monitor = Thread(target=sample)
    monitor.start()
    started, cpu = perf_counter_ns(), process_time_ns()
    try:
        with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            outcomes = list(pool.map(timed, tasks))
    finally:
        stop.set()
        monitor.join()
    return {
        "workload": label,
        "outcomes": outcomes,
        "batch_ns": perf_counter_ns() - started,
        "cpu_ns": process_time_ns() - cpu,
        "peak_database": peaks[0],
        "sampled_peak_journal": peaks[1],
        "sampled_peak_rss": peaks[2],
    }


def run_case(
    fixtures: dict[str, Any],
    trace: dict[str, Any],
    inventory: Any,
    folder: Path,
    count: int,
    positions: int,
    shared: bool,
    repetitions: int,
) -> None:
    original = folder / f"seed-{count}-{positions}-{shared}.sqlite"
    fixture = fixtures["FIXTURE"]
    config = tuple(fixture["prepare"](f"guardian-{i}", ceiling="900") for i in range(count))
    seed, clock, ready = fixtures["use"](
        original, *config, portfolios=("shared-guardian",) * count if shared else None
    )
    books = [inventory(row, positions) for row in ready]
    initial = [fixtures["healthy"](seed, item, members=books[i]) for i, item in enumerate(ready)]
    local, rss = trace["LOCAL"], trace["rss"]
    workers = min(8, count)
    for rep in range(repetitions):
        used = folder / f"run-{count}-{positions}-{shared}-{rep}.sqlite"
        shutil.copyfile(original, used)
        ledger = TracedGuardian(used, clock, seed.trust, local)
        scheduler = GuardianScheduler(ledger, workers=workers, capacity=count)
        try:
            updates = [
                fixtures["observation"](item, reports, sequence=2, predecessor=record_digest(obs))
                for item, (_, reports, obs) in zip(ready, initial, strict=True)
            ]
            maintenance = [partial(scheduler.observe, item, timeout=5) for item in updates]
            observed = run_wave("guardian_updates", maintenance, local, used, rss)
            observed["worker_transactions"] = tuple(ledger.worker_transactions)
            ledger.worker_transactions.clear()
            requests = [
                fixture["admission"](item, reports)
                for item, (_, reports, _) in zip(ready, initial, strict=True)
            ]
            # Direct calls preserve the number of simultaneously offered accounts.
            offered: list[Callable[[], LedgerResult]] = [
                partial(ledger.reserve_policy, item) for item in requests
            ]
            protective = False
            if positions:
                member = books[-1][0]
                item = ready[-1]
                policy, reports, _ = initial[-1]
                protect = GuardianProtection.model_validate(
                    {
                        "schema_version": 1,
                        "session": item.request.session,
                        "policy": record_digest(policy),
                        "registry": record_digest(reports[0]),
                        "reconciliation": record_digest(reports[1]),
                        "request_id": "bench-reduce",
                        "obligation": member.obligation,
                        "target_id": member.obligation,
                        "side": member.side,
                        "action": "reduce",
                        "reduce_by": member.quantity,
                        "expires_at": clock.at + fixtures["timedelta"](seconds=10),
                    }
                )
                consent = fixtures["review"](item, protect, "bench-protective-review")
                assert (
                    ledger.queue_protection(protect, consent, fixtures["OWNER"]).status
                    == "committed"
                )
                actor = FakeProtectiveAdapter(
                    (
                        FixtureTarget(
                            protect.session,
                            protect.target_id,
                            "reduce",
                            protect.side,
                            member.quantity,
                        ),
                    )
                )
                offered.append(
                    partial(
                        scheduler.protect, protect.session, protect.request_id, actor, timeout=5
                    )
                )
                protective = True
            admitted = run_wave("admission_and_protection", offered, local, used, rss)
            admitted["worker_transactions"] = tuple(ledger.worker_transactions)
        finally:
            assert scheduler.close(timeout=5)
        restart_started = perf_counter_ns()
        reopened = GuardianLedger(used, clock, seed.trust)
        assert all(
            reopened.guardian_state(item.request.session)
            == ledger.guardian_state(item.request.session)
            for item in ready
        )
        trace["check_liabilities"](reopened)
        with reopened._connect() as connection:
            authority = connection.execute(
                "SELECT count(*) FROM guardian_admission_proofs"
            ).fetchone()[0]
            total = connection.execute("SELECT count(*) FROM reservations").fetchone()[0]
            assert authority == total
        print(
            json.dumps(
                {
                    "accounts": count,
                    "positions": positions,
                    "shared": shared,
                    "repetition": rep + 1,
                    "monitor_workers": workers,
                    "protective_worker": protective,
                    "guardian": observed,
                    "admission": admitted,
                    "durable_reservations": total,
                    "restart_verify_ns": perf_counter_ns() - restart_started,
                }
            ),
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--repetitions", type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    fixtures = runpy.run_path(str(ROOT / "tests/unit/test_guardian.py"))
    trace = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
    inventory = runpy.run_path(str(ROOT / "scripts/benchmark_policy_integration.py"))["inventory"]
    sqlite3.connect = trace["connector"]
    matrix = (
        ((5, 20, True),)
        if args.quick
        else tuple((count, 0, count in {8, 25, 50, 100}) for count in COUNTS)
        + ((1, 100, False), (5, 100, True), (10, 20, True), (25, 20, False))
    )
    print(
        json.dumps(
            {
                "revision": args.revision,
                "python": platform.python_version(),
                "system": platform.platform(),
                "processor": platform.processor(),
                "sqlite": sqlite3.sqlite_version,
                "repetitions": args.repetitions,
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="trishul-guardian-") as temp:
        for count, positions, shared in matrix:
            run_case(
                fixtures, trace, inventory, Path(temp), count, positions, shared, args.repetitions
            )


if __name__ == "__main__":
    main()
