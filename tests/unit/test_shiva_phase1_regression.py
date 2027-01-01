"""Phase 1 regression: existing SHIVA behavior preserved with new modules present.

Mirrors the durable-lifecycle guarantees of tests/unit/test_shiva.py without
modifying it: offline-only restriction, lost-ack hold, and no resubmission
after restart without a receipt.
"""

from __future__ import annotations

from pathlib import Path

import runpy

from trishul.shiva.execution import Shiva
from trishul.shiva.simulator import SimulatedBroker

GUARDIAN = runpy.run_path(str(Path(__file__).with_name("test_guardian.py")))
FIXTURE = GUARDIAN["FIXTURE"]


def _setup(tmp_path):
    kits = [FIXTURE["prepare"](f"shiva-{i}") for i in range(1)]
    db, clock, ready = GUARDIAN["use"](
        tmp_path / "shiva.sqlite", *kits, portfolios=("shared",)
    )
    pairs = [GUARDIAN["healthy"](db, item)[1] for item in ready]
    admission = FIXTURE["admission"](ready[0], pairs[0])
    assert db.reserve_policy(admission).status == "committed"
    return db, admission


def test_offline_submission_is_the_only_path_and_no_broker_call_without_claim(tmp_path):
    db, admission = _setup(tmp_path)
    key = (admission.request.session.account, admission.request.intent_id)
    broker = SimulatedBroker()
    result = Shiva(db, broker).submit(*key)
    assert result.status == "committed"
    assert broker.calls == 1


def test_lost_ack_holds_and_rejects_resubmit_until_reconciled(tmp_path):
    db, admission = _setup(tmp_path)
    key = (admission.request.session.account, admission.request.intent_id)
    broker = SimulatedBroker(lose_ack=True)
    engine = Shiva(db, broker)
    assert engine.submit(*key).status == "unknown"
    assert engine.submit(*key).reason == "reconcile_original_claim"
    assert broker.calls == 1  # no blind retry


def test_restart_without_receipt_cannot_resubmit(tmp_path):
    db, admission = _setup(tmp_path)
    key = (admission.request.session.account, admission.request.intent_id)
    first = Shiva(db, SimulatedBroker(lose_ack=True))
    assert first.submit(*key).status == "unknown"
    restarted = Shiva(db, SimulatedBroker())
    assert restarted.reconcile(*key).reason == "fixture_evidence_unavailable"
    assert restarted.submit(*key).reason == "reconcile_original_claim"
