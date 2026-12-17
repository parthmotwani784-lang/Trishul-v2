"""Durable synthetic feedback derived from already-reconciled ledger events."""

import sqlite3
from hashlib import sha256

from ..contracts.identity import AccountIdentity
from ..contracts.strategy_feedback import StrategyFeedback
from ..contracts.types import canonical_bytes, decode_contract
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


def load_feedback(
    ledger: GuardianLedger, account: AccountIdentity, strategy: str, *, limit: int = 4096
) -> tuple[StrategyFeedback, ...]:
    """Read bounded verified history; an empty result does not prove a flat account."""
    if type(ledger) is not GuardianLedger or account.environment != "offline":
        raise ValueError("offline Guardian ledger required")
    if not strategy or not 1 <= limit <= 4096:
        raise ValueError("bounded strategy history required")
    account = AccountIdentity.model_validate(account)
    key = _account_key(account)
    with ledger._connect() as db:
        db.execute("BEGIN")
        ledger._guardian_schema(db)
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='a24_strategy_feedback'"
        ).fetchone():
            return ()
        rows = db.execute(
            """SELECT sequence,event,payload FROM a24_strategy_feedback
               WHERE account=? AND strategy=? ORDER BY sequence LIMIT ?""",
            (key, strategy, limit + 1),
        ).fetchall()
        if len(rows) > limit:
            raise ValueError("feedback history exceeds recovery bound")
        checked = []
        for expected, row in enumerate(rows, 1):
            item = decode_contract(StrategyFeedback, row[2])
            report = canonical_bytes(item.report)
            intent_id = item.intent.intent_id
            binding = db.execute(
                "SELECT payload FROM a24_protection_bindings WHERE account=? AND intent=?",
                (key, intent_id),
            ).fetchone()
            intent = db.execute(
                "SELECT payload FROM intents WHERE account=? AND id=?", (key, intent_id)
            ).fetchone()
            receipt = db.execute(
                "SELECT payload FROM broker_events WHERE account=? AND event=? AND intent=?",
                (key, "broker:" + row[1], intent_id),
            ).fetchone()
            if (
                row[0] != expected
                or item.sequence != expected
                or item.protection.account != account
                or item.protection.signal.strategy.strategy_id != strategy
                or row[1] != item.report.broker_event_id
                or binding is None
                or binding[0] != canonical_bytes(item.protection)
                or intent is None
                or intent[0] != canonical_bytes(item.intent)
                or receipt is None
                or receipt[0] != report
                or sha256(report).hexdigest() != item.evidence_digest
            ):
                raise ValueError("feedback journal integrity failure")
            checked.append(item)
        return tuple(checked)
