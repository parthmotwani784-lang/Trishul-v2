"""Single-host SQLite candidate. All operations are local and offline."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from typing import Literal

from ..contracts.execution import ExecutionReport, OrderIntent, RiskReservation
from ..contracts.identity import AccountIdentity
from ..contracts.risk import BudgetConfig, RiskRequest
from ..contracts.types import canonical_bytes, decode_contract, exact_decimal, utc_datetime
from ..ports.clock import Clock
from .authorization import authorize
from .ledger_schema import APPLICATION_ID, SCHEMA, SCHEMA_VERSION
from .sizing import MONEY_SCALE, money_from_units

Outcome = Literal["committed", "replayed", "conflict", "denied", "busy", "unknown", "absent"]


@dataclass(frozen=True, slots=True)
class LedgerResult:
    status: Outcome
    reason: str
    intent: OrderIntent | None = None


@dataclass(frozen=True, slots=True)
class Exposure:
    reserved: Decimal
    committed: Decimal

    def __post_init__(self) -> None:
        if min(self.reserved, self.committed) < 0:
            raise ValueError("Negative ledger exposure")

    @property
    def total(self) -> Decimal:
        with localcontext(Context(prec=512)):
            return self.reserved + self.committed


class UnsupportedLedger(ValueError):
    pass


def _account_key(account: AccountIdentity) -> str:
    return sha256(canonical_bytes(account)).hexdigest()


def _wire(value: Decimal) -> str:
    return format(exact_decimal(value), "f")


def _exposure(row: sqlite3.Row) -> Exposure:
    return Exposure(exact_decimal(row["reserved"]), exact_decimal(row["committed"]))


def _commit(db: sqlite3.Connection) -> None:
    db.execute("COMMIT")


class CandidateLedger:
    def __init__(self, path: Path, clock: Clock, *, busy_ms: int = 200) -> None:
        if type(busy_ms) is not int or not 0 <= busy_ms <= 5000:
            raise ValueError("Use a bounded SQLite wait in milliseconds")
        self._uri = path.resolve().as_uri()
        self._clock = clock
        self._busy_ms = busy_ms

    @contextmanager
    def _connect(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        mode = "rwc" if create else "rw"
        with closing(
            sqlite3.connect(
                f"{self._uri}?mode={mode}", uri=True, autocommit=True, timeout=self._busy_ms / 1000
            )
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("PRAGMA synchronous = EXTRA")
            if (
                db.execute("PRAGMA journal_mode").fetchone()[0] != "delete"
                or db.execute("PRAGMA synchronous").fetchone()[0] != 3
                or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1
            ):
                raise UnsupportedLedger(
                    "Expected local DELETE journal, EXTRA sync and foreign keys"
                )
            yield db

    @staticmethod
    def _version(db: sqlite3.Connection) -> tuple[int, int]:
        return (
            int(db.execute("PRAGMA application_id").fetchone()[0]),
            int(db.execute("PRAGMA user_version").fetchone()[0]),
        )

    @classmethod
    def _check(cls, db: sqlite3.Connection) -> None:
        if cls._version(db) != (APPLICATION_ID, SCHEMA_VERSION):
            raise UnsupportedLedger("Unsupported ledger identity or schema version")

    def initialize(self) -> None:
        """Create only an empty candidate file. Existing formats are never upgraded."""
        with self._connect(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            if self._version(db) == (0, 0):
                if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone() is not None:
                    raise UnsupportedLedger("Refusing to adopt a nonempty database")
                for statement in SCHEMA:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._check(db)
            _commit(db)

    def _write(self, operation: Callable[[sqlite3.Connection], LedgerResult]) -> LedgerResult:
        committing = False
        try:
            with self._connect() as db, localcontext(Context(prec=512)):
                db.execute("BEGIN IMMEDIATE")
                self._check(db)
                result = operation(db)
                committing = True
                _commit(db)
                return result
        except sqlite3.Error as error:
            code = getattr(error, "sqlite_errorcode", 0) & 255
            if not committing and code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                return LedgerResult("busy", "write_contention")
            return LedgerResult("unknown", "reconcile_storage")
        except ValueError, OverflowError:
            return LedgerResult("unknown", "invalid_storage_or_clock")

    def register(self, config: BudgetConfig) -> LedgerResult:
        """Pin one offline account and portfolio configuration, with no reset path."""
        try:
            config = BudgetConfig.model_validate(config)
        except ValueError:
            return LedgerResult("denied", "invalid_config")
        if config.session.account.environment != "offline":
            return LedgerResult("denied", "offline_only")
        account = _account_key(config.session.account)
        payload = canonical_bytes(config)

        def write(db: sqlite3.Connection) -> LedgerResult:
            previous = db.execute("SELECT config FROM accounts WHERE id = ?", (account,)).fetchone()
            if previous is not None:
                if previous["config"] == payload:
                    return LedgerResult("replayed", "same_config")
                return LedgerResult("conflict", "account_already_pinned")
            portfolio = db.execute(
                "SELECT revision, currency, ceiling FROM portfolios WHERE id = ?",
                (config.portfolio_id,),
            ).fetchone()
            expected = (config.portfolio_revision, config.currency, _wire(config.portfolio_limit))
            if portfolio is None:
                db.execute(
                    "INSERT INTO portfolios VALUES (?, ?, ?, ?, '0', '0')",
                    (config.portfolio_id, *expected),
                )
            elif tuple(portfolio) != expected:
                return LedgerResult("conflict", "portfolio_already_pinned")
            db.execute(
                "INSERT INTO accounts VALUES (?, ?, ?, '0', '0')",
                (account, payload, config.portfolio_id),
            )
            return LedgerResult("committed", "config_pinned")

        return self._write(write)

    @staticmethod
    def _budget_rows(db: sqlite3.Connection, key: str) -> tuple[sqlite3.Row, sqlite3.Row] | None:
        account = db.execute("SELECT * FROM accounts WHERE id = ?", (key,)).fetchone()
        if account is None:
            return None
        portfolio = db.execute(
            "SELECT * FROM portfolios WHERE id = ?", (account["portfolio_id"],)
        ).fetchone()
        if portfolio is None:
            raise ValueError("Ledger budget reference is missing")
        return account, portfolio

    @staticmethod
    def _adjust_totals(
        db: sqlite3.Connection,
        account: sqlite3.Row,
        portfolio: sqlite3.Row,
        reserved_delta: Decimal,
        committed_delta: Decimal,
    ) -> None:
        for statement, row in (
            ("UPDATE accounts SET reserved = ?, committed = ? WHERE id = ?", account),
            ("UPDATE portfolios SET reserved = ?, committed = ? WHERE id = ?", portfolio),
        ):
            balance = _exposure(row)
            reserved = balance.reserved + reserved_delta
            committed = balance.committed + committed_delta
            checked = Exposure(reserved, committed)
            db.execute(statement, (_wire(checked.reserved), _wire(checked.committed), row["id"]))

    @staticmethod
    def _related_intent(db: sqlite3.Connection, key: str, intent_id: str) -> OrderIntent:
        row = db.execute(
            "SELECT payload FROM intents WHERE account = ? AND id = ?", (key, intent_id)
        ).fetchone()
        if row is None:
            raise ValueError("Ledger intent is missing")
        return decode_contract(OrderIntent, row["payload"])

    @staticmethod
    def _stored_digest(db: sqlite3.Connection, key: str, intent_id: str) -> str | None:
        row = db.execute(
            "SELECT request_digest FROM reservations WHERE account = ? AND intent = ?",
            (key, intent_id),
        ).fetchone()
        return str(row["request_digest"]) if row is not None else None

    def reserve(self, request: RiskRequest) -> LedgerResult:
        try:
            request = RiskRequest.model_validate(request)
            payload = canonical_bytes(request)
        except ValueError:
            return LedgerResult("denied", "invalid_request")
        key = _account_key(request.session.account)
        intent_id = request.intent_id
        digest = sha256(payload).hexdigest()

        def write(db: sqlite3.Connection) -> LedgerResult:
            previous = self._stored_digest(db, key, intent_id)
            if previous is not None:
                if previous == digest:
                    return LedgerResult(
                        "replayed", "same_request", self._related_intent(db, key, intent_id)
                    )
                db.execute(
                    "INSERT OR IGNORE INTO conflicts VALUES (?, 'intent', ?, ?)",
                    (key, intent_id, digest),
                )
                return LedgerResult("conflict", "intent_payload_changed")
            rows = self._budget_rows(db, key)
            if rows is None:
                return LedgerResult("denied", "unregistered_account")
            account, portfolio = rows
            if (
                db.execute(
                    "SELECT 1 FROM reservations WHERE account = ? AND status = 'unknown' LIMIT 1",
                    (key,),
                ).fetchone()
                is not None
            ):
                return LedgerResult("denied", "unresolved_ack")
            budget = decode_contract(BudgetConfig, account["config"])
            at = utc_datetime(self._clock.now_utc())
            result = authorize(
                request, budget, _exposure(account).total, _exposure(portfolio).total, at
            )
            commit = result.commit
            if commit is None:
                return LedgerResult("denied", result.reason)
            intent = commit.intent
            if not at <= utc_datetime(self._clock.now_utc()) < intent.expires_at:
                return LedgerResult("denied", "stale_evidence")
            amount = commit.reservation.reserved_amount
            db.execute(
                """INSERT INTO reservations VALUES (?, ?, ?, ?, ?, ?, ?, '0', '0',
                    'reserved', NULL, NULL)""",
                (
                    key,
                    intent_id,
                    digest,
                    payload,
                    canonical_bytes(commit.decision),
                    canonical_bytes(commit.reservation),
                    _wire(amount),
                ),
            )
            db.execute(
                "INSERT INTO intents VALUES (?, ?, ?)", (key, intent_id, canonical_bytes(intent))
            )
            db.execute(
                "INSERT INTO outbox VALUES (?, ?, ?, ?)",
                (commit.outbox.event_id, key, intent_id, canonical_bytes(commit.outbox)),
            )
            self._adjust_totals(db, account, portfolio, amount, Decimal(0))
            return LedgerResult("committed", "reserved", intent)

        return self._write(write)

    def reconcile(self, request: RiskRequest) -> LedgerResult:
        """Read the durable outcome after uncertainty using the original request."""
        try:
            request = RiskRequest.model_validate(request)
            digest = sha256(canonical_bytes(request)).hexdigest()
        except ValueError:
            return LedgerResult("denied", "invalid_request")
        key = _account_key(request.session.account)
        try:
            with self._connect() as db:
                db.execute("BEGIN")
                self._check(db)
                previous = self._stored_digest(db, key, request.intent_id)
                if previous is None:
                    return LedgerResult("absent", "no_durable_reservation")
                if previous != digest:
                    return LedgerResult("conflict", "intent_payload_changed")
                return LedgerResult(
                    "replayed",
                    "durable_reservation",
                    self._related_intent(db, key, request.intent_id),
                )
        except sqlite3.Error, ValueError:
            return LedgerResult("unknown", "reconcile_storage")

    def balances(self, account: AccountIdentity) -> tuple[Exposure, Exposure] | None:
        """Read account and portfolio exposure from one database snapshot."""
        try:
            with self._connect() as db:
                db.execute("BEGIN")
                self._check(db)
                rows = self._budget_rows(db, _account_key(account))
                if rows is None:
                    return None
                return _exposure(rows[0]), _exposure(rows[1])
        except sqlite3.Error, ValueError:
            return None

    def apply_report(self, report: ExecutionReport) -> LedgerResult:
        """Reconcile an offline execution observation without any external action."""
        try:
            report = ExecutionReport.model_validate(report)
            key = _account_key(report.session.account)
            if report.session.account.environment != "offline":
                return LedgerResult("denied", "offline_only")
            if report.broker_event_id is None:
                if report.status != "unknown":
                    return LedgerResult("denied", "unconfirmed_event")
                event_key = f"receipt:{report.report_id}"
            else:
                event_key = f"broker:{report.broker_event_id}"
            excluded = {"received_at"}
            if report.broker_event_id is not None:
                excluded.add("report_id")
            stable = report.model_dump(mode="json", exclude=excluded)
            digest = sha256(
                json.dumps(stable, sort_keys=True, separators=(",", ":")).encode("ascii")
            ).hexdigest()
        except ValueError:
            return LedgerResult("denied", "invalid_report")

        def write(db: sqlite3.Connection) -> LedgerResult:
            state = db.execute(
                "SELECT * FROM reservations WHERE account = ? AND intent = ?",
                (key, report.intent_id),
            ).fetchone()
            if state is None:
                return LedgerResult("denied", "unknown_intent")
            intent = self._related_intent(db, key, report.intent_id)
            try:
                report.validate_for(intent)
            except ValueError:
                return LedgerResult("denied", "scope_mismatch")
            previous = db.execute(
                "SELECT digest FROM broker_events WHERE account = ? AND event = ?", (key, event_key)
            ).fetchone()
            if previous is not None:
                if previous["digest"] == digest:
                    return LedgerResult("replayed", "same_report", intent)
                db.execute(
                    "INSERT OR IGNORE INTO conflicts VALUES (?, 'event', ?, ?)",
                    (key, event_key, digest),
                )
                return LedgerResult("conflict", "broker_event_payload_changed")
            if not intent.created_at <= report.received_at <= utc_datetime(self._clock.now_utc()):
                return LedgerResult("denied", "report_time")
            if state["status"] in {"filled", "canceled", "rejected"}:
                return LedgerResult("denied", "terminal_intent")
            event_at = report.event_at
            broker_order = state["broker_order"]
            last_event = state["last_event"]
            before = _exposure(state)
            reserved, committed = before.reserved, before.committed
            filled = exact_decimal(state["filled"])
            if report.status != "unknown":
                if (
                    event_at is None
                    or event_at < intent.created_at
                    or (last_event is not None and event_at < utc_datetime(last_event))
                    or report.broker_order_id is None
                    or (broker_order is not None and report.broker_order_id != broker_order)
                    or report.cumulative_quantity is None
                ):
                    return LedgerResult("denied", "unconfirmed_event")
                last_event = event_at.isoformat()
                broker_order = report.broker_order_id
                if report.status in {"partial_fill", "filled"}:
                    if (
                        report.fill_quantity is None
                        or report.fill_price is None
                        or report.fill_price <= 0
                        or filled + report.fill_quantity != report.cumulative_quantity
                    ):
                        return LedgerResult("denied", "inconsistent_fill")
                    filled = report.cumulative_quantity
                    original = decode_contract(
                        RiskReservation, state["reservation"]
                    ).reserved_amount
                    request = decode_contract(RiskRequest, state["request"])
                    fixed = Fraction(request.sizing.fixed_fee)
                    ratio = Fraction(filled) / Fraction(intent.quantity)
                    filled_share = fixed + (Fraction(original) - fixed) * ratio
                    committed = money_from_units(ceil(filled_share * MONEY_SCALE))
                    reserved = original - committed
                elif report.cumulative_quantity != filled or (
                    report.status == "rejected" and filled != 0
                ):
                    return LedgerResult("denied", "unreconciled_cumulative_fill")
                elif report.status in {"canceled", "rejected"}:
                    reserved = Decimal(0)
            elif report.broker_order_id is not None and broker_order not in {
                None,
                report.broker_order_id,
            }:
                return LedgerResult("denied", "unconfirmed_event")

            rows = self._budget_rows(db, key)
            if rows is None:
                raise ValueError("Missing ledger budget")
            db.execute(
                """UPDATE reservations SET reserved = ?, committed = ?, filled = ?, status = ?,
                    broker_order = ?, last_event = ? WHERE account = ? AND intent = ?""",
                (
                    _wire(reserved),
                    _wire(committed),
                    _wire(filled),
                    report.status,
                    broker_order,
                    last_event,
                    key,
                    report.intent_id,
                ),
            )
            db.execute(
                "INSERT INTO broker_events VALUES (?, ?, ?, ?, ?)",
                (key, event_key, report.intent_id, digest, canonical_bytes(report)),
            )
            self._adjust_totals(db, *rows, reserved - before.reserved, committed - before.committed)
            return LedgerResult("committed", report.status, intent)

        return self._write(write)
