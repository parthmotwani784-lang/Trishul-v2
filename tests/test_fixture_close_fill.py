"""Synthetic protective effects can retain a distinct executed price."""

import runpy
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from trishul.a24.lifecycle import history
from trishul.a24.protective_exit import Exit
from trishul.contracts.execution import ExecutionReport
from trishul.contracts.guardian import GuardianResolution
from trishul.contracts.policy_integration import HoldReset
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.types import decode_contract
from trishul.risk_authority.guardian_adapter import (
    FakeProtectiveAdapter,
    FixtureCloseFill,
    FixtureTarget,
)
from trishul.risk_authority.ledger import LedgerResult, _account_key
from trishul.shiva.protected_fixture import position_id
from trishul.simulator import experimental_settlement
from trishul.simulator.orchestrator import SimulatorOrchestrator

LIFECYCLE = runpy.run_path(str(Path(__file__).parent / "unit/test_a24_lifecycle.py"))
GUARD = LIFECYCLE["GUARD"]
EXPERIMENT = runpy.run_path(str(Path(__file__).parent / "test_experimental_reservation.py"))
SETTLEMENT = vars(experimental_settlement)


@pytest.mark.parametrize("lose_ack", [False, True])
@pytest.mark.parametrize("quantity", [Decimal(1), Decimal("0.4")])
@pytest.mark.parametrize("exit_price", [Decimal("1"), Decimal("98.5"), Decimal("101.5")])
def test_guardian_effect_durably_records_actual_synthetic_close_price(
    tmp_path, monkeypatch, lose_ack, quantity, exit_price
):
    import trishul.a24.decision as decision

    db, clock, ready, policy, strategy, _, _, engine, candidate, intent_id, recover = LIFECYCLE[
        "setup"
    ](tmp_path)
    with db._connect() as connection:
        portfolio = connection.execute("SELECT portfolio_id FROM accounts").fetchone()[0]
    assert (
        SETTLEMENT["settle"](
            db, ready.request.session.account, portfolio, intent_id, "f" * 64
        ).reason
        == "disposable_fixture_not_enabled"
    )
    outside = LIFECYCLE["GuardianLedger"](Path.home() / "non_fixture_risk.sqlite", clock, db.trust)
    assert (
        SETTLEMENT["enable_disposable_fixture"](outside, confirmation="disposable_fixture").status
        == "denied"
    )
    assert (
        SETTLEMENT["enable_disposable_fixture"](db, confirmation="disposable_fixture").status
        == "committed"
    )
    reviewed = EXPERIMENT["policy_for"](ready, clock.at)
    assert (
        EXPERIMENT["register_policy"](
            db,
            ready.enrollment.scope,
            reviewed,
            GUARD["review"](ready, reviewed, "close-fill-policy"),
            GUARD["OWNER"],
        ).status
        == "committed"
    )

    def isolated_reserve(ledger, admission, protection, *, acceptance=None):
        return EXPERIMENT["reserve_experimental"](
            ledger, admission, protection, record_digest(reviewed), acceptance=acceptance
        )

    monkeypatch.setattr(decision, "reserve_protected", isolated_reserve)
    assert engine.route((candidate,), at=clock.at)[0].status == "committed"
    if exit_price == Decimal("101.5") and quantity == Decimal("0.4") and not lose_ack:
        assert (
            engine.advance(
                "primary",
                intent_id,
                "partial_fill",
                cumulative=Decimal("0.4"),
                fill_price=Decimal(100),
            ).status
            == "committed"
        )
    assert (
        engine.advance(
            "primary", intent_id, "filled", cumulative=Decimal(1), fill_price=Decimal(100)
        ).status
        == "committed"
    )
    strategy_close = exit_price == Decimal("101.5") and quantity == 1 and not lose_ack
    if strategy_close:
        clock.at += timedelta(minutes=1)
        emissions = engine.runtime.ingest(
            LIFECYCLE["bar"](strategy, clock.at, 4, Decimal(98)), at=clock.at
        )
        close_signal = next(item.source for item in emissions if item.source.action == "close")
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    member = GUARD["position"](ready, qty="1").model_copy(
        update={"obligation": position_id(intent_id)}
    )
    liability = member.model_copy(
        update={
            "kind": "reservation",
            "obligation": intent_id,
            "quantity": Decimal(1),
            "risk": db.balances(ready.request.session.account)[0].total,
        }
    )
    pair = GUARD["FIXTURE"]["observations"](db, ready, members=(member, liability), seq=2)
    action = GUARD["protection"](
        ready,
        policy,
        pair,
        quantity="1",
        label="close-price",
        obligation=member.obligation,
        target_id=member.obligation,
    )
    approval = GUARD["review"](ready, action, "close-price-review")
    result = (
        engine.queue_strategy_close(
            "primary", close_signal, intent_id, action, approval, GUARD["OWNER"]
        )
        if strategy_close
        else engine.queue_exit(intent_id, action, approval, GUARD["OWNER"], price=Decimal(99))
    )
    assert result.status == "committed", result
    protective = db.protective_intent(action.session, action.request_id)
    adapter = FakeProtectiveAdapter(
        (FixtureTarget(action.session, action.target_id, "reduce", action.side, member.quantity),),
        execution_price=exit_price,
        commission=Decimal("0.5"),
        lose_ack=lose_ack,
        maximum_reduction=quantity,
    )
    assert db.step_protection(action.session, action.request_id, adapter).status == (
        "unknown" if lose_ack else "committed"
    )
    with db._connect() as connection:
        row = connection.execute(
            "SELECT digest,payload FROM fixture_guardian_close_fills"
        ).fetchone()
    fill = decode_contract(FixtureCloseFill, row[1])
    assert row[0] == record_digest(fill)
    assert fill == adapter.lookup_fill(record_digest(protective))
    assert (fill.price, fill.quantity, fill.commission) == (
        exit_price,
        quantity,
        Decimal("0.5"),
    )
    assert fill.remaining_quantity == Decimal(1) - quantity
    assert db.step_protection(action.session, action.request_id, adapter).status == (
        "unknown" if lose_ack else "replayed"
    )
    reopened = LIFECYCLE["GuardianLedger"](tmp_path / "risk.sqlite", clock, db.trust)
    with reopened._connect() as connection:
        stored = connection.execute("SELECT payload FROM fixture_guardian_close_fills").fetchone()
    assert decode_contract(FixtureCloseFill, stored[0]) == fill
    if quantity == 1 and not lose_ack:
        reader = (
            "import hashlib, sqlite3, sys; "
            "c=sqlite3.connect(sys.argv[1]); "
            "d,p=c.execute('SELECT digest,payload FROM fixture_guardian_close_fills').fetchone(); "
            "assert hashlib.sha256(p).hexdigest()==d; print(d)"
        )
        digest = subprocess.check_output(
            [sys.executable, "-I", "-c", reader, str(tmp_path / "risk.sqlite")], text=True
        ).strip()
        assert digest == record_digest(fill)
    clock.at += timedelta(seconds=1)
    ready.request = ready.request.model_copy(
        update={"snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})}
    )
    residual = () if quantity == 1 else (member.model_copy(update={"quantity": 1 - quantity}),)
    fresh = GUARD["FIXTURE"]["observations"](db, ready, members=(*residual, liability), seq=3)
    resolution = GuardianResolution(
        schema_version=1,
        intent=record_digest(protective),
        receipt=adapter.lookup(record_digest(protective)),
        registry=record_digest(fresh[0]),
        reconciliation=record_digest(fresh[1]),
    )
    outcome = engine.reconcile_exit(
        resolution, GUARD["review"](ready, resolution, "close-fill-resolution"), GUARD["OWNER"]
    )
    assert outcome.status == "committed", outcome
    assert engine.runtime.position("primary", strategy) == Decimal(1) - quantity
    assert recover(strategy).runtime.position("primary", strategy) == Decimal(1) - quantity
    exits = [
        item
        for item in history(db, {"primary": ready.request.session.account})
        if isinstance(item, Exit)
    ]
    assert len(exits) == 1 and exits[0].price == (None if strategy_close else Decimal(99))
    assert exits[0].price != fill.price
    replay = object.__new__(SimulatorOrchestrator)
    replay._runtime = SimpleNamespace(
        ledger=db, accounts={"primary": ready.request.session.account}
    )
    with pytest.raises(ValueError, match="requires reconciled settlement"):
        replay._refresh_positions()
    assert db.balances(ready.request.session.account)[0].committed == Decimal(10)
    with db._connect() as connection:
        portfolio = connection.execute("SELECT portfolio_id FROM accounts").fetchone()[0]
    other_hold = quantity != 1 and exit_price == Decimal("101.5") and lose_ack
    if other_hold:

        def set_other_hold(connection):
            db._hold(
                connection,
                _account_key(ready.request.session.account),
                "other_policy_hold",
                clock.at,
                None,
            )
            return LedgerResult("committed", "test_hold_installed")

        assert db._write(set_other_hold).status == "committed"
    result = SETTLEMENT["settle"](
        db, ready.request.session.account, "wrong-portfolio", intent_id, record_digest(protective)
    )
    assert result.status == "denied"
    other_account = ready.request.session.account.model_copy(update={"account_id": "other-fixture"})
    assert (
        SETTLEMENT["settle"](
            db, other_account, portfolio, intent_id, record_digest(protective)
        ).status
        == "denied"
    )
    assert (
        SETTLEMENT["settle"](
            db, ready.request.session.account, portfolio, intent_id, "f" * 64
        ).status
        == "denied"
    )
    with monkeypatch.context() as failure:

        def interrupt(*_args):
            raise ValueError("injected before settlement commit")

        failure.setattr(db, "_adjust_totals", interrupt)
        result = SETTLEMENT["settle"](
            db, ready.request.session.account, portfolio, intent_id, record_digest(protective)
        )
        assert result.status == "unknown"
    assert db.balances(ready.request.session.account)[0].committed == Decimal(10)
    if quantity == 1 and not lose_ack:
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(
                pool.map(
                    lambda ledger: SETTLEMENT["settle"](
                        ledger,
                        ready.request.session.account,
                        portfolio,
                        intent_id,
                        record_digest(protective),
                    ),
                    (db, reopened),
                )
            )
        assert sorted(item.status for item in outcomes) in (
            ["committed", "replayed"],
            ["busy", "committed"],
        )
    else:
        result = SETTLEMENT["settle"](
            db, ready.request.session.account, portfolio, intent_id, record_digest(protective)
        )
        assert result.status == "committed", result
    expected = Decimal(10) * (Decimal(1) - quantity)
    account_balance, portfolio_balance = db.balances(ready.request.session.account)
    assert account_balance.committed == portfolio_balance.committed == expected
    with db._connect() as connection:
        entry_rows = connection.execute(
            "SELECT payload FROM shiva_bracket_events ORDER BY sequence"
        ).fetchall()
    original_fill = next(
        report
        for report in (decode_contract(ExecutionReport, row[0]) for row in entry_rows)
        if report.status == "filled"
    )
    assert db.apply_report(original_fill).status == "replayed"
    assert db.balances(ready.request.session.account)[0].committed == expected
    assert (
        SETTLEMENT["settle"](
            reopened, ready.request.session.account, portfolio, intent_id, record_digest(protective)
        ).status
        == "replayed"
    )
    with db._connect() as connection:
        stored = connection.execute("SELECT payload FROM fixture_settlement_events").fetchone()
    event = decode_contract(SETTLEMENT["FixtureSettlement"], stored[0])
    if exit_price == Decimal("101.5") and quantity == Decimal("0.4") and not lose_ack:
        assert event.entry_fill != record_digest(original_fill)
    else:
        assert event.entry_fill == record_digest(original_fill)
    assert event.realized_pnl == (exit_price - 100) * 10 * quantity - Decimal("0.5")
    assert event.remaining_quantity == 1 - quantity
    published = SETTLEMENT["publish_equity"](
        db, ready.request.session.account, record_digest(event)
    )
    assert published.status == "denied"
    if quantity == 1 and exit_price == Decimal("98.5") and lose_ack:
        sequence = [3]

        def refresh_exposure():
            sequence[0] += 1
            ready.checkpoint = db.checkpoint(ready.enrollment.scope)
            GUARD["FIXTURE"]["observations"](db, ready, members=(), seq=sequence[0])

        runtime = SETTLEMENT["FixtureSettlementRuntime"](
            reopened,
            ready.enrollment.scope,
            GUARD["OWNER"],
            refresh_exposure,
            lambda action: GUARD["review"](ready, action, "runtime-reset"),
        )
        result = runtime.advance(record_digest(event))
        assert result.status == "committed", result
        assert runtime.advance(record_digest(event)).status == "replayed"
        assert db.hold(ready.enrollment.scope)[1] == "cleared"
        checkpoint = db.checkpoint(ready.enrollment.scope)
        assert checkpoint.legacy_overall.loss == Decimal("15.5")
        return
    if quantity == 1:
        GUARD["FIXTURE"]["observations"](db, ready, members=(), seq=4)
        clock.at += timedelta(seconds=1)
        if not lose_ack and exit_price == Decimal("98.5"):
            with monkeypatch.context() as interrupted:

                def crash(*_args, **_kwargs):
                    raise OSError("interrupted before equity publication")

                interrupted.setattr(db, "_append_equity", crash)
                with pytest.raises(OSError, match="before equity publication"):
                    SETTLEMENT["publish_equity"](
                        db, ready.request.session.account, record_digest(event)
                    )
            assert (
                db.hold(ready.enrollment.scope)[1] == "fixture_settlement_reconciliation_required"
            )
            original_append = db._append_equity
            saved_time = clock.at
            with monkeypatch.context() as expired:

                def expired_snapshot(mark, *, expected_versions=None, expected_before=None):
                    clock.at = expected_before
                    return original_append(
                        mark, expected_versions=expected_versions, expected_before=expected_before
                    )

                expired.setattr(db, "_append_equity", expired_snapshot)
                stale = SETTLEMENT["publish_equity"](
                    db, ready.request.session.account, record_digest(event)
                )
                assert stale.reason == "equity_snapshot_changed"
            clock.at = saved_time
            with monkeypatch.context() as concurrent:

                def changed_state(mark, *, expected_versions=None, expected_before=None):
                    with db._connect() as connection:
                        connection.execute("UPDATE accounts SET reserved=reserved")
                    return original_append(
                        mark, expected_versions=expected_versions, expected_before=expected_before
                    )

                concurrent.setattr(db, "_append_equity", changed_state)
                changed = SETTLEMENT["publish_equity"](
                    db, ready.request.session.account, record_digest(event)
                )
                assert changed.reason == "equity_snapshot_changed"
            assert (
                db.hold(ready.enrollment.scope)[1] == "fixture_settlement_reconciliation_required"
            )
        published = SETTLEMENT["publish_equity"](
            db, ready.request.session.account, record_digest(event)
        )
        assert published.reason == "checkpoint_updated", published
        checkpoint = db.checkpoint(ready.enrollment.scope)
        assert checkpoint.latest.observation.gross_balance - checkpoint.latest.observation.fees == (
            Decimal(10000) + event.realized_pnl
        )
        assert checkpoint.latest.observation.floating_pnl == 0
        assert (
            SETTLEMENT["publish_equity"](
                reopened, ready.request.session.account, record_digest(event)
            ).status
            == "replayed"
        )
        assert checkpoint.legacy_overall.loss == max(Decimal(0), -event.realized_pnl)
        assert checkpoint.legacy_daily is None  # This synthetic rule has no daily limit.
        if exit_price == Decimal("98.5") and not lose_ack:
            child = """
import sys
from datetime import datetime
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.policy_integration import IntegrationTrust
from trishul.risk_authority.guardian import GuardianLedger
clock = type('Clock', (), {'now_utc': lambda self: datetime.fromisoformat(sys.argv[4])})()
ledger = GuardianLedger(__import__('pathlib').Path(sys.argv[2]), clock, IntegrationTrust.model_validate_json(sys.argv[3]))
account = AccountIdentity.model_validate_json(sys.argv[5])
from trishul.simulator.experimental_settlement import publish_equity, recover_accounting
assert publish_equity(ledger, account, sys.argv[6]).status == 'replayed'
flow = recover_accounting(ledger, account, 'primary').get_account_flow('primary')
assert str(flow.trading_pnl_realized) == '-15.5'
print('reconciled')
"""
            result = subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    child,
                    "unused",
                    str(tmp_path / "risk.sqlite"),
                    db.trust.model_dump_json(),
                    clock.at.isoformat(),
                    ready.request.session.account.model_dump_json(),
                    record_digest(event),
                ],
                text=True,
            )
            assert result.strip() == "reconciled"
    if quantity == 1 and not lose_ack:
        verify = (
            "import hashlib,sqlite3,sys; "
            "c=sqlite3.connect(sys.argv[1]); "
            "d,p=c.execute('SELECT digest,payload FROM fixture_settlement_events').fetchone(); "
            "assert hashlib.sha256(p).hexdigest()==d; print(d)"
        )
        actual = subprocess.check_output(
            [sys.executable, "-I", "-c", verify, str(tmp_path / "risk.sqlite")], text=True
        ).strip()
        assert actual == record_digest(event)
    accounting = SETTLEMENT["recover_accounting"](db, ready.request.session.account, "primary")
    assert accounting.get_account_flow("primary").trading_pnl_realized == event.realized_pnl
    reopened_accounting = SETTLEMENT["recover_accounting"](
        reopened, ready.request.session.account, "primary"
    )
    assert (
        reopened_accounting.get_account_flow("primary").events
        == accounting.get_account_flow("primary").events
    )
    hold_reason = db.hold(ready.enrollment.scope)[1]
    expected_hold = (
        "other_policy_hold"
        if other_hold
        else (
            "drawdown_latched"
            if quantity == 1 and exit_price == 1
            else "fixture_settlement_reconciliation_required"
        )
    )
    assert hold_reason == expected_hold
    with db._connect() as connection, pytest.raises(sqlite3.IntegrityError):
        key = record_digest(ready.request.session.account)
        connection.execute(
            "INSERT INTO integration_holds(account,token,reason,at,evidence) VALUES(?,?,?,?,?)",
            (key, "forged-reset", "cleared", clock.at.isoformat(), None),
        )
    if quantity == 1:
        if exit_price == 1:
            checkpoint = db.checkpoint(ready.enrollment.scope)
            assert checkpoint.latched
            assert (
                SETTLEMENT["prepare_clearance"](
                    db, ready.request.session.account, record_digest(event)
                ).status
                == "denied"
            )
            clock.at = clock.at.replace(second=0, microsecond=0) + timedelta(minutes=1)
            mark = GUARD["FIXTURE"]["equity"](
                ready.enrollment.scope,
                ready.request.session,
                checkpoint.latest.observation.sequence + 1,
                clock.at,
                gross=str(Decimal(10000) + event.realized_pnl + event.commission),
                fees=str(event.commission),
                prior=checkpoint.latest,
            )
            assert db.append_equity(mark).reason == "checkpoint_updated"
            ready.checkpoint = db.checkpoint(ready.enrollment.scope)
            price = Decimal("100.1")
            sizing = ready.request.sizing.model_copy(
                update={
                    "entry": price,
                    "stop": price - 1,
                    "observed_at": clock.at,
                }
            )
            balance = Decimal(10000) + event.realized_pnl
            ready.request = ready.request.model_copy(
                update={
                    "sizing": sizing,
                    "snapshot": ready.request.snapshot.model_copy(
                        update={
                            "observed_at": clock.at,
                            "balance": balance,
                            "equity": balance,
                            "available_margin": Decimal(1000) + event.realized_pnl,
                        }
                    ),
                    "requested_at": clock.at,
                }
            )
            pair = GUARD["FIXTURE"]["observations"](db, ready, members=(), seq=5)
            with db._connect() as connection:
                guardian_row = connection.execute(
                    "SELECT digest FROM guardian_observations ORDER BY sequence DESC LIMIT 1"
                ).fetchone()
            observed = GUARD["observation"](ready, pair, sequence=2, predecessor=guardian_row[0])
            assert db.observe_guardian(observed).reason == "provider_drawdown_breach"
            emissions = engine.runtime.ingest(
                LIFECYCLE["bar"](strategy, clock.at, 4, price), at=clock.at
            )
            signal = emissions[0].signal
            admission = GUARD["FIXTURE"]["admission"](ready, pair)
            admission = admission.model_copy(
                update={
                    "request": admission.request.model_copy(update={"signal": signal}),
                }
            )
            next_candidate = decision.Candidate("primary", strategy, signal, admission)
            refused = engine.route((next_candidate,), at=clock.at)[0]
            assert refused.status == "denied", refused
            assert refused.reason == "guardian_breach", refused
            assert db.balances(ready.request.session.account)[0].total == 0
            return
        # A matching checkpoint alone cannot authorize release: feeds still
        # represent the pre-settlement reservation and must be republished.
        assert (
            SETTLEMENT["prepare_clearance"](
                db, ready.request.session.account, record_digest(event)
            ).status
            == "denied"
        )
        ready.checkpoint = db.checkpoint(ready.enrollment.scope)
        GUARD["FIXTURE"]["observations"](db, ready, members=(), seq=5)
        clearance = SETTLEMENT["prepare_clearance"](
            db, ready.request.session.account, record_digest(event)
        )
        assert clearance.status == "committed", clearance
        assert (
            SETTLEMENT["prepare_clearance"](
                reopened, ready.request.session.account, record_digest(event)
            ).status
            == "replayed"
        )
        hold = db.hold(ready.enrollment.scope)
        reset = HoldReset(
            schema_version=1,
            enrollment_digest=record_digest(ready.enrollment),
            checkpoint_digest=record_digest(ready.checkpoint),
            previous_hold_digest=hold[0],
            reason="fixture-settlement-reconciled",
        )
        if exit_price == Decimal("101.5"):
            if lose_ack:
                assert GUARD["control"](db, ready, "kill", "independent-kill").status == "committed"
            else:
                with db._connect() as connection:
                    connection.execute("UPDATE accounts SET reserved=reserved")
            blocked = db.review_reset(
                ready.enrollment.scope,
                reset,
                GUARD["review"](ready, reset, "stale-reset"),
                GUARD["OWNER"],
            )
            assert blocked.status != "committed"
            assert (
                db.hold(ready.enrollment.scope)[1] == "fixture_settlement_reconciliation_required"
            )
            if lose_ack:
                assert db.guardian_state(ready.request.session).mode == "kill"
            return
        result = db.review_reset(
            ready.enrollment.scope,
            reset,
            GUARD["review"](ready, reset, "fixture-reset"),
            GUARD["OWNER"],
        )
        assert result.status == "committed", result
        assert db.hold(ready.enrollment.scope)[1] == "cleared"
        if exit_price == Decimal("98.5") and not lose_ack:
            # Produce the next signal through the existing frozen strategy runtime.
            clock.at = clock.at.replace(second=0, microsecond=0) + timedelta(minutes=1)
            checkpoint = db.checkpoint(ready.enrollment.scope)
            mark = GUARD["FIXTURE"]["equity"](
                ready.enrollment.scope,
                ready.request.session,
                checkpoint.latest.observation.sequence + 1,
                clock.at,
                gross=str(Decimal(10000) + event.realized_pnl + event.commission),
                fees=str(event.commission),
                prior=checkpoint.latest,
            )
            assert db.append_equity(mark).reason == "checkpoint_updated"
            ready.checkpoint = db.checkpoint(ready.enrollment.scope)
            price = Decimal("100.1")
            sizing = ready.request.sizing.model_copy(
                update={
                    "entry": price,
                    "stop": price - 1,
                    "observed_at": clock.at,
                }
            )
            balance = Decimal(10000) + event.realized_pnl
            snapshot = ready.request.snapshot.model_copy(
                update={
                    "observed_at": clock.at,
                    "balance": balance,
                    "equity": balance,
                    "available_margin": Decimal(1000) + event.realized_pnl,
                }
            )
            ready.request = ready.request.model_copy(
                update={
                    "sizing": sizing,
                    "snapshot": snapshot,
                    "requested_at": clock.at,
                }
            )
            profile = ready.profiles[0].model_copy(update={"config_digest": record_digest(sizing)})
            assert (
                db.register_strategy(
                    profile,
                    GUARD["review"](ready, profile, "post-settlement-profile"),
                    GUARD["OWNER"],
                ).status
                == "committed"
            )
            ready.profiles = (profile,)
            frame = ready.frame.model_copy(
                update={
                    "facts": ready.frame.facts.model_copy(
                        update={"observed_at": clock.at, "known_at": clock.at}
                    ),
                }
            )
            assert (
                db.register_frame(
                    frame, GUARD["review"](ready, frame, "post-settlement-frame"), GUARD["OWNER"]
                ).status
                == "committed"
            )
            ready.frame = frame
            pair = GUARD["FIXTURE"]["observations"](db, ready, members=(), seq=6)
            with db._connect() as connection:
                guardian_row = connection.execute(
                    "SELECT digest FROM guardian_observations ORDER BY sequence DESC LIMIT 1"
                ).fetchone()
            observed = GUARD["observation"](ready, pair, sequence=2, predecessor=guardian_row[0])
            assert db.observe_guardian(observed).reason == "guardian_reviewed_reset_required"
            assert (
                GUARD["control"](db, ready, "reset", "post-settlement-guardian").status
                == "committed"
            )
            emissions = engine.runtime.ingest(
                LIFECYCLE["bar"](strategy, clock.at, 4, price), at=clock.at
            )
            signal = emissions[0].signal
            admission = GUARD["FIXTURE"]["admission"](ready, pair)
            admission = admission.model_copy(
                update={
                    "request": admission.request.model_copy(update={"signal": signal}),
                }
            )
            next_candidate = decision.Candidate("primary", strategy, signal, admission)
            decision_outcome = engine.route((next_candidate,), at=clock.at)[0]
            assert decision_outcome.status == "committed", decision_outcome
            assert db.balances(ready.request.session.account)[0].reserved > 0
            second_intent = LIFECYCLE["allocation_intent_id"](signal, ready.request.session.account)
            assert (
                engine.advance(
                    "primary", second_intent, "filled", cumulative=Decimal(1), fill_price=price
                ).status
                == "committed"
            )
            clock.at += timedelta(seconds=1)
            ready.request = ready.request.model_copy(
                update={
                    "snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})
                }
            )
            member2 = GUARD["position"](ready, qty="1").model_copy(
                update={"obligation": position_id(second_intent)}
            )
            liability2 = member2.model_copy(
                update={
                    "kind": "reservation",
                    "obligation": second_intent,
                    "quantity": Decimal(1),
                    "risk": db.balances(ready.request.session.account)[0].total,
                }
            )
            pair2 = GUARD["FIXTURE"]["observations"](
                db, ready, members=(member2, liability2), seq=7
            )
            action2 = GUARD["protection"](
                ready,
                policy,
                pair2,
                quantity="1",
                label="second-exit",
                obligation=member2.obligation,
                target_id=member2.obligation,
            )
            assert (
                engine.queue_exit(
                    second_intent,
                    action2,
                    GUARD["review"](ready, action2, "second-exit-review"),
                    GUARD["OWNER"],
                    price=Decimal("99.1"),
                ).status
                == "committed"
            )
            protective2 = db.protective_intent(action2.session, action2.request_id)
            adapter2 = FakeProtectiveAdapter(
                (
                    FixtureTarget(
                        action2.session, action2.target_id, "reduce", action2.side, member2.quantity
                    ),
                ),
                execution_price=Decimal(99),
                commission=Decimal("0.5"),
            )
            assert (
                db.step_protection(action2.session, action2.request_id, adapter2).status
                == "committed"
            )
            receipt2 = LIFECYCLE["protective_receipt"](db, action2)
            clock.at += timedelta(seconds=1)
            ready.request = ready.request.model_copy(
                update={
                    "snapshot": ready.request.snapshot.model_copy(update={"observed_at": clock.at})
                }
            )
            fresh2 = GUARD["FIXTURE"]["observations"](db, ready, members=(liability2,), seq=8)
            resolution2 = GuardianResolution(
                schema_version=1,
                intent=record_digest(protective2),
                receipt=receipt2,
                registry=record_digest(fresh2[0]),
                reconciliation=record_digest(fresh2[1]),
            )
            assert (
                engine.reconcile_exit(
                    resolution2,
                    GUARD["review"](ready, resolution2, "second-reconcile"),
                    GUARD["OWNER"],
                ).status
                == "committed"
            )
            assert (
                SETTLEMENT["settle"](
                    db,
                    ready.request.session.account,
                    portfolio,
                    second_intent,
                    record_digest(protective2),
                ).status
                == "committed"
            )
            with db._connect() as connection:
                rows = connection.execute(
                    "SELECT digest,payload FROM fixture_settlement_events ORDER BY rowid"
                ).fetchall()
            assert len(rows) == 2
            second_event = decode_contract(SETTLEMENT["FixtureSettlement"], rows[1][1])
            assert second_event.realized_pnl == Decimal("-11.5")
            clock.at += timedelta(seconds=1)
            sequence = [8]

            def refresh_second():
                sequence[0] += 1
                ready.checkpoint = db.checkpoint(ready.enrollment.scope)
                GUARD["FIXTURE"]["observations"](db, ready, members=(), seq=sequence[0])

            publication = SETTLEMENT["FixtureSettlementRuntime"](
                db,
                ready.enrollment.scope,
                GUARD["OWNER"],
                refresh_second,
                lambda action: GUARD["review"](ready, action, "second-risk-reset"),
            )
            result = publication.advance(rows[1][0])
            assert result.status == "committed", result
            ready.checkpoint = db.checkpoint(ready.enrollment.scope)
            flow = SETTLEMENT["recover_accounting"](db, ready.request.session.account, "primary")
            assert flow.get_account_flow("primary").trading_pnl_realized == Decimal("-27")
            assert ready.checkpoint.legacy_overall.loss == Decimal("27")
            assert (
                SETTLEMENT["publish_equity"](
                    reopened, ready.request.session.account, record_digest(event)
                ).status
                == "replayed"
            )
            with db._connect() as connection:
                assert (
                    connection.execute(
                        "SELECT count(*) FROM fixture_settlement_publications"
                    ).fetchone()[0]
                    == 2
                )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"execution_price": Decimal(0)},
        {"execution_price": Decimal("NaN")},
        {"commission": Decimal(-1)},
        {"currency": "INVALID"},
    ],
)
def test_invalid_close_execution_parameters_fail_before_effect(kwargs):
    with pytest.raises(ValueError):
        FakeProtectiveAdapter((), **kwargs)


def test_existing_traded_ledger_cannot_be_opted_in(tmp_path):
    db, clock, _, _, _, _, _, engine, candidate, _, _ = LIFECYCLE["setup"](tmp_path)
    assert engine.route((candidate,), at=clock.at)[0].status == "committed"
    assert (
        SETTLEMENT["enable_disposable_fixture"](db, confirmation="disposable_fixture").reason
        == "disposable_fixture_must_be_untraded"
    )
