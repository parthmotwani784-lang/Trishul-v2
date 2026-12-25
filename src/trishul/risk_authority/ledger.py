"""Single-host SQLite candidate. All operations are local and offline."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from typing import Literal

from ..contracts.accounts import AccountProfile, LeaseClaim, SessionLease
from ..contracts.execution import (
    BrokerOrderReplacement,
    ExecutionReport,
    OrderIntent,
    RiskReservation,
)
from ..contracts.guardian import GuardianState
from ..contracts.identity import AccountIdentity, SessionIdentity
from ..contracts.policy_integration import AdmissionProof, PolicyAdmission
from ..contracts.risk import BudgetConfig, RiskRequest
from ..contracts.types import (
    canonical_bytes,
    decode_contract,
    exact_decimal,
    utc_datetime,
)
from ..ports.clock import Clock
from .authorization import Authorization, PreparedAdmission, authorize
from .eligibility import allocation_intent_id
from .guardian_store import admission_guard, stamp
from .ledger_schema import (
    APPLICATION_ID,
    EXPOSURE_INTEGRATED_VERSION,
    GUARDIAN_VERSION,
    INTEGRATED_VERSION,
    LEGACY_INTEGRATED_VERSION,
    MANAGED_SCHEMA,
    MANAGED_VERSION,
    ROLLING_SCHEMA,
    ROLLING_TRIGGER_NAMES,
    ROLLING_TRIGGER_REASONS,
    ROLLING_TRIGGER_SQL,
    ROLLING_VERSION,
    SCHEMA,
    SCHEMA_VERSION,
)
from .sizing import MONEY_SCALE, money_from_units

Outcome = Literal["committed", "replayed", "conflict", "denied", "busy", "unknown", "absent"]


@dataclass(frozen=True, slots=True)
class LedgerResult:
    status: Outcome
    reason: str
    intent: OrderIntent | None = None
    lease: SessionLease | None = None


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


class GuardianCommitExpired(Exception):
    pass


def _account_key(account: AccountIdentity) -> str:
    return sha256(canonical_bytes(account)).hexdigest()


def _guardian_state(db: sqlite3.Connection, key: str) -> GuardianState | None:
    row = db.execute("SELECT digest FROM guardian_state WHERE account=?", (key,)).fetchone()
    if row is None:
        return None
    return decode_contract(GuardianState, row[0])


def _wire(value: Decimal) -> str:
    return format(exact_decimal(value), "f")


def _exposure(row: sqlite3.Row) -> Exposure:
    return Exposure(exact_decimal(row["reserved"]), exact_decimal(row["committed"]))


def _filled_liability(state: sqlite3.Row, filled: Decimal, quantity: Decimal) -> Decimal:
    if filled == 0:
        return Decimal(0)
    original = decode_contract(RiskReservation, state["reservation"]).reserved_amount
    request = decode_contract(RiskRequest, state["request"])
    fixed = Fraction(request.sizing.fixed_fee)
    filled_share = fixed + (Fraction(original) - fixed) * Fraction(filled) / Fraction(quantity)
    return money_from_units(ceil(filled_share * MONEY_SCALE))


def _commit(db: sqlite3.Connection) -> None:
    db.execute("COMMIT")


class CandidateLedger:
    _guardian_required = False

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
        identity, version = cls._version(db)
        if identity == APPLICATION_ID and version == SCHEMA_VERSION:
            return
        if identity == APPLICATION_ID and version in {
            MANAGED_VERSION,
            LEGACY_INTEGRATED_VERSION,
            EXPOSURE_INTEGRATED_VERSION,
            INTEGRATED_VERSION,
            GUARDIAN_VERSION,
            ROLLING_VERSION,
        }:
            count = db.execute(
                "SELECT count(*) FROM sqlite_schema WHERE type = 'table' AND name IN "
                "('account_profiles', 'session_leases', 'legacy_signals')"
            ).fetchone()[0]
            extra = db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='integration_meta'"
            ).fetchone()
            if count == 3 and (version == MANAGED_VERSION or extra is not None):
                return
        raise UnsupportedLedger("Unsupported ledger identity or schema version")

    @classmethod
    def _managed(cls, db: sqlite3.Connection) -> bool:
        return cls._version(db)[1] in {
            MANAGED_VERSION,
            LEGACY_INTEGRATED_VERSION,
            EXPOSURE_INTEGRATED_VERSION,
            INTEGRATED_VERSION,
            GUARDIAN_VERSION,
        }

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
                # Fail-closed: if rolling version, verify triggers are installed
                # before allowing any admission operation to proceed.
                if self._version(db)[1] == ROLLING_VERSION:
                    _missing = [
                        name
                        for name in ROLLING_TRIGGER_NAMES
                        if db.execute(
                            "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name=?",
                            (name,),
                        ).fetchone()
                        is None
                    ]
                    if _missing:
                        return LedgerResult(
                            "denied", f"rolling_triggers_missing:{','.join(_missing)}"
                        )
                result = operation(db)
                committing = True
                _commit(db)
                return result
        except GuardianCommitExpired:
            return LedgerResult("denied", "guardian_expired_at_commit")
        except sqlite3.IntegrityError as error:
            # SQLite trigger RAISE(ABORT, 'reason') raises IntegrityError with reason in message.
            # Python 3.11+ sets sqlite_errorcode/sqlite_errorname on SQLite-originated exceptions.
            # Known experimental rolling triggers from install_rolling_capacity():
            ROLLING_TRIGGERS = {
                "rolling_clock_missing",
                "rolling_account_occupied",
                "rolling_occupancy_cap",
                "rolling_claim_state",
                "rolling_signal_conflict",
                "rolling_signal_limit",
                "rolling_claim_required",
                "rolling_reservation_identity_immutable",
            }
            msg = str(error)
            import re
            match = re.search(r"rolling_[a-z_]+", msg)
            if (
                not committing
                and match
                and match.group(0) in ROLLING_TRIGGERS
                and getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_TRIGGER
            ):
                # Pre-commit trigger failure exits the uncommitted connection.
                # Closing that connection rolls back earlier uncommitted writes.
                return LedgerResult("denied", match.group(0))
            # Unrelated integrity error or unknown trigger: commit status ambiguous.
            return LedgerResult("unknown", "reconcile_storage")
        except sqlite3.Error as error:
            code = getattr(error, "sqlite_errorcode", 0) & 255
            if not committing and code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                return LedgerResult("busy", "write_contention")
            return LedgerResult("unknown", "reconcile_storage")
        except (ValueError, OverflowError):
            return LedgerResult("unknown", "invalid_storage_or_clock")

    def _write_batch(
        self, operation: Callable[[sqlite3.Connection], list[LedgerResult]]
    ) -> list[LedgerResult]:
        committing = False
        results: list[LedgerResult] = []
        try:
            with self._connect() as db, localcontext(Context(prec=512)):
                db.execute("BEGIN IMMEDIATE")
                self._check(db)
                # Fail-closed: if rolling version, verify triggers are installed
                # before allowing any admission operation to proceed.
                if self._version(db)[1] == ROLLING_VERSION:
                    _missing = [
                        name
                        for name in ROLLING_TRIGGER_NAMES
                        if db.execute(
                            "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name=?",
                            (name,),
                        ).fetchone()
                        is None
                    ]
                    if _missing:
                        return [
                            LedgerResult(
                                "denied", f"rolling_triggers_missing:{','.join(_missing)}"
                            )
                        ] * (len(results) if results else 1)
                results = operation(db)
                committing = True
                _commit(db)
                return results
        except GuardianCommitExpired:
            return (
                [LedgerResult("denied", "guardian_expired_at_commit")] * len(results)
                if results
                else [LedgerResult("denied", "guardian_expired_at_commit")]
            )
        except sqlite3.IntegrityError as error:
            # SQLite trigger RAISE(ABORT, 'reason') raises IntegrityError with reason in message.
            # Python 3.11+ sets sqlite_errorcode/sqlite_errorname on SQLite-originated exceptions.
            # Known experimental rolling triggers from install_rolling_capacity():
            ROLLING_TRIGGERS = {
                "rolling_clock_missing",
                "rolling_account_occupied",
                "rolling_occupancy_cap",
                "rolling_claim_state",
                "rolling_signal_conflict",
                "rolling_signal_limit",
                "rolling_claim_required",
                "rolling_reservation_identity_immutable",
            }
            msg = str(error)
            import re
            match = re.search(r"rolling_[a-z_]+", msg)
            if (
                not committing
                and match
                and match.group(0) in ROLLING_TRIGGERS
                and getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_TRIGGER
            ):
                # Pre-commit trigger failure exits the uncommitted connection.
                # Closing that connection rolls back earlier uncommitted writes.
                reason = match.group(0)
                return [LedgerResult("denied", reason)] * (len(results) if results else 1)
            # Unrelated integrity error or unknown trigger: commit status ambiguous.
            return (
                [LedgerResult("unknown", "reconcile_storage")] * len(results)
                if results
                else [LedgerResult("unknown", "reconcile_storage")]
            )
        except sqlite3.Error as error:
            if "guardian_expired" in str(error):
                return (
                    [LedgerResult("denied", "policy_batch_expired")] * len(results)
                    if results
                    else [LedgerResult("denied", "policy_batch_expired")]
                )
            if "batch_reservation_failed" in str(error):
                return (
                    [LedgerResult("denied", "batch_reservation_failed")] * len(results)
                    if results
                    else [LedgerResult("denied", "batch_reservation_failed")]
                )
            if "batch_validation_failed" in str(error):
                return (
                    [LedgerResult("denied", "batch_validation_failed")] * len(results)
                    if results
                    else [LedgerResult("denied", "batch_validation_failed")]
                )
            return (
                [LedgerResult("unknown", "batch_runtime_error")] * len(results)
                if results
                else [LedgerResult("unknown", "batch_runtime_error")]
            )
        except sqlite3.Error as error:
            code = getattr(error, "sqlite_errorcode", 0) & 255
            if not committing and code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                return (
                    [LedgerResult("busy", "write_contention")] * len(results)
                    if results
                    else [LedgerResult("busy", "write_contention")]
                )
            return (
                [LedgerResult("unknown", "reconcile_storage")] * len(results)
                if results
                else [LedgerResult("unknown", "reconcile_storage")]
            )
        except ValueError, OverflowError:
            return (
                [LedgerResult("unknown", "invalid_storage_or_clock")] * len(results)
                if results
                else [LedgerResult("unknown", "invalid_storage_or_clock")]
            )

    def enable_account_management(self) -> LedgerResult:
        """Upgrade a stopped candidate ledger in one additive transaction."""

        def write(db: sqlite3.Connection) -> LedgerResult:
            if self._managed(db):
                return LedgerResult("replayed", "managed_schema_present")
            for statement in MANAGED_SCHEMA:
                db.execute(statement)
            for row in db.execute("SELECT account, intent, request, status FROM reservations"):
                request = decode_contract(RiskRequest, row["request"])
                db.execute(
                    "INSERT OR IGNORE INTO legacy_signals VALUES (?, ?)",
                    (row["account"], request.signal.signal_id),
                )
                if row["status"] == "unknown":
                    continue
                reports = self._reports(db, row["account"], row["intent"])
                receipt = max(
                    (report.received_at for report in reports if report.status == "unknown"),
                    default=None,
                )
                if receipt is not None and not any(
                    report.status != "unknown"
                    and report.event_at is not None
                    and report.event_at > receipt
                    for report in reports
                ):
                    db.execute(
                        "INSERT OR IGNORE INTO conflicts VALUES (?, 'legacy_ack', ?, ?)",
                        (row["account"], row["intent"], sha256(row["request"]).hexdigest()),
                    )
            db.execute(f"PRAGMA user_version = {MANAGED_VERSION}")
            return LedgerResult("committed", "managed_schema_enabled")

        return self._write(write)

    @staticmethod
    def _profile(db: sqlite3.Connection, account: str) -> AccountProfile | None:
        row = db.execute(
            "SELECT payload FROM account_profiles WHERE account = ? ORDER BY revision DESC LIMIT 1",
            (account,),
        ).fetchone()
        return None if row is None else decode_contract(AccountProfile, row[0])

    @staticmethod
    def _lease(db: sqlite3.Connection, account: str) -> tuple[SessionLease, bool] | None:
        row = db.execute(
            "SELECT payload, revoked_at FROM session_leases WHERE account = ? ORDER BY fence DESC LIMIT 1",
            (account,),
        ).fetchone()
        if row is None:
            return None
        return decode_contract(SessionLease, row["payload"]), row["revoked_at"] is not None

    def register_profile(self, profile: AccountProfile) -> LedgerResult:
        try:
            profile = AccountProfile.model_validate(profile)
            key = _account_key(profile.account)
            payload = canonical_bytes(profile)
        except ValueError:
            return LedgerResult("denied", "invalid_profile")

        def write(db: sqlite3.Connection) -> LedgerResult:
            if not self._managed(db):
                return LedgerResult("denied", "managed_schema_required")
            prior = self._profile(db, key)
            if prior is not None and profile.revision <= prior.revision:
                if payload == canonical_bytes(prior):
                    return LedgerResult("replayed", "same_profile")
                return LedgerResult("conflict", "profile_revision_not_increasing")
            account = db.execute("SELECT config FROM accounts WHERE id = ?", (key,)).fetchone()
            if account is None:
                seed = SessionIdentity(
                    schema_version=1,
                    account=profile.account,
                    session_id="registry-seed",
                    fencing_token=1,
                )
                created = self._register_config(db, profile.budget_for(seed))
                if created.status != "committed":
                    return created
            else:
                config = decode_contract(BudgetConfig, account["config"])
                if profile.budget_for(config.session) != config:
                    return LedgerResult("conflict", "budget_or_rule_change_requires_review")
            if prior is not None and profile.firm_scope != prior.firm_scope:
                return LedgerResult("conflict", "firm_scope_change_requires_review")
            now = utc_datetime(self._clock.now_utc())
            db.execute(
                "UPDATE session_leases SET revoked_at = ? WHERE account = ? AND revoked_at IS NULL",
                (now.isoformat(), key),
            )
            db.execute(
                "INSERT INTO account_profiles VALUES (?, ?, ?)", (key, profile.revision, payload)
            )
            return LedgerResult("committed", "profile_pinned")

        return self._write(write)

    def claim_lease(self, claim: LeaseClaim) -> LedgerResult:
        try:
            claim = LeaseClaim.model_validate(claim)
            key = _account_key(claim.account)
        except ValueError:
            return LedgerResult("denied", "invalid_claim")

        def write(db: sqlite3.Connection) -> LedgerResult:
            if not self._managed(db):
                return LedgerResult("denied", "managed_schema_required")
            profile = self._profile(db, key)
            if profile is None or not profile.enabled:
                return LedgerResult("denied", "account_ineligible")
            at = utc_datetime(self._clock.now_utc())
            if at >= claim.expires_at:
                return LedgerResult("denied", "lease_expired")
            current = self._lease(db, key)
            if current is None:
                rows = self._budget_rows(db, key)
                if rows is None:
                    raise ValueError("Missing managed account budget")
                fence = decode_contract(BudgetConfig, rows[0]["config"]).session.fencing_token
            else:
                lease, revoked = current
                fence = lease.session.fencing_token
                if at < lease.issued_at:
                    return LedgerResult("denied", "clock_regressed")
                if not revoked and at < lease.claim.expires_at:
                    if claim == lease.claim:
                        return LedgerResult("replayed", "same_lease", lease=lease)
                    return LedgerResult("busy", "lease_held")
            if fence >= 9223372036854775807:
                return LedgerResult("denied", "fence_exhausted")
            session = SessionIdentity(
                schema_version=1,
                account=claim.account,
                session_id=claim.session_id,
                fencing_token=fence + 1,
            )
            lease = SessionLease(schema_version=1, claim=claim, session=session, issued_at=at)
            db.execute(
                "INSERT INTO session_leases VALUES (?, ?, ?, NULL)",
                (key, session.fencing_token, canonical_bytes(lease)),
            )
            return LedgerResult("committed", "lease_claimed", lease=lease)

        return self._write(write)

    def revoke_lease(self, lease: SessionLease) -> LedgerResult:
        try:
            lease = SessionLease.model_validate(lease)
            key = _account_key(lease.session.account)
        except ValueError:
            return LedgerResult("denied", "invalid_lease")

        def write(db: sqlite3.Connection) -> LedgerResult:
            if not self._managed(db):
                return LedgerResult("denied", "managed_schema_required")
            current = self._lease(db, key)
            if current is None or current[0] != lease:
                return LedgerResult("denied", "lease_mismatch")
            if current[1]:
                return LedgerResult("replayed", "lease_revoked")
            at = utc_datetime(self._clock.now_utc())
            if at < lease.issued_at:
                return LedgerResult("denied", "clock_regressed")
            db.execute(
                "UPDATE session_leases SET revoked_at = ? WHERE account = ? AND fence = ?",
                (at.isoformat(), key, lease.session.fencing_token),
            )
            return LedgerResult("committed", "lease_revoked")

        return self._write(write)

    def _managed_eligibility(
        self,
        db: sqlite3.Connection,
        key: str,
        request: RiskRequest,
        at: datetime,
    ) -> tuple[SessionLease | None, str]:
        profile = self._profile(db, key)
        if profile is None or not profile.enabled:
            return None, "account_ineligible"
        current = self._lease(db, key)
        if current is None:
            return None, "lease_required"
        lease, revoked = current
        if (
            revoked
            or request.session != lease.session
            or not lease.issued_at <= at < lease.claim.expires_at
        ):
            return None, "stale_fence"
        if (
            request.binding.scope != profile.firm_scope
            or request.binding.rule_digest != profile.rule_digest
            or request.binding.currency != profile.currency
            or request.risk_ceiling > profile.risk_ceiling
            or not any(
                (grant.strategy, grant.instrument_id)
                == (request.signal.strategy, request.signal.instrument_id)
                for grant in profile.grants
            )
        ):
            return None, "registry_scope_mismatch"
        if (
            db.execute(
                "SELECT 1 FROM conflicts WHERE account = ? AND kind IN ('event', 'legacy_ack', 'exposure_conflict') LIMIT 1",
                (key,),
            ).fetchone()
            is not None
        ):
            return None, "unresolved_broker_conflict"
        if (
            db.execute(
                """SELECT 1 FROM conflicts JOIN accounts ON conflicts.account = accounts.id
               WHERE accounts.portfolio_id = ? AND conflicts.kind IN ('legacy_ack', 'exposure_conflict')
               LIMIT 1""",
                (profile.portfolio_id,),
            ).fetchone()
            is not None
        ):
            return None, "unresolved_portfolio_exposure"
        if (
            db.execute(
                """SELECT 1 FROM accounts a JOIN reservations r ON r.account=a.id
                   WHERE a.portfolio_id=? AND r.broker_order IS NOT NULL
                   GROUP BY r.account,r.broker_order HAVING count(*)>1 LIMIT 1""",
                (profile.portfolio_id,),
            ).fetchone()
            is not None
        ):
            return None, "ambiguous_legacy_broker_ownership"
        if (
            db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='broker_ownership'"
            ).fetchone()
            is not None
            and db.execute(
                """SELECT 1 FROM accounts a
                   JOIN broker_ownership b ON b.account=a.id
                   JOIN reservations r ON r.account=b.account
                     AND r.broker_order=b.broker_order_id AND r.intent<>b.intent
                   WHERE a.portfolio_id=? LIMIT 1""",
                (profile.portfolio_id,),
            ).fetchone()
            is not None
        ):
            return None, "ambiguous_legacy_broker_ownership"
        if (
            db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='terminal_exposure_reviews'"
            ).fetchone()
            is not None
            and db.execute(
                """SELECT 1 FROM terminal_exposure_reviews t JOIN accounts a ON a.id=t.account
                   WHERE a.portfolio_id=? LIMIT 1""",
                (profile.portfolio_id,),
            ).fetchone()
            is not None
        ):
            return None, "legacy_terminal_review_requires_reconciliation"
        if (
            db.execute(
                "SELECT 1 FROM legacy_signals WHERE account = ? AND signal = ?",
                (key, request.signal.signal_id),
            ).fetchone()
            is not None
        ):
            return None, "legacy_signal_already_used"
        return lease, "eligible"

    def register(self, config: BudgetConfig) -> LedgerResult:
        """Pin one offline account and portfolio configuration, with no reset path."""
        try:
            config = BudgetConfig.model_validate(config)
        except ValueError:
            return LedgerResult("denied", "invalid_config")
        if config.session.account.environment != "offline":
            return LedgerResult("denied", "offline_only")

        def write(db: sqlite3.Connection) -> LedgerResult:
            if self._managed(db):
                return LedgerResult("denied", "managed_profile_required")
            return self._register_config(db, config)

        return self._write(write)

    @staticmethod
    def _register_config(db: sqlite3.Connection, config: BudgetConfig) -> LedgerResult:
        account = _account_key(config.session.account)
        payload = canonical_bytes(config)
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
        return self._reserve(request, require_managed=False)

    def reserve_managed(self, request: RiskRequest) -> LedgerResult:
        return self._reserve(request, require_managed=True)

    def reserve_policy(self, admission: PolicyAdmission) -> LedgerResult:
        try:
            admission = PolicyAdmission.model_validate(admission)
        except ValueError:
            return LedgerResult("denied", "invalid_policy_admission")
        return self._reserve(admission.request, require_managed=True, admission=admission)

    def _reserve_write(
        self,
        db: sqlite3.Connection,
        request: RiskRequest,
        *,
        require_managed: bool,
        admission: PolicyAdmission | None = None,
        prepared: PreparedAdmission | None = None,
        admission_deadline: datetime | None = None,
        require_preflight: bool = False,
        diagnose_missing: bool = False,
    ) -> LedgerResult:
        # Copy of _reserve logic but using provided db connection
        managed = self._managed(db)
        version = self._version(db)[1]
        if self._guardian_required and version != GUARDIAN_VERSION:
            return LedgerResult("denied", "guardian_schema_required")
        integrated = version in {
            LEGACY_INTEGRATED_VERSION,
            EXPOSURE_INTEGRATED_VERSION,
            INTEGRATED_VERSION,
            GUARDIAN_VERSION,
        }
        if admission is not None and not integrated:
            return LedgerResult("denied", "integrated_schema_required")
        if require_managed and not managed:
            return LedgerResult("denied", "managed_schema_required")
        try:
            request = RiskRequest.model_validate(request)
        except ValueError:
            return LedgerResult("denied", "invalid_request")
        payload = canonical_bytes(request)
        digest = sha256(payload).hexdigest()
        key = _account_key(request.session.account)
        intent_id = request.intent_id
        previous = self._stored_digest(db, key, intent_id)
        if previous is not None:
            if previous == digest:
                if admission is not None:
                    saved = db.execute(
                        "SELECT admission_digest FROM policy_admission_proofs WHERE account=? AND intent=?",
                        (key, intent_id),
                    ).fetchone()
                    if saved is None or saved[0] != sha256(canonical_bytes(admission)).hexdigest():
                        return LedgerResult("conflict", "policy_admission_payload_changed")
                return LedgerResult(
                    "replayed",
                    "same_request",
                    None if managed else self._related_intent(db, key, intent_id),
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
        lease = None
        if managed:
            if request.intent_id != allocation_intent_id(request.signal, request.session.account):
                return LedgerResult("denied", "allocation_id_required")
            lease, reason = self._managed_eligibility(db, key, request, at)
            if lease is None:
                return LedgerResult("denied", reason)
            budget = budget.model_copy(update={"session": lease.session})
        proof = None
        guard = None
        if integrated:
            if admission is None or lease is None:
                return LedgerResult("denied", "policy_admission_required")
            if version == GUARDIAN_VERSION:
                guard, reason = admission_guard(
                    db, key, budget.portfolio_id, request, admission, at
                )
                if guard is None:
                    return LedgerResult("denied", reason)
            checked_preflight = prepared
            if require_preflight and checked_preflight is None and not diagnose_missing:
                return self._preflight_refusal(db, key, "prepared_state_unavailable")
            if (
                checked_preflight is not None
                and guard is not None
                and (checked_preflight.guardian_state != guard.state)
            ):
                return self._preflight_refusal(db, key, "preflight_invalidated")
            result, proof, reason = self._integrated_authorization(
                db,
                key,
                admission,
                budget,
                _exposure(account).total,
                _exposure(portfolio).total,
                at,
                lease,
                prepared,
            )
            if result is None or proof is None:
                return LedgerResult("denied", reason)
            assert result.commit is not None, "integrated authorization must produce a commit"
        else:
            # Non-integrated (legacy) path not supported
            return LedgerResult("denied", "legacy_schema_unsupported")
        # Insert reservation FIRST (proof tables have FK to reservations)
        amount = result.commit.reservation.reserved_amount
        db.execute(
            """INSERT INTO reservations VALUES (?, ?, ?, ?, ?, ?, ?, '0', '0', 'reserved', NULL, NULL)""",
            (
                key,
                intent_id,
                digest,
                payload,
                canonical_bytes(result.commit.decision),
                canonical_bytes(result.commit.reservation),
                _wire(amount),
            ),
        )
        db.execute(
            "INSERT INTO intents VALUES (?, ?, ?)",
            (
                key,
                intent_id,
                canonical_bytes(result.commit.intent),
            ),
        )
        if proof is not None and admission is not None:
            db.execute(
                "INSERT INTO policy_admission_proofs VALUES(?,?,?,?)",
                (
                    key,
                    intent_id,
                    proof.request_digest,
                    canonical_bytes(proof),
                ),
            )
            self._record_internal_exposure(
                db, key, result.commit.intent, result.commit.reservation.reserved_amount, proof
            )
        if guard is not None:
            db.execute(
                "INSERT INTO guardian_admission_proofs VALUES(?,?,?,?)",
                (key, intent_id, guard.state, stamp(guard.expires)),
            )
        return LedgerResult("committed", "reserved", result.commit.intent, lease)

    def _integrated_authorization(
        self,
        db: sqlite3.Connection,
        key: str,
        admission: PolicyAdmission,
        budget: BudgetConfig,
        account_used: Decimal,
        portfolio_used: Decimal,
        at: datetime,
        lease: SessionLease,
        prepared: PreparedAdmission | None = None,
    ) -> tuple[Authorization | None, AdmissionProof | None, str]:
        return None, None, "integrated_authority_unavailable"

    def _preflight_refusal(self, db: sqlite3.Connection, key: str, reason: str) -> LedgerResult:
        return LedgerResult("busy", reason)

    def _reserve(
        self,
        request: RiskRequest,
        *,
        require_managed: bool,
        admission: PolicyAdmission | None = None,
        prepared: PreparedAdmission | None = None,
        admission_deadline: datetime | None = None,
        transaction: sqlite3.Connection | None = None,
        require_preflight: bool = False,
        diagnose_missing: bool = False,
    ) -> LedgerResult:
        records = prepared.records if require_preflight and prepared is not None else None
        if (
            records is not None
            and records.admission is admission
            and request is records.admission.request
        ):
            payload, digest = records.request_bytes, records.request_digest
        else:
            records = None
            try:
                request = RiskRequest.model_validate(request)
                payload = canonical_bytes(request)
            except ValueError:
                return LedgerResult("denied", "invalid_request")
            digest = sha256(payload).hexdigest()
        key = _account_key(request.session.account)
        intent_id = request.intent_id

        def write(db: sqlite3.Connection) -> LedgerResult:
            managed = self._managed(db)
            version = self._version(db)[1]
            if self._guardian_required and version != GUARDIAN_VERSION:
                return LedgerResult("denied", "guardian_schema_required")
            integrated = version in {
                LEGACY_INTEGRATED_VERSION,
                EXPOSURE_INTEGRATED_VERSION,
                INTEGRATED_VERSION,
                GUARDIAN_VERSION,
            }
            if admission is not None and not integrated:
                return LedgerResult("denied", "integrated_schema_required")
            if require_managed and not managed:
                return LedgerResult("denied", "managed_schema_required")
            previous = self._stored_digest(db, key, intent_id)
            if previous is not None:
                if previous == digest:
                    if admission is not None:
                        saved = db.execute(
                            "SELECT admission_digest FROM policy_admission_proofs WHERE account=? AND intent=?",
                            (key, intent_id),
                        ).fetchone()
                        if (
                            saved is None
                            or saved[0] != sha256(canonical_bytes(admission)).hexdigest()
                        ):
                            return LedgerResult("conflict", "policy_admission_payload_changed")
                    return LedgerResult(
                        "replayed",
                        "same_request",
                        None if managed else self._related_intent(db, key, intent_id),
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
            lease = None
            if managed:
                if request.intent_id != allocation_intent_id(
                    request.signal, request.session.account
                ):
                    return LedgerResult("denied", "allocation_id_required")
                lease, reason = self._managed_eligibility(db, key, request, at)
                if lease is None:
                    return LedgerResult("denied", reason)
                budget = budget.model_copy(update={"session": lease.session})
            proof = None
            guard = None
            if integrated:
                if admission is None or lease is None:
                    return LedgerResult("denied", "policy_admission_required")
                if version == GUARDIAN_VERSION:
                    guard, reason = admission_guard(
                        db, key, budget.portfolio_id, request, admission, at
                    )
                    if guard is None:
                        return LedgerResult("denied", reason)
                checked_preflight = prepared
                if require_preflight and checked_preflight is None and not diagnose_missing:
                    return self._preflight_refusal(db, key, "prepared_state_unavailable")
                if (
                    checked_preflight is not None
                    and guard is not None
                    and (checked_preflight.guardian_state != guard.state)
                ):
                    return self._preflight_refusal(db, key, "preflight_invalidated")
                result, proof, reason = self._integrated_authorization(
                    db,
                    key,
                    admission,
                    budget,
                    _exposure(account).total,
                    _exposure(portfolio).total,
                    at,
                    lease,
                    checked_preflight,
                )
                if result is None or proof is None:
                    if reason == "preflight_invalidated":
                        return self._preflight_refusal(db, key, reason)
                    if reason == "reconciliation_pending":
                        return LedgerResult("busy", reason)
                    return LedgerResult("denied", reason)
            else:
                result = authorize(
                    request,
                    budget,
                    _exposure(account).total,
                    _exposure(portfolio).total,
                    at,
                    authority_until=lease.claim.expires_at if lease is not None else None,
                )
            commit = result.commit
            if commit is None:
                return LedgerResult("denied", result.reason)
            if require_preflight and prepared is None and diagnose_missing:
                return LedgerResult("busy", "prepared_state_unavailable")
            intent = commit.intent
            observed = utc_datetime(self._clock.now_utc())
            if admission_deadline is not None and observed >= admission_deadline:
                return LedgerResult("denied", "reconciliation_retry_expired")
            if guard is not None and observed >= guard.expires:
                return LedgerResult("denied", "guardian_expired_at_commit")
            if not at <= observed < intent.expires_at:
                return LedgerResult("denied", "stale_evidence")
            amount = commit.reservation.reserved_amount
            if guard is not None and amount > guard.room:
                return LedgerResult("denied", "guardian_internal_drawdown_buffer")
            db.execute(
                """INSERT INTO reservations VALUES (?, ?, ?, ?, ?, ?, ?, '0', '0',
                    'reserved', NULL, NULL)""",
                (
                    key,
                    intent_id,
                    digest,
                    payload,
                    records.decision if records is not None else canonical_bytes(commit.decision),
                    records.reservation
                    if records is not None
                    else canonical_bytes(commit.reservation),
                    _wire(amount),
                ),
            )
            db.execute(
                "INSERT INTO intents VALUES (?, ?, ?)",
                (
                    key,
                    intent_id,
                    records.intent if records is not None else canonical_bytes(intent),
                ),
            )
            db.execute(
                "INSERT INTO outbox VALUES (?, ?, ?, ?)",
                (
                    commit.outbox.event_id,
                    key,
                    intent_id,
                    records.outbox if records is not None else canonical_bytes(commit.outbox),
                ),
            )
            if proof is not None and admission is not None:
                db.execute(
                    "INSERT INTO policy_admission_proofs VALUES(?,?,?,?)",
                    (
                        key,
                        intent_id,
                        proof.request_digest,
                        records.proof if records is not None else canonical_bytes(proof),
                    ),
                )
                self._record_internal_exposure(db, key, commit.intent, amount, proof)
            if guard is not None:
                db.execute(
                    "INSERT INTO guardian_admission_proofs VALUES(?,?,?,?)",
                    (key, intent_id, guard.state, stamp(guard.expires)),
                )
            self._adjust_totals(db, account, portfolio, amount, Decimal(0))
            if guard is not None:
                final = utc_datetime(self._clock.now_utc())
                if not observed <= final < min(guard.expires, intent.expires_at):
                    raise GuardianCommitExpired
            return LedgerResult("committed", "reserved", intent)

        return self._write(write) if transaction is None else write(transaction)

    def _record_internal_exposure(
        self,
        db: sqlite3.Connection,
        key: str,
        intent: OrderIntent,
        amount: Decimal,
        proof: AdmissionProof,
    ) -> None:
        raise ValueError("Integrated policy ledger required")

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
                    None
                    if self._version(db)[1] == GUARDIAN_VERSION
                    else self._related_intent(db, key, request.intent_id),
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

    @staticmethod
    def _reports(db: sqlite3.Connection, account: str, intent: str) -> tuple[ExecutionReport, ...]:
        return tuple(
            decode_contract(ExecutionReport, row["payload"])
            for row in db.execute(
                "SELECT payload FROM broker_events WHERE account = ? AND intent = ?",
                (account, intent),
            )
        )

    @staticmethod
    def _execution_evidence_schema(db: sqlite3.Connection) -> None:
        db.execute("""
            CREATE TABLE IF NOT EXISTS execution_conflict_evidence (
                account TEXT NOT NULL,
                digest TEXT NOT NULL,
                intent TEXT NOT NULL,
                event TEXT NOT NULL,
                payload BLOB NOT NULL,
                reason TEXT NOT NULL,
                ticket TEXT,
                resolution TEXT,
                PRIMARY KEY (account, digest),
                FOREIGN KEY (account, intent) REFERENCES intents(account, id)
            ) STRICT
        """)

    def _quarantine_report(
        self,
        db: sqlite3.Connection,
        state: sqlite3.Row,
        report: ExecutionReport,
        event_key: str,
        digest: str,
        reason: str,
    ) -> LedgerResult:
        key = state["account"]
        inserted = db.execute(
            """INSERT OR IGNORE INTO execution_conflict_evidence
               VALUES (?, ?, ?, ?, ?, ?, ?, NULL)""",
            (
                key,
                digest,
                report.intent_id,
                event_key,
                canonical_bytes(report),
                reason,
                report.broker_order_id,
            ),
        )
        if inserted.rowcount == 0:
            return LedgerResult("replayed", "same_conflicting_report")
        db.execute(
            "INSERT INTO conflicts VALUES (?, 'exposure_conflict', ?, ?)",
            (key, event_key, digest),
        )
        # Preserve at least the originally authorized liability while quantity is disputed.
        before = _exposure(state)
        original = decode_contract(RiskReservation, state["reservation"]).reserved_amount
        extra = max(Decimal(0), original - before.total)
        if extra:
            rows = self._budget_rows(db, key)
            if rows is None:
                raise ValueError("Missing ledger budget")
            db.execute(
                "UPDATE reservations SET reserved=? WHERE account=? AND intent=?",
                (_wire(before.reserved + extra), key, report.intent_id),
            )
            self._adjust_totals(db, *rows, extra, Decimal(0))
        return LedgerResult(
            "conflict",
            "terminal_exposure_conflict" if reason == "terminal_order_conflict" else reason,
        )

    @staticmethod
    def _broker_ownership_schema(db: sqlite3.Connection) -> None:
        db.execute("""
            CREATE TABLE IF NOT EXISTS broker_order_ownership (
                account TEXT NOT NULL,
                ticket TEXT NOT NULL,
                intent TEXT NOT NULL,
                replaces TEXT,
                evidence BLOB,
                PRIMARY KEY (account, ticket),
                FOREIGN KEY (account, intent) REFERENCES intents(account, id),
                FOREIGN KEY (account, replaces) REFERENCES broker_order_ownership(account, ticket)
            ) STRICT
        """)
        db.execute(
            """CREATE INDEX IF NOT EXISTS reservations_broker_order
               ON reservations(account, broker_order) WHERE broker_order IS NOT NULL"""
        )

    @staticmethod
    def _other_ticket_owner(
        db: sqlite3.Connection,
        key: str,
        ticket: str,
        intent: str,
    ) -> bool:
        if (
            db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='broker_ownership'"
            ).fetchone()
            is not None
            and db.execute(
                "SELECT 1 FROM broker_ownership WHERE account=? AND broker_order_id=? AND intent<>?",
                (key, ticket, intent),
            ).fetchone()
            is not None
        ):
            return True
        return (
            db.execute(
                """SELECT 1 FROM reservations WHERE account=? AND broker_order=? AND intent<>?
               UNION ALL
               SELECT 1 FROM broker_order_ownership WHERE account=? AND ticket=? AND intent<>?
               LIMIT 1""",
                (key, ticket, intent, key, ticket, intent),
            ).fetchone()
            is not None
        )

    def enable_broker_ownership(self) -> LedgerResult:
        """Install the additive sidecar without assigning ambiguous legacy tickets."""

        def write(db: sqlite3.Connection) -> LedgerResult:
            if not self._managed(db):
                return LedgerResult("denied", "managed_schema_required")
            self._broker_ownership_schema(db)
            return LedgerResult("committed", "broker_ownership_enabled")

        return self._write(write)

    def verify_rolling_triggers(self) -> LedgerResult:
        """Verify that all rolling occupancy triggers are installed and valid.

        Fail-closed: returns denied if any trigger is missing or the schema
        version does not support rolling occupancy.
        """

        def write(db: sqlite3.Connection) -> LedgerResult:
            version = self._version(db)[1]
            if version != ROLLING_VERSION:
                return LedgerResult("denied", "rolling_schema_version_required")
            missing = [
                name
                for name in ROLLING_TRIGGER_NAMES
                if db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name=?",
                    (name,),
                ).fetchone()
                is None
            ]
            if missing:
                return LedgerResult("denied", f"rolling_triggers_missing:{','.join(missing)}")
            return LedgerResult("committed", "rolling_triggers_verified")

        return self._write(write)

    def install_rolling_capacity(self) -> LedgerResult:
        """Install rolling occupancy tables, views, and triggers on this store.

        Idempotent: returns replayed if already installed. Fail-closed if
        the schema version is unsupported or if an existing reservation would
        violate the occupancy cap.
        """

        def write(db: sqlite3.Connection) -> LedgerResult:
            version = self._version(db)[1]
            if version == ROLLING_VERSION:
                return LedgerResult("replayed", "rolling_already_installed")
            if version not in {GUARDIAN_VERSION, INTEGRATED_VERSION}:
                return LedgerResult("denied", "rolling_schema_version_required")
            # Verify no existing reservations would violate the cap before installing.
            occupied = db.execute(
                "SELECT count(*) FROM reservations WHERE status IN "
                "('reserved','accepted','partial_fill','unknown')"
            ).fetchone()[0]
            if occupied > 10:
                return LedgerResult("denied", "rolling_initial_cap_exceeded")
            for statement in ROLLING_SCHEMA:
                db.execute(statement)
            for trigger_sql in ROLLING_TRIGGER_SQL:
                db.execute(trigger_sql)
            db.execute(f"PRAGMA user_version = {ROLLING_VERSION}")
            return LedgerResult("committed", "rolling_fixture_installed")

        return self._write(write)

    def migrate_to_rolling(self) -> LedgerResult:
        """Versioned migration from GUARDIAN_VERSION to ROLLING_VERSION.

        Preserves all existing reservations, liabilities, accounts, and
        portfolio identities. Idempotent. Interrupted migration is safe
        because all changes occur in a single transaction.
        """

        def write(db: sqlite3.Connection) -> LedgerResult:
            version = self._version(db)[1]
            if version == ROLLING_VERSION:
                return LedgerResult("replayed", "rolling_already_migrated")
            if version != GUARDIAN_VERSION:
                return LedgerResult("denied", "rolling_migration_source_version_required")
            # Preserve all existing state - only additive changes.
            for statement in ROLLING_SCHEMA:
                db.execute(statement)
            for trigger_sql in ROLLING_TRIGGER_SQL:
                db.execute(trigger_sql)
            db.execute(f"PRAGMA user_version = {ROLLING_VERSION}")
            return LedgerResult("committed", "rolling_migration_completed")

        return self._write(write)

    def apply_report(
        self,
        report: ExecutionReport,
        *,
        replacement: BrokerOrderReplacement | None = None,
    ) -> LedgerResult:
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
            replacement_of = None
            if replacement is not None:
                replacement = BrokerOrderReplacement.model_validate(replacement)
                replacement_of = replacement.previous_ticket
                stable["replacement"] = replacement.model_dump(mode="json")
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
            if (
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='a24_signal_acceptance'"
                ).fetchone()
                and db.execute(
                    "SELECT 1 FROM a24_signal_acceptance WHERE account=? AND intent=?",
                    (key, report.intent_id),
                ).fetchone()
            ):
                witnessed = (
                    db.execute(
                        """SELECT payload FROM shiva_bracket_events
                       WHERE account=? AND intent=? AND event=?""",
                        (key, report.intent_id, report.broker_event_id),
                    ).fetchone()
                    if db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='shiva_bracket_events'"
                    ).fetchone()
                    else None
                )
                if (
                    witnessed is None
                    or witnessed[0] != canonical_bytes(report)
                    or replacement is not None
                ):
                    return LedgerResult("denied", "protected_fixture_witness_required")
            managed = self._managed(db)
            terminal = state["status"] in {"filled", "canceled", "rejected"}

            def contradict(reason: str, *, duplicate: bool = False) -> LedgerResult:
                if not managed and not duplicate:
                    return LedgerResult("denied", reason)
                kind = (
                    "exposure_conflict"
                    if managed and state["status"] in {"canceled", "rejected"}
                    else "event"
                )
                db.execute(
                    "INSERT OR IGNORE INTO conflicts VALUES (?, ?, ?, ?)",
                    (key, kind, event_key, digest),
                )
                return LedgerResult("conflict", reason)

            if managed:
                self._execution_evidence_schema(db)
                if (
                    db.execute(
                        "SELECT 1 FROM execution_conflict_evidence WHERE account=? AND digest=?",
                        (key, digest),
                    ).fetchone()
                    is not None
                ):
                    return LedgerResult("replayed", "same_conflicting_report")
            previous = db.execute(
                "SELECT digest,intent,payload FROM broker_events WHERE account = ? AND event = ?",
                (key, event_key),
            ).fetchone()
            if previous is not None:
                if previous["digest"] == digest:
                    return LedgerResult("replayed", "same_report", intent)
                if (
                    managed
                    and previous["intent"] != report.intent_id
                    and report.broker_order_id is not None
                    and intent.created_at
                    <= report.received_at
                    <= utc_datetime(self._clock.now_utc())
                    and report.broker_order_id
                    == decode_contract(ExecutionReport, previous["payload"]).broker_order_id
                ):
                    return self._quarantine_report(
                        db, state, report, event_key, digest, "broker_order_ownership_conflict"
                    )
                if (
                    managed
                    and terminal
                    and intent.created_at
                    <= report.received_at
                    <= utc_datetime(self._clock.now_utc())
                    and (
                        report.broker_order_id not in {None, state["broker_order"]}
                        or (
                            report.cumulative_quantity is not None
                            and report.cumulative_quantity > exact_decimal(state["filled"])
                        )
                    )
                ):
                    return self._quarantine_report(
                        db, state, report, event_key, digest, "terminal_event_identity_conflict"
                    )
                return contradict("broker_event_payload_changed", duplicate=True)
            if not intent.created_at <= report.received_at <= utc_datetime(self._clock.now_utc()):
                return LedgerResult("denied", "report_time")
            event_at = report.event_at
            broker_order = state["broker_order"]
            last_event = state["last_event"]
            filled = exact_decimal(state["filled"])
            ticket = report.broker_order_id
            confirmed_order = (
                managed
                and report.status != "unknown"
                and ticket is not None
                and event_at is not None
                and intent.created_at <= event_at
                and report.cumulative_quantity is not None
            )
            if replacement_of is not None and (
                not confirmed_order
                or terminal
                or state["status"] != "accepted"
                or report.status != "accepted"
                or report.cumulative_quantity != 0
                or filled != 0
                or replacement_of != broker_order
                or replacement_of == ticket
                or last_event is None
                or event_at is None
                or event_at < utc_datetime(last_event)
            ):
                return LedgerResult("denied", "unverified_broker_replacement")
            if confirmed_order:
                self._broker_ownership_schema(db)
                assert ticket is not None
                seen_ticket = (
                    db.execute(
                        "SELECT 1 FROM broker_order_ownership WHERE account=? AND ticket=?",
                        (key, ticket),
                    ).fetchone()
                    is not None
                )
                if (
                    self._other_ticket_owner(db, key, ticket, report.intent_id)
                    or (seen_ticket and (replacement_of is not None or broker_order != ticket))
                    or (
                        replacement_of is not None
                        and self._other_ticket_owner(db, key, replacement_of, report.intent_id)
                    )
                ):
                    return self._quarantine_report(
                        db, state, report, event_key, digest, "broker_order_ownership_conflict"
                    )
                if (
                    db.execute(
                        """SELECT 1 FROM execution_conflict_evidence
                       WHERE account=? AND reason='broker_order_ownership_conflict'
                       AND resolution IS NULL AND (ticket IN (?, ?) OR intent=?) LIMIT 1""",
                        (key, ticket, replacement_of, report.intent_id),
                    ).fetchone()
                    is not None
                ):
                    # An ambiguous ownership claim cannot fund risk by a subsequent release.
                    return LedgerResult("denied", "broker_ownership_review_required")
            if terminal:
                cumulative = report.cumulative_quantity
                if (
                    managed
                    and event_at is not None
                    and intent.created_at <= event_at
                    and last_event is not None
                    and cumulative is not None
                    and report.broker_order_id is not None
                ):
                    historical = event_at <= utc_datetime(last_event)
                    same_order = report.broker_order_id == broker_order
                    if (
                        historical
                        and same_order
                        and report.status == "partial_fill"
                        and cumulative <= filled
                        and report.fill_price is not None
                        and report.fill_price > 0
                    ):
                        db.execute(
                            "INSERT INTO broker_events VALUES (?, ?, ?, ?, ?)",
                            (key, event_key, report.intent_id, digest, canonical_bytes(report)),
                        )
                        return LedgerResult("committed", "historical_partial_recorded")
                    if (
                        not same_order
                        or cumulative > filled
                        or (not historical and cumulative != filled)
                        or (event_at == utc_datetime(last_event) and cumulative != filled)
                    ):
                        return self._quarantine_report(
                            db,
                            state,
                            report,
                            event_key,
                            digest,
                            "terminal_exposure_conflict"
                            if same_order
                            else "terminal_order_conflict",
                        )
                return LedgerResult("denied", "terminal_intent")
            if managed and state["status"] == "unknown" and report.status != "unknown":
                receipts = self._reports(db, key, report.intent_id)
                last_unknown = max(
                    (item.received_at for item in receipts if item.status == "unknown"),
                    default=None,
                )
                if last_unknown is None or event_at is None or event_at <= last_unknown:
                    return LedgerResult("denied", "ack_requires_fresh_confirmation")
            before = _exposure(state)
            reserved, committed = before.reserved, before.committed
            if report.status != "unknown":
                if (
                    event_at is None
                    or event_at < intent.created_at
                    or (last_event is not None and event_at < utc_datetime(last_event))
                    or report.broker_order_id is None
                    or report.cumulative_quantity is None
                ):
                    return LedgerResult("denied", "unconfirmed_event")
                if (
                    broker_order is not None
                    and report.broker_order_id != broker_order
                    and replacement_of is None
                ):
                    return contradict("unconfirmed_event")
                last_event = event_at.isoformat()
                broker_order = report.broker_order_id
                if report.status in {"partial_fill", "filled"}:
                    if (
                        report.fill_quantity is None
                        or report.fill_price is None
                        or report.fill_price <= 0
                        or filled + report.fill_quantity != report.cumulative_quantity
                    ):
                        return contradict("inconsistent_fill")
                    filled = report.cumulative_quantity
                    original = decode_contract(
                        RiskReservation, state["reservation"]
                    ).reserved_amount
                    committed = _filled_liability(state, filled, intent.quantity)
                    reserved = original - committed
                elif report.cumulative_quantity != filled or (
                    report.status == "rejected" and filled != 0
                ):
                    return contradict("unreconciled_cumulative_fill")
                elif report.status in {"canceled", "rejected"}:
                    reserved = Decimal(0)
            elif report.broker_order_id is not None and broker_order not in {
                None,
                report.broker_order_id,
            }:
                return LedgerResult("denied", "unconfirmed_event")

            if confirmed_order:
                if replacement_of is not None:
                    db.execute(
                        "INSERT OR IGNORE INTO broker_order_ownership VALUES (?, ?, ?, NULL, NULL)",
                        (key, replacement_of, report.intent_id),
                    )
                db.execute(
                    "INSERT OR IGNORE INTO broker_order_ownership VALUES (?, ?, ?, ?, ?)",
                    (
                        key,
                        ticket,
                        report.intent_id,
                        replacement_of,
                        canonical_bytes(replacement) if replacement is not None else None,
                    ),
                )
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
