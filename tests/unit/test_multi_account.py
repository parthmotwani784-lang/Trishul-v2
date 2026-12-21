import json
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from time import perf_counter_ns, process_time, sleep

import pytest

from trishul.account_management import SerializedWriter, allocate
from trishul.contracts.accounts import AccountGrant, AccountProfile, LeaseClaim
from trishul.contracts.decision import TradeSignal
from trishul.contracts.execution import ExecutionReport
from trishul.contracts.identity import AccountIdentity, SessionIdentity
from trishul.contracts.risk import RiskRequest
from trishul.contracts.types import canonical_bytes, utc_datetime
from trishul.firm_intelligence import rule_digest
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.ledger import CandidateLedger, Exposure, LedgerResult

NOW = utc_datetime("2026-01-05T12:00:00Z")
OPEN = NOW - timedelta(seconds=5)
END = NOW + timedelta(minutes=2)
DIGEST = sha256(b"original synthetic account fixture").hexdigest()
ZERO = Decimal(0)

RULE = {
    "schema_version": 1,
    "revision": "1",
    "effective_from": OPEN,
    "effective_until": None,
    "currency": "USD",
    "daily": None,
    "max_age_seconds": 120,
    "scope": {"schema_version": 1, "firm_id": "fixture", "program_id": "fixture", "phase_id": "1"},
    "source": {
        "schema_version": 1,
        "reference": "Synthetic fixture",
        "digest": DIGEST,
        "verification": "synthetic",
    },
    "overall": {
        "schema_version": 1,
        "basis": "equity",
        "high_water": "static",
        "unit": "amount",
        "threshold": "10000",
        "equality": "breach_on_equal",
    },
    "reset": {
        "schema_version": 1,
        "zone": "UTC",
        "tzdata_version": "2026.6",
        "hour": 0,
        "minute": 0,
        "fold": "reject",
        "gap": "reject",
    },
    "cash_flows": "neutralize",
    "fees": "net",
}


class TestClock:
    __test__ = False

    def __init__(self):
        self.at = NOW

    def now_utc(self) -> datetime:
        return self.at

    def monotonic_ns(self) -> int:
        return perf_counter_ns()


def fixture(account_id="account-a", signal_id="signal", currency="USD"):
    from trishul.contracts.firm import FirmRule
    from trishul.contracts.market import InstrumentSpec

    account = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="broker",
        server_id="server",
        account_id=account_id,
    )
    session = SessionIdentity(
        schema_version=1, account=account, session_id="legacy", fencing_token=7
    )
    signal = TradeSignal.model_validate(
        {
            "schema_version": 1,
            "kind": "trade_signal",
            "signal_id": signal_id,
            "environment": "offline",
            "strategy": {
                "schema_version": 1,
                "strategy_id": "strategy",
                "revision": "1",
                "artifact_digest": DIGEST,
            },
            "instrument_id": "synthetic-fx",
            "side": "buy",
            "observed_at": NOW,
            "expires_at": END,
        }
    )
    instrument = InstrumentSpec.model_validate(
        {
            "schema_version": 1,
            "instrument_id": signal.instrument_id,
            "canonical_symbol": "EURUSD",
            "valuation_account": account,
            "observed_at": NOW,
            "expires_at": END,
            "quote_currency": currency,
            "tick_size": "1",
            "point_size": "0.1",
            "tick_value": "10",
            "tick_value_currency": currency,
            "quantity_step": "1",
            "minimum_quantity": "1",
            "display_pip": None,
        }
    )
    rule = FirmRule.model_validate(RULE | {"currency": currency})
    binding = {
        "schema_version": 1,
        "account": account,
        "scope": rule.scope,
        "currency": currency,
        "rule_digest": rule_digest(rule),
        "opened_at": OPEN,
    }
    return RiskRequest.model_validate(
        {
            "schema_version": 1,
            "intent_id": "legacy-intent",
            "session": session,
            "signal": signal,
            "rule": rule,
            "binding": binding,
            "risk_ceiling": "10",
            "requested_at": NOW,
            "expires_at": END,
            "snapshot": {
                "schema_version": 1,
                "kind": "account_snapshot",
                "snapshot_id": "snapshot",
                "account": account,
                "session": session,
                "observed_at": NOW,
                "expires_at": END,
                "currency": currency,
                "balance": "10000",
                "equity": "10000",
                "available_margin": "1000",
            },
            "sizing": {
                "schema_version": 1,
                "instrument": instrument,
                "conversion": None,
                "entry": "100",
                "stop": "99",
                "max_quantity": "1",
                "spread_buffer": "0",
                "slippage_buffer": "0",
                "round_trip_fee_per_lot": "0",
                "fixed_fee": "0",
                "observed_at": NOW,
                "expires_at": END,
                "source_digest": DIGEST,
                "provenance": "synthetic",
            },
            "approval": {
                "schema_version": 1,
                "approval_id": "approval",
                "artifact_digest": DIGEST,
                "strategy": signal.strategy,
                "session": session,
                "rule_digest": binding["rule_digest"],
                "instrument_digest": sha256(canonical_bytes(instrument)).hexdigest(),
                "effective_from": OPEN,
                "expires_at": END,
                "provenance": "synthetic",
            },
            "observations": tuple(
                {
                    "schema_version": 1,
                    "binding": binding,
                    "sequence": sequence,
                    "event_at": at,
                    "received_at": at,
                    "gross_balance": "10000",
                    "floating_pnl": "0",
                    "cumulative_cash_flow": "0",
                    "cumulative_fees": "0",
                }
                for sequence, at in enumerate((OPEN, NOW), 1)
            ),
        }
    )


def profile_for(request, *, enabled=True, portfolio="portfolio", shared_cap="10000"):
    return AccountProfile(
        schema_version=1,
        account=request.session.account,
        revision=1,
        currency=request.binding.currency,
        firm_scope=request.binding.scope,
        rule_digest=request.binding.rule_digest,
        enabled=enabled,
        grants=(
            AccountGrant(
                schema_version=1,
                strategy=request.signal.strategy,
                instrument_id=request.signal.instrument_id,
            ),
        ),
        account_revision="1",
        portfolio_id=portfolio,
        portfolio_revision="1",
        account_limit=Decimal("1000"),
        portfolio_limit=Decimal(shared_cap),
        risk_ceiling=request.risk_ceiling,
        provenance="synthetic",
    )


def new_claim(request, worker="worker", expiry=END):
    return LeaseClaim(
        schema_version=1,
        account=request.session.account,
        worker_id=worker,
        session_id=f"{worker}-session",
        expires_at=expiry,
    )


def bound(request, lease, *, signal_id=None):
    session = lease.session
    signal = (
        request.signal
        if signal_id is None
        else request.signal.model_copy(update={"signal_id": signal_id})
    )
    return request.model_copy(
        update={
            "signal": signal,
            "session": session,
            "intent_id": allocation_intent_id(signal, session.account),
            "snapshot": request.snapshot.model_copy(update={"session": session}),
            "approval": request.approval.model_copy(update={"session": session}),
        }
    )


def start(path, clock=None, *, busy_ms=500):
    ledger = CandidateLedger(path, clock or TestClock(), busy_ms=busy_ms)
    ledger.initialize()
    assert ledger.enable_account_management().status == "committed"
    return ledger


def enroll(ledger, request, *, expiry=END, **config):
    assert ledger.register_profile(profile_for(request, **config)).status == "committed"
    lease = ledger.claim_lease(new_claim(request, expiry=expiry)).lease
    assert lease is not None
    return lease


def report_for(request, status, *, event_at=NOW, received_at=NOW, **changes):
    return ExecutionReport.model_validate(
        {
            "schema_version": 1,
            "kind": "execution_report",
            "report_id": f"report-{status}",
            "intent_id": request.intent_id,
            "session": request.session,
            "instrument_id": request.signal.instrument_id,
            "side": request.signal.side,
            "requested_quantity": "1",
            "fill_quantity": "1" if status == "filled" else None,
            "fill_price": "100" if status == "filled" else None,
            "broker_event_id": None if status == "unknown" else f"event-{status}",
            "broker_order_id": None if status == "unknown" else "order",
            "status": status,
            "cumulative_quantity": None
            if status == "unknown"
            else ("1" if status == "filled" else "0"),
            "event_at": None if status == "unknown" else event_at,
            "received_at": received_at,
        }
        | changes
    )


def test_allocator_orders_by_identity_and_keeps_independent_outcomes(tmp_path):
    ledger = start(tmp_path / "ledger.sqlite")
    a, b, c = (fixture(f"account-{name}") for name in "abc")
    active = bound(a, enroll(ledger, a))
    assert ledger.register_profile(profile_for(b, enabled=False)).status == "committed"
    assert ledger.claim_lease(new_claim(b)).reason == "account_ineligible"
    assert ledger.register_profile(profile_for(c)).status == "committed"
    results = allocate(a.signal, [c, b, active], ledger)
    assert [(row.account.account_id, row.status, row.reason) for row in results] == [
        ("account-a", "committed", "reserved"),
        ("account-b", "denied", "account_ineligible"),
        ("account-c", "denied", "lease_required"),
    ]
    replayed = allocate(a.signal, [active], ledger)[0]
    assert replayed.status == "replayed"
    assert ledger.reserve_managed(active).intent is None
    assert ledger.balances(a.session.account)[0] == Exposure(Decimal(10), ZERO)
    assert ledger.balances(c.session.account)[0] == Exposure(ZERO, ZERO)


def test_batch_denies_duplicate_accounts_and_mismatched_signals(tmp_path):
    ledger = start(tmp_path / "ledger.sqlite")
    a, b = fixture(), fixture("account-b", "other-signal")
    a = bound(a, enroll(ledger, a))
    b = bound(b, enroll(ledger, b))
    batch = allocate(a.signal, [b, a, a], ledger)
    assert [item.reason for item in batch] == ["ambiguous_account", "signal_mismatch"]
    assert ledger.balances(a.session.account)[1].total == ZERO


def test_mixed_currencies_require_separate_portfolios(tmp_path):
    ledger = start(tmp_path / "ledger.sqlite")
    a, b = fixture(), fixture("account-b", currency="JPY")
    a = bound(a, enroll(ledger, a))
    assert ledger.register_profile(profile_for(b)).reason == "portfolio_already_pinned"
    b = bound(b, enroll(ledger, b, portfolio="jpy-portfolio"))
    assert [item.status for item in allocate(a.signal, [b, a], ledger)] == [
        "committed",
        "committed",
    ]
    assert ledger.balances(a.session.account)[1].total == Decimal(10)
    assert ledger.balances(b.session.account)[1].total == Decimal(10)


@pytest.mark.parametrize("change", ["program", "rule", "instrument", "strategy", "risk_ceiling"])
def test_registry_limits_scope_and_risk(tmp_path, change):
    ledger = start(tmp_path / "ledger.sqlite")
    base = fixture()
    request = bound(base, enroll(ledger, base))
    if change == "program":
        scope = request.binding.scope.model_copy(update={"program_id": "another-program"})
        request = request.model_copy(
            update={"binding": request.binding.model_copy(update={"scope": scope})}
        )
    elif change == "rule":
        request = request.model_copy(
            update={"binding": request.binding.model_copy(update={"rule_digest": "0" * 64})}
        )
    elif change == "instrument":
        request = request.model_copy(
            update={"signal": request.signal.model_copy(update={"instrument_id": "other"})}
        )
    elif change == "strategy":
        request = request.model_copy(
            update={
                "signal": request.signal.model_copy(
                    update={
                        "strategy": request.signal.strategy.model_copy(update={"revision": "2"})
                    }
                )
            }
        )
    else:
        request = request.model_copy(update={"risk_ceiling": Decimal(11)})
    assert ledger.reserve_managed(request).reason == "registry_scope_mismatch"


def test_profile_history_revokes_lease_and_rejects_in_place_budget_edit(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = start(path)
    base = fixture()
    old = enroll(ledger, base)
    profile = profile_for(base)
    assert (
        ledger.register_profile(profile.model_copy(update={"enabled": False})).status == "conflict"
    )
    changed = profile.model_copy(update={"revision": 2, "enabled": False})
    assert ledger.register_profile(changed).status == "committed"
    assert ledger.reserve_managed(bound(base, old)).reason == "account_ineligible"
    assert ledger.register_profile(profile).status == "conflict"
    budget_edit = profile.model_copy(update={"revision": 3, "account_limit": Decimal(50)})
    assert ledger.register_profile(budget_edit).reason == "budget_or_rule_change_requires_review"
    assert ledger.register_profile(profile.model_copy(update={"revision": 3})).status == "committed"
    current = ledger.claim_lease(new_claim(base)).lease
    assert current and current.session.fencing_token > old.session.fencing_token
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT revision FROM account_profiles ORDER BY revision").fetchall() == [
            (1,),
            (2,),
            (3,),
        ]


def test_competing_leases_expiry_restart_and_explicit_revocation(tmp_path):
    path = tmp_path / "ledger.sqlite"
    clock = TestClock()
    ledger = start(path, clock)
    request = fixture()
    assert ledger.register_profile(profile_for(request)).status == "committed"
    expires = NOW + timedelta(seconds=2)
    claims = [new_claim(request, worker, expires) for worker in ("alpha", "beta")]
    barrier = Barrier(2)

    def competing(claim):
        barrier.wait(timeout=5)
        return CandidateLedger(path, clock, busy_ms=500).claim_lease(claim)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = list(pool.map(competing, claims))
    assert sorted(item.status for item in attempts) == ["busy", "committed"]
    old = next(item.lease for item in attempts if item.lease)
    assert ledger.claim_lease(old.claim).status == "replayed"
    committed = ledger.reserve_managed(bound(request, old))
    assert committed.intent and committed.intent.expires_at == expires
    clock.at = expires
    restarted = CandidateLedger(path, clock)
    assert restarted.reserve_managed(bound(request, old, signal_id="stale")).reason == "stale_fence"
    fresh = restarted.claim_lease(new_claim(request, "gamma")).lease
    assert fresh and fresh.session.fencing_token == old.session.fencing_token + 1
    assert restarted.revoke_lease(old).reason == "lease_mismatch"
    assert restarted.revoke_lease(fresh).status == "committed"
    assert restarted.revoke_lease(fresh).status == "replayed"
    assert restarted.balances(request.session.account)[0] == Exposure(Decimal(10), ZERO)


def test_managed_snapshot_reconciles_exact_money_including_fees_and_cash(tmp_path):
    ledger = start(tmp_path / "ledger.sqlite")
    request = fixture()
    request = bound(request, enroll(ledger, request))
    first, last = request.observations
    last = last.model_copy(
        update={
            "gross_balance": Decimal(10200),
            "cumulative_cash_flow": Decimal(200),
            "cumulative_fees": Decimal(1),
            "floating_pnl": Decimal(2),
        }
    )
    request = request.model_copy(update={"observations": (first, last)})
    assert ledger.reserve_managed(request).reason == "inconsistent_firm_finances"
    matching = request.snapshot.model_copy(
        update={"balance": Decimal(10199), "equity": Decimal(10201)}
    )
    assert (
        ledger.reserve_managed(request.model_copy(update={"snapshot": matching})).status
        == "committed"
    )


def test_same_signal_across_leases_cannot_reserve_twice(tmp_path):
    ledger = start(tmp_path / "ledger.sqlite")
    request = fixture()
    old = enroll(ledger, request)
    assert ledger.reserve_managed(bound(request, old)).status == "committed"
    assert ledger.revoke_lease(old).status == "committed"
    current = ledger.claim_lease(new_claim(request, "current")).lease
    assert current
    assert ledger.reserve_managed(bound(request, current)).status == "conflict"
    assert ledger.balances(request.session.account)[0].total == Decimal(10)
    assert (
        ledger.apply_report(report_for(bound(request, current), "filled")).reason
        == "scope_mismatch"
    )
    assert ledger.apply_report(report_for(bound(request, old), "filled")).status == "committed"
    assert ledger.balances(request.session.account)[0] == Exposure(ZERO, Decimal(10))


def test_unknown_ack_stale_confirmation_and_broker_conflict_isolate_accounts(tmp_path):
    clock = TestClock()
    path = tmp_path / "ledger.sqlite"
    ledger = start(path, clock)
    a, b = fixture(), fixture("account-b")
    old = enroll(ledger, a)
    a_old = bound(a, old)
    b = bound(b, enroll(ledger, b))
    assert ledger.reserve_managed(a_old).status == "committed"
    assert ledger.apply_report(report_for(a_old, "unknown")).status == "committed"
    assert ledger.revoke_lease(old).status == "committed"
    new = ledger.claim_lease(new_claim(a, "new")).lease
    assert new
    clock.at += timedelta(seconds=1)
    restarted = CandidateLedger(path, clock)
    next_a = bound(a, new, signal_id="next")
    late_stale = report_for(a_old, "canceled", received_at=clock.at)
    assert restarted.apply_report(late_stale).reason == "ack_requires_fresh_confirmation"
    assert restarted.reserve_managed(next_a).reason == "unresolved_ack"
    assert restarted.balances(a.session.account)[0] == Exposure(Decimal(10), ZERO)
    fill = report_for(a_old, "filled", event_at=clock.at, received_at=clock.at)
    assert restarted.apply_report(fill).status == "committed"
    assert restarted.apply_report(fill).status == "replayed"
    assert (
        restarted.apply_report(fill.model_copy(update={"fill_price": Decimal(101)})).status
        == "conflict"
    )
    assert (
        CandidateLedger(path, clock).reserve_managed(next_a).reason == "unresolved_broker_conflict"
    )
    assert restarted.reserve_managed(b).status == "committed"
    assert restarted.balances(a.session.account)[0] == Exposure(ZERO, Decimal(10))


def test_conflicting_terminal_fill_blocks_shared_portfolio(tmp_path):
    clock = TestClock()
    ledger = start(tmp_path / "ledger.sqlite", clock)
    a, b, c = fixture(), fixture("account-b"), fixture("account-c")
    a_lease = enroll(ledger, a)
    first = bound(a, a_lease)
    b = bound(b, enroll(ledger, b))
    c = bound(c, enroll(ledger, c, portfolio="separate"))
    assert ledger.reserve_managed(first).status == "committed"
    assert ledger.apply_report(report_for(first, "canceled")).status == "committed"
    clock.at += timedelta(seconds=1)
    contradictory = report_for(first, "filled", event_at=clock.at, received_at=clock.at)
    assert ledger.apply_report(contradictory).reason == "terminal_exposure_conflict"
    assert (
        ledger.reserve_managed(bound(a, a_lease, signal_id="next")).reason
        == "unresolved_broker_conflict"
    )
    assert ledger.reserve_managed(b).reason == "unresolved_portfolio_exposure"
    assert ledger.reserve_managed(c).status == "committed"


def test_migration_ddl_failure_does_not_promote_partial_schema(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = CandidateLedger(path, TestClock())
    ledger.initialize()
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        db.execute("CREATE TABLE session_leases (fixture INTEGER)")
    assert ledger.enable_account_management().status == "unknown"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        assert (
            db.execute("SELECT name FROM sqlite_schema WHERE name = 'account_profiles'").fetchone()
            is None
        )


def test_shared_budget_contention_has_one_winner(tmp_path):
    clock = TestClock()
    path = tmp_path / "ledger.sqlite"
    ledger = start(path, clock)
    a, b = fixture(), fixture("account-b")
    a = bound(a, enroll(ledger, a, shared_cap="10"))
    b = bound(b, enroll(ledger, b, shared_cap="10"))
    barrier = Barrier(2)

    def reserve(request):
        barrier.wait(timeout=5)
        return CandidateLedger(path, clock, busy_ms=500).reserve_managed(request)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, (a, b)))
    assert sorted(item.status for item in results) == ["committed", "denied"]
    assert ledger.balances(a.session.account)[1].total == Decimal(10)


def test_migration_keeps_old_fence_exposure_and_original_reconciliation(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = CandidateLedger(path, TestClock())
    ledger.initialize()
    request = fixture()
    profile = profile_for(request)
    assert ledger.register(profile.budget_for(request.session)).status == "committed"
    assert allocate(request.signal, [request], ledger)[0].reason == "managed_schema_required"
    assert ledger.reserve(request).status == "committed"
    assert ledger.enable_account_management().status == "committed"
    assert ledger.enable_account_management().status == "replayed"
    assert ledger.register(profile.budget_for(request.session)).reason == "managed_profile_required"
    assert ledger.register_profile(profile).status == "committed"
    lease = ledger.claim_lease(new_claim(request)).lease
    assert lease and lease.session.fencing_token == 8
    assert ledger.reserve_managed(bound(request, lease)).reason == "legacy_signal_already_used"
    assert ledger.reconcile(request).status == "replayed"
    assert ledger.balances(request.session.account)[0] == Exposure(Decimal(10), ZERO)
    assert ledger.apply_report(report_for(request, "canceled")).status == "committed"
    assert ledger.balances(request.session.account)[0] == Exposure(ZERO, ZERO)


def test_migration_quarantines_unverified_phase_five_ack_clear(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = CandidateLedger(path, TestClock())
    ledger.initialize()
    request = fixture()
    profile = profile_for(request)
    assert ledger.register(profile.budget_for(request.session)).status == "committed"
    assert ledger.reserve(request).status == "committed"
    assert ledger.apply_report(report_for(request, "unknown")).status == "committed"
    assert ledger.apply_report(report_for(request, "accepted")).status == "committed"
    assert ledger.enable_account_management().status == "committed"
    assert ledger.register_profile(profile).status == "committed"
    lease = ledger.claim_lease(new_claim(request)).lease
    assert lease
    assert (
        ledger.reserve_managed(bound(request, lease, signal_id="next")).reason
        == "unresolved_broker_conflict"
    )
    assert ledger.balances(request.session.account)[0] == Exposure(Decimal(10), ZERO)


def test_partial_allocation_reports_commit_busy_and_unknown():
    class Mixed:
        def reserve_managed(self, request):
            status = {"account-a": "committed", "account-b": "busy", "account-c": "unknown"}
            return LedgerResult(status[request.session.account.account_id], "fixture")

    a, b, c = (fixture(f"account-{name}") for name in "abc")
    outcomes = allocate(a.signal, [c, a, b], Mixed())
    assert [item.status for item in outcomes] == ["committed", "busy", "unknown"]
    assert len({item.intent_id for item in outcomes}) == 3


def test_writer_backpressure_shutdown_and_partial_failures():
    started, release = Event(), Event()

    class Slow:
        def reserve_managed(self, request):
            if request.session.account.account_id == "account-a":
                started.set()
                assert release.wait(5)
                return LedgerResult("committed", "fixture_success")
            raise RuntimeError("simulated interruption")

    a, b, c = fixture(), fixture("account-b"), fixture("account-c")
    with SerializedWriter(Slow(), capacity=1) as writer, ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(writer.timed_reserve, a)
        assert started.wait(5)
        second = pool.submit(writer.timed_reserve, b)
        try:
            for _ in range(500):
                if writer._queue.qsize() == 1:
                    break
                sleep(0.001)
            assert writer.timed_reserve(c).result.reason == "writer_queue_full"
        finally:
            release.set()
        assert first.result(timeout=5).result.status == "committed"
        assert second.result(timeout=5).result.status == "unknown"
    assert writer.reserve_managed(c).reason == "writer_closed"


def quantiles(samples):
    ordered = sorted(samples)
    return [round(ordered[ceil(len(ordered) * q / 100) - 1] / 1e6, 3) for q in (50, 95, 99, 100)]


def scenario(root, accounts, profile, traffic, mode):
    path = root / f"{accounts}-{profile}-{traffic}-{mode}.sqlite"
    ledger = start(path)
    requests = []
    for index in range(accounts):
        fixture_request = fixture(f"account-{index:03}")
        portfolio = "shared" if profile == "shared" else f"portfolio-{index}"
        lease = enroll(ledger, fixture_request, portfolio=portfolio)
        requests.append((fixture_request, lease))
    batch = [
        bound(request, lease, signal_id=f"wave-{wave}")
        for wave in range(2)
        for request, lease in requests
    ]
    cpu_start = process_time()
    start_ns = perf_counter_ns()
    with ThreadPoolExecutor(max_workers=16) as pool:
        writer = SerializedWriter(ledger, capacity=8) if mode == "serialized" else None

        def call(request, offered):
            entered = perf_counter_ns()
            outer_queue = entered - offered
            if writer is not None:
                timed = writer.timed_reserve(request)
                result = timed.result
                queue = outer_queue + timed.queue_ns
            else:
                result = ledger.reserve_managed(request)
                queue = outer_queue
            return result.status, perf_counter_ns() - offered, queue

        try:
            pending = []
            for request in batch:
                pending.append(pool.submit(call, request, perf_counter_ns()))
                if traffic == "normal":
                    sleep(0.01)
            results = [future.result() for future in pending]
        finally:
            if writer is not None:
                writer.close()
    elapsed = (perf_counter_ns() - start_ns) / 1e9
    cpu_seconds = process_time() - cpu_start
    outcomes = Counter(item[0] for item in results)
    total = sum(ledger.balances(request.session.account)[0].total for request, _ in requests)
    assert total == outcomes["committed"] * 10
    for request, _ in requests:
        account, portfolio_exposure = ledger.balances(request.session.account)
        assert portfolio_exposure.total == (total if profile == "shared" else account.total)
    return {
        "accounts": accounts,
        "portfolios": profile,
        "traffic": traffic,
        "mode": mode,
        "outcomes": dict(outcomes),
        "latency_ms": quantiles([item[1] for item in results]),
        "commit_latency_ms": quantiles([item[1] for item in results if item[0] == "committed"]),
        "queue_ms": quantiles([item[2] for item in results]),
        "calls_per_sec": round(len(results) / elapsed, 3),
        "commits_per_sec": round(outcomes["committed"] / elapsed, 3),
        "cpu_s": round(cpu_seconds, 4),
        "db_bytes": path.stat().st_size,
    }


def benchmark():
    with TemporaryDirectory(prefix="trishul-multi-account-") as folder:
        for accounts in (1, 5, 8, 10, 25, 32, 50, 100):
            for portfolio in ("shared", "independent"):
                for traffic in ("normal", "burst"):
                    for mode in ("concurrent", "serialized"):
                        print(
                            json.dumps(scenario(Path(folder), accounts, portfolio, traffic, mode)),
                            flush=True,
                        )


if __name__ == "__main__":
    if sys.argv[1:] != ["--benchmark"]:
        raise SystemExit("Use --benchmark")
    benchmark()
