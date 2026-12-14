"""Bounded non-isolated synthetic protection saturation and starvation probe."""

import hashlib
import json
import platform
import runpy
import sqlite3
import subprocess
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from threading import local as thread_local
from time import perf_counter_ns
from typing import Any
from unittest.mock import patch

from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority.continuous_state import ContinuousRisk
from trishul.risk_authority.ledger import LedgerResult
from trishul.risk_authority.priority_writer import PriorityGuardianWriter

ROOT = Path(__file__).resolve().parents[1]


def run_repetition(folder: str, repetition: int, benchmark: dict[str, Any]) -> None:
    ledger, ready, books, initial, env = benchmark["seed"](
        Path(folder) / f"fixture-{repetition}.sqlite", 12, 1, False, "manual", False
    )
    owner = ContinuousRisk(ledger)
    admissions = tuple(
        env["FIXTURE"]["admission"](ready[index], initial[index][1]) for index in range(2)
    )
    assert all(owner.register(item.request.session.account) for item in admissions)
    actions = [
        (
            index,
            *benchmark["protect_once"](ledger, ready[index], initial[index], books[index][0], env),
        )
        for index in range(2, 12)
    ]
    first_started, release_first = Event(), Event()
    protective_started, release_protection = Event(), Event()
    order: list[str] = []
    context = thread_local()
    claims: dict[str, int] = {}
    original_write: Callable[[Any], LedgerResult] = ledger._write
    original_reserve = owner.reserve

    def write_clock(operation: Any) -> LedgerResult:
        outcome = original_write(operation)
        if outcome.reason == "guardian_protection_claimed" and outcome.status == "committed":
            identity = getattr(context, "identity", None)
            if identity is not None:
                claims[identity] = perf_counter_ns()
        return outcome

    def controlled(items: Any) -> Any:
        order.append("admission")
        if len(order) == 1:
            first_started.set()
            if not release_first.wait(10):
                raise RuntimeError("Initial admission was not released")
        return original_reserve(items)

    writer = PriorityGuardianWriter(ledger, regular=2, protective=16)

    def run_protection(index: int, action: Any, adapter: Any) -> dict[str, Any]:
        began = perf_counter_ns()
        identity = record_digest(action.session.account)
        effects: list[int] = []
        original_apply = adapter.apply

        def apply(intent: Any, at: Any) -> Any:
            result = original_apply(intent, at)
            effects.append(perf_counter_ns())
            return result

        adapter.apply = apply

        def execute() -> LedgerResult:
            order.append("protect")
            context.identity = identity
            try:
                if not protective_started.is_set():
                    protective_started.set()
                    if not release_protection.wait(10):
                        raise RuntimeError("Initial protection was not released")
                outcome: LedgerResult = ledger.step_protection(
                    action.session, action.request_id, adapter
                )
                return outcome
            finally:
                del context.identity

        result = writer._submit(execute, protective=True, timeout=5)
        return {
            "index": index,
            "status": result.result.status,
            "reason": result.result.reason,
            "queue_ns": result.queue_ns,
            "claim_ns": claims[identity] - began if identity in claims else None,
            "effect_ns": effects[0] - began if effects else None,
            "effect_count": len(effects),
            "elapsed_ns": perf_counter_ns() - began,
        }

    try:
        with (
            patch.object(ledger, "_write", write_clock),
            patch.object(owner, "reserve", controlled),
        ):
            with ThreadPoolExecutor(max_workers=12) as pool:
                wave = pool.submit(writer.reserve_wave, owner, admissions, timeout=5)
                if not first_started.wait(5):
                    raise RuntimeError("Admission did not start")
                futures = [
                    pool.submit(run_protection, index, action, adapter)
                    for index, action, adapter in actions
                ]
                with writer._monitor:
                    if not writer._monitor.wait_for(lambda: len(writer._work[1]) == 10, timeout=5):
                        raise RuntimeError("Protective queue did not fill")
                release_first.set()
                if not protective_started.wait(5):
                    raise RuntimeError("Protection did not start")
                with writer._monitor:
                    if not writer._monitor.wait_for(lambda: len(writer._work[0]) == 1, timeout=5):
                        raise RuntimeError("Second admission did not queue")
                released = perf_counter_ns()
                release_protection.set()
                outcomes = wave.result(timeout=30)
                protections = [item.result(timeout=30) for item in futures]
        reconciled = [
            benchmark["reconcile_fixture"](ledger, ready[index], action, adapter, books[index], env)
            for index, action, adapter in actions
        ]
        second = order.index("admission", 1)
        print(
            json.dumps(
                {
                    "isolation": "non-isolated",
                    "repetition": repetition,
                    "python": platform.python_version(),
                    "sqlite": sqlite3.sqlite_version,
                    "source_revision": subprocess.check_output(
                        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
                    ).strip(),
                    "source_dirty": bool(
                        subprocess.check_output(
                            ["git", "-C", str(ROOT), "status", "--porcelain"], text=True
                        ).strip()
                    ),
                    "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    "waiting_release_ns": released,
                    "order": order,
                    "protection_jobs_before_waiting_admission": second - 1,
                    "admission_statuses": [item.result.status for item in outcomes],
                    "regular_queue_ns": [item.queue_ns for item in outcomes],
                    "protections": protections,
                    "reconciliations": reconciled,
                }
            ),
            flush=True,
        )
    finally:
        release_first.set()
        release_protection.set()
        if not writer.close(timeout=5):
            raise RuntimeError("Writer did not stop")


def main() -> None:
    benchmark = runpy.run_path(str(ROOT / "scripts" / "benchmark_integrated_guardian.py"))
    with tempfile.TemporaryDirectory(prefix="trishul-protect-load-") as folder:
        for repetition in range(1, 4):
            run_repetition(folder, repetition, benchmark)


if __name__ == "__main__":
    main()
