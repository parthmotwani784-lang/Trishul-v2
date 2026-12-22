"""Execute one matched P7.6/P7.7 synthetic benchmark cell in a fresh process."""

import argparse
import ctypes
import hashlib
import importlib.metadata
import json
import multiprocessing
import os
import platform
import runpy
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import threading
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from copy import copy
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from typing import Any
from unittest.mock import patch


class MeasuredCache(dict[Any, Any]):
    def __init__(self, existing: dict[Any, Any]) -> None:
        super().__init__(existing)
        self.lookups: Counter[str] = Counter()

    def get(self, key: Any, default: Any = None) -> Any:
        value = super().get(key, default)
        self.lookups["misses" if value is None else "hits"] += 1
        return value


def process_io() -> dict[str, int]:
    if sys.platform == "win32":

        class Counters(ctypes.Structure):
            _fields_ = [
                ("read_ops", ctypes.c_ulonglong),
                ("write_ops", ctypes.c_ulonglong),
                ("other_ops", ctypes.c_ulonglong),
                ("read_bytes", ctypes.c_ulonglong),
                ("write_bytes", ctypes.c_ulonglong),
                ("other_bytes", ctypes.c_ulonglong),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetProcessIoCounters.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters)]
        counters = Counters()
        if not kernel.GetProcessIoCounters(kernel.GetCurrentProcess(), ctypes.byref(counters)):
            raise OSError(ctypes.get_last_error(), "Process I/O query failed")
        return {
            name: int(getattr(counters, name))
            for name in (
                "read_ops",
                "write_ops",
                "other_ops",
                "read_bytes",
                "write_bytes",
                "other_bytes",
            )
        }
    data = Path("/proc/self/io").read_text(encoding="ascii")
    return {line.split(":")[0]: int(line.split(":")[1]) for line in data.splitlines()}


def process_memory() -> tuple[int, int, int]:
    """Return current RSS, paging faults and process pagefile/swap bytes."""
    if sys.platform == "win32":

        class Counters(ctypes.Structure):
            _fields_ = [
                ("size", ctypes.c_ulong),
                ("faults", ctypes.c_ulong),
                ("peak_rss", ctypes.c_size_t),
                ("rss", ctypes.c_size_t),
                ("peak_paged", ctypes.c_size_t),
                ("paged", ctypes.c_size_t),
                ("peak_nonpaged", ctypes.c_size_t),
                ("nonpaged", ctypes.c_size_t),
                ("pagefile", ctypes.c_size_t),
                ("peak_pagefile", ctypes.c_size_t),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        measure = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        measure.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
        counters = Counters()
        counters.size = ctypes.sizeof(Counters)
        if not measure(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.size):
            raise OSError(ctypes.get_last_error(), "Process memory query failed")
        return int(counters.rss), int(counters.faults), int(counters.pagefile)
    import resource

    values = {}
    for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
        name, _, value = line.partition(":")
        if name in {"VmRSS", "VmSwap"}:
            values[name] = int(value.split()[0]) * 1024
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return values.get("VmRSS", 0), usage.ru_minflt + usage.ru_majflt, values.get("VmSwap", 0)


def available_memory() -> tuple[int, int] | None:
    if sys.platform != "win32":
        values = {}
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            name, _, value = line.partition(":")
            if name in {"MemAvailable", "SwapFree"}:
                values[name] = int(value.split()[0]) * 1024
        if len(values) == 2:
            return values["MemAvailable"], values["SwapFree"]
        return None

    class Memory(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("load", ctypes.c_ulong),
            ("total_phys", ctypes.c_ulonglong),
            ("avail_phys", ctypes.c_ulonglong),
            ("total_page", ctypes.c_ulonglong),
            ("avail_page", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("avail_virtual", ctypes.c_ulonglong),
            ("avail_extended", ctypes.c_ulonglong),
        ]

    memory = Memory()
    memory.length = ctypes.sizeof(Memory)
    if not ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(
        ctypes.byref(memory)
    ):
        return None
    return memory.avail_phys, memory.avail_page


def empty_peaks() -> dict[str, Any]:
    return {
        "rss": 0,
        "process_pagefile": 0,
        "db": 0,
        "journal": 0,
        "wal": 0,
        "min_available_physical": None,
        "min_available_pagefile": None,
    }


def sample_resources(stop: threading.Event, peaks: dict[str, Any], path: Path) -> None:
    while not stop.wait(0.01):
        resident, _, process_pagefile = process_memory()
        peaks["rss"] = max(peaks["rss"], resident)
        peaks["process_pagefile"] = max(peaks["process_pagefile"], process_pagefile)
        for label, item in (
            ("db", path),
            ("journal", path.with_name(path.name + "-journal")),
            ("wal", path.with_name(path.name + "-wal")),
        ):
            try:
                peaks[label] = max(peaks[label], item.stat().st_size)
            except FileNotFoundError:
                pass
        available = available_memory()
        if available:
            for label, value in zip(
                ("min_available_physical", "min_available_pagefile"), available, strict=True
            ):
                peaks[label] = value if peaks[label] is None else min(peaks[label], value)


_worker: dict[str, Any] = {}


def _start_reader(path: Path, clock_at: Any, trust: Any, barrier: Any) -> None:
    root = Path(__file__).parent
    arms = runpy.run_path(str(root / "benchmark_p77_arms.py"))
    bench = runpy.run_path(str(root / "benchmark_integrated_guardian.py"))
    trace = runpy.run_path(str(root / "benchmark_risk_storage.py"))
    sqlite3.connect = trace["connector"]
    _worker.update(
        ledger=arms["FusedLedger"](path, arms["ReplayClock"](clock_at), trust),
        eligible=bench["offered_eligible"],
        scoped=arms["scoped_preflight"],
        key=arms["_account_key"],
    )
    barrier.wait(timeout=60)


def _read_offer(offer: Any) -> tuple[bool, str, Any]:
    ledger = _worker["ledger"]
    key = _worker["key"](offer.request.session.account)
    with _worker["scoped"]():
        eligible = _worker["eligible"](ledger, offer)
    return eligible, key, ledger._offers.pop(key, None)


@contextmanager
def reader_pool(count: int, path: Path, ledger: Any, env: dict[str, Any]) -> Iterator[None]:
    """Warm spawned readers before a single synthetic wave. Only the parent writes."""
    if count == 1:
        yield
        return
    start = perf_counter_ns()
    ctx = multiprocessing.get_context("spawn")
    at = ledger._clock.now_utc()
    with ProcessPoolExecutor(
        max_workers=count,
        mp_context=ctx,
        initializer=_start_reader,
        initargs=(path, at, ledger.trust, ctx.Barrier(count)),
    ) as pool:
        # Each initializer waits for all peers, so no worker can take two
        # warm-up jobs until the entire pool has started.
        list(pool.map(abs, range(count)))
        env["reader_setup_ns"] = perf_counter_ns() - start

        def read(offers: list[Any]) -> list[bool]:
            if ledger._clock.now_utc() != at:
                raise ValueError("Reader clock changed before eligibility")
            results = list(pool.map(_read_offer, offers, chunksize=2))
            if ledger._clock.now_utc() != at:
                raise ValueError("Reader clock changed during eligibility")
            ledger.accept_reads(offers, results)
            return [eligible for eligible, _, _ in results]

        env["parallel_eligibility"] = read
        try:
            yield
        finally:
            del env["parallel_eligibility"]


def check_guarded_restart(row: dict[str, Any], status: str, reason: str) -> None:
    """Classify a fresh benchmark intent only after the writer has stopped."""
    row["restart_outcome"] = status
    row["restart_reason"] = reason
    expected = {
        "committed": {"replayed"},
        "replayed": {"replayed"},
        "busy": {"absent"},
        "denied": {"absent"},
        "expired": {"absent"},
        "unknown": {"absent", "replayed"},
    }
    if status not in expected.get(row["status"], set()):
        raise AssertionError((row["status"], row["reason"], status, reason))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--fixture-root", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--fixture-revision", default="e3514c79cfa668af520a775876745d43460fc594")
    parser.add_argument("--phase", choices=("p76", "p77"), required=True)
    parser.add_argument(
        "--accounts", type=int, choices=(1, 5, 8, 10, 25, 32, 50, 100), required=True
    )
    parser.add_argument("--positions", type=int, choices=(0, 1, 20, 100), required=True)
    parser.add_argument("--sustained", action="store_true")
    parser.add_argument("--portfolio", choices=("shared", "independent"), required=True)
    parser.add_argument("--traffic", choices=("normal", "burst"), required=True)
    parser.add_argument(
        "--policy", choices=("manual", "automatic", "hybrid", "news"), default="manual"
    )
    parser.add_argument("--journal", choices=("delete", "wal"), required=True)
    parser.add_argument("--waves", type=int, choices=range(1, 21), default=4)
    parser.add_argument("--repetitions", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--label", choices=("non-isolated", "controlled"), default="non-isolated")
    parser.add_argument("--portfolio-publication", choices=("segmented", "atomic"))
    parser.add_argument("--publication-accounts", type=int, choices=(1, 5, 10))
    parser.add_argument("--fixture-timing", choices=("original", "coherent"), default="original")
    parser.add_argument("--unpaced", action="store_true")
    parser.add_argument(
        "--arm",
        choices=(
            "baseline",
            "scoped",
            "shadow",
            "grouped",
            "readiness",
            "streaming",
            "notified",
            "incremental",
            "guarded",
            "fused",
        ),
        default="baseline",
    )
    parser.add_argument("--group-cap", type=int, default=0)
    parser.add_argument("--isolation-confirmed", action="store_true")
    parser.add_argument("--instrument", action="store_true")
    parser.add_argument("--guardian-diagnostics", action="store_true")
    parser.add_argument("--matched-offset-ms", type=int, choices=range(0, 101), metavar="0..100")
    parser.add_argument(
        "--uncontended",
        action="store_true",
        help="Run admissions without fixture maintenance or protection",
    )
    parser.add_argument("--eligibility-workers", type=int, choices=(1, 2, 4, 8), default=1)
    parser.add_argument("--reuse-writer", action="store_true")
    args = parser.parse_args()
    diagnostic = args.arm == "fused" and args.label == "non-isolated" and args.waves == 1
    if args.reuse_writer and not diagnostic:
        parser.error("Writer reuse requires a single diagnostic fused wave")
    if args.eligibility_workers > 1 and (
        args.arm != "fused"
        or args.waves != 1
        or args.label != "non-isolated"
        or args.instrument
        or args.guardian_diagnostics
    ):
        parser.error("Parallel readers require a single uninstrumented diagnostic fused wave")
    guarded = args.arm in {"guarded", "fused"}
    allowed_accounts = (1, 5, 10, 100) if guarded else (1, 5, 10)
    if args.arm != "baseline" and (
        args.phase != "p77"
        or args.accounts not in allowed_accounts
        or args.journal != "delete"
        or args.sustained
        or args.portfolio_publication
    ):
        parser.error("Experimental arms require the focused P7.7 DELETE/EXTRA workload")
    if (args.arm == "grouped") != (args.group_cap > 0) or not 0 <= args.group_cap <= 10:
        parser.error("A group cap from 1 to 10 belongs to the grouped arm")
    if (
        (args.arm != "baseline" or args.instrument or args.matched_offset_ms is not None)
        and args.label == "controlled"
        and not args.isolation_confirmed
    ):
        parser.error("Controlled experimental timing requires explicit isolation confirmation")
    if args.matched_offset_ms is not None and (
        args.phase != "p77"
        or args.sustained
        or args.uncontended
        or args.waves != 1
        or args.portfolio_publication
        or args.fixture_timing != "coherent"
        or args.traffic != "burst"
    ):
        parser.error("Matched replay requires one coherent concurrent P7.7 burst per fresh copy")
    if args.instrument and args.sustained:
        parser.error("Matrix profiling is only supported for admission cells")
    if args.uncontended and (args.sustained or args.portfolio_publication):
        parser.error("Uncontended admission requires the matrix workload without publication")
    if args.unpaced and not (args.sustained and args.portfolio_publication == "segmented"):
        parser.error("Unpaced contention requires sustained protection and segmented maintenance")
    if args.fixture_timing == "coherent" and (
        args.phase != "p77" or args.sustained or args.portfolio_publication
    ):
        parser.error("Coherent request timing requires the P7.7 maintenance workload")
    if args.sustained and (
        args.accounts,
        args.positions,
        args.portfolio,
        args.traffic,
        args.policy,
    ) != (1, 1, "independent", "burst", "manual"):
        parser.error("Invalid sustained protection fixture")
    if not args.sustained and args.positions == 1:
        parser.error("One-position fixtures are reserved for sustained protection")
    if args.portfolio_publication and (
        args.phase != "p77"
        or args.accounts not in {1, 5, 10}
        or (args.accounts > 1 and args.portfolio != "shared")
    ):
        parser.error("Portfolio publication requires a focused P7.7 cohort")
    if bool(args.publication_accounts) != bool(args.sustained and args.portfolio_publication):
        parser.error("Paced publication requires a separate cohort size")
    source = args.source_root.resolve(strict=True)
    fixture = args.fixture_root.resolve(strict=True)
    actual = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual != args.revision:
        raise ValueError("Source revision does not match the supplied immutable revision")
    fixture_revision = subprocess.check_output(
        ["git", "-C", str(fixture), "rev-parse", "HEAD"], text=True
    ).strip()
    if fixture_revision != args.fixture_revision:
        raise ValueError("Fixture revision does not match the supplied immutable revision")
    source_status = subprocess.check_output(
        ["git", "-C", str(source), "status", "--porcelain"], text=True
    ).strip()
    fixture_status = subprocess.check_output(
        ["git", "-C", str(fixture), "status", "--porcelain"], text=True
    ).strip()
    harness_root = Path(__file__).resolve().parents[1]
    harness_status = subprocess.check_output(
        ["git", "-C", str(harness_root), "status", "--porcelain"], text=True
    ).strip()
    harness_revision = subprocess.check_output(
        ["git", "-C", str(harness_root), "rev-parse", "HEAD"], text=True
    ).strip()
    if args.label == "controlled" and (source_status or fixture_status or harness_status):
        raise ValueError("Controlled cells require clean source, fixture and harness worktrees")
    installed = {
        name: importlib.metadata.version(name)
        for name in ("pydantic", "duckdb", "pyarrow", "tzdata")
    }
    expected = {
        "pydantic": "2.14.4",
        "duckdb": "2.0.1",
        "pyarrow": "26.0.1",
        "tzdata": "2026.6",
    }
    if installed != expected or sys.version_info[:3] != (3, 14, 11):
        raise ValueError("Expected the approved Python and locked dependency versions")
    power_plan = None
    if sys.platform == "win32":
        try:
            power_plan = subprocess.check_output(
                ["powercfg", "/GETACTIVESCHEME"], text=True, timeout=10
            ).strip()
        except OSError, subprocess.SubprocessError:
            pass
    sys.path.insert(0, str(source / "src"))
    from trishul.risk_authority.guardian import GuardianLedger
    from trishul.risk_authority.ledger import UnsupportedLedger

    class WalLedger(GuardianLedger):
        @contextmanager
        def _connect(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
            mode = "rwc" if create else "rw"
            with closing(
                sqlite3.connect(
                    f"{self._uri}?mode={mode}",
                    uri=True,
                    autocommit=True,
                    timeout=self._busy_ms / 1000,
                )
            ) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA synchronous=FULL")
                if (
                    db.execute("PRAGMA journal_mode").fetchone()[0] != "wal"
                    or db.execute("PRAGMA synchronous").fetchone()[0] != 2
                    or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1
                ):
                    raise UnsupportedLedger("Expected WAL/FULL fixture")
                yield db

    driver = Path(__file__).resolve().with_name("benchmark_integrated_guardian.py")
    bench = runpy.run_path(str(driver))
    from trishul.risk_authority import ledger as ledger_module
    from trishul.risk_authority import policy_ledger
    from trishul.risk_authority.guardian_store import admission_guard as canonical_guard

    guardian_decisions: dict[str, list[list[str]]] = {}
    guardian_lock = threading.Lock()

    def observed_guard(
        db: Any, key: str, portfolio: str, request: Any, admission: Any, at: Any
    ) -> Any:
        decision = canonical_guard(db, key, portfolio, request, admission, at)
        if decision[1] == "guardian_evidence_changed":
            mismatches = bench["diagnose_guardian"](db, key, request, admission)
            with guardian_lock:
                guardian_decisions.setdefault(request.intent_id, []).append(mismatches)
        return decision

    arm_driver = driver.with_name("benchmark_p77_arms.py")
    shadow_driver = driver.with_name("p77_guardian_shadow.py")
    arms = runpy.run_path(str(arm_driver)) if args.arm != "baseline" else {}
    shadow = runpy.run_path(str(shadow_driver)) if args.arm == "shadow" else None
    bench["seed"].__globals__["ROOT"] = fixture
    trace = runpy.run_path(str(driver.with_name("benchmark_risk_storage.py")))
    protection = (
        runpy.run_path(str(driver.with_name("benchmark_p77_protection.py")))
        if args.sustained
        else None
    )
    sqlite3.connect = trace["connector"]
    print(
        json.dumps(
            {
                "isolation": args.label,
                "phase": args.phase,
                "revision": actual,
                "python": platform.python_version(),
                "system": platform.platform(),
                "sqlite": sqlite3.sqlite_version,
                "accounts": args.accounts,
                "positions": args.positions,
                "portfolio": args.portfolio,
                "traffic": args.traffic,
                "policy": args.policy,
                "journal": args.journal,
                "waves": args.waves,
                "repetitions": args.repetitions,
                "source_dirty": bool(source_status),
                "fixture_dirty": bool(fixture_status),
                "harness_dirty": bool(harness_status),
                "harness_revision": harness_revision,
                "driver_sha256": hashlib.sha256(driver.read_bytes()).hexdigest(),
                "cell_runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "sqlite_probe_sha256": hashlib.sha256(
                    driver.with_name("benchmark_risk_storage.py").read_bytes()
                ).hexdigest(),
                "processor": platform.processor(),
                "logical_cpus": os.cpu_count(),
                "power_plan": power_plan,
                "temporary_volume": dict(
                    zip(
                        ("total_bytes", "used_bytes", "free_bytes"),
                        shutil.disk_usage(tempfile.gettempdir()),
                        strict=True,
                    )
                ),
                "dependencies": installed,
                "lockfile_sha256": hashlib.sha256((source / "uv.lock").read_bytes()).hexdigest(),
                "gil_enabled": sys._is_gil_enabled(),
                "free_thread_build": bool(sysconfig.get_config_var("Py_GIL_DISABLED")),
                "auxiliary_protection_accounts": args.waves * protection["PROTECTIONS"]
                if protection
                else 0
                if args.uncontended
                else 2,
                "workload": "sustained"
                if protection
                else "uncontended"
                if args.uncontended
                else "matrix",
                "fixture_revision": fixture_revision,
                "fixture_timing": args.fixture_timing,
                "arm": args.arm,
                "eligibility_workers": args.eligibility_workers,
                "reuse_writer": args.reuse_writer,
                "child_resources_included": False,
                "group_cap": args.group_cap,
                "arms_sha256": hashlib.sha256(arm_driver.read_bytes()).hexdigest(),
                "shadow_sha256": hashlib.sha256(shadow_driver.read_bytes()).hexdigest(),
                "unpaced": args.unpaced,
                "portfolio_publication": args.portfolio_publication,
                "publication_accounts": args.publication_accounts,
                "instrumented": args.instrument,
                "guardian_diagnostics": args.guardian_diagnostics,
                "matched_offset_ms": args.matched_offset_ms,
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="trishul-p77-cell-") as temporary:
        root = Path(temporary)
        original = root / "seed.sqlite"
        seed_stop = threading.Event()
        seed_peaks = empty_peaks()
        seed_io_start = process_io()
        seed_cpu_start = process_time_ns()
        seed_faults_start = process_memory()[1]
        begin_seed = perf_counter_ns()
        seed_sampler = threading.Thread(
            target=sample_resources, args=(seed_stop, seed_peaks, original)
        )
        seed_sampler.start()
        try:
            parent, items, books, initial, env = bench["seed"](
                original,
                args.waves * (1 + protection["PROTECTIONS"]) if protection else args.accounts,
                args.positions,
                args.portfolio == "shared",
                "manual" if args.policy == "news" else args.policy,
                args.policy == "news",
                auxiliary=protection is None and not args.uncontended,
                publication_count=args.publication_accounts or 0,
            )
        finally:
            seed_stop.set()
            seed_sampler.join()
        seed_ns = perf_counter_ns() - begin_seed
        seed_cpu_ns = process_time_ns() - seed_cpu_start
        seed_faults = process_memory()[1] - seed_faults_start
        seed_io_end = process_io()
        seed_io = {key: seed_io_end[key] - seed_io_start[key] for key in seed_io_start}
        fixture_at = parent._clock.now_utc()
        for repetition in range(1, args.repetitions + 1):
            guardian_decisions.clear()
            parent._clock.at = fixture_at
            path = root / f"rep-{repetition}.sqlite"
            shutil.copyfile(original, path)
            if args.journal == "wal":
                with closing(sqlite3.connect(path, autocommit=True)) as setup:
                    if setup.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                        raise RuntimeError("WAL mode was unavailable")
            ledger_type = arms.get(
                {
                    "scoped": "ScopedLedger",
                    "grouped": "GroupedLedger",
                    "readiness": "ScopedLedger",
                    "streaming": "ScopedLedger",
                    "notified": "ScopedLedger",
                    "incremental": "ScopedLedger",
                    "guarded": "GuardedLedger",
                    "fused": "FusedLedger",
                }.get(args.arm, ""),
                WalLedger if args.journal == "wal" else GuardianLedger,
            )
            ledger = ledger_type(path, parent._clock, parent.trust)
            measured_cache = (
                MeasuredCache(ledger._exposure_context_cache) if args.instrument else None
            )
            if measured_cache is not None:
                ledger._exposure_context_cache = measured_cache
            writer = (
                "coordinated"
                if args.phase == "p77"
                else "prepared-priority"
                if args.traffic == "burst"
                else "prepared"
            )
            stop = threading.Event()
            peaks = empty_peaks()

            repetition_env = dict(env)
            repetition_env["coherent_fixture"] = args.fixture_timing == "coherent"
            repetition_env["unpaced"] = args.unpaced
            recorded_offers: list[tuple[Any, dict[str, Any]]] = []
            repetition_env["recorded_offers"] = recorded_offers
            repetition_env["portfolio_publication"] = args.portfolio_publication
            if args.matched_offset_ms is not None:
                repetition_env["matched_offset_ns"] = args.matched_offset_ms * 1_000_000
            replay = arms["ShadowReplay"](path, shadow) if shadow is not None else None
            if replay is not None:
                repetition_env["shadow_replay"] = replay
            if args.arm == "grouped":
                repetition_env["reserve_cohorts"] = arms["reserve_cohorts"]
                repetition_env["group_cap"] = args.group_cap
            if args.arm == "readiness":
                repetition_env["readiness_wave"] = arms["readiness_wave"]
            if args.arm == "streaming":
                from functools import partial

                repetition_env["readiness_wave"] = partial(arms["readiness_wave"], streaming=True)
            if guarded or args.arm in {"notified", "incremental"}:
                from functools import partial

                repetition_env["p77_warm_owner"] = guarded
                repetition_env["p77_fused"] = args.arm == "fused"
                if args.reuse_writer:
                    repetition_env["p77_writer"] = arms["FusedWriter"]
                signal = arms["ReadinessSignal"]()
                repetition_env["readiness_signal"] = signal
                repetition_env["readiness_wave"] = partial(
                    arms["readiness_wave"],
                    streaming=True,
                    signal=signal,
                    incremental=guarded or args.arm == "incremental",
                    guarded=guarded,
                )
            if args.publication_accounts:
                cohort, cohort_books, cohort_parts = env["benchmark_publication"]
                repetition_env["benchmark_publication"] = (
                    [copy(item) for item in cohort],
                    cohort_books,
                    list(cohort_parts),
                )
            if not protection:
                repetition_env["benchmark_auxiliary"] = tuple(
                    (copy(item), book, state)
                    for item, book, state in env.get("benchmark_auxiliary", ())
                )
            faults_start = process_memory()[1]
            io_start, cpu_start, elapsed = process_io(), process_time_ns(), perf_counter_ns()
            sampler = threading.Thread(target=sample_resources, args=(stop, peaks, path))
            sampler.start()
            try:
                sustained = (
                    protection["exercise"](
                        ledger,
                        [copy(item) for item in items],
                        books,
                        initial,
                        repetition_env,
                        bench,
                        phase=args.phase,
                        rounds=args.waves,
                        publication_trace=trace["LOCAL"],
                    )
                    if protection
                    else None
                )
                with (
                    (
                        arms["scoped_preflight"]()
                        if args.arm
                        in {
                            "scoped",
                            "readiness",
                            "streaming",
                            "notified",
                            "incremental",
                            "guarded",
                            "fused",
                        }
                        else nullcontext({})
                    ) as counts,
                    reader_pool(args.eligibility_workers, path, ledger, repetition_env),
                    (
                        trace["matrix_profile"]() if args.instrument else nullcontext(None)
                    ) as instrumentation,
                    (
                        patch.object(ledger_module, "admission_guard", observed_guard)
                        if args.guardian_diagnostics
                        else nullcontext()
                    ),
                    (
                        patch.object(policy_ledger, "admission_guard", observed_guard)
                        if args.guardian_diagnostics
                        else nullcontext()
                    ),
                ):
                    waves = (
                        []
                        if protection
                        else bench["exercise"](
                            ledger,
                            [copy(item) for item in items],
                            books,
                            list(initial),
                            repetition_env,
                            trace,
                            waves=args.waves,
                            path=path,
                            writer=writer,
                            traffic=args.traffic,
                            maintenance=not args.uncontended,
                            profile=False,
                        )
                    )
            finally:
                stop.set()
                sampler.join()
            elapsed_ns, cpu_ns, io_end = (
                perf_counter_ns() - elapsed,
                process_time_ns() - cpu_start,
                process_io(),
            )
            replay_ns = replay.replay() if replay is not None else None
            trace["check_liabilities"](ledger)
            begin_reopen = perf_counter_ns()
            reopened = (
                WalLedger(path, parent._clock, parent.trust)
                if args.journal == "wal"
                else GuardianLedger(path, parent._clock, parent.trust)
            )
            assert all(
                reopened.guardian_state(item.request.session)
                == ledger.guardian_state(item.request.session)
                for item in items
            )
            trace["check_liabilities"](reopened)
            for request, row in recorded_offers:
                recovered = reopened.reconcile(request)
                row["restart_outcome"] = recovered.status
                if guarded:
                    check_guarded_restart(row, recovered.status, recovered.reason)
                elif row["status"] == "committed":
                    assert recovered.status == "replayed", (row, recovered)
                elif row["status"] in {"denied", "expired"}:
                    assert recovered.status == "absent", (row, recovered)
            reopen_ns = perf_counter_ns() - begin_reopen
            with ledger._connect() as connection:
                pragmas = {
                    "journal_mode": connection.execute("PRAGMA journal_mode").fetchone()[0],
                    "synchronous": connection.execute("PRAGMA synchronous").fetchone()[0],
                    "foreign_keys": connection.execute("PRAGMA foreign_keys").fetchone()[0],
                    "wal_autocheckpoint": connection.execute(
                        "PRAGMA wal_autocheckpoint"
                    ).fetchone()[0],
                }
                checkpoint_start = perf_counter_ns()
                checkpoint = (
                    tuple(connection.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone())
                    if args.journal == "wal"
                    else None
                )
                checkpoint_ns = perf_counter_ns() - checkpoint_start
            print(
                json.dumps(
                    {
                        "repetition": repetition,
                        "seed_ns": seed_ns,
                        "reader_setup_ns": repetition_env.get("reader_setup_ns"),
                        "seed_cpu_ns": seed_cpu_ns,
                        "seed_page_faults": seed_faults,
                        "seed_process_io": seed_io,
                        "seed_peaks": seed_peaks,
                        "elapsed_ns": elapsed_ns,
                        "process_cpu_ns": cpu_ns,
                        "process_page_faults": process_memory()[1] - faults_start,
                        "process_io": {k: io_end[k] - io_start[k] for k in io_start},
                        "sampled_peaks": peaks,
                        "reopen_ns": reopen_ns,
                        "exact_liability_checked_after_reopen": True,
                        "pragmas": pragmas,
                        "checkpoint": checkpoint,
                        "checkpoint_ns": checkpoint_ns,
                        "waves": waves,
                        "sustained": sustained,
                        "scoped_preflight": dict(counts),
                        "instrumentation": instrumentation,
                        "guardian_mismatches": guardian_decisions
                        if args.guardian_diagnostics
                        else None,
                        "exposure_cache": {
                            **measured_cache.lookups,
                            "scoped_expiry_rejections": getattr(
                                ledger, "_benchmark_expiry_misses", None
                            ),
                        }
                        if measured_cache is not None
                        else None,
                        "shadow_capture_ns": replay.capture_ns if replay is not None else None,
                        "shadow_replay_ns": replay_ns,
                    },
                    default=str,
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
