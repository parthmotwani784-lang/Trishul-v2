"""Explicitly enabled settlement experiment for disposable offline fixture ledgers."""

import sqlite3
import tempfile
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from typing import Literal

from trishul.a24.protective_exit import read_exits
from trishul.contracts.execution import ExecutionReport, OrderIntent, RiskReservation
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.policy_integration import Checkpoint, EquityEvent, HoldReset
from trishul.contracts.risk import RiskRequest
from trishul.contracts.rule_evidence import ReviewApproval, record_digest
from trishul.contracts.rule_policy import EquityPoint, PolicyScope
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
from trishul.risk_authority.exposure_index import versions
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.guardian_adapter import FixtureCloseFill
from trishul.risk_authority.integration_store import get
from trishul.risk_authority.ledger import LedgerResult, _account_key, _filled_liability, _wire
from trishul.risk_authority.policy_checks import paired_exposure
from trishul.shiva import protected_fixture
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.contracts import CashFlowEvent, CashFlowType


class FixtureSettlement(Contract):
    account: AccountIdentity
    portfolio: Identifier
    intent: Identifier
    reservation: Digest
    baseline_checkpoint: Digest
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


def enable_disposable_fixture(
    ledger: GuardianLedger, *, confirmation: Literal["disposable_fixture"]
) -> LedgerResult:
    """Opt in only a temporary, synthetic ledger; never enable normal simulator stores."""
    root = Path(tempfile.gettempdir()).resolve().as_uri().casefold().rstrip("/") + "/"
    if (
        confirmation != "disposable_fixture"
        or type(ledger) is not GuardianLedger
        or not ledger._uri.casefold().startswith(root)
        or not all(actor.synthetic_only for actor in ledger.trust.actors)
    ):
        return LedgerResult("denied", "disposable_fixture_required")

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guard(db)
        present = db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='fixture_settlement_opt_in'"
        ).fetchone()
        if present:
            return (
                LedgerResult("replayed", "disposable_fixture_enabled")
                if _enabled(db, ledger)
                else LedgerResult("denied", "disposable_fixture_marker_invalid")
            )
        if db.execute("SELECT 1 FROM reservations LIMIT 1").fetchone() is not None:
            return LedgerResult("denied", "disposable_fixture_must_be_untraded")
        db.execute(
            "CREATE TABLE IF NOT EXISTS fixture_settlement_opt_in (marker TEXT PRIMARY KEY) STRICT"
        )
        db.execute(
            "INSERT OR IGNORE INTO fixture_settlement_opt_in VALUES('disposable_fixture_v1')"
        )
        return LedgerResult("committed", "disposable_fixture_enabled")

    return ledger._write(write)


def _enabled(db: sqlite3.Connection, ledger: GuardianLedger) -> bool:
    root = Path(tempfile.gettempdir()).resolve().as_uri().casefold().rstrip("/") + "/"
    return (
        type(ledger) is GuardianLedger
        and ledger._uri.casefold().startswith(root)
        and all(actor.synthetic_only for actor in ledger.trust.actors)
        and db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='fixture_settlement_opt_in'"
        ).fetchone()
        is not None
        and db.execute(
            "SELECT 1 FROM fixture_settlement_opt_in WHERE marker='disposable_fixture_v1'"
        ).fetchone()
        is not None
    )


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
        if not _enabled(db, ledger):
            return LedgerResult("denied", "disposable_fixture_not_enabled")
        ledger._guardian_schema(db)
        key = _account_key(account)
        db.execute("""CREATE TABLE IF NOT EXISTS fixture_settlement_events (
            account TEXT NOT NULL, intent TEXT NOT NULL, guardian_intent TEXT NOT NULL UNIQUE,
            execution_id TEXT NOT NULL UNIQUE, digest TEXT NOT NULL, payload BLOB NOT NULL,
            PRIMARY KEY(account,intent,guardian_intent)
        ) STRICT""")
        db.execute("""CREATE TABLE IF NOT EXISTS fixture_settlement_clearance (
            account TEXT PRIMARY KEY, settlement TEXT NOT NULL, checkpoint TEXT NOT NULL,
            registry TEXT NOT NULL, reconciliation TEXT NOT NULL, guardian TEXT NOT NULL,
            account_reserved TEXT NOT NULL, account_committed TEXT NOT NULL,
            portfolio TEXT NOT NULL, portfolio_reserved TEXT NOT NULL, portfolio_committed TEXT NOT NULL,
            account_version INTEGER NOT NULL, portfolio_version INTEGER NOT NULL, baseline_version INTEGER NOT NULL
        ) STRICT""")
        db.execute("""CREATE TABLE IF NOT EXISTS fixture_settlement_publications (
            account TEXT NOT NULL, settlement TEXT NOT NULL UNIQUE, checkpoint TEXT NOT NULL,
            reset TEXT NOT NULL, PRIMARY KEY(account,settlement)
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
                AND NOT EXISTS (SELECT 1 FROM fixture_settlement_publications done
                    WHERE done.account=e.account AND done.settlement=e.digest)
                AND NOT EXISTS (
                    SELECT 1 FROM fixture_settlement_clearance c
                    JOIN integration_checkpoints cp ON cp.account=c.account AND cp.digest=c.checkpoint
                    JOIN verified_exposure x ON x.account=c.account AND x.state='ready'
                        AND x.registry=c.registry AND x.reconciliation=c.reconciliation
                    JOIN guardian_state g ON g.account=c.account AND g.digest=c.guardian
                    JOIN accounts a ON a.id=c.account AND a.portfolio_id=c.portfolio
                        AND a.reserved=c.account_reserved AND a.committed=c.account_committed
                    JOIN portfolios p ON p.id=c.portfolio AND p.reserved=c.portfolio_reserved
                        AND p.committed=c.portfolio_committed
                    WHERE c.account=NEW.account AND c.settlement=e.digest
                        AND (SELECT count(*) FROM accounts WHERE portfolio_id=c.portfolio)=1
                        AND c.account_version=COALESCE((SELECT value FROM admission_versions WHERE scope='account' AND key=c.account),0)
                        AND c.portfolio_version=COALESCE((SELECT value FROM admission_versions WHERE scope='portfolio' AND key=c.portfolio),0)
                        AND c.baseline_version=COALESCE((SELECT value FROM admission_versions WHERE scope='baseline' AND key='approved'),0)
                )
            ) BEGIN SELECT RAISE(ABORT,'fixture settlement reconciliation pending'); END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS fixture_settlement_publication_record
            AFTER INSERT ON integration_holds WHEN NEW.reason='cleared' BEGIN
                INSERT OR IGNORE INTO fixture_settlement_publications(account,settlement,checkpoint,reset)
                SELECT account,settlement,checkpoint,NEW.evidence FROM fixture_settlement_clearance
                WHERE account=NEW.account;
            END""")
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
        if db.execute(
            """SELECT 1 FROM fixture_settlement_events e
               WHERE e.account=? AND e.intent<>? AND NOT EXISTS
               (SELECT 1 FROM fixture_settlement_publications p
                WHERE p.account=e.account AND p.settlement=e.digest) LIMIT 1""",
            (key, intent_id),
        ).fetchone():
            return LedgerResult("denied", "fixture_previous_settlement_pending")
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
        checkpoint = ledger._read_checkpoint(db, key)
        if checkpoint is None or checkpoint.latched:
            return LedgerResult("denied", "fixture_checkpoint_unavailable")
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
        if not fills or fills[0].fill_price is None or fills[-1].status != "filled":
            return LedgerResult("denied", "fixture_complete_entry_required")
        cumulative = Decimal(0)
        for entry in fills:
            entry.validate_for(intent)
            if (
                entry.fill_price != fills[0].fill_price
                or entry.fill_quantity is None
                or entry.cumulative_quantity != cumulative + entry.fill_quantity
            ):
                return LedgerResult("denied", "fixture_mixed_or_noncontiguous_entry_fills")
            entry_row = db.execute(
                "SELECT payload FROM broker_events WHERE account=? AND intent=? AND event=?",
                (key, intent_id, "broker:" + str(entry.broker_event_id)),
            ).fetchone()
            if entry_row is None or entry_row[0] != canonical_bytes(entry):
                return LedgerResult("denied", "fixture_entry_not_reconciled")
            cumulative = entry.cumulative_quantity
        if cumulative != intent.quantity:
            return LedgerResult("denied", "fixture_complete_entry_required")
        entry_identity = (
            record_digest(fills[0])
            if len(fills) == 1
            else sha256(b"".join(bytes.fromhex(record_digest(item)) for item in fills)).hexdigest()
        )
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
            baseline_checkpoint=record_digest(checkpoint),
            close_fill=record_digest(fill),
            resolution=record_digest(exit_record.resolution),
            entry_fill=entry_identity,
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
            current = ledger._held(db, peer[0])
            if current is None or current[1] in {
                "cleared",
                "fixture_settlement_reconciliation_required",
            }:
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


def publish_equity(
    ledger: GuardianLedger, account: AccountIdentity, event_digest: str
) -> LedgerResult:
    """Publish one flat-account settlement via the canonical checkpoint authority.

    The settlement fence remains in place after this operation. Unsupported
    portfolios, intervening checkpoints and partial positions fail closed.
    """
    if account.environment != "offline":
        return LedgerResult("denied", "fixture_only")
    with ledger._connect() as db:
        db.execute("BEGIN")
        if not _enabled(db, ledger):
            return LedgerResult("denied", "disposable_fixture_not_enabled")
        key = _account_key(account)
        row = db.execute(
            "SELECT payload FROM fixture_settlement_events WHERE account=? AND digest=?",
            (key, event_digest),
        ).fetchone()
        if row is None:
            return LedgerResult("denied", "fixture_settlement_missing")
        settlement = verified_contract(FixtureSettlement, row[0], event_digest)
        checkpoint = ledger._read_checkpoint(db, key)
        if checkpoint is None:
            return LedgerResult("denied", "fixture_checkpoint_unavailable")
        existing = db.execute(
            "SELECT digest FROM integration_events WHERE account=? AND event_id=?",
            (key, settlement.event_id),
        ).fetchone()
        if existing:
            baseline = get(db, settlement.baseline_checkpoint, Checkpoint)
            published = get(db, existing[0], EquityEvent)
            mark = published.observation if published is not None else None
            old = baseline.latest.observation if baseline is not None else None
            verified = (
                old is not None
                and baseline is not None
                and mark is not None
                and published is not None
                and old.gross_balance is not None
                and old.fees is not None
                and published.event_id == settlement.event_id
                and published.predecessor == record_digest(baseline.latest)
                and mark.sequence == old.sequence + 1
                and mark.scope == old.scope
                and mark.currency == old.currency
                and mark.gross_balance
                == old.gross_balance + settlement.realized_pnl + settlement.commission
                and mark.fees == old.fees + settlement.commission
                and mark.floating_pnl == 0
                and mark.cash_flow == 0
            )
            if verified and published is not None:
                successors = db.execute(
                    "SELECT digest FROM integration_events WHERE account=? AND sequence>? "
                    "AND sequence<=? ORDER BY sequence LIMIT 4097",
                    (key, published.observation.sequence, checkpoint.latest.observation.sequence),
                ).fetchall()
                if len(successors) > 4096:
                    verified = False
                current = published
                for successor in successors:
                    next_event = get(db, successor[0], EquityEvent)
                    if (
                        next_event is None
                        or next_event.predecessor != record_digest(current)
                        or next_event.observation.sequence != current.observation.sequence + 1
                    ):
                        verified = False
                        break
                    current = next_event
                verified = verified and record_digest(current) == checkpoint.event_digest
            return LedgerResult(
                "replayed" if verified else "denied",
                "fixture_equity_already_published"
                if verified
                else "fixture_equity_successor_unverified",
            )
        previous = checkpoint.latest.observation
        now = utc_datetime(ledger._clock.now_utc())
        enrollment = ledger._enrollment(db, key, now)
        exposure = (
            paired_exposure(db, key, enrollment, checkpoint.latest.session, now)
            if enrollment is not None
            else None
        )
        if (
            settlement.remaining_quantity != 0
            or checkpoint.latched
            or record_digest(checkpoint) != settlement.baseline_checkpoint
            or previous.gross_balance is None
            or previous.fees is None
            or previous.floating_pnl is None
            or previous.cash_flow is None
            or exposure is None
            or exposure.members
            or not settlement.at <= exposure.as_of <= now
            or db.execute(
                "SELECT count(*) FROM accounts WHERE portfolio_id=?", (settlement.portfolio,)
            ).fetchone()[0]
            != 1
            or db.execute(
                "SELECT count(*) FROM reservations WHERE account=? AND (reserved<>'0' OR committed<>'0')",
                (key,),
            ).fetchone()[0]
            != 0
            or db.execute(
                """SELECT count(*) FROM fixture_settlement_events e WHERE e.account=?
                AND e.digest<>? AND NOT EXISTS (SELECT 1 FROM fixture_settlement_publications p
                WHERE p.account=e.account AND p.settlement=e.digest)""",
                (key, event_digest),
            ).fetchone()[0]
            != 0
        ):
            return LedgerResult("denied", "fixture_equity_scope_or_baseline")
        if now < settlement.at:
            return LedgerResult("denied", "fixture_equity_time")
        equity_event = EquityEvent(
            schema_version=1,
            feed=ledger.trust.checkpoint_actor,
            session=checkpoint.latest.session,
            event_id=settlement.event_id,
            observation=EquityPoint(
                schema_version=1,
                sequence=previous.sequence + 1,
                scope=previous.scope,
                currency=previous.currency,
                event_at=now,
                received_at=now,
                gross_balance=previous.gross_balance
                + settlement.realized_pnl
                + settlement.commission,
                fees=previous.fees + settlement.commission,
                floating_pnl=Decimal(0),
                cash_flow=Decimal(0),
            ),
            predecessor=record_digest(checkpoint.latest),
            boundary_at=None,
            boundary_id=None,
        )
        expected_versions = versions(db, key, settlement.portfolio)
        assert exposure is not None
        expected_before = exposure.expires_at
    # The existing authority rechecks sequence, enrollment and policy transactionally.
    return ledger._append_equity(
        equity_event, expected_versions=expected_versions, expected_before=expected_before
    )


def recover_accounting(
    ledger: GuardianLedger, account: AccountIdentity, alias: str
) -> PayoutAccountant:
    """Rebuild a fresh accountant from committed test-only settlement events."""
    accountant = PayoutAccountant()
    with ledger._connect() as db:
        if not _enabled(db, ledger):
            raise ValueError("disposable fixture not enabled")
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


def prepare_clearance(
    ledger: GuardianLedger, account: AccountIdentity, settlement_digest: str
) -> LedgerResult:
    """Fence a single flat fixture account to exact verified settlement state."""
    if type(ledger) is not GuardianLedger or account.environment != "offline":
        return LedgerResult("denied", "fixture_only")

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guard(db)
        if not _enabled(db, ledger):
            return LedgerResult("denied", "disposable_fixture_not_enabled")
        key = _account_key(account)
        now = utc_datetime(ledger._clock.now_utc())
        row = db.execute(
            "SELECT payload FROM fixture_settlement_events WHERE account=? AND digest=?",
            (key, settlement_digest),
        ).fetchone()
        if row is None:
            return LedgerResult("denied", "fixture_settlement_missing")
        settlement = verified_contract(FixtureSettlement, row[0], settlement_digest)
        checkpoint = ledger._read_checkpoint(db, key)
        baseline = get(db, settlement.baseline_checkpoint, Checkpoint)
        rows = ledger._budget_rows(db, key)
        enrollment = ledger._enrollment(db, key, now)
        hold = ledger._held(db, key)
        guardian = ledger._get_guardian_state(db, key)
        if (
            checkpoint is None
            or baseline is None
            or rows is None
            or enrollment is None
            or hold is None
            or hold[1] != "fixture_settlement_reconciliation_required"
            or guardian is None
            or guardian.mode in {"kill", "breach"}
            or checkpoint.latched
            or settlement.remaining_quantity != 0
            or rows[0]["portfolio_id"] != settlement.portfolio
            or any(
                exact_decimal(row[name]) != 0 for row in rows for name in ("reserved", "committed")
            )
            or db.execute(
                "SELECT count(*) FROM accounts WHERE portfolio_id=?", (settlement.portfolio,)
            ).fetchone()[0]
            != 1
            or db.execute(
                """SELECT count(*) FROM fixture_settlement_events e WHERE e.account=?
                AND e.digest<>? AND NOT EXISTS (SELECT 1 FROM fixture_settlement_publications p
                WHERE p.account=e.account AND p.settlement=e.digest)""",
                (key, settlement_digest),
            ).fetchone()[0]
            != 0
        ):
            return LedgerResult("denied", "fixture_clearance_state_unavailable")
        previous, mark = baseline.latest.observation, checkpoint.latest.observation
        if (
            previous.gross_balance is None
            or previous.fees is None
            or checkpoint.latest.event_id != settlement.event_id
            or checkpoint.latest.predecessor != record_digest(baseline.latest)
            or mark.gross_balance
            != previous.gross_balance + settlement.realized_pnl + settlement.commission
            or mark.fees != previous.fees + settlement.commission
            or mark.floating_pnl != 0
            or mark.cash_flow != 0
        ):
            return LedgerResult("denied", "fixture_clearance_equity_mismatch")
        exposure = paired_exposure(db, key, enrollment, checkpoint.latest.session, now)
        if exposure is None or exposure.as_of != mark.event_at or exposure.members:
            return LedgerResult("denied", "fixture_clearance_exposure_unavailable")
        if db.execute(
            "SELECT 1 FROM guardian_protective WHERE account=? AND status NOT IN ('reconciled','expired') LIMIT 1",
            (key,),
        ).fetchone():
            return LedgerResult("denied", "fixture_protective_effect_pending")
        values = (
            key,
            settlement_digest,
            record_digest(checkpoint),
            *exposure.digests,
            record_digest(guardian),
            rows[0]["reserved"],
            rows[0]["committed"],
            settlement.portfolio,
            rows[1]["reserved"],
            rows[1]["committed"],
            *versions(db, key, settlement.portfolio),
        )
        prior = db.execute(
            "SELECT * FROM fixture_settlement_clearance WHERE account=?", (key,)
        ).fetchone()
        if prior is not None:
            if tuple(prior) == values:
                return LedgerResult("replayed", "fixture_clearance_exists")
            if (
                prior["settlement"] != settlement_digest
                and db.execute(
                    "SELECT 1 FROM fixture_settlement_publications WHERE account=? AND settlement=?",
                    (key, prior["settlement"]),
                ).fetchone()
                is None
            ):
                return LedgerResult("conflict", "fixture_clearance_settlement_changed")
            db.execute("DELETE FROM fixture_settlement_clearance WHERE account=?", (key,))
        db.execute(
            "INSERT INTO fixture_settlement_clearance VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", values
        )
        return LedgerResult("committed", "fixture_clearance_prepared")

    return ledger._write(write)


class FixtureSettlementRuntime:
    """Drive bounded publication using independently supplied fixture feed and review actors."""

    def __init__(
        self,
        ledger: GuardianLedger,
        scope: PolicyScope,
        proposer: str,
        refresh_exposure: Callable[[], None],
        review: Callable[[HoldReset], ReviewApproval],
    ) -> None:
        self.ledger, self.scope, self.proposer = ledger, scope, proposer
        self.refresh_exposure, self.review = refresh_exposure, review

    def advance(self, digest: str) -> LedgerResult:
        account = self.scope.binding.account
        hold = self.ledger.hold(self.scope)
        if hold is None:
            return LedgerResult("denied", "fixture_settlement_hold_missing")
        if hold[1] == "cleared":
            result = publish_equity(self.ledger, account, digest)
            return (
                LedgerResult("replayed", "fixture_publication_completed")
                if result.status == "replayed"
                else result
            )
        if hold[1] != "fixture_settlement_reconciliation_required":
            return LedgerResult("denied", "fixture_unrelated_hold")
        self.refresh_exposure()
        result = publish_equity(self.ledger, account, digest)
        if result.status not in {"committed", "replayed"} or (
            result.status == "committed" and result.reason != "checkpoint_updated"
        ):
            return result
        self.refresh_exposure()
        clearance = prepare_clearance(self.ledger, account, digest)
        if clearance.status not in {"committed", "replayed"}:
            return clearance
        checkpoint = self.ledger.checkpoint(self.scope)
        hold = self.ledger.hold(self.scope)
        if (
            checkpoint is None
            or hold is None
            or hold[1] != "fixture_settlement_reconciliation_required"
        ):
            return LedgerResult("denied", "fixture_clearance_changed")
        with self.ledger._connect() as db:
            enrollment = self.ledger._enrollment(
                db, _account_key(account), utc_datetime(self.ledger._clock.now_utc())
            )
        if enrollment is None:
            return LedgerResult("denied", "fixture_enrollment_unavailable")
        action = HoldReset(
            schema_version=1,
            enrollment_digest=record_digest(enrollment),
            checkpoint_digest=record_digest(checkpoint),
            previous_hold_digest=hold[0],
            reason="fixture-settlement-reconciled",
        )
        return self.ledger.review_reset(self.scope, action, self.review(action), self.proposer)
