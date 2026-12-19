"""Repeat bounded, comparable offline admission and checkpoint workloads."""

import argparse
import cProfile
import ctypes
import gc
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
from contextlib import contextmanager
from datetime import timedelta
from decimal import Context, Decimal, localcontext
from pathlib import Path
from queue import Empty, Full, LifoQueue
from time import perf_counter_ns, process_time_ns, sleep
from typing import Any, cast

from trishul.account_management import BoundedPolicyWriter
from trishul.contracts.policy_integration import ExposureMember
from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority.eligibility import allocation_intent_id

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (1, 5, 8, 10, 25, 32, 50, 100)
LOCAL = threading.local()
CONNECT = sqlite3.connect
POOLED = False
SQL_PROFILES: list[Counter[str]] | None = None


@contextmanager
def matrix_profile() -> Any:
    """Profile the main thread and each benchmark worker for one repetition."""
    global SQL_PROFILES
    profiles: list[tuple[str, dict[tuple[str, str], list[int]]]] = []
    SQL_PROFILES = []
    profile_sql = SQL_PROFILES
    before = threading.getprofile()
    result: dict[str, Any] = {}

    def make_hook() -> Any:
        stats: dict[tuple[str, str], list[int]] = {}
        profiles.append((threading.current_thread().name, stats))
        stack: list[tuple[Any, str, tuple[str, str], int, int]] = []
        overhead = 0

        def hook(frame: Any, event: str, arg: Any) -> None:
            nonlocal overhead
            entered = perf_counter_ns()
            clock = entered - overhead
            if event in {"call", "c_call"}:
                key = (
                    (frame.f_code.co_filename, frame.f_code.co_name)
                    if event == "call"
                    else ("native", arg.__qualname__)
                )
                stack.append((frame, event, key, clock, 0))
            elif stack:
                owner, kind, key, start, children = stack[-1]
                expected = "return" if kind == "call" else "c_return"
                if owner is frame and (
                    event == expected or event == "c_exception" and kind == "c_call"
                ):
                    stack.pop()
                    elapsed = clock - start
                    counters = stats.setdefault(key, [0, 0, 0])
                    counters[0] += 1
                    counters[1] += elapsed - children
                    counters[2] += elapsed
                    if stack:
                        parent, kind, key, start, children = stack[-1]
                        stack[-1] = parent, kind, key, start, children + elapsed
            overhead += perf_counter_ns() - entered

        return hook

    def start_profile(frame: Any, event: str, arg: Any) -> None:
        hook = make_hook()
        sys.setprofile(hook)
        hook(frame, event, arg)

    threading.setprofile(start_profile)
    main_profile = sys.getprofile()
    sys.setprofile(make_hook())
    try:
        yield result
    finally:
        sys.setprofile(main_profile)
        threading.setprofile(before)
        SQL_PROFILES = None
        sql: Counter[str] = Counter()
        for counters in profile_sql:
            sql.update(counters)
        result["sql"] = dict(sql)
        result["threads"] = []
        for name, profile in profiles:
            rows = [
                (Path(file).name, function, calls, exclusive, inclusive)
                for (file, function), (calls, exclusive, inclusive) in profile.items()
            ]
            result["threads"].append({"thread": name, "functions": rows})


def profile_statement(
    profiles: list[Counter[str]], sql: str, before: int, *, many: bool = False
) -> None:
    now = perf_counter_ns()
    entry = getattr(LOCAL, "sql_profile", None)
    if entry is None or entry[0] is not profiles:
        counts: Counter[str] = Counter()
        LOCAL.sql_profile = profiles, counts
        profiles.append(counts)
    else:
        counts = entry[1]
    verb = sql.split(None, 1)[0].lower()
    if sql == "BEGIN IMMEDIATE":
        verb = "acquire"
    if many:
        verb += "_many"
    region = "outside" if getattr(LOCAL, "metrics", None) is None else "sampled"
    counts[f"{region}_{verb}_calls"] += 1
    counts[f"{region}_{verb}_ns"] += now - before


class TimedConnection(sqlite3.Connection):
    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        before = perf_counter_ns()
        try:
            return super().execute(sql, parameters)
        finally:
            if SQL_PROFILES is not None:
                profile_statement(SQL_PROFILES, sql, before)
            metrics = getattr(LOCAL, "metrics", None)
            if metrics is not None:
                now = perf_counter_ns()
                if getattr(LOCAL, "count_sql", False):
                    metrics[f"sql_{sql.split(None, 1)[0].lower()}"] += 1
                if sql == "BEGIN IMMEDIATE":
                    metrics["lock_ns"] += now - before
                    LOCAL.lock_at = now if self.in_transaction else None
                    LOCAL.changes_at = self.total_changes
                elif sql == "COMMIT":
                    metrics["commit_ns"] += now - before
                    acquired = getattr(LOCAL, "lock_at", None)
                    if acquired is not None:
                        metrics["write_hold_ns"] += now - acquired
                        metrics["write_transactions"] += 1
                        metrics["write_changes"] += self.total_changes - LOCAL.changes_at
                    LOCAL.lock_at = None
                elif sql == "ROLLBACK":
                    acquired = getattr(LOCAL, "lock_at", None)
                    if acquired is not None:
                        metrics["rollback_hold_ns"] += now - acquired
                    LOCAL.lock_at = None

    def executemany(self, sql: str, parameters: Any, /) -> sqlite3.Cursor:
        profiles = SQL_PROFILES
        if profiles is None:
            return super().executemany(sql, parameters)
        before = perf_counter_ns()
        try:
            return super().executemany(sql, parameters)
        finally:
            profile_statement(profiles, sql, before, many=True)


def connector(*args: Any, **kwargs: Any) -> sqlite3.Connection:
    before = perf_counter_ns()
    if POOLED:
        kwargs["check_same_thread"] = False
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


class BenchmarkConnections:
    """Benchmark-only leases with the same SQLite PRAGMAs and fail-closed cleanup."""

    def __init__(self, connect: Any, capacity: int) -> None:
        self.connect = connect
        self.available: LifoQueue[tuple[Any, sqlite3.Connection]] = LifoQueue(capacity)

    @contextmanager
    def checkout(self, *, create: bool = False) -> Any:
        if create:
            with self.connect(create=True) as db:
                yield db
            return
        try:
            owner, db = self.available.get_nowait()
        except Empty:
            owner = self.connect()
            db = owner.__enter__()
        try:
            yield db
            if db.in_transaction:
                db.execute("ROLLBACK")
        except BaseException:
            owner.__exit__(*sys.exc_info())
            raise
        else:
            try:
                self.available.put_nowait((owner, db))
            except Full:
                owner.__exit__(None, None, None)

    def close(self) -> None:
        while not self.available.empty():
            owner, _ = self.available.get_nowait()
            owner.__exit__(None, None, None)


def check_liabilities(ledger: Any) -> None:
    with ledger._connect() as db, localcontext(Context(prec=512)):
        missing = db.execute(
            """SELECT count(*) FROM reservations r
               LEFT JOIN intents i ON (i.account,i.id)=(r.account,r.intent)
               LEFT JOIN outbox o ON (o.account,o.intent)=(r.account,r.intent)
               LEFT JOIN policy_admission_proofs p ON (p.account,p.intent)=(r.account,r.intent)
               WHERE i.id IS NULL OR o.id IS NULL OR p.intent IS NULL"""
        ).fetchone()[0]
        assert not missing
        accounts: dict[str, tuple[Decimal, Decimal]] = {}
        for account, a, b in db.execute("SELECT account,reserved,committed FROM reservations"):
            reserved, committed = accounts.get(account, (Decimal(0), Decimal(0)))
            accounts[account] = reserved + Decimal(a), committed + Decimal(b)
        portfolios: dict[str, tuple[Decimal, Decimal]] = {}
        for account, portfolio, a, b in db.execute(
            "SELECT id,portfolio_id,reserved,committed FROM accounts"
        ):
            amounts = Decimal(a), Decimal(b)
            assert accounts.get(account, (Decimal(0), Decimal(0))) == amounts
            reserved, committed = portfolios.get(portfolio, (Decimal(0), Decimal(0)))
            portfolios[portfolio] = reserved + amounts[0], committed + amounts[1]
        for portfolio, a, b in db.execute("SELECT id,reserved,committed FROM portfolios"):
            assert portfolios[portfolio] == (Decimal(a), Decimal(b))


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
    *,
    waves: int = 3,
    closure: bool = False,
    writer: str = "direct",
    updates: bool = False,
) -> dict[str, Any]:
    selections = (
        tuple(range(len(ready))) if closure else tuple(sorted({0, len(ready) // 2, len(ready) - 1}))
    )
    queue = (
        BoundedPolicyWriter(ledger, capacity=max(1, len(selections))) if writer == "queue" else None
    )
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
    maintenance = []
    profiles: list[tuple[str, str, int, float, float]] = []
    peaks = [path.stat().st_size, 0, rss() or 0]
    for wave in range(waves):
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
        eligible = {}
        if wave == 0 or closure:
            for i, candidate in batch:
                t = perf_counter_ns()
                result = ledger.compatibility(candidate)
                previews.append((perf_counter_ns() - t, result.outcome))
                eligible[i] = result.outcome in {"accept", "resize"}
        submitted: dict[int, int] = {}
        barrier = (
            threading.Barrier(len(batch), timeout=20)
            if closure and traffic == "burst" and writer != "batch"
            else None
        )

        def submit(
            pair: tuple[int, Any],
            wave: int = wave,
            submitted: dict[int, int] = submitted,
            barrier: threading.Barrier | None = barrier,
        ) -> tuple[int, Any, dict[str, Any]]:
            i, candidate = pair
            if barrier is not None:
                barrier.wait()
            start = perf_counter_ns()
            stats: Counter[str] = Counter()
            LOCAL.metrics, LOCAL.lock_at = stats, None
            tracer = cProfile.Profile() if profile and wave == 0 and i == selections[0] else None
            if tracer is not None:
                tracer.enable()
            try:
                timed = queue.timed_reserve(candidate, timeout_seconds=5) if queue else None
                result = timed.result if timed is not None else ledger.reserve_policy(candidate)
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
            observed: dict[str, Any] = dict(stats)
            observed.update(
                status=result.status,
                reason=result.reason,
                elapsed_ns=perf_counter_ns() - start,
                queue_ns=start - submitted[i],
                policy_queue_ns=timed.queue_ns if timed is not None else 0,
                terminal_ns=perf_counter_ns(),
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

        start_maintenance = threading.Event()

        def publish_during_admission(
            wave: int = wave, start_maintenance: threading.Event = start_maintenance
        ) -> None:
            if not start_maintenance.wait(10):
                return
            index = len(ready) - 1
            mark_start = perf_counter_ns()
            item = ready[index]
            mark = env["equity"](
                kits[index].scope,
                item.request.session,
                item.checkpoint.latest.observation.sequence + 1,
                clock.at,
                prior=item.checkpoint.latest,
            )
            checkpoint_status = ledger.append_equity(mark)
            a, b = reports[index]
            sequence = max(a.sequence, b.sequence) + 1
            refreshed = tuple(feed.model_copy(update={"sequence": sequence}) for feed in (a, b))
            receipts = [ledger.observe_exposure(feed) for feed in refreshed]
            if all(receipt.status in {"committed", "replayed"} for receipt in receipts):
                reports[index] = refreshed
            maintenance.append(
                {
                    "wave": wave,
                    "account_index": index,
                    "start_ns": mark_start,
                    "end_ns": perf_counter_ns(),
                    "checkpoint": checkpoint_status.status,
                    "feeds": [r.status for r in receipts],
                }
            )

        publisher = threading.Thread(target=publish_during_admission) if updates else None
        if publisher is not None:
            publisher.start()
        monitor = threading.Thread(target=sample)
        monitor.start()
        started, cpu = perf_counter_ns(), process_time_ns()
        start_maintenance.set()
        try:
            if writer == "batch":
                offered = perf_counter_ns()
                submitted.update((i, offered) for i, _ in batch)
                results = ledger.reserve_policy_batch(tuple(candidate for _, candidate in batch))
                end = perf_counter_ns()
                outcomes = [
                    (
                        i,
                        result,
                        {
                            "status": result.status,
                            "reason": result.reason,
                            "elapsed_ns": end - offered,
                            "terminal_ns": end,
                        },
                    )
                    for (i, _), result in zip(batch, results, strict=True)
                ]
            elif traffic == "burst":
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
        if publisher is not None:
            publisher.join(timeout=10)
            assert not publisher.is_alive()
        if closure:
            check_liabilities(ledger)
        lookup = {i: admission for i, admission in batch}
        for i, result, observed in outcomes:
            if closure and result.status == "unknown":
                reconciled = ledger.reconcile(lookup[i].request)
                assert reconciled.intent is None
                observed["uncertain_lookup"] = reconciled.status
            observed.update(
                wave=wave,
                batch_ns=batch_ns,
                batch_cpu_ns=cpu_ns,
                eligible_before_offer=eligible.get(i),
                signal_ns=observed.pop("terminal_ns") - min(submitted.values()),
            )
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
                    ledger,
                    ready[i],
                    members=(*inventory[i], *held[i]),
                    seq=1 + max(x.sequence for x in reports[i]),
                )
            elif result.reason == "exposure_unreconciled":
                env["restore_hold"](ledger, clock, kits[i], ready[i], wave)
    if queue is not None:
        assert queue.close(timeout_seconds=5)
    return {
        "admissions": samples,
        "liabilities_checked": closure,
        "maintenance": maintenance,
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
    parser.add_argument("--closure", action="store_true")
    parser.add_argument("--accounts", type=int, nargs="+", choices=COUNTS)
    parser.add_argument("--positions", type=int, nargs="+", choices=(0, 20, 100))
    parser.add_argument("--portfolio", nargs="+", choices=("shared", "independent"))
    parser.add_argument("--traffic", nargs="+", choices=("normal", "burst"))
    parser.add_argument("--mode", choices=("manual", "automatic", "hybrid"), default="manual")
    parser.add_argument("--news", action="store_true")
    parser.add_argument("--updates", action="store_true")
    parser.add_argument("--writer", choices=("direct", "queue", "batch", "pool"), default="direct")
    parser.add_argument("--waves", type=int, choices=range(1, 41), default=3)
    parser.add_argument("--repetitions", type=int, choices=range(1, 41))
    args = parser.parse_args()
    global POOLED
    POOLED = args.writer == "pool"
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
                "writer": args.writer,
                "closure": args.closure,
                "mode": args.mode,
                "news": args.news,
                "updates": args.updates,
                "waves": args.waves,
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="trishul-phase66-") as temp:
        for count in args.accounts or ((10,) if args.quick else COUNTS):
            for portfolio in args.portfolio or ("independent", "shared"):
                base = Path(temp) / f"{count}-{portfolio}-seed.sqlite"
                kits = tuple(
                    env["prepare"](
                        f"bench-{i}",
                        ceiling="900",
                        mode=args.mode,
                        extra=(env["news_rule"](),) if args.news else (),
                    )
                    for i in range(count)
                )
                ledger, clock = env["open_ledger"](base, kits)
                officials = [
                    env["install"](
                        ledger,
                        clock,
                        kit,
                        portfolio="benchmark-shared" if portfolio == "shared" else None,
                        hybrid_limit="900",
                        news=(
                            env["news_calendar"](
                                kit.scope, clock.at, cutoff=clock.at + timedelta(minutes=5)
                            ),
                        )
                        if args.news
                        else (),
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
                for positions in args.positions or loads:
                    for traffic in args.traffic or ("normal", "burst"):
                        for rep in range(args.repetitions or (1 if args.quick else 3)):
                            path = (
                                Path(temp)
                                / f"{count}-{portfolio}-{positions}-{traffic}-{rep}.sqlite"
                            )
                            shutil.copyfile(base, path)
                            current, _ = env["open_ledger"](path, kits, clock)
                            from copy import copy

                            ready = [copy(item) for item in officials]
                            connections = (
                                BenchmarkConnections(current._connect, 8)
                                if args.writer == "pool"
                                else None
                            )
                            if connections is not None:
                                current._connect = connections.checkout
                            try:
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
                                    waves=args.waves,
                                    closure=args.closure,
                                    writer=args.writer,
                                    updates=args.updates,
                                )
                            finally:
                                if connections is not None:
                                    connections.close()
                                    current._connect = connections.connect
                                    gc.collect()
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
