"""Synthetic late-exposure and external order ownership regressions."""

import runpy
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from trishul.contracts.execution import BrokerOrderReplacement, TerminalExposureReview
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.ledger import CandidateLedger, Exposure, _account_key

MANAGED = runpy.run_path(str(Path(__file__).with_name("test_multi_account.py")))
GUARDIAN = runpy.run_path(str(Path(__file__).with_name("test_guardian.py")))
POLICY = GUARDIAN["FIXTURE"]
REPORT = MANAGED["report_for"]
V = {"schema_version": 1}


def managed_account(ledger, name, portfolio="shared"):
    request = MANAGED["fixture"](name)
    lease = MANAGED["enroll"](ledger, request, portfolio=portfolio)
    return MANAGED["bound"](request, lease), MANAGED["bound"](request, lease, signal_id="next")


def assert_totals(ledger):
    with ledger._connect() as db:
        portfolio_amounts = {}
        for account, portfolio, reserved, committed in db.execute(
            "SELECT id,portfolio_id,reserved,committed FROM accounts"
        ):
            rows = db.execute(
                "SELECT reserved,committed FROM reservations WHERE account=?", (account,)
            ).fetchall()
            amounts = Decimal(reserved), Decimal(committed)
            assert amounts == tuple(sum(Decimal(r[i]) for r in rows) for i in (0, 1))
            old = portfolio_amounts.get(portfolio, (Decimal(0), Decimal(0)))
            portfolio_amounts[portfolio] = tuple(a + b for a, b in zip(old, amounts, strict=True))
        for portfolio, reserved, committed in db.execute(
            "SELECT id,reserved,committed FROM portfolios"
        ):
            assert portfolio_amounts[portfolio] == (Decimal(reserved), Decimal(committed))


@pytest.mark.parametrize(
    ("terminal", "fill_status"),
    [("canceled", "filled"), ("rejected", "filled"), ("canceled", "partial_fill")],
)
@pytest.mark.parametrize("event_offset,receive_offset", [(1, 2), (1, 3), (2, 2), (3, 4)])
def test_terminal_late_fill_quarantines_account_and_peer(
    tmp_path, terminal, fill_status, event_offset, receive_offset
):
    path = tmp_path / "terminal.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    original, next_request = managed_account(ledger, "a")
    peer, _ = managed_account(ledger, "b")
    independent, _ = managed_account(ledger, "c", "independent")
    assert ledger.reserve_managed(original).status == "committed"
    issued = clock.at
    clock.at = issued + timedelta(seconds=2)
    assert (
        ledger.apply_report(
            REPORT(original, terminal, event_at=clock.at, received_at=clock.at)
        ).status
        == "committed"
    )
    clock.at = issued + timedelta(seconds=receive_offset)
    fill_values = (
        {"fill_quantity": "0.5", "cumulative_quantity": "0.5", "fill_price": "100"}
        if fill_status == "partial_fill"
        else {}
    )
    late = REPORT(
        original,
        fill_status,
        event_at=issued + timedelta(seconds=event_offset),
        received_at=clock.at,
        **fill_values,
    )
    assert ledger.apply_report(late).reason == "terminal_exposure_conflict"
    reopened = CandidateLedger(path, clock)
    assert reopened.apply_report(late).reason == "same_conflicting_report"
    with ThreadPoolExecutor(max_workers=1) as pool:
        peer_result = pool.submit(reopened.reserve_managed, peer)
        assert reopened.reserve_managed(next_request).reason == "unresolved_broker_conflict"
        assert peer_result.result().reason == "unresolved_portfolio_exposure"
    assert reopened.reserve_managed(independent).status == "committed"
    assert reopened.balances(original.session.account)[0] == Exposure(Decimal(10), Decimal(0))
    assert_totals(reopened)


def test_terminal_accepts_consistent_historical_partial(tmp_path):
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](tmp_path / "history.sqlite", clock)
    req, _ = managed_account(ledger, "a")
    assert ledger.reserve_managed(req).status == "committed"
    start = clock.at
    clock.at += timedelta(seconds=2)
    assert (
        ledger.apply_report(REPORT(req, "filled", event_at=clock.at, received_at=clock.at)).status
        == "committed"
    )
    before = ledger.balances(req.session.account)
    partial = REPORT(
        req,
        "partial_fill",
        event_at=start,
        received_at=clock.at,
        fill_quantity="0.5",
        cumulative_quantity="0.5",
        fill_price="100",
    )
    assert ledger.apply_report(partial).reason == "historical_partial_recorded"
    assert ledger.apply_report(partial).reason == "same_report"
    assert ledger.balances(req.session.account) == before
    assert_totals(ledger)


@pytest.mark.parametrize("guardian", [False, True])
def test_integrated_terminal_conflict_requires_scoped_review(tmp_path, guardian):
    path = tmp_path / "integrated.sqlite"
    kits = [POLICY["prepare"](f"safety-{i}") for i in range(2)]
    if guardian:
        ledger, clock, ready = GUARDIAN["use"](path, *kits, portfolios=("shared", "shared"))
        pairs = [GUARDIAN["healthy"](ledger, item)[1] for item in ready]
    else:
        ledger, clock = POLICY["open_ledger"](path, kits)
        ready = [POLICY["install"](ledger, clock, kit, portfolio="shared") for kit in kits]
        pairs = [POLICY["observations"](ledger, item) for item in ready]
    a, b = [POLICY["admission"](item, pair) for item, pair in zip(ready, pairs, strict=True)]
    assert ledger.reserve_policy(a).status == "committed"
    original = clock.at
    clock.at += timedelta(seconds=2)
    assert (
        ledger.apply_report(
            REPORT(a.request, "canceled", event_at=clock.at, received_at=clock.at)
        ).status
        == "committed"
    )
    fill = REPORT(a.request, "filled", event_at=original, received_at=clock.at)
    assert ledger.apply_report(fill).reason == "terminal_exposure_conflict"
    reopened = type(ledger)(path, clock, ledger.trust)
    assert reopened.reserve_policy(b).reason == "unresolved_portfolio_exposure"
    with reopened._connect() as db:
        (digest,) = db.execute("SELECT digest FROM execution_conflict_evidence").fetchone()
    review = TerminalExposureReview(
        **V,
        session=a.request.session,
        intent_id=a.request.intent_id,
        conflict_digests=(digest,),
        evidence_digest="f" * 64,
        final_quantity="1",
        confirmed_at=clock.at,
        no_live_remainder=True,
    )
    approval = GUARDIAN["review"](ready[0], review, "terminal-review", at=clock.at)
    proposer = GUARDIAN["OWNER"]
    assert (
        reopened.reconcile_terminal_exposure(
            review.model_copy(update={"final_quantity": Decimal(0)}), approval, proposer
        ).reason
        == "terminal_review_unapproved"
    )
    result = reopened.reconcile_terminal_exposure(review, approval, proposer)
    assert result.status == "committed" and result.intent is None
    assert reopened.reconcile_terminal_exposure(review, approval, proposer).status == "denied"
    assert reopened.apply_report(fill).reason == "same_conflicting_report"
    reserved, committed = (
        reopened.balances(a.request.session.account)[0].reserved,
        reopened.balances(a.request.session.account)[0].committed,
    )
    assert reserved == 0 and committed > 0
    assert_totals(reopened)


def test_atomic_ownership_and_independent_ticket_reuse(tmp_path):
    path = tmp_path / "scope.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    a, b = managed_account(ledger, "a")
    c, _ = managed_account(ledger, "b", "independent")
    for request in (a, b, c):
        assert ledger.reserve_managed(request).status == "committed"
    reports = [REPORT(r, "accepted", broker_event_id=f"event-{i}") for i, r in enumerate((a, b, c))]
    reopened = CandidateLedger(path, clock)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(ledger.apply_report, reports[0])
        second = reopened.apply_report(reports[1])
        outcomes = [future.result(), second]
    assert sorted(x.status for x in outcomes) == ["committed", "conflict"]
    for item in reports[:2]:
        assert reopened.apply_report(item).status == "replayed"
    assert reopened.apply_report(reports[2]).status == "committed"
    assert reopened.balances(a.session.account)[0] == Exposure(Decimal(20), Decimal(0))
    assert_totals(reopened)


def test_legacy_duplicate_bindings_remain_quarantined(tmp_path):
    path = tmp_path / "legacy.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    a, b = managed_account(ledger, "a")
    peer, _ = managed_account(ledger, "b")
    for request in (a, b):
        assert ledger.reserve_managed(request).status == "committed"
    with ledger._connect() as db:
        db.execute("UPDATE reservations SET broker_order='legacy-duplicate',status='accepted'")
    reopened = CandidateLedger(path, clock)
    assert reopened.reserve_managed(peer).reason == "ambiguous_legacy_broker_ownership"
    assert reopened.enable_broker_ownership().status == "committed"
    assert reopened.enable_broker_ownership().status == "committed"
    with reopened._connect() as db:
        assert db.execute("SELECT count(*) FROM broker_order_ownership").fetchone()[0] == 0
        assert (
            db.execute(
                "SELECT count(*) FROM reservations WHERE broker_order='legacy-duplicate'"
            ).fetchone()[0]
            == 2
        )
    assert reopened.reserve_managed(peer).reason == "ambiguous_legacy_broker_ownership"
    assert_totals(reopened)


def test_previous_ownership_sidecar_cannot_be_bypassed(tmp_path):
    path = tmp_path / "legacy-sidecar.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    a, b = managed_account(ledger, "a")
    for request in (a, b):
        assert ledger.reserve_managed(request).status == "committed"
    key = _account_key(a.session.account)
    with ledger._connect() as db:
        db.execute(
            "CREATE TABLE broker_ownership(account TEXT, intent TEXT, broker_order_id TEXT, registered_at TEXT)"
        )
        db.execute(
            "INSERT INTO broker_ownership VALUES (?, ?, ?, ?)",
            (key, a.intent_id, "legacy-ticket", clock.at.isoformat()),
        )
    report = REPORT(b, "accepted", broker_order_id="legacy-ticket")
    assert ledger.apply_report(report).reason == "broker_order_ownership_conflict"
    assert ledger.apply_report(report).reason == "same_conflicting_report"
    assert_totals(ledger)


def test_old_terminal_review_records_fail_closed_for_shared_portfolio(tmp_path):
    path = tmp_path / "legacy-review.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    a, _ = managed_account(ledger, "a")
    peer, _ = managed_account(ledger, "b")
    independent, _ = managed_account(ledger, "c", "independent")
    with ledger._connect() as db:
        db.execute("CREATE TABLE terminal_exposure_reviews(account TEXT, reviewed_by TEXT)")
        db.execute(
            "INSERT INTO terminal_exposure_reviews VALUES (?, ?)",
            (_account_key(a.session.account), "prior-reviewer"),
        )
    assert ledger.reserve_managed(peer).reason == "legacy_terminal_review_requires_reconciliation"
    assert ledger.reserve_managed(independent).status == "committed"
    with ledger._connect() as db:
        assert db.execute("SELECT count(*) FROM terminal_exposure_reviews").fetchone()[0] == 1


def test_explicit_zero_fill_replacement_retains_both_ticket_owners(tmp_path):
    path = tmp_path / "replacement.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    a, b = managed_account(ledger, "a")
    for request in (a, b):
        assert ledger.reserve_managed(request).status == "committed"
    assert ledger.apply_report(REPORT(a, "accepted")).status == "committed"
    replacement = BrokerOrderReplacement(
        **V, previous_ticket="order", evidence_digest="e" * 64, predecessor_closed_unfilled=True
    )
    new = REPORT(a, "accepted", broker_order_id="replacement", broker_event_id="replace-event")
    assert ledger.apply_report(new, replacement=replacement).status == "committed"
    reopened = CandidateLedger(path, clock)
    assert reopened.apply_report(new, replacement=replacement).status == "replayed"
    with reopened._connect() as db:
        assert [
            tuple(r)
            for r in db.execute(
                "SELECT ticket,replaces FROM broker_order_ownership ORDER BY ticket"
            )
        ] == [("order", None), ("replacement", "order")]
    claim = REPORT(b, "accepted", broker_event_id="alias-old")
    assert reopened.apply_report(claim).reason == "broker_order_ownership_conflict"
    assert_totals(reopened)


def test_ownership_survives_writer_process_exit(tmp_path):
    path = tmp_path / "process.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    a, b = managed_account(ledger, "a")
    for request in (a, b):
        assert ledger.reserve_managed(request).status == "committed"
    payload = tmp_path / "accepted.json"
    payload.write_text(REPORT(a, "accepted").model_dump_json(), encoding="utf-8")
    script = """
import runpy,sys
from pathlib import Path
from trishul.contracts.execution import ExecutionReport
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.ledger import CandidateLedger
fixture = runpy.run_path(sys.argv[1])
ledger = CandidateLedger(Path(sys.argv[2]), fixture["TestClock"]())
report = ExecutionReport.model_validate_json(Path(sys.argv[3]).read_bytes())
assert ledger.apply_report(report).status == "committed"
"""
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            script,
            str(Path(__file__).with_name("test_multi_account.py")),
            str(path),
            str(payload),
        ],
        check=True,
        timeout=15,
    )
    assert (
        CandidateLedger(path, clock)
        .apply_report(REPORT(b, "accepted", broker_event_id="other"))
        .reason
        == "broker_order_ownership_conflict"
    )
    assert_totals(ledger)


@pytest.mark.parametrize("guardian", [False, True])
def test_integrated_ownership_conflict_blocks_shared_peer(tmp_path, guardian):
    path = tmp_path / "integrated-owner.sqlite"
    kits = [POLICY["prepare"](f"owner-{i}") for i in range(2)]
    if guardian:
        ledger, clock, ready = GUARDIAN["use"](path, *kits, portfolios=("shared", "shared"))
        pairs = [GUARDIAN["healthy"](ledger, item)[1] for item in ready]
    else:
        ledger, clock = POLICY["open_ledger"](path, kits)
        ready = [POLICY["install"](ledger, clock, kit, portfolio="shared") for kit in kits]
        pairs = [POLICY["observations"](ledger, item) for item in ready]
    a, b = [POLICY["admission"](item, pair) for item, pair in zip(ready, pairs, strict=True)]
    assert ledger.reserve_policy(a).status == "committed"
    assert (
        ledger.apply_report(
            REPORT(a.request, "canceled", event_at=clock.at, received_at=clock.at)
        ).status
        == "committed"
    )
    signal = a.request.signal.model_copy(update={"signal_id": "another-signal"})
    second = a.request.model_copy(
        update={
            "signal": signal,
            "intent_id": allocation_intent_id(signal, a.request.session.account),
        }
    )
    refreshed = POLICY["observations"](ledger, ready[0], seq=2)
    if guardian:
        with ledger._connect() as db:
            prior = ledger._get_guardian_state(db, _account_key(a.request.session.account))
        observation = GUARDIAN["observation"](
            ready[0], refreshed, sequence=2, predecessor=prior.observation
        )
        assert ledger.observe_guardian(observation).status == "committed"
    second_offer = POLICY["admission"](ready[0], refreshed).model_copy(update={"request": second})
    outcome = ledger.reserve_policy(second_offer)
    assert outcome.status == "committed", outcome.reason
    conflict = REPORT(second, "accepted", event_at=clock.at, received_at=clock.at)
    assert ledger.apply_report(conflict).reason == "broker_order_ownership_conflict"
    reopened = type(ledger)(path, clock, ledger.trust)
    assert reopened.reserve_policy(b).reason == "unresolved_portfolio_exposure"
    assert reopened.apply_report(conflict).reason == "same_conflicting_report"
    assert_totals(reopened)


def test_ownership_schema_failure_rolls_back_additive_changes(tmp_path):
    path = tmp_path / "schema.sqlite"
    clock = MANAGED["TestClock"]()
    ledger = MANAGED["start"](path, clock)
    a, _ = managed_account(ledger, "a")
    assert ledger.reserve_managed(a).status == "committed"
    with ledger._connect() as db:
        db.execute("CREATE TABLE reservations_broker_order (collision TEXT)")
    assert ledger.enable_broker_ownership().status == "unknown"
    reopened = CandidateLedger(path, clock)
    with reopened._connect() as db:
        assert (
            db.execute("SELECT 1 FROM sqlite_schema WHERE name='broker_order_ownership'").fetchone()
            is None
        )
    assert reopened.balances(a.session.account)[0] == Exposure(Decimal(10), Decimal(0))
    assert_totals(reopened)
