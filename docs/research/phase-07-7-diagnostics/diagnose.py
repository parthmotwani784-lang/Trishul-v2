"""Offline, copied-store probes. Run with the window interpreter and two clean worktrees."""

# ruff: noqa: E402 -- verify and select the pinned source before importing trishul.
import argparse
import cProfile
import hashlib
import json
import platform
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import timedelta
from pathlib import Path
from threading import Event
from time import perf_counter, sleep

parser = argparse.ArgumentParser()
for option in ("candidate", "fixture", "archive", "out"):
    parser.add_argument("--" + option, type=Path, required=True)
parser.add_argument("--cost-revision", help="Run only the cost probe on this clean commit and consolidated fixtures.")
args = parser.parse_args()
candidate = args.candidate.resolve()
fixture = args.fixture.resolve()


def revision(root):
    assert not subprocess.check_output(["git", "-C", str(root), "status", "--porcelain"])
    return subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()


if args.cost_revision:
    assert revision(candidate) == args.cost_revision
    assert revision(fixture) == "eb60f493d304a03419e8dfd3364adc8162a50f59"
else:
    assert revision(candidate) == "6581aa83aa3e36f9b396f3eecbf216e427fff76c"
    assert revision(fixture) == "e3514c79cfa668af520a775876745d43460fc594"
assert (
    hashlib.file_digest(args.archive.open("rb"), "sha256").hexdigest()
    == "c53356314341e7507b697f13efeb56fe2bf3e8fabe35fcc1a992a101a23a2e31"
)
sys.path.insert(0, str(candidate / "src"))
from trishul.risk_authority.continuous_state import ContinuousRisk
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_store import admission_guard
from trishul.risk_authority.ledger import _account_key
from trishul.risk_authority.prepared_accounts import PreparedAccounts
from trishul.risk_authority.priority_writer import PriorityGuardianWriter

bench = runpy.run_path(str(candidate / "scripts/benchmark_integrated_guardian.py"))
bench["seed"].__globals__["ROOT"] = fixture
check = runpy.run_path(str(candidate / "scripts/benchmark_risk_storage.py"))["check_liabilities"]


def census():
    offers, stages = Counter(), Counter()
    cells = 0
    with tarfile.open(args.archive, "r:gz") as archive:
        for member in archive:
            if "-p77-attempt-" not in member.name or not member.name.endswith(".jsonl"):
                continue
            with archive.extractfile(member) as stream:
                header = json.loads(next(stream))
                if header["accounts"] != 1 or header["workload"] != "matrix":
                    continue
                cells += 1
                for line in stream:
                    for i, wave in enumerate(json.loads(line)["waves"]):
                        (row,) = wave["calls"]
                        key = f"wave{i + 1} eligible={row['eligible_before_offer']} {row['status']} {row['reason']}"
                        offers[key] += 1
                        for step in wave["maintenance"]["stages"]:
                            stages[f"{step['stage']} {step['status']} {step['reason']}"] += 1
    return dict(cells=cells, offers=offers, maintenance=stages)


def p0(root):
    ledger, items, books, parts, env = bench["seed"](root / "one.db", 1, 0, False, "manual", False)
    (item,) = items
    original = env["FIXTURE"]["admission"](item, parts[0][1])
    owner = ContinuousRisk(ledger)
    account = item.request.session.account
    assert owner.register(account)
    events = []

    def snapshot(stage):
        with ledger._connect() as db:
            key = _account_key(account)
            (portfolio,) = db.execute(
                "SELECT portfolio_id FROM accounts WHERE id=?", (key,)
            ).fetchone()
            clear, reason = admission_guard(
                db, key, portfolio, original.request, original, item.clock.at
            )
        events.append(
            dict(
                stage=stage,
                cached_current=owner.snapshot(account) is not None,
                compatibility=ledger.compatibility(original).outcome,
                guard="clear" if clear else reason,
            )
        )

    snapshot("offered")
    for method in ("append_equity", "observe_exposure", "observe_guardian"):
        operation = getattr(ledger, method)

        def observed(value, op=operation, name=method):
            result = op(value)
            snapshot(name + " " + result.reason)
            return result

        setattr(ledger, method, observed)
    maintenance = bench["maintain"](ledger, items, books, parts, env)
    current = env["FIXTURE"]["admission"](item, parts[0][1])
    changed = [
        name
        for name in type(original).model_fields
        if getattr(original, name) != getattr(current, name)
    ]
    # Independent counterfactuals on identical maintained stores, no retry.
    outcomes = {}
    for label, admission in (("original", original), ("fresh", current)):
        db = root / (label + ".db")
        shutil.copyfile(root / "one.db", db)
        branch = GuardianLedger(db, ledger._clock, ledger.trust)
        actor = ContinuousRisk(branch)
        actor.register(account)
        (outcome,) = actor.reserve((admission,))
        check(branch)
        outcomes[label] = [outcome.status, outcome.reason]
    # Wave one reconciles two auxiliary receipts, advancing the shared clock twice.
    item.clock.at += timedelta(seconds=2)
    later = bench["maintain"](ledger, items, books, parts, env)
    return dict(
        events=events,
        maintenance=maintenance,
        changed_fields=changed,
        outcomes=outcomes,
        after_clock_advance=later,
        checkpoint_time=item.checkpoint.latest.observation.event_at.isoformat(),
        exposure_time=parts[0][1][0].as_of.isoformat(),
        snapshot_time=item.request.snapshot.observed_at.isoformat(),
    )


def costs(root):
    ledger, items, books, parts, env = bench["seed"](root / "cost.db", 1, 0, False, "manual", False)
    admission = env["FIXTURE"]["admission"](items[0], parts[0][1])
    owner = ContinuousRisk(ledger)
    sql = Counter()
    original = sqlite3.connect

    def connect(*args, **kwargs):
        db = original(*args, **kwargs)
        db.set_trace_callback(lambda stmt: sql.update([stmt.lstrip().split()[0].upper()]))
        return db

    sqlite3.connect = connect
    rows = {}
    try:

        def stale():
            other = admission
            from trishul.risk_authority.eligibility import allocation_intent_id

            signal = other.request.signal.model_copy(update={"signal_id": "offline-stale"})
            request = other.request.model_copy(
                update={
                    "signal": signal,
                    "intent_id": allocation_intent_id(signal, other.request.session.account),
                }
            )
            return owner.reserve((other.model_copy(update={"request": request}),))

        for label, action in (
            ("register", lambda: owner.register(admission.request.session.account)),
            ("reserve", lambda: owner.reserve((admission,))),
            ("stale", stale),
        ):
            if label == "stale":
                bench["maintain"](ledger, items, books, parts, env)
            sql.clear()
            profiler = cProfile.Profile()
            outcome = profiler.runcall(action)
            if label == "reserve":
                assert outcome[0].status == "committed"
            elif label == "stale":
                assert outcome[0].status in {"busy", "denied"}
            else:
                assert outcome
            profiler.create_stats()
            names = {
                "_prepare_account",
                "_ready_current",
                "_projection",
                "_enrollment",
                "record_digest",
                "model_validate",
                "model_validate_json",
                "model_dump",
                "model_dump_json",
                "dumps",
                "_account_portfolios",
                "_budget_rows",
                "_refresh",
                "_prepare_from_account",
                "decode_contract",
                "_commit_authorization",
                "get",
                "record",
            }
            calls = {
                f"{Path(path).name}:{name}": {
                    "calls": v[1],
                    "self_ms": round(v[2] * 1000, 3),
                    "inclusive_ms": round(v[3] * 1000, 3),
                }
                for (path, _, name), v in profiler.stats.items()
                if name in names and path != "~"
            }
            rows[label] = dict(
                sql=dict(sql),
                profile=calls,
                reason="registered" if label == "register" else outcome[0].reason,
            )
    finally:
        sqlite3.connect = original
    check(ledger)
    return rows


def groups(root):
    parent, items, books, parts, env = bench["seed"](
        root / "seed.db", 5, 0, True, "manual", False, auxiliary=True
    )
    seed_time = parent._clock.at

    def trial(rep, mode):
        parent._clock.at = seed_time
        path = root / f"{rep}-{mode}.db"
        shutil.copyfile(root / "seed.db", path)
        ledger = GuardianLedger(path, parent._clock, parent.trust)
        ready = [copy(i) for i in items]
        state = list(parts)
        admissions = tuple(
            env["FIXTURE"]["admission"](i, p[1]) for i, p in zip(ready, state, strict=True)
        )
        owner = ContinuousRisk(ledger) if mode == "individual" else PreparedAccounts(ledger)
        for a in admissions:
            fn = owner.register if mode == "individual" else owner.refresh
            assert fn(a.request.session.account)
        aux, book, initial = env["benchmark_auxiliary"][0]
        protect, adapter = bench["protect_once"](ledger, aux, initial, book[0], env)
        writer = PriorityGuardianWriter(ledger, regular=8, protective=2)
        start = perf_counter()
        entered = Event()
        original_write = ledger._write

        def mark(op):
            if "_reserve" in op.__qualname__ or "_commit_policy_batch" in op.__qualname__:
                entered.set()
            return original_write(op)

        ledger._write = mark

        def upkeep():
            rows = []
            for offset in (0, 0.1):
                sleep(max(0, start + offset - perf_counter()))
                began = perf_counter()
                future = feed.submit(update)
                rows.append((offset, began, future))
            return [
                dict(target_ms=o * 1000, offered_ms=(t - start) * 1000, **f.result())
                for o, t, f in rows
            ]

        def update():
            began = perf_counter()
            steps = bench["maintain"](ledger, ready, books, state, env)
            return dict(started_ms=(began - start) * 1000, steps=steps)

        def protection():
            assert entered.wait(8)
            return writer.protect(protect.session, protect.request_id, adapter, timeout=5)

        try:
            with ThreadPoolExecutor(1) as feed, ThreadPoolExecutor(2) as pool:
                updates = pool.submit(upkeep) if rep < 3 else None
                protective = pool.submit(protection)
                if mode == "individual":
                    results = [
                        row.result for row in writer.reserve_wave(owner, admissions, timeout=5)
                    ]
                else:
                    results = writer.reserve_batch(owner.prepare(admissions), timeout=5).results
                end = perf_counter()
                note = protective.result()
                maintenance = updates.result() if updates else []
        finally:
            assert writer.close(timeout=5)
        reconciled = bench["reconcile_fixture"](ledger, copy(aux), protect, adapter, book, env)
        assert note.result.status == "committed" and reconciled["status"] == "committed"
        assert all(r.status in {"committed", "denied", "busy"} for r in results)
        check(GuardianLedger(path, parent._clock, parent.trust))
        return dict(
            rep=rep + 1,
            mode=mode,
            wall_ms=(end - start) * 1000,
            outcomes=[[r.status, r.reason] for r in results],
            maintenance=maintenance,
            protection_queue_ms=note.queue_ns / 1e6,
            protection=note.result.reason,
            reconciliation=reconciled,
        )

    output = []
    for rep in range(4):
        for mode in ("individual", "group5") if rep % 2 == 0 else ("group5", "individual"):
            output.append(trial(rep, mode))
    return output


def recovery(root):
    ledger, items, books, parts, env = bench["seed"](
        root / "recovery.db", 1, 1, False, "manual", False
    )
    (item,) = items
    action, adapter = bench["protect_once"](ledger, item, parts[0], books[0][0], env)
    assert ledger.step_protection(action.session, action.request_id, adapter).status == "committed"
    start = ledger._clock.at
    outcomes = {}
    for seconds in (119, 120, 121):
        path = root / f"resolution-{seconds}.db"
        shutil.copyfile(root / "recovery.db", path)
        reopened = GuardianLedger(path, ledger._clock, ledger.trust)
        ledger._clock.at = start + timedelta(seconds=seconds - 1)
        outcomes[seconds] = bench["reconcile_fixture"](
            reopened, copy(item), action, adapter, books[0], env
        )
        with reopened._connect() as db:
            outcomes[seconds]["durable_status"] = db.execute(
                "SELECT status FROM guardian_protective"
            ).fetchone()[0]
        check(reopened)
    assert [r["durable_status"] for r in outcomes.values()] == ["reconciled", "applied", "applied"]
    return outcomes


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    if args.cost_revision:
        args.out.write_text(json.dumps(costs(root), indent=2) + chr(10), encoding="utf-8")
        sys.exit(0)
    data = dict(
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        census=census(),
        lifecycle=p0(root),
        costs=costs(root),
        groups=groups(root),
        recovery=recovery(root),
    )
    args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
