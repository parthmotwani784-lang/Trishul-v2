"""Test-only settlement; a portfolio hold remains until independently reconciled."""

import sqlite3
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256

from trishul.a24.protective_exit import read_exits
from trishul.contracts.execution import ExecutionReport, OrderIntent, RiskReservation
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.risk import RiskRequest
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.strategy_protection import StrategyProtection
from trishul.contracts.types import (
    Contract,
    Currency,
    Digest,
    ExactDecimal,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
    canonical_bytes,
    decode_contract,
    exact_decimal,
    utc_datetime,
    verified_contract,
)
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FixtureCloseFill
from trishul.risk_authority.ledger import LedgerResult, _account_key, _filled_liability, _wire
from trishul.shiva import protected_fixture
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.contracts import CashFlowEvent, CashFlowType


class FixtureSettlement(Contract):
    account: AccountIdentity
    portfolio: Identifier
    intent: Identifier
    reservation: Digest
    close_fill: Digest
    resolution: Digest
    entry_fill: Digest
    settled_quantity: PositiveDecimal
    remaining_quantity: NonnegativeDecimal
    realized_pnl: ExactDecimal
    currency: Currency
    commission: NonnegativeDecimal
    residual_liability: NonnegativeDecimal
    event_id: Identifier
    sequence: int
    at: UtcTime


def settle(
    ledger: GuardianLedger,
    account: AccountIdentity,
    portfolio: str,
    intent_id: str,
    guardian_intent: str,
) -> LedgerResult:
    """Apply one independently reconciled close and publish an immutable accounting outbox."""
    if type(ledger) is not GuardianLedger or account.environment != "offline":
        return LedgerResult("denied", "fixture_only")

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guardian_schema(db)
        key = _account_key(account)
        db.execute("""CREATE TABLE IF NOT EXISTS fixture_settlement_events (
            account TEXT NOT NULL, intent TEXT NOT NULL, guardian_intent TEXT NOT NULL UNIQUE,
            execution_id TEXT NOT NULL UNIQUE, digest TEXT NOT NULL, payload BLOB NOT NULL,
            PRIMARY KEY(account,intent,guardian_intent)
        ) STRICT""")
        # Experimental accounting is not yet folded into the authoritative equity
        # checkpoint. Generic hold reset must not reopen any affected portfolio.
        db.execute("""CREATE TRIGGER IF NOT EXISTS fixture_settlement_reset_block
            BEFORE INSERT ON integration_holds
            WHEN NEW.reason='cleared' AND EXISTS (
                SELECT 1 FROM fixture_settlement_events e
                JOIN accounts owner ON owner.id=e.account
                JOIN accounts candidate ON candidate.portfolio_id=owner.portfolio_id
                WHERE candidate.id=NEW.account
            ) BEGIN SELECT RAISE(ABORT,'fixture settlement reconciliation pending'); END""")
        rows = ledger._budget_rows(db, key)
        if rows is None or rows[0]["portfolio_id"] != portfolio:
            return LedgerResult("denied", "fixture_settlement_scope_or_terminal")
        previous = db.execute(
            "SELECT digest,payload FROM fixture_settlement_events WHERE account=? AND intent=? AND guardian_intent=?",
            (key, intent_id, guardian_intent),
        ).fetchone()
        if previous is not None:
            prior = verified_contract(FixtureSettlement, previous[1], previous[0])
            close = db.execute(
                "SELECT digest,payload FROM fixture_guardian_close_fills WHERE account=? AND guardian_intent=?",
                (key, guardian_intent),
            ).fetchone()
            if (
                close is None
                or record_digest(verified_contract(FixtureCloseFill, close[1], close[0]))
                != prior.close_fill
            ):
                return LedgerResult("conflict", "fixture_settlement_evidence_changed")
            return LedgerResult("replayed", "fixture_settlement_exists")
        state = db.execute(
            "SELECT * FROM reservations WHERE account=? AND intent=?", (key, intent_id)
        ).fetchone()
        if (
            rows is None
            or rows[0]["portfolio_id"] != portfolio
            or state is None
            or state["status"] != "filled"
        ):
            return LedgerResult("denied", "fixture_settlement_scope_or_terminal")
        intent = decode_contract(
            OrderIntent,
            db.execute(
                "SELECT payload FROM intents WHERE account=? AND id=?", (key, intent_id)
            ).fetchone()[0],
        )
        reservation = decode_contract(RiskReservation, state["reservation"])
        request = decode_contract(RiskRequest, state["request"])
        if intent.session.account != account or reservation.portfolio_id != portfolio:
            return LedgerResult("denied", "fixture_settlement_scope_or_terminal")
        linked = protected_fixture.binding(db, intent)
        if linked is None:
            return LedgerResult("denied", "fixture_protection_missing")
        protection: StrategyProtection = linked[0]
        exits = read_exits(db, intent, protection, "fixture", exact_decimal(state["filled"]))
        match = [item for item in exits if item.resolution.intent == guardian_intent]
        prior_count = db.execute(
            "SELECT count(*) FROM fixture_settlement_events WHERE account=? AND intent=?",
            (key, intent_id),
        ).fetchone()[0]
        if len(match) != 1 or prior_count >= len(exits) or exits[prior_count] != match[0]:
            return LedgerResult("denied", "fixture_exit_order_or_reconciliation")
        row = db.execute(
            "SELECT digest,payload FROM fixture_guardian_close_fills WHERE account=? AND guardian_intent=?",
            (key, guardian_intent),
        ).fetchone()
        if row is None:
            return LedgerResult("denied", "fixture_close_fill_missing")
        fill = verified_contract(FixtureCloseFill, row[1], row[0])
        exit_record = match[0]
        if (
            fill.quantity != exit_record.resolution.receipt.reduced_by
            or fill.remaining_quantity != exit_record.remaining
            or fill.session.account != account
            or fill.session != exit_record.resolution.receipt.session
            or fill.target_id != exit_record.resolution.receipt.target_id
            or fill.event_at != exit_record.resolution.receipt.at
            or fill.currency != reservation.currency
        ):
            return LedgerResult("denied", "fixture_close_fill_mismatch")
        reports = db.execute(
            "SELECT payload FROM shiva_bracket_events WHERE account=? AND intent=? ORDER BY sequence",
            (key, intent_id),
        ).fetchall()
        entries = [decode_contract(ExecutionReport, row[0]) for row in reports]
        fills = [item for item in entries if item.status in {"filled", "partial_fill"}]
        if (
            len(fills) != 1
            or fills[0].fill_price is None
            or fills[0].fill_quantity != intent.quantity
        ):
            return LedgerResult("denied", "fixture_single_entry_fill_required")
        entry_row = db.execute(
            "SELECT payload FROM broker_events WHERE account=? AND intent=? AND event=?",
            (key, intent_id, "broker:" + str(fills[0].broker_event_id)),
        ).fetchone()
        if entry_row is None or entry_row[0] != canonical_bytes(fills[0]):
            return LedgerResult("denied", "fixture_entry_not_reconciled")
        fills[0].validate_for(intent)
        instrument = request.sizing.instrument
        if (
            instrument.tick_size is None
            or instrument.tick_value is None
            or instrument.tick_value_currency != fill.currency
            or request.sizing.conversion is not None
        ):
            return LedgerResult("denied", "fixture_valuation_unavailable")
        prior_remaining = exits[prior_count - 1].remaining if prior_count else intent.quantity
        before = _filled_liability(state, prior_remaining, intent.quantity)
        after = _filled_liability(state, fill.remaining_quantity, intent.quantity)
        if exact_decimal(state["committed"]) != before or exact_decimal(state["reserved"]) != 0:
            return LedgerResult("denied", "fixture_liability_changed")
        move = fill.price - fills[0].fill_price
        if intent.side == "sell":
            move = -move
        exact_pnl = Fraction(move) / Fraction(instrument.tick_size) * Fraction(
            instrument.tick_value
        ) * Fraction(fill.quantity) - Fraction(fill.commission)
        pnl = Decimal(exact_pnl.numerator) / Decimal(exact_pnl.denominator)
        if Fraction(pnl) != exact_pnl:
            return LedgerResult("denied", "fixture_currency_rounding_undefined")
        event_id = "fixture-settlement-" + sha256(canonical_bytes(fill)).hexdigest()
        evidence = FixtureSettlement(
            schema_version=1,
            account=account,
            portfolio=portfolio,
            intent=intent_id,
            reservation=record_digest(reservation),
            close_fill=record_digest(fill),
            resolution=record_digest(exit_record.resolution),
            entry_fill=record_digest(fills[0]),
            settled_quantity=fill.quantity,
            remaining_quantity=fill.remaining_quantity,
            realized_pnl=pnl,
            currency=fill.currency,
            commission=fill.commission,
            residual_liability=after,
            event_id=event_id,
            sequence=prior_count + 1,
            at=utc_datetime(ledger._clock.now_utc()),
        )
        db.execute(
            "UPDATE reservations SET committed=? WHERE account=? AND intent=?",
            (_wire(after), key, intent_id),
        )
        ledger._adjust_totals(db, *rows, Decimal(0), after - before)
        for peer in db.execute(
            "SELECT id FROM accounts WHERE portfolio_id=?", (portfolio,)
        ).fetchall():
            ledger._hold(
                db,
                peer[0],
                "fixture_settlement_reconciliation_required",
                evidence.at,
                record_digest(evidence),
            )
        db.execute(
            "INSERT INTO fixture_settlement_events VALUES(?,?,?,?,?,?)",
            (
                key,
                intent_id,
                guardian_intent,
                fill.execution_id,
                record_digest(evidence),
                canonical_bytes(evidence),
            ),
        )
        return LedgerResult("committed", "fixture_settlement_accounting_pending")

    return ledger._write(write)


def recover_accounting(
    ledger: GuardianLedger, account: AccountIdentity, alias: str
) -> PayoutAccountant:
    """Rebuild a fresh accountant from committed test-only settlement events."""
    accountant = PayoutAccountant()
    with ledger._connect() as db:
        rows = db.execute(
            "SELECT digest,payload FROM fixture_settlement_events WHERE account=? ORDER BY rowid",
            (_account_key(account),),
        ).fetchall()
    for row in rows:
        event = verified_contract(FixtureSettlement, row[1], row[0])
        if event.account != account:
            raise ValueError("fixture accounting scope mismatch")
        accountant.record_event(
            CashFlowEvent(
                event_id=event.event_id,
                account_alias=alias,
                timestamp=event.at,
                flow_type=CashFlowType.TRADING_PNL,
                amount=event.realized_pnl,
                currency=event.currency,
                description="Synthetic net realized settlement",
                related_trade_id=event.intent,
            )
        )
    return accountant
