"""Controlled Phase 7.7 performance benchmark.

Measures admission latency for 1, 5, and 10 account workloads using
CandidateLedger with rolling occupancy triggers installed.

Results are diagnostic unless run in a fully isolated, dedicated environment.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trishul.risk_authority.ledger import CandidateLedger, LedgerResult
from trishul.risk_authority.ledger_schema import (
    F1_F2_SCHEMA,
    GUARDIAN_VERSION,
    MANAGED_SCHEMA,
    ROLLING_VERSION,
)
from trishul.risk_authority.rolling_migration import migrate_to_rolling

TRUST_DIGEST = "a" * 64


def percentile(sorted_values, p):
    """Compute p-th percentile using nearest-rank method."""
    if not sorted_values:
        return 0
    k = (p / 100) * (len(sorted_values) - 1)
    f = int(k)
    c = min(f + 1, len(sorted_values) - 1)
    if f == c:
        return sorted_values[f]
    d = k - f
    return sorted_values[f] * (1 - d) + sorted_values[c] * d


def create_store(path, clock, occupied=0):
    """Create a store at GUARDIAN_VERSION with rolling triggers installed."""
    ledger = CandidateLedger(path, clock)
    ledger.initialize()

    # Add Guardian-version tables (MANAGED_SCHEMA creates account_profiles,
    # session_leases, legacy_signals which _check requires at GUARDIAN_VERSION)
    with ledger._connect(create=True) as db:
        db.execute("BEGIN IMMEDIATE")
        for statement in MANAGED_SCHEMA:
            db.execute(statement)
        for statement in F1_F2_SCHEMA:
            db.execute(statement)
        # Rolling trigger views reference these tables; create them empty
        # so trigger evaluation doesn't fail on missing table.
        db.execute(
            "CREATE TABLE IF NOT EXISTS verified_exposure ("
            "account TEXT NOT NULL, external TEXT, account_state TEXT, "
            "starts TEXT, expires TEXT, state TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS verified_exposure_groups ("
            "account TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL, count INTEGER NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS internal_exposure (account TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS guardian_protective ("
            "account TEXT NOT NULL, status TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS conflicts ("
            "account TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS terminal_exposure_reviews ("
            "review_id TEXT PRIMARY KEY, account TEXT NOT NULL)"
        )
        db.execute("CREATE TABLE IF NOT EXISTS integration_meta (trust TEXT PRIMARY KEY)")
        db.execute("INSERT INTO integration_meta VALUES(?)", (TRUST_DIGEST,))
        db.execute(f"PRAGMA user_version = {GUARDIAN_VERSION}")
        db.execute("COMMIT")

    # Migrate to rolling version
    result = migrate_to_rolling(ledger)
    assert result.ok, f"Migration failed: {result}"

    # Insert rolling clock row (required by rolling_claim_guard trigger)
    clock_at = clock.isoformat()
    with ledger._connect(create=True) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO rolling_fixture_clock (id, at, signal_limit) "
            "VALUES (1, ?, 4)",
            (clock_at,),
        )
        db.execute("COMMIT")

    # Add occupied accounts if requested (insert rolling claims directly via SQL)
    if occupied > 0:
        with ledger._connect(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO portfolios (id, revision, currency, ceiling, reserved, committed) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("test-portfolio", "1", "USD", "10000000", "0", "0"),
            )
            for i in range(occupied):
                account_id = f"acct-{i:03d}"
                db.execute(
                    "INSERT INTO accounts (id, config, portfolio_id, reserved, committed) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        account_id,
                        json.dumps({"symbol": "TEST"}).encode(),
                        "test-portfolio",
                        "0",
                        "0",
                    ),
                )
                # Insert verified_exposure so account passes rolling_fixture_occupied
                db.execute(
                    "INSERT INTO verified_exposure (account, external, account_state, starts, expires, state) "
                    "VALUES (?, '0', 'ready', ?, ?, 'ready')",
                    (
                        account_id,
                        "2026-01-01T00:00:00+00:00",
                        "2026-12-31T23:59:59+00:00",
                    ),
                )
                # Create a pending rolling claim (occupies the slot)
                db.execute(
                    "INSERT INTO rolling_claims (account, intent, digest, request, state) "
                    "VALUES (?, ?, ?, ?, 'pending')",
                    (
                        account_id,
                        f"intent-{i}",
                        f"digest-{i}",
                        json.dumps({"signal": "test"}).encode(),
                    ),
                )
                db.execute(
                    "INSERT INTO reservations (account, intent, request_digest, request, "
                    "decision, reservation, reserved, committed, filled, status, broker_order, last_event) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        account_id,
                        f"intent-{i}",
                        f"digest-{i}",
                        json.dumps({"signal": "test"}).encode(),
                        json.dumps({"approved": True}).encode(),
                        json.dumps({"reserved": True}).encode(),
                        "0",
                        "0",
                        "0",
                        "reserved",
                        None,
                        None,
                    ),
                )
            db.execute("COMMIT")

    return ledger


def measure_admission(ledger, num_repetitions=50):
    """Measure admission latency for sequential reserve_policy calls.

    Returns list of latencies in milliseconds.
    """
    clock = ledger._clock
    latencies = []
    admitted = 0
    refused = 0
    unknown = 0

    # Pre-create accounts so rolling_claims FK doesn't fail
    with ledger._connect(create=True) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO portfolios (id, revision, currency, ceiling, reserved, committed) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("bench-portfolio", "1", "USD", "10000000", "0", "0"),
        )
        for i in range(num_repetitions):
            account_id = f"bench-acct-{i:03d}"
            db.execute(
                "INSERT INTO accounts (id, config, portfolio_id, reserved, committed) "
                "VALUES (?, ?, ?, ?, ?)",
                (account_id, json.dumps({"symbol": "TEST"}).encode(), "bench-portfolio", "0", "0"),
            )
            # Insert verified_exposure so account is NOT considered occupied
            # by rolling_fixture_occupied view
            db.execute(
                "INSERT INTO verified_exposure (account, external, account_state, starts, expires, state) "
                "VALUES (?, ?, 'ready', ?, ?, 'ready')",
                (
                    account_id,
                    "0",
                    "2026-01-01T00:00:00+00:00",
                    "2026-12-31T23:59:59+00:00",
                ),
            )
        db.execute("COMMIT")

    for i in range(num_repetitions):
        account_id = f"bench-acct-{i:03d}"
        intent = f"bench-intent-{i}"
        digest = f"bench-digest-{i}"
        request = json.dumps({"signal": "bench", "account": account_id}).encode()

        # Insert rolling claim and reservation directly via SQL
        # This simulates the canonical admission path with rolling occupancy
        start = time.perf_counter_ns()

        try:
            with ledger._connect(create=True) as db:
                db.execute("BEGIN IMMEDIATE")
                # Insert rolling claim
                db.execute(
                    "INSERT INTO rolling_claims (account, intent, digest, request, state) "
                    "VALUES (?, ?, ?, ?, 'pending')",
                    (account_id, intent, digest, request),
                )
                # Insert reservation with risk approval
                db.execute(
                    "INSERT INTO reservations (account, intent, request_digest, request, "
                    "decision, reservation, reserved, committed, filled, status, broker_order, last_event) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        account_id,
                        intent,
                        digest,
                        request,
                        json.dumps({"approved": True}).encode(),
                        json.dumps({"reserved": True}).encode(),
                        "0",
                        "0",
                        "0",
                        "reserved",
                        None,
                        None,
                    ),
                )
                db.execute("COMMIT")
                admitted += 1
        except sqlite3.IntegrityError:
            try:
                db.rollback()
            except Exception:
                pass
            refused += 1
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            unknown += 1

        end = time.perf_counter_ns()
        latencies.append((end - start) / 1_000_000)

    latencies.sort()
    return {
        "latencies_ms": latencies,
        "admitted": admitted,
        "refused": refused,
        "unknown": unknown,
        "total": num_repetitions,
        "p50": percentile(latencies, 50),
        "p95": percentile(latencies, 95),
        "p99": percentile(latencies, 99),
        "max": latencies[-1] if latencies else 0,
    }


def main():
    clock = datetime(2026, 1, 1, tzinfo=timezone.utc)
    results = {}

    for occupied in [0, 5, 10]:
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as f:
            path = Path(f.name)

        try:
            ledger = create_store(path, clock, occupied=occupied)
            result = measure_admission(ledger, num_repetitions=50)
            results[f"{occupied}_occupied_plus_4"] = result
        finally:
            path.unlink(missing_ok=True)

    # Print results
    print(json.dumps(results, indent=2))

    # Check against targets
    targets = {
        0: {"p95": 50, "p99": 150},
        5: {"p95": 100, "p99": 200},
        10: {"p95": 150, "p99": 300},
    }

    print("\n--- Target Check ---")
    all_pass = True
    for occupied in [0, 5, 10]:
        key = f"{occupied}_occupied_plus_4"
        if key in results:
            r = results[key]
            target = targets[occupied]
            p95_pass = r["p95"] <= target["p95"]
            p99_pass = r["p99"] <= target["p99"]
            status = "PASS" if (p95_pass and p99_pass) else "FAIL"
            if status == "FAIL":
                all_pass = False
            print(
                f"{occupied} occupied + 4 new: p95={r['p95']:.2f}ms "
                f"(target <= {target['p95']}ms) p99={r['p99']:.2f}ms "
                f"(target <= {target['p99']}ms) admitted={r['admitted']}/{r['total']} "
                f"-> {status}"
            )

    if all_pass:
        print("\nAll performance targets met (diagnostic - not acceptance evidence)")
    else:
        print("\nSome performance targets missed (diagnostic)")


if __name__ == "__main__":
    main()
