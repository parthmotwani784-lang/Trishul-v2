"""Durable synthetic feedback derived from already-reconciled ledger events."""

import sqlite3
from hashlib import sha256

from ..contracts.strategy_feedback import StrategyFeedback
from ..contracts.types import canonical_bytes
from ..risk_authority.guardian import GuardianLedger
from ..risk_authority.ledger import LedgerResult, _account_key


def record_feedback(ledger: GuardianLedger, feedback: StrategyFeedback) -> LedgerResult:
    """Record only an exact event and protection already present in the risk ledger."""
    try:
        feedback = StrategyFeedback.model_validate(feedback)
    except ValueError:
        return LedgerResult("denied", "invalid_feedback")
    if type(ledger) is not GuardianLedger:
        return LedgerResult("denied", "guardian_ledger_required")
    key = _account_key(feedback.protection.account)
    event = feedback.report.broker_event_id
    report = canonical_bytes(feedback.report)
    payload = canonical_bytes(feedback)
    if event is None or sha256(report).hexdigest() != feedback.evidence_digest:
        return LedgerResult("denied", "feedback_digest_mismatch")
    strategy = feedback.protection.signal.strategy.strategy_id

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guardian_schema(db)
        binding_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='a24_protection_bindings'"
        ).fetchone()
        if binding_table is None:
            return LedgerResult("denied", "protection_binding_required")
        binding = db.execute(
            "SELECT payload FROM a24_protection_bindings WHERE account=? AND intent=?",
            (key, feedback.intent.intent_id),
        ).fetchone()
        intent = db.execute(
            "SELECT payload FROM intents WHERE account=? AND id=?",
            (key, feedback.intent.intent_id),
        ).fetchone()
        receipt = db.execute(
            "SELECT payload FROM broker_events WHERE account=? AND event=? AND intent=?",
            (key, "broker:" + event, feedback.intent.intent_id),
        ).fetchone()
        if (
            binding is None
            or binding[0] != canonical_bytes(feedback.protection)
            or intent is None
            or intent[0] != canonical_bytes(feedback.intent)
            or receipt is None
            or receipt[0] != report
        ):
            return LedgerResult("denied", "ledger_evidence_mismatch")
        db.execute("""CREATE TABLE IF NOT EXISTS a24_strategy_feedback (
            account TEXT NOT NULL, strategy TEXT NOT NULL, sequence INTEGER NOT NULL,
            event TEXT NOT NULL, payload BLOB NOT NULL,
            PRIMARY KEY(account,strategy,sequence), UNIQUE(account,event)
        ) STRICT""")
        prior = db.execute(
            "SELECT payload FROM a24_strategy_feedback WHERE account=? AND strategy=? AND sequence=?",
            (key, strategy, feedback.sequence),
        ).fetchone()
        if prior is not None:
            return LedgerResult(
                "replayed" if prior[0] == payload else "conflict",
                "same_feedback" if prior[0] == payload else "feedback_payload_changed",
            )
        latest = db.execute(
            "SELECT COALESCE(MAX(sequence),0) FROM a24_strategy_feedback WHERE account=? AND strategy=?",
            (key, strategy),
        ).fetchone()[0]
        if feedback.sequence != latest + 1:
            return LedgerResult("denied", "feedback_sequence_gap")
        if db.execute(
            "SELECT 1 FROM a24_strategy_feedback WHERE account=? AND event=?", (key, event)
        ).fetchone():
            return LedgerResult("conflict", "feedback_event_reused")
        db.execute(
            "INSERT INTO a24_strategy_feedback VALUES (?,?,?,?,?)",
            (key, strategy, feedback.sequence, event, payload),
        )
        return LedgerResult("committed", "feedback_recorded")

    return ledger._write(write)
