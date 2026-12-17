"""Real Guardian-ledger transactions with synthetic protection evidence."""

import runpy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import pytest

from trishul.a24.feedback_journal import load_feedback, record_feedback
from trishul.a24.protected_reservation import reserve_protected
from trishul.contracts.execution import ExecutionReport
from trishul.contracts.strategy_feedback import StrategyFeedback
from trishul.contracts.strategy_protection import StrategyProtection
from trishul.contracts.types import canonical_bytes
from trishul.risk_authority.ledger import _account_key
from trishul.shiva.execution import Shiva
from trishul.shiva.simulator import SimulatedBroker

GUARDIAN = runpy.run_path(str(Path(__file__).with_name("test_guardian.py")))


def setup(tmp_path):
    fixture = GUARDIAN["FIXTURE"]
    db, clock, (ready,) = GUARDIAN["use"](tmp_path / "risk.sqlite", fixture["prepare"]())
    pair = GUARDIAN["healthy"](db, ready)[1]
    admission = fixture["admission"](ready, pair)
    signal = admission.request.signal
    protection = StrategyProtection(
        schema_version=1,
        kind="strategy_protection",
        account=admission.request.session.account,
        signal=signal,
        source_sequence=1,
        source_at=signal.observed_at,
        feature_digest="a" * 64,
        reference_price=admission.request.sizing.entry,
        stop=admission.request.sizing.stop,
        take=Decimal("102"),
        quantity_numerator=1000,
        quantity_denominator=1,
    )
    return db, clock, admission, protection


def test_binding_is_atomic_replay_checked_and_dispatch_remains_held(tmp_path):
    db, _, admission, protection = setup(tmp_path)
    result = reserve_protected(db, admission, protection)
    assert result.status == "committed" and result.intent is not None
    key = _account_key(protection.account)
    with db._connect() as connection:
        for table in ("reservations", "outbox", "a24_protection_bindings"):
            assert (
                connection.execute(
                    f"SELECT count(*) FROM {table} WHERE account=? AND intent=?",
                    (key, result.intent.intent_id),
                ).fetchone()[0]
                == 1
            )
        assert (
            connection.execute(
                "SELECT count(*) FROM intents WHERE account=? AND id=?",
                (key, result.intent.intent_id),
            ).fetchone()[0]
            == 1
        )
        assert connection.execute(
            "SELECT payload FROM a24_protection_bindings WHERE account=? AND intent=?",
            (key, result.intent.intent_id),
        ).fetchone()[0] == canonical_bytes(protection)
        evidence = connection.execute(
            "SELECT intent_payload,protection_payload FROM a24_authorization_evidence "
            "WHERE account=? AND intent=?",
            (key, result.intent.intent_id),
        ).fetchone()
        assert tuple(evidence) == (canonical_bytes(result.intent), canonical_bytes(protection))
    assert reserve_protected(db, admission, protection).status == "replayed"
    changed = protection.model_copy(update={"take": Decimal("103")})
    assert reserve_protected(db, admission, changed).status == "conflict"
    broker = SimulatedBroker()
    outcome = Shiva(db, broker).submit(protection.account, result.intent.intent_id)
    assert outcome.reason == "protected_signal_acceptance_required" and broker.calls == 0


def test_binding_failure_rolls_back_reservation_intent_and_outbox(tmp_path):
    db, _, admission, protection = setup(tmp_path)
    with db._connect() as connection:
        connection.execute("""CREATE TABLE a24_protection_bindings (
            account TEXT NOT NULL, intent TEXT NOT NULL, digest TEXT NOT NULL,
            payload BLOB NOT NULL, PRIMARY KEY(account,intent),
            FOREIGN KEY(account,intent) REFERENCES intents(account,id)) STRICT""")
        connection.execute("""CREATE TRIGGER fail_protection BEFORE INSERT
            ON a24_protection_bindings BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    assert reserve_protected(db, admission, protection).status == "unknown"
    with db._connect() as connection:
        for table in ("reservations", "intents", "outbox", "a24_protection_bindings"):
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_authorization_evidence_failure_rolls_back_and_missing_evidence_fails_closed(tmp_path):
    db, _, admission, protection = setup(tmp_path)
    with db._connect() as connection:
        connection.execute("""CREATE TABLE a24_authorization_evidence (
            account TEXT NOT NULL, intent TEXT NOT NULL, authorized_at TEXT NOT NULL,
            intent_payload BLOB NOT NULL, protection_payload BLOB NOT NULL,
            PRIMARY KEY(account,intent)) STRICT""")
        connection.execute("""CREATE TRIGGER fail_authorization BEFORE INSERT
            ON a24_authorization_evidence BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    assert reserve_protected(db, admission, protection).status == "unknown"
    with db._connect() as connection:
        for table in ("reservations", "intents", "outbox"):
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        connection.execute("DROP TRIGGER fail_authorization")
    assert reserve_protected(db, admission, protection).status == "committed"
    with db._connect() as connection:
        connection.execute("DELETE FROM a24_authorization_evidence")
    assert reserve_protected(db, admission, protection).reason == (
        "existing_intent_has_no_authorization_evidence"
    )


def test_feedback_requires_reconciled_evidence_and_recovers_sequence(tmp_path):
    db, clock, admission, protection = setup(tmp_path)
    result = reserve_protected(db, admission, protection)
    assert result.intent is not None
    intent = result.intent
    receipt = ExecutionReport(
        schema_version=1,
        kind="execution_report",
        report_id="receipt-one",
        intent_id=intent.intent_id,
        session=intent.session,
        instrument_id=intent.instrument_id,
        side=intent.side,
        broker_order_id="fixture-order",
        broker_event_id="fixture-event-one",
        status="accepted",
        requested_quantity=intent.quantity,
        fill_quantity=None,
        fill_price=None,
        cumulative_quantity=Decimal(0),
        event_at=clock.at,
        received_at=clock.at,
    )
    feedback = StrategyFeedback(
        schema_version=1,
        kind="strategy_feedback",
        sequence=1,
        protection=protection,
        intent=intent,
        report=receipt,
        evidence_digest=sha256(canonical_bytes(receipt)).hexdigest(),
    )
    assert record_feedback(db, feedback).reason == "ledger_evidence_mismatch"
    assert db.apply_report(receipt).status == "committed"
    assert record_feedback(db, feedback).status == "committed"
    reopened = type(db)(tmp_path / "risk.sqlite", db._clock, db.trust)
    assert record_feedback(reopened, feedback).status == "replayed"
    assert record_feedback(reopened, feedback.model_copy(update={"sequence": 3})).reason == (
        "feedback_sequence_gap"
    )
    assert record_feedback(reopened, feedback.model_copy(update={"sequence": 2})).reason == (
        "feedback_event_reused"
    )
    partial_quantity = intent.quantity / 2
    partial = ExecutionReport.model_validate(
        receipt.model_dump()
        | {
            "report_id": "receipt-two",
            "broker_event_id": "fixture-event-two",
            "status": "partial_fill",
            "fill_quantity": partial_quantity,
            "fill_price": protection.reference_price,
            "cumulative_quantity": partial_quantity,
        }
    )
    assert reopened.apply_report(partial).status == "committed"
    update = StrategyFeedback.model_validate(
        feedback.model_dump()
        | {
            "sequence": 2,
            "report": partial,
            "evidence_digest": sha256(canonical_bytes(partial)).hexdigest(),
        }
    )
    assert record_feedback(reopened, update).status == "committed"
    with reopened._connect() as connection:
        rows = connection.execute(
            "SELECT sequence,payload FROM a24_strategy_feedback ORDER BY sequence"
        ).fetchall()
    assert [row[0] for row in rows] == [1, 2]
    assert rows[1][1] == canonical_bytes(update)
    strategy = protection.signal.strategy.strategy_id
    assert load_feedback(reopened, protection.account, strategy) == (feedback, update)
    with pytest.raises(ValueError, match="recovery bound"):
        load_feedback(reopened, protection.account, strategy, limit=1)
    with reopened._connect() as connection:
        connection.execute("UPDATE a24_strategy_feedback SET event='changed' WHERE sequence=2")
    with pytest.raises(ValueError, match="integrity failure"):
        load_feedback(reopened, protection.account, strategy)
