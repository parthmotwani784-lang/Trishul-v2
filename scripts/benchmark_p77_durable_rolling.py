"""Small unisolated diagnostic; never use with an operational database."""

import argparse
import ctypes
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def process_memory() -> int | None:
    if os.name != "nt":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
            (name, ctypes.c_size_t)
            for name in (
                "peak_working_set",
                "working_set",
                "peak_paged_pool",
                "paged_pool",
                "peak_nonpaged_pool",
                "nonpaged_pool",
                "pagefile",
                "peak_pagefile",
            )
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    windll = ctypes.__dict__["windll"]
    get_current = windll.kernel32.GetCurrentProcess
    get_current.restype = ctypes.c_void_p
    get_memory = windll.psapi.GetProcessMemoryInfo
    get_memory.argtypes = (ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong)
    get_memory.restype = ctypes.c_int
    if not get_memory(get_current(), ctypes.byref(counters), counters.cb):
        return None
    return int(counters.working_set)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lab", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repetitions", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.repetitions <= 5 or args.output.exists():
        raise ValueError("Expected a new output and one to five diagnostic repetitions")
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(args.lab.resolve(strict=True)))
    warm_start = perf_counter_ns()
    import lab  # type: ignore[import-not-found]
    import router  # type: ignore[import-not-found]

    from trishul.contracts.rule_evidence import record_digest
    from trishul.risk_authority.guardian import GuardianLedger
    from trishul.risk_authority.ledger import LedgerResult
    from trishul.risk_authority.priority_writer import PriorityGuardianWriter

    warm_ns = perf_counter_ns() - warm_start
    seed_flags = {"clear": {}, "mixed": {0: "open", 1: "open", 3: "dd", 6: "dd", 8: "open"}}
    metadata = {
        "label": "unisolated diagnostic; not acceptance evidence",
        "source": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "source_dirty": bool(
            subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
        ),
        "python": sys.version,
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "lock_sha256": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        "benchmark_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "arms_sha256": hashlib.sha256(
            (ROOT / "scripts/benchmark_p77_arms.py").read_bytes()
        ).hexdigest(),
        "lab_sha256": {
            name: hashlib.sha256((args.lab / name).read_bytes()).hexdigest()
            for name in ("lab.py", "router.py")
        },
        "warm_seed_ns": warm_ns,
        "repetitions": args.repetitions,
        "note": "Two auxiliary occupied protection accounts count toward the ten-account cap. No maintenance; fresh synthetic stores. Selection and candidate construction included in signal time.",
    }
    with args.output.open("x", encoding="utf-8") as out, tempfile.TemporaryDirectory() as scratch:

        def emit(row: dict[str, Any]) -> None:
            out.write(json.dumps(row, sort_keys=True) + "\n")
            out.flush()

        emit({"kind": "environment", **metadata})
        scratch_path = Path(scratch)
        for scenario, flags in seed_flags.items():
            lab.clock.at = lab.at
            lab.seed(scratch_path / (scenario + ".sqlite"), flags)
        for repetition in range(args.repetitions):
            limits = (1, 2, 3, 4, 5, 10) if repetition % 2 == 0 else (10, 5, 4, 3, 2, 1)
            for scenario in ("clear", "mixed"):
                for limit in limits:
                    path = scratch_path / f"wave-{scenario}-{limit}-{repetition}.sqlite"
                    row = {
                        "kind": "wave",
                        "scenario": scenario,
                        "limit": limit,
                        "repetition": repetition,
                    }
                    try:
                        shutil.copyfile(scratch_path / (scenario + ".sqlite"), path)
                        lab.clock.at = lab.at
                        ledger = GuardianLedger(path, lab.clock, lab.trust)
                        installed = lab.A["install_rolling_capacity"](ledger, signal_limit=limit)
                        if installed.status != "committed":
                            raise RuntimeError(
                                f"guard installation: {installed.status}:{installed.reason}"
                            )
                        protections = []
                        for item, book, part in lab.aux:
                            action, adapter = lab.B["protect_once"](
                                ledger, item, part, book[0], lab.env
                            )
                            protections.append((item, book, action, adapter))
                        started = perf_counter_ns()
                        cpu_started = process_time_ns()
                        memory_started = process_memory()
                        roster_offers = tuple(
                            lab.f["admission"](lab.roster[index], lab.parts[index][1])
                            for index in range(100)
                        )
                        rotation_result, ordered = lab.A["durable_rolling_order"](
                            ledger, roster_offers
                        )
                        if rotation_result.status not in {"committed", "replayed"}:
                            raise RuntimeError(
                                f"rotation: {rotation_result.status}:{rotation_result.reason}"
                            )
                        eligible_indices = set(router.select(ledger, 100, "fill", 0))
                        index_by_account = {
                            lab.A["_account_key"](offer.request.session.account): index
                            for index, offer in enumerate(roster_offers)
                        }
                        selected = [
                            index_by_account[lab.A["_account_key"](offer.request.session.account)]
                            for offer in ordered
                            if index_by_account[
                                lab.A["_account_key"](offer.request.session.account)
                            ]
                            in eligible_indices
                        ][:limit]
                        selected_at = perf_counter_ns()
                        offers = [roster_offers[index] for index in selected]
                        writer_started = perf_counter_ns()
                        writer = PriorityGuardianWriter(ledger, regular=16, protective=4)
                        writer_ready = perf_counter_ns()
                        local = threading.local()
                        claim_elapsed: list[int | None] = [None] * len(protections)
                        original_write = ledger._write

                        def traced_write(
                            operation: Callable[[sqlite3.Connection], LedgerResult],
                            write: Callable[
                                [Callable[[sqlite3.Connection], LedgerResult]], LedgerResult
                            ] = original_write,
                            thread_state: Any = local,
                            claims: Any = claim_elapsed,
                        ) -> LedgerResult:
                            result = write(operation)
                            if (
                                result.reason == "guardian_protection_claimed"
                                and getattr(thread_state, "index", None) is not None
                            ):
                                claims[thread_state.index] = (
                                    perf_counter_ns() - thread_state.started
                                )
                            return result

                        setattr(ledger, "_write", traced_write)  # noqa: B010

                        def protection_job(
                            index: int,
                            action: Any,
                            adapter: Any,
                            thread_state: Any = local,
                            current: GuardianLedger = ledger,
                        ) -> LedgerResult:
                            thread_state.index, thread_state.started = index, perf_counter_ns()
                            try:
                                return current.step_protection(
                                    action.session, action.request_id, adapter
                                )
                            finally:
                                thread_state.index = None

                        outcomes = []
                        try:
                            with ThreadPoolExecutor(max_workers=2) as pool:
                                jobs = [
                                    pool.submit(
                                        writer._submit,
                                        partial(protection_job, index, action, adapter),
                                        protective=True,
                                        timeout=5,
                                    )
                                    for index, (_, _, action, adapter) in enumerate(protections)
                                ]
                                for offer in offers:
                                    offer_start = perf_counter_ns()
                                    preflight_started = perf_counter_ns()
                                    plan = ledger._prepare_admission(offer)
                                    preflight_ns = perf_counter_ns() - preflight_started
                                    claim_audit: list[dict[str, Any]] = []
                                    claim = writer._submit(
                                        partial(
                                            lab.A["durable_rolling_claim"],
                                            ledger,
                                            offer,
                                            audit=claim_audit,
                                        ),
                                        protective=False,
                                        timeout=5,
                                    )
                                    if claim.result.status == "committed":
                                        admission = writer._submit(
                                            partial(ledger.reserve_policy, offer),
                                            protective=False,
                                            timeout=5,
                                        )
                                        result = admission.result
                                    else:
                                        result = claim.result
                                    outcomes.append(
                                        {
                                            "intent_id": offer.request.intent_id,
                                            "status": result.status,
                                            "reason": result.reason,
                                            "elapsed_ns": perf_counter_ns() - offer_start,
                                            "preflight_ns": preflight_ns,
                                            "preflight_plan_available": plan is not None,
                                            "claim_audit": claim_audit,
                                        }
                                    )
                                    if result.status == "unknown":
                                        break
                                ended = perf_counter_ns()
                                notes = [job.result(timeout=10) for job in jobs]
                        finally:
                            writer.close()
                        reopened = GuardianLedger(path, lab.clock, lab.trust)
                        liabilities = []
                        for offer in offers:
                            balance = reopened.balances(offer.request.session.account)
                            if balance is None:
                                raise ValueError("Account liabilities unavailable")
                            liabilities.append(str(balance[0].total))
                        row.update(
                            {
                                "seed_sha256": hashlib.sha256(
                                    (scratch_path / (scenario + ".sqlite")).read_bytes()
                                ).hexdigest(),
                                "selected": [index + 1 for index in selected],
                                "selected_count": len(selected),
                                "offer_digests": [record_digest(offer) for offer in offers],
                                "outcomes": outcomes,
                                "unattempted": len(offers) - len(outcomes),
                                "complete_wave": len(outcomes) == len(offers)
                                and all(x["status"] == "committed" for x in outcomes),
                                "selection_ns": selected_at - started,
                                "signal_terminal_ns": ended - started,
                                "writer_startup_ns": writer_ready - writer_started,
                                "client_cpu_ns": process_time_ns() - cpu_started,
                                "client_working_set_before_bytes": memory_started,
                                "client_working_set_after_bytes": process_memory(),
                                "storage_bytes": path.stat().st_size,
                                "disk_free_bytes": shutil.disk_usage(path.parent).free,
                                "protection": [
                                    {
                                        "status": note.result.status,
                                        "reason": note.result.reason,
                                        "queue_ns": note.queue_ns,
                                        "operation_ns": note.operation_ns,
                                        "durable_claim_elapsed_ns": (
                                            note.queue_ns + (claim_elapsed[index] or 0)
                                            if note.queue_ns is not None
                                            and claim_elapsed[index] is not None
                                            else None
                                        ),
                                        "writer_deadline_missed": note.result.reason
                                        == "priority_queued_expired",
                                        "writer_deadline_unknown": note.result.reason
                                        == "priority_started_result_unknown",
                                        "fixture_deadline_missed": ledger._clock.now_utc()
                                        >= action.expires_at,
                                    }
                                    for index, (note, (_, _, action, _)) in enumerate(
                                        zip(notes, protections, strict=True)
                                    )
                                ],
                                "recovery": [
                                    reopened.reconcile(offer.request).status for offer in offers
                                ],
                                "liabilities": liabilities,
                            }
                        )
                        lab.S["check_liabilities"](reopened)
                        row["protective_reconciliation"] = [
                            lab.B["reconcile_fixture"](ledger, item, action, adapter, book, lab.env)
                            for item, book, action, adapter in protections
                        ]
                        with ledger._connect() as db:
                            row["occupied"] = db.execute(
                                "SELECT count(*) FROM rolling_fixture_occupied"
                            ).fetchone()[0]
                    except Exception as error:
                        row["error"] = f"{type(error).__name__}: {error}"
                        emit(row)
                        raise
                    emit(row)


if __name__ == "__main__":
    main()
