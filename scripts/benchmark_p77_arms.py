"""Opt-in experimental treatments for the focused synthetic benchmark."""

import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack, closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Condition, Event
from time import perf_counter_ns, sleep
from typing import Any
from unittest.mock import patch

from trishul.contracts.policy_integration import (
    CompatibilityResult,
    IntegrationTrust,
    PolicyAdmission,
)
from trishul.contracts.risk import RiskRequest
from trishul.contracts.rule_evidence import record_digest
from trishul.contracts.rule_policy import MeasurementCheck
from trishul.contracts.types import canonical_bytes, decode_contract
from trishul.ports.clock import Clock
from trishul.risk_authority import policy_ledger
from trishul.risk_authority.authorization import PreparedAdmission, PreparedRecords
from trishul.risk_authority.exposure_index import generation as canonical_generation
from trishul.risk_authority.exposure_index import reconciliation_pending, stamp, versions
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult, _account_key
from trishul.risk_authority.policy_checks import authorize_integrated as canonical_authorize
from trishul.risk_authority.prepared_accounts import PreparedAccounts, _PreparedBatch
from trishul.risk_authority.priority_writer import PriorityGuardianWriter, QueuedOutcome

_scope: ContextVar[object | None] = ContextVar("benchmark_exposure_scope", default=None)
_ready: ContextVar[policy_ledger._ReadyAccount | None] = ContextVar("benchmark_ready", default=None)
_read_witness: ContextVar[tuple[sqlite3.Connection, str, str, tuple[int, int, int]] | None] = (
    ContextVar("benchmark_read_witness", default=None)
)
_cohort: ContextVar[tuple[tuple[tuple[str, str], ...], int] | None] = ContextVar(
    "benchmark_cohort", default=None
)


def rolling_occupied(db: sqlite3.Connection, now: datetime) -> set[str]:
    """Conservatively identify occupied or not provably empty fixture accounts."""
    occupied: set[str] = set()
    for key, reserved, committed, state, start, expires, external in db.execute(
        """SELECT a.id,a.reserved,a.committed,e.state,e.starts,e.expires,e.external
           FROM accounts a LEFT JOIN verified_exposure e ON e.account=a.id"""
    ):
        if (
            Decimal(reserved) != 0
            or Decimal(committed) != 0
            or state != "ready"
            or external is None
            or Decimal(external) != 0
            or start is None
            or expires is None
            or not start <= stamp(now) < expires
        ):
            occupied.add(key)
    occupied.update(
        row[0]
        for row in db.execute(
            "SELECT DISTINCT account FROM reservations WHERE status IN "
            "('reserved','accepted','partial_fill','unknown')"
        )
    )
    occupied.update(row[0] for row in db.execute("SELECT DISTINCT account FROM internal_exposure"))
    occupied.update(row[0] for row in db.execute("SELECT DISTINCT account FROM conflicts"))
    occupied.update(
        row[0]
        for row in db.execute(
            "SELECT DISTINCT account FROM guardian_protective "
            "WHERE status NOT IN ('reconciled','expired')"
        )
    )
    occupied.update(
        row[0] for row in db.execute("SELECT DISTINCT account FROM terminal_exposure_reviews")
    )
    occupied.update(
        row[0]
        for row in db.execute(
            "SELECT account FROM verified_exposure_groups WHERE kind='kind' "
            "AND label IN ('position','reservation') AND count>0"
        )
    )
    return occupied


def rolling_horizon_occupied(db: sqlite3.Connection, request: RiskRequest) -> set[str]:
    """Count evidence not covering the entire original request window."""
    occupied = {row[0] for row in db.execute("SELECT account FROM rolling_fixture_occupied")}
    for key, start, expires in db.execute("SELECT account,starts,expires FROM verified_exposure"):
        try:
            start_at, expires_at = datetime.fromisoformat(start), datetime.fromisoformat(expires)
            if (
                start_at.utcoffset() != timedelta(0)
                or expires_at.utcoffset() != timedelta(0)
                or start_at > request.requested_at
                or expires_at < request.expires_at
            ):
                occupied.add(key)
        except TypeError, ValueError:
            occupied.add(key)
    return occupied


def _rolling_sql_time(expression: str) -> str:
    """Normalize canonical UTC strings to sortable six-digit precision."""
    stripped = f"replace(replace({expression},'Z',''),'+00:00','')"
    return (
        f"(CASE WHEN substr({stripped},20,1)='.' THEN "
        f"substr({stripped},1,19)||'.'||substr(substr({stripped},21)||'000000',1,6) "
        f"ELSE substr({stripped},1,19)||'.000000' END)"
    )


def install_rolling_capacity(ledger: GuardianLedger, *, signal_limit: int = 4) -> LedgerResult:
    """Install fixture-only durable guards in a disposable Guardian database."""
    if type(signal_limit) is not int or signal_limit not in {1, 2, 3, 4, 5, 10}:
        return LedgerResult("denied", "invalid_rolling_fixture_limit")

    def install(db: sqlite3.Connection) -> LedgerResult:
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='rolling_claims'").fetchone():
            return LedgerResult("denied", "rolling_already_installed")
        if len(rolling_occupied(db, ledger._clock.now_utc())) > 10:
            return LedgerResult("denied", "rolling_initial_cap_exceeded")
        db.execute(
            "CREATE TABLE rolling_fixture_clock (id INTEGER PRIMARY KEY CHECK(id=1), at TEXT NOT NULL, "
            "signal_limit INTEGER NOT NULL CHECK(signal_limit BETWEEN 1 AND 10)) STRICT"
        )
        db.execute(
            "INSERT INTO rolling_fixture_clock VALUES(1,?,?)",
            (stamp(ledger._clock.now_utc()), signal_limit),
        )
        db.execute("""CREATE TABLE rolling_claims (
            account TEXT NOT NULL, intent TEXT NOT NULL, digest TEXT NOT NULL,
            request BLOB NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','committed','absent','released')),
            PRIMARY KEY(account,intent), FOREIGN KEY(account) REFERENCES accounts(id)
        ) STRICT""")
        db.execute("""CREATE TABLE rolling_rotation (
            id INTEGER PRIMARY KEY CHECK(id=1), roster TEXT NOT NULL, next_index INTEGER NOT NULL
        ) STRICT""")
        db.execute("""CREATE TABLE rolling_rotation_signals (
            signal_id TEXT PRIMARY KEY, signal_digest TEXT NOT NULL, roster TEXT NOT NULL,
            start_index INTEGER NOT NULL
        ) STRICT""")
        # All SQLite connections see this view and trigger; a caller cannot
        # obtain a second slot by merely bypassing the Python precheck.
        # Nonstandard decimal spellings conservatively count as nonzero.
        db.execute("""CREATE VIEW rolling_fixture_occupied AS
            SELECT a.id AS account FROM accounts a LEFT JOIN verified_exposure e ON e.account=a.id
            WHERE trim(replace(replace(a.reserved,'.',''),'0',''))<>''
               OR trim(replace(replace(a.committed,'.',''),'0',''))<>''
               OR e.external IS NULL OR trim(replace(replace(e.external,'.',''),'0',''))<>''
               OR e.account IS NULL OR e.state<>'ready'
               OR e.starts>(SELECT at FROM rolling_fixture_clock WHERE id=1)
               OR e.expires<=(SELECT at FROM rolling_fixture_clock WHERE id=1)
            UNION SELECT account FROM reservations WHERE status IN ('reserved','accepted','partial_fill','unknown')
            UNION SELECT account FROM internal_exposure
            UNION SELECT account FROM conflicts
            UNION SELECT account FROM guardian_protective WHERE status NOT IN ('reconciled','expired')
            UNION SELECT account FROM terminal_exposure_reviews
            UNION SELECT account FROM verified_exposure_groups WHERE kind='kind' AND label IN ('position','reservation') AND count>0
            UNION SELECT account FROM rolling_claims WHERE state IN ('pending','committed')""")
        db.execute("""CREATE VIEW rolling_fixture_signal_history AS
            SELECT account,request FROM rolling_claims WHERE state<>'absent'
            UNION SELECT account,request FROM reservations""")
        requested = "json_extract(CAST(NEW.request AS TEXT),'$.requested_at')"
        expires = "json_extract(CAST(NEW.request AS TEXT),'$.expires_at')"
        horizon = (
            "SELECT account FROM rolling_fixture_occupied UNION SELECT account FROM verified_exposure e WHERE "
            f"julianday(e.starts) IS NULL OR julianday(e.expires) IS NULL OR julianday({requested}) IS NULL OR julianday({expires}) IS NULL OR "
            "(substr(e.starts,-1)<>'Z' AND substr(e.starts,-6)<>'+00:00') OR "
            "(substr(e.expires,-1)<>'Z' AND substr(e.expires,-6)<>'+00:00') OR "
            f"(substr({requested},-1)<>'Z' AND substr({requested},-6)<>'+00:00') OR "
            f"(substr({expires},-1)<>'Z' AND substr({expires},-6)<>'+00:00') OR "
            f"{_rolling_sql_time('e.starts')}>{_rolling_sql_time(requested)} OR "
            f"{_rolling_sql_time('e.expires')}<{_rolling_sql_time(expires)}"
        )
        db.execute(f"""CREATE TRIGGER rolling_claim_guard BEFORE INSERT ON rolling_claims BEGIN
            SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM rolling_fixture_clock WHERE id=1)
                THEN RAISE(ABORT,'rolling_clock_missing') END;
            SELECT CASE WHEN EXISTS(SELECT 1 FROM ({horizon}) WHERE account=NEW.account)
                THEN RAISE(ABORT,'rolling_account_occupied') END;
            SELECT CASE WHEN (SELECT count(*) FROM ({horizon}))>=10
                THEN RAISE(ABORT,'rolling_occupancy_cap') END;
            SELECT CASE WHEN NEW.state<>'pending' THEN RAISE(ABORT,'rolling_claim_state') END;
            SELECT CASE WHEN EXISTS(
                SELECT 1 FROM rolling_fixture_signal_history c WHERE 1=1
                AND json_extract(CAST(c.request AS TEXT),'$.signal.signal_id')=json_extract(CAST(NEW.request AS TEXT),'$.signal.signal_id')
                AND json_extract(CAST(c.request AS TEXT),'$.signal')<>json_extract(CAST(NEW.request AS TEXT),'$.signal')
                ) THEN RAISE(ABORT,'rolling_signal_conflict') END;
            SELECT CASE WHEN (SELECT count(DISTINCT account) FROM rolling_fixture_signal_history c WHERE 1=1
                AND json_extract(CAST(c.request AS TEXT),'$.signal.signal_id')=json_extract(CAST(NEW.request AS TEXT),'$.signal.signal_id'))>=(SELECT signal_limit FROM rolling_fixture_clock WHERE id=1)
                THEN RAISE(ABORT,'rolling_signal_limit') END;
            END""")
        db.execute(f"""CREATE TRIGGER rolling_admission_guard BEFORE INSERT ON reservations
            WHEN NOT EXISTS(SELECT 1 FROM rolling_fixture_clock WHERE id=1)
              OR (SELECT count(*) FROM ({horizon}))>10
              OR NOT EXISTS (SELECT 1 FROM rolling_claims c WHERE c.account=NEW.account
                 AND c.intent=NEW.intent AND c.digest=NEW.request_digest
                 AND c.request=NEW.request AND c.state='pending')
            BEGIN SELECT RAISE(ABORT,'rolling_claim_required'); END""")
        db.execute("""CREATE TRIGGER rolling_admission_claim AFTER INSERT ON reservations
            BEGIN UPDATE rolling_claims SET state='committed'
                 WHERE account=NEW.account AND intent=NEW.intent AND state='pending'; END""")
        db.execute("""CREATE TRIGGER rolling_reservation_identity BEFORE UPDATE OF account,intent,request_digest,request ON reservations
            BEGIN SELECT RAISE(ABORT,'rolling_reservation_identity_immutable'); END""")
        return LedgerResult("committed", "rolling_fixture_installed")

    return ledger._write(install)


def durable_rolling_order(
    ledger: GuardianLedger, offers: tuple[PolicyAdmission, ...]
) -> tuple[LedgerResult, tuple[PolicyAdmission, ...]]:
    """Persist each signal's rotation once; never advance again on retry."""
    if not offers or len(offers) > 100:
        return LedgerResult("denied", "rolling_invalid_roster"), ()
    signal = offers[0].request.signal
    digest = record_digest(signal)
    keys = tuple(_account_key(item.request.session.account) for item in offers)
    if len(set(keys)) != len(keys) or any(
        record_digest(item.request.signal) != digest for item in offers
    ):
        return LedgerResult("denied", "rolling_invalid_roster"), ()
    roster = json.dumps(keys, separators=(",", ":"))
    start: list[int] = []

    def assign(db: sqlite3.Connection) -> LedgerResult:
        placeholders = ",".join("?" for _ in keys)
        count = db.execute(
            f"SELECT count(*) FROM accounts WHERE id IN ({placeholders})", keys
        ).fetchone()[0]
        if count != len(keys):
            return LedgerResult("denied", "rolling_unknown_account")
        previous = db.execute(
            "SELECT signal_digest,roster,start_index FROM rolling_rotation_signals WHERE signal_id=?",
            (signal.signal_id,),
        ).fetchone()
        if previous is not None:
            if previous[0] != digest or previous[1] != roster:
                return LedgerResult("conflict", "rolling_rotation_identity_changed")
            start.append(previous[2])
            return LedgerResult("replayed", "rolling_rotation_replayed")
        row = db.execute("SELECT roster,next_index FROM rolling_rotation WHERE id=1").fetchone()
        if row is None:
            db.execute("INSERT INTO rolling_rotation VALUES(1,?,0)", (roster,))
            current = 0
        elif row[0] != roster:
            return LedgerResult("denied", "rolling_roster_changed")
        else:
            current = row[1]
        db.execute(
            "INSERT INTO rolling_rotation_signals VALUES(?,?,?,?)",
            (signal.signal_id, digest, roster, current),
        )
        db.execute(
            "UPDATE rolling_rotation SET next_index=? WHERE id=1", ((current + 1) % len(keys),)
        )
        start.append(current)
        return LedgerResult("committed", "rolling_rotation_assigned")

    result = ledger._write(assign)
    if result.status not in {"committed", "replayed"} or not start:
        return result, ()
    return result, offers[start[0] :] + offers[: start[0]]


def durable_rolling_claim(
    ledger: GuardianLedger, admission: PolicyAdmission, *, audit: list[dict[str, Any]] | None = None
) -> LedgerResult:
    """Durably hold one slot before any canonical admission entry point."""
    request = admission.request
    key = _account_key(request.session.account)
    payload = canonical_bytes(request)
    digest = record_digest(request)

    def claim(db: sqlite3.Connection) -> LedgerResult:
        row = db.execute("SELECT at,signal_limit FROM rolling_fixture_clock WHERE id=1").fetchone()
        if row is None or stamp(ledger._clock.now_utc()) < row[0]:
            return LedgerResult("denied", "rolling_clock_unavailable_or_regressed")
        db.execute(
            "UPDATE rolling_fixture_clock SET at=? WHERE id=1", (stamp(ledger._clock.now_utc()),)
        )
        previous = db.execute(
            "SELECT digest,request,state FROM rolling_claims WHERE account=? AND intent=?",
            (key, request.intent_id),
        ).fetchone()
        if previous is not None:
            if previous[0] != digest or previous[1] != payload:
                return LedgerResult("conflict", "rolling_claim_payload_changed")
            return LedgerResult("replayed", "rolling_claim_" + previous[2])
        signal_accounts = set()
        for account, prior in db.execute(
            "SELECT account,request FROM rolling_fixture_signal_history"
        ):
            old = decode_contract(RiskRequest, prior)
            if old.signal.signal_id == request.signal.signal_id:
                if record_digest(old.signal) != record_digest(request.signal):
                    return LedgerResult("denied", "rolling_signal_conflict")
                signal_accounts.add(account)
        if len(signal_accounts) >= row[1]:
            return LedgerResult("denied", "rolling_signal_limit")
        occupied = rolling_horizon_occupied(db, request)
        if audit is not None:
            audit.append(
                {
                    "occupied_count": len(occupied),
                    "candidate_occupied": key in occupied,
                    "occupied_accounts": sorted(occupied),
                    "clock": stamp(ledger._clock.now_utc()),
                }
            )
        if key in occupied:
            return LedgerResult("denied", "rolling_account_occupied_or_uncertain")
        if len(occupied) >= 10:
            return LedgerResult("denied", "rolling_occupancy_cap")
        db.execute(
            "INSERT INTO rolling_claims VALUES(?,?,?,?,'pending')",
            (key, request.intent_id, digest, payload),
        )
        return LedgerResult("committed", "rolling_claim_pending")

    return ledger._write(claim)


def durable_rolling_resolve_absent(
    ledger: GuardianLedger, admission: PolicyAdmission
) -> LedgerResult:
    """Fence late inserts and resolve an original claim only when no reservation exists."""
    request = admission.request
    key = _account_key(request.session.account)
    payload = canonical_bytes(request)

    def resolve(db: sqlite3.Connection) -> LedgerResult:
        row = db.execute(
            "SELECT digest,request,state FROM rolling_claims WHERE account=? AND intent=?",
            (key, request.intent_id),
        ).fetchone()
        if row is None or row[0] != record_digest(request) or row[1] != payload:
            return LedgerResult("denied", "rolling_claim_identity_mismatch")
        if db.execute(
            "SELECT 1 FROM reservations WHERE account=? AND intent=?", (key, request.intent_id)
        ).fetchone():
            return LedgerResult("replayed", "rolling_reservation_exists")
        if row[2] != "pending":
            if row[2] == "absent":
                return LedgerResult("absent", "rolling_claim_already_fenced")
            return LedgerResult("denied", "rolling_claim_not_pending")
        db.execute(
            "UPDATE rolling_claims SET state='absent' WHERE account=? AND intent=?",
            (key, request.intent_id),
        )
        return LedgerResult("absent", "rolling_claim_fenced")

    return ledger._write(resolve)


def durable_rolling_recover_pending(
    ledger: GuardianLedger, *, limit: int = 100
) -> tuple[tuple[str, LedgerResult, int], ...]:
    """Bounded offline recovery; never release on owner age or evidence expiry."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Expected one to 100 pending claims")
    with ledger._connect() as db:
        rows = db.execute(
            "SELECT account,intent,digest,request FROM rolling_claims WHERE state='pending' "
            "ORDER BY account,intent LIMIT ?",
            (limit,),
        ).fetchall()
    outcomes = []
    for account, intent, digest, payload in rows:
        started = perf_counter_ns()
        try:
            request = decode_contract(RiskRequest, payload)
        except ValueError:
            outcomes.append(
                (
                    digest,
                    LedgerResult("unknown", "rolling_claim_request_invalid"),
                    perf_counter_ns() - started,
                )
            )
            continue
        if (_account_key(request.session.account), request.intent_id, record_digest(request)) != (
            account,
            intent,
            digest,
        ):
            outcomes.append(
                (
                    digest,
                    LedgerResult("unknown", "rolling_claim_identity_mismatch"),
                    perf_counter_ns() - started,
                )
            )
            continue
        reconciled = ledger.reconcile(request)
        if reconciled.status != "absent":
            outcomes.append((digest, reconciled, perf_counter_ns() - started))
            continue

        def fence(
            db: sqlite3.Connection,
            key: str = account,
            original: str = intent,
            checksum: str = digest,
            data: bytes = payload,
        ) -> LedgerResult:
            claim = db.execute(
                "SELECT digest,request,state FROM rolling_claims WHERE account=? AND intent=?",
                (key, original),
            ).fetchone()
            if claim is None or claim[0] != checksum or claim[1] != data:
                return LedgerResult("unknown", "rolling_claim_identity_mismatch")
            saved = db.execute(
                "SELECT request_digest,request FROM reservations WHERE account=? AND intent=?",
                (key, original),
            ).fetchone()
            if saved is not None:
                if saved[0] != checksum or saved[1] != data:
                    return LedgerResult("unknown", "rolling_reservation_identity_mismatch")
                return LedgerResult("replayed", "rolling_reservation_exists")
            if claim[2] == "absent":
                return LedgerResult("absent", "rolling_claim_already_fenced")
            if claim[2] != "pending":
                return LedgerResult("unknown", "rolling_claim_state_changed")
            db.execute(
                "UPDATE rolling_claims SET state='absent' WHERE account=? AND intent=?",
                (key, original),
            )
            return LedgerResult("absent", "rolling_claim_fenced")

        resolved = ledger._write(fence)
        outcomes.append((digest, resolved, perf_counter_ns() - started))
    return tuple(outcomes)


def durable_rolling_release(ledger: GuardianLedger, admission: PolicyAdmission) -> LedgerResult:
    """Release a committed claim only after canonical evidence proves flat."""
    request = admission.request
    key = _account_key(request.session.account)
    payload = canonical_bytes(request)

    def release(db: sqlite3.Connection) -> LedgerResult:
        row = db.execute(
            "SELECT digest,request,state FROM rolling_claims WHERE account=? AND intent=?",
            (key, request.intent_id),
        ).fetchone()
        if row is None or row[0] != record_digest(request) or row[1] != payload:
            return LedgerResult("denied", "rolling_claim_identity_mismatch")
        if row[2] == "released":
            return LedgerResult("replayed", "rolling_claim_released")
        if row[2] != "committed":
            return LedgerResult("denied", "rolling_claim_not_committed")
        clock = db.execute("SELECT at FROM rolling_fixture_clock WHERE id=1").fetchone()
        now = stamp(ledger._clock.now_utc())
        if clock is None or now < clock[0]:
            return LedgerResult("denied", "rolling_clock_unavailable_or_regressed")
        db.execute("UPDATE rolling_fixture_clock SET at=? WHERE id=1", (now,))
        if key in rolling_occupied(db, ledger._clock.now_utc()):
            return LedgerResult("denied", "rolling_not_reconciled_flat")
        db.execute(
            "UPDATE rolling_claims SET state='released' WHERE account=? AND intent=?",
            (key, request.intent_id),
        )
        return LedgerResult("committed", "rolling_claim_released")

    return ledger._write(release)


_rolling_offer: ContextVar[PolicyAdmission | None] = ContextVar("rolling_offer", default=None)


class RollingFixtureLedger(GuardianLedger):
    """Experimental cap, checked in the same SQLite write as canonical admission."""

    def reserve_rolling(self, admission: PolicyAdmission) -> LedgerResult:
        token = _rolling_offer.set(admission)
        try:
            return super().reserve_policy(admission)
        finally:
            _rolling_offer.reset(token)

    def _write(self, operation: Callable[[sqlite3.Connection], LedgerResult]) -> LedgerResult:
        offer = _rolling_offer.get()
        if offer is None:
            return super()._write(operation)

        def guarded(db: sqlite3.Connection) -> LedgerResult:
            key = _account_key(offer.request.session.account)
            existing = db.execute(
                "SELECT request_digest FROM reservations WHERE account=? AND intent=?",
                (key, offer.request.intent_id),
            ).fetchone()
            if existing is not None:
                return operation(db)
            signal_accounts = set()
            for account, payload in db.execute("SELECT account,request FROM reservations"):
                previous = decode_contract(RiskRequest, payload)
                if previous.signal.signal_id == offer.request.signal.signal_id:
                    if record_digest(previous.signal) != record_digest(offer.request.signal):
                        return LedgerResult("denied", "rolling_signal_conflict")
                    signal_accounts.add(account)
            if len(signal_accounts) >= 4:
                return LedgerResult("denied", "rolling_signal_limit")
            occupied = rolling_occupied(db, self._clock.now_utc())
            if key in occupied:
                return LedgerResult("denied", "rolling_account_occupied_or_uncertain")
            if len(occupied) >= 10:
                return LedgerResult("denied", "rolling_occupancy_cap")
            return operation(db)

        return super()._write(guarded)


def rolling_fixture_route(
    ledger: RollingFixtureLedger,
    writer: PriorityGuardianWriter,
    offers: tuple[PolicyAdmission, ...],
    *,
    start: int = 0,
    limit: int = 4,
) -> list[tuple[str, LedgerResult]]:
    """Try a deterministic rotation; stop at a cap, unknown outcome or limit."""
    if not 1 <= limit <= 4 or not offers or not 0 <= start < len(offers):
        raise ValueError("Invalid rolling fixture")
    if any(
        record_digest(item.request.signal) != record_digest(offers[0].request.signal)
        for item in offers
    ):
        raise ValueError("Rolling fixture requires one identical signal")
    ordered = offers[start:] + offers[:start]
    if writer._ledger is not ledger:
        raise ValueError("Rolling fixture writer mismatch")
    if not writer._wave_lock.acquire(blocking=False):
        return [(ordered[0].request.intent_id, LedgerResult("busy", "risk_wave_busy"))]
    try:
        if writer._uncertain_wave is not None:
            return [
                (ordered[0].request.intent_id, LedgerResult("busy", "risk_reconciliation_required"))
            ]
        results: list[tuple[str, LedgerResult]] = []
        committed = 0
        for offer in ordered:
            finished = Event()

            def commit(candidate: PolicyAdmission = offer, done: Event = finished) -> LedgerResult:
                try:
                    return ledger.reserve_rolling(candidate)
                finally:
                    done.set()

            note = writer._submit(commit, protective=False, timeout=5)
            results.append((offer.request.intent_id, note.result))
            if note.result.status == "unknown":
                writer._uncertain_wave = (offer, finished)
            if note.result.status == "committed":
                committed += 1
            if (
                committed == limit
                or note.result.status in {"unknown", "replayed"}
                or note.result.reason
                in {"rolling_occupancy_cap", "rolling_signal_limit", "rolling_signal_conflict"}
            ):
                break
        return results
    finally:
        writer._wave_lock.release()


def rolling_fixture_reconcile(
    ledger: RollingFixtureLedger, writer: PriorityGuardianWriter, admission: PolicyAdmission
) -> LedgerResult:
    """Clear the existing writer fence only after the original operation finishes."""
    if writer._ledger is not ledger:
        return LedgerResult("denied", "writer_ledger_mismatch")
    if not writer._wave_lock.acquire(blocking=False):
        return LedgerResult("busy", "risk_wave_busy")
    try:
        pending = writer._uncertain_wave
        if pending is None or pending[0] != admission:
            return LedgerResult("denied", "reconciliation_request_mismatch")
        if not pending[1].is_set():
            return LedgerResult("busy", "priority_operation_running")
        result = ledger.reconcile(admission.request)
        if result.status in {"absent", "replayed"}:
            writer._uncertain_wave = None
        return result
    finally:
        writer._wave_lock.release()


class ReadinessSignal:
    """Wake benchmark waiters after a durable fixture publication."""

    def __init__(self) -> None:
        self.condition = Condition()
        self.generations: Counter[tuple[str, str]] = Counter()
        self.published_at: dict[tuple[str, str], int] = {}

    def notify(self, account: str, portfolio: str) -> None:
        with self.condition:
            self.generations[("account", account)] += 1
            self.generations[("portfolio", portfolio)] += 1
            self.published_at[("account", account)] = perf_counter_ns()
            self.published_at[("portfolio", portfolio)] = perf_counter_ns()
            self.condition.notify_all()

    def snapshot(self, account: str, portfolio: str) -> tuple[int, int]:
        with self.condition:
            return (
                self.generations[("account", account)],
                self.generations[("portfolio", portfolio)],
            )

    def wait(
        self, account: str, portfolio: str, generation: tuple[int, int], timeout: float
    ) -> int | None:
        with self.condition:
            changed = self.condition.wait_for(
                lambda: (
                    (
                        self.generations[("account", account)],
                        self.generations[("portfolio", portfolio)],
                    )
                    != generation
                ),
                timeout=timeout,
            )
            if not changed:
                return None
            return perf_counter_ns() - max(
                self.published_at.get(("account", account), 0),
                self.published_at.get(("portfolio", portfolio), 0),
            )


def readiness_wave(
    ledger: GuardianLedger,
    writer: PriorityGuardianWriter,
    offers: tuple[PolicyAdmission, ...],
    *,
    wait_seconds: float,
    started_ns: int | None = None,
    streaming: bool = False,
    signal: ReadinessSignal | None = None,
    incremental: bool = False,
    guarded: bool = False,
    warm: PreparedAccounts | None = None,
) -> tuple[tuple[QueuedOutcome, ...], list[dict[str, Any]]]:
    """Prepare outside the writer and submit each unchanged request once."""
    if warm is not None and (not guarded or warm._ledger is not ledger):
        raise ValueError("Warm projections require the same guarded ledger")
    if guarded and (not streaming or not isinstance(ledger, GuardedLedger)):
        raise ValueError("Guarded preparation requires streaming and GuardedLedger")
    keys = tuple(_account_key(offer.request.session.account) for offer in offers)
    # A cache lane serializes refreshes even when distinct accounts hash to the
    # same lane. Keep one existing cache per distinct account so an unrelated
    # slow refresh cannot make another account wait for the fallback timer.
    # Duplicate offers still share their account's cache and lane.
    caches = {key: PreparedAccounts(ledger, capacity=1, lanes=1) for key in set(keys)}
    original_started = perf_counter_ns() if started_ns is None else started_ns
    records: list[dict[str, Any]] = [{} for _ in offers]
    prepared_states: list[Any] = [None for _ in offers]

    # Take validated warm snapshots before shared offers start consuming
    # capacity. The canonical plan builder refreshes peer evidence on use.
    snapshots: dict[str, policy_ledger._ReadyAccount | None] = {}
    if warm is not None:
        if isinstance(ledger, FusedLedger):
            snapshots = ledger.take_snapshots(warm)
        else:
            snapshots = {
                key: warm.current(offer.request.session.account)
                for key, offer in zip(keys, offers, strict=True)
            }

    def prepare(index: int) -> tuple[PolicyAdmission, Any] | None:
        offer = offers[index]
        account = offer.request.session.account
        cache = caches[keys[index]]
        deadline = min(
            original_started + int(wait_seconds * 1_000_000_000),
            original_started
            + max(
                0, int((offer.request.expires_at - ledger._clock.now_utc()).total_seconds() * 1e9)
            ),
        )
        attempts = 0
        preparation_ns = 0
        waiting_ns = 0
        wake_delays: list[int] = []
        last_notification_ns: int | None = None
        while perf_counter_ns() < deadline and ledger._clock.now_utc() < offer.request.expires_at:
            account_key = keys[index]
            assert mapping is not None
            portfolio = mapping[index]
            assert portfolio is not None
            generation = signal.snapshot(account_key, portfolio) if signal is not None else (0, 0)
            attempts += 1
            before = perf_counter_ns()
            state = snapshots.get(account_key) if attempts == 1 and not records[index] else None
            if state is not None:
                records[index]["warm_hit"] = True
            elif cache.refresh(account):
                state = cache.current(account)
            if state is not None:
                candidate = offer.model_copy(
                    update={
                        "enrollment": state.enrollment_digest,
                        "checkpoint": state.checkpoint_digest,
                        "registry": state.exposure.own.digests[0],
                        "reconciliation": state.exposure.own.digests[1],
                    }
                )
                plan = None
                if isinstance(ledger, FusedLedger) and guarded and index in first:
                    plan = ledger.consume(candidate, state)
                    if plan is not None:
                        assert plan.records is not None
                        candidate = plan.records.admission
                        records[index]["eligibility_reused"] = True
                if plan is None:
                    plan = ledger._prepare_from_account(candidate, state)
                if plan is not None:
                    prepared_states[index] = state
                    preparation_ns += perf_counter_ns() - before
                    ready_at = perf_counter_ns()
                    records[index].update(
                        {
                            "attempts": attempts,
                            "prepared": True,
                            "elapsed_ns": ready_at - original_started,
                            "preparation_ns": preparation_ns,
                            "waiting_ns": waiting_ns,
                            "notification_wake_delay_ns": wake_delays,
                            "notification_to_ready_ns": (
                                ready_at - last_notification_ns
                                if last_notification_ns is not None
                                else None
                            ),
                        }
                    )
                    return candidate, plan
            preparation_ns += perf_counter_ns() - before
            before = perf_counter_ns()
            if signal is None:
                sleep(0.001)
            else:
                delay = signal.wait(
                    account_key,
                    portfolio,
                    generation,
                    min(0.05, max(0, (deadline - before) / 1e9)),
                )
                if delay is not None:
                    wake_delays.append(delay)
                    last_notification_ns = perf_counter_ns() - delay
            waiting_ns += perf_counter_ns() - before
        records[index].update(
            {
                "attempts": attempts,
                "prepared": False,
                "elapsed_ns": perf_counter_ns() - original_started,
                "preparation_ns": preparation_ns,
                "waiting_ns": waiting_ns,
                "notification_wake_delay_ns": wake_delays,
            }
        )
        return None

    # Routing is speculative. GuardedLedger checks the actual binding under lock.
    routes = tuple(
        state.budget.portfolio_id for key in keys if (state := snapshots.get(key)) is not None
    )
    mapping = (
        routes
        if isinstance(ledger, FusedLedger) and len(routes) == len(keys)
        else ledger._account_portfolios(keys)
    )
    if mapping is None or any(portfolio is None for portfolio in mapping):
        result = QueuedOutcome(LedgerResult("busy", "independent_order_unavailable"), None, None)
        return (result,) * len(offers), records

    first: set[int] = set()
    outcomes: list[QueuedOutcome | None] = [None] * len(offers)
    uncertain = False

    def submit(index: int, item: tuple[PolicyAdmission, Any] | None) -> bool:
        nonlocal uncertain
        if uncertain or item is None:
            reason = "prior_commit_uncertain" if uncertain else "benchmark_readiness_expired"
            outcomes[index] = QueuedOutcome(LedgerResult("busy", reason), None, None)
            return True
        candidate, plan = item
        original = offers[index]
        records[index]["submission_delay_ns"] = (
            perf_counter_ns() - original_started - records[index]["elapsed_ns"]
        )
        records[index].setdefault(
            "initial_submission_delay_ns", records[index]["submission_delay_ns"]
        )
        if streaming and not guarded:
            state = caches[keys[index]].current(original.request.session.account)
            if state is None or state.version != plan.versions:
                incremental_started = perf_counter_ns()
                updated = (
                    ledger._prepare_from_account(candidate, prepared_states[index])
                    if incremental and prepared_states[index] is not None
                    else None
                )
                if incremental:
                    records[index]["incremental_refresh_ns"] = (
                        perf_counter_ns() - incremental_started
                    )
                if updated is not None:
                    plan = updated
                    records[index]["incremental_refresh"] = True
                else:
                    records[index]["invalidated_before_submit"] = True
                    return False
        records[index]["ready_to_submit_ns"] = perf_counter_ns() - original_started
        if not guarded and ledger._account_portfolios((keys[index],)) != (mapping[index],):
            outcomes[index] = QueuedOutcome(
                LedgerResult("denied", "benchmark_portfolio_changed"), None, None
            )
            return True
        remaining = min(
            (original_started + int(wait_seconds * 1_000_000_000) - perf_counter_ns()) / 1e9,
            (original.request.expires_at - ledger._clock.now_utc()).total_seconds(),
        )
        if remaining <= 0:
            outcomes[index] = QueuedOutcome(
                LedgerResult("denied", "benchmark_readiness_expired"), None, None
            )
            return True

        # A maintenance job can publish between submission and writer pickup.
        # Only this private sentinel means no authorization was attempted.
        stale = LedgerResult("busy", "benchmark_projection_superseded")

        def commit(
            candidate: PolicyAdmission = candidate, plan: Any = plan, index: int = index
        ) -> LedgerResult:
            if (
                perf_counter_ns() >= original_started + int(wait_seconds * 1_000_000_000)
                or ledger._clock.now_utc() >= candidate.request.expires_at
            ):
                return LedgerResult("denied", "benchmark_readiness_expired")
            if isinstance(ledger, FusedLedger) and guarded:
                with projection_guard(mapping[index], keys[index], plan.versions, stale, True):
                    return ledger.measured_reserve(candidate, plan, records[index])
            with (
                projection_guard(mapping[index], keys[index], plan.versions, stale, guarded),
                patch.object(
                    ledger, "_integrated_authorization", wraps=ledger._integrated_authorization
                ) as integrated,
                patch.object(
                    ledger, "_evaluate_admission", wraps=ledger._evaluate_admission
                ) as cold,
            ):
                result = ledger._reserve(
                    candidate.request,
                    require_managed=True,
                    admission=candidate,
                    prepared=plan,
                    require_preflight=True,
                    admission_deadline=candidate.request.expires_at,
                )
                records[index]["integrated_calls"] = integrated.call_count
                records[index]["canonical_recalculations"] = cold.call_count
                records[index]["prepared_consumed"] = (
                    integrated.call_count == 1 and cold.call_count == 0
                )
                return result

        note = writer._submit(commit, protective=False, timeout=min(remaining, 5))
        if note.result is stale:
            records[index].setdefault("superseded_jobs", []).append(
                {"queue_ns": note.queue_ns, "operation_ns": note.operation_ns}
            )
            return False
        records[index]["submitted"] = True
        records[index]["plan_supplied"] = True
        records[index]["invalidated"] = note.result.reason == "preflight_invalidated"
        outcomes[index] = note
        uncertain = note.result.status == "unknown"
        return True

    def refresh(index: int) -> tuple[PolicyAdmission, Any] | None:
        first_elapsed = records[index]["elapsed_ns"]
        first_attempts = records[index]["attempts"]
        first_preparation = records[index]["preparation_ns"]
        first_waiting = records[index]["waiting_ns"]
        first_wakes = records[index]["notification_wake_delay_ns"]
        item = prepare(index)
        records[index].setdefault("initial_preparation_ns", first_elapsed)
        records[index]["attempts"] += first_attempts
        records[index]["preparation_ns"] += first_preparation
        records[index]["waiting_ns"] += first_waiting
        records[index]["notification_wake_delay_ns"] = (
            first_wakes + records[index]["notification_wake_delay_ns"]
        )
        return item

    # Avoid speculative plans that a prior shared reservation will invalidate.
    # Only the first pending member of each portfolio may consume a worker.
    successors: dict[int, int] = {}
    heads: dict[str | None, int] = {}
    if guarded:
        for index in reversed(range(len(offers))):
            domain = mapping[index]
            if domain in heads:
                successors[index] = heads[domain]
            heads[domain] = index
        first.update(heads.values())
        if len(heads) == 1:
            for index in range(len(offers)):
                item = None if uncertain else prepare(index)
                while not submit(index, item):
                    item = refresh(index)
            assert all(outcome is not None for outcome in outcomes)
            return tuple(outcome for outcome in outcomes if outcome is not None), records

    with ThreadPoolExecutor(max_workers=min(len(offers), 2 if guarded else 8)) as workers:
        starts = sorted(heads.values()) if guarded else list(range(len(offers)))
        futures = {workers.submit(prepare, index): index for index in starts}
        if not streaming:
            prepared = {index: future.result() for future, index in futures.items()}
            for index in range(len(offers)):
                submit(index, prepared[index])
        else:
            pending = set(futures)
            ready: dict[int, tuple[PolicyAdmission, Any] | None] = {}
            while pending or ready:
                if pending:
                    completed, pending = wait(pending, return_when=FIRST_COMPLETED)
                    for future in completed:
                        ready[futures[future]] = future.result()
                while True:
                    eligible = [
                        index
                        for index in ready
                        if not any(
                            earlier < index
                            and mapping[earlier] == mapping[index]
                            and outcomes[earlier] is None
                            for earlier in range(index)
                        )
                    ]
                    if not eligible:
                        break
                    index = min(eligible)
                    if not submit(index, ready.pop(index)):
                        future = workers.submit(refresh, index)
                        futures[future] = index
                        pending.add(future)
                    elif index in successors:
                        following = successors[index]
                        if uncertain:
                            ready[following] = None
                        else:
                            future = workers.submit(prepare, following)
                            futures[future] = following
                            pending.add(future)
    assert all(outcome is not None for outcome in outcomes)
    return tuple(outcome for outcome in outcomes if outcome is not None), records


def scoped_witness(
    db: sqlite3.Connection, key: str, portfolio: str, *, needs_members: bool
) -> tuple[tuple[int, int, int], tuple[tuple[str, int], ...]]:
    own = versions(db, key, portfolio)
    if not needs_members:
        return own, ()
    members = tuple(
        (str(row[0]), int(row[1]))
        for row in db.execute(
            """SELECT a.id,COALESCE(v.value,0) FROM accounts a
               LEFT JOIN admission_versions v ON v.scope='account' AND v.key=a.id
               WHERE a.portfolio_id=? ORDER BY a.id""",
            (portfolio,),
        )
    )
    return own, members


class ScopedLedger(GuardianLedger):
    """Use the canonical builder with a scoped, time-checked cache key."""

    _benchmark_context_at: datetime | None = None
    _benchmark_expiry_misses = 0

    def _exposure_context_cached(
        self,
        db: sqlite3.Connection,
        key: str,
        enrollment: Any,
        projection: Any,
        checkpoint: Any,
        budget: Any,
        at: datetime,
        evidence: Any,
    ) -> tuple[Any, str]:
        portfolio = budget.portfolio_id
        # Check the same constituent scope and half-open publication windows
        # before asking the canonical builder to reuse an immutable context.
        invalid = db.execute(
            """SELECT CASE WHEN e.state='ready' AND e.expires<=? THEN 1 ELSE 0 END AS expired
               FROM accounts a LEFT JOIN verified_exposure e
                 ON e.account=a.id AND e.portfolio=a.portfolio_id
               WHERE a.portfolio_id=? AND
                 (e.account IS NULL OR e.state<>'ready' OR e.as_of<>? OR e.currency<>?
                  OR e.starts>? OR e.expires<=?) ORDER BY expired DESC LIMIT 1""",
            (
                stamp(at),
                portfolio,
                stamp(checkpoint.latest.observation.event_at),
                budget.currency,
                stamp(at),
                stamp(at),
            ),
        ).fetchone()
        if invalid is not None:
            if invalid[0]:
                with self._exposure_context_cache_lock:
                    self._benchmark_expiry_misses += 1
            return (
                None,
                "reconciliation_pending"
                if reconciliation_pending(db, portfolio, at)
                else "exposure_unreconciled",
            )
        needs_members = any(
            isinstance(rule.claim.check, MeasurementCheck)
            and rule.claim.check.topic == "portfolio_risk"
            for rule in (*projection.policy.provider, *projection.policy.internal)
        )
        with self._exposure_context_cache_lock:
            regressed = self._benchmark_context_at is not None and at < self._benchmark_context_at
            if not regressed:
                self._benchmark_context_at = at
        scope = (
            # A backwards read inside a valid publication window rebuilds
            # canonically. It cannot hit a context validated at a later time.
            object()
            if regressed
            else (
                projection.policy.revision_digest,
                budget.currency,
                scoped_witness(db, key, portfolio, needs_members=needs_members),
            )
        )
        token = _scope.set(scope)
        try:
            return super()._exposure_context_cached(
                db, key, enrollment, projection, checkpoint, budget, at, evidence
            )
        finally:
            _scope.reset(token)

    def _prepare_from_account(
        self, admission: PolicyAdmission, state: policy_ledger._ReadyAccount
    ) -> Any:
        with self._exposure_context_cache_lock:
            latest = self._benchmark_context_at
        token = _ready.set(state if latest is not None and state.at >= latest else None)
        witness = _read_witness.set(None)
        try:
            return super()._prepare_from_account(admission, state)
        finally:
            _read_witness.reset(witness)
            _ready.reset(token)


_ProjectionGuard = tuple[str, str, tuple[int, int, int], LedgerResult]
_projection_guard: ContextVar[_ProjectionGuard | None] = ContextVar(
    "benchmark_projection_guard", default=None
)


@contextmanager
def projection_guard(
    portfolio: str | None,
    key: str,
    expected: tuple[int, int, int],
    stale: LedgerResult,
    enabled: bool,
) -> Iterator[None]:
    if not enabled:
        yield
        return
    assert portfolio is not None
    token = _projection_guard.set((portfolio, key, expected, stale))
    try:
        yield
    finally:
        _projection_guard.reset(token)


class GuardedLedger(ScopedLedger):
    """Check the prepared version after BEGIN IMMEDIATE, before authorization."""

    def _write(self, operation: Callable[[sqlite3.Connection], LedgerResult]) -> LedgerResult:
        guard = _projection_guard.get()
        if guard is None:
            return super()._write(operation)
        portfolio, key, expected, stale = guard

        def checked(db: sqlite3.Connection) -> LedgerResult:
            row = db.execute("SELECT portfolio_id FROM accounts WHERE id=?", (key,)).fetchone()
            if row is None or row[0] != portfolio:
                return LedgerResult("denied", "benchmark_portfolio_changed")
            if versions(db, key, portfolio) != expected:
                return stale
            return operation(db)

        return super()._write(checked)


_calls: ContextVar[Counter[str] | None] = ContextVar("offer_calls", default=None)
_capture: ContextVar[list[PreparedAdmission] | None] = ContextVar("eligibility", default=None)
_connection: ContextVar[tuple[GuardianLedger, sqlite3.Connection] | None] = ContextVar(
    "writer_connection", default=None
)


class FusedWriter(PriorityGuardianWriter):
    """Keep one writer connection on its owning thread until shutdown."""

    def _run(self) -> None:
        with ExitStack() as stack:
            try:
                db = stack.enter_context(self._ledger._connect())
            except sqlite3.Error, ValueError:
                # Normal submission still opens and checks its own connection.
                super()._run()
                return
            token = _connection.set((self._ledger, db))
            try:
                super()._run()
            finally:
                _connection.reset(token)


class FusedLedger(GuardedLedger):
    """Reuse one canonical eligibility calculation within the same simulated instant."""

    def __init__(
        self, path: Path, clock: Clock, trust: IntegrationTrust, *, busy_ms: int = 200
    ) -> None:
        super().__init__(path, clock, trust, busy_ms=busy_ms)
        self._offers: dict[str, PreparedAdmission] = {}
        self._warm: PreparedAccounts | None = None
        self._snapshots: dict[str, policy_ledger._ReadyAccount | None] = {}

    def measured_reserve(
        self, candidate: PolicyAdmission, plan: PreparedAdmission, record: dict[str, Any]
    ) -> LedgerResult:
        calls: Counter[str] = Counter()
        token = _calls.set(calls)
        try:
            result = self._reserve(
                candidate.request,
                require_managed=True,
                admission=candidate,
                prepared=plan,
                require_preflight=True,
                admission_deadline=candidate.request.expires_at,
            )
        finally:
            _calls.reset(token)
        record["integrated_calls"] = calls["integrated"]
        record["canonical_recalculations"] = calls["cold"]
        record["prepared_consumed"] = calls["integrated"] == 1 and calls["cold"] == 0
        return result

    def _integrated_authorization(self, *args: Any, **kwargs: Any) -> Any:
        calls = _calls.get()
        if calls is not None:
            calls["integrated"] += 1
        result = super()._integrated_authorization(*args, **kwargs)
        # The canonical writer passes prepared as its ninth argument. Refuse
        # replacement authority if the transaction still owns pre-encoded bytes.
        plan = args[8] if len(args) > 8 else kwargs.get("prepared")
        if plan is not None and plan.records is not None and result[0] is not None:
            if result[0] is not plan.authorization or result[1] is not plan.proof:
                raise ValueError("Encoded authorization superseded")
        return result

    def _evaluate_admission(self, *args: Any, **kwargs: Any) -> Any:
        calls = _calls.get()
        if calls is not None:
            calls["cold"] += 1
        return super()._evaluate_admission(*args, **kwargs)

    @contextmanager
    def _connect(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        slot = _connection.get()
        if create or slot is None or slot[0] is not self or _projection_guard.get() is None:
            with super()._connect(create=create) as db:
                yield db
            return
        # Nested operations and any job after an error use a fresh handle.
        _connection.set(None)
        db = slot[1]
        try:
            if (
                db.in_transaction
                or db.execute("PRAGMA journal_mode").fetchone()[0] != "delete"
                or db.execute("PRAGMA synchronous").fetchone()[0] != 3
                or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1
                or db.execute("PRAGMA trusted_schema").fetchone()[0] != 0
            ):
                raise sqlite3.OperationalError("Writer settings changed")
            yield db
        except BaseException:
            db.close()
            raise
        if db.in_transaction:
            db.close()
            raise sqlite3.OperationalError("Unfinished admission transaction")
        _connection.set(slot)

    def prime(self, warm: PreparedAccounts, ready: list[Any]) -> None:
        if warm._ledger is not self or len(ready) > 100:
            raise ValueError("Expected a bounded local wave")
        self._offers.clear()
        self._warm = warm
        self._snapshots = {
            _account_key(item.request.session.account): warm.current(item.request.session.account)
            for item in ready
        }

    def take_snapshots(
        self, warm: PreparedAccounts
    ) -> dict[str, policy_ledger._ReadyAccount | None]:
        snapshots = self._snapshots if self._warm is warm else {}
        self._snapshots = {}
        self._warm = None
        return snapshots

    def compatibility(self, candidate: PolicyAdmission) -> CompatibilityResult:
        captured: list[PreparedAdmission] = []
        token = _capture.set(captured)
        try:
            result = super().compatibility(candidate)
        finally:
            _capture.reset(token)
        if len(captured) == 1 and result.outcome in {"accept", "resize"}:
            key = _account_key(candidate.request.session.account)
            with self._exposure_context_cache_lock:
                if len(self._offers) < 100 or key in self._offers:
                    self._offers[key] = captured[0]
        return result

    def accept_reads(
        self,
        offers: list[PolicyAdmission],
        results: list[tuple[bool, str, PreparedAdmission | None]],
    ) -> None:
        plans: dict[str, PreparedAdmission] = {}
        for offer, (eligible, key, plan) in zip(offers, results, strict=True):
            if key != _account_key(offer.request.session.account):
                raise ValueError("Reader account mismatch")
            if eligible and plan is not None:
                if plan.proof.request_digest != record_digest(offer):
                    raise ValueError("Reader admission mismatch")
                commit = plan.authorization.commit
                if (
                    commit is None
                    or plan.records is None
                    or plan.records.admission != offer
                    or plan.records != PreparedRecords.encode(offer, commit, plan.proof)
                ):
                    raise ValueError("Reader record mismatch")
                plans[key] = plan
        if len(offers) > 100:
            raise ValueError("Reader capacity exceeded")
        self._offers = plans

    def consume(
        self, admission: PolicyAdmission, state: policy_ledger._ReadyAccount
    ) -> PreparedAdmission | None:
        key = _account_key(admission.request.session.account)
        with self._exposure_context_cache_lock:
            entry = self._offers.pop(key, None)
        if (
            entry is not None
            and entry.at == self._clock.now_utc()
            and state.budget.session == admission.request.session
            and entry.versions == state.version
            and entry.guardian_state == state.guardian_state
            and entry.account_used == state.account_used
            and entry.portfolio_used == state.portfolio_used
            and state.at <= entry.at < entry.proof.expires_at <= state.expires
            and entry.proof.request_digest == record_digest(admission)
        ):
            # The digest above covers the whole validated admission. Keep the
            # validated immutable copy as the owner of its encoded records.
            return entry
        return None


@contextmanager
def scoped_preflight() -> Iterator[Counter[str]]:
    """Install hooks in the standalone cell process, with thread-local scope."""
    counts: Counter[str] = Counter()

    def generation(db: sqlite3.Connection) -> Any:
        scope = _scope.get()
        return canonical_generation(db) if scope is None else scope

    def read_versions(db: sqlite3.Connection, key: str, portfolio: str) -> tuple[int, int, int]:
        current = versions(db, key, portfolio)
        if _ready.get() is not None:
            _read_witness.set((db, key, portfolio, current))
        return current

    def evaluate(
        db: sqlite3.Connection,
        key: str,
        admission: Any,
        enrolled: Any,
        projection: Any,
        checkpoint: Any,
        budget: Any,
        account_used: Any,
        portfolio_used: Any,
        at: datetime,
        lease: Any,
        expiry: datetime,
        **kwargs: Any,
    ) -> Any:
        state = _ready.get()
        if state is not None:
            # The ready state can only come from ScopedLedger's canonical
            # builder, which checked publication bounds at state.at. The
            # current preflight still checks the session, head and deadline.
            witness = _read_witness.get()
            if (
                state.at <= at < state.expires
                and witness == (db, key, budget.portfolio_id, state.version)
                and account_used == state.account_used
                and portfolio_used == state.portfolio_used
                and budget == state.budget
                and checkpoint == state.checkpoint
            ):
                kwargs["context"] = state.exposure
                counts["context_reused"] += 1
            else:
                counts["canonical_fallback"] += 1
        result = canonical_authorize(
            db,
            key,
            admission,
            enrolled,
            projection,
            checkpoint,
            budget,
            account_used,
            portfolio_used,
            at,
            lease,
            expiry,
            **kwargs,
        )
        captured = _capture.get()
        if (
            captured is not None
            and projection.mode == "manual"
            and not enrolled.watcher_sources
            and result.proof is not None
            and result.authorization is not None
            and result.authorization.commit is not None
        ):
            captured.append(
                PreparedAdmission(
                    versions=versions(db, key, budget.portfolio_id),
                    watcher_sources=(),
                    at=at,
                    authorization=result.authorization,
                    proof=result.proof,
                    account_used=account_used,
                    portfolio_used=portfolio_used,
                    portfolio_external=result.portfolio_external,
                    guardian_state=GuardianLedger._guardian_head(db, key),
                    records=PreparedRecords.encode(
                        admission, result.authorization.commit, result.proof
                    ),
                )
            )
            counts["eligibility_captured"] += 1
        return result

    with (
        patch.object(policy_ledger, "generation", generation),
        patch.object(policy_ledger, "versions", read_versions),
        patch.object(policy_ledger, "authorize_integrated", evaluate),
    ):
        yield counts


class GroupedLedger(GuardianLedger):
    """Verify intended cohort membership in the existing write transaction."""

    def _write_batch(
        self, operation: Callable[[sqlite3.Connection], list[LedgerResult]]
    ) -> list[LedgerResult]:
        witness = _cohort.get()
        if witness is None:
            return super()._write_batch(operation)
        expected, group_size = witness

        def write(db: sqlite3.Connection) -> list[LedgerResult]:
            keys = tuple(key for key, _ in expected)
            placeholders = ",".join("?" for _ in keys)
            actual = dict(
                db.execute(
                    f"SELECT id,portfolio_id FROM accounts WHERE id IN ({placeholders})", keys
                )
            )
            if actual != dict(expected):
                return [LedgerResult("denied", "benchmark_cohort_membership_changed")] * group_size
            return operation(db)

        return super()._write_batch(write)


def cohorts(
    keys: tuple[str, ...], portfolios: tuple[str | None, ...], cap: int
) -> tuple[tuple[int, ...], ...] | None:
    if None in portfolios or len(set(keys)) != len(keys):
        return None
    groups: dict[str | None, list[int]] = {}
    for index, portfolio in enumerate(portfolios):
        groups.setdefault(portfolio, []).append(index)
    if any(len(group) > cap for group in groups.values()):
        return None
    return tuple(tuple(group) for group in groups.values())


def reserve_cohorts(
    ledger: GroupedLedger,
    writer: PriorityGuardianWriter,
    offers: tuple[PolicyAdmission, ...],
    cap: int,
    *,
    before: Callable[[int], None] = lambda index: None,
) -> tuple[QueuedOutcome, ...]:
    keys = tuple(_account_key(offer.request.session.account) for offer in offers)
    mapping = ledger._account_portfolios(keys)
    groups = cohorts(keys, mapping, cap) if mapping is not None else None
    if groups is None or mapping is None:
        refused = QueuedOutcome(
            LedgerResult("denied", "benchmark_cohort_outside_bound"), None, None
        )
        return (refused,) * len(offers)
    results = [QueuedOutcome(LedgerResult("busy", "benchmark_unattempted"), None, None)] * len(
        offers
    )
    cache = PreparedAccounts(ledger)
    expected = tuple(
        (key, portfolio)
        for key, portfolio in zip(keys, mapping, strict=True)
        if portfolio is not None
    )
    for number, indices in enumerate(groups):
        before(number)
        members = tuple(offers[index] for index in indices)
        for member in members:
            cache.refresh(member.request.session.account)
        batch = cache.prepare(members)

        def commit(
            batch: _PreparedBatch = batch,
        ) -> tuple[LedgerResult, ...]:
            token = _cohort.set((expected, batch.size))
            try:
                return batch.commit()
            finally:
                _cohort.reset(token)

        note = writer._submit(commit, protective=False, timeout=5, batch_size=len(indices))
        outcome = note.batch or (note.result,) * len(indices)
        if len(outcome) != len(indices):
            if len(outcome) == 1 and outcome[0].reason in {
                "policy_batch_expired",
                "guardian_expired_at_commit",
            }:
                outcome *= len(indices)
            else:
                outcome = (LedgerResult("unknown", "benchmark_group_cardinality_uncertain"),) * len(
                    indices
                )
        for index, result in zip(indices, outcome, strict=True):
            results[index] = replace(
                note, result=result, batch=(), completed_ns=note.completed_ns or perf_counter_ns()
            )
        if any(
            result.status == "unknown" or result.reason == "benchmark_cohort_membership_changed"
            for result in outcome
        ):
            break
    return tuple(results)


@dataclass(frozen=True)
class ReplayClock:
    at: datetime

    def now_utc(self) -> datetime:
        return self.at

    def monotonic_ns(self) -> int:
        return perf_counter_ns()


class ShadowReplay:
    """Capture immutable store cuts outside the offer windows and compare later."""

    def __init__(self, path: Path, shadow: dict[str, Any]) -> None:
        self.path = path
        self.shadow = shadow
        self.samples: list[tuple[GuardianLedger, GuardianLedger, Any, Any, Any]] = []
        self.capture_ns = 0

    def snapshot(self, ledger: GuardianLedger, label: str) -> GuardianLedger:
        started = perf_counter_ns()
        output = self.path.with_suffix(f".{label}.sqlite")
        with ledger._connect() as source, closing(sqlite3.connect(output)) as snapshot:
            source.backup(snapshot)
        self.capture_ns += perf_counter_ns() - started
        return GuardianLedger(output, ReplayClock(ledger._clock.now_utc()), ledger.trust)

    def replay(self) -> int:
        started = perf_counter_ns()
        for before, after, original, successor, row in self.samples:
            reference = self.shadow["capture"](before, original)
            observation = self.shadow["compare"](after, original, successor, reference)
            if row["status"] == "unknown":
                observation = replace(
                    observation,
                    outcome="withheld",
                    reason="original_terminal_uncertain",
                    expires=None,
                )
            row["shadow"] = {
                "original_terminal": {"status": row["status"], "reason": row["reason"]},
                "original_capture": asdict(reference.decision),
                "original_admission": reference.admission,
                "successor_admission": self.shadow["record_digest"](successor),
                "comparison": asdict(observation),
            }
        return perf_counter_ns() - started
