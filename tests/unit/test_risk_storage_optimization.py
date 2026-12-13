"""Offline indexed exposure, compilation and recovery regressions."""

import runpy
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from decimal import Context, Decimal, localcontext
from pathlib import Path
from threading import Event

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
    pending = db.reserve_policy(b)
    assert (pending.status, pending.reason) == ("busy", "reconciliation_pending")
    assert db.hold(second.enrollment.scope) is None
    obligation = positions[0].model_copy(
        update={
            "obligation": opened.intent.intent_id,
            "kind": "reservation",
            "quantity": opened.intent.quantity,
            "risk": db.balances(opened.intent.session.account)[0].total,
        }
    )
    incoming(db, first, members=(positions[0], obligation), seq=2)
    refreshed = incoming(db, second, members=(positions[1],), seq=2)
    assert (
        db.retry_reconciled(b, pending, refreshed, deadline=clock.at + timedelta(seconds=2)).status
        == "committed"
    )
    assert db.hold(second.enrollment.scope) is None


def test_compiled_admission_is_revalidated_after_checkpoint_cas(tmp_path, monkeypatch):
    kit = FIXTURE["prepare"]()
    db, clock, (ready,) = use(tmp_path / "cas.sqlite", kit)
    candidate = incoming(db, ready)
    saved = db._prepare_admission
    calls = []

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
    assert db.reserve_policy(candidate).reason == "admission_predecessor_changed"
    assert len(calls) == 2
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
