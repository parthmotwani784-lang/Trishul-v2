"""Synthetic protective effects can retain a distinct executed price."""

import runpy
import subprocess
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from trishul.a24.lifecycle import history
from trishul.a24.protective_exit import Exit
from trishul.contracts.guardian import GuardianResolution
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.types import decode_contract
from trishul.risk_authority.guardian_adapter import (
    FakeProtectiveAdapter,
    FixtureCloseFill,
    FixtureTarget,
)
from trishul.shiva.protected_fixture import position_id
from trishul.simulator.orchestrator import SimulatorOrchestrator

LIFECYCLE = runpy.run_path(str(Path(__file__).parent / "unit/test_a24_lifecycle.py"))
GUARD = LIFECYCLE["GUARD"]
EXPERIMENT = runpy.run_path(str(Path(__file__).parent / "test_experimental_reservation.py"))


@pytest.mark.parametrize("lose_ack", [False, True])
@pytest.mark.parametrize("quantity", [Decimal(1), Decimal("0.4")])
def test_guardian_effect_durably_records_actual_synthetic_close_price(
    tmp_path, monkeypatch, lose_ack, quantity
):
    import trishul.a24.decision as decision

    db, clock, ready, policy, strategy, _, _, engine, candidate, intent_id, recover = LIFECYCLE[
        "setup"
    ](tmp_path)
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
    assert (
        engine.advance(
            "primary", intent_id, "filled", cumulative=Decimal(1), fill_price=Decimal(100)
        ).status
        == "committed"
    )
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
    assert (
        engine.queue_exit(
            intent_id,
            action,
            GUARD["review"](ready, action, "close-price-review"),
            GUARD["OWNER"],
            price=Decimal(99),
        ).status
        == "committed"
    )
    protective = db.protective_intent(action.session, action.request_id)
    adapter = FakeProtectiveAdapter(
        (FixtureTarget(action.session, action.target_id, "reduce", action.side, member.quantity),),
        execution_price=Decimal("98.5"),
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
        Decimal("98.5"),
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
    assert len(exits) == 1 and exits[0].price == Decimal(99)
    assert exits[0].price != fill.price
    replay = object.__new__(SimulatorOrchestrator)
    replay._runtime = SimpleNamespace(
        ledger=db, accounts={"primary": ready.request.session.account}
    )
    with pytest.raises(ValueError, match="requires reconciled settlement"):
        replay._refresh_positions()
    assert db.balances(ready.request.session.account)[0].committed == Decimal(10)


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
