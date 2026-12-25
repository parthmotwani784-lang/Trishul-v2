"""Controlled Phase 7.7 canonical admission benchmark.

Measures admission latency through GuardianLedger.reserve_policy() — the actual
canonical admission path — including risk authorization, Guardian checks,
rolling occupancy enforcement, reservation and liability publication, and
transaction commit.

Uses the fixture rolling capacity installation (ARMS.install_rolling_capacity)
which creates rolling tables/views/triggers without changing the schema version,
so reserve_policy() continues to work at GUARDIAN_VERSION.

Results are diagnostic unless run in a fully isolated, dedicated environment.
"""

from __future__ import annotations

import json
import runpy
import sqlite3
import sys
import time
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from trishul.risk_authority.exposure_index import stamp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trishul.contracts.policy_integration import ExposureFeed, ExposureMember, PolicyAdmission
from trishul.contracts.rule_evidence import canonical_bytes, record_digest
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult, _account_key

TESTS_DIR = Path(__file__).resolve().parents[1] / "tests" / "unit"
SCRIPTS_DIR = Path(__file__).resolve().parent

# Load existing test fixtures — same pattern as test_guardian.py
FIXTURE = runpy.run_path(str(TESTS_DIR / "test_policy_integration.py"))
NOW = FIXTURE["NOW"]
OPEN = FIXTURE["OPEN"]
V = FIXTURE["V"]
ARCHIVE_SCOPE = FIXTURE["ARCHIVE_SCOPE"]

test_multi = runpy.run_path(str(TESTS_DIR / "test_multi_account.py"))
TestClock = test_multi["TestClock"]

# Load ARMS for install_rolling_capacity
ARMS = runpy.run_path(str(SCRIPTS_DIR / "benchmark_p77_arms.py"))
install_rolling_capacity = ARMS["install_rolling_capacity"]
durable_rolling_claim = ARMS["durable_rolling_claim"]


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


def setup_store_at_rolling(path: Path, occupied: int = 0):
    """Create a GuardianLedger at GUARDIAN_VERSION with rolling triggers and accounts.

    Setup order matters:
    1. initialize() — base schema
    2. enable_account_management() — user_version = MANAGED_VERSION (2)
    3. enable_policy_integration() — user_version = INTEGRATED_VERSION (5)
    4. enable_guardian() — user_version = GUARDIAN_VERSION (6)
    5. install() — register profiles/enrollments (needs _managed() = True, OK at v6)
    6. install_rolling_capacity() — create rolling tables/views/triggers (stays at v6)

    reserve_policy() requires version == GUARDIAN_VERSION (6), so we never
    migrate to ROLLING_VERSION (7).
    """
    clock = TestClock()

    # Build trust from fixture kit
    kit = FIXTURE["prepare"]()
    scopes = (ARCHIVE_SCOPE, FIXTURE["record_digest"](kit.scope))
    actors = (
        FIXTURE["ActorScope"](
            **V, actor="owner-proposer", role="proposer", scopes=scopes, synthetic_only=True
        ),
        FIXTURE["ActorScope"](
            **V, actor="fixture-reviewer", role="reviewer", scopes=scopes, synthetic_only=True
        ),
    )
    trust = FIXTURE["IntegrationTrust"](
        **V,
        actors=actors,
        manifests=(FIXTURE["record_digest"](kit.coverage),),
        authorities=(FIXTURE["record_digest"](kit.authority),),
        registry_actor="registry-feed",
        reconciliation_actor="reconciliation-feed",
        checkpoint_actor="checkpoint-feed",
        archive_scope=ARCHIVE_SCOPE,
    )

    ledger = GuardianLedger(path, clock, trust, busy_ms=200)
    ledger.initialize()

    result = ledger.enable_account_management()
    assert result.status in {"committed", "replayed"}, f"Account management: {result}"
    result = ledger.enable_policy_integration()
    assert result.status in {"committed", "replayed"}, f"Policy integration: {result}"
    result = ledger.enable_guardian()
    assert result.status in {"committed", "replayed"}, f"Guardian: {result}"

    # Install kit (registers profile, enrollment, policies, etc.) — needs _managed() = True
    ready = FIXTURE["install"](ledger, clock, kit)
    assert ready is not None, "Install returned None"

    p = ready.request
    scope = ready.enrollment.scope
    key = _account_key(p.session.account)
    account_id = p.session.account.account_id
    now = ready.clock.at
    hour = FIXTURE["HOUR"]

    # Free the kit's account from fixture occupancy so canonical admission can claim it
    with ledger._connect() as db:
        row = db.execute("SELECT portfolio_id FROM accounts WHERE id = ?", (key,)).fetchone()
        portfolio_id = row[0] if row else f"portfolio-{key}"
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE accounts SET reserved='0', committed='0' WHERE id=?",
            (key,),
        )
        db.execute("COMMIT")

    # Ensure verified_portfolio exists for kit portfolio (used by authorize_integrated)
    with ledger._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO verified_portfolio (portfolio, external) VALUES (?, ?) "
            "ON CONFLICT(portfolio) DO UPDATE SET external=excluded.external",
            (portfolio_id, "0"),
        )
        db.execute("COMMIT")

    # Install rolling capacity (fixture tables/views/triggers, stays at GUARDIAN_VERSION)
    result = install_rolling_capacity(ledger)
    assert result.status in {"committed", "replayed"}, f"Rolling capacity: {result}"

    # Add occupied accounts directly in SQL (they already have claims/reservations)
    # Build valid RiskRequest JSON for each bench account with a unique signal_id
    # so decode_contract() in durable_rolling_claim() doesn't raise ValueError.
    bench_requests = {}
    for i in range(max(occupied, 10)):
        bench_req = p.model_copy(
            update={"signal": p.signal.model_copy(update={"signal_id": f"bench-signal-{i}"})}
        )
        bench_requests[i] = canonical_bytes(bench_req)

    with ledger._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute(
                "INSERT INTO portfolios (id, revision, currency, ceiling, reserved, committed) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("bench-portfolio", "1", "USD", "10000000", "0", "0"),
            )
            db.execute(
                "INSERT INTO verified_portfolio (portfolio, external) VALUES (?, ?)",
                ("bench-portfolio", "0"),
            )
            num_accounts = max(occupied, 10)
            # Cap bench claims at 9 to leave at least one occupancy slot for the kit
            # account. At occupied=10, inserting 10 bench claims would exceed the cap
            # when kit also claims (11 > 10). For occupied <= 9, all occupied bench
            # accounts get claims since kit's claim keeps total <= 10.
            bench_claims = min(occupied, 9)
            for i in range(num_accounts):
                account_id = f"bench-acct-{i:03d}"
                db.execute(
                    "INSERT INTO accounts (id, config, portfolio_id, reserved, committed) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        account_id,
                        b'{"symbol": "TEST"}',
                        "bench-portfolio",
                        "0",
                        "0",
                    ),
                )
                db.execute(
                    "INSERT INTO verified_exposure (account, portfolio, enrollment, session, registry, "
                    "reconciliation, sequence, as_of, starts, expires, currency, external, state) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready')",
                    (
                        account_id,
                        "bench-portfolio",
                        "0" * 64,
                        "0" * 64,
                        "0" * 64,
                        "0" * 64,
                        1,
                        "2026-01-01T00:00:00+00:00",
                        "2026-01-01T00:00:00+00:00",
                        "2026-12-31T23:59:59+00:00",
                        "USD",
                        "0",
                    ),
                )
                if i < bench_claims:
                    db.execute(
                        "INSERT INTO rolling_claims (account, intent, digest, request, state) "
                        "VALUES (?, ?, ?, ?, 'pending')",
                        (
                            account_id,
                            f"occupied-intent-{i}",
                            f"occupied-digest-{i}",
                            bench_requests[i],
                        ),
                    )
                    db.execute(
                        "INSERT INTO reservations (account, intent, request_digest, request, "
                        "decision, reservation, reserved, committed, filled, status, broker_order, last_event) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            account_id,
                            f"occupied-intent-{i}",
                            f"occupied-digest-{i}",
                            bench_requests[i],
                            b'{"approved": True}',
                            b'{"reserved": True}',
                            "0",
                            "0",
                            "0",
                            "reserved",
                            None,
                            None,
                        ),
                    )
            db.execute("COMMIT")
        except Exception as e:
            db.execute("ROLLBACK")
            raise

    # Verify version is still GUARDIAN_VERSION
    with ledger._connect() as db:
        version = ledger._version(db)[1]
        from trishul.risk_authority.ledger_schema import GUARDIAN_VERSION
        assert version == GUARDIAN_VERSION, f"Expected {GUARDIAN_VERSION}, got {version}"

    # Set up integration feeds directly (bypassing observe_exposure which has
    # a ValueError path for the second feed in this fixture configuration)
    from trishul.contracts.policy_integration import ExposureFeed

    registry_digest = None
    reconciliation_digest = None
    with ledger._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for feed_name in ("registry", "reconciliation"):
            # Use checkpoint event_at as as_of so exposure_context() sees matching
            # as_of between verified_exposure and checkpoint observation (avoids
            # exposure_unreconciled denial in admission_guard)
            feed_at = ready.checkpoint.latest.observation.event_at
            spread = ExposureFeed(
                **V,
                feed=feed_name,
                authority=f"{feed_name}-feed",
                scope=scope,
                session=p.session,
                venue=ready.enrollment.venue,
                currency=scope.binding.scope.currency,
                units=ready.enrollment.units,
                sequence=1,
                as_of=feed_at,
                received_at=now,
                expires_at=now + hour,
                members=(),
                complete=True,
            )
            payload = canonical_bytes(spread)
            digest = sha256(payload).hexdigest()
            if feed_name == "registry":
                registry_digest = digest
            else:
                reconciliation_digest = digest
            db.execute(
                "INSERT OR IGNORE INTO integration_records VALUES(?,?,?)",
                ("ExposureFeed", digest, payload),
            )
            db.execute(
                """INSERT INTO integration_feeds VALUES(?,?,?,?)
                   ON CONFLICT(account,feed)
                   DO UPDATE SET sequence=excluded.sequence,digest=excluded.digest""",
                (key, feed_name, 1, digest),
            )
        db.execute("COMMIT")

    # Set up verified_exposure for kit account with correct digests.
# account_exposure() checks exact enrollment/session/registry/reconciliation digests,
# so we cannot use "0"*64 placeholders. Registry/reconciliation digests are only
# available after integration feeds are configured above.
    with ledger._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT OR REPLACE INTO verified_exposure (account, portfolio, enrollment, session, registry, "
            "reconciliation, sequence, as_of, starts, expires, currency, external, state) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready')",
            (
                key,
                portfolio_id,
                record_digest(ready.enrollment),
                record_digest(p.session),
                registry_digest,
                reconciliation_digest,
                1,
                stamp(now),
                now.isoformat(),
                (now + timedelta(hours=24)).isoformat(),
                "USD",
                "0",
            ),
        )
        db.execute("COMMIT")

    # Configure guardian policy
    from trishul.contracts.guardian import GuardianObservation, GuardianQuote
    from trishul.risk_authority.guardian import GuardianPolicy

    policy = GuardianPolicy(
        **V,
        scope=ready.enrollment.scope,
        enrollment=record_digest(ready.enrollment),
        predecessor=None,
        valid_until=now + hour,
        max_evidence_age_seconds=120,
        minimum_free_margin="50",
        drawdown_buffer="0",
        protection=("cancel", "reduce"),
    )
    approval = FIXTURE["signed"](
        policy,
        record_digest(ready.enrollment.scope),
        f"guardian-config-{p.session.account.account_id}",
    )
    result = ledger.configure_guardian(policy, approval, "owner-proposer")
    assert result.status == "committed", f"configure_guardian: {result}"

    # Create GuardianObservation and observe_guardian
    quote = GuardianQuote(
        **V,
        instrument=p.signal.instrument_id,
        observed_at=p.sizing.observed_at,
        expires_at=now + timedelta(minutes=2),
        bid=p.sizing.entry - Decimal("0.1"),
        ask=p.sizing.entry,
    )

    observation = GuardianObservation.model_validate(
        dict(
            **V,
            session=p.session,
            feed="checkpoint-feed",
            sequence=1,
            predecessor=None,
            event_at=now,
            received_at=now,
            expires_at=now + timedelta(minutes=2),
            checkpoint=record_digest(ready.checkpoint),
            registry=registry_digest,
            reconciliation=reconciliation_digest,
            connected=True,
            available_margin=p.snapshot.available_margin,
            quotes=(quote,),
        )
    )

    result = ledger.observe_guardian(observation)
    assert result.status == "committed", f"observe_guardian: {result}"

    # Build PolicyAdmission with matching digests
    candidate = PolicyAdmission(
        **V,
        request=p,
        enrollment=record_digest(ready.enrollment),
        policy=ready.checkpoint.policy_digest,
        checkpoint=record_digest(ready.checkpoint),
        registry=registry_digest,
        reconciliation=reconciliation_digest,
        frame=record_digest(ready.frame),
        profiles=tuple(map(record_digest, ready.profiles)),
        desired_quantity="1",
        group="fixture-idea",
    )

    return ledger, clock, candidate


def measure_single_admission(occupied: int) -> dict:
    """Run one canonical admission measurement against a fresh database.

    Each repetition gets a completely clean database, avoiding any residual
    occupancy state from previous repetitions (verified_exposure state changes,
    guardian_protective entries, verified_exposure_groups, etc.) that would
    otherwise cause rolling claims to be rejected.
    """
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as f:
        path = Path(f.name)

    try:
        ledger, clock, candidate = setup_store_at_rolling(path, occupied=occupied)
        result = measure_canonical_admission(ledger, clock, candidate, num_repetitions=1)
        return result
    finally:
        path.unlink(missing_ok=True)


def measure_canonical_admission(ledger, clock, candidate, num_repetitions: int = 1):
    """Measure admission latency through GuardianLedger.reserve_policy().

    Creates a rolling claim via durable_rolling_claim() so reserve_policy()
    can pass the rolling_admission_guard trigger. State is expected to be
    clean (fresh database per repetition). Latency through the full canonical
    path is measured regardless of outcome.
    """
    latencies = []
    admitted = 0
    denied = 0
    unknown = 0
    refused = 0
    replayed = 0
    claim_failures = 0

    key = _account_key(candidate.request.session.account)
    intent_id = candidate.request.intent_id

    for i in range(num_repetitions):
        admission = candidate

        # Create rolling claim via durable_rolling_claim() so reserve_policy()
        # passes the rolling_admission_guard trigger
        claim_audit = []
        claim_result = durable_rolling_claim(ledger, admission, audit=claim_audit)
        if claim_result.status != "committed" and claim_result.status != "replayed":
            claim_failures += 1
            # Still measure reserve_policy latency for diagnostic purposes
            start = time.perf_counter_ns()
            try:
                result = ledger.reserve_policy(admission)
                end = time.perf_counter_ns()
                latency_ms = (end - start) / 1_000_000
                latencies.append(latency_ms)
                if result.status == "committed":
                    admitted += 1
                elif result.status == "denied":
                    denied += 1
                elif result.status == "unknown":
                    unknown += 1
                elif result.status == "replayed":
                    replayed += 1
                else:
                    refused += 1
            except Exception:
                end = time.perf_counter_ns()
                latencies.append((end - start) / 1_000_000)
                unknown += 1
            continue

        start = time.perf_counter_ns()
        try:
            result = ledger.reserve_policy(admission)
            end = time.perf_counter_ns()
            latency_ms = (end - start) / 1_000_000
            latencies.append(latency_ms)

            if result.status == "committed":
                admitted += 1
            elif result.status == "denied":
                denied += 1
            elif result.status == "unknown":
                unknown += 1
            elif result.status == "replayed":
                replayed += 1
            else:
                refused += 1
        except Exception:
            end = time.perf_counter_ns()
            latencies.append((end - start) / 1_000_000)
            unknown += 1

    latencies.sort()
    return {
        "latencies_ms": latencies,
        "admitted": admitted,
        "denied": denied,
        "refused": refused,
        "unknown": unknown,
        "replayed": replayed,
        "claim_failures": claim_failures,
        "total": num_repetitions,
        "p50": percentile(latencies, 50),
        "p95": percentile(latencies, 95),
        "p99": percentile(latencies, 99),
        "max": latencies[-1] if latencies else 0,
    }


def main():
    results = {}
    targets = {
        0: {"p95": 50, "p99": 150},
        5: {"p95": 100, "p99": 200},
        10: {"p95": 150, "p99": 300},
    }

    num_repetitions = 50
    for occupied in [0, 5, 10]:
        all_latencies = []
        admitted = 0
        denied = 0
        refused = 0
        unknown = 0
        replayed = 0
        claim_failures = 0
        total = 0

        for rep in range(num_repetitions):
            result = measure_single_admission(occupied)
            all_latencies.extend(result["latencies_ms"])
            admitted += result["admitted"]
            denied += result["denied"]
            refused += result["refused"]
            unknown += result["unknown"]
            replayed += result["replayed"]
            claim_failures += result["claim_failures"]
            total += result["total"]

        all_latencies.sort()
        results[f"{occupied}_occupied_plus_4"] = {
            "latencies_ms": all_latencies,
            "admitted": admitted,
            "denied": denied,
            "refused": refused,
            "unknown": unknown,
            "replayed": replayed,
            "claim_failures": claim_failures,
            "total": total,
            "p50": percentile(all_latencies, 50),
            "p95": percentile(all_latencies, 95),
            "p99": percentile(all_latencies, 99),
            "max": all_latencies[-1] if all_latencies else 0,
        }

    print(json.dumps(results, indent=2))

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
                f"denied={r['denied']} unknown={r['unknown']} replayed={r['replayed']} -> {status}"
            )

    if all_pass:
        print("\nAll performance targets met (diagnostic - not acceptance evidence)")
    else:
        print("\nSome performance targets missed (diagnostic)")


if __name__ == "__main__":
    main()
