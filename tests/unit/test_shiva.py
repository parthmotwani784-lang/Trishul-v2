"""Synthetic SHIVA lifecycle and crash-boundary tests against the real offline ledger."""

import runpy
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from trishul.risk_authority.ledger import _account_key
from trishul.shiva.execution import Shiva
from trishul.shiva.simulator import SimulatedBroker

GUARDIAN = runpy.run_path(str(Path(__file__).with_name("test_guardian.py")))
FIXTURE = GUARDIAN["FIXTURE"]


def setup(tmp_path, count=1, *, shared=False):
    kits = [FIXTURE["prepare"](f"shiva-{i}") for i in range(count)]
    db, clock, ready = GUARDIAN["use"](
        tmp_path / "shiva.sqlite", *kits, portfolios=("shared",) * count if shared else None
    )
    pairs = [GUARDIAN["healthy"](db, item)[1] for item in ready]
    admissions = [FIXTURE["admission"](item, pair) for item, pair in zip(ready, pairs, strict=True)]
    return db, clock, ready, admissions


def intent_for(db, request):
    with db._connect() as connection:
        return db._related_intent(
            connection, _account_key(request.session.account), request.intent_id
        )


def test_multiple_accounts_execute_only_committed_intents_and_replay_is_nonexecuting(tmp_path):
    db, _, _, admissions = setup(tmp_path, 2)
    for admission in admissions:
        assert db.reserve_policy(admission).status == "committed"
    broker = SimulatedBroker()
    engine = Shiva(db, broker)
    keys = tuple((a.request.session.account, a.request.intent_id) for a in admissions)
    results = engine.submit_many(keys)
    assert [result.status for result in results] == ["committed", "committed"]
    assert all(result.claim_ns > 0 and result.adapter_ns > 0 for result in results)
    assert broker.calls == 2
    assert engine.submit(*keys[0]).reason == "reconcile_original_claim"
    assert engine.reconcile(*keys[0]).status == "committed"
    assert broker.calls == 2


def test_lost_ack_holds_shared_portfolio_and_reconciles_without_resubmit(tmp_path):
    db, _, _, admissions = setup(tmp_path, 2, shared=True)
    first, peer = admissions
    assert db.reserve_policy(first).status == "committed"
    broker = SimulatedBroker(lose_ack=True)
    engine = Shiva(db, broker)
    key = (first.request.session.account, first.request.intent_id)
    assert engine.submit(*key).status == "unknown"
    assert db.reserve_policy(peer).reason == "unresolved_portfolio_exposure"
    assert engine.submit(*key).reason == "reconcile_original_claim"
    assert broker.calls == 1
    recovered = Shiva(type(db)(tmp_path / "shiva.sqlite", db._clock, db.trust), broker)
    assert recovered.reconcile(*key).status == "committed"
    assert broker.calls == 1


def test_restarted_broker_without_receipt_cannot_resubmit(tmp_path):
    db, _, _, (admission,) = setup(tmp_path)
    assert db.reserve_policy(admission).status == "committed"
    key = (admission.request.session.account, admission.request.intent_id)
    first = Shiva(db, SimulatedBroker(lose_ack=True))
    assert first.submit(*key).status == "unknown"
    replacement = SimulatedBroker()
    restarted = Shiva(db, replacement)
    assert restarted.reconcile(*key).reason == "fixture_evidence_unavailable"
    assert restarted.submit(*key).reason == "reconcile_original_claim"
    assert replacement.calls == 0


def test_crash_after_claim_holds_capacity_without_reexecution(tmp_path, monkeypatch):
    db, _, _, admissions = setup(tmp_path, 2, shared=True)
    first, peer = admissions
    assert db.reserve_policy(first).status == "committed"
    adapter = SimulatedBroker()

    def crash(*args):
        raise OSError("synthetic interruption")

    monkeypatch.setattr(adapter, "submit", crash)
    engine = Shiva(db, adapter)
    key = (first.request.session.account, first.request.intent_id)
    assert engine.submit(*key).status == "unknown"
    assert db.reserve_policy(peer).reason == "unresolved_portfolio_exposure"
    assert Shiva(db, SimulatedBroker()).reconcile(*key).reason == "fixture_evidence_unavailable"
    assert engine.submit(*key).reason == "reconcile_original_claim"


def test_kill_after_reservation_prevents_execution(tmp_path):
    db, _, (ready,), (admission,) = setup(tmp_path)
    assert db.reserve_policy(admission).status == "committed"
    assert GUARDIAN["control"](db, ready, "kill", "shiva-kill").status == "committed"
    broker = SimulatedBroker()
    result = Shiva(db, broker).submit(
        admission.request.session.account, admission.request.intent_id
    )
    assert result.status == "denied"
    assert broker.calls == 0


def test_kill_after_claim_refuses_effect_and_preserves_uncertainty(tmp_path, monkeypatch):
    db, _, (ready,), (admission,) = setup(tmp_path)
    assert db.reserve_policy(admission).status == "committed"
    original_write = db._write

    def kill_after_claim(operation):
        result = original_write(operation)
        if result.reason == "simulated_claimed":
            assert GUARDIAN["control"](db, ready, "kill", "post-claim-kill").status == "committed"
        return result

    monkeypatch.setattr(db, "_write", kill_after_claim)
    broker = SimulatedBroker()
    engine = Shiva(db, broker)
    key = (admission.request.session.account, admission.request.intent_id)
    assert engine.submit(*key).reason == "claim_guardian_changed"
    assert broker.calls == 0
    assert engine.submit(*key).reason == "reconcile_original_claim"


def test_simulated_order_fill_and_replay_use_ledger_accounting(tmp_path):
    db, clock, _, (admission,) = setup(tmp_path)
    assert db.reserve_policy(admission).status == "committed"
    request = admission.request
    broker = SimulatedBroker()
    engine = Shiva(db, broker)
    assert engine.submit(request.session.account, request.intent_id).status == "committed"
    intent = intent_for(db, request)
    clock.at += timedelta(seconds=1)
    filled = broker.transition(
        intent, "filled", clock.at, cumulative=intent.quantity, fill_price=Decimal("100")
    )
    assert engine.record(filled).status == "committed"
    assert engine.record(filled).status == "committed"
    exposure = db.balances(request.session.account)
    assert exposure is not None and exposure[0].committed > 0 and exposure[0].reserved == 0
    assert broker.calls == 1


def test_simulated_partial_cancel_and_forged_receipt(tmp_path):
    db, clock, _, (admission,) = setup(tmp_path)
    assert db.reserve_policy(admission).status == "committed"
    request = admission.request
    broker = SimulatedBroker()
    engine = Shiva(db, broker)
    assert engine.submit(request.session.account, request.intent_id).status == "committed"
    intent = intent_for(db, request)
    clock.at += timedelta(seconds=1)
    partial = broker.transition(
        intent, "partial_fill", clock.at, cumulative=intent.quantity / 2, fill_price=Decimal("100")
    )
    forged = partial.model_copy(update={"broker_event_id": "forged-event"})
    assert engine.record(forged).reason == "simulated_evidence_mismatch"
    assert engine.record(partial).status == "committed"
    clock.at += timedelta(seconds=1)
    canceled = broker.transition(intent, "canceled", clock.at, cumulative=intent.quantity / 2)
    assert engine.record(canceled).status == "committed"
    balances = db.balances(request.session.account)
    assert balances is not None and balances[0].reserved == 0 and balances[0].committed > 0
    with pytest.raises(ValueError, match="Invalid simulated order transition"):
        broker.transition(
            intent, "filled", clock.at, cumulative=intent.quantity, fill_price=Decimal("100")
        )


def test_expired_authorization_cannot_reach_simulator(tmp_path):
    db, clock, _, (admission,) = setup(tmp_path)
    assert db.reserve_policy(admission).status == "committed"
    intent = intent_for(db, admission.request)
    clock.at = intent.expires_at
    broker = SimulatedBroker()
    assert Shiva(db, broker).submit(intent.session.account, intent.intent_id).status == "denied"
    assert broker.calls == 0


def test_rejects_nonfixture_adapter(tmp_path):
    db, _, _, _ = setup(tmp_path)
    with pytest.raises(ValueError, match="built-in simulated"):
        Shiva(db, object())
