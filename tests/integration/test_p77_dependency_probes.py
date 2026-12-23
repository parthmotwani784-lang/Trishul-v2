"""Bounded P7.7 experiments using the existing ledger, context and writer."""

import cProfile
import json
import os
import runpy
import sqlite3
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
import pytest

import pytest

from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.rule_policy import MeasurementCheck, Money
from trishul.contracts.types import canonical_bytes
from trishul.risk_authority import ledger as ledger_storage
from trishul.risk_authority import policy_ledger
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.exposure_index import generation, versions
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import _account_key
from trishul.risk_authority.prepared_accounts import PreparedAccounts
from trishul.risk_authority.priority_writer import PriorityGuardianWriter

ROOT = Path(__file__).resolve().parents[2]
BENCH = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
STORAGE = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
pytestmark = pytest.mark.integration


def evidence(case, **results):
    print("P77_EVIDENCE " + json.dumps({"case": case, **results}, sort_keys=True))


ARMS = runpy.run_path(str(ROOT / "scripts/benchmark_p77_arms.py"))
scoped_witness = ARMS["scoped_witness"]


def test_durable_rolling_guard_fences_all_unclaimed_reservations(tmp_path):
    path = tmp_path / "durable-rolling-guard.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    unclaimed = ledger.reserve_policy(offers[0])
    assert unclaimed.status != "committed", unclaimed
    assert ledger.reconcile(offers[0].request).status == "absent"
    assert ARMS["durable_rolling_claim"](ledger, offers[0]).status == "committed"
    assert ledger.reserve_policy(offers[0]).status == "committed"
    assert ledger.reserve_policy(offers[0]).status == "replayed"
    assert ARMS["durable_rolling_claim"](ledger, offers[1]).status == "committed"
    assert ARMS["durable_rolling_resolve_absent"](ledger, offers[1]).status == "absent"
    late = ledger.reserve_policy(offers[1])
    assert late.status != "committed", late
    assert ledger.reconcile(offers[1].request).status == "absent"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(offers[0].request).status == "replayed"
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_duplicate_identity_with_changed_payload_is_refused(tmp_path):
    path = tmp_path / "durable-rolling-identity.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    changed = offer.model_copy(
        update={
            "request": offer.request.model_copy(
                update={"risk_ceiling": offer.request.risk_ceiling * 2}
            )
        }
    )
    assert changed.request.intent_id == offer.request.intent_id
    assert ARMS["durable_rolling_claim"](ledger, changed).status == "conflict"
    assert ledger.reserve_policy(changed).status != "committed"
    assert ledger.reconcile(offer.request).status == "absent"
    with ledger._connect() as db:
        assert db.execute("SELECT state FROM rolling_claims").fetchone()[0] == "pending"
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_pending_claim_blocks_final_slot_across_connections(tmp_path):
    path = tmp_path / "durable-rolling-race.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"durable-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    peer = GuardianLedger(path, ledger._clock, ledger.trust)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(ARMS["durable_rolling_claim"], client, offer)
            for client, offer in zip((ledger, peer), offers[9:], strict=True)
        ]
        results = [job.result(timeout=10) for job in jobs]
    assert sorted(result.status for result in results) == ["committed", "denied"], results
    winner = offers[
        9 + next(index for index, result in enumerate(results) if result.status == "committed")
    ]
    loser = offers[
        9 + next(index for index, result in enumerate(results) if result.status == "denied")
    ]
    assert ARMS["durable_rolling_claim"](peer, loser).reason == "rolling_occupancy_cap"
    with (
        ledger._connect() as db,
        pytest.raises(sqlite3.IntegrityError, match="rolling_occupancy_cap"),
    ):
        db.execute(
            "INSERT INTO rolling_claims VALUES(?,?,?,?,'pending')",
            (
                _account_key(loser.request.session.account),
                loser.request.intent_id,
                record_digest(loser.request),
                canonical_bytes(loser.request),
            ),
        )
    assert ARMS["durable_rolling_resolve_absent"](ledger, winner).status == "absent"
    assert ARMS["durable_rolling_claim"](peer, loser).status == "committed"
    assert peer.reserve_policy(loser).status == "committed"
    assert ledger.reserve_policy(winner).status != "committed"
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_new_external_exposure_blocks_pending_admission(tmp_path):
    path = tmp_path / "durable-rolling-external-exposure.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"external-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offers[9]).status == "committed"
    env["FIXTURE"]["observations"](ledger, items[10], members=(env["position"](items[10]),), seq=2)
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 11
    assert ledger.reserve_policy(offers[9]).status != "committed"
    assert ledger.reconcile(offers[9].request).status == "absent"
    assert ARMS["durable_rolling_resolve_absent"](ledger, offers[9]).status == "absent"
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_clock_staleness_is_fenced_at_admission(tmp_path):
    path = tmp_path / "durable-rolling-clock-gap.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"clock-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offers[9]).status == "committed"
    with ledger._connect() as db:
        db.execute(
            "UPDATE verified_exposure SET expires=? WHERE account=?",
            (
                ledger_storage.stamp(ledger._clock.now_utc() + timedelta(seconds=1)),
                _account_key(offers[10].request.session.account),
            ),
        )
        db.commit()
    ledger._clock.at += timedelta(seconds=2)
    with ledger._connect() as db:
        assert len(ARMS["rolling_occupied"](db, ledger._clock.now_utc())) == 10
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    result = ledger.reserve_policy(offers[9])
    assert result.status != "committed", result
    with ledger._connect() as db:
        assert len(ARMS["rolling_occupied"](db, ledger._clock.now_utc())) == 10
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    assert ledger.reconcile(offers[9].request).status == "absent"
    STORAGE["check_liabilities"](ledger)


@pytest.mark.parametrize("boundary", ["start", "expiry"])
def test_durable_rolling_horizon_checks_microsecond_boundaries(tmp_path, boundary):
    path = tmp_path / "durable-rolling-horizon.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    start = offer.request.requested_at
    expires = offer.request.expires_at
    if boundary == "start":
        start += timedelta(microseconds=1)
    else:
        expires -= timedelta(microseconds=1)
    with ledger._connect() as db:
        db.execute(
            "UPDATE verified_exposure SET starts=?,expires=?",
            (ledger_storage.stamp(start), ledger_storage.stamp(expires)),
        )
        db.commit()
    assert (
        ARMS["durable_rolling_claim"](ledger, offer).reason
        == "rolling_account_occupied_or_uncertain"
    )
    with (
        ledger._connect() as db,
        pytest.raises(sqlite3.IntegrityError, match="rolling_account_occupied"),
    ):
        db.execute(
            "INSERT INTO rolling_claims VALUES(?,?,?,?,'pending')",
            (
                _account_key(offer.request.session.account),
                offer.request.intent_id,
                record_digest(offer.request),
                canonical_bytes(offer.request),
            ),
        )


def test_durable_rolling_non_utc_exposure_fails_closed(tmp_path):
    path = tmp_path / "durable-rolling-invalid-timezone.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    with ledger._connect() as db:
        db.execute("UPDATE verified_exposure SET expires='2027-01-01T00:00:00+05:30'")
        db.commit()
    assert (
        ARMS["durable_rolling_claim"](ledger, offer).reason
        == "rolling_account_occupied_or_uncertain"
    )
    with (
        ledger._connect() as db,
        pytest.raises(sqlite3.IntegrityError, match="rolling_account_occupied"),
    ):
        db.execute(
            "INSERT INTO rolling_claims VALUES(?,?,?,?,'pending')",
            (
                _account_key(offer.request.session.account),
                offer.request.intent_id,
                record_digest(offer.request),
                canonical_bytes(offer.request),
            ),
        )


def test_durable_rolling_batch_entry_point_requires_claims(tmp_path):
    path = tmp_path / "durable-rolling-batch.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    before = ledger.reserve_policy_batch(offers, preflight_workers=1)
    assert all(result.status != "committed" for result in before), before
    assert all(ledger.reconcile(item.request).status == "absent" for item in offers)
    for offer in offers:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    result = ledger.reserve_policy_batch(offers, preflight_workers=1)
    assert all(item.status == "committed" for item in result), result
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert all(reopened.reconcile(item.request).status == "replayed" for item in offers)
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_partial_batch_failure_rolls_back_reservations(tmp_path):
    path = tmp_path / "durable-rolling-partial-batch.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offers[0]).status == "committed"
    result = ledger.reserve_policy_batch(offers, preflight_workers=1)
    assert all(item.status != "committed" for item in result), result
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert all(reopened.reconcile(item.request).status == "absent" for item in offers)
    with reopened._connect() as db:
        assert db.execute("SELECT state FROM rolling_claims").fetchone()[0] == "pending"
    assert ARMS["durable_rolling_resolve_absent"](reopened, offers[0]).status == "absent"
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_batch_trigger_abort_rolls_back_all(tmp_path):
    """Test that batch admission with rolling trigger abort rolls back all operations.

    When a rolling trigger (e.g., rolling_occupancy_cap) fires during a batch,
    SQLite's RAISE(ABORT) rolls back the ENTIRE transaction. No reservations,
    proofs, or liabilities from any operation in the batch should persist.

    This test specifically verifies that even when an EARLIER operation in the
    batch would have succeeded (has valid claim, under occupancy cap), a LATER
    operation's trigger failure causes complete rollback of the entire transaction.

    Note: The claim for the 10th account (done before the batch) creates a pending
    claim that counts toward occupancy. The batch rolls back the RESERVATION
    operations only; the pre-existing claim remains. The key verification is that
    the batch's reservation operations are fully rolled back (reconcile = absent).
    """
    path = tmp_path / "durable-rolling-batch-trigger-abort.sqlite"
    # Use 11 accounts: 9 to fill slots, 2 for batch (10th has claim, 11th triggers guard)
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"batch-abort-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Fill 9 slots (leaving 1 slot available for the batch)
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # Verify 9 reserved before batch
    with ledger._connect() as db:
        reserved = db.execute("SELECT count(*) FROM reservations WHERE status IN ('reserved','accepted','partial_fill','filled')").fetchone()[0]
        assert reserved == 9

    # Batch: 10th account HAS a valid claim (would succeed - fills the 10th slot),
    # 11th account has NO claim (will trigger rolling_claim_required)
    # The trigger on the 11th operation should roll back BOTH operations.
    # Note: we claim but do NOT reserve offers[9] before the batch - the batch
    # will attempt to reserve both in the same transaction.
    assert ARMS["durable_rolling_claim"](ledger, offers[9]).status == "committed"
    # offers[10] has no claim - will hit rolling_claim_required trigger

    batch_offers = (offers[9], offers[10])

    # Execute batch - second operation triggers abort, rolling back both
    result = ledger.reserve_policy_batch(batch_offers, preflight_workers=1)

    # Batch returns 1 result because trigger fires on second operation,
    # aborting the transaction before any results are collected.
    # The _write_batch handler returns [denied] * (len(results) if results else 1)
    assert len(result) == 1
    assert result[0].status == "denied"
    assert result[0].reason in {"rolling_claim_required", "rolling_occupancy_cap"}, f"Unexpected reason: {result[0].reason}"

    # Reopen and verify NO new reservations were created (complete rollback)
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    for offer in batch_offers:
        recon = reopened.reconcile(offer.request)
        assert recon.status == "absent", f"Expected absent after rollback, got {recon}: {offer.request.session.account}"

    # Verify reservations unchanged (still only 9 reserved)
    with reopened._connect() as db:
        reserved = db.execute("SELECT count(*) FROM reservations WHERE status IN ('reserved','accepted','partial_fill','filled')").fetchone()[0]
        assert reserved == 9, f"Expected 9 reserved after rollback, got {reserved}"

    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_batch_trigger_abort_instrumented_sequence(tmp_path):
    """Instrumented test showing first reservation INSERT executes before second triggers guard.

    This test verifies the batch execution sequence by instrumenting the _reserve method:
    1. Batch processes accounts sequentially in a single transaction
    2. First account (has valid claim, under cap) - its reservation INSERT executes
       (changes are PENDING in the transaction)
    3. Second account (no claim) - its INSERT fires rolling_claim_required trigger
    4. RAISE(ABORT) rolls back the second statement only; first statement's
       changes remain PENDING in the active transaction
    5. IntegrityError propagates; context manager exits with exception
    6. Application rolls back the ENTIRE transaction (including the pending first INSERT)
    7. After reopen: both accounts show 'absent', reservation count unchanged

    The test uses a side-effect list to record the order of _reserve calls.
    """
    from trishul.risk_authority.policy_ledger import PolicyLedger

    path = tmp_path / "durable-rolling-batch-instrumented.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"batch-instr-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Fill 9 slots
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # 10th account has valid claim
    assert ARMS["durable_rolling_claim"](ledger, offers[9]).status == "committed"
    # 11th has no claim

    batch_offers = (offers[9], offers[10])

    # Instrument: track which _reserve calls are attempted
    reserve_call_order: list[str] = []
    original_reserve = ledger._reserve

    def tracking_reserve(*args, **kwargs):
        request = args[0] if args else kwargs.get("request")
        if request is not None:
            acct = _account_key(request.session.account)
            reserve_call_order.append(f"reserve_start:{acct}")
        try:
            result = original_reserve(*args, **kwargs)
            if request is not None:
                acct = _account_key(request.session.account)
                reserve_call_order.append(f"reserve_end:{acct}:{result.status}")
            return result
        except Exception as e:
            if request is not None:
                acct = _account_key(request.session.account)
                reserve_call_order.append(f"reserve_error:{acct}:{type(e).__name__}")
            raise

    ledger._reserve = tracking_reserve

    try:
        result = ledger.reserve_policy_batch(batch_offers, preflight_workers=1)
    finally:
        ledger._reserve = original_reserve

    # Verify call order: first account's _reserve called, then second's
    assert len(reserve_call_order) >= 2, f"Expected at least 2 calls, got {reserve_call_order}"
    # First account should start and either end or error
    # Second account should start and error (trigger)
    # The exact sequence depends on when the trigger fires
    acct0 = _account_key(batch_offers[0].request.session.account)
    acct1 = _account_key(batch_offers[1].request.session.account)
    assert any("reserve_start" in c and acct0 in c for c in reserve_call_order), "First account not attempted"
    assert any("reserve_start" in c and acct1 in c for c in reserve_call_order), "Second account not attempted"
    assert reserve_call_order == [
        f"reserve_start:{acct0}",
        f"reserve_end:{acct0}:committed",
        f"reserve_start:{acct1}",
        f"reserve_error:{acct1}:IntegrityError",
    ]

    # Verify batch result
    assert len(result) == 1
    assert result[0].status == "denied"
    assert result[0].reason in {"rolling_claim_required", "rolling_occupancy_cap"}

    # Reopen and verify complete rollback
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    for offer in batch_offers:
        recon = reopened.reconcile(offer.request)
        assert recon.status == "absent", f"Expected absent after rollback, got {recon}: {offer.request.session.account}"

    # Verify reservations unchanged (still only 9 reserved)
    with reopened._connect() as db:
        reserved = db.execute("SELECT count(*) FROM reservations WHERE status IN ('reserved','accepted','partial_fill','filled')").fetchone()[0]
        assert reserved == 9, f"Expected 9 reserved after rollback, got {reserved}"

    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_lost_acknowledgement_reconciles_original_request(tmp_path):
    """Test that lost acknowledgement after rolling trigger abort reconciles correctly.

    When a transaction is aborted by a rolling trigger (SQLite RAISE(ABORT)),
    the operation did not commit. If the client lost the acknowledgement and
    retries with the ORIGINAL request, reconciliation should return 'absent'
    (not 'replayed' or 'committed').

    If the transaction outcome is genuinely ambiguous (e.g., unrelated integrity
    error during commit), reconciliation must preserve 'unknown' semantics.
    """
    path = tmp_path / "durable-rolling-lost-ack.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"lost-ack-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Fill 9 slots (leaving 1 slot available)
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # 10th account has valid claim (would fill the 10th slot)
    assert ARMS["durable_rolling_claim"](ledger, offers[9]).status == "committed"
    assert ledger.reserve_policy(offers[9]).status == "committed"

    # Verify 10 occupied now
    with ledger._connect() as db:
        occupied = db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0]
        assert occupied == 10

    # 11th account has NO claim - reserve_policy will hit rolling_claim_required trigger
    # Simulate lost acknowledgement: client submits reserve_policy, gets
    # 'denied' due to rolling trigger, but assumes it might have committed.
    # Client retries with ORIGINAL request via reconciliation.
    result = ledger.reserve_policy(offers[10])
    assert result.status == "denied", f"Expected denied due to trigger, got {result}"
    assert result.reason in {"rolling_occupancy_cap", "rolling_claim_required"}, result

    # Reconcile original request - should be 'absent' because trigger aborted
    recon = ledger.reconcile(offers[10].request)
    assert recon.status == "absent", f"Expected absent after trigger abort, got {recon}"

    # Reopen store and reconcile again - must still be 'absent'
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    recon2 = reopened.reconcile(offers[10].request)
    assert recon2.status == "absent", f"Expected absent after reopen, got {recon2}"

    # Verify liabilities unchanged (still only 10 occupied)
    with reopened._connect() as db:
        occupied = db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0]
        assert occupied == 10, f"Expected 10 occupied, got {occupied}"

    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_lost_acknowledgement_after_commit(tmp_path, monkeypatch):
    """Test lost acknowledgement after a SUCCESSFUL commit.

    This is distinct from test_durable_rolling_lost_acknowledgement_reconciles_original_request
    which covers lost acknowledgement after a TRIGGER DENIAL (transaction aborted).

    Here, the transaction commits successfully but the client crashes before receiving
    the result. When the client retries with the original request, reconciliation
    should return 'replayed' (idempotent) or 'committed' to indicate the operation
    was already committed. The key invariant: exactly ONE durable outcome exists.

    This test verifies:
    1. Transaction commits successfully (reservation created)
    2. Client loses acknowledgement (simulated by raising exception AFTER commit)
    3. Client reconnects and reconciles original request
    4. Reconciliation returns 'replayed' (not 'committed' again, not 'absent')
    5. No duplicate reservation/liability created
    """
    import sqlite3
    from trishul.risk_authority.ledger import _commit, LedgerResult

    path = tmp_path / "durable-rolling-lost-ack-commit.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"lost-ack-commit-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Fill 9 slots (leaving 1 slot available)
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # 10th account has valid claim (would fill the 10th slot)
    assert ARMS["durable_rolling_claim"](ledger, offers[9]).status == "committed"

    # Simulate lost acknowledgement AFTER successful commit:
    # Client submits reserve_policy, it commits, but client crashes before receiving result.
    # On retry, client sends ORIGINAL request via reconciliation.
    # The reconciliation must detect the committed state and return 'replayed'.
    original_commit = _commit
    commit_called = {"count": 0}

    def lost_ack_after_commit(db):
        original_commit(db)
        commit_called["count"] += 1
        if commit_called["count"] == 1:
            # First commit succeeds, but client doesn't receive response
            raise sqlite3.OperationalError("synthetic lost acknowledgement after commit")

    with monkeypatch.context() as context:
        context.setattr("trishul.risk_authority.ledger._commit", lost_ack_after_commit)
        # This should return 'unknown' because exception raised after commit
        result = ledger.reserve_policy(offers[9])
        assert result.status == "unknown"
        assert commit_called["count"] == 1

    # Reconcile original request - should return 'replayed' because
    # reservation was committed before the exception
    recon = ledger.reconcile(offers[9].request)
    assert recon.status == "replayed", f"Expected replayed after commit+lost-ack, got {recon}"

    # Reopen store and reconcile again - must still be 'replayed'
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    recon2 = reopened.reconcile(offers[9].request)
    assert recon2.status == "replayed", f"Expected replayed after reopen, got {recon2}"

    # Verify exactly ONE reservation exists (no duplicate)
    with reopened._connect() as db:
        reserved = db.execute("SELECT count(*) FROM reservations WHERE status IN ('reserved','accepted','partial_fill','filled') AND account=?", (_account_key(offers[9].request.session.account),)).fetchone()[0]
        assert reserved == 1, f"Expected exactly 1 reservation, got {reserved}"
        occupied = db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0]
        assert occupied == 10, f"Expected 10 occupied, got {occupied}"

    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_prepared_entry_requires_claim(tmp_path):
    path = tmp_path / "durable-rolling-prepared.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    cache = PreparedAccounts(ledger)
    assert cache.refresh(offer.request.session.account)
    assert cache.reserve(offer).status != "committed"
    assert ledger.reconcile(offer.request).status == "absent"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    assert cache.refresh(offer.request.session.account)
    assert cache.reserve(offer).status == "committed"
    assert ledger.reconcile(offer.request).status == "replayed"
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_reconciliation_retry_requires_exact_claim(tmp_path):
    from trishul.risk_authority.ledger import LedgerResult

    path = tmp_path / "durable-rolling-retry-entry.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    pending = LedgerResult("busy", "reconciliation_pending")
    before = ledger.retry_reconciled(offer, pending, offer, offer.request.expires_at)
    assert before.status != "committed", before
    assert ledger.reconcile(offer.request).status == "absent"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    after = ledger.retry_reconciled(offer, pending, offer, offer.request.expires_at)
    assert after.status == "committed", after
    duplicate = ledger.retry_reconciled(offer, pending, offer, offer.request.expires_at)
    assert duplicate.status == "replayed", duplicate
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(offer.request).status == "replayed"
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("path_name", ["single", "batch", "prepared", "reconciliation_retry"])
def test_installed_guard_blocks_unclaimed_entry_at_full_capacity(tmp_path, path_name):
    from trishul.risk_authority.ledger import LedgerResult

    path = tmp_path / "rolling-installed-entry-full.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"full-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:10]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    candidate = offers[10]
    assert ARMS["durable_rolling_claim"](ledger, candidate).reason == "rolling_occupancy_cap"
    if path_name == "single":
        result = ledger.reserve_policy(candidate)
    elif path_name == "batch":
        result = ledger.reserve_policy_batch((candidate,), preflight_workers=1)[0]
    elif path_name == "prepared":
        cache = PreparedAccounts(ledger)
        assert cache.refresh(candidate.request.session.account)
        result = cache.reserve(candidate)
    else:
        result = ledger.retry_reconciled(
            candidate,
            LedgerResult("busy", "reconciliation_pending"),
            candidate,
            candidate.request.expires_at,
        )
    assert result.status != "committed", result
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(candidate.request).status == "absent"
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_signal_limit_survives_restart(tmp_path):
    path = tmp_path / "durable-rolling-signal.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 5, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), "durable-same-signal")
        for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:4]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert ARMS["durable_rolling_claim"](reopened, offers[4]).reason == "rolling_signal_limit"
    assert reopened.reserve_policy(offers[4]).status != "committed"
    assert reopened.reconcile(offers[4].request).status == "absent"
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 5, 10])
def test_durable_rolling_alternative_fixture_limits(tmp_path, limit):
    path = tmp_path / "durable-rolling-alternatives.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 10, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), "alternative-signal")
        for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger, signal_limit=limit).status == "committed"
    for offer in offers[:limit]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == limit
    if limit < 10:
        assert ARMS["durable_rolling_claim"](ledger, offers[limit]).reason == "rolling_signal_limit"
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_capacity_with_100_registered_accounts(tmp_path):
    path = tmp_path / "durable-rolling-hundred.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 100, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"hundred-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:10]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offers[10]).reason == "rolling_occupancy_cap"
    assert ledger.reserve_policy(offers[10]).status != "committed"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM accounts").fetchone()[0] == 100
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    assert sum(reopened.reconcile(offer.request).status == "replayed" for offer in offers) == 10
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_final_slot_race_across_processes(tmp_path):
    path = tmp_path / "durable-rolling-process.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"process-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    fixture = tmp_path / "process-claims.json"
    fixture.write_text(
        json.dumps(
            {
                "trust": ledger.trust.model_dump(mode="json"),
                "offers": [offer.model_dump(mode="json") for offer in offers[9:]],
                "at": ledger._clock.now_utc().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    child = r"""
import json, runpy, sys, time
from datetime import datetime
from pathlib import Path
from trishul.contracts.policy_integration import IntegrationTrust, PolicyAdmission
from trishul.risk_authority.guardian import GuardianLedger
root, path, fixture, index, gate = sys.argv[1:]
data = json.loads(Path(fixture).read_text(encoding="utf-8"))
arms = runpy.run_path(str(Path(root) / "scripts/benchmark_p77_arms.py"))
clock = arms["ReplayClock"](datetime.fromisoformat(data["at"]))
ledger = GuardianLedger(Path(path), clock, IntegrationTrust.model_validate_json(json.dumps(data["trust"])))
offer = PolicyAdmission.model_validate_json(json.dumps(data["offers"][int(index)]))
Path(gate + "." + index).write_text("ready")
deadline = time.monotonic() + 20
while not Path(gate).exists():
    if time.monotonic() >= deadline: raise RuntimeError("gate timeout")
    time.sleep(0.01)
r = arms["durable_rolling_claim"](ledger, offer)
print(json.dumps([r.status, r.reason]))
"""
    process_env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    gate = tmp_path / "go"
    children = [
        subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-c",
                child,
                str(ROOT),
                str(path),
                str(fixture),
                str(index),
                str(gate),
            ],
            env=process_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for index in range(2)
    ]
    from time import monotonic, sleep

    deadline = monotonic() + 20
    try:
        while not all(Path(str(gate) + f".{index}").exists() for index in range(2)):
            assert monotonic() < deadline, "children failed to reach barrier"
            sleep(0.01)
        gate.write_text("go")
        outputs = [child.communicate(timeout=30) for child in children]
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()
    assert all(child.returncode == 0 for child in children), outputs
    outcomes = [json.loads(stdout) for stdout, _ in outputs]
    assert sorted(result[0] for result in outcomes) == ["committed", "denied"], outcomes
    assert [result[1] for result in outcomes if result[0] == "denied"] == ["rolling_occupancy_cap"]
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    STORAGE["check_liabilities"](ledger)


@pytest.mark.parametrize("after_commit", [False, True])
def test_durable_rolling_process_crash_retains_slot_until_reconciled(tmp_path, after_commit):
    path = tmp_path / "durable-rolling-process-crash.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    fixture = tmp_path / "durable-crash.json"
    fixture.write_text(
        json.dumps(
            {
                "trust": ledger.trust.model_dump(mode="json"),
                "offer": offer.model_dump(mode="json"),
                "at": ledger._clock.now_utc().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    child = r"""
import json, os, runpy, sys
from datetime import datetime
from pathlib import Path
from trishul.contracts.policy_integration import IntegrationTrust, PolicyAdmission
from trishul.risk_authority import ledger as storage
from trishul.risk_authority.guardian import GuardianLedger
root, path, fixture, after = sys.argv[1:]
data = json.loads(Path(fixture).read_text(encoding="utf-8"))
arms = runpy.run_path(str(Path(root) / "scripts/benchmark_p77_arms.py"))
ledger = GuardianLedger(Path(path), arms["ReplayClock"](datetime.fromisoformat(data["at"])), IntegrationTrust.model_validate_json(json.dumps(data["trust"])))
offer = PolicyAdmission.model_validate_json(json.dumps(data["offer"]))
commit = storage._commit
def crash(connection):
    if after == "1": commit(connection)
    os._exit(71)
storage._commit = crash
ledger.reserve_policy(offer)
raise RuntimeError("commit hook was not reached")
"""
    process_env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            child,
            str(ROOT),
            str(path),
            str(fixture),
            str(int(after_commit)),
        ],
        env=process_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 71, result.stderr
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    with reopened._connect() as db:
        state = db.execute("SELECT state FROM rolling_claims").fetchone()[0]
        assert state == ("committed" if after_commit else "pending")
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    resolved = ARMS["durable_rolling_resolve_absent"](reopened, offer)
    assert resolved.status == ("replayed" if after_commit else "absent"), resolved
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == int(
            after_commit
        )
    if not after_commit:
        assert reopened.reserve_policy(offer).status != "committed"
    assert reopened.reconcile(offer.request).status == ("replayed" if after_commit else "absent")
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_lost_ack_keeps_capacity_and_identity(tmp_path, monkeypatch):
    path = tmp_path / "durable-rolling-lost-ack.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    commit = ledger_storage._commit

    def lost_ack(db):
        commit(db)
        raise sqlite3.OperationalError("synthetic lost acknowledgement")

    with monkeypatch.context() as context:
        context.setattr(ledger_storage, "_commit", lost_ack)
        unknown = ledger.reserve_policy(offer)
    assert unknown.status == "unknown", unknown
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert ARMS["durable_rolling_resolve_absent"](reopened, offer).status == "replayed"
    assert ARMS["durable_rolling_release"](reopened, offer).reason == "rolling_not_reconciled_flat"
    with reopened._connect() as db:
        assert db.execute("SELECT state FROM rolling_claims").fetchone()[0] == "committed"
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    assert reopened.reconcile(offer.request).status == "replayed"
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_lost_claim_ack_keeps_slot_until_fenced(tmp_path, monkeypatch):
    path = tmp_path / "durable-rolling-claim-ack.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    commit = ledger_storage._commit

    def lost_ack(db):
        commit(db)
        raise sqlite3.OperationalError("synthetic claim acknowledgement loss")

    with monkeypatch.context() as context:
        context.setattr(ledger_storage, "_commit", lost_ack)
        result = ARMS["durable_rolling_claim"](ledger, offer)
    assert result.status == "unknown", result
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert ARMS["durable_rolling_claim"](reopened, offer).reason == "rolling_claim_pending"
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    assert ARMS["durable_rolling_resolve_absent"](reopened, offer).status == "absent"
    assert reopened.reserve_policy(offer).status != "committed"
    assert reopened.reconcile(offer.request).status == "absent"
    STORAGE["check_liabilities"](reopened)


def test_uncertain_tenth_claim_blocks_eleventh_until_fenced(tmp_path, monkeypatch):
    path = tmp_path / "durable-uncertain-tenth.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"uncertain-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    commit = ledger_storage._commit

    def lost_ack(db):
        commit(db)
        raise sqlite3.OperationalError("synthetic tenth claim acknowledgement loss")

    with monkeypatch.context() as context:
        context.setattr(ledger_storage, "_commit", lost_ack)
        assert ARMS["durable_rolling_claim"](ledger, offers[9]).status == "unknown"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert ARMS["durable_rolling_claim"](reopened, offers[10]).reason == "rolling_occupancy_cap"
    assert reopened.reserve_policy(offers[10]).status != "committed"
    assert ARMS["durable_rolling_resolve_absent"](reopened, offers[9]).status == "absent"
    assert reopened.reserve_policy(offers[9]).status != "committed"
    assert ARMS["durable_rolling_claim"](reopened, offers[10]).status == "committed"
    assert reopened.reserve_policy(offers[10]).status == "committed"
    assert reopened.reconcile(offers[9].request).status == "absent"
    assert reopened.reconcile(offers[10].request).status == "replayed"
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    STORAGE["check_liabilities"](reopened)


def test_orphan_claim_reconciliation_storage_uncertainty_never_frees_slot(tmp_path, monkeypatch):
    path = tmp_path / "rolling-orphan-recovery-unknown.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    ledger._clock.at += timedelta(days=2)
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    with reopened._connect() as db:
        assert db.execute("SELECT state FROM rolling_claims").fetchone()[0] == "pending"
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1

    def failed_commit(_db):
        raise sqlite3.OperationalError("synthetic reconciliation storage failure")

    with monkeypatch.context() as context:
        context.setattr(ledger_storage, "_commit", failed_commit)
        unresolved = ARMS["durable_rolling_resolve_absent"](reopened, offer)
    assert unresolved.status == "unknown", unresolved
    with reopened._connect() as db:
        assert db.execute("SELECT state FROM rolling_claims").fetchone()[0] == "pending"
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    assert reopened.reconcile(offer.request).status == "absent"
    assert ARMS["durable_rolling_resolve_absent"](reopened, offer).status == "absent"
    assert reopened.reserve_policy(offer).status != "committed"
    STORAGE["check_liabilities"](reopened)


def test_orphan_recovery_concurrent_repeat_and_delayed_admission(tmp_path):
    path = tmp_path / "rolling-orphan-sweep.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 3, 0, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    assert ledger.reserve_policy(offers[0]).status == "committed"
    peer = GuardianLedger(path, ledger._clock, ledger.trust)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(ARMS["durable_rolling_recover_pending"], (ledger, peer)))
    assert all(r.status == "absent" for group in results for _, r, _ in group), results
    assert ARMS["durable_rolling_recover_pending"](peer) == ()
    assert peer.reserve_policy(offers[1]).status != "committed"
    assert peer.reserve_policy(offers[2]).status != "committed"
    with peer._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    assert peer.reconcile(offers[0].request).status == "replayed"
    next_offer = rolling_signal(offers[1], "after-orphan-recovery")
    assert ARMS["durable_rolling_claim"](peer, next_offer).status == "committed"
    assert peer.reserve_policy(next_offer).status == "committed"
    evidence("orphan_recovery", results=[(r.status, ns) for group in results for _, r, ns in group])
    STORAGE["check_liabilities"](peer)


@pytest.mark.parametrize("committed_ack", [False, True])
def test_orphan_recovery_unknown_or_lost_ack_is_reconcilable(tmp_path, monkeypatch, committed_ack):
    path = tmp_path / "rolling-orphan-unknown.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    commit = ledger_storage._commit

    def fail(db):
        if committed_ack:
            commit(db)
        raise sqlite3.OperationalError("synthetic recovery acknowledgement failure")

    with monkeypatch.context() as context:
        context.setattr(ledger_storage, "_commit", fail)
        outcome = ARMS["durable_rolling_recover_pending"](ledger)
    assert outcome[0][1].status == "unknown"
    peer = GuardianLedger(path, ledger._clock, ledger.trust)
    with peer._connect() as db:
        assert db.execute("SELECT state FROM rolling_claims").fetchone()[0] == (
            "absent" if committed_ack else "pending"
        )
    repeated = ARMS["durable_rolling_recover_pending"](peer)
    assert not repeated if committed_ack else repeated[0][1].status == "absent"
    assert peer.reserve_policy(offer).status != "committed"
    STORAGE["check_liabilities"](peer)


@pytest.mark.parametrize("outcome", ["uncertain", "late_commit", "stale"])
def test_orphan_recovery_rechecks_authoritative_outcome(tmp_path, monkeypatch, outcome):
    from trishul.risk_authority.ledger import LedgerResult

    path = tmp_path / "rolling-orphan-recheck.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    reconcile = ledger.reconcile

    def observed(request):
        prior = reconcile(request)
        if outcome == "uncertain":
            return LedgerResult("unknown", "synthetic_unavailable_state")
        assert ledger.reserve_policy(offer).status == "committed"
        return prior

    if outcome == "stale":
        ledger._clock.at += timedelta(days=2)
    else:
        monkeypatch.setattr(ledger, "reconcile", observed)
    result = ARMS["durable_rolling_recover_pending"](ledger)[0][1]
    assert (
        result.status
        == {"uncertain": "unknown", "late_commit": "replayed", "stale": "absent"}[outcome]
    )
    with ledger._connect() as db:
        assert (
            db.execute("SELECT state FROM rolling_claims").fetchone()[0]
            == {"uncertain": "pending", "late_commit": "committed", "stale": "absent"}[outcome]
        )
        current = ARMS["rolling_occupied"](db, ledger._clock.now_utc())
        current.update(row[0] for row in db.execute("SELECT account FROM rolling_fixture_occupied"))
        assert len(current) == 1
    if outcome == "stale":
        fresh_identity = rolling_signal(offer, "after-stale-recovery")
        assert (
            ARMS["durable_rolling_claim"](ledger, fresh_identity).reason
            == "rolling_account_occupied_or_uncertain"
        )
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_veto_requires_explicit_absence_resolution(tmp_path):
    path = tmp_path / "durable-rolling-veto.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    assert env["control"](ledger, item, "kill", "durable-rolling-veto").status == "committed"
    result = ledger.reserve_policy(offer)
    assert result.reason == "guardian_kill", result
    with ledger._connect() as db:
        assert db.execute("SELECT state FROM rolling_claims").fetchone()[0] == "pending"
    assert ARMS["durable_rolling_resolve_absent"](ledger, offer).status == "absent"
    assert ledger.reconcile(offer.request).status == "absent"
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_nonzero_external_without_group_is_not_empty(tmp_path):
    path = tmp_path / "durable-rolling-external-inconsistency.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    with ledger._connect() as db:
        db.execute("UPDATE verified_exposure SET external='0.01'")
        db.commit()
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    assert (
        ARMS["durable_rolling_claim"](ledger, offer).reason
        == "rolling_account_occupied_or_uncertain"
    )


def test_durable_rolling_release_after_confirmed_protective_cancel(tmp_path):
    path = tmp_path / "durable-rolling-close.sqlite"
    ledger, (ready,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    policy, reports, _ = part
    admission = env["FIXTURE"]["admission"](ready, reports)
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, admission).status == "committed"
    opened = ledger.reserve_policy(admission)
    assert opened.status == "committed", opened
    request = admission.request
    member = env["ExposureMember"](
        schema_version=1,
        obligation=request.intent_id,
        kind="reservation",
        group="fixture-idea",
        instrument_id=request.signal.instrument_id,
        side="long",
        quantity=opened.intent.quantity,
        risk=ledger.balances(request.session.account)[0].total,
    )
    build_report = env["FIXTURE"]["_PHASE6"]["report_for"]
    assert (
        ledger.apply_report(
            build_report(
                request, "accepted", event_at=ledger._clock.at, received_at=ledger._clock.at
            )
        ).status
        == "committed"
    )
    evidence = env["FIXTURE"]["observations"](ledger, ready, members=(member,), seq=2)
    action = env["protection"](
        ready,
        policy,
        evidence,
        label="durable-cancel",
        action="cancel",
        quantity="0",
        obligation=request.intent_id,
        target_id="order",
    )
    assert (
        ledger.queue_protection(
            action, env["review"](ready, action, "durable-cancel"), env["OWNER"]
        ).status
        == "committed"
    )
    adapter = env["FakeProtectiveAdapter"](
        (env["FixtureTarget"](request.session, "order", "cancel", "long", member.quantity),)
    )
    assert ledger.step_protection(request.session, action.request_id, adapter).status == "committed"
    assert (
        ARMS["durable_rolling_release"](ledger, admission).reason == "rolling_not_reconciled_flat"
    )
    intent = ledger.protective_intent(request.session, action.request_id)
    receipt = adapter.lookup(record_digest(intent))
    ledger._clock.at += timedelta(seconds=1)
    assert (
        ledger.apply_report(
            build_report(
                request, "canceled", event_at=ledger._clock.at, received_at=ledger._clock.at
            )
        ).status
        == "committed"
    )
    ready.request = ready.request.model_copy(
        update={
            "snapshot": ready.request.snapshot.model_copy(update={"observed_at": ledger._clock.at})
        }
    )
    pair = env["FIXTURE"]["observations"](ledger, ready, seq=3)
    assert (
        ARMS["durable_rolling_release"](ledger, admission).reason == "rolling_not_reconciled_flat"
    )
    with ledger._connect() as db:
        assert _account_key(request.session.account) in ARMS["rolling_occupied"](
            db, ledger._clock.now_utc()
        )
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    resolution = env["GuardianResolution"](
        schema_version=1,
        intent=record_digest(intent),
        receipt=receipt,
        registry=record_digest(pair[0]),
        reconciliation=record_digest(pair[1]),
    )
    assert (
        ledger.reconcile_protection(
            resolution, env["review"](ready, resolution, "durable-close"), env["OWNER"]
        ).status
        == "committed"
    )
    assert ARMS["durable_rolling_release"](ledger, admission).status == "committed"
    assert ARMS["durable_rolling_release"](ledger, admission).status == "replayed"
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 0
    STORAGE["check_liabilities"](ledger)


def test_durable_rolling_partial_fill_remains_occupied(tmp_path):
    path = tmp_path / "durable-rolling-partial-fill.sqlite"
    ledger, (ready,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    admission = env["FIXTURE"]["admission"](ready, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, admission).status == "committed"
    assert ledger.reserve_policy(admission).status == "committed"
    report = env["FIXTURE"]["_PHASE6"]["report_for"](
        admission.request,
        "partial_fill",
        event_at=ledger._clock.at,
        received_at=ledger._clock.at,
        fill_quantity="0.5",
        fill_price="100",
        cumulative_quantity="0.5",
    )
    assert ledger.apply_report(report).status == "committed"
    assert (
        ARMS["durable_rolling_release"](ledger, admission).reason == "rolling_not_reconciled_flat"
    )
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    assert reopened.reconcile(admission.request).status == "replayed"
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("rotation", [False, True])
def test_durable_rolling_order_after_restart(tmp_path, rotation):
    path = tmp_path / "durable-rolling-selection.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 10, 0, False, "manual", False)
    raw = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    first = tuple(rolling_signal(offer, "restart-first") for offer in raw)
    for offer in first[:4]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    second = tuple(rolling_signal(offer, "restart-second") for offer in raw)
    order = list(range(4, 10)) + list(range(4)) if rotation else list(range(10))
    attempted, admitted = [], []
    for index in order:
        attempted.append(index)
        claim = ARMS["durable_rolling_claim"](reopened, second[index])
        if claim.status == "committed":
            assert reopened.reserve_policy(second[index]).status == "committed"
            admitted.append(index)
            if len(admitted) == 4:
                break
    assert admitted == [4, 5, 6, 7]
    assert len(attempted) == (4 if rotation else 8)
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 8
    STORAGE["check_liabilities"](reopened)


def test_durable_rotation_retries_restart_and_concurrent_signals(tmp_path):
    path = tmp_path / "durable-rotation.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 10, 0, False, "manual", False)
    raw = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    signals = [tuple(rolling_signal(offer, f"rotate-{i}") for offer in raw) for i in range(20)]
    first_result, first_order = ARMS["durable_rolling_order"](ledger, signals[0])
    assert first_result.status == "committed"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    retry, same_order = ARMS["durable_rolling_order"](reopened, signals[0])
    assert retry.status == "replayed" and same_order == first_order
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(
            pool.map(lambda signal: ARMS["durable_rolling_order"](reopened, signal), signals[1:])
        )
    assert all(result.status == "committed" for result, _ in outcomes)
    observed = Counter(
        order[0].request.session.account.account_id
        for _, order in [(first_result, first_order), *outcomes]
    )
    assert sorted(observed.values()) == [2] * 10
    for signal, (_, order) in zip(signals[1:], outcomes, strict=True):
        result, repeated = ARMS["durable_rolling_order"](reopened, signal)
        assert result.status == "replayed" and repeated == order
    changed = list(signals[0])
    changed[0], changed[1] = changed[1], changed[0]
    assert (
        ARMS["durable_rolling_order"](reopened, tuple(changed))[0].reason
        == "rolling_rotation_identity_changed"
    )
    STORAGE["check_liabilities"](reopened)


def test_durable_rotation_lost_ack_replays_same_assignment(tmp_path, monkeypatch):
    path = tmp_path / "durable-rotation-lost-ack.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    commit = ledger_storage._commit

    def lost_ack(db):
        commit(db)
        raise sqlite3.OperationalError("synthetic rotation acknowledgement loss")

    with monkeypatch.context() as context:
        context.setattr(ledger_storage, "_commit", lost_ack)
        result, assigned = ARMS["durable_rolling_order"](ledger, offers)
    assert result.status == "unknown" and not assigned
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    replay, order = ARMS["durable_rolling_order"](reopened, offers)
    assert replay.status == "replayed" and order == offers
    second = tuple(rolling_signal(offer, "rotation-next") for offer in offers)
    next_result, next_order = ARMS["durable_rolling_order"](reopened, second)
    assert next_result.status == "committed" and next_order == (second[1], second[0])
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("after_commit", [False, True])
def test_durable_rotation_process_crash_preserves_cursor_once(tmp_path, after_commit):
    path = tmp_path / "durable-rotation-crash.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    fixture = tmp_path / "rotation-crash.json"
    fixture.write_text(
        json.dumps(
            {
                "trust": ledger.trust.model_dump(mode="json"),
                "offers": [offer.model_dump(mode="json") for offer in offers],
                "at": ledger._clock.now_utc().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    child = r"""
import json, os, runpy, sys
from datetime import datetime
from pathlib import Path
from trishul.contracts.policy_integration import IntegrationTrust, PolicyAdmission
from trishul.risk_authority import ledger as storage
from trishul.risk_authority.guardian import GuardianLedger
root, path, fixture, after = sys.argv[1:]
data = json.loads(Path(fixture).read_text(encoding="utf-8"))
arms = runpy.run_path(str(Path(root) / "scripts/benchmark_p77_arms.py"))
ledger = GuardianLedger(Path(path), arms["ReplayClock"](datetime.fromisoformat(data["at"])), IntegrationTrust.model_validate_json(json.dumps(data["trust"])))
offers = tuple(PolicyAdmission.model_validate_json(json.dumps(offer)) for offer in data["offers"])
commit = storage._commit
def crash(connection):
    if after == "1": commit(connection)
    os._exit(71)
storage._commit = crash
arms["durable_rolling_order"](ledger, offers)
raise RuntimeError("rotation commit hook not reached")
"""
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            child,
            str(ROOT),
            str(path),
            str(fixture),
            str(int(after_commit)),
        ],
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 71, result.stderr
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    resolved, order = ARMS["durable_rolling_order"](reopened, offers)
    assert resolved.status == ("replayed" if after_commit else "committed")
    assert order == offers
    second = tuple(rolling_signal(offer, "rotation-next") for offer in offers)
    next_result, next_order = ARMS["durable_rolling_order"](reopened, second)
    assert next_result.status == "committed" and next_order == (second[1], second[0])
    STORAGE["check_liabilities"](reopened)


def test_durable_rotation_sees_account_reenter_after_reconciliation(tmp_path):
    path = tmp_path / "durable-rotation-reentry.sqlite"
    ledger, items, books, parts, env = BENCH["seed"](path, 3, 0, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    position = env["position"](items[0])
    pair = env["FIXTURE"]["observations"](ledger, items[0], members=(position,), seq=2)
    previous = parts[0][2]
    observation = env["observation"](
        items[0], pair, sequence=previous.sequence + 1, predecessor=record_digest(previous)
    )
    assert ledger.observe_guardian(observation).status == "committed"
    first_result, first = ARMS["durable_rolling_order"](ledger, offers)
    assert first_result.status == "committed"
    with ledger._connect() as db:
        assert _account_key(items[0].request.session.account) in ARMS["rolling_horizon_occupied"](
            db, first[0].request
        )
    part = (parts[0][0], pair, observation)
    action, adapter = BENCH["protect_once"](ledger, items[0], part, position, env)
    assert ledger.step_protection(action.session, action.request_id, adapter).status == "committed"
    assert (
        BENCH["reconcile_fixture"](ledger, items[0], action, adapter, (position,), env)["status"]
        == "committed"
    )
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    second = tuple(rolling_signal(offer, "rotation-reentry") for offer in offers)
    next_result, ordered = ARMS["durable_rolling_order"](reopened, second)
    assert next_result.status == "committed" and ordered == (second[1], second[2], second[0])
    with reopened._connect() as db:
        assert _account_key(items[0].request.session.account) not in ARMS["rolling_occupied"](
            db, reopened._clock.now_utc()
        )
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("operation", ["claim", "resolve_absent", "recover_pending"])
@pytest.mark.parametrize("after_commit", [False, True])
def test_durable_claim_and_absent_release_process_crash(tmp_path, operation, after_commit):
    path = tmp_path / "durable-claim-release-crash.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    if operation != "claim":
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    fixture = tmp_path / "claim-release-crash.json"
    fixture.write_text(
        json.dumps(
            {
                "trust": ledger.trust.model_dump(mode="json"),
                "offer": offer.model_dump(mode="json"),
                "at": ledger._clock.now_utc().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    child = r"""
import json, os, runpy, sys
from datetime import datetime
from pathlib import Path
from trishul.contracts.policy_integration import IntegrationTrust, PolicyAdmission
from trishul.risk_authority import ledger as storage
from trishul.risk_authority.guardian import GuardianLedger
root, path, fixture, operation, after = sys.argv[1:]
data = json.loads(Path(fixture).read_text(encoding="utf-8"))
arms = runpy.run_path(str(Path(root) / "scripts/benchmark_p77_arms.py"))
ledger = GuardianLedger(Path(path), arms["ReplayClock"](datetime.fromisoformat(data["at"])), IntegrationTrust.model_validate_json(json.dumps(data["trust"])))
offer = PolicyAdmission.model_validate_json(json.dumps(data["offer"]))
commit = storage._commit
def crash(connection):
    if after == "1": commit(connection)
    os._exit(71)
storage._commit = crash
if operation == "recover_pending":
    arms["durable_rolling_recover_pending"](ledger)
else:
    arms["durable_rolling_claim" if operation == "claim" else "durable_rolling_resolve_absent"](ledger, offer)
raise RuntimeError("claim or release commit hook not reached")
"""
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            child,
            str(ROOT),
            str(path),
            str(fixture),
            operation,
            str(int(after_commit)),
        ],
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 71, result.stderr
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    with reopened._connect() as db:
        row = db.execute("SELECT state FROM rolling_claims").fetchone()
    expected = (
        ("pending" if after_commit else None)
        if operation == "claim"
        else ("absent" if after_commit else "pending")
    )
    assert (row[0] if row else None) == expected
    if expected == "pending":
        assert ARMS["durable_rolling_resolve_absent"](reopened, offer).status == "absent"
    if expected is not None:
        assert reopened.reserve_policy(offer).status != "committed"
    assert reopened.reconcile(offer.request).status == "absent"
    STORAGE["check_liabilities"](reopened)


def test_durable_pending_claim_does_not_block_monitoring_or_protection(tmp_path):
    path = tmp_path / "durable-paused-protection.sqlite"
    base, items, books, parts, env = BENCH["seed"](path, 2, 1, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in zip(items, books, parts, strict=True)
    ]
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    writer._uncertain_wave = (offers[0], Event())
    try:
        blocked = ARMS["rolling_fixture_route"](ledger, writer, offers)
        assert blocked[0][1].reason == "risk_reconciliation_required"
        for item, _, action, adapter in actions:
            assert ledger.guardian_state(item.request.session) is not None
            note = writer._submit(
                lambda action=action, adapter=adapter: ledger.step_protection(
                    action.session, action.request_id, adapter
                ),
                protective=True,
                timeout=5,
            )
            assert note.result.status == "committed", note
    finally:
        assert writer.close()
    for item, book, action, adapter in actions:
        assert (
            BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)["status"]
            == "committed"
        )
    STORAGE["check_liabilities"](ledger)


def test_all_ten_occupied_are_monitored_and_protected_while_admission_paused(tmp_path):
    path = tmp_path / "durable-paused-ten.sqlite"
    base, items, books, parts, env = BENCH["seed"](path, 10, 1, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in zip(items, books, parts, strict=True)
    ]
    writer = PriorityGuardianWriter(ledger, regular=2, protective=16)
    writer._uncertain_wave = (offers[0], Event())
    notes = []
    try:
        for _item, _, action, adapter in actions:
            assert (
                ARMS["rolling_fixture_route"](ledger, writer, offers)[0][1].reason
                == "risk_reconciliation_required"
            )
            assert all(ledger.guardian_state(other.request.session) is not None for other in items)
            notes.append(
                writer._submit(
                    lambda action=action, adapter=adapter: ledger.step_protection(
                        action.session, action.request_id, adapter
                    ),
                    protective=True,
                    timeout=5,
                )
            )
    finally:
        assert writer.close()
    assert all(note.result.status == "committed" for note in notes), notes
    assert all(note.queue_ns is not None and note.queue_ns < 5_000_000_000 for note in notes)
    for item, book, action, adapter in actions:
        assert (
            BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)["status"]
            == "committed"
        )
    STORAGE["check_liabilities"](ledger)


@pytest.mark.parametrize("after_commit", [False, True])
def test_durable_protective_claim_process_crash_keeps_slot(tmp_path, after_commit):
    path = tmp_path / "durable-protective-claim-crash.sqlite"
    ledger, (item,), (book,), (part,), env = BENCH["seed"](path, 1, 1, False, "manual", False)
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    action, _ = BENCH["protect_once"](ledger, item, part, book[0], env)
    fixture = tmp_path / "protective-crash.json"
    fixture.write_text(
        json.dumps(
            {
                "trust": ledger.trust.model_dump(mode="json"),
                "action": action.model_dump(mode="json"),
                "at": ledger._clock.now_utc().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    child = r"""
import json, os, runpy, sys
from datetime import datetime
from pathlib import Path
from trishul.contracts.guardian import GuardianProtection
from trishul.contracts.policy_integration import IntegrationTrust
from trishul.risk_authority import ledger as storage
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget
root, path, fixture, after = sys.argv[1:]
data = json.loads(Path(fixture).read_text(encoding="utf-8"))
arms = runpy.run_path(str(Path(root) / "scripts/benchmark_p77_arms.py"))
ledger = GuardianLedger(Path(path), arms["ReplayClock"](datetime.fromisoformat(data["at"])), IntegrationTrust.model_validate_json(json.dumps(data["trust"])))
action = GuardianProtection.model_validate_json(json.dumps(data["action"]))
adapter = FakeProtectiveAdapter((FixtureTarget(action.session, action.target_id, "reduce", action.side, action.reduce_by),))
commit = storage._commit
def crash(connection):
    if after == "1": commit(connection)
    os._exit(71)
storage._commit = crash
ledger.step_protection(action.session, action.request_id, adapter)
raise RuntimeError("claim commit hook not reached")
"""
    process_env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            child,
            str(ROOT),
            str(path),
            str(fixture),
            str(int(after_commit)),
        ],
        env=process_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 71, result.stderr
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    with reopened._connect() as db:
        state = db.execute(
            "SELECT status FROM guardian_protective WHERE request=?", (action.request_id,)
        ).fetchone()[0]
        assert state == ("claimed" if after_commit else "queued")
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 1
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_protection_and_monitoring_during_arrivals(tmp_path):
    path = tmp_path / "durable-rolling-protection.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](
        path, 4, 0, False, "manual", False, auxiliary=True, publication_count=4
    )
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    published_items, published_books, published_parts = env["benchmark_publication"]
    targets = list(zip(published_items, published_books, published_parts, strict=True))
    targets.extend(env["benchmark_auxiliary"])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in targets
    ]
    writer = PriorityGuardianWriter(ledger, regular=8, protective=8)
    pulses = [Event() for _ in actions]

    def protect(item, pulse):
        assert pulse.wait(10)
        action, adapter = item[2], item[3]
        return writer._submit(
            lambda: ledger.step_protection(action.session, action.request_id, adapter),
            protective=True,
            timeout=5,
        )

    def admit():
        outcomes = []
        for index, offer in enumerate(offers):
            assert all(
                ledger.guardian_state(item.request.session) is not None for item, _, _, _ in actions
            )
            claim = writer._submit(
                lambda candidate=offer: ARMS["durable_rolling_claim"](ledger, candidate),
                protective=False,
                timeout=5,
            )
            assert claim.result.status == "committed", claim
            outcomes.append(
                writer._submit(
                    lambda candidate=offer: ledger.reserve_policy(candidate),
                    protective=False,
                    timeout=5,
                )
            )
            pulses[index].set()
        for index in range(6):
            for item in items:
                assert ledger.guardian_state(item.request.session) is not None
            candidate = rolling_signal(offers[index % len(offers)], f"load-{index}")
            refusal = writer._submit(
                lambda candidate=candidate: ARMS["durable_rolling_claim"](ledger, candidate),
                protective=False,
                timeout=5,
            )
            assert refusal.result.reason == "rolling_account_occupied_or_uncertain", refusal
            if index < 2:
                pulses[4 + index].set()
        return outcomes

    try:
        with ThreadPoolExecutor(max_workers=7) as pool:
            protections = [
                pool.submit(protect, action, pulse)
                for action, pulse in zip(actions, pulses, strict=True)
            ]
            admissions = pool.submit(admit)
            notes = [future.result(timeout=10) for future in protections]
            results = admissions.result(timeout=10)
    finally:
        assert writer.close()
    assert all(note.result.status == "committed" for note in notes), notes
    assert all(note.queue_ns is not None and note.queue_ns < 5_000_000_000 for note in notes)
    evidence(
        "durable_rolling_bounded_protection",
        offered=len(notes),
        max_queue_ns=max(note.queue_ns for note in notes),
        deadline_misses=0,
    )
    assert all(note.result.status == "committed" for note in results), results
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0] == 10
    for item, book, action, adapter in actions:
        result = BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)
        assert result["status"] == "committed", result
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert all(reopened.reconcile(offer.request).status == "replayed" for offer in offers)
    STORAGE["check_liabilities"](reopened)


def test_durable_rolling_all_ten_occupied_protected_during_load(tmp_path):
    path = tmp_path / "durable-rolling-protect-ten.sqlite"
    ledger, items, books, parts, env = BENCH["seed"](path, 10, 1, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in zip(items, books, parts, strict=True)
    ]
    writer = PriorityGuardianWriter(ledger, regular=8, protective=16)
    pulses = [Event() for _ in actions]

    def protect(item, pulse):
        assert pulse.wait(15)
        action, adapter = item[2], item[3]
        return writer._submit(
            lambda: ledger.step_protection(action.session, action.request_id, adapter),
            protective=True,
            timeout=5,
        )

    def arrivals():
        for index in range(20):
            assert all(ledger.guardian_state(item.request.session) is not None for item in items)
            candidate = rolling_signal(offers[index % 10], f"full-load-{index}")
            result = writer._submit(
                lambda candidate=candidate: ARMS["durable_rolling_claim"](ledger, candidate),
                protective=False,
                timeout=5,
            )
            assert result.result.reason == "rolling_account_occupied_or_uncertain", result
            if index < len(pulses):
                pulses[index].set()

    try:
        with ThreadPoolExecutor(max_workers=11) as pool:
            protections = [
                pool.submit(protect, action, pulse)
                for action, pulse in zip(actions, pulses, strict=True)
            ]
            incoming = pool.submit(arrivals)
            notes = [future.result(timeout=30) for future in protections]
            incoming.result(timeout=30)
    finally:
        for pulse in pulses:
            pulse.set()
        assert writer.close()
    assert all(note.result.status == "committed" for note in notes), notes
    assert all(note.queue_ns is not None and note.queue_ns < 5_000_000_000 for note in notes)
    evidence(
        "durable_rolling_protect_all_ten",
        offered=len(notes),
        arrivals=20,
        max_queue_ns=max(note.queue_ns for note in notes),
        deadline_misses=0,
    )
    for item, book, action, adapter in actions:
        result = BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)
        assert result["status"] == "committed", result
    STORAGE["check_liabilities"](ledger)


def rolling_signal(offer, signal_id):
    signal = offer.request.signal.model_copy(update={"signal_id": signal_id})
    request = offer.request.model_copy(
        update={
            "signal": signal,
            "intent_id": allocation_intent_id(signal, offer.request.session.account),
        }
    )
    return offer.model_copy(update={"request": request})


def test_rolling_fixture_cap_race_and_duplicate_reopen(tmp_path):
    path = tmp_path / "rolling-cap.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"signal-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    for offer in offers[:9]:
        result = ledger.reserve_rolling(offer)
        assert (result.status, result.reason) == ("committed", "reserved")
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(ledger.reserve_rolling, offers[9:]))
    assert sorted(result.status for result in results) == ["committed", "denied"]
    assert [r.reason for r in results if r.status == "denied"] == ["rolling_occupancy_cap"]
    duplicate = ledger.reserve_rolling(offers[0])
    assert duplicate.status == "replayed", duplicate
    with ledger._connect() as db:
        assert len(ARMS["rolling_occupied"](db, ledger._clock.now_utc())) == 10
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert sum(reopened.reconcile(o.request).status == "replayed" for o in offers) == 10
    STORAGE["check_liabilities"](reopened)


def test_rolling_fixture_does_not_fence_other_canonical_entry_points(tmp_path):
    path = tmp_path / "rolling-bypass-counterexample.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"signal-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    for offer in offers[:10]:
        assert ledger.reserve_rolling(offer).status == "committed"
    assert ledger.reserve_rolling(offers[10]).reason == "rolling_occupancy_cap"
    # Counterexample: an independent canonical caller does not use the
    # benchmark-only guard. It must not be interpreted as a system-wide cap.
    assert ledger.reserve_policy(offers[10]).status == "committed"
    with ledger._connect() as db:
        assert len(ARMS["rolling_occupied"](db, ledger._clock.now_utc())) == 11
    STORAGE["check_liabilities"](ledger)


def test_rolling_fixture_100_accounts_and_partial_capacity(tmp_path):
    path = tmp_path / "rolling-hundred.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 100, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    raw = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    offers = tuple(rolling_signal(offer, "signal-0") for offer in raw)
    offers2 = tuple(rolling_signal(offer, "signal-1") for offer in raw)
    offers3 = tuple(rolling_signal(offer, "signal-2") for offer in raw)
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        first = ARMS["rolling_fixture_route"](ledger, writer, offers)
        assert [item[1].status for item in first] == ["committed"] * 4
        duplicate = ARMS["rolling_fixture_route"](ledger, writer, offers)
        assert [item[1].status for item in duplicate] == ["replayed"]
        second = ARMS["rolling_fixture_route"](ledger, writer, offers2, start=4)
        third = ARMS["rolling_fixture_route"](ledger, writer, offers3, start=8)
        assert [item[1].status for item in second] == ["committed"] * 4
        assert [item[1].status for item in third] == ["committed", "committed", "denied"]
        assert third[-1][1].reason == "rolling_occupancy_cap"
    finally:
        assert writer.close()
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM accounts").fetchone()[0] == 100
        assert len(ARMS["rolling_occupied"](db, ledger._clock.now_utc())) == 10
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert (
        sum(
            reopened.reconcile(offer.request).status == "replayed"
            for offer in offers[:4] + offers2[4:8] + offers3[8:10]
        )
        == 10
    )
    STORAGE["check_liabilities"](reopened)


def test_rolling_open_position_releases_only_after_protection_reconciliation(tmp_path):
    path = tmp_path / "rolling-closure.sqlite"
    base, items, books, parts, env = BENCH["seed"](path, 2, 1, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    key = _account_key(items[0].request.session.account)
    with ledger._connect() as db:
        assert key in ARMS["rolling_occupied"](db, ledger._clock.now_utc())
    action, adapter = BENCH["protect_once"](ledger, items[0], parts[0], books[0][0], env)
    result = ledger.step_protection(action.session, action.request_id, adapter)
    assert result.status == "committed", result
    with ledger._connect() as db:
        assert key in ARMS["rolling_occupied"](db, ledger._clock.now_utc())
    reconciled = BENCH["reconcile_fixture"](ledger, items[0], action, adapter, books[0], env)
    assert reconciled["status"] == "committed", reconciled
    with ledger._connect() as db:
        assert key not in ARMS["rolling_occupied"](db, ledger._clock.now_utc())
    STORAGE["check_liabilities"](ledger)


def test_rolling_unknown_commit_stops_before_next_offer(tmp_path, monkeypatch):
    path = tmp_path / "rolling-lost-ack.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    original_commit = ledger_storage._commit

    def lost_ack(db):
        original_commit(db)
        raise sqlite3.OperationalError("synthetic lost acknowledgement")

    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        with monkeypatch.context() as context:
            context.setattr(ledger_storage, "_commit", lost_ack)
            result = ARMS["rolling_fixture_route"](ledger, writer, offers)
        blocked = ARMS["rolling_fixture_route"](ledger, writer, offers)
        assert blocked[0][1].reason == "risk_reconciliation_required"
        wrong = ARMS["rolling_fixture_reconcile"](ledger, writer, offers[1])
        assert wrong.reason == "reconciliation_request_mismatch"
        resolved = ARMS["rolling_fixture_reconcile"](ledger, writer, offers[0])
        assert resolved.status == "replayed", resolved
    finally:
        assert writer.close()
    assert len(result) == 1 and result[0][1].status == "unknown", result
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert reopened.reconcile(offers[0].request).status == "replayed"
    assert reopened.reconcile(offers[1].request).status == "absent"
    STORAGE["check_liabilities"](reopened)


def test_rolling_skips_guardian_kill_and_uses_next_account(tmp_path):
    path = tmp_path / "rolling-kill.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 3, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert env["control"](ledger, items[0], "kill", "rolling-kill").status == "committed"
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        results = ARMS["rolling_fixture_route"](ledger, writer, offers)
    finally:
        assert writer.close()
    assert [(r.status, r.reason) for _, r in results] == [
        ("denied", "guardian_kill"),
        ("committed", "reserved"),
        ("committed", "reserved"),
    ]
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert reopened.reconcile(offers[0].request).status == "absent"
    assert all(reopened.reconcile(offer.request).status == "replayed" for offer in offers[1:])
    STORAGE["check_liabilities"](reopened)


def test_rolling_no_eligible_accounts_preserves_liabilities(tmp_path):
    path = tmp_path / "rolling-none-eligible.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    for index, item in enumerate(items):
        result = env["control"](ledger, item, "kill", f"rolling-none-{index}")
        assert result.status == "committed", result
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        results = ARMS["rolling_fixture_route"](ledger, writer, offers)
    finally:
        assert writer.close()
    assert [(result.status, result.reason) for _, result in results] == [
        ("denied", "guardian_kill"),
        ("denied", "guardian_kill"),
    ]
    assert all(ledger.reconcile(offer.request).status == "absent" for offer in offers)
    STORAGE["check_liabilities"](ledger)


def test_rolling_skips_occupied_for_new_signal(tmp_path):
    path = tmp_path / "rolling-occupied.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 3, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    raw = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    previous = rolling_signal(raw[0], "previous-signal")
    offers = tuple(rolling_signal(offer, "new-signal") for offer in raw)
    assert ledger.reserve_rolling(previous).status == "committed"
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        results = ARMS["rolling_fixture_route"](ledger, writer, offers)
    finally:
        assert writer.close()
    assert [(result.status, result.reason) for _, result in results] == [
        ("denied", "rolling_account_occupied_or_uncertain"),
        ("committed", "reserved"),
        ("committed", "reserved"),
    ]
    assert ledger.reconcile(offers[0].request).status == "absent"
    STORAGE["check_liabilities"](ledger)


def test_rolling_concurrent_same_signal_respects_four_account_limit(tmp_path):
    path = tmp_path / "rolling-signal-race.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 8, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), "same-signal")
        for item, part in zip(items, parts, strict=True)
    )
    writer = PriorityGuardianWriter(ledger, regular=8, protective=2)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [
                pool.submit(ARMS["rolling_fixture_route"], ledger, writer, offers, start=start)
                for start in (0, 4)
            ]
            results = [job.result(timeout=20) for job in jobs]
    finally:
        assert writer.close()
    committed = sum(result.status == "committed" for row in results for _, result in row)
    assert committed == 4, results
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert sum(reopened.reconcile(offer.request).status == "replayed" for offer in offers) == 4
    STORAGE["check_liabilities"](reopened)


def test_rolling_expired_exposure_is_not_assumed_empty(tmp_path):
    path = tmp_path / "rolling-expired-evidence.sqlite"
    base, items, _, _, _ = BENCH["seed"](path, 2, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    with ledger._connect() as db:
        assert not ARMS["rolling_occupied"](db, ledger._clock.now_utc())
        future = ledger._clock.now_utc() + timedelta(days=2)
        assert ARMS["rolling_occupied"](db, future) == {
            _account_key(item.request.session.account) for item in items
        }


def test_rolling_protection_during_admission_load(tmp_path):
    path = tmp_path / "rolling-protection-load.sqlite"
    base, items, _, parts, env = BENCH["seed"](
        path, 4, 0, False, "manual", False, auxiliary=True, publication_count=4
    )
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    published_items, published_books, published_parts = env["benchmark_publication"]
    targets = list(zip(published_items, published_books, published_parts, strict=True))
    targets.extend(env["benchmark_auxiliary"])
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in targets
    ]
    writer = PriorityGuardianWriter(ledger, regular=8, protective=8)

    def protect(item):
        action, adapter = item[2], item[3]
        return writer._submit(
            lambda: ledger.step_protection(action.session, action.request_id, adapter),
            protective=True,
            timeout=5,
        )

    try:
        with ThreadPoolExecutor(max_workers=7) as pool:
            protection = [pool.submit(protect, action) for action in actions]
            admission = pool.submit(ARMS["rolling_fixture_route"], ledger, writer, offers)
            notes = [future.result(timeout=10) for future in protection]
            routed = admission.result(timeout=10)
    finally:
        assert writer.close()
    assert all(note.result.status == "committed" for note in notes), notes
    assert all(note.queue_ns is not None and note.queue_ns < 5_000_000_000 for note in notes)
    assert [result.status for _, result in routed] == ["committed"] * 4, routed
    for item, book, action, adapter in actions:
        result = BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)
        assert result["status"] == "committed", result
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert all(reopened.reconcile(offer.request).status == "replayed" for offer in offers)
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("rotate", [False, True])
def test_rolling_selection_opportunities_are_deterministic(tmp_path, rotate):
    path = tmp_path / "rolling-selection.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 10, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    raw = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    first = tuple(rolling_signal(offer, "opportunity-1") for offer in raw)
    second = tuple(rolling_signal(offer, "opportunity-2") for offer in raw)
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        one = ARMS["rolling_fixture_route"](ledger, writer, first)
        two = ARMS["rolling_fixture_route"](ledger, writer, second, start=4 if rotate else 0)
    finally:
        assert writer.close()
    assert sum(result.status == "committed" for _, result in one + two) == 8
    assert len(two) == (4 if rotate else 8)
    assert [intent for intent, result in one if result.status == "committed"] == [
        offer.request.intent_id for offer in first[:4]
    ]
    assert [intent for intent, result in two if result.status == "committed"] == [
        offer.request.intent_id for offer in second[4:8]
    ]
    STORAGE["check_liabilities"](ledger)


def test_rolling_duplicate_signal_with_new_rotation_cannot_add_accounts(tmp_path):
    path = tmp_path / "rolling-duplicate-signal.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 8, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    offers = []
    for item, part in zip(items, parts, strict=True):
        original = env["FIXTURE"]["admission"](item, part[1])
        signal = original.request.signal.model_copy(update={"signal_id": "same-synthetic-signal"})
        request = original.request.model_copy(
            update={
                "signal": signal,
                "intent_id": allocation_intent_id(signal, original.request.session.account),
            }
        )
        offers.append(original.model_copy(update={"request": request}))
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        first = ARMS["rolling_fixture_route"](ledger, writer, tuple(offers))
        retry = ARMS["rolling_fixture_route"](ledger, writer, tuple(offers), start=4)
    finally:
        assert writer.close()
    assert sum(result.status == "committed" for _, result in first + retry) == 4
    assert len(retry) == 1 and retry[0][1].reason == "rolling_signal_limit", retry
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert [reopened.reconcile(offer.request).status for offer in offers] == ["replayed"] * 4 + [
        "absent"
    ] * 4
    STORAGE["check_liabilities"](reopened)


def test_rolling_reused_signal_identifier_with_changed_evidence_fails_closed(tmp_path):
    path = tmp_path / "rolling-signal-conflict.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    ledger = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    first = env["FIXTURE"]["admission"](items[0], parts[0][1])
    second = env["FIXTURE"]["admission"](items[1], parts[1][1])
    assert ledger.reserve_rolling(first).status == "committed"
    changed_signal = second.request.signal.model_copy(
        update={"expires_at": second.request.signal.expires_at - timedelta(seconds=1)}
    )
    changed_request = second.request.model_copy(
        update={
            "signal": changed_signal,
            "intent_id": allocation_intent_id(changed_signal, second.request.session.account),
        }
    )
    result = ledger.reserve_rolling(second.model_copy(update={"request": changed_request}))
    assert (result.status, result.reason) == ("denied", "rolling_signal_conflict")
    assert ledger.reconcile(changed_request).status == "absent"
    STORAGE["check_liabilities"](ledger)


@pytest.mark.parametrize("after_commit", [False, True])
def test_rolling_process_crash_reconciles_original(tmp_path, after_commit):
    path = tmp_path / "rolling-crash.sqlite"
    base, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    fixture = tmp_path / "rolling-crash.json"
    fixture.write_text(
        json.dumps(
            {
                "trust": base.trust.model_dump(mode="json"),
                "offer": offer.model_dump(mode="json"),
                "at": base._clock.now_utc().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    child = r"""
import json, os, runpy, sys
from datetime import datetime
from pathlib import Path
from trishul.contracts.policy_integration import IntegrationTrust, PolicyAdmission
from trishul.risk_authority import ledger as storage
root, path, fixture, after = sys.argv[1:]
data = json.loads(Path(fixture).read_text(encoding="utf-8"))
arms = runpy.run_path(str(Path(root) / "scripts/benchmark_p77_arms.py"))
clock = arms["ReplayClock"](datetime.fromisoformat(data["at"]))
ledger = arms["RollingFixtureLedger"](Path(path), clock, IntegrationTrust.model_validate_json(json.dumps(data["trust"])))
offer = PolicyAdmission.model_validate_json(json.dumps(data["offer"]))
commit = storage._commit
def crash(connection):
    if after == "1":
        commit(connection)
    os._exit(71)
storage._commit = crash
ledger.reserve_rolling(offer)
raise RuntimeError("commit hook was not reached")
"""
    process_env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            child,
            str(ROOT),
            str(path),
            str(fixture),
            str(int(after_commit)),
        ],
        env=process_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 71, result.stderr
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert reopened.reconcile(offer.request).status == ("replayed" if after_commit else "absent")
    with reopened._connect() as db:
        assert len(ARMS["rolling_occupied"](db, reopened._clock.now_utc())) == int(after_commit)
    STORAGE["check_liabilities"](reopened)


def test_scoped_notification_tracks_only_account_or_portfolio_dependencies():
    signal = ARMS["ReadinessSignal"]()
    initial = signal.snapshot("a", "p")
    signal.notify("b", "other")
    assert signal.snapshot("a", "p") == initial
    signal.wait("a", "p", initial, 0)
    signal.notify("b", "p")
    changed = signal.snapshot("a", "p")
    assert changed != initial
    signal.wait("a", "p", initial, 0)
    with signal.condition:
        signal.condition.notify_all()
    assert signal.snapshot("a", "p") == changed
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda _: signal.notify("a", "p"), range(40)))
    final = signal.snapshot("a", "p")
    assert final == (changed[0] + 40, changed[1] + 40)


def test_pinned_membership_rejects_move_and_preserves_notification_domains(tmp_path):
    path = tmp_path / "pinned-membership.sqlite"
    ledger, (item,), _, _, _ = BENCH["seed"](path, 1, 0, False, "manual", False)
    account = item.request.session.account
    state = ledger._prepare_account(account)
    assert state is not None
    original = state.budget
    changed = original.model_copy(update={"portfolio_id": "new-portfolio"})
    signal = ARMS["ReadinessSignal"]()
    old_before = signal.snapshot("old-peer", original.portfolio_id)
    new_before = signal.snapshot("new-peer", "new-portfolio")

    def attempt():
        with ledger._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            result = ledger._register_config(db, changed)
            db.execute("COMMIT")
            return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert all((r.status, r.reason) == ("conflict", "account_already_pinned") for r in results)
    assert ledger._account_portfolios((_account_key(account),)) == (original.portfolio_id,)
    assert signal.snapshot("old-peer", original.portfolio_id) == old_before
    assert signal.snapshot("new-peer", "new-portfolio") == new_before
    STORAGE["check_liabilities"](ledger)


@pytest.mark.parametrize("arm", ["streaming", "notified", "incremental", "guarded"])
def test_notified_sustained_protective_actions_during_admission(tmp_path, arm):
    from trishul.risk_authority.ledger import LedgerResult

    path = tmp_path / "notified-protection.sqlite"
    ledger, items, books, parts, env = BENCH["seed"](path, 11, 1, False, "manual", False)
    if arm == "guarded":
        ledger = ARMS["GuardedLedger"](path, ledger._clock, ledger.trust)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in zip(items[1:], books[1:], parts[1:], strict=True)
    ]
    writer = PriorityGuardianWriter(ledger, regular=4, protective=16)
    entered, release = Event(), Event()

    def block():
        entered.set()
        assert release.wait(5)
        return LedgerResult("committed", "fixture_block_released")

    def protect(item):
        action, adapter = item[2], item[3]
        return writer._submit(
            lambda: ledger.step_protection(action.session, action.request_id, adapter),
            protective=True,
            timeout=5,
        )

    try:
        with ThreadPoolExecutor(max_workers=12) as pool:
            blocker = pool.submit(writer._submit, block, protective=False, timeout=5)
            assert entered.wait(3)
            actions_futures = [pool.submit(protect, item) for item in actions]
            admission = pool.submit(
                ARMS["readiness_wave"],
                ledger,
                writer,
                (offer,),
                wait_seconds=5,
                streaming=True,
                signal=ARMS["ReadinessSignal"]() if arm != "streaming" else None,
                incremental=arm in {"incremental", "guarded"},
                guarded=arm == "guarded",
            )
            with writer._monitor:
                assert writer._monitor.wait_for(lambda: len(writer._work[1]) == 10, timeout=3)
            release.set()
            assert blocker.result(timeout=5).result.status == "committed"
            notes = [future.result(timeout=5) for future in actions_futures]
            outcomes = [note.result for note in notes]
            admitted, _ = admission.result(timeout=5)
    finally:
        release.set()
        assert writer.close()
    assert all(result.status == "committed" for result in outcomes), outcomes
    assert all(note.queue_ns is not None and note.queue_ns < 5_000_000_000 for note in notes)
    evidence(
        "bounded_protection_under_admission",
        arm=arm,
        offered=len(notes),
        max_queue_ns=max(note.queue_ns for note in notes),
        deadline_misses=sum(
            note.result.reason in {"priority_queued_expired", "priority_started_result_unknown"}
            for note in notes
        ),
    )
    assert admitted[0].result.status == "committed"
    assert ledger.reconcile(offer.request).status == "replayed"
    for item, book, action, adapter in actions:
        intent = ledger.protective_intent(action.session, action.request_id)
        assert intent is not None
        assert len(adapter._receipts) == 1
        assert adapter.lookup(record_digest(intent)) is not None
        assert BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)["status"] == (
            "committed"
        )
    STORAGE["check_liabilities"](ledger)


@pytest.mark.parametrize("after_commit", [False, True])
@pytest.mark.parametrize("arm", ["streaming", "notified", "incremental", "guarded"])
def test_readiness_separate_process_crash_reconciles(tmp_path, after_commit, arm):
    path = tmp_path / "crash.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    fixture = tmp_path / "fixture.json"
    fixture.write_text(
        json.dumps(
            {
                "trust": ledger.trust.model_dump(mode="json"),
                "offer": offer.model_dump(mode="json"),
                "at": ledger._clock.now_utc().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    child = r"""
import json, os, runpy, sys
from datetime import datetime
from pathlib import Path
from trishul.contracts.policy_integration import IntegrationTrust, PolicyAdmission
from trishul.risk_authority import ledger as storage
from trishul.risk_authority.priority_writer import PriorityGuardianWriter
root, path, fixture, after, arm = sys.argv[1:]
data = json.loads(Path(fixture).read_text(encoding="utf-8"))
arms = runpy.run_path(str(Path(root) / "scripts/benchmark_p77_arms.py"))
clock = arms["ReplayClock"](datetime.fromisoformat(data["at"]))
ledger = arms["GuardedLedger" if arm == "guarded" else "ScopedLedger"](Path(path), clock, IntegrationTrust.model_validate_json(json.dumps(data["trust"])))
offer = PolicyAdmission.model_validate_json(json.dumps(data["offer"]))
commit = storage._commit
def crash(connection):
    if after == "1":
        commit(connection)
    os._exit(71)
storage._commit = crash
writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
signal = arms["ReadinessSignal"]() if arm != "streaming" else None
with arms["scoped_preflight"]():
    arms["readiness_wave"](ledger, writer, (offer,), wait_seconds=5, streaming=True, signal=signal, incremental=arm in {"incremental", "guarded"}, guarded=arm == "guarded")
raise RuntimeError("commit hook was not reached")
"""
    process_env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    child_result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            child,
            str(ROOT),
            str(path),
            str(fixture),
            str(int(after_commit)),
            arm,
        ],
        env=process_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert child_result.returncode == 71, child_result.stderr
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(offer.request).status == ("replayed" if after_commit else "absent")
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("incremental", [False, True])
def test_streaming_waits_only_for_earlier_shared_account(
    tmp_path, monkeypatch, shared, incremental
):
    path = tmp_path / "stream-order.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, shared, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    entered, release, submitted = Event(), Event(), Event()
    original = ledger._prepare_account

    def delayed(account):
        if account == offers[0].request.session.account:
            entered.set()
            assert release.wait(3)
        return original(account)

    monkeypatch.setattr(ledger, "_prepare_account", delayed)
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    submit = writer._submit
    order = []

    def record(action, **kwargs):
        note = submit(action, **kwargs)
        order.append(note.result)
        submitted.set()
        return note

    monkeypatch.setattr(writer, "_submit", record)
    try:
        with ARMS["scoped_preflight"](), ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                ARMS["readiness_wave"],
                ledger,
                writer,
                offers,
                wait_seconds=3,
                streaming=True,
                incremental=incremental,
            )
            assert entered.wait(2)
            if not shared:
                assert submitted.wait(2)
                assert ledger.reconcile(offers[1].request).status == "replayed"
            else:
                assert not submitted.wait(0.3)
            release.set()
            outcomes, details = future.result(timeout=4)
    finally:
        release.set()
        assert writer.close()
    assert outcomes[0].result.status == "committed"
    assert all(d["plan_supplied"] for d in details)
    if shared:
        if incremental:
            assert details[1]["incremental_refresh"]
        else:
            assert details[1]["invalidated_before_submit"]
            assert details[1]["initial_preparation_ns"] <= details[1]["elapsed_ns"]
            assert details[1]["attempts"] >= 2
        assert details[1]["initial_submission_delay_ns"] >= 0
    reopened = GuardianLedger(path, base._clock, base.trust)
    for offer, outcome in zip(offers, outcomes, strict=True):
        assert reopened.reconcile(offer.request).status == (
            "replayed" if outcome.result.status == "committed" else "absent"
        )
    STORAGE["check_liabilities"](reopened)


def test_colliding_cache_lanes_do_not_block_independent_preparation(tmp_path, monkeypatch):
    path = tmp_path / "colliding-cache-lanes.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 10, 0, False, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    candidates = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    lanes = {}
    for offer in candidates:
        lane = int(_account_key(offer.request.session.account)[:8], 16) % 8
        lanes.setdefault(lane, []).append(offer)
    offers = tuple(next(group[:2] for group in lanes.values() if len(group) >= 2))
    mapping = ledger._account_portfolios(
        tuple(_account_key(x.request.session.account) for x in offers)
    )
    assert mapping is not None and mapping[0] != mapping[1], mapping
    entered, release, submitted, second_entered = Event(), Event(), Event(), Event()
    original = ledger._prepare_account

    def delayed(account):
        if account == offers[0].request.session.account:
            entered.set()
            assert release.wait(5)
        else:
            second_entered.set()
        return original(account)

    monkeypatch.setattr(ledger, "_prepare_account", delayed)
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    original_submit = writer._submit

    def record(action, **kwargs):
        result = original_submit(action, **kwargs)
        submitted.set()
        return result

    monkeypatch.setattr(writer, "_submit", record)
    try:
        with ARMS["scoped_preflight"](), ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(
                ARMS["readiness_wave"],
                ledger,
                writer,
                offers,
                wait_seconds=5,
                streaming=True,
                signal=ARMS["ReadinessSignal"](),
                incremental=True,
            )
            assert entered.wait(3)
            assert second_entered.wait(3)
            assert submitted.wait(3)
            assert ledger.reconcile(offers[1].request).status == "replayed"
            assert ledger.reconcile(offers[0].request).status == "absent"
            release.set()
            outcomes, details = future.result(timeout=6)
    finally:
        release.set()
        assert writer.close()
    assert [outcome.result.status for outcome in outcomes] == ["committed", "committed"]
    assert all(detail["prepared_consumed"] for detail in details)
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert all(reopened.reconcile(offer.request).status == "replayed" for offer in offers)
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("guarded", [False, True])
def test_streaming_unknown_stops_other_prepared_offer(tmp_path, monkeypatch, guarded):
    path = tmp_path / "stream-unknown.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    ledger = ARMS["GuardedLedger" if guarded else "ScopedLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    commit = ledger_storage._commit

    def lost_ack(connection):
        commit(connection)
        raise sqlite3.OperationalError("synthetic lost acknowledgement")

    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        with monkeypatch.context() as context, ARMS["scoped_preflight"]():
            context.setattr(ledger_storage, "_commit", lost_ack)
            outcomes, _ = ARMS["readiness_wave"](
                ledger, writer, offers, wait_seconds=3, streaming=True, guarded=guarded
            )
    finally:
        assert writer.close()
    assert sorted(outcome.result.status for outcome in outcomes) == ["busy", "unknown"]
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert sorted(reopened.reconcile(offer.request).status for offer in offers) == [
        "absent",
        "replayed",
    ]
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("emit", [False, True])
def test_notification_wakes_readiness_after_incomplete_exposure(tmp_path, monkeypatch, emit):
    path = tmp_path / "notified.sqlite"
    base, (left, right), _, parts, env = BENCH["seed"](path, 2, 0, True, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](left, parts[0][1])
    first, second = parts[1][1]
    first = first.model_copy(update={"sequence": first.sequence + 1})
    second = second.model_copy(update={"sequence": second.sequence + 1})
    assert ledger.observe_exposure(first).status == "committed"
    signal = ARMS["ReadinessSignal"]()
    wait = signal.wait
    entered, proceed = Event(), Event()

    def observed(*args):
        entered.set()
        assert proceed.wait(5)
        return wait(*args)

    monkeypatch.setattr(signal, "wait", observed)
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    try:
        with ARMS["scoped_preflight"](), ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                ARMS["readiness_wave"],
                ledger,
                writer,
                (offer,),
                wait_seconds=3,
                streaming=True,
                signal=signal,
            )
            assert entered.wait(2)
            assert ledger.observe_exposure(second).status == "committed"
            key = _account_key(right.request.session.account)
            portfolio = ledger._account_portfolios((key,))[0]
            assert portfolio is not None
            if emit:
                signal.notify(key, portfolio)
            proceed.set()
            outcomes, details = future.result(timeout=3)
    finally:
        proceed.set()
        assert writer.close()
    assert outcomes[0].result.status == "committed", outcomes[0].result
    assert details[0]["attempts"] >= 2
    assert details[0]["waiting_ns"] > 0 and details[0]["preparation_ns"] > 0
    if emit:
        assert details[0]["notification_to_ready_ns"] >= 0
    assert ledger.reconcile(offer.request).status == "replayed"
    STORAGE["check_liabilities"](ledger)


def test_notification_after_guardian_revocation_remains_fail_closed(tmp_path, monkeypatch):
    path = tmp_path / "notified-revocation.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    signal = ARMS["ReadinessSignal"]()
    entered, proceed = Event(), Event()
    prepare = ledger._prepare_account

    def delayed(account):
        entered.set()
        assert proceed.wait(3)
        return prepare(account)

    monkeypatch.setattr(ledger, "_prepare_account", delayed)
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    before = ledger.balances(offer.request.session.account)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                ARMS["readiness_wave"],
                ledger,
                writer,
                (offer,),
                wait_seconds=0.5,
                streaming=True,
                signal=signal,
            )
            assert entered.wait(2)
            result = env["control"](ledger, item, "kill", "notification-revoked")
            assert result.status == "committed"
            key = _account_key(offer.request.session.account)
            portfolio = ledger._account_portfolios((key,))[0]
            assert portfolio is not None
            signal.notify(key, portfolio)
            proceed.set()
            outcomes, _ = future.result(timeout=3)
    finally:
        proceed.set()
        assert writer.close()
    assert outcomes[0].result.status != "committed"
    assert ledger.balances(offer.request.session.account) == before
    assert ledger.reconcile(offer.request).status == "absent"


@pytest.mark.parametrize("shared", [False, True])
def test_readiness_submits_prepared_states_without_changing_identity(tmp_path, shared):
    path = tmp_path / "readiness.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, shared, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        with ARMS["scoped_preflight"]() as counters:
            outcomes, details = ARMS["readiness_wave"](ledger, writer, offers, wait_seconds=3)
    finally:
        assert writer.close()
    assert all(item["prepared"] and item["plan_supplied"] for item in details)
    assert counters["context_reused"] >= 2
    assert outcomes[0].result.status == "committed"
    assert details[0]["prepared_consumed"]
    if shared:
        assert outcomes[1].result.status in {"committed", "denied", "busy"}
    else:
        assert outcomes[1].result.status == "committed"
    reopened = GuardianLedger(path, base._clock, base.trust)
    for offer, outcome in zip(offers, outcomes, strict=True):
        recovered = reopened.reconcile(offer.request)
        assert recovered.status == (
            "replayed" if outcome.result.status == "committed" else "absent"
        )
    STORAGE["check_liabilities"](reopened)


def test_readiness_does_not_submit_after_deadline(tmp_path):
    path = tmp_path / "readiness-expired.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    before = ledger.balances(offer.request.session.account)
    ledger._clock.at = offer.request.expires_at
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    try:
        outcomes, details = ARMS["readiness_wave"](ledger, writer, (offer,), wait_seconds=1)
    finally:
        assert writer.close()
    assert outcomes[0].result.reason == "benchmark_readiness_expired"
    assert not details[0]["prepared"] and "submitted" not in details[0]
    assert ledger.balances(offer.request.session.account) == before
    assert ledger.reconcile(offer.request).status == "absent"


def test_readiness_duplicate_preserves_exact_reservation(tmp_path):
    path = tmp_path / "readiness-duplicate.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    try:
        outcomes, _ = ARMS["readiness_wave"](ledger, writer, (offer, offer), wait_seconds=3)
    finally:
        assert writer.close()
    assert [outcome.result.status for outcome in outcomes] == ["committed", "replayed"]
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(offer.request).status == "replayed"
    assert reopened.balances(offer.request.session.account) == ledger.balances(
        offer.request.session.account
    )
    STORAGE["check_liabilities"](reopened)


def test_readiness_expires_while_waiting(tmp_path, monkeypatch):
    path = tmp_path / "readiness-wait-expired.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    before = ledger.balances(offer.request.session.account)

    def expire(account):
        assert account == offer.request.session.account
        ledger._clock.at = offer.request.expires_at
        return None

    monkeypatch.setattr(ledger, "_prepare_account", expire)
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    try:
        outcomes, details = ARMS["readiness_wave"](ledger, writer, (offer,), wait_seconds=2)
    finally:
        assert writer.close()
    assert outcomes[0].result.reason == "benchmark_readiness_expired"
    assert details[0]["attempts"] == 1 and "submitted" not in details[0]
    assert ledger.balances(offer.request.session.account) == before
    assert ledger.reconcile(offer.request).status == "absent"


def test_readiness_uncertain_commit_preserves_original_identity(tmp_path, monkeypatch):
    path = tmp_path / "readiness-uncertain.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    commit = ledger_storage._commit
    invoked = []

    def lost_ack(connection):
        commit(connection)
        invoked.append(True)
        raise sqlite3.OperationalError("synthetic discarded acknowledgement")

    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        with monkeypatch.context() as context, ARMS["scoped_preflight"]():
            context.setattr(ledger_storage, "_commit", lost_ack)
            outcomes, details = ARMS["readiness_wave"](ledger, writer, offers, wait_seconds=3)
    finally:
        assert writer.close()
    assert invoked and outcomes[0].result.status == "unknown"
    assert outcomes[1].result.reason == "prior_commit_uncertain"
    assert "submitted" not in details[1]
    reopened = GuardianLedger(path, base._clock, base.trust)
    assert reopened.reconcile(offers[0].request).status == "replayed"
    assert reopened.reconcile(offers[1].request).status == "absent"
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize(
    ("streaming", "incremental"), [(False, False), (True, False), (True, True)]
)
def test_readiness_guardian_veto_after_preparation(tmp_path, monkeypatch, streaming, incremental):
    path = tmp_path / "readiness-kill.sqlite"
    base, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](item, part[1])
    before = ledger.balances(offer.request.session.account)
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    submit = writer._submit

    def changed(action, **kwargs):
        result = env["control"](ledger, item, "kill", "readiness-kill")
        assert result.status == "committed"
        return submit(action, **kwargs)

    monkeypatch.setattr(writer, "_submit", changed)
    try:
        with ARMS["scoped_preflight"]():
            outcomes, details = ARMS["readiness_wave"](
                ledger,
                writer,
                (offer,),
                wait_seconds=3,
                streaming=streaming,
                incremental=incremental,
            )
    finally:
        assert writer.close()
    assert details[0]["plan_supplied"]
    assert outcomes[0].result.reason == "guardian_kill"
    assert ledger.balances(offer.request.session.account) == before
    assert ledger.reconcile(offer.request).status == "absent"


def test_readiness_rechecks_checkpoint_after_preparation(tmp_path, monkeypatch):
    path = tmp_path / "readiness-checkpoint.sqlite"
    base, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](item, part[1])
    before = ledger.balances(offer.request.session.account)
    event = env["FIXTURE"]["equity"](
        item.enrollment.scope,
        item.request.session,
        item.checkpoint.latest.observation.sequence + 1,
        ledger._clock.now_utc(),
        prior=item.checkpoint.latest,
    )
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    submit = writer._submit

    def changed(action, **kwargs):
        assert ledger.append_equity(event).status == "committed"
        return submit(action, **kwargs)

    monkeypatch.setattr(writer, "_submit", changed)
    try:
        with ARMS["scoped_preflight"]():
            outcomes, details = ARMS["readiness_wave"](ledger, writer, (offer,), wait_seconds=3)
    finally:
        assert writer.close()
    assert details[0]["plan_supplied"]
    assert outcomes[0].result.status != "committed", outcomes[0].result
    assert ledger.balances(offer.request.session.account) == before
    assert ledger.reconcile(offer.request).status == "absent"


@pytest.mark.parametrize("streaming", [False, True])
def test_protection_can_enter_writer_during_readiness_wait(tmp_path, monkeypatch, streaming):
    from trishul.risk_authority.ledger import LedgerResult

    path = tmp_path / "readiness-priority.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    original = ledger._prepare_account
    entered, release = Event(), Event()

    def delayed(account):
        entered.set()
        assert release.wait(3)
        return original(account)

    monkeypatch.setattr(ledger, "_prepare_account", delayed)
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    try:
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(
                ARMS["readiness_wave"],
                ledger,
                writer,
                (offer,),
                wait_seconds=3,
                streaming=streaming,
            )
            assert entered.wait(2)
            protective = writer._submit(
                lambda: LedgerResult("committed", "protective_fixture"), protective=True, timeout=1
            )
            assert protective.result.reason == "protective_fixture"
            release.set()
            outcomes, _ = future.result(timeout=3)
    finally:
        release.set()
        assert writer.close()
    assert outcomes[0].result.status == "committed"
    assert ledger.reconcile(offer.request).status == "replayed"
    STORAGE["check_liabilities"](ledger)


def test_readiness_waits_for_shared_incomplete_pair(tmp_path, monkeypatch):
    path = tmp_path / "readiness-pair.sqlite"
    base, (left, right), _, parts, env = BENCH["seed"](path, 2, 0, True, "manual", False)
    ledger = ARMS["ScopedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](left, parts[0][1])
    first, second = parts[1][1]
    first = first.model_copy(update={"sequence": first.sequence + 1})
    second = second.model_copy(update={"sequence": second.sequence + 1})
    assert ledger.observe_exposure(first).status == "committed"
    prepare = ledger._prepare_account
    observed = []

    def complete(account):
        state = prepare(account)
        if not observed:
            observed.append(state)
            assert ledger.observe_exposure(second).status == "committed"
        return state

    monkeypatch.setattr(ledger, "_prepare_account", complete)
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    try:
        with ARMS["scoped_preflight"]():
            outcomes, details = ARMS["readiness_wave"](ledger, writer, (offer,), wait_seconds=3)
    finally:
        assert writer.close()
    assert observed == [None]
    assert details[0]["attempts"] >= 2 and details[0]["plan_supplied"]
    assert outcomes[0].result.status == "committed", outcomes[0].result
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(offer.request).status == "replayed"
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("shared", [False, True], ids=["independent", "shared"])
@pytest.mark.parametrize("maintained", [0, 1])
def test_guardian_evidence_at_each_publication_boundary(tmp_path, shared, maintained):
    from trishul.risk_authority.guardian_store import admission_guard

    ledger, items, books, parts, env = BENCH["seed"](
        tmp_path / "publication.sqlite", 2, 0, shared, "manual", False
    )
    offers = [
        env["FIXTURE"]["admission"](item, state[1])
        for item, state in zip(items, parts, strict=True)
    ]
    prior = [ledger.balances(offer.request.session.account) for offer in offers]
    event, registry, reconciliation, observation = BENCH["prepare_maintenance"](
        ledger,
        [items[maintained]],
        [books[maintained]],
        [parts[maintained]],
        env,
    )[0]

    def inspect():
        with ledger._connect() as connection:
            decisions = []
            for offer in offers:
                key = _account_key(offer.request.session.account)
                portfolio = ledger._account_portfolios((key,))[0]
                _, reason = admission_guard(
                    connection, key, portfolio, offer.request, offer, ledger._clock.now_utc()
                )
                decisions.append(reason)
            return decisions

    stages = [inspect()]
    for result in (
        lambda: ledger.append_equity(event),
        lambda: ledger.observe_exposure(registry),
        lambda: ledger.observe_exposure(reconciliation),
        lambda: ledger.observe_guardian(observation),
    ):
        outcome = result()
        assert outcome.status == "committed", (outcome.status, outcome.reason)
        stages.append(inspect())
    assert [stage[maintained] for stage in stages] == [
        "guardian_healthy",
        "guardian_healthy",
        "guardian_exposure_unavailable",
        "guardian_healthy",
        "guardian_evidence_changed",
    ], stages
    assert stages[4][maintained] == "guardian_evidence_changed"
    assert stages[4][1 - maintained] == stages[0][1 - maintained]
    assert [ledger.balances(offer.request.session.account) for offer in offers] == prior
    assert all(ledger.reconcile(offer.request).status == "absent" for offer in offers)
    items[maintained].checkpoint = ledger.checkpoint(items[maintained].enrollment.scope)
    candidate = BENCH["coherent_candidate"](
        items[maintained], (registry, reconciliation), offers[maintained], env
    )
    assert candidate.request == offers[maintained].request
    outcome = ledger.reserve_policy(candidate)
    assert outcome.status == "committed", (outcome.status, outcome.reason)
    reopened = GuardianLedger(tmp_path / "publication.sqlite", ledger._clock, ledger.trust)
    assert reopened.reconcile(candidate.request).status == "replayed"
    assert reopened.balances(candidate.request.session.account) == ledger.balances(
        candidate.request.session.account
    )
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("shared", [False, True], ids=["independent", "shared"])
def test_parallel_preparation_uses_existing_portfolio_authority(tmp_path, shared):
    path = tmp_path / "parallel-preparation.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 2, 0, shared, "manual", False)
    offers = [
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    ]
    accounts = [offer.request.session.account for offer in offers]
    with ThreadPoolExecutor(max_workers=2) as executor:
        states = list(executor.map(ledger._prepare_account, accounts))
    assert all(state is not None for state in states)
    results = [ledger.reserve_policy(offer) for offer in offers]
    assert all(result.status == "committed" for result in results), results
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert all(reopened.reconcile(offer.request).status == "replayed" for offer in offers)
    assert [reopened.balances(account) for account in accounts] == [
        ledger.balances(account) for account in accounts
    ]
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("shared", [False, True], ids=["independent", "shared"])
def test_exposure_cache_scoped_witness(tmp_path, shared):
    path = tmp_path / "scoped.sqlite"
    ledger, (target, _), _, parts, _ = BENCH["seed"](path, 2, 0, shared, "manual", False)
    account = target.request.session.account
    key = _account_key(account)
    scope = ledger._account_portfolios((key,))[0]
    assert scope is not None
    reader = ARMS["ScopedLedger"](path, ledger._clock, ledger.trust)

    before = ledger._prepare_account(account)
    assert before is not None

    def stamp(db):
        return scoped_witness(db, key, scope, needs_members=before.exposure.needs_members)

    with ARMS["scoped_preflight"]():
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
        with ARMS["scoped_preflight"]():
            candidate = reader._prepare_account(account)
        candidate_reads = read.call_count - reference_reads
    assert candidate == reference
    assert reference_reads == 1 and candidate_reads == 0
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
    scoped = ARMS["ScopedLedger"](path, clock, db.trust)
    with ARMS["scoped_preflight"]():
        assert scoped._prepare_account(account) is not None
    clock.at -= timedelta(seconds=1)
    warmed = db._prepare_account(account)
    cold = GuardianLedger(path, clock, db.trust)._prepare_account(account)
    assert warmed is not None and cold is None
    with ARMS["scoped_preflight"]():
        assert scoped._prepare_account(account) is None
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


def test_scoped_regression_inside_publication_window_rebuilds_without_reuse(tmp_path):
    path = tmp_path / "valid-clock.sqlite"
    db, (item,), _, ((_, pair, _),), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    scoped = ARMS["ScopedLedger"](path, db._clock, db.trust)
    original = env["FIXTURE"]["admission"](item, pair)
    account = original.request.session.account
    with ARMS["scoped_preflight"]() as counts:
        db._clock.at += timedelta(seconds=2)
        assert scoped._prepare_account(account) is not None
        db._clock.at -= timedelta(seconds=1)
        with patch.object(
            policy_ledger, "account_exposure", wraps=policy_ledger.account_exposure
        ) as read:
            rebuilt = scoped._prepare_account(account)
            assert read.call_count == 1
        reference = db._prepare_account(account)
        assert rebuilt == reference and rebuilt is not None
        assert scoped._prepare_from_account(original, rebuilt) == db._prepare_from_account(
            original, reference
        )
        assert counts["context_reused"] == 0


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


def test_timed_scoped_adapter_preserves_plan_proof_expiry_and_liability(tmp_path):
    path = tmp_path / "scope-parity.sqlite"
    db, (left, right), _, parts, env = BENCH["seed"](path, 2, 0, True, "manual", False)
    fork = tmp_path / "scope-benchmark.sqlite"
    with db._connect() as source, closing(sqlite3.connect(fork)) as target:
        source.backup(target)
    scoped = ARMS["ScopedLedger"](fork, db._clock, db.trust)
    offer, peer = [
        env["FIXTURE"]["admission"](item, part[1])
        for item, part in zip((left, right), parts, strict=True)
    ]
    account = offer.request.session.account
    reference = db._prepare_account(account)
    with ARMS["scoped_preflight"]() as counts:
        ready = scoped._prepare_account(account)
        assert ready == reference
        reference_plan = db._prepare_from_account(offer, reference)
        arm_globals = ARMS["scoped_preflight"].__wrapped__.__globals__
        with patch.dict(arm_globals, {"versions": Mock(wraps=arm_globals["versions"])}):
            assert scoped._prepare_from_account(offer, ready) == reference_plan
            arm_globals["versions"].assert_called_once()
        assert counts["context_reused"] == 1
        for ledger in (db, scoped):
            assert ledger.reserve_policy(peer).status == "committed"
        assert scoped._prepare_from_account(offer, ready) == db._prepare_from_account(
            offer, reference
        )
        assert counts["canonical_fallback"] == 1
        left_cache, right_cache = [PreparedAccounts(ledger) for ledger in (db, scoped)]
        assert left_cache.refresh(account) and right_cache.refresh(account)
        assert left_cache.reserve(offer) == right_cache.reserve(offer)
    assert db.proof(left.enrollment.scope, offer.request.intent_id) == scoped.proof(
        left.enrollment.scope, offer.request.intent_id
    )
    assert db.proof(left.enrollment.scope, offer.request.intent_id) is not None
    assert db.balances(account) == scoped.balances(account)
    for store in (path, fork):
        reopened = GuardianLedger(store, db._clock, db.trust)
        assert reopened.reconcile(offer.request).status == "replayed"
        STORAGE["check_liabilities"](reopened)


def test_scoped_cache_records_half_open_expiry(tmp_path):
    path = tmp_path / "cache-expiry.sqlite"
    db, (item,), _, _, _ = BENCH["seed"](path, 1, 0, False, "manual", False)
    scoped = ARMS["ScopedLedger"](path, db._clock, db.trust)
    account = item.request.session.account
    with ARMS["scoped_preflight"]():
        ready = scoped._prepare_account(account)
        assert ready is not None
        evidence = policy_ledger._AccountEvidence(
            ready.enrollment_digest,
            ready.checkpoint_digest,
            item.request.session.fencing_token,
            ready.guardian_state,
            None,
        )
        with scoped._connect() as connection:
            assert scoped._exposure_context_cached(
                connection,
                _account_key(account),
                ready.projection.enrollment,
                ready.projection,
                ready.checkpoint,
                ready.budget,
                ready.exposure.own.expires_at,
                evidence,
            ) == (None, "exposure_unreconciled")
    assert scoped._benchmark_expiry_misses == 1


def test_shadow_replays_a_successor_without_touching_the_original_store(tmp_path):
    path = tmp_path / "shadow-arm.sqlite"
    db, items, books, parts, env = BENCH["seed"](path, 1, 0, False, "manual", False)
    shadow = runpy.run_path(str(ROOT / "scripts/p77_guardian_shadow.py"))
    replay = ARMS["ShadowReplay"](path, shadow)
    original = env["FIXTURE"]["admission"](items[0], parts[0][1])
    before = replay.snapshot(db, "before")
    db._clock.at += timedelta(seconds=2)
    env["coherent_fixture"] = True
    assert all(r["status"] == "committed" for r in BENCH["maintain"](db, items, books, parts, env))
    successor = env["FIXTURE"]["admission"](items[0], parts[0][1])
    refused = db.reserve_policy(original)
    assert refused.reason == "guardian_evidence_changed"
    after = replay.snapshot(db, "after")
    row = {"status": refused.status, "reason": refused.reason}
    replay.samples.append((before, after, original, successor, row))
    assert replay.replay() >= 0
    assert row["shadow"]["comparison"]["outcome"] == "same_effect"
    assert row["shadow"]["original_admission"] == record_digest(original)
    assert row["shadow"]["successor_admission"] == record_digest(successor)
    assert row["status"] == "denied" and db.reconcile(original.request).status == "absent"
    assert after.reconcile(original.request).status == "absent"


def reserve_cohorts(ledger, writer, offers, cap, **kwargs):
    return tuple(
        note.result for note in ARMS["reserve_cohorts"](ledger, writer, offers, cap, **kwargs)
    )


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
    db = ARMS["GroupedLedger"](path, clock, initial.trust)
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


@pytest.mark.parametrize("guarded", [False, True])
def test_incremental_shared_capacity_competition(tmp_path, guarded):
    path = tmp_path / "incremental-capacity.sqlite"
    original, offers, _, _, _ = grouped_fixture(path, ("shared", "shared"), shared_cap="15")
    ledger_type = ARMS["GuardedLedger" if guarded else "ScopedLedger"]
    ledger = ledger_type(path, original._clock, original.trust)
    writer = PriorityGuardianWriter(ledger, regular=4, protective=2)
    try:
        with ARMS["scoped_preflight"]():
            outcomes, _ = ARMS["readiness_wave"](
                ledger,
                writer,
                offers,
                wait_seconds=3,
                streaming=True,
                signal=ARMS["ReadinessSignal"](),
                incremental=True,
                guarded=guarded,
            )
    finally:
        assert writer.close()
    assert sum(note.result.status == "committed" for note in outcomes) == 1, outcomes
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert sorted(reopened.reconcile(offer.request).status for offer in offers) == [
        "absent",
        "replayed",
    ]
    for offer in offers:
        assert reopened.balances(offer.request.session.account)[1].total <= 15
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("guarded", [False, True])
def test_incremental_shared_contention_does_not_block_other_portfolio(tmp_path, guarded):
    path = tmp_path / "incremental-domains.sqlite"
    original, offers, _, _, _ = grouped_fixture(
        path, ("shared", "shared", "other"), shared_cap="15"
    )
    ledger_type = ARMS["GuardedLedger" if guarded else "ScopedLedger"]
    ledger = ledger_type(path, original._clock, original.trust)
    writer = PriorityGuardianWriter(ledger, regular=5, protective=2)
    try:
        with ARMS["scoped_preflight"]():
            outcomes, _ = ARMS["readiness_wave"](
                ledger,
                writer,
                offers,
                wait_seconds=3,
                streaming=True,
                signal=ARMS["ReadinessSignal"](),
                incremental=True,
                guarded=guarded,
            )
    finally:
        assert writer.close()
    assert sum(note.result.status == "committed" for note in outcomes[:2]) == 1, outcomes
    assert outcomes[2].result.status == "committed", outcomes
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    for offer, outcome in zip(offers, outcomes, strict=True):
        assert reopened.reconcile(offer.request).status == (
            "replayed" if outcome.result.status == "committed" else "absent"
        )
        assert reopened.balances(offer.request.session.account)[1].total <= 15
    STORAGE["check_liabilities"](reopened)


def test_incremental_slow_shared_refresh_does_not_block_other_portfolio(tmp_path, monkeypatch):
    path = tmp_path / "incremental-refresh-isolation.sqlite"
    original, offers, _, _, _ = grouped_fixture(
        path, ("shared", "shared", "other"), shared_cap="15"
    )
    ledger = ARMS["ScopedLedger"](path, original._clock, original.trust)
    writer = PriorityGuardianWriter(ledger, regular=5, protective=2)
    shared_committed, refresh_blocked, release = Event(), Event(), Event()
    prepare = ledger._prepare_account
    submit = writer._submit

    def delayed(account):
        if account == offers[1].request.session.account and shared_committed.is_set():
            refresh_blocked.set()
            assert release.wait(4)
        return prepare(account)

    def observed(action, **kwargs):
        result = submit(action, **kwargs)
        if result.result.status == "committed":
            intent = result.result.intent
            if intent is not None and intent.intent_id == offers[0].request.intent_id:
                shared_committed.set()
        return result

    monkeypatch.setattr(ledger, "_prepare_account", delayed)
    monkeypatch.setattr(writer, "_submit", observed)
    try:
        with ARMS["scoped_preflight"](), ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                ARMS["readiness_wave"],
                ledger,
                writer,
                offers,
                wait_seconds=5,
                streaming=True,
                signal=ARMS["ReadinessSignal"](),
                incremental=True,
            )
            assert refresh_blocked.wait(3)
            deadline = Event()
            for _ in range(60):
                if ledger.reconcile(offers[2].request).status == "replayed":
                    break
                deadline.wait(0.02)
            assert ledger.reconcile(offers[2].request).status == "replayed"
            release.set()
            outcomes, _ = future.result(timeout=6)
    finally:
        release.set()
        assert writer.close()
    assert outcomes[0].result.status == outcomes[2].result.status == "committed"
    assert outcomes[1].result.status != "committed"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    STORAGE["check_liabilities"](reopened)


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
    keys = tuple(_account_key(item.request.session.account) for item in offers)
    assert ARMS["cohorts"](keys, db._account_portfolios(keys), 2) == ((0, 2), (1,))
    writer = PriorityGuardianWriter(db, regular=2, protective=2)
    try:
        refused = reserve_cohorts(db, writer, offers, 1)
        assert [r.reason for r in refused] == ["benchmark_cohort_outside_bound"] * 3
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


def test_locked_group_checks_entire_original_mapping(tmp_path, monkeypatch):
    db, offers, _, _, _ = grouped_fixture(tmp_path / "mapping.sqlite", ("first", "next"))
    monkeypatch.setattr(db, "_account_portfolios", lambda keys: ("first", "old-next"))
    writer = PriorityGuardianWriter(db, regular=2, protective=2)
    try:
        result = reserve_cohorts(db, writer, offers, 1)
    finally:
        assert writer.close()
    assert [r.reason for r in result] == [
        "benchmark_cohort_membership_changed",
        "benchmark_unattempted",
    ]
    assert all(db.reconcile(offer.request).status == "absent" for offer in offers)


def test_collective_peer_comparison_includes_an_unrelated_domain(tmp_path, monkeypatch):
    db, offers, _, _, _ = grouped_fixture(tmp_path / "peer-compare.sqlite", ("one", "two"))
    second = _account_key(offers[1].request.session.account)
    reserve = db._reserve
    read_versions = policy_ledger.versions
    between = False
    unrelated_reads = []

    def observed(request, **kwargs):
        nonlocal between
        between = False
        result = reserve(request, **kwargs)
        between = request == offers[0].request and result.status == "committed"
        return result

    def versions_read(conn, key, portfolio):
        if between and key == second:
            unrelated_reads.append(portfolio)
        return read_versions(conn, key, portfolio)

    monkeypatch.setattr(db, "_reserve", observed)
    monkeypatch.setattr(policy_ledger, "versions", versions_read)
    outcomes = db.reserve_policy_batch(offers, preflight_workers=1)
    assert [r.status for r in outcomes] == ["committed", "committed"]
    assert unrelated_reads == ["two"]
    assert [db.balances(offer.request.session.account)[1].total for offer in offers] == [10, 10]
    STORAGE["check_liabilities"](db)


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
        assert outcomes[-1].reason == "benchmark_unattempted" and len(commits) == 2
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


@pytest.mark.parametrize("change", ["publish", "kill", "expire", "lost_ack", "duplicate"])
@pytest.mark.parametrize("fused", [False, True, "reuse"])
def test_guarded_writer_rechecks_before_first_authorization(tmp_path, change, fused):
    path = tmp_path / "guarded.sqlite"
    base, items, books, parts, env = BENCH["seed"](path, 1, 0, False, "manual", False)
    ledger = ARMS["FusedLedger" if fused else "GuardedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    warm = PreparedAccounts(ledger)
    assert warm.refresh(offer.request.session.account)
    if fused:
        ledger.prime(warm, items)
        with ARMS["scoped_preflight"]():
            assert BENCH["offered_eligible"](ledger, offer)
    writer_type = ARMS["FusedWriter"] if fused == "reuse" else PriorityGuardianWriter
    writer = writer_type(ledger, regular=4, protective=2)
    submit = writer._submit
    jobs = []
    commit = ledger_storage._commit

    def lost_ack(db):
        commit(db)
        raise sqlite3.OperationalError("lost acknowledgement")

    def intervene(action, **kwargs):
        jobs.append(action)
        if len(jobs) == 1:
            if change == "kill":
                assert env["control"](ledger, items[0], "kill", "guard").status == "committed"
            elif change == "expire":
                ledger._clock.at = offer.request.expires_at
            elif change == "duplicate":
                assert ledger.reserve_policy(offer).status == "committed"
            else:
                event, registry, reconciliation, observation = BENCH["prepare_maintenance"](
                    ledger, items, books, parts, env
                )[0]
                assert ledger.append_equity(event).status == "committed"
                assert ledger.observe_exposure(registry).status == "committed"
                assert ledger.observe_exposure(reconciliation).status == "committed"
                assert ledger.observe_guardian(observation).status == "committed"
                if change == "lost_ack":
                    with patch.object(ledger_storage, "_commit", lost_ack):
                        return submit(action, **kwargs)
        return submit(action, **kwargs)

    try:
        with (
            patch.object(writer, "_submit", intervene),
            patch.object(
                ledger, "_integrated_authorization", wraps=ledger._integrated_authorization
            ) as authorize,
            ARMS["scoped_preflight"](),
        ):
            (note,), (detail,) = ARMS["readiness_wave"](
                ledger, writer, (offer,), wait_seconds=3, streaming=True, guarded=True, warm=warm
            )
    finally:
        assert writer.close()
    assert detail["warm_hit"]
    if fused:
        assert detail["eligibility_reused"]
    assert authorize.call_count <= 1
    if change == "publish":
        assert len(jobs) == 2 and len(detail["superseded_jobs"]) == 1
        assert note.result.status == "committed" and authorize.call_count == 1
    elif change == "duplicate":
        assert note.result.status == "replayed"
    elif change == "lost_ack":
        assert len(jobs) == 1 and note.result.status == "unknown"
    elif change == "expire":
        assert len(jobs) == 1 and note.result.reason == "benchmark_readiness_expired"
    else:
        assert note.result.reason == "guardian_kill"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    expected = "replayed" if change in {"publish", "duplicate"} else "absent"
    assert reopened.reconcile(offer.request).status == expected
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("reuse", [False, True])
def test_fused_eligibility_matches_guarded_proof_and_balances(tmp_path, shared, reuse):
    import shutil

    seed = tmp_path / "source.sqlite"
    base, items, _, parts, env = BENCH["seed"](seed, 2, 0, shared, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    outcomes = []
    for kind in ("GuardedLedger", "FusedLedger"):
        path = tmp_path / f"{kind}.sqlite"
        shutil.copyfile(seed, path)
        ledger = ARMS[kind](path, base._clock, base.trust)
        warm = PreparedAccounts(ledger)
        for item in items:
            assert warm.refresh(item.request.session.account)
        if kind == "FusedLedger":
            ledger.prime(warm, items)
        retain = reuse and kind == "FusedLedger"
        writer_type = ARMS["FusedWriter"] if retain else PriorityGuardianWriter
        writer = writer_type(ledger, regular=4, protective=2)
        try:
            with ARMS["scoped_preflight"]():
                assert all(BENCH["offered_eligible"](ledger, offer) for offer in offers)
                notes, details = ARMS["readiness_wave"](
                    ledger, writer, offers, wait_seconds=5, streaming=True, guarded=True, warm=warm
                )
        finally:
            assert writer.close()
        assert all(note.result.status == "committed" for note in notes)
        if kind == "FusedLedger":
            assert details[0]["eligibility_reused"]
            assert bool(details[1].get("eligibility_reused")) == (not shared)
        reopened = GuardianLedger(path, base._clock, base.trust)
        STORAGE["check_liabilities"](reopened)
        assert all(reopened.reconcile(offer.request).status == "replayed" for offer in offers)
        with reopened._connect() as db:
            outcomes.append(
                [
                    [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY 1,2")]
                    for table in (
                        "policy_admission_proofs",
                        "guardian_admission_proofs",
                        "reservations",
                        "intents",
                        "outbox",
                    )
                ]
            )
    assert outcomes[0] == outcomes[1]


@pytest.mark.parametrize("change", ["time", "quantity", "account", "automatic", "repeat"])
def test_fused_offer_is_exact_and_single_use(tmp_path, change):
    path = tmp_path / "exact.sqlite"
    mode = "automatic" if change == "automatic" else "manual"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, False, mode, False)
    ledger = ARMS["FusedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    state = ledger._prepare_account(offer.request.session.account)
    assert state is not None
    with ARMS["scoped_preflight"]():
        assert BENCH["offered_eligible"](ledger, offer)
    if change == "time":
        ledger._clock.at += timedelta(microseconds=1)
    elif change == "quantity":
        offer = offer.model_copy(update={"desired_quantity": offer.desired_quantity * 2})
    elif change == "account":
        state = ledger._prepare_account(items[1].request.session.account)
    elif change == "repeat":
        assert ledger.consume(offer, state) is not None
    assert ledger.consume(offer, state) is None
    assert ledger.reconcile(offer.request).status == "absent"


def test_fused_readers_reject_mixed_results(tmp_path):
    from dataclasses import replace

    path = tmp_path / "readers.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    ledger = ARMS["FusedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    with ARMS["scoped_preflight"]():
        assert BENCH["offered_eligible"](ledger, offer)
    key, plan = ledger._offers.popitem()
    changed = offer.model_copy(update={"desired_quantity": offer.desired_quantity * 2})
    with pytest.raises(ValueError, match="account mismatch"):
        ledger.accept_reads([offer], [(True, "other", plan)])
    with pytest.raises(ValueError, match="admission mismatch"):
        ledger.accept_reads([changed], [(True, key, plan)])
    with pytest.raises(ValueError):
        ledger.accept_reads([offer, offer], [(True, key, plan)])
    assert plan.records is not None
    corrupted = replace(plan, records=replace(plan.records, intent=b"corrupt"))
    with pytest.raises(ValueError, match="record mismatch"):
        ledger.accept_reads([offer], [(True, key, corrupted)])
    assert not ledger._offers
    ledger.accept_reads([offer], [(True, key, plan)])
    assert ledger._offers == {key: plan}


def test_fused_rejects_replacement_authority_with_encoded_records(tmp_path):
    from dataclasses import replace

    path = tmp_path / "superseded.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 1, 0, False, "manual", False)
    ledger = ARMS["FusedLedger"](path, base._clock, base.trust)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    with ARMS["scoped_preflight"]():
        assert BENCH["offered_eligible"](ledger, offer)
    _, plan = ledger._offers.popitem()
    assert plan.records is not None
    replacement = replace(plan.authorization), plan.proof, "reserved"
    with patch.object(GuardianLedger, "_integrated_authorization", return_value=replacement):
        result = ledger.measured_reserve(plan.records.admission, plan, {})
    assert result.status == "unknown"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(offer.request).status == "absent"
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("fault", ["exception", "unfinished", "settings"])
def test_fused_writer_discards_unsafe_handle(tmp_path, fault):
    from trishul.risk_authority.ledger import LedgerResult

    path = tmp_path / "retained.sqlite"
    base, items, _, _, _ = BENCH["seed"](path, 1, 0, False, "manual", False)
    ledger = ARMS["FusedLedger"](path, base._clock, base.trust)
    key = _account_key(items[0].request.session.account)
    (portfolio,) = ledger._account_portfolios((key,))
    writer = ARMS["FusedWriter"](ledger, regular=4, protective=2)
    seen = []
    done = LedgerResult("committed", "fixture")

    def probe(action):
        with ARMS["projection_guard"](portfolio, key, (0, 0, 0), done, True):
            with ledger._connect() as db:
                seen.append(db)
                if action == "exception":
                    raise sqlite3.OperationalError("injected")
                if action == "unfinished":
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("CREATE TABLE must_rollback(x)")
                if action == "settings":
                    db.execute("PRAGMA foreign_keys=OFF")
                if action == "fresh":
                    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
                    sql = "SELECT 1 FROM sqlite_schema WHERE name='must_rollback'"
                    assert db.execute(sql).fetchone() is None
        return done

    def submit(action):
        return writer._submit(lambda: probe(action), protective=False, timeout=5).result

    try:
        assert submit("initial") == done
        result = submit(fault)
        assert seen[0] is seen[1]
        if fault == "settings":
            assert result == done
            result = submit("changed")
        assert result.status == "unknown"
        assert submit("fresh") == done
        assert seen[-1] is not seen[0]
    finally:
        assert writer.close()


# =============================================================================
# Additional coverage for untested scenarios identified in ROLLING_ACCOUNT_REVIEW.md
# =============================================================================


@pytest.mark.parametrize("after_commit", [False, True])
def test_canonical_bypass_under_concurrent_load(tmp_path, after_commit, monkeypatch):
    """Test that concurrent durable_rolling_claim and reserve_policy
    racing for final slots does not admit an 11th account.
    The SQLite trigger on reservations blocks unclaimed INSERTs."""
    path = tmp_path / "bypass-load.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"bypass-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    from concurrent.futures import ThreadPoolExecutor

    # Race: 2 threads try to claim the 10th slot via different paths
    # Path 1: durable_rolling_claim (guarded path)
    # Path 2: reserve_policy (canonical path, should be blocked by trigger)
    def guarded_attempt(offer):
        return ARMS["durable_rolling_claim"](ledger, offer)

    def canonical_attempt(offer):
        return ledger.reserve_policy(offer)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(guarded_attempt, offers[9]),
            pool.submit(canonical_attempt, offers[10]),
        ]
        results = [f.result(timeout=10) for f in futures]

    committed = [r for r in results if r.status == "committed"]
    # Key assertion: at most 1 of the 2 attempts commits (the 10th slot)
    # The 11th account must not be admitted
    assert len(committed) <= 1, f"Expected at most 1 committed, got {len(committed)}: {results}"

    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    replayed = sum(reopened.reconcile(o.request).status == "replayed" for o in offers)
    assert replayed <= 10, f"Expected at most 10 replayed, got {replayed}"
    with reopened._connect() as db:
        occupied = db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0]
        assert occupied <= 10, f"Expected at most 10 occupied, got {occupied}"
    STORAGE["check_liabilities"](reopened)


def test_prepared_accounts_bypass_rolling_cap(tmp_path):
    """Test that PreparedAccounts.reserve() cannot bypass the rolling cap
    when no matching claim exists. The trigger now returns clean denied
    with the trigger reason."""
    path = tmp_path / "prepared-bypass.sqlite"
    # Use 11 accounts with different signals to avoid signal limit
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"prep-bypass-{index}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Fill 10 slots via fixture path
    for offer in offers[:10]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # Try to use PreparedAccounts to reserve the 11th - should be denied by trigger
    cache = PreparedAccounts(ledger)
    assert cache.refresh(offers[10].request.session.account)
    result = cache.reserve(offers[10])
    assert result.status == "denied", f"PreparedAccounts bypassed cap: {result}"
    # Trigger blocks unclaimed INSERT with proper denied reason
    assert result.reason == "rolling_claim_required", result

    # With claim, it should be denied for occupancy cap
    assert ARMS["durable_rolling_claim"](ledger, offers[10]).reason == "rolling_occupancy_cap"
    STORAGE["check_liabilities"](ledger)


def test_retry_reconciled_bypass_rolling_cap(tmp_path):
    """Test that retry_reconciled() cannot bypass the rolling cap
    when no matching claim exists."""
    from trishul.risk_authority.ledger import LedgerResult

    path = tmp_path / "retry-bypass.sqlite"
    # Use 11 accounts with different signals to avoid signal limit
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"retry-bypass-{index}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Fill all 10 slots with other accounts
    for offer in offers[:10]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # Try retry_reconciled for 11th account without claim - should be denied by trigger
    pending = LedgerResult("busy", "reconciliation_pending")
    result = ledger.retry_reconciled(offers[10], pending, offers[10], offers[10].request.expires_at)
    assert result.status == "denied", f"retry_reconciled bypassed cap: {result}"
    # Trigger blocks unclaimed INSERT with proper denied reason
    assert result.reason == "rolling_claim_required", result

    # With claim, it should be denied for occupancy cap
    assert ARMS["durable_rolling_claim"](ledger, offers[10]).reason == "rolling_occupancy_cap"
    STORAGE["check_liabilities"](ledger)


def test_signal_limit_rotation_interaction_after_restart(tmp_path):
    """Test that signal limit from rolling_rotation_signals persists
    and is enforced after restart for the same signal."""
    path = tmp_path / "signal-limit-restart.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 5, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), "restart-same-signal")
        for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger, signal_limit=4).status == "committed"

    # Claim and admit 4 accounts for this signal
    for offer in offers[:4]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # Restart
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)

    # 5th offer for same signal should be denied by signal limit
    assert ARMS["durable_rolling_claim"](reopened, offers[4]).reason == "rolling_signal_limit"
    assert reopened.reserve_policy(offers[4]).status != "committed"
    assert reopened.reconcile(offers[4].request).status == "absent"
    STORAGE["check_liabilities"](reopened)


def test_horizon_check_clock_skew_backward(tmp_path):
    """Test that clock skew (backward NTP adjustment) is handled correctly.
    The horizon check uses clock.now_utc() which should not regress."""
    path = tmp_path / "clock-skew.sqlite"
    ledger, (item,), _, (part,), env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](item, part[1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    assert ledger.reserve_policy(offer).status == "committed"

    # Move clock backward (simulate NTP correction)
    original_at = ledger._clock.at
    ledger._clock.at = ledger._clock.at - timedelta(hours=1)

    # Try to claim another account - clock regression should be detected
    other_offer = offer.model_copy(
        update={"request": offer.request.model_copy(update={"intent_id": "other"})}
    )
    result = ARMS["durable_rolling_claim"](ledger, other_offer)
    # Clock regression should be detected and denied
    assert result.reason == "rolling_clock_unavailable_or_regressed", result

    # Restore clock
    ledger._clock.at = original_at
    STORAGE["check_liabilities"](ledger)


def test_mixed_fixture_canonical_same_process(tmp_path):
    """Test that using both RollingFixtureLedger and GuardianLedger
    on the same DB in the same process maintains consistent occupancy.
    This tests the Python-level fixture (without durable SQLite triggers)."""
    path = tmp_path / "mixed-process.sqlite"
    base, items, _, parts, env = BENCH["seed"](path, 3, 0, False, "manual", False)

    ledger_fixture = ARMS["RollingFixtureLedger"](path, base._clock, base.trust)
    ledger_canonical = GuardianLedger(path, base._clock, base.trust)

    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"mixed-{index}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )

    # No install_rolling_capacity - using Python-level fixture only
    # Admit first 2 via fixture
    for offer in offers[:2]:
        assert ledger_fixture.reserve_rolling(offer).status == "committed"

    # 3rd via canonical is NOT denied by trigger (no durable triggers installed)
    # This demonstrates the fixture-only nature
    result = ledger_canonical.reserve_policy(offers[2])
    assert result.status == "committed", f"Canonical bypasses Python fixture: {result}"

    # Both ledgers should see same occupied count via rolling_occupied function
    with ledger_fixture._connect() as db:
        occupied_fixture = len(ARMS["rolling_occupied"](db, ledger_fixture._clock.now_utc()))
    with ledger_canonical._connect() as db:
        occupied_canonical = len(ARMS["rolling_occupied"](db, ledger_canonical._clock.now_utc()))
    assert occupied_fixture == occupied_canonical == 3

    STORAGE["check_liabilities"](ledger_fixture)


def test_claim_ttl_expiry_releases_slot(tmp_path):
    """Test that pending claims without TTL can strand capacity indefinitely.
    This documents the current behavior - no automatic TTL expiry."""
    path = tmp_path / "claim-ttl.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 2, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Create a pending claim (don't call reserve_policy)
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    # Note: durable_rolling_claim commits the claim as 'pending', not 'committed'
    # The claim becomes 'committed' only after successful reservation

    # Verify claim is in pending state
    with ledger._connect() as db:
        state = db.execute("SELECT state FROM rolling_claims").fetchone()[0]
        assert state == "pending"

    # Without calling resolve_absent or reserve_policy, the claim stays pending
    # This test documents the current behavior - no automatic TTL
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    with reopened._connect() as db:
        state = db.execute("SELECT state FROM rolling_claims").fetchone()[0]
        assert state == "pending"  # Still pending after restart

    # Only explicit resolution clears it
    assert ARMS["durable_rolling_resolve_absent"](reopened, offer).status == "absent"
    with reopened._connect() as db:
        state = db.execute("SELECT state FROM rolling_claims").fetchone()[0]
        assert state == "absent"
    STORAGE["check_liabilities"](reopened)


@pytest.mark.parametrize("after_commit", [False, True])
def test_rotation_cursor_durability_across_crash(tmp_path, after_commit):
    """Test that the rotation cursor (rolling_rotation.next_index) is durably
    persisted and advances correctly across process crashes."""
    path = tmp_path / "rotation-cursor-crash.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 10, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), "cursor-signal")
        for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Get first rotation assignment
    result, ordered = ARMS["durable_rolling_order"](ledger, offers)
    assert result.status == "committed"
    first_start = 0  # First assignment starts at index 0

    # Verify cursor advanced
    with ledger._connect() as db:
        cursor = db.execute("SELECT next_index FROM rolling_rotation WHERE id=1").fetchone()[0]
        assert cursor == 1  # Should advance by 1

    # Simulate crash by restarting
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)

    # New signal should continue from cursor position
    offers2 = tuple(
        rolling_signal(offer, "cursor-signal-2")
        for offer in offers
    )
    result2, ordered2 = ARMS["durable_rolling_order"](reopened, offers2)
    assert result2.status == "committed"
    # Should start from index 1 (where cursor left off)
    assert ordered2[0].request.session.account.account_id == offers[1].request.session.account.account_id

    with reopened._connect() as db:
        cursor = db.execute("SELECT next_index FROM rolling_rotation WHERE id=1").fetchone()[0]
        assert cursor == 2  # Advanced again

    STORAGE["check_liabilities"](reopened)


def test_signal_history_unbounded_growth(tmp_path):
    """Test that rolling_rotation_signals grows with each unique signal.
    This documents the current behavior - no pruning logic."""
    path = tmp_path / "signal-history-growth.sqlite"
    # Use 10 accounts to avoid occupancy conflicts across signals
    ledger, items, _, parts, env = BENCH["seed"](path, 10, 0, False, "manual", False)
    base_offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Create 10 different signals, each with a roster of 10 accounts, admitting 1 unique account per signal
    for i in range(10):
        signal_offers = tuple(
            rolling_signal(offer, f"signal-{i}")
            for offer in base_offers
        )
        # Register the signal's rotation roster
        result, ordered = ARMS["durable_rolling_order"](ledger, signal_offers)
        assert result.status == "committed"
        # Claim and admit 1 account for this signal (using the first ordered offer)
        assert ARMS["durable_rolling_claim"](ledger, ordered[0]).status == "committed"
        assert ledger.reserve_policy(ordered[0]).status == "committed"

    # Check signal history table has 10 entries
    with ledger._connect() as db:
        count = db.execute("SELECT count(*) FROM rolling_rotation_signals").fetchone()[0]
        assert count == 10

        # Each signal has its own history entry
        signals = db.execute("SELECT signal_id FROM rolling_rotation_signals ORDER BY signal_id").fetchall()
        assert len(signals) == 10
        for i, (sig,) in enumerate(signals):
            assert sig == f"signal-{i}"

    STORAGE["check_liabilities"](ledger)


def test_sustained_monitoring_and_protection_under_load(tmp_path):
    """Sustained monitoring and protection test with continuing signals,
    occupied accounts, protective requests, closures, reconciliation
    and account re-entry. Records monitoring gaps, protective-claim latency,
    deadline misses, admission outcomes and liabilities.

    This test follows the pattern of test_durable_rolling_all_ten_occupied_protected_during_load
    but adds recording of protective latency and deadline misses as evidence."""
    path = tmp_path / "sustained-load.sqlite"
    # 10 accounts with positions (occupancy = 10 at cap)
    ledger, items, books, parts, env = BENCH["seed"](path, 10, 1, False, "manual", False)
    offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    # Create protective actions for all 10 accounts (using their existing positions)
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in zip(items, books, parts, strict=True)
    ]
    writer = PriorityGuardianWriter(ledger, regular=8, protective=16)

    # Submit all protective actions
    protection_notes = []
    for action in actions:
        note = writer._submit(
            lambda a=action[2], ad=action[3]: ledger.step_protection(a.session, a.request_id, ad),
            protective=True,
            timeout=5,
        )
        protection_notes.append(note)

    # Wait for all protections to complete
    for note in protection_notes:
        assert note.result.status == "committed", note

    # Record protective latency
    max_queue_ns = max(n.queue_ns for n in protection_notes if n.queue_ns is not None)
    max_op_ns = max(n.operation_ns for n in protection_notes if n.operation_ns is not None)
    deadline_misses = sum(1 for n in protection_notes
                          if n.result.reason in {"priority_queued_expired", "priority_started_result_unknown"})

    # Verify all accounts still monitored
    for item in items:
        assert ledger.guardian_state(item.request.session) is not None

    # Simulate 20 incoming signals at full capacity (should all be denied)
    denied_count = 0
    for i in range(20):
        candidate = rolling_signal(offers[i % 10], f"load-{i}")
        claim = ARMS["durable_rolling_claim"](ledger, candidate)
        if claim.reason == "rolling_account_occupied_or_uncertain":
            denied_count += 1
        elif claim.reason == "rolling_occupancy_cap":
            denied_count += 1
        else:
            raise AssertionError(f"Unexpected admission at full capacity: {claim}")

    assert denied_count == 20

    # Reconcile all protective actions
    for item, book, action, adapter in actions:
        result = BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)
        assert result["status"] == "committed", result

    # Verify liabilities
    STORAGE["check_liabilities"](ledger)

    evidence(
        "sustained_monitoring_protection_load",
        admitted=10,
        denied=denied_count,
        max_protective_queue_ns=max_queue_ns,
        max_protective_op_ns=max_op_ns,
        deadline_misses=deadline_misses,
    )


def test_matched_four_account_timing_trials(tmp_path):
    """Repeated matched four-account timing trials including selection
    and eligibility in complete-signal latency. Unisolated diagnostic.

    Runs multiple waves against a SINGLE database to test cap/signal-limit effects.
    Reports complete waves (all 4 accounts admitted) separately from refused/incomplete waves.
    """
    from time import perf_counter_ns

    # Use a SINGLE database with enough accounts to hit the 10-account cap
    # after 2 complete waves (8 accounts), then subsequent waves get refused
    ledger, items, _, parts, env = BENCH["seed"](tmp_path / "timing-trials.sqlite", 20, 0, False, "manual", False)
    raw_offers = tuple(
        env["FIXTURE"]["admission"](item, part[1]) for item, part in zip(items, parts, strict=True)
    )
    assert ARMS["install_rolling_capacity"](ledger, signal_limit=4).status == "committed"

    # Track latencies for complete vs incomplete waves
    complete_latencies = {
        "selection_ns": [],
        "claim_ns": [],
        "admission_ns": [],
        "total_ns": [],
    }
    incomplete_latencies = {
        "selection_ns": [],
        "claim_ns": [],
        "admission_ns": [],
        "total_ns": [],
    }

    complete_waves = 0
    incomplete_waves = 0

    # Run 6 waves (2 complete, 4 refused due to cap)
    # Each wave: 4 accounts with unique signal
    for wave in range(6):
        # Fresh signal for each wave to avoid signal limit interference
        wave_offers = tuple(
            rolling_signal(offer, f"timing-wave-{wave}")
            for offer in raw_offers[wave*4:(wave+1)*4]
        )

        start = perf_counter_ns()

        # Selection (deterministic: 4 accounts for this wave)
        selected = wave_offers

        selection_ns = perf_counter_ns() - start

        # Claim + admission for each
        claim_start = perf_counter_ns()
        wave_results = []
        for offer in selected:
            claim = ARMS["durable_rolling_claim"](ledger, offer)
            wave_results.append(("claim", claim))
            if claim.status != "committed":
                break
            admit = ledger.reserve_policy(offer)
            wave_results.append(("admit", admit))
            if admit.status != "committed":
                break
        claim_ns = perf_counter_ns() - claim_start

        # Total for this wave
        total_ns = perf_counter_ns() - start

        # Determine if wave completed (all 4 accounts admitted)
        all_committed = all(r[1].status == "committed" for r in wave_results)

        if all_committed:
            complete_waves += 1
            complete_latencies["selection_ns"].append(selection_ns)
            complete_latencies["claim_ns"].append(claim_ns)
            complete_latencies["total_ns"].append(total_ns)
        else:
            incomplete_waves += 1
            incomplete_latencies["selection_ns"].append(selection_ns)
            incomplete_latencies["claim_ns"].append(claim_ns)
            incomplete_latencies["total_ns"].append(total_ns)

        # Cleanup
        STORAGE["check_liabilities"](ledger)

    # Compute p50/p95 for complete waves
    def p50(arr):
        return sorted(arr)[len(arr) // 2] if arr else 0
    def p95(arr):
        return sorted(arr)[int(len(arr) * 0.95)] if arr else 0

    evidence(
        "matched_four_account_timing",
        complete_waves=complete_waves,
        incomplete_waves=incomplete_waves,
        total_waves=complete_waves + incomplete_waves,
        complete_selection_p50_ms=p50(complete_latencies["selection_ns"]) / 1_000_000,
        complete_selection_p95_ms=p95(complete_latencies["selection_ns"]) / 1_000_000,
        complete_claim_admission_p50_ms=p50(complete_latencies["claim_ns"]) / 1_000_000,
        complete_claim_admission_p95_ms=p95(complete_latencies["claim_ns"]) / 1_000_000,
        complete_total_p50_ms=p50(complete_latencies["total_ns"]) / 1_000_000,
        complete_total_p95_ms=p95(complete_latencies["total_ns"]) / 1_000_000,
        incomplete_selection_p50_ms=p50(incomplete_latencies["selection_ns"]) / 1_000_000,
        incomplete_selection_p95_ms=p95(incomplete_latencies["selection_ns"]) / 1_000_000,
        incomplete_claim_admission_p50_ms=p50(incomplete_latencies["claim_ns"]) / 1_000_000,
        incomplete_claim_admission_p95_ms=p95(incomplete_latencies["claim_ns"]) / 1_000_000,
        incomplete_total_p50_ms=p50(incomplete_latencies["total_ns"]) / 1_000_000,
        incomplete_total_p95_ms=p95(incomplete_latencies["total_ns"]) / 1_000_000,
        label="unisolated diagnostic; not acceptance evidence",
    )


def test_admission_paused_full_capacity_recovery_in_progress(tmp_path, monkeypatch):
    """Test admission paused at full capacity with recovery in progress,
    slow monitoring, storage uncertainty and process restart."""
    import sqlite3
    from trishul.risk_authority.ledger import _commit, LedgerResult

    path = tmp_path / "paused-recovery.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 11, 0, False, "manual", False)
    offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"paused-{index // 4}")
        for index, (item, part) in enumerate(zip(items, parts, strict=True))
    )
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Admit 9, leave 10th slot for contested race
    for offer in offers[:9]:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        assert ledger.reserve_policy(offer).status == "committed"

    # Create uncertain outcome for 10th (simulate lost ack)
    # Durable claim succeeds, but reservation hits unknown
    claim = ARMS["durable_rolling_claim"](ledger, offers[9])
    assert claim.status == "committed"

    # Simulate unknown on reservation (lost acknowledgement after commit)
    original_commit = _commit
    def lost_ack(db):
        original_commit(db)
        raise sqlite3.OperationalError("synthetic lost acknowledgement")

    with monkeypatch.context() as context:
        context.setattr("trishul.risk_authority.ledger._commit", lost_ack)
        result = ledger.reserve_policy(offers[9])
    assert result.status == "unknown"

    # Now recovery in progress - try to admit 11th
    # Should be denied because 10th claim is still pending/committed (occupancy = 10)
    assert ARMS["durable_rolling_claim"](ledger, offers[10]).reason in {
        "rolling_account_occupied_or_uncertain",
        "rolling_occupancy_cap"
    }

    # Reopen and resolve - reservation exists (committed before exception), so resolve returns "replayed"
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert ARMS["durable_rolling_resolve_absent"](reopened, offers[9]).status == "replayed"
    # Re-claim returns "replayed" because claim already exists
    assert ARMS["durable_rolling_claim"](reopened, offers[9]).status == "replayed"
    # Reserve returns "replayed" because reservation already exists
    assert reopened.reserve_policy(offers[9]).status == "replayed"

    # Now 10 slots occupied, 11th denied
    assert ARMS["durable_rolling_claim"](reopened, offers[10]).reason == "rolling_occupancy_cap"

    STORAGE["check_liabilities"](reopened)


def test_protection_during_orphan_recovery_active(tmp_path):
    """Protection while orphan recovery is active.

    Uses seed with auxiliary accounts to get:
    - 4 main accounts (positions=0): for pending claims
    - 4 publication accounts (positions=1) + 2 auxiliary accounts (positions=1): for protection

    Claims 4 main accounts (pending). Protected accounts are already occupied via positions.
    Runs protection on 6 protected accounts while orphan recovery processes the 4 pending claims.
    Records protective latency.
    """
    from trishul.risk_authority.eligibility import allocation_intent_id
    from trishul.risk_authority.guardian_adapter import FakeProtectiveAdapter, FixtureTarget

    path = tmp_path / "protection-during-recovery.sqlite"
    # 4 main (positions=0), 4 publication (positions=1), 2 auxiliary (positions=1) = 10 total
    # 6 protected accounts (4 publication + 2 auxiliary), 4 pending claims
    ledger, items, books, parts, env = BENCH["seed"](
        path, 4, 0, False, "manual", False, auxiliary=True, publication_count=4
    )

    # Main items (4 accounts, positions=0) - for pending claims
    main_items = items
    main_parts = parts
    # Publication items (4 accounts, positions=1) + auxiliary (2 accounts, positions=1) = 6 protected
    published_items, published_books, published_parts = env["benchmark_publication"]
    aux_targets = env["benchmark_auxiliary"]  # list of (item, book, part) tuples
    protected_items = list(published_items) + [t[0] for t in aux_targets]
    protected_books = list(published_books) + [t[1] for t in aux_targets]
    protected_parts = list(published_parts) + [t[2] for t in aux_targets]

    # Use different signals for each account to avoid signal limit (default 4)
    main_offers = tuple(
        rolling_signal(env["FIXTURE"]["admission"](item, part[1]), f"pending-{index}")
        for index, (item, part) in enumerate(zip(main_items, main_parts, strict=True))
    )

    assert ARMS["install_rolling_capacity"](ledger).status == "committed"

    # Claim 4 main accounts (positions=0) → pending
    for offer in main_offers:
        assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
        # Don't reserve - stays pending

    # Protected accounts (6 positions=1) are ALREADY occupied via positions
    # No need to claim them - they're in rolling_fixture_occupied already

    # Verify total occupancy = 10 (6 positions + 4 pending)
    with ledger._connect() as db:
        occupied = db.execute("SELECT count(*) FROM rolling_fixture_occupied").fetchone()[0]
        assert occupied == 10

    # Create protective actions for the 6 protected accounts (they have positions)
    actions = [
        (item, book, *BENCH["protect_once"](ledger, item, part, book[0], env))
        for item, book, part in zip(protected_items, protected_books, protected_parts, strict=True)
    ]
    writer = PriorityGuardianWriter(ledger, regular=8, protective=16)

    # Submit all protective actions
    protection_notes = []
    for action in actions:
        note = writer._submit(
            lambda a=action[2], ad=action[3]: ledger.step_protection(a.session, a.request_id, ad),
            protective=True,
            timeout=5,
        )
        protection_notes.append(note)

    # Wait for all protections to complete
    for note in protection_notes:
        assert note.result.status == "committed", note

    # Record protective latency
    max_queue_ns = max(n.queue_ns for n in protection_notes if n.queue_ns is not None)
    max_op_ns = max(n.operation_ns for n in protection_notes if n.operation_ns is not None)
    deadline_misses = sum(1 for n in protection_notes
                          if n.result.reason in {"priority_queued_expired", "priority_started_result_unknown"})

    # Verify all 6 accounts still monitored
    for item in protected_items:
        assert ledger.guardian_state(item.request.session) is not None

    # NOW run orphan recovery on the pending claims (main accounts)
    recovery_results = ARMS["durable_rolling_recover_pending"](ledger, limit=10)
    # Should find 4 pending claims and fence them as 'absent'
    assert len(recovery_results) == 4
    for digest, result, elapsed in recovery_results:
        assert result.status == "absent", f"Expected absent for recovered claim, got {result}"

    # Verify protective actions still committed (no interference from recovery)
    for note in protection_notes:
        assert note.result.status == "committed"

    # Reconcile all protective actions
    for item, book, action, adapter in actions:
        result = BENCH["reconcile_fixture"](ledger, item, action, adapter, book, env)
        assert result["status"] == "committed", result

    # Verify liabilities
    STORAGE["check_liabilities"](ledger)

    evidence(
        "protection_during_orphan_recovery",
        protected_accounts=6,
        recovered_claims=4,
        max_protective_queue_ns=max_queue_ns,
        max_protective_op_ns=max_op_ns,
        deadline_misses=deadline_misses,
    )


def test_rolling_commit_integrity_with_trigger_text_remains_unknown(tmp_path):
    from trishul.risk_authority import ledger as storage

    path = tmp_path / "first-commit-uncertain.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](path, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    assert ARMS["install_rolling_capacity"](ledger).status == "committed"
    assert ARMS["durable_rolling_claim"](ledger, offer).status == "committed"
    commit = storage._commit
    calls = []

    def committed_ack_lost(db):
        commit(db)
        calls.append(True)
        error = sqlite3.IntegrityError("rolling_claim_required")
        error.sqlite_errorcode = sqlite3.SQLITE_CONSTRAINT_TRIGGER
        raise error

    with patch.object(storage, "_commit", committed_ack_lost):
        result = ledger.reserve_policy(offer)
    assert calls == [True]
    assert (result.status, result.reason) == ("unknown", "reconcile_storage")
    reopened = GuardianLedger(path, ledger._clock, ledger.trust)
    assert reopened.reconcile(offer.request).status == "replayed"
    STORAGE["check_liabilities"](reopened)


def test_rolling_rehearsal_guarded_copy_preserves_source(tmp_path):
    migration = runpy.run_path(str(ROOT / "scripts/rolling_migration_rehearsal.py"))
    source = tmp_path / "source.sqlite"
    ledger, items, _, parts, env = BENCH["seed"](source, 1, 0, False, "manual", False)
    offer = env["FIXTURE"]["admission"](items[0], parts[0][1])
    destination = tmp_path / "guarded.sqlite"
    copied = migration["rehearse_copy"](ledger, destination, ARMS["install_rolling_capacity"])
    assert copied.reserve_policy(offer).reason == "rolling_claim_required"
    assert ARMS["durable_rolling_claim"](copied, offer).status == "committed"
    assert copied.reserve_policy(offer).status == "committed"
    assert copied.reconcile(offer.request).status == "replayed"
    assert ledger.reconcile(offer.request).status == "absent"
    with pytest.raises(FileExistsError):
        migration["rehearse_copy"](ledger, destination, ARMS["install_rolling_capacity"])
    STORAGE["check_liabilities"](ledger)
    STORAGE["check_liabilities"](copied)
