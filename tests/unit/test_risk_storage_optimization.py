"""Offline indexed exposure, compilation and recovery regressions."""

import runpy
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from decimal import Context, Decimal, localcontext
from pathlib import Path
from threading import Event

import pytest

from trishul.account_management import BoundedPolicyWriter
from trishul.contracts.policy_integration import ExposureMember
from trishul.contracts.rule_evidence import Interval, record_digest
from trishul.risk_authority.checkpoints import legacy_result
from trishul.risk_authority.exposure_index import account_exposure, portfolio_exposure
from trishul.risk_authority.ledger import LedgerResult
from trishul.risk_authority.policy_checks import _portfolio_external, paired_exposure

FIXTURE = runpy.run_path(str(Path(__file__).with_name("test_policy_integration.py")))
V = {"schema_version": 1}


def use(path, *kits):
    db, clock = FIXTURE["open_ledger"](path, kits)
    ready = [FIXTURE["install"](db, clock, kit, portfolio="fixture-portfolio") for kit in kits]
    return db, clock, ready


def incoming(db, ready, *, members=(), seq=1):
    return FIXTURE["admission"](ready, FIXTURE["observations"](db, ready, members=members, seq=seq))


def position(ready, quantity="0.25", risk="12.50000001"):
    return ExposureMember(
        **V,
        obligation="position-control",
        kind="position",
        group="fixture-idea",
        instrument_id=ready.request.signal.instrument_id,
        side="long",
        quantity=quantity,
        risk=risk,
    )


def test_reconciliation_retry_refuses_unknown_and_expired_original(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "retry-boundary.sqlite", kit)
    offer = incoming(db, ready)
    account = offer.request.session.account
    before = db.balances(account)
    unknown = LedgerResult("unknown", "commit_ack_unknown")
    assert (
        db.retry_reconciled(offer, unknown, offer, deadline=clock.at + timedelta(seconds=1)).reason
        == "not_reconciliation_pending"
    )
    pending = LedgerResult("busy", "reconciliation_pending")
    assert db.retry_reconciled(offer, pending, offer, deadline=clock.at).reason == (
        "reconciliation_retry_expired"
    )
    assert db.balances(account) == before
    assert db.reconcile(offer.request).status == "absent"


def test_reconciliation_retry_preserves_original_for_duplicate_requests(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "retry-duplicate.sqlite", kit)
    offer = incoming(db, ready)
    pending = LedgerResult("busy", "reconciliation_pending")
    deadline = clock.at + timedelta(seconds=2)
    first = db.retry_reconciled(offer, pending, offer, deadline)
    second = db.retry_reconciled(offer, pending, offer, deadline)
    assert first.status == "committed"
    assert second.status == "replayed"
    assert db.reconcile(offer.request).status == "replayed"


def test_reconciliation_retry_changed_risk_ceiling(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "retry-changed.sqlite", kit)
    offer = incoming(db, ready)
    changed = offer.model_copy(
        update={
            "request": offer.request.model_copy(
                update={"risk_ceiling": offer.request.risk_ceiling / 2}
            )
        }
    )
    pending = LedgerResult("busy", "reconciliation_pending")
    result = db.retry_reconciled(offer, pending, changed, clock.at + timedelta(seconds=2))
    assert result.status != "committed", (result.status, result.reason)
    assert db.reconcile(offer.request).status == "absent"


@pytest.mark.parametrize("field", ["max_quantity", "entry", "stop"])
def test_reconciliation_retry_changed_sizing(tmp_path, field):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "retry-sizing.sqlite", kit)
    original = incoming(db, ready)
    account = original.request.session.account
    before = db.balances(account)
    sizing = original.request.sizing
    altered = sizing.model_copy(update={field: getattr(sizing, field) * Decimal("1.1")})
    changed = original.model_copy(
        update={"request": original.request.model_copy(update={"sizing": altered})}
    )
    pending = LedgerResult("busy", "reconciliation_pending")
    result = db.retry_reconciled(original, pending, changed, clock.at + timedelta(seconds=2))
    assert result.status != "committed", (field, result.status, result.reason)
    assert db.balances(account) == before
    assert db.reconcile(original.request).status == "absent"


def test_reconciliation_retry_wrong_account(tmp_path):
    kits = (FIXTURE["prepare"]("first"), FIXTURE["prepare"]("second"))
    db, clock, (first, second) = use(tmp_path / "retry-account.sqlite", *kits)
    original = incoming(db, first)
    wrong = incoming(db, second)
    accounts = (original.request.session.account, wrong.request.session.account)
    before = [db.balances(account) for account in accounts]
    pending = LedgerResult("busy", "reconciliation_pending")
    result = db.retry_reconciled(original, pending, wrong, clock.at + timedelta(seconds=2))
    assert result.status != "committed", (result.status, result.reason)
    assert [db.balances(account) for account in accounts] == before
    assert db.reconcile(original.request).status == "absent"
    assert db.reconcile(wrong.request).status == "absent"


def test_reconciliation_retry_changed_strategy(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "retry-strategy.sqlite", kit)
    original = incoming(db, ready)
    signal = original.request.signal
    strategy = signal.strategy.model_copy(update={"revision": "different-revision"})
    request = original.request.model_copy(
        update={"signal": signal.model_copy(update={"strategy": strategy})}
    )
    changed = original.model_copy(update={"request": request})
    before = db.balances(original.request.session.account)
    result = db.retry_reconciled(
        original,
        LedgerResult("busy", "reconciliation_pending"),
        changed,
        clock.at + timedelta(seconds=2),
    )
    assert result.status != "committed", (result.status, result.reason)
    assert db.balances(original.request.session.account) == before
    assert db.reconcile(original.request).status == "absent"


def test_reconciliation_retry_lost_commit_acknowledgement(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "retry-ack.sqlite", kit)
    original = incoming(db, ready)
    connect = sqlite3.connect
    lost = []

    class LostAck(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            result = super().execute(sql, parameters)
            if sql == "COMMIT" and not lost:
                lost.append(True)
                raise sqlite3.OperationalError("synthetic acknowledgement loss")
            return result

    def connection(*args, **kwargs):
        return connect(*args, **kwargs, factory=LostAck)

    with monkeypatch.context() as context:
        context.setattr(sqlite3, "connect", connection)
        result = db.retry_reconciled(
            original,
            LedgerResult("busy", "reconciliation_pending"),
            original,
            clock.at + timedelta(seconds=2),
        )
    assert lost and result.status == "unknown"
    reopened, _ = FIXTURE["open_ledger"](tmp_path / "retry-ack.sqlite", (kit,))
    assert reopened.reconcile(original.request).status == "replayed"
    balances = reopened.balances(original.request.session.account)
    assert balances == db.balances(original.request.session.account)
    repeated = reopened.retry_reconciled(
        original,
        LedgerResult("busy", "reconciliation_pending"),
        original,
        clock.at + timedelta(seconds=2),
    )
    assert repeated.status == "replayed"
    assert reopened.balances(original.request.session.account) == balances


def test_index_matches_full_recomputation_and_reconciles_atomic_mutation(tmp_path):
    kits = (FIXTURE["prepare"]("first"), FIXTURE["prepare"]("second"))
    db, clock, (first, second) = use(tmp_path / "aggregate.sqlite", *kits)
    positions = (position(first), position(second, "0.5", "7.25"))
    a, b = (
        incoming(db, first, members=(positions[0],)),
        incoming(db, second, members=(positions[1],)),
    )
    key = record_digest(first.enrollment.scope.binding.account)
    with db._connect() as conn, localcontext(Context(prec=512)):
        original = paired_exposure(conn, key, first.enrollment, a.request.session, clock.at)
        optimized = account_exposure(conn, key, first.enrollment, a.request.session, clock.at)
        assert original is not None and optimized is not None
        assert optimized.external == original.external
        expected = _portfolio_external(conn, "fixture-portfolio", key, original, "USD", clock.at)
        actual = portfolio_exposure(
            conn,
            "fixture-portfolio",
            key,
            clock.at,
            original.as_of,
            "USD",
            need_members=True,
        )
        assert actual == expected and actual[0] == Decimal("19.75000001")
        summary = conn.execute(
            "SELECT count,quantity,liability FROM verified_exposure_groups WHERE account=? AND kind='idea'",
            (key,),
        ).fetchone()
        assert tuple(summary) == (1, "0.25", "12.50000001")
    opened = db.reserve_policy(a)
    assert opened.status == "committed"
    assert db.compatibility(b).outcome == "accept"
    with db._connect() as conn, localcontext(Context(prec=512)):
        full = paired_exposure(conn, key, first.enrollment, a.request.session, clock.at)
        assert full is not None and len(full.members) == 2
        assert full.external == Decimal("12.50000001")
    obligation = positions[0].model_copy(
        update={
            "obligation": opened.intent.intent_id,
            "kind": "reservation",
            "quantity": opened.intent.quantity,
            "risk": db.balances(opened.intent.session.account)[0].total,
        }
    )
    fresh_first = FIXTURE["observations"](db, first, members=(positions[0], obligation), seq=2)
    half = fresh_first[0].model_copy(update={"sequence": 3})
    assert db.observe_exposure(half).status == "committed"
    pending = db.reserve_policy(b)
    assert (pending.status, pending.reason) == ("busy", "reconciliation_pending")
    assert db.hold(second.enrollment.scope) is None
    counterpart = fresh_first[1].model_copy(update={"sequence": 3})
    assert db.observe_exposure(counterpart).status == "committed"
    refreshed = incoming(db, second, members=(positions[1],), seq=2)
    committed = db.retry_reconciled(b, pending, refreshed, deadline=clock.at + timedelta(seconds=2))
    assert committed.status == "committed"
    assert committed.intent.intent_id == b.request.intent_id
    assert db.reconcile(b.request).status == "replayed"
    account, portfolio = db.balances(b.request.session.account)
    assert account.total > 0 and portfolio.total >= account.total
    assert db.hold(second.enrollment.scope) is None


def test_compiled_admission_is_revalidated_after_checkpoint_cas(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "cas.sqlite", kit)
    candidate = incoming(db, ready)
    saved = db._prepare_admission
    saved_internal = db._prepare_admission_internal
    calls = []
    locked_rechecks = []

    def inspect_internal(connection, *args, **kwargs):
        if kwargs.get("full_evaluation"):
            locked_rechecks.append(connection.in_transaction)
        return saved_internal(connection, *args, **kwargs)

    def swap(admission):
        result = saved(admission)
        if not calls:
            assert result is not None
            changed = FIXTURE["equity"](
                kit.scope,
                candidate.request.session,
                3,
                clock.at,
                prior=ready.checkpoint.latest,
            )
            assert db.append_equity(changed).status == "committed"
        calls.append(result)
        return result

    monkeypatch.setattr(db, "_prepare_admission", swap)
    monkeypatch.setattr(db, "_prepare_admission_internal", inspect_internal)
    assert db.reserve_policy(candidate).reason == "admission_predecessor_changed"
    assert len(calls) == 1 and locked_rechecks == [True]
    assert db.proof(kit.scope, candidate.request.intent_id) is None
    assert db.hold(kit.scope) is None


def test_stress_drawdown_is_distinct_from_order_ceiling_and_expired_profile_is_unknown(tmp_path):
    kit = FIXTURE["prepare"](ceiling="90")
    db, clock, (ready,) = use(tmp_path / "strategy.sqlite", kit)
    original = incoming(db, ready)
    prof = ready.profiles[0].model_copy(update={"stress_drawdown_cash": Decimal("60")})
    approval = FIXTURE["signed"](prof, record_digest(kit.scope), "strong-profile")
    assert db.register_strategy(prof, approval, "owner-proposer").status == "committed"
    preview = db.compatibility(original.model_copy(update={"profiles": (record_digest(prof),)}))
    assert preview.outcome == "accept" and preview.stressed_drawdown == 60
    assert preview.per_order_stop_risk == 10 < preview.stressed_drawdown < preview.current_headroom
    expired = prof.model_copy(
        update={"valid": Interval(**V, start=clock.at - timedelta(days=1), end=clock.at)}
    )
    approval = FIXTURE["signed"](expired, record_digest(kit.scope), "expired-profile")
    assert db.register_strategy(expired, approval, "owner-proposer").status == "committed"
    assert (
        db.compatibility(
            original.model_copy(update={"profiles": (record_digest(expired),)})
        ).outcome
        == "unknown"
    )


def test_checkpoint_cursor_survives_restart_and_rejects_stale_tail(tmp_path):
    kit = FIXTURE["prepare"]()
    path = tmp_path / "rebuild.sqlite"
    db, clock, (ready,) = use(path, kit)
    expected = db.preview_checkpoint_rebuild(kit.scope)
    assert db.begin_checkpoint_rebuild(kit.scope).status == "committed"
    assert db.step_checkpoint_rebuild(kit.scope, limit=1).reason == "rebuild_progress"
    assert db.preview_checkpoint_rebuild(kit.scope) is None
    db, _ = FIXTURE["open_ledger"](path, (kit,), clock)
    assert db.step_checkpoint_rebuild(kit.scope, limit=1).reason == "rebuild_ready_for_review"
    assert db.preview_checkpoint_rebuild(kit.scope) == expected
    extra = FIXTURE["equity"](
        kit.scope, ready.request.session, 3, clock.at, prior=ready.checkpoint.latest
    )
    assert db.append_equity(extra).status == "committed"
    assert db.step_checkpoint_rebuild(kit.scope, limit=1).reason == "rebuild_predecessor_changed"
    assert db.preview_checkpoint_rebuild(kit.scope) is None
    assert db.begin_checkpoint_rebuild(kit.scope).status == "committed"
    assert db.step_checkpoint_rebuild(kit.scope, limit=3).reason == "rebuild_ready_for_review"
    proposal = db.preview_checkpoint_rebuild(kit.scope)
    approval = FIXTURE["signed"](proposal, record_digest(kit.scope), "rebuilt")
    assert db.rebuild_checkpoint(kit.scope, approval, "owner-proposer").status == "committed"
    assert db.hold(kit.scope)[1] == "checkpoint_reconciled_requires_reset"


def test_overall_only_native_breach_reports_correct_reason(tmp_path):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "native-breach.sqlite", kit)
    mark = FIXTURE["equity"](
        kit.scope, ready.request.session, 3, clock.at, gross="0", prior=ready.checkpoint.latest
    )
    assert db.append_equity(mark).status == "committed"
    assert legacy_result(db.checkpoint(kit.scope)).reasons == ("overall_breach",)


def test_legacy_upgrade_is_additive_and_requires_fresh_index(tmp_path):
    kit = FIXTURE["prepare"]()
    path = tmp_path / "upgrade.sqlite"
    db, clock, (ready,) = use(path, kit)
    original = incoming(db, ready)
    with closing(sqlite3.connect(path, autocommit=True)) as db_raw:
        # Isolated migration fixture for the previously accepted v3 schema.
        tables = (
            "verified_exposure_groups",
            "verified_exposure",
            "verified_portfolio",
            "risk_generation",
            "risk_rebuilds",
        )
        triggers = [
            r[0]
            for r in db_raw.execute(
                "SELECT name FROM sqlite_schema WHERE type='trigger' AND name LIKE 'risk_gen_%'"
            )
        ]
        for name in triggers:
            db_raw.execute(f"DROP TRIGGER {name}")
        for name in tables:
            db_raw.execute(f"DROP TABLE {name}")
        db_raw.execute("DROP INDEX accounts_by_portfolio")
        db_raw.execute("PRAGMA user_version=3")
    assert db.enable_policy_integration().status == "committed"
    assert db.checkpoint(kit.scope) == ready.checkpoint
    refreshed = incoming(db, ready)
    assert refreshed == original
    assert db.reserve_policy(refreshed).status == "committed"
    assert db.reconcile(refreshed.request).status == "replayed"


def test_bounded_queue_distinguishes_queued_expiry_and_started_unknown():
    entered, unblock = Event(), Event()

    class BlockingFixture:
        def reserve_policy(self, admission):
            entered.set()
            assert unblock.wait(3)
            return LedgerResult("committed", "fixture")

    writer = BoundedPolicyWriter(BlockingFixture(), capacity=1)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            running = pool.submit(writer.timed_reserve, None, timeout_seconds=0.3)
            assert entered.wait(1)
            refused = writer.timed_reserve(None, timeout_seconds=0.05)
            assert refused.result.reason == "policy_writer_queue_expired"
            timed_out = running.result(timeout=1)
            assert timed_out.result.status == "unknown"
            assert not writer.close(timeout_seconds=0.05)
    finally:
        unblock.set()
        assert writer.close()


def test_preflight_survives_unrelated_portfolio_mutation(tmp_path, monkeypatch):
    first, second = (FIXTURE["prepare"](name) for name in ("isolated-a", "isolated-b"))
    db, clock = FIXTURE["open_ledger"](tmp_path / "independent.sqlite", (first, second))
    a = FIXTURE["install"](db, clock, first, portfolio="first-only")
    b = FIXTURE["install"](db, clock, second, portfolio="second-only")
    original = incoming(db, a)
    incoming(db, b)
    prepare = db._prepare_admission
    seen = []

    def mutate_after_read(attempt):
        result = prepare(attempt)
        assert result is not None
        seen.append(result)
        mark = FIXTURE["equity"](
            second.scope, b.request.session, 3, clock.at, prior=b.checkpoint.latest
        )
        assert db.append_equity(mark).status == "committed"
        return result

    monkeypatch.setattr(db, "_prepare_admission", mutate_after_read)
    assert db.reserve_policy(original).status == "committed"
    assert len(seen) == 1


def test_two_shared_reservations_keep_verified_external_exposure(tmp_path):
    kits = (FIXTURE["prepare"]("one"), FIXTURE["prepare"]("two"))
    db, clock, (first, second) = use(tmp_path / "shared.sqlite", *kits)
    first_pos = position(first)
    second_pos = position(second)
    a = incoming(db, first, members=(first_pos,))
    b = incoming(db, second, members=(second_pos,))
    got = db.reserve_policy(a)
    assert got.status == "committed"
    assert db.reserve_policy(b).status == "committed"
    assert db.reserve_policy(a).status == "replayed"
    key = record_digest(a.request.session.account)
    with db._connect() as conn, localcontext(Context(prec=512)):
        full = paired_exposure(conn, key, first.enrollment, a.request.session, clock.at)
        assert full is not None
        expected = _portfolio_external(conn, "fixture-portfolio", key, full, "USD", clock.at)
        got = portfolio_exposure(
            conn, "fixture-portfolio", key, clock.at, full.as_of, "USD", need_members=True
        )
        assert expected == got and got[0] == Decimal("25.00000002") and len(got[2]) == 4


def test_atomic_batch_returns_per_account_and_never_replays_dispatch(tmp_path, monkeypatch):
    kits = (FIXTURE["prepare"]("batch-a"), FIXTURE["prepare"]("batch-b"))
    db, _, (first, second) = use(tmp_path / "batch.sqlite", *kits)
    a, b = incoming(db, first), incoming(db, second)
    impossible = b.model_copy(update={"checkpoint": "f" * 64})
    assert [item.status for item in db.reserve_policy_batch((a, a))] == ["denied", "denied"]
    assert db.proof(kits[0].scope, a.request.intent_id) is None

    from trishul.risk_authority import ledger

    real_commit = ledger._commit

    def uncertain_before_commit(_conn):
        raise sqlite3.OperationalError("synthetic commit result unavailable")

    monkeypatch.setattr(ledger, "_commit", uncertain_before_commit)
    assert [item.status for item in db.reserve_policy_batch((a, b))] == ["unknown", "unknown"]
    assert db.proof(kits[0].scope, a.request.intent_id) is None
    assert db.proof(kits[1].scope, b.request.intent_id) is None
    monkeypatch.setattr(ledger, "_commit", real_commit)

    committed, denied = db.reserve_policy_batch((a, impossible))
    assert (committed.status, denied.reason) == ("committed", "admission_predecessor_changed")
    replay, admitted = db.reserve_policy_batch((a, b))
    assert replay.status == "replayed" and replay.intent is None
    assert admitted.status == "committed"


def test_automatic_news_cutoff_invalidates_prepared_admission(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"](mode="automatic", extra=(FIXTURE["news_rule"](),))
    db, clock = FIXTURE["open_ledger"](tmp_path / "news.sqlite", (kit,))
    cutoff = clock.at + timedelta(milliseconds=1)
    calendar = FIXTURE["news_calendar"](kit.scope, clock.at, cutoff=cutoff)
    ready = FIXTURE["install"](db, clock, kit, news=(calendar,))
    candidate = incoming(db, ready)
    compile_before_boundary = db._prepare_admission
    original = compile_before_boundary(candidate)
    assert original is not None and original.proof.expires_at == cutoff

    def cross_boundary(attempt):
        result = compile_before_boundary(attempt)
        clock.at = cutoff
        return result

    monkeypatch.setattr(db, "_prepare_admission", cross_boundary)
    assert db.reserve_policy(candidate).reason == "strategy_behavior_prohibited"
    assert db.proof(kit.scope, candidate.request.intent_id) is None


def test_v4_scoped_upgrade_keeps_current_external_index_and_append_only_lineage(tmp_path):
    kit = FIXTURE["prepare"]()
    path = tmp_path / "upgrade-v4.sqlite"
    db, _, (ready,) = use(path, kit)
    candidate = incoming(db, ready)
    with closing(sqlite3.connect(path, autocommit=True)) as raw:
        triggers = raw.execute(
            """SELECT name FROM sqlite_schema WHERE type='trigger'
               AND (name LIKE 'version_%' OR name LIKE 'exposure_%')"""
        ).fetchall()
        for (name,) in triggers:
            raw.execute(f'DROP TRIGGER "{name}"')
        raw.execute("DROP TABLE internal_exposure")
        raw.execute("DROP TABLE admission_versions")
        raw.execute("PRAGMA user_version=4")
    assert db.reserve_policy(candidate).status == "unknown"
    assert db.enable_policy_integration().status == "committed"
    assert db.checkpoint(kit.scope) == ready.checkpoint
    assert db.reserve_policy(candidate).status == "committed"
    assert db.proof(kit.scope, candidate.request.intent_id) is not None
