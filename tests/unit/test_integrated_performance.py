"""Regressions for collective admission and bounded offline writer ordering."""

import runpy
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest

from trishul.contracts.types import canonical_bytes, verified_contract
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult
from trishul.risk_authority.priority_writer import PriorityGuardianWriter

GUARDIAN = runpy.run_path(str(Path(__file__).with_name("test_guardian.py")))
FIXTURE = GUARDIAN["FIXTURE"]


def shared(path, ceiling):
    kits = tuple(FIXTURE["prepare"](account) for account in ("collective-a", "collective-b"))
    prior, clock = FIXTURE["open_ledger"](path, kits)
    ledger = GuardianLedger(path, clock, prior.trust)
    assert ledger.enable_guardian().status == "committed"
    items = []
    for kit in kits:
        ready = FIXTURE["install"](ledger, clock, kit, portfolio="collective", shared_cap=ceiling)
        _, pair, _ = GUARDIAN["healthy"](ledger, ready)
        items.append(FIXTURE["admission"](ready, pair))
    return ledger, items


@pytest.mark.parametrize(("ceiling", "expected"), [("10000", 2), ("15", 1)])
def test_collective_rebases_only_when_exact_amount_fits(tmp_path, monkeypatch, ceiling, expected):
    ledger, items = shared(tmp_path / "batch.sqlite", ceiling)
    captured = []
    evaluate = ledger._evaluate_admission

    def traced(*args, **kwargs):
        captured.append(kwargs.get("watcher_dependencies") is None)
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(ledger, "_evaluate_admission", traced)
    outcomes = ledger.reserve_policy_batch(tuple(items), preflight_workers=2)
    assert sum(item.status == "committed" for item in outcomes) == expected
    assert captured.count(False) == 2
    assert captured.count(True) == 2 - expected
    assert (
        sum(ledger.balances(item.request.session.account)[0].total for item in items)
        == 10 * expected
    )


def test_batch_after_commit_connection_loss_does_not_retry(tmp_path, monkeypatch):
    from trishul.risk_authority import ledger

    db, items = shared(tmp_path / "loss.sqlite", "10000")
    original = ledger._commit
    calls = []

    def lost(conn):
        original(conn)
        calls.append(1)
        raise sqlite3.OperationalError("fixture lost acknowledgement after commit")

    monkeypatch.setattr(ledger, "_commit", lost)
    assert [r.status for r in db.reserve_policy_batch(tuple(items))] == ["unknown", "unknown"]
    assert len(calls) == 1
    for item in items:
        result = db.reconcile(item.request)
        assert result.status == "replayed" and result.intent is None
        assert db.balances(item.request.session.account)[0].total == 10


def test_record_cache_never_accepts_changed_bytes_at_old_address(tmp_path):
    db, items = shared(tmp_path / "cache.sqlite", "10000")
    state = db.guardian_state(items[0].request.session)
    wire = canonical_bytes(state)
    from hashlib import sha256

    digest = sha256(wire).hexdigest()
    assert verified_contract(type(state), wire, digest) == state
    assert verified_contract(type(state), wire, digest) == state
    with pytest.raises(ValueError, match="digest mismatch"):
        verified_contract(
            type(state), wire.replace(b"verified_observation", b"foreign_observation"), digest
        )


def test_reserved_lane_runs_first_after_active_call(tmp_path, monkeypatch):
    ledger, items = shared(tmp_path / "priority.sqlite", "10000")
    active, release = Event(), Event()
    order = []

    def admission(item):
        if item is items[0]:
            active.set()
            assert release.wait(2)
        order.append("regular")
        return LedgerResult("committed", "synthetic_fixture")

    def protective(*args):
        order.append("protective")
        return LedgerResult("committed", "synthetic_fixture")

    monkeypatch.setattr(ledger, "reserve_policy", admission)
    monkeypatch.setattr(ledger, "step_protection", protective)
    writer = PriorityGuardianWriter(ledger, regular=1, protective=1)

    def pending(index):
        limit = monotonic() + 1
        while monotonic() < limit:
            with writer._monitor:
                if writer._work[index]:
                    return True
            sleep(0.001)
        return False

    with ThreadPoolExecutor(max_workers=3) as pool:
        try:
            original = pool.submit(writer.reserve, items[0], timeout=0.1)
            assert active.wait(1)
            regular = pool.submit(writer.reserve, items[1])
            assert pending(0)
            protected = pool.submit(writer.protect, items[0].request.session, "fixture", None)
            assert pending(1)
            assert writer.reserve(items[1]).result.reason == "priority_lane_full"
            assert original.result().result.status == "unknown"
            assert not order
            release.set()
            assert protected.result().result.status == "committed"
            assert regular.result().result.status == "committed"
            assert order == ["regular", "protective", "regular"]
        finally:
            release.set()
            assert writer.close()


def test_portfolio_membership_rule_recomputes_after_prior_batch_member(tmp_path, monkeypatch):
    from trishul.contracts.rule_policy import MeasurementCheck, Money

    check = MeasurementCheck(
        schema_version=1,
        type="measurement",
        topic="portfolio_risk",
        target="portfolio",
        limit=Money(schema_version=1, unit="cash", currency="USD", amount="15"),
        breach_when="ge",
    )
    rule = FIXTURE["entry"](
        check, rule_id="portfolio-risk", family="portfolio_risk", rule_type="portfolio_risk"
    )
    path = tmp_path / "portfolio-members.sqlite"
    kits = tuple(
        FIXTURE["prepare"](account, extra=(rule,)) for account in ("members-a", "members-b")
    )
    prior, clock = FIXTURE["open_ledger"](path, kits)
    db = GuardianLedger(path, clock, prior.trust)
    assert db.enable_guardian().status == "committed"
    items = []
    for kit in kits:
        ready = FIXTURE["install"](db, clock, kit, portfolio="members-shared")
        _, pair, _ = GUARDIAN["healthy"](db, ready)
        items.append(FIXTURE["admission"](ready, pair))
    captured = []
    evaluate = db._evaluate_admission

    def traced(*args, **kwargs):
        captured.append(kwargs.get("watcher_dependencies") is None)
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(db, "_evaluate_admission", traced)
    outcomes = db.reserve_policy_batch(tuple(items), preflight_workers=2)
    assert {r.status for r in outcomes} == {"committed", "denied"}
    assert captured.count(False) == 2 and captured.count(True) == 1
    assert sum(db.balances(item.request.session.account)[0].total for item in items) == 10


@pytest.mark.parametrize(("receipt", "charged"), [("canceled", 0), ("filled", 10)])
def test_broker_update_between_prepare_and_batch_blocks_unreconciled_portfolio(
    tmp_path, monkeypatch, receipt, charged
):
    db, (first, peer) = shared(tmp_path / "broker-race.sqlite", "10000")
    assert db.reserve_policy(first).status == "committed"
    prepare = db._prepare_admission
    report = FIXTURE["_PHASE6"]["report_for"](first.request, receipt)
    mutated = []

    def cross(admission):
        result = prepare(admission)
        if not mutated:
            assert result is not None
            assert db.apply_report(report).status == "committed"
            mutated.append(1)
        return result

    monkeypatch.setattr(db, "_prepare_admission", cross)
    output = db.reserve_policy_batch((peer,))
    assert len(mutated) == 1 and output[0].status != "committed"
    assert db.balances(first.request.session.account)[0].total == charged
    assert db.balances(peer.request.session.account)[0].total == 0
