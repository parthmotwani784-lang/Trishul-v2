"""Matched offline P7/P7.5 admissions with concurrent Guardian and protection work."""

import argparse
import cProfile
import json
import platform
import pstats
import runpy
import shutil
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import timedelta
from functools import partial
from pathlib import Path
from threading import Barrier, Event, Lock, Thread
from threading import local as thread_local
from time import perf_counter_ns, process_time_ns, sleep
from typing import Any

from trishul.contracts.guardian import (
    GuardianObservation,
    GuardianPolicy,
    GuardianProtection,
    GuardianResolution,
    GuardianState,
)
from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
from trishul.risk_authority.guardian_store import admission_guard, record
from trishul.risk_authority.ledger import LedgerResult, _account_key

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (1, 5, 8, 10, 25, 32, 50, 100)


def guardian_mismatches(observation: Any, policy: Any, request: Any, admission: Any) -> list[str]:
    """Describe each predicate in Guardian's evidence-change veto."""
    return [
        label
        for label, differs in (
            ("session", observation.session != request.session),
            ("enrollment", policy.enrollment != admission.enrollment),
            ("checkpoint", observation.checkpoint != admission.checkpoint),
            ("registry", observation.registry != admission.registry),
            ("reconciliation", observation.reconciliation != admission.reconciliation),
            ("available_margin", observation.available_margin != request.snapshot.available_margin),
            ("connectivity", not observation.connected),
        )
        if differs
    ]


def diagnose_guardian(db: Any, key: str, request: Any, admission: Any) -> list[str]:
    saved = db.execute(
        "SELECT s.digest,p.digest FROM guardian_state s "
        "JOIN guardian_policy p ON p.account=s.account WHERE s.account=?",
        (key,),
    ).fetchone()
    if saved is None:
        return ["guardian_state_missing"]
    state = record(db, saved[0], GuardianState)
    if state.observation is None:
        return ["guardian_observation_missing"]
    observation = record(db, state.observation, GuardianObservation)
    policy = record(db, state.policy, GuardianPolicy)
    return guardian_mismatches(observation, policy, request, admission)


def coherent_candidate(item: Any, pair: Any, original: Any, env: dict[str, Any]) -> Any:
    """Build a benchmark candidate from current evidence and the original request."""
    return env["FIXTURE"]["admission"](item, pair).model_copy(update={"request": original.request})


def seed(
    path: Path,
    count: int,
    positions: int,
    shared: bool,
    mode: str,
    news: bool,
    *,
    auxiliary: bool = False,
    publication_count: int = 0,
) -> tuple[Any, list[Any], list[Any], list[Any], dict[str, Any]]:
    env = runpy.run_path(str(ROOT / "tests/unit/test_guardian.py"))
    fixture = env["FIXTURE"]
    inventory = runpy.run_path(str(ROOT / "scripts/benchmark_policy_integration.py"))["inventory"]
    kits = [
        fixture["prepare"](
            f"performance-{i}",
            ceiling="900",
            mode=mode,
            extra=(fixture["news_rule"](),) if news else (),
        )
        for i in range(count + publication_count + (2 if auxiliary else 0))
    ]
    prior, clock = fixture["open_ledger"](path, kits)
    ledger = GuardianLedger(path, clock, prior.trust)
    assert ledger.enable_guardian().status == "committed"
    ready = [
        fixture["install"](
            ledger,
            clock,
            kit,
            portfolio=(
                "perf-publication"
                if count <= index < count + publication_count
                else "perf-shared"
                if shared and index < count
                else None
            ),
            hybrid_limit="900",
            news=(
                fixture["news_calendar"](
                    kit.scope, clock.at, cutoff=clock.at + timedelta(minutes=5)
                ),
            )
            if news
            else (),
        )
        for index, kit in enumerate(kits)
    ]
    books = [inventory(item, positions if index < count else 1) for index, item in enumerate(ready)]
    initial = [
        env["healthy"](ledger, item, members=book) for item, book in zip(ready, books, strict=True)
    ]
    if publication_count:
        end = count + publication_count
        env["benchmark_publication"] = (ready[count:end], books[count:end], initial[count:end])
    if auxiliary:
        env["benchmark_auxiliary"] = tuple(
            zip(
                ready[count + publication_count :],
                books[count + publication_count :],
                initial[count + publication_count :],
                strict=True,
            )
        )
    return ledger, ready[:count], books[:count], initial[:count], env


def timed(action: Callable[[], LedgerResult], local: Any, profiler: Any = None) -> dict[str, Any]:
    metrics: Counter[str] = Counter()
    local.metrics, local.lock_at = metrics, None
    start = perf_counter_ns()
    if profiler is not None:
        profiler.enable()
    try:
        result = action()
    finally:
        if profiler is not None:
            profiler.disable()
        local.metrics, local.lock_at = None, None
    end = perf_counter_ns()
    return {
        "status": result.status,
        "reason": result.reason,
        "start": start,
        "end": end,
        "elapsed_ns": end - start,
        **metrics,
    }


def protect_once(
    ledger: Any, item: Any, initial: Any, member: Any, env: dict[str, Any]
) -> tuple[Any, Any]:
    policy, pair, _ = initial
    action = GuardianProtection.model_validate(
        {
            "schema_version": 1,
            "session": item.request.session,
            "policy": record_digest(policy),
            "registry": record_digest(pair[0]),
            "reconciliation": record_digest(pair[1]),
            "request_id": "performance-reduce",
            "obligation": member.obligation,
            "target_id": member.obligation,
            "side": member.side,
            "action": "reduce",
            "reduce_by": member.quantity,
            "expires_at": item.clock.at + timedelta(seconds=20),
        }
    )
    approved = env["review"](
        item, action, f"performance-protection-{item.request.session.account.account_id}"
    )
    queued = ledger.queue_protection(action, approved, env["OWNER"])
    assert queued.status == "committed", (queued.status, queued.reason)
    adapter = FakeProtectiveAdapter(
        (FixtureTarget(action.session, action.target_id, "reduce", action.side, member.quantity),)
    )
    return action, adapter


def reconcile_fixture(
    ledger: Any, ready: Any, action: Any, adapter: Any, book: Any, env: dict[str, Any]
) -> dict[str, object]:
    intent = ledger.protective_intent(action.session, action.request_id)
    receipt = adapter.lookup(record_digest(intent))
    if receipt is None:
        return {"status": "no_fixture_receipt"}
    began = perf_counter_ns()
    ready.clock.at = max(ready.clock.at, receipt.at) + timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={
            "snapshot": ready.request.snapshot.model_copy(update={"observed_at": ready.clock.at}),
        }
    )
    with ledger._connect() as db:
        sequence = (
            db.execute(
                "SELECT max(sequence) FROM integration_feeds WHERE account=?",
                (record_digest(action.session.account),),
            ).fetchone()[0]
            + 1
        )
    # Reconciliation requires exposure newer than the protective receipt while
    # the exposure timestamp must still match a committed equity observation.
    previous_checkpoint = ledger.checkpoint(ready.enrollment.scope)
    if previous_checkpoint is None:
        return {"status": "denied", "reason": "fixture_checkpoint_unavailable"}
    mark = env["FIXTURE"]["equity"](
        ready.enrollment.scope,
        ready.request.session,
        previous_checkpoint.latest.observation.sequence + 1,
        ready.clock.at,
        prior=previous_checkpoint.latest,
    )
    updated = ledger.append_equity(mark)
    if updated.status != "committed":
        return {"status": updated.status, "reason": updated.reason}
    ready.checkpoint = ledger.checkpoint(ready.enrollment.scope)
    if ready.checkpoint is None:
        return {"status": "denied", "reason": "fixture_checkpoint_unavailable"}
    fixture_ready = copy(ready)
    snapshot = ready.request.snapshot.model_copy(
        update={"observed_at": ready.checkpoint.latest.observation.event_at}
    )
    fixture_ready.request = ready.request.model_copy(update={"snapshot": snapshot})
    pair = env["FIXTURE"]["observations"](
        ledger,
        fixture_ready,
        members=tuple(m for m in book if m.obligation != action.obligation),
        seq=sequence,
    )
    resolution = GuardianResolution(
        schema_version=1,
        intent=record_digest(intent),
        receipt=receipt,
        registry=record_digest(pair[0]),
        reconciliation=record_digest(pair[1]),
    )
    result = ledger.reconcile_protection(
        resolution,
        env["review"](
            ready,
            resolution,
            f"performance-reconcile-{ready.request.session.account.account_id}",
            at=ready.clock.at,
        ),
        env["OWNER"],
    )
    return {
        "status": result.status,
        "reason": result.reason,
        "elapsed_ns": perf_counter_ns() - began,
    }


def maintain(
    ledger: Any, items: list[Any], books: list[Any], parts: list[Any], env: dict[str, Any]
) -> list[Any]:
    # One genuine checkpoint and pair update races the signal, plus a new operational observation.
    i = len(items) - 1
    ready = items[i]
    policy, pair, previous = parts[i]
    fixture = env["FIXTURE"]
    mark = fixture["equity"](
        ready.enrollment.scope,
        ready.request.session,
        ready.checkpoint.latest.observation.sequence + 1,
        ready.clock.at,
        prior=ready.checkpoint.latest,
    )
    start = perf_counter_ns()
    result = ledger.append_equity(mark)
    checkpoint = {
        "stage": "checkpoint",
        "status": result.status,
        "reason": result.reason,
        "elapsed_ns": perf_counter_ns() - start,
    }
    if result.status != "committed":
        return [checkpoint]
    ready.checkpoint = ledger.checkpoint(ready.enrollment.scope)
    # P0: Use the new checkpoint's latest observation event time for exposure as_of
    new_checkpoint_time = ready.checkpoint.latest.observation.event_at
    reports = tuple(
        item.model_copy(
            update={
                "sequence": item.sequence + 1,
                "members": books[i],
                "as_of": new_checkpoint_time,
                "received_at": ready.clock.at,
                "expires_at": ready.clock.at + timedelta(hours=1),
            }
        )
        for item in pair
    )
    receipts = []
    entries = [checkpoint]
    for report in reports:
        start = perf_counter_ns()
        receipt = ledger.observe_exposure(report)
        receipts.append(receipt)
        entries.append(
            {
                "stage": "exposure",
                "status": receipt.status,
                "reason": receipt.reason,
                "elapsed_ns": perf_counter_ns() - start,
            }
        )
    parts[i] = (
        policy,
        reports if all(r.status in {"committed", "replayed"} for r in receipts) else pair,
        previous,
    )
    if all(r.status in {"committed", "replayed"} for r in receipts):
        obs = env["observation"](
            ready,
            reports,
            sequence=previous.sequence + 1,
            predecessor=record_digest(previous),
            **(
                {"event_at": new_checkpoint_time, "received_at": ready.clock.at}
                if env.get("coherent_fixture")
                else {}
            ),
        )
        start = perf_counter_ns()
        result = ledger.observe_guardian(obs)
        elapsed = perf_counter_ns() - start
        if result.status == "committed":
            parts[i] = policy, reports, obs
        entries.append(
            {
                "stage": "guardian",
                "status": result.status,
                "reason": result.reason,
                "elapsed_ns": elapsed,
            }
        )
        if result.status == "committed" and env.get("coherent_fixture"):
            # Only future offers use this reviewed cut. Existing candidates are immutable.
            if ready.frame.facts.observed_at != new_checkpoint_time:
                frame = ready.frame.model_copy(
                    update={
                        "facts": ready.frame.facts.model_copy(
                            update={"observed_at": new_checkpoint_time, "known_at": ready.clock.at}
                        )
                    }
                )
                approval = env["review"](
                    ready,
                    frame,
                    f"benchmark-coherent-frame-{mark.observation.sequence}",
                    at=ready.clock.at,
                )
                start = perf_counter_ns()
                registration = ledger.register_frame(frame, approval, env["OWNER"])
                entries.append(
                    {
                        "stage": "frame",
                        "status": registration.status,
                        "reason": registration.reason,
                        "elapsed_ns": perf_counter_ns() - start,
                    }
                )
                if registration.status not in {"committed", "replayed"}:
                    return entries
                ready.frame = frame
            ready.request = ready.request.model_copy(
                update={
                    "snapshot": ready.request.snapshot.model_copy(
                        update={"observed_at": new_checkpoint_time}
                    )
                }
            )
    return entries


def prepare_maintenance(
    ledger: Any,
    items: list[Any],
    books: list[Any],
    parts: list[Any],
    env: dict[str, Any],
) -> list[tuple[Any, ...]]:
    # Generate identical evidence before either segmented or atomic publication.
    from trishul.risk_authority.checkpoints import advance

    at = ledger._clock.now_utc()
    evidence = []
    with ledger._connect() as db:
        db.execute("BEGIN")
        for ready, book, (_, pair, previous) in zip(items, books, parts, strict=True):
            event = env["FIXTURE"]["equity"](
                ready.enrollment.scope,
                ready.request.session,
                ready.checkpoint.latest.observation.sequence + 1,
                at,
                prior=ready.checkpoint.latest,
            )
            projected = ledger._projection(db, ready.enrollment, at)
            checkpoint = advance(projected[0], event, ready.checkpoint)
            feeds = tuple(
                f.model_copy(
                    update={
                        "sequence": f.sequence + 1,
                        "members": book,
                        "as_of": at,
                        "received_at": at,
                        "expires_at": at + timedelta(hours=1),
                    }
                )
                for f in pair
            )
            shadow = copy(ready)
            shadow.checkpoint = checkpoint
            observation = env["observation"](
                shadow,
                feeds,
                sequence=previous.sequence + 1,
                predecessor=record_digest(previous),
            ).model_copy(update={"event_at": at, "received_at": at})
            evidence.append((event, *feeds, observation))
    return evidence


def complete_maintenance(
    ledger: Any,
    items: list[Any],
    books: list[Any],
    parts: list[Any],
    env: dict[str, Any],
    writer: Any,
    local: Any,
    *,
    prepared: list[tuple[Any, ...]] | None = None,
) -> list[dict[str, Any]]:
    prepared_at = perf_counter_ns()
    evidence = (
        prepare_maintenance(ledger, items, books, parts, env) if prepared is None else prepared
    )
    preparation_ns = perf_counter_ns() - prepared_at
    rows = []

    def submit(
        label: str, action: Callable[[], LedgerResult], records: int, accounts: tuple[Any, ...]
    ) -> LedgerResult:
        metrics: Counter[str] = Counter()

        def measured() -> LedgerResult:
            local.metrics, local.lock_at = metrics, None
            try:
                return action()
            finally:
                local.metrics, local.lock_at = None, None

        note = writer._submit(measured, protective=False, timeout=5)
        rows.append(
            {
                "stage": label,
                "status": note.result.status,
                "reason": note.result.reason,
                "records": records,
                "queue_ns": note.queue_ns,
                "operation_ns": note.operation_ns,
                "sqlite": dict(metrics) if note.result.status != "unknown" else None,
            }
        )
        result: LedgerResult = note.result
        if result.status == "committed" and env.get("readiness_signal") is not None:
            for account in accounts:
                key = _account_key(account)
                mapping = ledger._account_portfolios((key,))
                if mapping is not None and mapping[0] is not None:
                    env["readiness_signal"].notify(key, mapping[0])
        return result

    if env["portfolio_publication"] == "atomic":
        submit(
            "portfolio",
            lambda: ledger.publish_complete_portfolio(tuple(evidence)),
            4 * len(evidence),
            tuple(event.session.account for event, *_ in evidence),
        )
    else:
        for event, registry, reconciliation, observation in evidence:
            accounts = (event.session.account,)
            submit("checkpoint", partial(ledger.append_equity, event), 1, accounts)
            for feed in (registry, reconciliation):
                submit("exposure", partial(ledger.observe_exposure, feed), 1, accounts)
            submit("guardian", partial(ledger.observe_guardian, observation), 1, accounts)

    if all(row["status"] in {"committed", "replayed"} for row in rows):
        for i, (ready, (_, registry, reconciliation, observation)) in enumerate(
            zip(items, evidence, strict=True)
        ):
            ready.checkpoint = ledger.checkpoint(ready.enrollment.scope)
            parts[i] = parts[i][0], (registry, reconciliation), observation
    return [{"stage": "assemble", "elapsed_ns": preparation_ns}, *rows]


def offered_eligible(ledger: Any, value: Any) -> bool:
    if ledger.compatibility(value).outcome not in {"accept", "resize"}:
        return False
    with ledger._connect() as connection:
        key = record_digest(value.request.session.account)
        row = connection.execute("SELECT portfolio_id FROM accounts WHERE id=?", (key,)).fetchone()
        if row is None:
            return False
        clear, _ = admission_guard(
            connection,
            key,
            row[0],
            value.request,
            value,
            ledger._clock.now_utc(),
        )
    return clear is not None


def exercise(
    ledger: Any,
    ready: list[Any],
    books: list[Any],
    initial: list[Any],
    env: dict[str, Any],
    trace: dict[str, Any],
    *,
    waves: int,
    path: Path,
    writer: str,
    traffic: str,
    maintenance: bool,
    profile: bool,
    workers: int | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    local = trace["LOCAL"]
    writer_api: Any = None
    original_write: Callable[[Any], LedgerResult] = ledger._write
    claims: dict[tuple[str, str], int] = {}
    claim_wall: dict[tuple[str, str], Any] = {}
    claims_lock = Lock()
    commit_times: dict[str, int] = {}
    batch_commit: list[int] = []
    claim_context = thread_local()
    batch_started = Event()
    prepared: Any = None
    owner: Any = None
    batch_metrics: dict[str, int] = {}
    writer_samples: list[dict[str, Any]] = []
    group_run = env.get("reserve_cohorts")
    readiness_run = env.get("readiness_wave")
    warm_owner = env.get("p77_warm_owner", False)
    shadow = env.get("shadow_replay")
    matched_offset = env.get("matched_offset_ns")
    group_blocked = False
    original_batch = ledger._write_batch if group_run is not None else None

    def batch_clock(operation: Any) -> list[LedgerResult]:
        assert original_batch is not None
        metrics: Counter[str] = Counter()
        local.metrics, local.lock_at, local.count_sql = metrics, None, True
        try:
            results: list[LedgerResult] = original_batch(operation)
            committed = perf_counter_ns()
        finally:
            local.metrics, local.lock_at, local.count_sql = None, None, False
        with claims_lock:
            for result in results:
                if result.status == "committed" and result.intent is not None:
                    commit_times[result.intent.intent_id] = committed
            writer_samples.append(
                {
                    "operation": "bounded_cohort",
                    "returned_ns": committed,
                    "outcomes": [(r.status, r.reason) for r in results],
                    **metrics,
                }
            )
        return results

    def claim_clock(operation: Any) -> LedgerResult:
        priority_batch = (
            writer == "prepared-priority" and "_commit_policy_batch" in operation.__qualname__
        )
        if priority_batch or (writer == "coordinated" and "_reserve" in operation.__qualname__):
            batch_started.set()
        if priority_batch:
            metrics: Counter[str] = Counter()
            local.metrics, local.lock_at = metrics, None
            try:
                result = original_write(operation)
                if result.status == "committed":
                    batch_commit.append(perf_counter_ns())
                return result
            finally:
                batch_metrics.update(metrics)
                local.metrics, local.lock_at = None, None
        if env.get("recorded_offers") is not None and getattr(local, "metrics", None) is None:
            metrics = Counter()
            local.metrics, local.lock_at, local.count_sql = metrics, None, True
            try:
                result = original_write(operation)
            finally:
                local.metrics, local.lock_at, local.count_sql = None, None, False
            with claims_lock:
                writer_samples.append(
                    {
                        "operation": operation.__qualname__,
                        "status": result.status,
                        "reason": result.reason,
                        **metrics,
                    }
                )
        else:
            result = original_write(operation)
        if result.status == "committed" and result.intent is not None:
            with claims_lock:
                commit_times[result.intent.intent_id] = perf_counter_ns()
        if result.status == "committed" and result.reason == "guardian_protection_claimed":
            identity = getattr(claim_context, "identity", None)
            if identity is not None:
                with claims_lock:
                    claims[identity] = perf_counter_ns()
                    claim_wall[identity] = ledger._clock.now_utc()
        return result

    ledger._write = claim_clock
    if original_batch is not None:
        ledger._write_batch = batch_clock
    if writer in {"priority", "prepared-priority", "coordinated"}:
        from trishul.risk_authority.priority_writer import PriorityGuardianWriter

        writer_type = env.get("p77_writer", PriorityGuardianWriter)
        writer_api = writer_type(ledger, regular=min(len(ready) + 2, 128), protective=2)
    if writer.startswith("prepared"):
        from trishul.risk_authority.prepared_accounts import PreparedAccounts

        prepared = PreparedAccounts(ledger)
    if writer == "coordinated":
        from trishul.risk_authority.continuous_state import ContinuousRisk

        owner = ContinuousRisk(ledger)
    try:
        for wave in range(waves):
            shadow_before = shadow.snapshot(ledger, f"before-{wave}") if shadow else None
            batch_started.clear()
            batch_metrics.clear()
            with claims_lock:
                commit_times.clear()
                claims.clear()
                claim_wall.clear()
                batch_commit.clear()
                writer_samples.clear()
            preparation: dict[str, Any] | None = None
            if warm_owner:
                assert owner is not None and readiness_run is not None
                warm_started = perf_counter_ns()
                refreshed = sum(owner.register(item.request.session.account) for item in ready)
                if env.get("p77_fused"):
                    ledger.prime(owner._states, ready)
                preparation = {
                    "before_signal_ns": perf_counter_ns() - warm_started,
                    "ready": refreshed,
                }
            evidence = None
            matched = None
            if matched_offset is not None:
                evidence = prepare_maintenance(ledger, ready[-1:], books[-1:], initial[-1:], env)
                matched = {
                    "maintenance_offset_ns": matched_offset,
                    "maintenance_payloads": [[record_digest(value) for value in evidence[0]]],
                }
            signal_started = perf_counter_ns()
            candidates = []
            cuts = []
            for i, (item, (_, pair, _)) in enumerate(zip(ready, initial, strict=True)):
                signal = item.request.signal.model_copy(
                    update={"signal_id": f"offline-perf-{wave}-{i}"}
                )
                req = item.request.model_copy(
                    update={
                        "signal": signal,
                        "intent_id": allocation_intent_id(signal, item.request.session.account),
                    }
                )
                candidates.append(
                    env["FIXTURE"]["admission"](item, pair).model_copy(update={"request": req})
                )
                if env.get("coherent_fixture") is not None:
                    cuts.append(
                        {
                            "checkpoint_at": item.checkpoint.latest.observation.event_at.isoformat(),
                            "exposure_at": [feed.as_of.isoformat() for feed in pair],
                            "snapshot_at": req.snapshot.observed_at.isoformat(),
                            "frame_at": item.frame.facts.observed_at.isoformat(),
                            "guardian_at": initial[i][2].event_at.isoformat(),
                        }
                    )
            eligible = (
                env["parallel_eligibility"](candidates)
                if warm_owner and env.get("parallel_eligibility") is not None
                else [offered_eligible(ledger, item) for item in candidates]
            )
            offer_preparation_ns = perf_counter_ns() - signal_started
            if matched is not None:
                matched["eligibility"] = eligible
            protection_sources = env.get("benchmark_auxiliary")
            if protection_sources is None:
                protection_sources = tuple(zip(ready[:1], books[:1], initial[:1], strict=True))
            protective = [
                (item, book, *protect_once(ledger, item, initial_state, book[0], env))
                for item, book, initial_state in protection_sources
                if wave == 0 and book
            ]
            if matched is not None:
                matched["protective_payloads"] = [
                    record_digest(action) for _, _, action, _ in protective
                ]
            if prepared is not None:
                warm_started = perf_counter_ns()
                refreshed = sum(
                    prepared.refresh(item.request.session.account) for item in candidates
                )
                preparation = {"refresh_ns": perf_counter_ns() - warm_started, "ready": refreshed}
            if owner is not None and not warm_owner:
                warm_started = perf_counter_ns()
                refreshed = sum(owner.register(item.request.session.account) for item in candidates)
                preparation = {"refresh_ns": perf_counter_ns() - warm_started, "ready": refreshed}
            trace_profile = cProfile.Profile() if profile and wave == 0 else None
            cpu = process_time_ns()
            start = perf_counter_ns()
            launched = Event()
            launch_at: list[int] = []

            def launch(
                gate: Event = launched,
                arrivals: list[int] = launch_at,
                offset: int | None = matched_offset,
            ) -> None:
                if offset is not None:
                    arrivals.append(perf_counter_ns())
                gate.set()

            signal_finished = Event()
            stop = Event()
            peaks = [0, 0, 0]

            def sample(
                stop: Event = stop,
                peaks: list[int] = peaks,
                database: Path = path,
            ) -> None:
                for target in (database, database.with_name(database.name + "-journal")):
                    if not target.exists():
                        continue
                while not stop.wait(0.005):
                    peaks[2] = max(peaks[2], trace["rss"]() or 0)
                    for index, p in enumerate(
                        (database, database.with_name(database.name + "-journal"))
                    ):
                        try:
                            peaks[index] = max(peaks[index], p.stat().st_size)
                        except FileNotFoundError:
                            pass

            sampler = Thread(target=sample)
            sampler.start()
            barrier = Barrier(len(candidates), timeout=20)
            try:

                def upkeep(
                    gate: Event = launched,
                    completed: Event = signal_finished,
                    arrivals: list[int] = launch_at,
                    offset: int | None = matched_offset,
                    fixed_evidence: list[tuple[Any, ...]] | None = evidence,
                ) -> dict[str, Any]:
                    if not gate.wait(20):
                        raise TimeoutError("Benchmark offers never launched")
                    began = perf_counter_ns()
                    report = []
                    updates = 0
                    scheduled = None
                    if offset is not None:
                        scheduled = arrivals[0] + offset
                        while (remaining := scheduled - perf_counter_ns()) > 0:
                            sleep(remaining / 1_000_000_000)
                        began = perf_counter_ns()
                        report.extend(
                            complete_maintenance(
                                ledger,
                                ready[-1:],
                                books[-1:],
                                initial[-1:],
                                env,
                                writer_api,
                                local,
                                prepared=fixed_evidence,
                            )
                        )
                        updates = 1
                    while (
                        scheduled is None
                        and updates < 1000
                        and perf_counter_ns() - began < 60_000_000_000
                    ):
                        if env.get("portfolio_publication"):
                            report.extend(
                                complete_maintenance(
                                    ledger, ready, books, initial, env, writer_api, local
                                )
                            )
                            updates += 1
                            break
                        update = maintain(ledger, ready, books, initial, env)
                        report.extend(update)
                        if env.get("readiness_signal") is not None and any(
                            stage["status"] == "committed" for stage in update
                        ):
                            key = _account_key(ready[-1].request.session.account)
                            mapping = ledger._account_portfolios((key,))
                            if mapping is not None and mapping[0] is not None:
                                env["readiness_signal"].notify(key, mapping[0])
                        updates += 1
                        if completed.is_set():
                            break
                    reported = perf_counter_ns()
                    if prepared is not None:
                        warmed = prepared.refresh(ready[-1].request.session.account)
                        report.append(
                            {
                                "stage": "refresh",
                                "ready": warmed,
                                "elapsed_ns": perf_counter_ns() - reported,
                            }
                        )
                    return {
                        "started_ns": began,
                        "ended_ns": perf_counter_ns(),
                        "updates": updates,
                        "scheduled_ns": scheduled,
                        "limit_reached": scheduled is None
                        and not env.get("portfolio_publication")
                        and not completed.is_set(),
                        "stages": report,
                    }

                def protection_task(
                    intended: Any,
                    gate: Event = launched,
                    api: Any = writer_api,
                ) -> dict[str, Any]:
                    gate.wait(20)
                    _, _, action, adapter = intended
                    if writer in {"prepared-priority", "coordinated"} and not batch_started.wait(
                        20
                    ):
                        return {
                            "status": "missing",
                            "reason": "batch_never_started",
                            "writer_deadline_missed": None,
                            "fixture_deadline_missed": None,
                            "protective_arrival_missed": True,
                        }
                    effects: list[int] = []
                    apply = adapter.apply

                    def measured_effect(*args: Any) -> Any:
                        receipt = apply(*args)
                        effects.append(perf_counter_ns())
                        return receipt

                    adapter.apply = measured_effect
                    begin = perf_counter_ns()
                    identity = (record_digest(action.session.account), action.request_id)

                    def protect_action() -> LedgerResult:
                        claim_context.identity = identity
                        try:
                            result: LedgerResult = ledger.step_protection(
                                action.session, action.request_id, adapter
                            )
                            return result
                        finally:
                            del claim_context.identity

                    if api is not None:
                        note = api._submit(protect_action, protective=True, timeout=5)
                        outcome = {
                            "status": note.result.status,
                            "reason": note.result.reason,
                            "queue_ns": note.queue_ns,
                            "operation_ns": note.operation_ns,
                            "elapsed_ns": perf_counter_ns() - begin,
                        }
                    else:
                        outcome = timed(protect_action, local)
                    with claims_lock:
                        claimed = claims.get(identity)
                        claim_at = claim_wall.get(identity)
                    outcome["fixture_expires_at"] = action.expires_at.isoformat()
                    outcome["fixture_claim_at"] = claim_at.isoformat() if claim_at else None
                    outcome["fixture_deadline_missed"] = (
                        claim_at if claim_at is not None else ledger._clock.now_utc()
                    ) >= action.expires_at
                    if api is not None:
                        writer_ns = (note.queue_ns or 0) + (note.operation_ns or 0)
                        outcome["writer_deadline_missed"] = (
                            outcome["reason"]
                            in {
                                "priority_queued_expired",
                                "priority_started_result_unknown",
                            }
                            or writer_ns >= 5_000_000_000
                        )
                    else:
                        outcome["writer_deadline_missed"] = None
                    outcome["protective_arrival_missed"] = False
                    if claimed is not None:
                        outcome["durable_claim_ns"] = claimed - begin
                        if group_run is not None:
                            outcome["durable_claim_at_ns"] = claimed
                    if effects:
                        outcome["fake_effect_ns"] = effects[-1] - begin
                    outcome["fake_effect_calls"] = len(effects)
                    return outcome

                with ThreadPoolExecutor(max_workers=3) as background:
                    monitoring = background.submit(upkeep) if maintenance else None
                    protective_tasks = [
                        background.submit(protection_task, intended) for intended in protective
                    ]
                    if (
                        group_run is not None
                        or readiness_run is not None
                        or writer in {"batch", "prepared-priority"}
                        or (writer == "coordinated" and traffic == "burst")
                    ):
                        # Offer N actual callers together before one collective allocation.
                        def arrive(gate: Barrier = barrier) -> int:
                            offered = perf_counter_ns()
                            gate.wait()
                            return offered

                        with ThreadPoolExecutor(max_workers=len(candidates)) as clients:
                            offered = list(clients.map(lambda _: arrive(), candidates))
                        launch()
                        events: list[Any] = []
                        event_ends: list[int | None] = []
                        event_queues: list[int | None] = []
                        event_operations: list[int | None] = []

                        def batch(
                            candidates: tuple[Any, ...] = tuple(candidates),
                            events: list[Any] = events,
                            event_ends: list[int | None] = event_ends,
                            event_queues: list[int | None] = event_queues,
                            event_operations: list[int | None] = event_operations,
                            started_ns: int = min(offered),
                            preparation: dict[str, Any] | None = preparation,
                        ) -> LedgerResult:
                            nonlocal group_blocked
                            if readiness_run is not None:
                                batch_started.set()
                                if group_blocked:
                                    from trishul.risk_authority.priority_writer import QueuedOutcome

                                    notes = tuple(
                                        QueuedOutcome(
                                            LedgerResult(
                                                "busy", "benchmark_reconciliation_required"
                                            ),
                                            None,
                                            None,
                                        )
                                        for _ in candidates
                                    )
                                    details: list[dict[str, Any]] = [{} for _ in candidates]
                                else:
                                    notes, details = readiness_run(
                                        ledger,
                                        writer_api,
                                        candidates,
                                        wait_seconds=5,
                                        started_ns=started_ns,
                                        **({"warm": owner._states} if warm_owner else {}),
                                    )
                                    group_blocked = any(
                                        item.result.status == "unknown" for item in notes
                                    )
                                assert preparation is not None
                                preparation["readiness"] = details
                                group = tuple(item.result for item in notes)
                                event_ends.extend(
                                    item.completed_ns or perf_counter_ns() for item in notes
                                )
                                event_queues.extend(item.queue_ns for item in notes)
                                event_operations.extend(item.operation_ns for item in notes)
                            elif group_run is not None:
                                batch_started.set()
                                if group_blocked:
                                    group = (
                                        LedgerResult("busy", "benchmark_reconciliation_required"),
                                    ) * len(candidates)
                                else:
                                    notes = group_run(
                                        ledger, writer_api, candidates, env["group_cap"]
                                    )
                                    group = tuple(item.result for item in notes)
                                    group_blocked = any(item.status == "unknown" for item in group)
                                    event_ends.extend(item.completed_ns for item in notes)
                                    event_queues.extend(item.queue_ns for item in notes)
                                    event_operations.extend(item.operation_ns for item in notes)
                            elif owner is not None:
                                notes = writer_api.reserve_wave(owner, candidates, timeout=5)
                                group = tuple(item.result for item in notes)
                                event_ends.extend(item.completed_ns for item in notes)
                                event_queues.extend(item.queue_ns for item in notes)
                                event_operations.extend(item.operation_ns for item in notes)
                            elif prepared is not None:
                                started = perf_counter_ns()
                                handle = prepared.prepare(candidates)
                                assert preparation is not None
                                preparation["signal_checks_ns"] = perf_counter_ns() - started
                                note = writer_api.reserve_batch(handle, timeout=60)
                                preparation["queue_ns"] = note.queue_ns
                                preparation["writer_operation_ns"] = note.operation_ns
                                group = note.results
                            else:
                                group = (
                                    ledger.reserve_policy_batch(tuple(candidates))
                                    if workers is None
                                    else ledger.reserve_policy_batch(
                                        tuple(candidates), preflight_workers=workers
                                    )
                                )
                            events.extend(group)
                            return LedgerResult("committed", "batch_returned")

                        batch_trace = timed(batch, local, trace_profile)
                        rows = [
                            {
                                "status": result.status,
                                "reason": result.reason,
                                "queue_ns": event_queues[index] if event_queues else None,
                                "writer_operation_ns": (
                                    event_operations[index] if event_operations else None
                                ),
                                "offer": when,
                                "end": event_ends[index] or batch_trace["end"]
                                if event_ends
                                else batch_trace["end"],
                                "elapsed_ns": (
                                    event_ends[index] or batch_trace["end"]
                                    if event_ends
                                    else batch_trace["end"]
                                )
                                - when,
                            }
                            for index, (when, result) in enumerate(
                                zip(offered, events, strict=True)
                            )
                        ]
                    else:
                        batch_trace = None

                        def dispatch(
                            pair: tuple[int, Any],
                            gate: Barrier = barrier,
                            start_workers: Callable[[], None] = launch,
                            cp: Any = trace_profile,
                            api: Any = writer_api,
                        ) -> dict[str, Any]:
                            idx, item = pair
                            offered_at = perf_counter_ns()
                            if traffic == "burst":
                                gate.wait()
                            start_workers()
                            if api is not None:
                                note = (
                                    api.reserve_wave(owner, (item,), timeout=5)[0]
                                    if owner is not None
                                    else api.reserve(item, timeout=5)
                                )
                                end = perf_counter_ns()
                                return {
                                    "status": note.result.status,
                                    "reason": note.result.reason,
                                    "queue_ns": note.queue_ns,
                                    "writer_operation_ns": note.operation_ns,
                                    "offer": offered_at,
                                    "end": end,
                                    "elapsed_ns": end - offered_at,
                                }
                            result = timed(
                                lambda: (
                                    ledger.reserve_policy(item)
                                    if prepared is None
                                    else prepared.reserve(item)
                                ),
                                local,
                                cp if idx == 0 else None,
                            )
                            result["offer"] = offered_at
                            result["elapsed_ns"] = result["end"] - offered_at
                            return result

                        indexed = tuple(enumerate(candidates))
                        if traffic == "burst":
                            with ThreadPoolExecutor(max_workers=len(candidates)) as clients:
                                rows = list(clients.map(dispatch, indexed))
                        else:
                            rows = [dispatch(pair) for pair in indexed]
                    signal_finished.set()
                    monitor = monitoring.result() if monitoring else None
                    protected = [task.result() for task in protective_tasks]
            finally:
                stop.set()
                sampler.join()
            for index, (row, decision, candidate) in enumerate(
                zip(rows, eligible, candidates, strict=True)
            ):
                row["eligible_before_offer"] = decision
                if cuts:
                    row["evidence_cut"] = cuts[index]
                    row["intent_id"] = candidate.request.intent_id
                    row["admission_digest"] = record_digest(candidate)
                if "recorded_offers" in env:
                    env["recorded_offers"].append((candidate.request, row))
                if row["status"] == "committed":
                    with claims_lock:
                        committed_at = commit_times.get(candidate.request.intent_id)
                        if committed_at is None and batch_commit:
                            committed_at = batch_commit[0]
                    if committed_at is not None:
                        row["durable_commit_ns"] = committed_at
                        row["offer_to_commit_ns"] = committed_at - row["offer"]
                        row["signal_to_commit_ns"] = committed_at - signal_started
            if matched is not None:
                matched["offer_payloads"] = [row["admission_digest"] for row in rows]
                if env.get("capture_matched_payloads"):
                    assert evidence is not None
                    matched["maintenance_inputs"] = [
                        [value.model_dump(mode="json") for value in evidence[0]]
                    ]
                    matched["protective_inputs"] = [
                        action.model_dump(mode="json") for _, _, action, _ in protective
                    ]
            durable = [row["durable_commit_ns"] for row in rows if "durable_commit_ns" in row]
            complete_signal_commit_ns = (
                max(durable) - signal_started if len(durable) == len(rows) else None
            )
            trace_calls = []
            if trace_profile is not None and trace_profile.getstats():
                stats = vars(pstats.Stats(trace_profile))["stats"]
                trace_calls = [
                    (Path(file).name, name, timing[1], timing[2], timing[3])
                    for (file, _, name), timing in sorted(
                        stats.items(), key=lambda row: row[1][3], reverse=True
                    )[:160]
                ]
            reconciled = [
                reconcile_fixture(ledger, item, action, adapter, book, env)
                for item, book, action, adapter in protective
            ]
            out.append(
                {
                    "calls": rows,
                    "batch_sql": batch_trace,
                    "priority_batch_sql": dict(batch_metrics),
                    "writer_samples": list(writer_samples),
                    "protective": protected[0] if protected else None,
                    "protections": protected,
                    "protective_reconciliation": reconciled[0] if reconciled else None,
                    "protection_reconciliations": reconciled,
                    "maintenance": monitor,
                    "signal_ns": max(r["end"] for r in rows) - min(r["offer"] for r in rows),
                    "signal_started_ns": signal_started,
                    "complete_signal_commit_ns": complete_signal_commit_ns,
                    "window_ns": perf_counter_ns() - start,
                    "cpu_ns": process_time_ns() - cpu,
                    "peaks": peaks,
                    "profile": trace_calls,
                    "preparation": preparation,
                    "offer_preparation_ns": offer_preparation_ns,
                    "matched_inputs": matched,
                }
            )
            if shadow is not None:
                shadow_after = shadow.snapshot(ledger, f"after-{wave}")
                for candidate, item, (_, pair, _), row in zip(
                    candidates, ready, initial, rows, strict=True
                ):
                    successor = env["FIXTURE"]["admission"](item, pair).model_copy(
                        update={
                            "request": candidate.request.model_copy(
                                update={"snapshot": item.request.snapshot}
                            )
                        }
                    )
                    shadow.samples.append((shadow_before, shadow_after, candidate, successor, row))
    finally:
        ledger._write = original_write
        if original_batch is not None:
            ledger._write_batch = original_batch
        if writer_api is not None:
            assert writer_api.close(timeout=5)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument(
        "--accounts", type=int, choices=COUNTS, nargs="+", default=[1, 5, 8, 10, 25, 32, 50, 100]
    )
    parser.add_argument("--positions", type=int, choices=(0, 20, 100), default=0)
    parser.add_argument("--shared", action="store_true")
    parser.add_argument("--mode", choices=("manual", "automatic", "hybrid"), default="manual")
    parser.add_argument("--news", action="store_true")
    parser.add_argument(
        "--writer",
        choices=("direct", "batch", "priority", "prepared", "prepared-priority", "coordinated"),
        default="batch",
    )
    parser.add_argument("--traffic", choices=("burst", "normal"), default="burst")
    parser.add_argument("--waves", type=int, choices=range(1, 21), default=1)
    parser.add_argument("--repetitions", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--workers", type=int, choices=range(1, 9))
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--quiet-evidence", action="store_true")
    args = parser.parse_args()
    if args.writer in {"batch", "prepared-priority"} and args.traffic == "normal":
        parser.error("batch is a simultaneous fan-out")
    trace = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
    sqlite3.connect = trace["connector"]
    print(
        json.dumps(
            {
                "revision": args.revision,
                "python": platform.python_version(),
                "system": platform.platform(),
                "sqlite": sqlite3.sqlite_version,
                "configuration": vars(args),
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="trishul-p75-") as scratch:
        root = Path(scratch)
        for n in args.accounts:
            original = root / f"seed-{n}.sqlite"
            parent, items, books, initial, env = seed(
                original, n, args.positions, args.shared, args.mode, args.news
            )
            fixture_at = parent._clock.now_utc()
            for repetition in range(1, args.repetitions + 1):
                parent._clock.at = fixture_at
                trial = root / f"run-{n}-{repetition}.sqlite"
                shutil.copyfile(original, trial)
                ledger = GuardianLedger(trial, parent._clock, parent.trust)
                waves = exercise(
                    ledger,
                    [copy(x) for x in items],
                    books,
                    list(initial),
                    env,
                    trace,
                    waves=args.waves,
                    path=trial,
                    writer=args.writer,
                    traffic=args.traffic,
                    maintenance=not args.quiet_evidence,
                    profile=args.profile and repetition == 1,
                    workers=args.workers,
                )
                trace["check_liabilities"](ledger)
                start = perf_counter_ns()
                reloaded = GuardianLedger(trial, parent._clock, parent.trust)
                assert all(
                    reloaded.guardian_state(x.request.session)
                    == ledger.guardian_state(x.request.session)
                    for x in items
                )
                print(
                    json.dumps(
                        {
                            "accounts": n,
                            "repetition": repetition,
                            "waves": waves,
                            "reopen_ns": perf_counter_ns() - start,
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    main()
