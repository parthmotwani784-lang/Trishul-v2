"""Bounded P7.7 experiments using the existing ledger, context and writer."""

import cProfile
import json
import runpy
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.rule_policy import MeasurementCheck, Money
from trishul.risk_authority import ledger as ledger_storage
from trishul.risk_authority import policy_ledger
from trishul.risk_authority.exposure_index import generation, versions
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult, _account_key
from trishul.risk_authority.prepared_accounts import PreparedAccounts
from trishul.risk_authority.priority_writer import PriorityGuardianWriter

ROOT = Path(__file__).resolve().parents[2]
BENCH = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
STORAGE = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
pytestmark = pytest.mark.integration


def evidence(case, **results):
    print("P77_EVIDENCE " + json.dumps({"case": case, **results}, sort_keys=True))


def scoped_witness(connection, key, portfolio, *, needs_members):
    own = versions(connection, key, portfolio)
    if not needs_members:
        return own, ()
    # Conservative research oracle. Using every member covers optional policy
    # rules that read peer internal reservations even with the same feed refs.
    members = tuple(
        tuple(row)
        for row in connection.execute(
            """SELECT a.id,COALESCE(v.value,0) FROM accounts a
               LEFT JOIN admission_versions v ON v.scope='account' AND v.key=a.id
               WHERE a.portfolio_id=? ORDER BY a.id""",
            (portfolio,),
        )
    )
    return own, members


@pytest.mark.parametrize("shared", [False, True], ids=["independent", "shared"])
def test_exposure_cache_scoped_witness(tmp_path, shared):
    path = tmp_path / "scoped.sqlite"
    ledger, (target, _), _, parts, _ = BENCH["seed"](path, 2, 0, shared, "manual", False)
    account = target.request.session.account
    key = _account_key(account)
    scope = ledger._account_portfolios((key,))[0]
    assert scope is not None
    reader = GuardianLedger(path, ledger._clock, ledger.trust)

    before = ledger._prepare_account(account)
    assert before is not None

    def stamp(db):
        return scoped_witness(db, key, scope, needs_members=before.exposure.needs_members)

    with patch.object(policy_ledger, "generation", stamp):
        assert reader._prepare_account(account) == before
    # Publishing one peer feed is a real invalidation. A shared domain now
    # has a half-published pair and an independent domain still has its cut.
    feed = parts[1][1][0]
    with ledger._connect() as db:
        first = generation(db)
        witness = stamp(db)
    assert (
        ledger.observe_exposure(feed.model_copy(update={"sequence": feed.sequence + 1})).status
        == "committed"
    )
    with ledger._connect() as db:
        assert first < generation(db)
        assert (stamp(db) != witness) is shared
    with patch.object(
        policy_ledger, "account_exposure", wraps=policy_ledger.account_exposure
    ) as read:
        reference = ledger._prepare_account(account)
        reference_reads = read.call_count
        with patch.object(policy_ledger, "generation", stamp):
            candidate = reader._prepare_account(account)
        candidate_reads = read.call_count - reference_reads
    assert candidate == reference
    assert reference_reads == 1 and candidate_reads == int(shared)
    if shared:
        assert candidate is None
    else:
        assert candidate == before
    evidence(
        "scoped_shared" if shared else "scoped_independent",
        reference_reads=reference_reads,
        candidate_reads=candidate_reads,
        target_ready=candidate is not None,
    )


def test_warm_context_does_not_prove_publication_time_after_clock_regression(tmp_path):
    path = tmp_path / "clock.sqlite"
    db, (item,), _, ((_, pair, prior),), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    clock = db._clock
    clock.at += timedelta(seconds=2)
    successor = tuple(
        feed.model_copy(update={"sequence": feed.sequence + 1, "received_at": clock.at})
        for feed in pair
    )
    for feed in successor:
        assert db.observe_exposure(feed).status == "committed"
    obs = env["observation"](
        item, successor, sequence=prior.sequence + 1, predecessor=record_digest(prior)
    )
    assert db.observe_guardian(obs).reason == "verified_observation"
    offer = env["FIXTURE"]["admission"](item, successor)
    account = offer.request.session.account
    assert db._prepare_account(account) is not None
    clock.at -= timedelta(seconds=1)
    warmed = db._prepare_account(account)
    cold = GuardianLedger(path, clock, db.trust)._prepare_account(account)
    assert warmed is not None and cold is None
    assert db._prepare_from_account(offer, warmed) is None
    result = db.reserve_policy(offer)
    assert (result.status, result.reason) == ("denied", "guardian_stale_evidence")
    assert db.reconcile(offer.request).status == "absent"
    evidence(
        "regressed_clock",
        warm_derived_context=True,
        cold_context=False,
        canonical_preflight=False,
        reservation=result.reason,
    )


def profile_prepare(ledger, offer, state, *, reuse):
    calls = Counter()
    canonical = policy_ledger.authorize_integrated

    def connect(*args, **kwargs):
        db = STORAGE["connector"](*args, **kwargs)
        db.set_trace_callback(lambda sql: calls.update([sql.split()[0].upper()]))
        return db

    def evaluate(db, key, *args, **kwargs):
        # Only this probe supplies a cached context. The normal preparation,
        # version, session and Guardian checks still precede this call.
        assert versions(db, key, state.budget.portfolio_id) == state.version
        return canonical(db, key, *args, context=state.exposure, **kwargs)

    profile = cProfile.Profile()
    with (
        patch.object(sqlite3, "connect", connect),
        patch.object(policy_ledger, "authorize_integrated", evaluate if reuse else canonical),
    ):
        prepared = profile.runcall(ledger._prepare_from_account, offer, state)
    functions = Counter()
    for item in profile.getstats():
        if hasattr(item.code, "co_name"):
            functions[item.code.co_name] += item.callcount
    return prepared, {
        "selects": calls["SELECT"],
        "canonical_bytes": functions["canonical_bytes"],
        "record_digest": functions["record_digest"],
        "portfolio_exposure": functions["portfolio_exposure"],
        "authorize_integrated": functions["authorize_integrated"],
    }


def test_preflight_context_reuses_same_snapshot_only(tmp_path):
    path = tmp_path / "context.sqlite"
    db, (left, right), _, parts, env = BENCH["seed"](path, 2, 0, True, "manual", False)
    admission = env["FIXTURE"]["admission"]
    offer = admission(left, parts[0][1])
    state = db._prepare_account(offer.request.session.account)
    assert state is not None
    reference, cold = profile_prepare(db, offer, state, reuse=False)
    candidate, reuse = profile_prepare(db, offer, state, reuse=True)
    assert candidate == reference and reference is not None
    assert cold["selects"] > reuse["selects"]
    assert cold["canonical_bytes"] > reuse["canonical_bytes"]
    assert cold["portfolio_exposure"] == 1 and reuse["portfolio_exposure"] == 0
    assert cold["authorize_integrated"] == reuse["authorize_integrated"] == 1

    peer = admission(right, parts[1][1])
    assert db.reserve_policy(peer).status == "committed"
    refreshed = db._prepare_account(offer.request.session.account)
    assert refreshed is not None and refreshed.version != state.version
    assert refreshed.portfolio_used > state.portfolio_used
    # Never substitute the old context after a peer commit. Compare a fresh
    # snapshot with the ordinary stale-peer preparation path.
    stale_path = db._prepare_from_account(offer, state)
    fresh_reference, _ = profile_prepare(db, offer, refreshed, reuse=False)
    fresh_candidate, _ = profile_prepare(db, offer, refreshed, reuse=True)
    assert fresh_candidate == fresh_reference == stale_path
    assert fresh_candidate is not None
    assert fresh_candidate.portfolio_used == refreshed.portfolio_used
    assert db.reconcile(offer.request).status == "absent"
    db._clock.at = refreshed.expires
    with patch.object(policy_ledger, "authorize_integrated") as evaluate:
        assert db._prepare_from_account(offer, refreshed) is None
        evaluate.assert_not_called()
    evidence("preflight", reference=cold, reuse=reuse, peer_rebuilt=True, expired_withheld=True)


def cohorts(ledger, offers, cap):
    keys = tuple(_account_key(offer.request.session.account) for offer in offers)
    mapping = ledger._account_portfolios(keys)
    if mapping is None or None in mapping or len(set(keys)) != len(keys):
        return None
    domains = {}
    for index, portfolio in enumerate(mapping):
        domains.setdefault(portfolio, []).append(index)
    if any(len(group) > cap for group in domains.values()):
        return None
    return tuple(tuple(group) for group in domains.values())


def reserve_cohorts(ledger, writer, offers, cap, *, before=lambda index: None):
    """Test-only composition of existing batch jobs, one represented domain per job."""
    groups = cohorts(ledger, offers, cap)
    if groups is None:
        return (LedgerResult("denied", "probe_cohort_outside_bound"),) * len(offers)
    results = [LedgerResult("busy", "probe_unattempted") for _ in offers]
    cache = PreparedAccounts(ledger)
    for number, indices in enumerate(groups):
        before(number)
        members = tuple(offers[index] for index in indices)
        for member in members:
            cache.refresh(member.request.session.account)
        outcome = writer.reserve_batch(cache.prepare(members)).results
        if len(outcome) != len(indices):
            if len(outcome) == 1 and outcome[0].reason in {
                "policy_batch_expired",
                "guardian_expired_at_commit",
            }:
                outcome = outcome * len(indices)
            else:
                outcome = (LedgerResult("unknown", "probe_group_cardinality_uncertain"),) * len(
                    indices
                )
        for index, result in zip(indices, outcome, strict=True):
            results[index] = result
        if any(item.status == "unknown" for item in outcome):
            break
    return tuple(results)


def grouped_fixture(path, domains, *, shared_cap="10000", auxiliary=False, member_limit=None):
    env = runpy.run_path(str(ROOT / "tests/unit/test_guardian.py"))
    fixture = env["FIXTURE"]
    extra = ()
    if member_limit is not None:
        check = MeasurementCheck(
            schema_version=1,
            type="measurement",
            topic="portfolio_risk",
            target="portfolio",
            limit=Money(schema_version=1, unit="cash", currency="USD", amount=member_limit),
            breach_when="ge",
        )
        extra = (
            fixture["entry"](
                check, rule_id="portfolio-risk", family="portfolio_risk", rule_type="portfolio_risk"
            ),
        )
    kits = tuple(
        fixture["prepare"](f"bounded-{index}", extra=extra)
        for index in range(len(domains) + auxiliary)
    )
    initial, clock = fixture["open_ledger"](path, kits)
    db = GuardianLedger(path, clock, initial.trust)
    assert db.enable_guardian().status == "committed"
    offers, ready = [], []
    for kit, domain in zip(kits[: len(domains)], domains, strict=True):
        item = fixture["install"](db, clock, kit, portfolio=domain, shared_cap=shared_cap)
        _, pair, _ = env["healthy"](db, item)
        ready.append(item)
        offers.append(fixture["admission"](item, pair))
    protection = None
    if auxiliary:
        item = fixture["install"](db, clock, kits[-1])
        inventory = runpy.run_path(str(ROOT / "scripts/benchmark_policy_integration.py"))[
            "inventory"
        ]
        (position,) = inventory(item, 1)
        state = env["healthy"](db, item, members=(position,))
        protection = BENCH["protect_once"](db, item, state, position, env)
    return db, tuple(offers), ready, env, protection


def test_reuse_rebuilds_member_context_when_peer_reserves(tmp_path):
    path = tmp_path / "portfolio-members.sqlite"
    db, (offer, peer), _, _, _ = grouped_fixture(path, ("members", "members"), member_limit="15")
    account = offer.request.session.account
    key = _account_key(account)
    original = db._prepare_account(account)
    assert original is not None and original.exposure.needs_members
    with db._connect() as conn:
        stamp = scoped_witness(conn, key, "members", needs_members=True)
    reference, _ = profile_prepare(db, offer, original, reuse=False)
    prepared, _ = profile_prepare(db, offer, original, reuse=True)
    assert prepared == reference and prepared is not None
    assert db.reserve_policy(peer).status == "committed"
    with db._connect() as conn:
        new_stamp = scoped_witness(conn, key, "members", needs_members=True)
    assert new_stamp != stamp and new_stamp[1] != stamp[1]
    fresh = db._prepare_account(account)
    assert fresh is not None
    assert len(fresh.exposure.portfolio_members) == len(original.exposure.portfolio_members) + 1
    reference, _ = profile_prepare(db, offer, fresh, reuse=False)
    prepared, _ = profile_prepare(db, offer, fresh, reuse=True)
    assert prepared is reference is None
    assert db._prepare_from_account(offer, original) is None
    refusal = db.reserve_policy(offer)
    assert (refusal.status, refusal.reason) == ("denied", "no_discrete_profile_satisfies_policy")
    assert db.balances(account)[1].total == 10
    assert db.reconcile(offer.request).status == "absent"
    STORAGE["check_liabilities"](db)
    evidence(
        "portfolio_member_rule",
        peer_added=True,
        stale_witness_rejected=True,
        refusal=refusal.reason,
    )


def test_bounded_groups_keep_shared_liability_and_original_result_order(tmp_path):
    path = tmp_path / "bounds.sqlite"
    db, offers, _, _, _ = grouped_fixture(
        path, ("shared", "independent", "shared"), shared_cap="15"
    )
    assert cohorts(db, offers, 2) == ((0, 2), (1,))
    writer = PriorityGuardianWriter(db, regular=2, protective=2)
    try:
        refused = reserve_cohorts(db, writer, offers, 1)
        assert [r.reason for r in refused] == ["probe_cohort_outside_bound"] * 3
        assert all(db.reconcile(item.request).status == "absent" for item in offers)
        outcomes = reserve_cohorts(db, writer, offers, 2)
    finally:
        assert writer.close()
    assert [result.status for result in outcomes] == ["committed", "committed", "denied"]
    restarted = GuardianLedger(path, db._clock, db.trust)
    assert [restarted.reconcile(item.request).status for item in offers] == [
        "replayed",
        "replayed",
        "absent",
    ]
    assert [restarted.balances(item.request.session.account)[0].total for item in offers] == [
        10,
        10,
        0,
    ]
    assert restarted.balances(offers[2].request.session.account)[1].total == 10
    STORAGE["check_liabilities"](restarted)
    evidence(
        "bounded_shared",
        groups=[[0, 2], [1]],
        statuses=[r.status for r in outcomes],
        shared_exact=10,
    )


@pytest.mark.parametrize("fault", ["kill", "expiry", "lost_ack"])
def test_group_boundaries_preserve_prefix_and_recovery(tmp_path, monkeypatch, fault):
    path = tmp_path / "fault.sqlite"
    db, offers, items, env, _ = grouped_fixture(path, ("first", "second", "second", "third"))
    commit = ledger_storage._commit
    commits = []

    def lost_ack(conn):
        commit(conn)
        commits.append(1)
        if len(commits) == 2:
            raise sqlite3.OperationalError("synthetic group acknowledgement lost after commit")

    def between(index):
        if index != 1:
            return
        if fault == "kill":
            assert env["control"](db, items[1], "kill", "group-boundary-kill").status == "committed"
        elif fault == "expiry":
            db._clock.at = offers[1].request.expires_at + timedelta(seconds=1)

    if fault == "lost_ack":
        monkeypatch.setattr(ledger_storage, "_commit", lost_ack)
    writer = PriorityGuardianWriter(db, regular=2, protective=2)
    try:
        outcomes = reserve_cohorts(db, writer, offers, 2, before=between)
    finally:
        assert writer.close()
    assert outcomes[0].status == "committed"
    reopened = GuardianLedger(path, db._clock, db.trust)
    recovered = [reopened.reconcile(item.request).status for item in offers]
    if fault == "lost_ack":
        assert [r.status for r in outcomes] == ["committed", "unknown", "unknown", "busy"]
        assert outcomes[-1].reason == "probe_unattempted" and len(commits) == 2
        assert recovered == ["replayed", "replayed", "replayed", "absent"]
        assert reopened.balances(offers[1].request.session.account)[1].total == 20
    elif fault == "kill":
        assert outcomes[1].reason == "guardian_kill"
        assert recovered == ["replayed", "absent", "replayed", "replayed"]
    else:
        assert all(r.status == "denied" for r in outcomes[1:])
        assert recovered == ["replayed", "absent", "absent", "absent"]
    STORAGE["check_liabilities"](reopened)
    evidence("group_" + fault, reasons=[r.reason for r in outcomes], recovery=recovered)


def test_expiry_inside_group_rolls_back_a_provisional_reservation(tmp_path, monkeypatch):
    path = tmp_path / "expiry.sqlite"
    db, offers, _, _, _ = grouped_fixture(path, ("prefix", "later", "later"))
    reserve = db._reserve
    provisional = []

    def expire_after_first_shared(request, **kwargs):
        result = reserve(request, **kwargs)
        if request == offers[1].request and result.status == "committed":
            provisional.append(result.intent.intent_id)
            db._clock.at = result.intent.expires_at
        return result

    monkeypatch.setattr(db, "_reserve", expire_after_first_shared)
    writer = PriorityGuardianWriter(db, regular=2, protective=2)
    try:
        results = reserve_cohorts(db, writer, offers, 2)
    finally:
        assert writer.close()
    assert len(provisional) == 1
    assert [item.reason for item in results] == [
        "reserved",
        "policy_batch_expired",
        "policy_batch_expired",
    ]
    reopened = GuardianLedger(path, db._clock, db.trust)
    recovered = [reopened.reconcile(item.request).status for item in offers]
    assert recovered == ["replayed", "absent", "absent"]
    assert reopened.balances(offers[1].request.session.account)[1].total == 0
    STORAGE["check_liabilities"](reopened)
    evidence("expiry_inside_group", reasons=[r.reason for r in results], recovery=recovered)


def test_protection_runs_between_existing_batch_commits(tmp_path, monkeypatch):
    path = tmp_path / "protect.sqlite"
    db, offers, _, _, (action, adapter) = grouped_fixture(
        path, ("shared", "shared", "other"), auxiliary=True
    )
    entered, release = Event(), Event()
    order = []
    commit_batch = db._write_batch
    protect = db.step_protection

    def capture_batch(operation):
        result = commit_batch(operation)
        order.append("batch_" + str(len(result)))
        if len(order) == 1:
            entered.set()
            assert release.wait(5)
        return result

    def capture_protection(*args):
        result = protect(*args)
        order.append("protection")
        return result

    monkeypatch.setattr(db, "_write_batch", capture_batch)
    monkeypatch.setattr(db, "step_protection", capture_protection)
    writer = PriorityGuardianWriter(db, regular=2, protective=2)
    with ThreadPoolExecutor(max_workers=2) as clients:
        try:
            running = clients.submit(reserve_cohorts, db, writer, offers, 2)
            assert entered.wait(5)
            queued = clients.submit(
                writer.protect, action.session, action.request_id, adapter, timeout=5
            )
            with writer._monitor:
                assert writer._monitor.wait_for(lambda: bool(writer._work[1]), timeout=5)
            release.set()
            assert queued.result(timeout=6).result.status == "committed"
            assert all(item.status == "committed" for item in running.result(timeout=12))
        finally:
            release.set()
            assert writer.close(timeout=5)
    assert order == ["batch_2", "protection", "batch_1"]
    reopened = GuardianLedger(path, db._clock, db.trust)
    assert reopened.protective_intent(action.session, action.request_id) is not None
    assert all(reopened.reconcile(item.request).status == "replayed" for item in offers)
    STORAGE["check_liabilities"](reopened)
    evidence("protection", ordering=order)
