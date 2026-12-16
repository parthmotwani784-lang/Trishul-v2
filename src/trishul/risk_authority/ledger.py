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
    ExecutionReport,
    OrderIntent,
    RiskReservation,
)
from ..contracts.guardian import GuardianState
from ..contracts.identity import AccountIdentity, SessionIdentity
from ..contracts.policy_integration import AdmissionProof, PolicyAdmission
from ..contracts.risk import BudgetConfig, RiskRequest, SizingInputs
from ..contracts.types import (
    ExactDecimal,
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


def _filled_liability(
    reservation_amount: Decimal,
    sizing: SizingInputs,
    intent: OrderIntent,
    filled_qty: Decimal,
    fill_price: ExactDecimal,
) -> Decimal:
    """Calculate filled liability from reservation amount, sizing and fill details."""
    original = reservation_amount
    fixed = Fraction(sizing.fixed_fee)
    ratio = Fraction(filled_qty) / Fraction(intent.quantity)
    filled_share = fixed + (Fraction(original) - fixed) * ratio
    from math import ceil

    from .sizing import MONEY_SCALE, money_from_units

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
                result = operation(db)
                print(f"DEBUG _write: operation returned {result}")
                committing = True
                _commit(db)
                print(f"DEBUG _write: commit succeeded, returning {result}")
                return result
        except GuardianCommitExpired:
            print("DEBUG _write: caught GuardianCommitExpired")
            return LedgerResult("denied", "guardian_expired_at_commit")
        except sqlite3.Error as error:
            code = getattr(error, "sqlite_errorcode", 0) & 255
            if not committing and code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                print("DEBUG _write: caught sqlite3 busy/locked")
                return LedgerResult("busy", "write_contention")
            print(f"DEBUG _write: caught sqlite3.Error: {error}")
            return LedgerResult("unknown", "reconcile_storage")
        except (ValueError, OverflowError) as error:
            print(f"DEBUG _write: caught ValueError/OverflowError: {error}")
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
                results = operation(db)
                print(f"DEBUG _write_batch: operation returned {results}")
                committing = True
                _commit(db)
                print(f"DEBUG _write_batch: commit succeeded, returning {results}")
                return results
        except GuardianCommitExpired:
            print("DEBUG _write_batch: caught GuardianCommitExpired")
            return (
                [LedgerResult("denied", "guardian_expired_at_commit")] * len(results)
                if results
                else [LedgerResult("denied", "guardian_expired_at_commit")]
            )
        except RuntimeError as error:
            print(f"DEBUG _write_batch: caught RuntimeError: {error}")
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
                print("DEBUG _write_batch: caught sqlite3 busy/locked")
                return (
                    [LedgerResult("busy", "write_contention")] * len(results)
                    if results
                    else [LedgerResult("busy", "write_contention")]
                )
            print(f"DEBUG _write_batch: caught sqlite3.Error: {error}, code={code}")
            import traceback

            traceback.print_exc()
            return (
                [LedgerResult("unknown", "reconcile_storage")] * len(results)
                if results
                else [LedgerResult("unknown", "reconcile_storage")]
            )
        except (ValueError, OverflowError) as error:
            print(f"DEBUG _write_batch: caught ValueError/OverflowError: {error}")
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

    def _prepare_admission(self, admission: PolicyAdmission) -> None:
        """Stub for CandidateLedger - integrated policy authority not available."""
        raise RuntimeError("integrated_authority_unavailable")

    def reserve_policy(self, admission: PolicyAdmission) -> LedgerResult:
        try:
            admission = PolicyAdmission.model_validate(admission)
        except ValueError:
            return LedgerResult("denied", "invalid_policy_admission")
        # Preflight check - allows tests to monkeypatch _prepare_admission for race testing
        try:
            self._prepare_admission(admission)
        except RuntimeError as e:
            return LedgerResult("denied", str(e))
        return self._reserve(admission.request, require_managed=True, admission=admission)

    def reserve_policy_batch(self, admissions: tuple[PolicyAdmission, ...]) -> list[LedgerResult]:
        if not admissions:
            return []
        if len(admissions) == 1:
            # Single admission batch: use transaction that checks guardian expiry at commit time
            return self._write_batch(lambda db: self._reserve_batch_write(db, admissions))
        # Batch reservation in a single transaction
        return self._write_batch(lambda db: self._reserve_batch_write(db, admissions))

    def _reserve_batch_write(
        self,
        db: sqlite3.Connection,
        admissions: tuple[PolicyAdmission, ...],
    ) -> list[LedgerResult]:
        results = []
        committed_keys = []
        for i, admission in enumerate(admissions):
            print(f"DEBUG batch: processing admission {i}")
            try:
                admission = PolicyAdmission.model_validate(admission)
            except ValueError:
                results.append(LedgerResult("denied", "invalid_policy_admission"))
                continue
            # Preflight check
            self._prepare_admission(admission)
            # Reserve in same transaction using _reserve with transaction parameter
            result = self._reserve(
                admission.request, require_managed=True, admission=admission, transaction=db
            )
            print(f"DEBUG batch: admission {i} result = {result}")
            results.append(result)
            # Track committed accounts for guardian expiry check
            if result.status == "committed":
                key = _account_key(admission.request.session.account)
                committed_keys.append(key)
            # Only roll back on actual errors, not on valid denial outcomes
            if result.status in ("conflict", "busy", "unknown", "absent"):
                raise RuntimeError("batch_reservation_failed")
        # Guardian expiry check for all committed accounts
        at = utc_datetime(self._clock.now_utc())
        for key in committed_keys:
            guard = _guardian_state(db, key)
            if guard is not None:
                obs = db.execute(
                    """SELECT ir.payload FROM guardian_observations go
                       JOIN integration_records ir ON ir.digest=go.digest
                       WHERE go.account=? ORDER BY go.sequence DESC LIMIT 1""",
                    (key,),
                ).fetchone()
                if obs:
                    from ..contracts.guardian import GuardianObservation

                    observation = decode_contract(GuardianObservation, obs[0])
                    if at >= observation.expires_at:
                        raise RuntimeError("batch_guardian_expired")
        return results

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
        print(f"DEBUG _reserve_write: key={key}, intent_id={intent_id}")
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
        print(f"DEBUG _reserve_write: budget_rows = {rows is not None}")
        if rows is None:
            return LedgerResult("denied", "unregistered_account")
        account, portfolio = rows
        print(f"DEBUG _reserve_write: account_id={account['id']}, portfolio_id={portfolio['id']}")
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
            print(
                f"DEBUG _reserve_write: integrated_auth result={result is not None}, proof={proof is not None}, reason={reason}"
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

            previous = db.execute(
                "SELECT digest FROM broker_events WHERE account = ? AND event = ?", (key, event_key)
            ).fetchone()
            if previous is not None:
                if previous["digest"] == digest:
                    return LedgerResult("replayed", "same_report", intent)
                return contradict("broker_event_payload_changed", duplicate=True)
            if not intent.created_at <= report.received_at <= utc_datetime(self._clock.now_utc()):
                return LedgerResult("denied", "report_time")

            # F2: Broker order ownership tracking
            if managed and report.broker_order_id is not None:
                if self._broker_ownership_schema(db):
                    other = self._other_ticket_owner(
                        db, key, report.broker_order_id, report.intent_id
                    )
                    if other is not None:
                        return contradict("ambiguous_broker_order_ownership")
                    # Register ownership
                    db.execute(
                        "INSERT OR IGNORE INTO broker_ownership VALUES (?, ?, ?, ?)",
                        (
                            key,
                            report.intent_id,
                            report.broker_order_id,
                            utc_datetime(self._clock.now_utc()).isoformat(),
                        ),
                    )

            event_at = report.event_at
            broker_order = state["broker_order"]
            last_event = state["last_event"]
            filled = exact_decimal(state["filled"])
            if terminal:
                if (
                    managed
                    and report.status != "unknown"
                    and event_at is not None
                    and last_event is not None
                    and event_at >= utc_datetime(last_event)
                    and report.cumulative_quantity is not None
                    and report.broker_order_id is not None
                    and (
                        report.cumulative_quantity != filled
                        or report.broker_order_id != broker_order
                    )
                ):
                    # F1: Quarantine late fill with divergent evidence
                    if self._execution_evidence_schema(db):
                        self._quarantine_report(
                            db, key, report, intent, "terminal_exposure_conflict"
                        )
                    return contradict("terminal_exposure_conflict")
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
                if broker_order is not None and report.broker_order_id != broker_order:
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
                    request = decode_contract(RiskRequest, state["request"])
                    fixed = Fraction(request.sizing.fixed_fee)
                    ratio = Fraction(filled) / Fraction(intent.quantity)
                    filled_share = fixed + (Fraction(original) - fixed) * ratio
                    committed = money_from_units(ceil(filled_share * MONEY_SCALE))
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

    def _execution_evidence_schema(self, db: sqlite3.Connection) -> bool:
        """Check if terminal_exposure_reviews and broker_order_replacements tables exist."""
        rows = db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name IN "
            "('terminal_exposure_reviews', 'broker_order_replacements')"
        ).fetchall()
        return len(rows) == 2

    def _quarantine_report(
        self,
        db: sqlite3.Connection,
        key: str,
        report: ExecutionReport,
        intent: OrderIntent,
        reason: str,
    ) -> None:
        """Quarantine a late fill with insufficient evidence (F1)."""
        now = utc_datetime(self._clock.now_utc())
        review_id = sha256(
            f"quarantine:{key}:{report.intent_id}:{report.broker_event_id}:{now.isoformat()}".encode()
        ).hexdigest()[:32]
        # Get portfolio and account info from the reservation state
        state = db.execute(
            "SELECT * FROM reservations WHERE account = ? AND intent = ?",
            (key, report.intent_id),
        ).fetchone()
        account_row = db.execute(
            "SELECT portfolio_id FROM accounts WHERE id = ?", (key,)
        ).fetchone()
        portfolio_id = account_row["portfolio_id"] if account_row else ""
        portfolio_row = db.execute(
            "SELECT revision FROM portfolios WHERE id = ?", (portfolio_id,)
        ).fetchone()
        portfolio_revision = portfolio_row["revision"] if portfolio_row else ""
        # Get current exposure for this reservation
        reservation_state = db.execute(
            "SELECT reserved, committed FROM reservations WHERE account = ? AND intent = ?",
            (key, report.intent_id),
        ).fetchone()
        exposure_before = _wire(reservation_state["reserved"]) if reservation_state else "0"
        # For quarantine, exposure_after is same as before (no financial mutation yet)
        exposure_after = exposure_before
        db.execute(
            """INSERT INTO terminal_exposure_reviews (
                review_id, account, portfolio_id, portfolio_revision, account_revision,
                session, strategy, signal_id, original_intent_id,
                original_broker_order_id, terminal_broker_order_id, terminal_broker_event_id,
                terminal_cumulative_quantity, terminal_fill_price, terminal_event_at,
                reviewed_at, reviewed_by, liability_delta, exposure_before, exposure_after
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                review_id,
                key,
                portfolio_id,
                portfolio_revision,
                state["account_revision"] if state else "",
                intent.session,
                intent.strategy,
                intent.signal_id,
                intent.intent_id,
                report.broker_order_id,  # original_broker_order_id
                report.broker_order_id,  # terminal_broker_order_id (same for quarantine)
                report.broker_event_id,  # terminal_broker_event_id
                _wire(report.cumulative_quantity or Decimal(0)),
                _wire(report.fill_price) if report.fill_price is not None else None,
                report.event_at.isoformat() if report.event_at else now.isoformat(),
                now.isoformat(),
                "quarantine",
                "0",  # liability_delta (no change for quarantine)
                exposure_before,
                exposure_after,
            ),
        )

    def _broker_ownership_schema(self, db: sqlite3.Connection) -> bool:
        """Check if broker_ownership table exists."""
        row = db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='broker_ownership'"
        ).fetchone()
        return row is not None

    def _other_ticket_owner(
        self, db: sqlite3.Connection, key: str, broker_order_id: str, intent_id: str
    ) -> tuple[str, str] | None:
        """Check if a broker ticket belongs to a different intent/account (F2)."""
        row = db.execute(
            "SELECT account, intent FROM broker_ownership WHERE broker_order_id = ?",
            (broker_order_id,),
        ).fetchone()
        if row is None:
            return None
        if row["account"] != key or row["intent"] != intent_id:
            return (row["account"], row["intent"])
        return None
