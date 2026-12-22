"""Matched, paced offline Guardian protection and regular admission offers."""

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from threading import local
from time import perf_counter_ns, sleep
from typing import Any

from trishul.risk_authority.ledger import LedgerResult
from trishul.risk_authority.priority_writer import PriorityGuardianWriter

PROTECTIONS = 8
PERIOD_NS = 2_000_000_000


def exercise(
    ledger: Any,
    ready: list[Any],
    books: list[Any],
    initial: list[Any],
    env: dict[str, Any],
    bench: dict[str, Any],
    *,
    phase: str,
    rounds: int,
    publication_trace: Any = None,
) -> dict[str, Any]:
    if phase == "p76":
        from trishul.risk_authority.prepared_accounts import PreparedAccounts

        owner: Any = PreparedAccounts(ledger)
        warm = owner.refresh
    else:
        from trishul.risk_authority.continuous_state import ContinuousRisk

        owner = ContinuousRisk(ledger)
        warm = owner.register
    admissions = []
    actions: list[list[tuple[int, Any, Any]]] = []
    for offset in range(0, len(ready), PROTECTIONS + 1):
        item = ready[offset]
        admission = env["FIXTURE"]["admission"](item, initial[offset][1])
        assert warm(item.request.session.account)
        admissions.append(admission)
        actions.append(
            [
                (i, *bench["protect_once"](ledger, ready[i], initial[i], books[i][0], env))
                for i in range(offset + 1, offset + PROTECTIONS + 1)
            ]
        )
    assert len(admissions) == rounds
    context = local()
    claims: dict[int, int] = {}
    write: Callable[..., LedgerResult] = ledger._write

    regular_commits: dict[str, int] = {}

    def measure_write(operation: Any) -> LedgerResult:
        result = write(operation)
        if result.status == "committed" and result.reason == "guardian_protection_claimed":
            claims[context.index] = perf_counter_ns()
        if result.status == "committed" and result.intent is not None:
            regular_commits[result.intent.intent_id] = perf_counter_ns()
        return result

    writer = PriorityGuardianWriter(ledger, regular=8, protective=32)

    def protection(index: int, action: Any, adapter: Any, offered: int) -> dict[str, Any]:
        submit = perf_counter_ns()
        effects: list[int] = []
        started: list[int] = []
        finished: list[int] = []
        pending: list[tuple[int, int]] = []
        apply = adapter.apply

        def measure_effect(*args: Any) -> Any:
            receipt = apply(*args)
            effects.append(perf_counter_ns())
            return receipt

        def step() -> LedgerResult:
            started.append(perf_counter_ns())
            with writer._monitor:
                pending.append((len(writer._work[0]), len(writer._work[1])))
            context.index = index
            try:
                result: LedgerResult = ledger.step_protection(
                    action.session, action.request_id, adapter
                )
                return result
            finally:
                finished.append(perf_counter_ns())
                del context.index

        adapter.apply = measure_effect
        note = writer._submit(step, protective=True, timeout=5)
        return {
            "index": index,
            "offered_ns": offered,
            "submitted_ns": submit,
            "started_ns": started[0] if started else None,
            "terminal_ns": perf_counter_ns(),
            "status": note.result.status,
            "reason": note.result.reason,
            "queue_ns": note.queue_ns,
            "deadline_missed": note.result.reason
            in {"priority_queued_expired", "priority_started_result_unknown"},
            "_effects": effects,
            "_finished": finished,
            "waiting_lanes_at_start": pending[0] if pending else None,
        }

    def regular(admission: Any, offered: int) -> dict[str, Any]:
        submit = perf_counter_ns()
        if phase == "p76":
            batch_note = writer.reserve_batch(owner.prepare((admission,)), timeout=5)
            result, queue_ns = batch_note.results[0], batch_note.queue_ns
        else:
            (note,) = writer.reserve_wave(owner, (admission,), timeout=5)
            result, queue_ns = note.result, note.queue_ns
        row = {
            "offered_ns": offered,
            "submitted_ns": submit,
            "terminal_ns": perf_counter_ns(),
            "queue_ns": queue_ns,
            "status": result.status,
            "reason": result.reason,
        }
        committed_at = regular_commits.get(admission.request.intent_id)
        if committed_at is not None:
            row["durable_commit_ns"] = committed_at
            row["offer_to_commit_ns"] = committed_at - offered
        if "recorded_offers" in env:
            env["recorded_offers"].append((admission.request, row))
        return row

    publication = env.get("benchmark_publication")
    if publication is not None:
        publication_items, publication_books, publication_parts = publication
    maintenance_rows = []
    maintenance_job = None
    unpaced = env.get("unpaced", False)
    ledger._write = measure_write
    try:
        with (
            ThreadPoolExecutor(max_workers=48) as pool,
            ThreadPoolExecutor(max_workers=1) as maintenance_pool,
            ThreadPoolExecutor(max_workers=1) as regular_feeder,
        ):
            began = perf_counter_ns()
            regular_jobs = []
            protective_jobs: list[Future[dict[str, Any]]] = []
            maintenance_jobs = []
            for i, (admission, batch) in enumerate(zip(admissions, actions, strict=True)):
                if not unpaced:
                    scheduled = began + i * PERIOD_NS
                    sleep(max(0, (scheduled - perf_counter_ns()) / 1e9))
                offered = perf_counter_ns()
                protective_jobs.extend(
                    pool.submit(protection, index, action, adapter, offered)
                    for index, action, adapter in batch
                )
                if publication is not None:
                    if maintenance_job is not None and not unpaced:
                        maintenance_rows.append(maintenance_job.result())
                    publisher = maintenance_pool if unpaced else pool
                    maintenance_job = publisher.submit(
                        bench["complete_maintenance"],
                        ledger,
                        publication_items,
                        publication_books,
                        publication_parts,
                        env,
                        writer,
                        publication_trace,
                    )
                    if unpaced:
                        maintenance_jobs.append(maintenance_job)
                # Keep one regular caller feeding the writer under contention. The
                # original offer time includes the wait for this caller to start.
                feeder = regular_feeder if unpaced else pool
                regular_jobs.append(feeder.submit(regular, admission, offered))
            if unpaced:
                maintenance_rows.extend(job.result() for job in maintenance_jobs)
            elif maintenance_job is not None:
                maintenance_rows.append(maintenance_job.result())
            regular_rows = [job.result() for job in regular_jobs]
            protections = [job.result() for job in protective_jobs]
    finally:
        closed = writer.close(timeout=5)
        ledger._write = write
        if not closed:
            raise RuntimeError("Protection writer did not stop")

    reconciliations = []
    for row, (index, action, adapter) in zip(
        protections, (action for batch in actions for action in batch), strict=True
    ):
        effects, finished = row.pop("_effects"), row.pop("_finished")
        assert len(effects) <= 1
        assert not effects or index in claims
        row["durable_claim_at_ns"] = claims.get(index)
        row["durable_claim_ns"] = claims[index] - row["offered_ns"] if index in claims else None
        row["fake_effect_at_ns"] = effects[0] if effects else None
        row["finished_ns"] = finished[0] if finished else None
        result = bench["reconcile_fixture"](
            ledger, ready[index], action, adapter, books[index], env
        )
        reconciliations.append({"index": index, "ended_ns": perf_counter_ns(), **result})

    events = [
        (row["finished_ns"], "protection")
        for row in protections
        if row["finished_ns"] and row["fake_effect_at_ns"] is not None
    ]
    events.extend(
        (row["terminal_ns"], "regular") for row in regular_rows if row["status"] == "committed"
    )
    streak = longest = 0
    for _, lane in sorted(events):
        streak = streak + 1 if lane == "protection" else 0
        longest = max(streak, longest)
    return {
        "offer_span_ns": 0 if unpaced else (rounds - 1) * PERIOD_NS,
        "actual_offer_span_ns": regular_rows[-1]["offered_ns"] - began,
        "protections_started_with_regular_waiting": sum(
            bool(row["waiting_lanes_at_start"] and row["waiting_lanes_at_start"][0])
            for row in protections
        ),
        "regular": regular_rows,
        "maintenance": maintenance_rows,
        "protections": protections,
        "reconciliations": reconciliations,
        "longest_protection_streak_between_regular_commits": longest,
    }
