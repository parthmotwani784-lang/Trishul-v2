"""Durable offline venue evidence for an entry with attached stop and take."""

import sqlite3
from datetime import datetime
from hashlib import sha256
from typing import cast

from ..contracts.execution import ExecutionReport, OrderIntent
from ..contracts.strategy_protection import StrategyProtection
from ..contracts.types import canonical_bytes, decode_contract, utc_datetime
from ..risk_authority.ledger import _account_key
from .simulator import accepted_report, next_report


def exists(db: sqlite3.Connection, table: str) -> bool:
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        is not None
    )


def binding(
    db: sqlite3.Connection, intent: OrderIntent
) -> tuple[StrategyProtection, datetime] | None:
    key = _account_key(intent.session.account)
    row = (
        db.execute(
            "SELECT digest,payload FROM a24_protection_bindings WHERE account=? AND intent=?",
            (key, intent.intent_id),
        ).fetchone()
        if exists(db, "a24_protection_bindings")
        else None
    )
    if row is None:
        for table in ("a24_authorization_evidence", "a24_signal_acceptance", "shiva_brackets"):
            if (
                exists(db, table)
                and db.execute(
                    f"SELECT 1 FROM {table} WHERE account=? AND intent=?", (key, intent.intent_id)
                ).fetchone()
            ):
                raise ValueError("protected intent lost its binding")
        return None
    evidence = db.execute(
        """SELECT authorized_at,intent_payload,protection_payload FROM a24_authorization_evidence
           WHERE account=? AND intent=?""",
        (key, intent.intent_id),
    ).fetchone()
    protection = decode_contract(StrategyProtection, row["payload"])
    if (
        evidence is None
        or evidence["intent_payload"] != canonical_bytes(intent)
        or evidence["protection_payload"] != row["payload"]
        or row["digest"] != sha256(row["payload"]).hexdigest()
        or protection.account != intent.session.account
        or protection.signal.signal_id != intent.signal_id
        or protection.signal.strategy != intent.strategy
        or protection.signal.side != intent.side
        or protection.signal.instrument_id != intent.instrument_id
    ):
        raise ValueError("protected authorization evidence mismatch")
    at = utc_datetime(evidence["authorized_at"])
    if not intent.created_at <= at < min(intent.expires_at, protection.signal.expires_at):
        raise ValueError("invalid protected authorization time")
    return protection, at


def attach(db: sqlite3.Connection, intent: OrderIntent, protection: StrategyProtection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS shiva_brackets (
        account TEXT NOT NULL, intent TEXT NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(account,intent),
        FOREIGN KEY(account,intent) REFERENCES shiva_simulated_claims(account,intent)
    ) STRICT""")
    db.execute("""CREATE TABLE IF NOT EXISTS shiva_bracket_events (
        account TEXT NOT NULL, intent TEXT NOT NULL, sequence INTEGER NOT NULL,
        boundary INTEGER NOT NULL CHECK(boundary > 0), event TEXT NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(account,intent,sequence), UNIQUE(account,event),
        FOREIGN KEY(account,intent) REFERENCES shiva_brackets(account,intent)
    ) STRICT""")
    db.execute(
        "INSERT INTO shiva_brackets VALUES (?,?,?)",
        (_account_key(intent.session.account), intent.intent_id, canonical_bytes(protection)),
    )


def append(
    db: sqlite3.Connection,
    report: ExecutionReport,
    boundary: int,
    previous: sqlite3.Row | None,
) -> None:
    if type(boundary) is not int or boundary < 1 or report.broker_event_id is None:
        raise ValueError("fixture event identity required")
    sequence = 1 if previous is None else previous["sequence"] + 1
    if sequence > 4096 or previous is not None and boundary < previous["boundary"]:
        raise ValueError("fixture event capacity or ordering")
    db.execute(
        "INSERT INTO shiva_bracket_events VALUES (?,?,?,?,?,?)",
        (
            _account_key(report.session.account),
            report.intent_id,
            sequence,
            boundary,
            report.broker_event_id,
            canonical_bytes(report),
        ),
    )


def latest(db: sqlite3.Connection, intent: OrderIntent) -> sqlite3.Row | None:
    if not exists(db, "shiva_bracket_events"):
        return None
    return cast(
        sqlite3.Row | None,
        db.execute(
            """SELECT * FROM shiva_bracket_events WHERE account=? AND intent=?
           ORDER BY sequence DESC LIMIT 1""",
            (_account_key(intent.session.account), intent.intent_id),
        ).fetchone(),
    )


def acceptance(db: sqlite3.Connection, intent: OrderIntent) -> tuple[int, datetime, str] | None:
    if not exists(db, "a24_signal_acceptance"):
        return None
    row = db.execute(
        "SELECT boundary,accepted_at,alias,signal FROM a24_signal_acceptance WHERE account=? AND intent=?",
        (_account_key(intent.session.account), intent.intent_id),
    ).fetchone()
    if row is None:
        return None
    if row["signal"] != intent.signal_id or row["boundary"] < 1 or not row["alias"]:
        raise ValueError("signal acceptance scope changed")
    return int(row["boundary"]), utc_datetime(row["accepted_at"]), str(row["alias"])


def position_id(intent_id: str) -> str:
    """Stable synthetic position identity derived from the account-scoped allocation."""
    return "sim-position-" + sha256(intent_id.encode()).hexdigest()


def validate_event(
    intent: OrderIntent,
    protection: StrategyProtection,
    authorized_at: datetime,
    row: sqlite3.Row,
    prior: ExecutionReport | None,
) -> ExecutionReport:
    report = decode_contract(ExecutionReport, row["payload"])
    report.validate_for(intent)
    at = report.event_at
    if row["event"] != report.broker_event_id or at is None or report.cumulative_quantity is None:
        raise ValueError("protected fixture event scope mismatch")
    if prior is None:
        if not authorized_at <= at < min(intent.expires_at, protection.signal.expires_at):
            raise ValueError("protected fixture submission time mismatch")
        expected = accepted_report(intent, at)
    else:
        if report.status not in {"partial_fill", "filled", "canceled"}:
            raise ValueError("unexpected protected fixture transition")
        if report.status != "canceled" and (
            report.fill_price is None
            or at >= intent.expires_at
            or not min(protection.stop, protection.take)
            < report.fill_price
            < max(protection.stop, protection.take)
        ):
            raise ValueError("protected fixture fill outside its bracket")
        expected = next_report(
            prior,
            report.status,
            at,
            cumulative=report.cumulative_quantity,
            fill_price=report.fill_price,
        )
    if canonical_bytes(expected) != row["payload"]:
        raise ValueError("protected fixture report identity changed")
    return report


def witness(
    db: sqlite3.Connection,
    intent: OrderIntent,
    protection: StrategyProtection,
    at: datetime,
) -> ExecutionReport | None:
    row = latest(db, intent)
    if row is None:
        return None
    key = _account_key(intent.session.account)
    bracket = db.execute(
        "SELECT payload FROM shiva_brackets WHERE account=? AND intent=?",
        (key, intent.intent_id),
    ).fetchone()
    accepted = acceptance(db, intent)
    if bracket is None or bracket[0] != canonical_bytes(protection) or accepted is None:
        raise ValueError("incomplete fixture coverage")
    if row["sequence"] == 1:
        if row["boundary"] != accepted[0]:
            raise ValueError("fixture receipt boundary mismatch")
        return validate_event(intent, protection, at, row, None)
    previous = db.execute(
        """SELECT v.payload,v.boundary FROM shiva_bracket_events v JOIN broker_events b
           ON b.account=v.account AND b.intent=v.intent AND b.event='broker:' || v.event
           AND b.payload=v.payload WHERE v.account=? AND v.intent=? AND v.sequence=?""",
        (key, intent.intent_id, row["sequence"] - 1),
    ).fetchone()
    if previous is None or row["boundary"] < previous["boundary"]:
        raise ValueError("fixture prior receipt unavailable")
    prior = decode_contract(ExecutionReport, previous["payload"])
    return validate_event(intent, protection, at, row, prior)
