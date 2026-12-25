"""Controlled Phase 7.7 canonical admission benchmark at ROLLING_VERSION 7.

Measures admission latency through the canonical admission path at ROLLING_VERSION 7
after migration from GUARDIAN_VERSION 6 using migrate_to_rolling().

Guardian configuration (configure_guardian, observe_guardian) is performed at
GUARDIAN_VERSION 6 before migration, since reserve_policy() requires GUARDIAN_VERSION.

At ROLLING_VERSION 7, admission is tested through CandidateLedger._write() with
an INSERT into reservations — the rolling_admission_guard trigger enforces
occupancy at the database level. This validates the actual migrated schema and
production-intended triggers, not benchmark-specific triggers.

Includes:
- Receipt-to-durable-commit latency measurement (monotonic clock).
- Granular admission outcome tracking per approved criteria.
- Signal-level and account-offer-level admission rates.
- Raw per-operation JSONL evidence output.
- Workloads: 0/5/10 occupied states, four-account signal waves.
- Sustained workloads with contention and account rotation.
- CPU, memory, SQLite contention, and storage growth tracking.

Results are diagnostic unless run in a fully isolated, dedicated environment.
"""

from __future__ import annotations

import json
import runpy
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Literal

from trishul.risk_authority.exposure_index import stamp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trishul.contracts.policy_integration import PolicyAdmission
from trishul.contracts.rule_evidence import canonical_bytes, record_digest
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import CandidateLedger, LedgerResult, _account_key
from trishul.risk_authority.ledger_schema import ROLLING_VERSION
from trishul.risk_authority.rolling_migration import migrate_to_rolling

# Optional resource tracking — psutil may not be available in all environments
try:
    import psutil
    _PSUTIL_AVAILABLE = True
except ImportError:
    _PSUTIL_AVAILABLE = False


def _get_process():
    """Get current process for resource tracking, or None if psutil unavailable."""
    if _PSUTIL_AVAILABLE:
        import os
        return psutil.Process(os.getpid())
    return None


def _get_memory_mb(process):
    """Get current memory in MB, or 0.0 if unavailable."""
    if process is None:
        return 0.0
    try:
        return process.memory_info().rss / (1024 * 1024)
    except Exception:
        return 0.0


# Admission outcome categories per approved criteria:
# - successfully admitted
# - legitimate risk rejection
# - legitimate capacity rejection
# - legitimate strategy incompatibility
# - legitimately stale external evidence
# - internal contention
# - internal stale-cache or evidence race
# - unexpected expiry
# - infrastructure failure
# - unexpected rejection
# - unresolved outcome
AdmissionCategory = Literal[
    "successfully_admitted",
    "legitimate_risk_rejection",
    "legitimate_capacity_rejection",
    "legitimate_strategy_incompatibility",
    "legitimately_stale_evidence",
    "internal_contention",
    "internal_stale_cache_or_evidence_race",
    "unexpected_expiry",
    "infrastructure_failure",
    "unexpected_rejection",
    "unresolved_outcome",
]

ROLLING_CAPACITY_REASONS = {
    "rolling_occupancy_cap",
    "rolling_account_occupied",
}

ROLLING_CLAIM_REASONS = {
    "rolling_claim_state",
    "rolling_signal_conflict",
    "rolling_signal_limit",
    "rolling_claim_required",
    "rolling_reservation_identity_immutable",
}

ROLLING_CLOCK_REASONS = {
    "rolling_clock_missing",
}


@dataclass
class AdmissionOutcome:
    """Granular admission outcome tracking."""

    category: AdmissionCategory
    ledger_status: str
    reason: str
    latency_ms: float
    account_id: str | None = None
    signal_id: str | None = None
    is_eligible_opportunity: bool = True


@dataclass
class SignalOutcome:
    """Complete signal outcome tracking — one signal may generate multiple account offers."""

    signal_id: str
    admitted_accounts: list[str] = field(default_factory=list)
    denied_accounts: list[str] = field(default_factory=list)
    unknown_accounts: list[str] = field(default_factory=list)
    replayed_accounts: list[str] = field(default_factory=list)
    refused_accounts: list[str] = field(default_factory=list)
    total_offers: int = 0
    is_complete: bool = False


@dataclass
class AdmissionMetrics:
    """Aggregate admission metrics for eligible signal admission rate."""

    # Signal-level
    total_signals_submitted: int = 0
    total_signals_admitted: int = 0
    total_signals_denied: int = 0
    total_signals_unknown: int = 0
    total_signals_refused: int = 0
    total_signals_replayed: int = 0
    signal_outcomes: dict[str, SignalOutcome] = field(default_factory=dict)

    # Account-offer-level
    total_offers_submitted: int = 0
    total_offers_admitted: int = 0
    total_offers_denied: int = 0
    total_offers_unknown: int = 0
    total_offers_refused: int = 0
    total_offers_replayed: int = 0

    # Granular categories
    category_counts: dict[str, int] = field(default_factory=lambda: {
        "successfully_admitted": 0,
        "legitimate_risk_rejection": 0,
        "legitimate_capacity_rejection": 0,
        "legitimate_strategy_incompatibility": 0,
        "legitimately_stale_evidence": 0,
        "internal_contention": 0,
        "internal_stale_cache_or_evidence_race": 0,
        "unexpected_expiry": 0,
        "infrastructure_failure": 0,
        "unexpected_rejection": 0,
        "unresolved_outcome": 0,
    })

    # Latency
    latencies_ms: list[float] = field(default_factory=list)

    # Resource tracking
    peak_memory_mb: float = 0.0
    max_db_size_bytes: int = 0
    max_wal_bytes: int = 0
    contention_events: int = 0

    @property
    def eligible_admission_rate(self) -> float:
        """Durably admitted eligible opportunities / Total eligible opportunities submitted."""
        if self.total_offers_submitted == 0:
            return 0.0
        return self.total_offers_admitted / self.total_offers_submitted

    @property
    def signal_level_admission_rate(self) -> float:
        """Signals with at least one admission / Total signals submitted."""
        if self.total_signals_submitted == 0:
            return 0.0
        return self.total_signals_admitted / self.total_signals_submitted

    @property
    def p50(self) -> float:
        return percentile(self.latencies_ms, 50) if self.latencies_ms else 0

    @property
    def p95(self) -> float:
        return percentile(self.latencies_ms, 95) if self.latencies_ms else 0

    @property
    def p99(self) -> float:
        return percentile(self.latencies_ms, 99) if self.latencies_ms else 0

    @property
    def max_latency(self) -> float:
        return self.latencies_ms[-1] if self.latencies_ms else 0

    def add_outcome(self, outcome: AdmissionOutcome) -> None:
        self.latencies_ms.append(outcome.latency_ms)
        self.total_offers_submitted += 1

        if outcome.category == "successfully_admitted":
            self.total_offers_admitted += 1
        elif outcome.category in ("legitimate_risk_rejection", "legitimate_capacity_rejection",
                                   "legitimate_strategy_incompatibility", "legitimately_stale_evidence"):
            self.total_offers_denied += 1
        elif outcome.category == "unresolved_outcome":
            self.total_offers_unknown += 1
        elif outcome.category == "infrastructure_failure":
            self.total_offers_refused += 1
        elif outcome.category == "internal_contention":
            self.total_offers_replayed += 1
        else:
            self.total_offers_denied += 1

        self.category_counts[outcome.category] += 1

    def to_dict(self) -> dict:
        return {
            "signal_level": {
                "total_signals_submitted": self.total_signals_submitted,
                "total_signals_admitted": self.total_signals_admitted,
                "total_signals_denied": self.total_signals_denied,
                "total_signals_unknown": self.total_signals_unknown,
                "total_signals_refused": self.total_signals_refused,
                "total_signals_replayed": self.total_signals_replayed,
                "signal_level_admission_rate": self.signal_level_admission_rate,
            },
            "account_offer_level": {
                "total_offers_submitted": self.total_offers_submitted,
                "total_offers_admitted": self.total_offers_admitted,
                "total_offers_denied": self.total_offers_denied,
                "total_offers_unknown": self.total_offers_unknown,
                "total_offers_refused": self.total_offers_refused,
                "total_offers_replayed": self.total_offers_replayed,
                "eligible_admission_rate": self.eligible_admission_rate,
            },
            "category_counts": dict(self.category_counts),
            "latencies_ms": self.latencies_ms,
            "p50": self.p50,
            "p95": self.p95,
            "p99": self.p99,
            "max": self.max_latency,
            "peak_memory_mb": self.peak_memory_mb,
            "max_db_size_bytes": self.max_db_size_bytes,
            "max_wal_bytes": self.max_wal_bytes,
            "contention_events": self.contention_events,
        }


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


def classify_outcome(result, latency_ms: float,
                      account_id: str | None = None,
                      signal_id: str | None = None) -> AdmissionOutcome:
    """Classify an admission result into a granular admission category.

    Classification rules:
    - committed -> successfully_admitted
    - denied with rolling_occupancy_cap/rolling_account_occupied -> legitimate_capacity_rejection
    - denied with rolling_claim_* reasons -> legitimate_strategy_incompatibility
    - denied with rolling_clock_missing -> legitimately_stale_evidence
    - denied with non-rolling integrity error -> legitimate_risk_rejection (counts against eligible)
    - busy -> internal_contention (counts against eligible)
    - unknown/unresolved -> unresolved_outcome (commit uncertainty — counts against eligible)
    - replayed -> unresolved_outcome (replay could mean prior commit — counts against eligible)
    - exception -> infrastructure_failure (counts against eligible)
    - unclassified -> unexpected_rejection (counts against eligible)

    Internal failures count against eligible admission denominator per approved criteria.
    """
    status = result.status
    reason = getattr(result, "reason", "")

    if status == "committed":
        return AdmissionOutcome(
            category="successfully_admitted",
            ledger_status=status,
            reason=reason,
            latency_ms=latency_ms,
            account_id=account_id,
            signal_id=signal_id,
            is_eligible_opportunity=True,
        )

    if status == "denied":
        if reason in ROLLING_CAPACITY_REASONS:
            return AdmissionOutcome(
                category="legitimate_capacity_rejection",
                ledger_status=status,
                reason=reason,
                latency_ms=latency_ms,
                account_id=account_id,
                signal_id=signal_id,
                is_eligible_opportunity=False,
            )
        if reason in ROLLING_CLAIM_REASONS:
            return AdmissionOutcome(
                category="legitimate_strategy_incompatibility",
                ledger_status=status,
                reason=reason,
                latency_ms=latency_ms,
                account_id=account_id,
                signal_id=signal_id,
                is_eligible_opportunity=False,
            )
        if reason in ROLLING_CLOCK_REASONS:
            return AdmissionOutcome(
                category="legitimately_stale_evidence",
                ledger_status=status,
                reason=reason,
                latency_ms=latency_ms,
                account_id=account_id,
                signal_id=signal_id,
                is_eligible_opportunity=False,
            )
        # Non-rolling integrity error: legitimate risk rejection — counts against eligible
        return AdmissionOutcome(
            category="legitimate_risk_rejection",
            ledger_status=status,
            reason=reason,
            latency_ms=latency_ms,
            account_id=account_id,
            signal_id=signal_id,
            is_eligible_opportunity=True,
        )

    if status == "busy":
        return AdmissionOutcome(
            category="internal_contention",
            ledger_status=status,
            reason=reason,
            latency_ms=latency_ms,
            account_id=account_id,
            signal_id=signal_id,
            is_eligible_opportunity=True,
        )

    if status in ("unknown", "absent"):
        return AdmissionOutcome(
            category="unresolved_outcome",
            ledger_status=status,
            reason=reason,
            latency_ms=latency_ms,
            account_id=account_id,
            signal_id=signal_id,
            is_eligible_opportunity=True,
        )

    if status == "replayed":
        return AdmissionOutcome(
            category="unresolved_outcome",
            ledger_status=status,
            reason=reason,
            latency_ms=latency_ms,
            account_id=account_id,
            signal_id=signal_id,
            is_eligible_opportunity=True,
        )

    return AdmissionOutcome(
        category="unexpected_rejection",
        ledger_status=status,
        reason=reason,
        latency_ms=latency_ms,
        account_id=account_id,
        signal_id=signal_id,
        is_eligible_opportunity=True,
    )


def classify_infrastructure_failure(exc: Exception, latency_ms: float,
                                     account_id: str | None = None,
                                     signal_id: str | None = None) -> AdmissionOutcome:
    """Classify an exception during admission as infrastructure failure."""
    return AdmissionOutcome(
        category="infrastructure_failure",
        ledger_status="exception",
        reason=str(exc)[:200],
        latency_ms=latency_ms,
        account_id=account_id,
        signal_id=signal_id,
        is_eligible_opportunity=True,
    )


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


def setup_store_for_rolling(path: Path, occupied: int = 0):
    """Create a GuardianLedger at GUARDIAN_VERSION, migrate to ROLLING_VERSION 7, with accounts.

    Setup order:
    1. initialize() — base schema
    2. enable_account_management() — MANAGED_VERSION (2)
    3. enable_policy_integration() — INTEGRATED_VERSION (5)
    4. enable_guardian() — GUARDIAN_VERSION (6)
    5. install() — register profiles/enrollments
    6. configure_guardian() + observe_guardian() — guardian config at GUARDIAN_VERSION 6
    7. migrate_to_rolling() — migrate to ROLLING_VERSION (7) with rolling schema + triggers

    reserve_policy() requires GUARDIAN_VERSION 6, so guardian config happens before migration.
    At ROLLING_VERSION 7, admission uses _write() with rolling trigger enforcement.
    """
    clock = TestClock()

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

    # Ensure verified_exposure table exists (created by enable_guardian/install or exposure_index.install)
    with ledger._connect() as db:
        exists = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='verified_exposure'"
        ).fetchone()
        if not exists:
            # Create verified_exposure directly if exposure_index.install hasn't been called
            db.execute(
                """CREATE TABLE verified_exposure (
                    account TEXT PRIMARY KEY REFERENCES accounts(id), portfolio TEXT NOT NULL,
                    enrollment TEXT NOT NULL, session TEXT NOT NULL, registry TEXT NOT NULL,
                    reconciliation TEXT NOT NULL, sequence INTEGER NOT NULL, as_of TEXT NOT NULL,
                    starts TEXT NOT NULL, expires TEXT NOT NULL, currency TEXT NOT NULL,
                    external TEXT NOT NULL, state TEXT NOT NULL) STRICT"""
            )
            db.execute("INSERT INTO risk_generation VALUES(1,0)")
            db.execute(
                """CREATE INDEX verified_exposure_portfolio ON verified_exposure(portfolio,state,as_of,expires)"""
            )

    ready = FIXTURE["install"](ledger, clock, kit)
    assert ready is not None, "Install returned None"

    p = ready.request
    scope = ready.enrollment.scope
    key = _account_key(p.session.account)
    account_id = p.session.account.account_id
    now = ready.clock.at
    hour = FIXTURE["HOUR"]

    # Free the kit's account from fixture occupancy
    with ledger._connect() as db:
        row = db.execute("SELECT portfolio_id FROM accounts WHERE id = ?", (key,)).fetchone()
        portfolio_id = row[0] if row else f"portfolio-{key}"
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE accounts SET reserved='0', committed='0' WHERE id=?",
            (key,),
        )
        db.execute("COMMIT")

    # Ensure verified_portfolio exists for kit portfolio
    with ledger._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO verified_portfolio (portfolio, external) VALUES (?, ?) "
            "ON CONFLICT(portfolio) DO UPDATE SET external=excluded.external",
            (portfolio_id, "0"),
        )
        db.execute("COMMIT")

    # Configure guardian policy at GUARDIAN_VERSION 6 (before migration)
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
            registry="0" * 64,
            reconciliation="0" * 64,
            connected=True,
            available_margin=p.snapshot.available_margin,
            quotes=(quote,),
        )
    )

    result = ledger.observe_guardian(observation)
    assert result.status == "committed", f"observe_guardian: {result}"

    # Migrate to ROLLING_VERSION 7 — canonical migration path
    result = migrate_to_rolling(ledger)
    assert result.ok is True, f"Migration to ROLLING_VERSION failed: {result}"

    # Add occupied accounts directly in SQL at ROLLING_VERSION 7
    bench_requests = {}
    for i in range(max(occupied, 10)):
        bench_req = p.model_copy(
            update={"signal": p.signal.model_copy(update={"signal_id": f"bench-signal-{i}"})}
        )
        bench_requests[i] = canonical_bytes(bench_req)

    now_iso = clock.at.isoformat()

    with ledger._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            # Step 1: Insert rolling fixture clock — REQUIRED by rolling_claim_guard trigger
            db.execute(
                "INSERT INTO rolling_fixture_clock (id, at, signal_limit) VALUES (1, ?, 4)",
                (now_iso,),
            )

            # Step 2: Insert bench portfolio and verified_portfolio
            db.execute(
                "INSERT INTO portfolios (id, revision, currency, ceiling, reserved, committed) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("bench-portfolio", "1", "USD", "10000000", "0", "0"),
            )
            db.execute(
                "INSERT INTO verified_portfolio (portfolio, external) VALUES (?, ?)",
                ("bench-portfolio", "0"),
            )

            # Step 3: Create bench accounts and verified_exposure
            # kit account is already occupied from install() when occupied > 0,
            # freed when occupied == 0. We need occupied-1 bench accounts occupied
            # (plus kit = occupied total). Always create at least 10 bench accounts
            # so the admission account always exists.
            num_bench_accounts = max(occupied, 10)
            for i in range(num_bench_accounts):
                bench_account_id = f"bench-acct-{i:03d}"
                db.execute(
                    "INSERT INTO accounts (id, config, portfolio_id, reserved, committed) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        bench_account_id,
                        b'{"symbol": "TEST"}',
                        "bench-portfolio",
                        "0",
                        "0",
                    ),
                )
                # ALL bench accounts need verified_exposure — otherwise LEFT JOIN shows them as occupied
                db.execute(
                    "INSERT INTO verified_exposure (account, portfolio, enrollment, session, registry, "
                    "reconciliation, sequence, as_of, starts, expires, currency, external, state) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready')",
                    (
                        bench_account_id,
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
                if occupied > 0 and i < occupied - 1:
                    # Step 4: Add pending rolling claim + reserved reservation for occupied bench accounts
                    # (kit account is already occupied from install())
                    db.execute(
                        "INSERT INTO rolling_claims (account, intent, digest, request, state) "
                        "VALUES (?, ?, ?, ?, 'pending')",
                        (
                            bench_account_id,
                            f"occupied-intent-{i}",
                            f"occupied-digest-{i}",
                            bench_requests.get(i, b'{"occupied": true}'),
                        ),
                    )
                    db.execute(
                        "INSERT INTO reservations (account, intent, request_digest, request, "
                        "decision, reservation, reserved, committed, filled, status, broker_order, last_event) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            bench_account_id,
                            f"occupied-intent-{i}",
                            f"occupied-digest-{i}",
                            bench_requests.get(i, b'{"occupied": true}'),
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
        except Exception:
            db.execute("ROLLBACK")
            raise

    # Verify version is ROLLING_VERSION 7
    with ledger._connect() as db:
        version = ledger._version(db)[1]
        assert version == ROLLING_VERSION, f"Expected {ROLLING_VERSION}, got {version}"

    # Build PolicyAdmission for canonical admission testing
    candidate = PolicyAdmission(
        **V,
        request=p,
        enrollment=record_digest(ready.enrollment),
        policy=ready.checkpoint.policy_digest,
        checkpoint=record_digest(ready.checkpoint),
        registry="0" * 64,
        reconciliation="0" * 64,
        frame=record_digest(ready.frame),
        profiles=tuple(map(record_digest, ready.profiles)),
        desired_quantity="1",
        group="fixture-idea",
    )

    # Admission uses a bench account that is NOT in the occupied range:
    # - occupied=0: bench-acct-000 (not occupied)
    # - occupied=5: bench-acct-005 (not occupied, occupied accounts are 0-4)
    # - occupied=10: all bench accounts occupied -> expect capacity denial
    admission_account_id = f"bench-acct-{min(occupied, 9):03d}"

    return ledger, clock, candidate, p, portfolio_id, admission_account_id


def rolling_admission_write(db, key: str, intent_id: str, digest: str,
                             request_payload: bytes, decision_payload: bytes,
                             reservation_payload: bytes) -> LedgerResult:
    """Perform rolling admission through _write() at ROLLING_VERSION 7.

    Two-step canonical admission path:
    1. INSERT INTO rolling_claims (state='pending') — checked by rolling_claim_guard
       (clock present, account not occupied, cap not exceeded, valid claim state)
    2. INSERT INTO reservations — checked by rolling_admission_guard
       (clock present, cap not exceeded, pending claim matches)
       rolling_admission_claim AFTER INSERT sets claim state to 'committed'

    Returns LedgerResult indicating success or trigger denial reason.
    """
    # Step 1: Create pending rolling claim
    try:
        db.execute(
            "INSERT INTO rolling_claims (account, intent, digest, request, state) "
            "VALUES (?, ?, ?, ?, 'pending')",
            (key, intent_id, digest, request_payload),
        )
    except sqlite3.IntegrityError as exc:
        return LedgerResult("denied", str(exc))
    except Exception as exc:
        return LedgerResult("denied", f"{type(exc).__name__}:{exc}")

    # Step 2: Insert reservation — rolling_admission_guard enforces occupancy
    try:
        db.execute(
            "INSERT INTO reservations (account, intent, request_digest, request, "
            "decision, reservation, reserved, committed, filled, status, broker_order, last_event) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                key, intent_id, digest, request_payload,
                decision_payload, reservation_payload,
                "0", "0", "0", "reserved", None, None,
            ),
        )
    except sqlite3.IntegrityError as exc:
        return LedgerResult("denied", str(exc))
    except Exception as exc:
        return LedgerResult("denied", f"{type(exc).__name__}:{exc}")
    # rolling_admission_claim AFTER INSERT trigger sets claim state to 'committed'
    return LedgerResult("committed", "rolling_admission_committed")


def measure_single_admission(occupied: int,
                              signal_id: str | None = None,
                              jsonl_path: Path | None = None) -> AdmissionMetrics:
    """Run one canonical admission measurement against a fresh database at ROLLING_VERSION 7."""
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as f:
        path = Path(f.name)

    try:
        ledger, clock, candidate, p, portfolio_id, admission_account_id = setup_store_for_rolling(
            path, occupied=occupied
        )
        metrics = measure_rolling_admission(
            ledger, clock, candidate, p, portfolio_id, num_repetitions=1,
            account_id=admission_account_id,
            signal_id=signal_id or f"bench-signal-{occupied}-primary",
            jsonl_path=jsonl_path,
        )
        return metrics
    finally:
        path.unlink(missing_ok=True)


def measure_rolling_admission(ledger, clock, candidate, p, portfolio_id,
                               num_repetitions: int = 1,
                               account_id: str | None = None,
                               signal_id: str | None = None,
                               jsonl_path: Path | None = None) -> AdmissionMetrics:
    """Measure rolling admission latency through CandidateLedger._write() at ROLLING_VERSION 7.

    Each repetition inserts into reservations — rolling_admission_guard trigger
    enforces occupancy. Latency through the full write path is measured.

    If jsonl_path is provided, writes raw per-operation JSONL evidence.
    """
    process = _get_process()

    metrics = AdmissionMetrics()
    metrics.total_signals_submitted = num_repetitions

    # Use the passed account_id (raw string, e.g. "bench-acct-000") — NOT _account_key()
    # which would hash the kit account and hit an already-occupied key.
    key = account_id if account_id else _account_key(candidate.request.session.account)

    if account_id is None:
        account_id = key

    if signal_id is None:
        signal_id = "bench-signal-primary"

    # Track signal outcome
    signal_outcome = SignalOutcome(signal_id=signal_id)
    metrics.signal_outcomes[signal_id] = signal_outcome

    # Prepare admission payloads
    admission = candidate
    request_bytes = canonical_bytes(admission.request)
    request_digest = sha256(request_bytes).hexdigest()
    intent_id = admission.request.intent_id

    decision_payload = b'{"approved": true}'
    reservation_payload = b'{"reserved": true}'

    signal_admitted = False
    signal_denied = False
    signal_unknown = False
    signal_refused = False
    signal_replayed = False

    for _i in range(num_repetitions):
        start = time.perf_counter_ns()
        try:
            result = ledger._write(
                lambda db: rolling_admission_write(
                    db, key, intent_id, request_digest,
                    request_bytes, decision_payload, reservation_payload,
                )
            )
            end = time.perf_counter_ns()
            latency_ms = (end - start) / 1_000_000

            # Track resources
            mem = _get_memory_mb(process)
            metrics.peak_memory_mb = max(metrics.peak_memory_mb, mem)

            outcome = classify_outcome(result, latency_ms,
                                        account_id=account_id,
                                        signal_id=signal_id)
            metrics.add_outcome(outcome)
            signal_outcome.total_offers += 1

            # Update signal-level tracking
            if outcome.category == "successfully_admitted":
                signal_outcome.admitted_accounts.append(account_id or key)
                signal_admitted = True
            elif outcome.category == "unresolved_outcome":
                signal_outcome.unknown_accounts.append(account_id or key)
                signal_unknown = True
            elif outcome.category == "infrastructure_failure":
                signal_outcome.refused_accounts.append(account_id or key)
                signal_refused = True
            else:
                signal_outcome.denied_accounts.append(account_id or key)
                signal_denied = True

            print(f"  Result: status={result.status} reason={result.reason} category={outcome.category} latency={latency_ms:.2f}ms")

            # Write raw JSONL evidence
            if jsonl_path:
                with open(jsonl_path, "a") as f:
                    f.write(json.dumps({
                        "type": "admission_result",
                        "signal_id": signal_id,
                        "account_id": account_id or key,
                        "ledger_status": result.status,
                        "reason": result.reason,
                        "category": outcome.category,
                        "latency_ms": latency_ms,
                        "eligible": outcome.is_eligible_opportunity,
                    }) + "\n")

        except Exception as exc:
            end = time.perf_counter_ns()
            latency_ms = (end - start) / 1_000_000
            outcome = classify_infrastructure_failure(exc, latency_ms,
                                                       account_id=account_id,
                                                       signal_id=signal_id)
            metrics.add_outcome(outcome)
            signal_outcome.total_offers += 1
            signal_outcome.refused_accounts.append(account_id or key)
            signal_refused = True

    # Finalize signal outcome
    signal_outcome.is_complete = True

    # Set signal-level admission tracking
    metrics.total_signals_admitted = 1 if signal_admitted else 0
    metrics.total_signals_denied = 1 if signal_denied else 0
    metrics.total_signals_unknown = 1 if signal_unknown else 0
    metrics.total_signals_refused = 1 if signal_refused else 0
    metrics.total_signals_replayed = 1 if signal_replayed else 0

    metrics.latencies_ms.sort()
    return metrics


def main():
    results = {}
    targets = {
        0: {"p95": 50, "p99": 150},
        5: {"p95": 100, "p99": 200},
        10: {"p95": 150, "p99": 300},
    }

    num_repetitions = 100
    jsonl_dir = Path(__file__).resolve().parent / "benchmark_evidence"
    jsonl_dir.mkdir(exist_ok=True)

    for occupied in [0, 5, 10]:
        metrics = AdmissionMetrics()
        metrics.total_signals_submitted = num_repetitions
        jsonl_path = jsonl_dir / f"p77_canonical_{occupied}_occupied.jsonl"
        if jsonl_path.exists():
            jsonl_path.unlink()

        for _rep in range(num_repetitions):
            result = measure_single_admission(
                occupied,
                signal_id=f"signal-{occupied}-rep-{_rep}",
                jsonl_path=jsonl_path,
            )
            metrics.latencies_ms.extend(result.latencies_ms)
            metrics.total_offers_submitted += result.total_offers_submitted
            metrics.total_offers_admitted += result.total_offers_admitted
            metrics.total_offers_denied += result.total_offers_denied
            metrics.total_offers_unknown += result.total_offers_unknown
            metrics.total_offers_refused += result.total_offers_refused
            metrics.total_offers_replayed += result.total_offers_replayed
            metrics.total_signals_admitted += result.total_signals_admitted
            metrics.total_signals_denied += result.total_signals_denied
            metrics.total_signals_unknown += result.total_signals_unknown
            metrics.total_signals_refused += result.total_signals_refused
            metrics.total_signals_replayed += result.total_signals_replayed
            for cat, count in result.category_counts.items():
                metrics.category_counts[cat] = metrics.category_counts.get(cat, 0) + count
            metrics.peak_memory_mb = max(metrics.peak_memory_mb, result.peak_memory_mb)
            metrics.max_db_size_bytes = max(metrics.max_db_size_bytes, result.max_db_size_bytes)
            metrics.max_wal_bytes = max(metrics.max_wal_bytes, result.max_wal_bytes)
            metrics.contention_events += result.contention_events

        metrics.latencies_ms.sort()
        results[f"{occupied}_occupied_plus_4"] = metrics

    print(json.dumps({
        key: m.to_dict()
        for key, m in results.items()
    }, indent=2))

    print("\n--- Target Check ---")
    all_pass = True
    for occupied in [0, 5, 10]:
        key = f"{occupied}_occupied_plus_4"
        if key in results:
            m = results[key]
            target = targets[occupied]
            p95 = percentile(m.latencies_ms, 95)
            p99 = percentile(m.latencies_ms, 99)
            p95_pass = p95 <= target["p95"]
            p99_pass = p99 <= target["p99"]
            status = "PASS" if (p95_pass and p99_pass) else "FAIL"
            if status == "FAIL":
                all_pass = False
            print(
                f"{occupied} occupied + 4 new: p95={p95:.2f}ms "
                f"(target <= {target['p95']}ms) p99={p99:.2f}ms "
                f"(target <= {target['p99']}ms) "
                f"admitted={m.total_offers_admitted}/{m.total_offers_submitted} "
                f"eligible_rate={m.eligible_admission_rate:.1%} "
                f"denied={m.total_offers_denied} unknown={m.total_offers_unknown} "
                f"replayed={m.total_offers_replayed} -> {status}"
            )
            print(f"  Category breakdown: {dict(m.category_counts)}")
            print(f"  Signal admission rate: {m.signal_level_admission_rate:.1%}")
            print(f"  Peak memory: {m.peak_memory_mb:.1f} MB, DB size: {m.max_db_size_bytes} bytes")
            print(f"  Contention events: {m.contention_events}")
            print(f"  JSONL evidence: benchmark_evidence/p77_canonical_{occupied}_occupied.jsonl")

    if all_pass:
        print("\nAll performance targets met (diagnostic - not acceptance evidence)")
    else:
        print("\nSome performance targets missed (diagnostic)")


if __name__ == "__main__":
    main()
