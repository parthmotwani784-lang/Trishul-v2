"""Verify Phase 7.7 causes using the existing synthetic benchmark fixtures."""
# ruff: noqa: E402 -- benchmark the selected checkout, not a previously installed wheel.

import argparse
import cProfile
import hashlib
import json
import platform
import runpy
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from threading import Event
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from trishul.contracts.rule_evidence import record_digest
from trishul.risk_authority.continuous_state import ContinuousRisk
from trishul.risk_authority.exposure_index import versions
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_store import admission_guard
from trishul.risk_authority.ledger import _account_key
from trishul.risk_authority.prepared_accounts import PreparedAccounts

BENCH = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
TRACE = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
IO = runpy.run_path(str(ROOT / "scripts/benchmark_p77_cell.py"))["process_io"]
HISTORICAL = "6581aa83aa3e36f9b396f3eecbf216e427fff76c"


def seed(path, count, shared):
    ledger, items, books, parts, env = BENCH["seed"](path, count, 0, shared, "manual", False)
    offers = make_offers(items, parts, env)
    assert all(BENCH["offered_eligible"](ledger, offer) for offer in offers)
    return ledger, items, books, parts, env, offers


def make_offers(items, parts, env):
    return tuple(
        env["FIXTURE"]["admission"](item, pair)
        for item, (_, pair, _) in zip(items, parts, strict=True)
    )


def state(ledger, cache, offer):
    account = offer.request.session.account
    key = _account_key(account)
    with ledger._connect() as db:
        db.execute("BEGIN")
        (portfolio,) = db.execute("SELECT portfolio_id FROM accounts WHERE id=?", (key,)).fetchone()
        clearance, reason = admission_guard(
            db, key, portfolio, offer.request, offer, ledger._clock.now_utc()
        )
        (exposure,) = db.execute(
            "SELECT state FROM verified_exposure WHERE account=?", (key,)
        ).fetchone()
        return {
            "current_cache": cache.current(account) is not None,
            "version": versions(db, key, portfolio),
            "guardian_head": ledger._guardian_head(db, key),
            "guard": "clear" if clearance is not None else reason,
            "exposure": exposure,
        }


def outcome(result):
    return [result.status, result.reason]


def domain_trial(path, shared, scenario):
    ledger, items, books, parts, env, offers = seed(path, 5, shared)
    cache = PreparedAccounts(ledger)
    assert all(cache.refresh(offer.request.session.account) for offer in offers)
    before = [state(ledger, cache, offer) for offer in offers]
    assert all(row["current_cache"] and row["guard"] == "clear" for row in before)
    # The existing maintenance driver targets the final account.

    def maintain():
        return BENCH["maintain"](ledger, items, books, parts, env)

    after_peer = stages = commits = during = None

    if scenario in {"peer", "overlap"}:
        if scenario == "peer":
            first = cache.reserve_independent(offers[:1])
        else:
            # Hold maintenance between checkpoint publication and the first exposure feed.
            # The peer attempts admission while this incomplete evidence cut is visible.
            checkpoint_visible, release = Event(), Event()
            observe = ledger.observe_exposure

            def exposure(feed):
                checkpoint_visible.set()
                if not release.wait(5):
                    raise TimeoutError("Peer did not finish in the checkpoint gap")
                return observe(feed)

            with patch.object(ledger, "observe_exposure", exposure), ThreadPoolExecutor(1) as pool:
                task = pool.submit(maintain)
                try:
                    assert checkpoint_visible.wait(5)
                    during = [state(ledger, cache, offer) for offer in offers]
                    first = cache.reserve_independent(offers[:1])
                finally:
                    release.set()
                stages = task.result()
        after_peer = [state(ledger, cache, offer) for offer in offers]
        second = cache.reserve_independent(offers[1:2])
        commits = [outcome(row) for row in (*first, *second)]
        if scenario == "peer":
            assert all(row[0] == "committed" for row in commits), commits
            assert all(
                a["guardian_head"] == b["guardian_head"]
                and b["guard"] == "clear"
                and b["exposure"] == "ready"
                and b["current_cache"] == (not shared)
                for a, b in zip(before[1:], after_peer[1:], strict=True)
            ), after_peer
        elif not shared:
            assert first[0].status == "committed", first[0]
    else:
        stages = maintain()

    after = [state(ledger, cache, offer) for offer in offers]
    maintained = None
    if stages is not None:
        assert [row["stage"] for row in stages] == [
            "checkpoint",
            "exposure",
            "exposure",
            "guardian",
        ], stages
        assert all(row["status"] == "committed" for row in stages), stages
        fresh = make_offers(items, parts, env)[-1]
        assert after[-1]["guard"] == "guardian_evidence_changed", after
        assert not after[-1]["current_cache"]
        assert cache.refresh(fresh.request.session.account)
        assert state(ledger, cache, fresh)["guard"] == "clear"
        maintained = outcome(cache.reserve_independent((offers[-1],))[0])
        if not shared and scenario == "maintenance":
            assert after[:-1] == before[:-1], (before, after)
    TRACE["check_liabilities"](ledger)
    return {
        "shared": shared,
        "scenario": scenario,
        "before": before,
        "checkpoint_gap": during,
        "after_peer": after_peer,
        "after": after,
        "peer_outcomes": commits,
        "maintenance": stages,
        "maintained_original_outcome": maintained,
    }


def clock_trial(path, maintain, seconds):
    ledger, items, books, parts, env, offers = seed(path, 1, False)
    item = items[0]
    ledger._clock.at += timedelta(seconds=seconds)
    stages = maintain(ledger, items, books, parts, env)
    (fresh,) = make_offers(items, parts, env)
    checkpoint = item.checkpoint.latest.observation.event_at
    pair_time = parts[0][1][0].as_of
    cache = PreparedAccounts(ledger)

    # Evaluate each offer against an isolated copy of the maintained store.
    def copy_store(label):
        counterfactual = path.with_suffix(f".{label}.db")
        with ledger._connect() as source, closing(sqlite3.connect(counterfactual)) as target:
            source.backup(target)
        return GuardianLedger(counterfactual, ledger._clock, ledger.trust)

    aligned_ledger = copy_store("snapshot")
    coherent_ledger = copy_store("coherent")
    aligned_request = fresh.request.model_copy(
        update={
            "snapshot": fresh.request.snapshot.model_copy(update={"observed_at": checkpoint}),
        }
    )
    aligned = fresh.model_copy(update={"request": aligned_request})
    frame = item.frame.model_copy(
        update={
            "facts": item.frame.facts.model_copy(
                update={"observed_at": checkpoint, "known_at": checkpoint}
            ),
        }
    )
    approval = env["FIXTURE"]["signed"](
        frame, record_digest(item.enrollment.scope), "coherent-fixture-frame", at=checkpoint
    )
    registered = coherent_ledger.register_frame(frame, approval, "owner-proposer")
    assert registered.status in {"committed", "replayed"}, registered
    coherent = aligned.model_copy(update={"frame": record_digest(frame)})
    return {
        "checkpoint_time": checkpoint.isoformat(),
        "exposure_time": pair_time.isoformat(),
        "original_snapshot_time": offers[0].request.snapshot.observed_at.isoformat(),
        "synchronized": checkpoint == pair_time,
        "maintenance": stages,
        "original_state": state(ledger, cache, offers[0]),
        "fresh_state": state(ledger, cache, fresh),
        "fresh_outcome": outcome(ledger.reserve_policy(fresh)),
        "aligned_snapshot_outcome": outcome(aligned_ledger.reserve_policy(aligned)),
        "coherent_outcome": outcome(coherent_ledger.reserve_policy(coherent)),
    }


def clock_experiments(root):
    file = "scripts/benchmark_integrated_guardian.py"
    legacy_text = subprocess.check_output(["git", "show", f"{HISTORICAL}:{file}"], cwd=ROOT)
    legacy = root / "legacy_maintenance.py"
    legacy.write_bytes(legacy_text)
    historical_maintain = runpy.run_path(str(legacy))["maintain"]
    paired = []
    for trial in range(3):
        for seconds in (0, 2):
            vintage = clock_trial(root / f"old-{trial}-{seconds}.db", historical_maintain, seconds)
            current = clock_trial(root / f"now-{trial}-{seconds}.db", BENCH["maintain"], seconds)
            assert vintage["synchronized"] == (seconds == 0), vintage
            assert current["synchronized"], current
            assert current["fresh_state"]["guard"] == "clear", current
            assert current["coherent_outcome"][0] == "committed", current
            assert current["aligned_snapshot_outcome"][1] == (
                "unverified_operational_evidence" if seconds else "reserved"
            ), current
            assert current["fresh_outcome"][1] == (
                "checkpoint_not_current" if seconds else "reserved"
            ), current
            if seconds:
                assert vintage["fresh_state"]["guard"] == "guardian_hold", vintage
                assert vintage["maintenance"][-1]["reason"] == "checkpoint_or_policy_unverified", (
                    vintage
                )
            paired.append(
                {
                    "trial": trial,
                    "elapsed_fixture_seconds": seconds,
                    "historical_maintenance": vintage,
                    "current_maintenance": current,
                }
            )
    return paired


def cache_experiment(path):
    ledger, _, _, _, _, (offer,) = seed(path, 1, False)
    cache = PreparedAccounts(ledger)
    account = offer.request.session.account
    assert cache.refresh(account)
    rows = []
    for repetition in range(10):
        before = perf_counter_ns()
        current = cache.current(account)
        checked_ns = perf_counter_ns() - before
        assert current is not None
        before = perf_counter_ns()
        assert cache.refresh(account)
        rebuilt = cache.current(account)
        rebuilt_ns = perf_counter_ns() - before
        assert rebuilt == current
        rows.append(
            {
                "repetition": repetition + 1,
                "check_ns": checked_ns,
                "rebuild_and_check_ns": rebuilt_ns,
            }
        )
    return rows


def transaction_trial(path, count, grouped, shared, *, condition="clean", group_limit=None):
    ledger, items, books, parts, env, offers = seed(path, count, shared)
    cache = PreparedAccounts(ledger)
    owner = ContinuousRisk(ledger)
    for offer in offers:
        account = offer.request.session.account
        assert cache.refresh(account) if grouped else owner.register(account)
    sql = Counter()
    metrics = Counter()

    def connect(*args, **kwargs):
        db = TRACE["connector"](*args, **kwargs)
        db.set_trace_callback(lambda stmt: sql.update([stmt.split()[0].upper()]))
        return db

    if group_limit is not None:

        def action():
            return ledger.reserve_policy_batch(
                offers, preflight_workers=1, max_group_size=group_limit
            )
    elif grouped:
        batch = cache.prepare(offers)
        if condition == "maintenance":
            BENCH["maintain"](ledger, items, books, parts, env)
        action = batch.commit
    else:

        def action():
            return owner.reserve(offers)

    profiler = cProfile.Profile(timer=perf_counter_ns, timeunit=1e-9)
    initial_io = IO()
    with patch.object(sqlite3, "connect", connect):
        local = TRACE["LOCAL"]
        local.metrics, local.lock_at = metrics, None
        start = perf_counter_ns()
        try:
            results = profiler.runcall(action)
        finally:
            elapsed = perf_counter_ns() - start
            local.metrics, local.lock_at = None, None
    end_io = IO()
    profiler.create_stats()
    rows = [
        {
            "file": Path(file).name,
            "line": line,
            "function": name,
            "calls": nc,
            "primitive_calls": cc,
            "self_ms": tt * 1000,
            "inclusive_ms": ct * 1000,
        }
        for (file, line, name), (cc, nc, tt, ct, _) in profiler.stats.items()
    ]
    rows.sort(key=lambda row: (-row["inclusive_ms"], row["file"], row["line"], row["function"]))
    commits = sum(row.status == "committed" for row in results)
    if condition == "clean" and (not shared or not grouped):
        assert commits == count, [outcome(row) for row in results]
    assert len(results) == count
    assert metrics["write_transactions"] == (1 if grouped else count), metrics
    assert sql["COMMIT"] == metrics["write_transactions"] and not sql["SAVEPOINT"], sql
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    TRACE["check_liabilities"](reopened)
    for offer, result in zip(offers, results, strict=True):
        assert reopened.reconcile(offer.request).status == (
            "replayed" if result.status == "committed" else "absent"
        )
    with ledger._connect() as db:
        journal = db.execute("PRAGMA journal_mode").fetchone()[0]
        synchronous = db.execute("PRAGMA synchronous").fetchone()[0]
    return {
        "accounts": count,
        "grouped": grouped,
        "shared": shared,
        "condition": condition,
        "requested_max_group_size": group_limit,
        "outcomes": [outcome(row) for row in results],
        "elapsed_ns": elapsed,
        "sql": dict(sql),
        "writer": dict(metrics),
        "journal_mode": journal,
        "synchronous": synchronous,
        "process_io": {key: end_io[key] - v for key, v in initial_io.items()},
        "profile": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if sys.version_info[:3] != (3, 14, 11) or not sys._is_gil_enabled():
        parser.error("Use the pinned standard CPython 3.14.11 environment")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory(prefix="trishul-p77-probes-") as temporary:
        root = Path(temporary)
        results = {
            "classification": "diagnostic",
            "checkout_head": head,
            "system": platform.platform(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "historical_maintenance_source": HISTORICAL,
            "domains": [
                domain_trial(root / f"{scenario}-{shared}.db", shared, scenario)
                for scenario in ("peer", "maintenance", "overlap")
                for shared in (False, True)
            ],
            "driver_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "clocks": clock_experiments(root),
            "stable_cache": cache_experiment(root / "cache.db"),
            "transactions": [
                transaction_trial(
                    root / f"tx-{index}.db", count, grouped, shared, condition=condition
                )
                for index, (count, grouped, shared, condition) in enumerate(
                    (
                        (1, False, False, "clean"),
                        (5, False, False, "clean"),
                        (5, True, False, "clean"),
                        (5, False, True, "clean"),
                        (5, True, True, "clean"),
                        (5, True, False, "maintenance"),
                        (5, True, True, "maintenance"),
                    )
                )
            ]
            + [
                transaction_trial(root / "bounded.db", 5, True, True, group_limit=2),
            ],
        }
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
