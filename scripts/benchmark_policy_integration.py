"""Benchmark the offline integrated candidate with a bounded synthetic workload."""

import argparse
import json
import math
import platform
import runpy
import sqlite3
import tempfile
import threading
import time
import tracemalloc
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, TypedDict

from trishul.contracts.policy_integration import ExposureMember, HoldReset
from trishul.contracts.rule_evidence import record_digest
from trishul.firm_intelligence import evaluate as firm_replay
from trishul.risk_authority.checkpoints import legacy_result
from trishul.risk_authority.eligibility import allocation_intent_id

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (1, 5, 8, 10, 25, 32, 50, 100)


@dataclass
class Destination:
    fixture: Any
    ready: Any
    held: list[ExposureMember] = field(default_factory=list)
    exposure_sequence: int = 0
    report: tuple[Any, ...] = ()


class AdmissionSample(TypedDict):
    ms: float
    status: str
    reason: str
    queue_from_submit_ms: float


def percentiles(values: Iterable[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        label: round(ordered[max(0, math.ceil(p * len(ordered)) - 1)], 3)
        for label, p in (("p50", 0.5), ("p95", 0.95), ("p99", 0.99), ("max", 1))
    }


def sample_db(path: Path, shutdown: threading.Event, sample: list[int]) -> None:
    while not shutdown.wait(0.005):
        for i, entry in enumerate((path, path.with_name(path.name + "-journal"))):
            try:
                sample[i] = max(sample[i], entry.stat().st_size)
            except FileNotFoundError:
                continue


def inventory(ready: Any, count: int) -> tuple[ExposureMember, ...]:
    return tuple(
        ExposureMember(
            schema_version=1,
            obligation=f"fixture-{i}",
            kind="position",
            group="fixture-idea",
            instrument_id=ready.request.signal.instrument_id,
            side="long",
            quantity=Decimal(".02"),
            risk=Decimal(".001"),
        )
        for i in range(count)
    )


def scenario(
    fixture: dict[str, Any],
    ledger: Any,
    path: Path,
    targets: list[Destination],
    positions: int,
    portfolio: str,
    traffic: str,
    case: int,
) -> dict[str, object]:
    clock = targets[0].ready.clock
    selected = sorted({0, len(targets) // 2, len(targets) - 1})
    for row in targets:
        row.exposure_sequence += 1
        row.report = fixture["observations"](
            ledger,
            row.ready,
            members=(*inventory(row.ready, positions), *row.held),
            seq=row.exposure_sequence,
        )
    for row in targets:
        subject = row.fixture.scope
        hold = ledger.hold(subject)
        if hold is not None and hold[1] != "cleared":
            reset = HoldReset(
                schema_version=1,
                enrollment_digest=record_digest(row.ready.enrollment),
                checkpoint_digest=record_digest(ledger.checkpoint(subject)),
                previous_hold_digest=hold[0],
                reason="benchmark-reconciled",
            )
            consent = fixture["signed"](
                reset,
                record_digest(subject),
                f"bench-reset-{case}-{row.ready.request.session.account.account_id}",
                clock.at,
            )
            if ledger.review_reset(subject, reset, consent, "owner-proposer").status != "committed":
                raise ValueError("Benchmark reset was not independently reconciled")
    candidates = []
    cp_read, cp_update, replay_timings = [], [], []
    for index in selected:
        row = targets[index]
        subject = row.fixture.scope
        t = time.perf_counter_ns()
        before = ledger.checkpoint(subject)
        cp_read.append((time.perf_counter_ns() - t) / 1e6)
        event = fixture["equity"](
            subject,
            row.ready.request.session,
            before.latest.observation.sequence + 1,
            clock.at,
            prior=before.latest,
        )
        t = time.perf_counter_ns()
        outcome = ledger.append_equity(event)
        cp_update.append((time.perf_counter_ns() - t) / 1e6)
        if outcome.status != "committed":
            raise ValueError(f"Checkpoint benchmark failed: {outcome}")
        row.ready.checkpoint = ledger.checkpoint(subject)
        t = time.perf_counter_ns()
        expected = firm_replay(
            row.fixture.request.rule,
            row.fixture.request.binding,
            row.fixture.request.observations,
            clock.at,
        )
        replay_timings.append((time.perf_counter_ns() - t) / 1e6)
        parity = legacy_result(row.ready.checkpoint)
        if (parity.status, parity.daily, parity.overall) != (
            expected.status,
            expected.daily,
            expected.overall,
        ):
            raise ValueError("Checkpoint and Phase 4 fixture oracle differ")
        signal = row.ready.request.signal.model_copy(update={"signal_id": f"bench-{case}-{index}"})
        request = row.ready.request.model_copy(
            update={
                "signal": signal,
                "intent_id": allocation_intent_id(signal, row.ready.request.session.account),
            }
        )
        admission = fixture["admission"](row.ready, row.report).model_copy(
            update={"request": request}
        )
        candidates.append((row, admission))

    queue: list[float] = []
    previews = []
    for _, candidate in candidates:
        t = time.perf_counter_ns()
        result = ledger.compatibility(candidate)
        previews.append(
            {
                "ms": (time.perf_counter_ns() - t) / 1e6,
                "outcome": result.outcome,
                "reason": result.reason,
            }
        )
    peak_files = [path.stat().st_size, 0]
    stop = threading.Event()
    monitor = threading.Thread(target=sample_db, args=(path, stop, peak_files))
    monitor.start()
    tracemalloc.start()
    cpu = time.process_time()
    start = time.perf_counter_ns()

    def reserve(pair: tuple[Destination, Any]) -> AdmissionSample:
        row, candidate = pair
        actual = time.perf_counter_ns()
        result = ledger.reserve_policy(candidate)
        finished = time.perf_counter_ns()
        if result.status == "committed":
            proof = ledger.proof(row.fixture.scope, candidate.request.intent_id)
            totals = ledger.balances(candidate.request.session.account)
            if proof is None or result.intent is None or totals is None:
                raise ValueError("Committed admission missing proof, intent or balance")
            row.held.append(
                ExposureMember(
                    schema_version=1,
                    obligation=result.intent.intent_id,
                    kind="reservation",
                    group="fixture-idea",
                    instrument_id=result.intent.instrument_id,
                    side="long",
                    quantity=result.intent.quantity,
                    risk=proof_amount(totals[0].total, row.held),
                )
            )
        return {
            "ms": (finished - actual) / 1e6,
            "status": result.status,
            "reason": result.reason,
            "queue_from_submit_ms": max(
                0, (actual - submissions[candidate.request.intent_id]) / 1e6
            ),
        }

    submissions: dict[str, int] = {}
    try:
        if traffic == "burst":
            with ThreadPoolExecutor(max_workers=len(candidates)) as workers:
                tasks = []
                for item in candidates:
                    submissions[item[1].request.intent_id] = time.perf_counter_ns()
                    tasks.append(workers.submit(reserve, item))
                samples = [task.result() for task in tasks]
        else:
            samples = []
            for item in candidates:
                submissions[item[1].request.intent_id] = time.perf_counter_ns()
                result = reserve(item)
                samples.append(result)
                if result["status"] == "committed":
                    row = item[0]
                    row.exposure_sequence += 1
                    row.report = fixture["observations"](
                        ledger,
                        row.ready,
                        members=(*inventory(row.ready, positions), *row.held),
                        seq=row.exposure_sequence,
                    )
                time.sleep(0.010)
        wall = (time.perf_counter_ns() - start) / 1e9
        cpu_seconds = time.process_time() - cpu
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
        stop.set()
        monitor.join()
    queue.extend(float(sample["queue_from_submit_ms"]) for sample in samples)
    return {
        "accounts": len(targets),
        "positions_per_account": positions,
        "portfolio": portfolio,
        "traffic": traffic,
        "checkpoint_read_ms": cp_read,
        "checkpoint_update_ms": cp_update,
        "legacy_oracle_ms": replay_timings,
        "compatibility": previews,
        "admission": samples,
        "compatibility_latency_ms": percentiles(item["ms"] for item in previews),
        "admission_latency_ms": percentiles(float(sample["ms"]) for sample in samples),
        "executor_queue_ms": percentiles(queue),
        "wall_ms": round(wall * 1000, 3),
        "cpu_ms": round(cpu_seconds * 1000, 3),
        "calls_per_second": round(len(samples) / wall, 3),
        "commits_per_second": round(sum(s["status"] == "committed" for s in samples) / wall, 3),
        "peak_traced_python_bytes": peak,
        "max_sampled_db_bytes": peak_files[0],
        "max_sampled_journal_bytes": peak_files[1],
        "oracle_matches": len(selected),
        "sample_count": len(samples),
    }


def proof_amount(total: Decimal, known: list[ExposureMember]) -> Decimal:
    current = total - sum((record.risk for record in known), Decimal(0))
    if current <= 0:
        raise ValueError("The committed reservation did not add exposure")
    return current


def policy_only(fixture: dict[str, Any]) -> None:
    with tempfile.TemporaryDirectory(prefix="trishul-policy-resolution-") as temp:
        evidence = fixture["prepare"]("lookup-benchmark")
        ledger, clock = fixture["open_ledger"](Path(temp) / "policy.sqlite", (evidence,))
        fixture["install"](ledger, clock, evidence)
        times = []
        for _ in range(30):
            first = time.perf_counter_ns()
            result = ledger.policies.resolve_at(evidence.scope, effective=clock.at, known=clock.at)
            times.append((time.perf_counter_ns() - first) / 1e6)
            if result.status != "resolved":
                raise ValueError("Integrated fixture policy failed resolution")
        print(json.dumps({"raw_ms": times, "latency_ms": percentiles(times)}, sort_keys=True))


def main() -> None:
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("--policy-only", action="store_true")
    args = arguments.parse_args()
    fixture = runpy.run_path(str(ROOT / "tests/unit/test_policy_integration.py"))
    if args.policy_only:
        policy_only(fixture)
        return
    print(
        json.dumps(
            {
                "environment": {
                    "platform": platform.platform(),
                    "python": platform.python_version(),
                    "sqlite": sqlite3.sqlite_version,
                    "repetitions_per_configuration": 1,
                },
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="trishul-benchmark-e-") as temp:
        case = 0
        for count in COUNTS:
            for portfolio in ("independent", "shared"):
                kits = tuple(fixture["prepare"](f"bench-{i}", ceiling="900") for i in range(count))
                path = Path(temp) / f"{count}-{portfolio}.sqlite"
                ledger, clock = fixture["open_ledger"](path, kits)
                targets = [
                    Destination(
                        kit,
                        fixture["install"](
                            ledger,
                            clock,
                            kit,
                            portfolio="fixture-shared" if portfolio == "shared" else None,
                        ),
                    )
                    for kit in kits
                ]
                for positions in (0, 20, 100):
                    for traffic in ("normal", "burst"):
                        if count >= 50 and positions == 100:
                            continue
                        case += 1
                        row = scenario(
                            fixture, ledger, path, targets, positions, portfolio, traffic, case
                        )
                        print(json.dumps(row, sort_keys=True), flush=True)
                reopened, _ = fixture["open_ledger"](path, kits, clock)
                for target in targets:
                    before = ledger.checkpoint(target.fixture.scope)
                    if reopened.checkpoint(target.fixture.scope) != before:
                        raise ValueError("Checkpoint did not survive reopen")


if __name__ == "__main__":
    main()
