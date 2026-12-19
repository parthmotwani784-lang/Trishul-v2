"""Route a synthetic bracket trigger through Guardian's reviewed reduction path."""

import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from ..contracts.execution import ExecutionReport, OrderIntent
from ..contracts.guardian import (
    GuardianProtection,
    GuardianProtectiveIntent,
    GuardianReceipt,
    GuardianResolution,
)
from ..contracts.identity import AccountIdentity
from ..contracts.rule_evidence import ReviewApproval, record_digest
from ..contracts.strategy_protection import StrategyProtection
from ..contracts.types import decode_contract, exact_decimal, utc_datetime
from ..risk_authority.guardian import GuardianLedger, receipt_matches
from ..risk_authority.guardian_store import record
from ..risk_authority.ledger import LedgerResult, _account_key
from ..shiva import protected_fixture as fixture

ExitKind = Literal["stop_loss_execution", "take_profit_execution", "external_position_closure"]


class ProtectiveReconciliationPending(ValueError):
    """An original Guardian effect still awaits reviewed reconciliation."""


@dataclass(frozen=True, slots=True)
class Exit:
    boundary: int
    intent: OrderIntent
    protection: StrategyProtection
    alias: str
    resolution: GuardianResolution
    kind: ExitKind
    remaining: Decimal
    price: Decimal | None


def trigger_kind(protection: StrategyProtection, price: Decimal | None) -> ExitKind | None:
    if price is None:
        return "external_position_closure"
    if not price.is_finite() or price <= 0:
        return None
    if protection.signal.side == "buy":
        if price <= protection.stop:
            return "stop_loss_execution"
        if price >= protection.take:
            return "take_profit_execution"
    else:
        if price >= protection.stop:
            return "stop_loss_execution"
        if price <= protection.take:
            return "take_profit_execution"
    return None


def _owned(
    db: sqlite3.Connection, ledger: GuardianLedger, account: AccountIdentity, intent_id: str
) -> tuple[OrderIntent, StrategyProtection, ExecutionReport] | None:
    key = _account_key(account)
    intent = ledger._related_intent(db, key, intent_id)
    linked = fixture.binding(db, intent)
    last = fixture.latest(db, intent)
    if linked is None or last is None or intent.session.account != account:
        return None
    # Protective execution uses the same witnessed cumulative fill even when an
    # unrelated strategy, feed, or Guardian entry latch blocks new risk.
    report = decode_contract(ExecutionReport, last["payload"])
    exact = db.execute(
        "SELECT payload FROM broker_events WHERE account=? AND event=? AND intent=?",
        (key, "broker:" + last["event"], intent_id),
    ).fetchone()
    if exact is None or exact[0] != last["payload"]:
        return None
    return intent, linked[0], report


def _schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS a24_protective_exits (
        account TEXT NOT NULL, intent TEXT NOT NULL, request TEXT NOT NULL,
        guardian_intent TEXT NOT NULL UNIQUE, price TEXT, kind TEXT NOT NULL,
        boundary INTEGER, resolution TEXT,
        PRIMARY KEY(account,request),
        FOREIGN KEY(account,intent) REFERENCES shiva_brackets(account,intent),
        CHECK ((boundary IS NULL) = (resolution IS NULL))
    ) STRICT""")


def read_exits(
    db: sqlite3.Connection,
    intent: OrderIntent,
    protection: StrategyProtection,
    alias: str,
    fill: Decimal,
) -> tuple[Exit, ...]:
    if not fixture.exists(db, "a24_protective_exits"):
        return ()
    key = _account_key(intent.session.account)
    rows = db.execute(
        """SELECT e.*,g.status,g.evidence FROM a24_protective_exits e
           LEFT JOIN guardian_protective g ON g.account=e.account AND g.intent=e.guardian_intent
           WHERE e.account=? AND e.intent=? ORDER BY e.boundary,e.rowid LIMIT 4097""",
        (key, intent.intent_id),
    ).fetchall()
    if len(rows) > 4096:
        raise ValueError("protective exit history exceeds capacity")
    remaining = fill
    exits = []
    for row in rows:
        if row["resolution"] is None:
            if row["status"] in {"queued", "expired"}:
                continue
            raise ProtectiveReconciliationPending(
                "original protective exit requires reconciliation"
            )
        if row["status"] != "reconciled" or row["evidence"] != row["resolution"]:
            raise ValueError("protective resolution evidence missing")
        action = record(db, row["guardian_intent"], GuardianProtectiveIntent)
        resolution = record(db, row["resolution"], GuardianResolution)
        price = None if row["price"] is None else exact_decimal(row["price"])
        kind = trigger_kind(protection, price)
        if (
            resolution.intent != row["guardian_intent"]
            or action.request.request_id != row["request"]
            or action.request.session.account != intent.session.account
            or action.request.action != "reduce"
            or action.request.target_id != fixture.position_id(intent.intent_id)
            or action.quote_instrument != intent.instrument_id
            or action.request.side != ("long" if intent.side == "buy" else "short")
            or kind is None
            or kind != row["kind"]
            or action.opening_quantity != remaining
            or not 0 < resolution.receipt.reduced_by <= remaining
        ):
            raise ValueError("protective exit scope or amount changed")
        remaining -= resolution.receipt.reduced_by
        exits.append(
            Exit(row["boundary"], intent, protection, alias, resolution, kind, remaining, price)
        )
    return tuple(exits)


def queue_exit(
    ledger: GuardianLedger,
    intent_id: str,
    request: GuardianProtection,
    approval: ReviewApproval,
    proposer: str,
    *,
    price: Decimal | None,
    strategy: str | None = None,
) -> LedgerResult:
    """Bind the requested reduction to its original fixture position and trigger."""

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guardian_schema(db)
        account = request.session.account
        key = _account_key(account)
        owned = _owned(db, ledger, account, intent_id)
        if owned is None or request.action != "reduce":
            return LedgerResult("denied", "owned_protected_position_required")
        intent, protection, report = owned
        if strategy is not None and intent.strategy.strategy_id != strategy:
            return LedgerResult("denied", "strategy_close_owner_mismatch")
        kind = trigger_kind(protection, price)
        if kind is None:
            return LedgerResult("denied", "protective_price_not_triggered")
        if report.cumulative_quantity is None or report.cumulative_quantity <= 0:
            return LedgerResult("denied", "reconciled_protected_fill_required")
        _schema(db)
        prior = db.execute(
            """SELECT intent,price,kind FROM a24_protective_exits WHERE account=? AND request=?""",
            (key, request.request_id),
        ).fetchone()
        raw_price = str(price) if price is not None else None
        if prior is not None:
            if tuple(prior) != (intent_id, raw_price, kind):
                return LedgerResult("conflict", "protective_trigger_payload_changed")
            return ledger.queue_protection(request, approval, proposer, transaction=db)
        exits = read_exits(db, intent, protection, "", report.cumulative_quantity)
        remaining = exits[-1].remaining if exits else report.cumulative_quantity
        at = utc_datetime(ledger._clock.now_utc())
        scope = ledger._current_scope(db, request.session, at)
        verified = ledger._protective_target(db, scope, request, at) if scope else None
        if (
            verified is None
            or verified[0].obligation != fixture.position_id(intent_id)
            or verified[0].instrument_id != intent.instrument_id
            or verified[0].side != ("long" if intent.side == "buy" else "short")
            or verified[0].quantity != remaining
            or not 0 < request.reduce_by <= remaining
        ):
            return LedgerResult("denied", "protective_target_ownership_mismatch")
        result = ledger.queue_protection(request, approval, proposer, transaction=db)
        if result.status == "committed":
            linked = db.execute(
                "SELECT intent FROM guardian_protective WHERE account=? AND request=?",
                (key, request.request_id),
            ).fetchone()
            db.execute(
                "INSERT INTO a24_protective_exits VALUES (?,?,?,?,?,?,NULL,NULL)",
                (key, intent_id, request.request_id, linked[0], raw_price, kind),
            )
        return result

    return ledger._write(write)


def protective_receipt(
    ledger: GuardianLedger,
    request: GuardianProtection,
) -> GuardianReceipt | None:
    """Look up the original recorded effect so a reviewer can reconcile after restart."""
    with ledger._connect() as db:
        ledger._guardian_schema(db)
        if not fixture.exists(db, "a24_protective_exits"):
            return None
        row = db.execute(
            """SELECT g.intent,g.status,g.evidence FROM a24_protective_exits e
               JOIN guardian_protective g ON g.account=e.account AND g.intent=e.guardian_intent
               WHERE e.account=? AND e.request=?""",
            (_account_key(request.session.account), request.request_id),
        ).fetchone()
        if row is None or row["status"] not in {"applied", "partial", "reconciled"}:
            return None
        intent = record(db, row["intent"], GuardianProtectiveIntent)
        if intent.request != request:
            raise ValueError("protective request changed")
        receipt = (
            record(db, row["evidence"], GuardianResolution).receipt
            if row["status"] == "reconciled"
            else record(db, row["evidence"], GuardianReceipt)
        )
        if not receipt_matches(intent, receipt):
            raise ValueError("protective receipt scope changed")
        return receipt


def reconcile_exit(
    ledger: GuardianLedger,
    resolution: GuardianResolution,
    approval: ReviewApproval,
    proposer: str,
    *,
    boundary: int,
) -> LedgerResult:
    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guardian_schema(db)
        if not fixture.exists(db, "a24_protective_exits"):
            return LedgerResult("denied", "protective_trigger_required")
        key = _account_key(resolution.receipt.session.account)
        row = db.execute(
            """SELECT intent,resolution FROM a24_protective_exits
               WHERE account=? AND guardian_intent=?""",
            (key, resolution.intent),
        ).fetchone()
        if row is None or boundary < 1:
            return LedgerResult("denied", "protective_trigger_required")
        if row["resolution"] is not None:
            return (
                LedgerResult("replayed", "same_protective_resolution")
                if row["resolution"] == record_digest(resolution)
                else LedgerResult("conflict", "protective_resolution_changed")
            )
        owned = _owned(db, ledger, resolution.receipt.session.account, row["intent"])
        if owned is None or owned[2].status not in {"filled", "canceled"}:
            return LedgerResult("denied", "entry_remainder_requires_terminal_evidence")
        result = ledger.reconcile_protection(resolution, approval, proposer, transaction=db)
        if result.status == "committed":
            db.execute(
                """UPDATE a24_protective_exits SET boundary=?,resolution=?
                   WHERE account=? AND guardian_intent=?""",
                (boundary, record_digest(resolution), key, resolution.intent),
            )
        return result

    return ledger._write(write)
