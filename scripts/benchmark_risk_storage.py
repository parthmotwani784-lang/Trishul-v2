"""Repeat bounded, comparable offline admission and checkpoint workloads."""

import argparse
import cProfile
import ctypes
import json
import platform
import pstats
import runpy
import shutil
import sqlite3
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter_ns, process_time_ns, sleep
from typing import Any, cast

from trishul.contracts.policy_integration import ExposureMember
from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority.eligibility import allocation_intent_id

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (1, 5, 8, 10, 25, 32, 50, 100)
LOCAL = threading.local()
CONNECT = sqlite3.connect


class TimedConnection(sqlite3.Connection):
    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        before = perf_counter_ns()
        try:
            return super().execute(sql, parameters)
        finally:
            metrics = getattr(LOCAL, "metrics", None)
            if metrics is not None:
                now = perf_counter_ns()
                if sql == "BEGIN IMMEDIATE":
                    metrics["lock_ns"] += now - before
                    LOCAL.lock_at = now if self.in_transaction else None
                elif sql == "COMMIT":
                    metrics["commit_ns"] += now - before
                    acquired = getattr(LOCAL, "lock_at", None)
                    if acquired is not None:
                        metrics["write_hold_ns"] += now - acquired
                    LOCAL.lock_at = None


def connector(*args: Any, **kwargs: Any) -> sqlite3.Connection:
    before = perf_counter_ns()
    connection = CONNECT(*args, **kwargs, factory=TimedConnection)
    metrics = getattr(LOCAL, "metrics", None)
    if metrics is not None:
        metrics["connect_ns"] += perf_counter_ns() - before
    return connection


class ProcessMemory(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
        (key, ctypes.c_size_t)
        for key in (
            "peak_rss",
            "rss",
            "peak_paged",
            "paged",
            "peak_nonpaged",
            "nonpaged",
            "pagefile",
            "peak_pagefile",
        )
    ]


def rss() -> int | None:
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        measure = ctypes.WinDLL("psapi").GetProcessMemoryInfo
        measure.argtypes = (ctypes.c_void_p, ctypes.POINTER(ProcessMemory), ctypes.c_ulong)
        counters = ProcessMemory()
        counters.cb = ctypes.sizeof(counters)
        if measure(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return int(counters.rss)
    return None


def case(
    env: dict[str, Any],
    ledger: Any,
    clock: Any,
    path: Path,
    ready: list[Any],
    kits: tuple[Any, ...],
    positions: int,
    traffic: str,
    profile: bool,
) -> dict[str, object]:
    selections = tuple(sorted({0, len(ready) // 2, len(ready) - 1}))
    held: dict[int, list[ExposureMember]] = {i: [] for i in selections}
    inventory = [env["inventory"](offered, positions) for offered in ready]
    reports = [
        env["observations"](ledger, offered, members=inventory[i], seq=1)
        for i, offered in enumerate(ready)
    ]
    samples = []
    checkpoint_reads = []
    checkpoint_updates = []
    previews = []
    profiles: list[tuple[str, str, int, float, float]] = []
    peaks = [path.stat().st_size, 0, rss() or 0]
    for wave in range(3):
        batch = []
        for i in selections:
            item = ready[i]
            t = perf_counter_ns()
            cp = ledger.checkpoint(kits[i].scope)
            checkpoint_reads.append(perf_counter_ns() - t)
            mark = env["equity"](
                kits[i].scope,
                item.request.session,
                cp.latest.observation.sequence + 1,
                clock.at,
                prior=cp.latest,
            )
            t = perf_counter_ns()
            assert ledger.append_equity(mark).status == "committed"
            checkpoint_updates.append(perf_counter_ns() - t)
            item.checkpoint = ledger.checkpoint(kits[i].scope)
            signal = item.request.signal.model_copy(update={"signal_id": f"repeat-{wave}-{i}"})
            request = item.request.model_copy(
                update={
                    "signal": signal,
                    "intent_id": allocation_intent_id(signal, item.request.session.account),
                }
            )
            admission = env["admission"](item, reports[i]).model_copy(update={"request": request})
            batch.append((i, admission))
        if wave == 0:
            for _, candidate in batch:
                t = perf_counter_ns()
                result = ledger.compatibility(candidate)
                previews.append((perf_counter_ns() - t, result.outcome))
        submitted: dict[int, int] = {}

        def submit(
            pair: tuple[int, Any],
            wave: int = wave,
            submitted: dict[int, int] = submitted,
        ) -> tuple[int, Any, dict[str, object]]:
            i, candidate = pair
            start = perf_counter_ns()
            stats: Counter[str] = Counter()
            LOCAL.metrics, LOCAL.lock_at = stats, None
            tracer = cProfile.Profile() if profile and wave == 0 and i == selections[0] else None
            if tracer is not None:
                tracer.enable()
            try:
                result = ledger.reserve_policy(candidate)
            finally:
                if tracer is not None:
                    tracer.disable()
                LOCAL.metrics, LOCAL.lock_at = None, None
            if tracer is not None:
                data = pstats.Stats(tracer)
                profiles.extend(
                    (Path(file).name, function, values[1], values[2], values[3])
                    for (file, _, function), values in sorted(
                        cast(
                            dict[tuple[str, int, str], tuple[int, int, float, float, object]],
                            vars(data)["stats"],
                        ).items(),
                        key=lambda stat: stat[1][3],
                        reverse=True,
                    )[:160]
                )
            observed: dict[str, object] = dict(stats)
            observed.update(
                status=result.status,
                reason=result.reason,
                elapsed_ns=perf_counter_ns() - start,
                queue_ns=start - submitted[i],
            )
            return i, result, observed

        stop = threading.Event()

        def sample(stop: threading.Event = stop) -> None:
            while not stop.wait(0.005):
                for k, target in enumerate((path, path.with_name(path.name + "-journal"))):
                    try:
                        peaks[k] = max(peaks[k], target.stat().st_size)
                    except FileNotFoundError:
                        continue
                peaks[2] = max(peaks[2], rss() or 0)

        monitor = threading.Thread(target=sample)
        monitor.start()
        started, cpu = perf_counter_ns(), process_time_ns()
        try:
            if traffic == "burst":
                with ThreadPoolExecutor(max_workers=len(batch)) as pool:
                    pending = []
                    for pair in batch:
                        submitted[pair[0]] = perf_counter_ns()
                        pending.append(pool.submit(submit, pair))
                    outcomes = [future.result() for future in pending]
            else:
                outcomes = []
                for pair in batch:
                    submitted[pair[0]] = perf_counter_ns()
                    outcomes.append(submit(pair))
                    sleep(0.010)
        finally:
            stop.set()
            monitor.join()
        batch_ns, cpu_ns = perf_counter_ns() - started, process_time_ns() - cpu
        for i, result, observed in outcomes:
            observed.update(wave=wave, batch_ns=batch_ns, batch_cpu_ns=cpu_ns)
            samples.append(observed)
            if result.status == "committed":
                intent = result.intent
                totals = ledger.balances(intent.session.account)
                cash = totals[0].total - sum(m.risk for m in held[i])
                held[i].append(
                    ExposureMember.model_validate(
                        {
                            "schema_version": 1,
                            "obligation": intent.intent_id,
                            "kind": "reservation",
                            "group": "fixture-idea",
                            "instrument_id": intent.instrument_id,
                            "side": "long",
                            "quantity": intent.quantity,
                            "risk": cash,
                        }
                    )
                )
                reports[i] = env["observations"](
                    ledger, ready[i], members=(*inventory[i], *held[i]), seq=wave + 2
                )
            elif result.reason == "exposure_unreconciled":
                env["restore_hold"](ledger, clock, kits[i], ready[i], wave)
    return {
        "admissions": samples,
        "checkpoints_read_ns": checkpoint_reads,
        "checkpoints_update_ns": checkpoint_updates,
        "compatibility": previews,
        "peak_db": peaks[0],
        "peak_journal_sample": peaks[1],
        "peak_rss_sample": peaks[2] or None,
        "cprofile": profiles,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    env = runpy.run_path(str(ROOT / "tests/unit/test_policy_integration.py"))
    env["inventory"] = runpy.run_path(str(ROOT / "scripts/benchmark_policy_integration.py"))[
        "inventory"
    ]

    def restore_hold(ledger: Any, clock: Any, kit: Any, ready: Any, wave: int) -> None:
        previous = ledger.hold(kit.scope)
        if previous is None or previous[1] == "cleared":
            return
        reset = env["HoldReset"].model_validate(
            {
                "schema_version": 1,
                "enrollment_digest": record_digest(ready.enrollment),
                "checkpoint_digest": record_digest(ledger.checkpoint(kit.scope)),
                "previous_hold_digest": previous[0],
                "reason": "benchmark-reconciled",
            }
        )
        consent = env["signed"](
            reset,
            record_digest(kit.scope),
            f"bench-reset-{record_digest(kit.scope)[:20]}-{wave}",
            clock.at,
        )
        assert (
            ledger.review_reset(kit.scope, reset, consent, "owner-proposer").status == "committed"
        )

    env["restore_hold"] = restore_hold
    vars(sqlite3)["connect"] = connector
    print(
        json.dumps(
            {
                "revision": args.revision,
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "system": platform.platform(),
                "processor": platform.processor(),
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="trishul-phase66-") as temp:
        for count in (10,) if args.quick else COUNTS:
            for portfolio in ("independent", "shared"):
                base = Path(temp) / f"{count}-{portfolio}-seed.sqlite"
                kits = tuple(env["prepare"](f"bench-{i}", ceiling="900") for i in range(count))
                ledger, clock = env["open_ledger"](base, kits)
                officials = [
                    env["install"](
                        ledger,
                        clock,
                        kit,
                        portfolio="benchmark-shared" if portfolio == "shared" else None,
                    )
                    for kit in kits
                ]
                loads = (
                    (20,)
                    if args.quick
                    else (0, 20, 100)
                    if count in (1, 10)
                    else (0, 20)
                    if count == 100
                    else (0,)
                )
                for positions in loads:
                    for traffic in ("normal", "burst"):
                        for rep in range(1 if args.quick else 3):
                            path = (
                                Path(temp)
                                / f"{count}-{portfolio}-{positions}-{traffic}-{rep}.sqlite"
                            )
                            shutil.copyfile(base, path)
                            current, _ = env["open_ledger"](path, kits, clock)
                            from copy import copy

                            ready = [copy(item) for item in officials]
                            measured = case(
                                env,
                                current,
                                clock,
                                path,
                                ready,
                                kits,
                                positions,
                                traffic,
                                args.profile
                                and count == 10
                                and positions == 20
                                and portfolio == "shared"
                                and traffic == "normal"
                                and rep == 0,
                            )
                            reopened, _ = env["open_ledger"](path, kits, clock)
                            assert all(
                                reopened.checkpoint(kit.scope) == current.checkpoint(kit.scope)
                                for kit in kits
                            )
                            out = {
                                "accounts": count,
                                "portfolio": portfolio,
                                "positions": positions,
                                "traffic": traffic,
                                "repetition": rep + 1,
                                "reopened": True,
                                **measured,
                            }
                            print(json.dumps(out, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
