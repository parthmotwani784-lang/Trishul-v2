"""Durable Guardian records and the common SQLite admission veto."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256

from ..contracts.guardian import GuardianObservation, GuardianPolicy, GuardianState
from ..contracts.policy_integration import Checkpoint, PolicyAdmission
from ..contracts.risk import RiskRequest
from ..contracts.types import Contract, decode_contract, exact_decimal, utc_datetime

SCHEMA = (
    """CREATE TABLE guardian_policy (
        account TEXT PRIMARY KEY REFERENCES accounts(id),
        digest TEXT NOT NULL REFERENCES integration_records(digest)
    ) STRICT""",
    """CREATE TABLE guardian_state (
        account TEXT PRIMARY KEY REFERENCES accounts(id),
        digest TEXT NOT NULL REFERENCES integration_records(digest),
        shared_until TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE guardian_observations (
        account TEXT NOT NULL REFERENCES accounts(id), session TEXT NOT NULL,
        sequence INTEGER NOT NULL, digest TEXT NOT NULL REFERENCES integration_records(digest),
        PRIMARY KEY(account,session,sequence)
    ) STRICT""",
    """CREATE TABLE guardian_history (
        account TEXT NOT NULL REFERENCES accounts(id), revision INTEGER NOT NULL,
        digest TEXT NOT NULL UNIQUE REFERENCES integration_records(digest),
        PRIMARY KEY(account,revision)
    ) STRICT""",
    """CREATE TABLE guardian_protective (
        account TEXT NOT NULL REFERENCES accounts(id), request TEXT NOT NULL, target TEXT NOT NULL,
        intent TEXT NOT NULL UNIQUE REFERENCES integration_records(digest),
        status TEXT NOT NULL CHECK(status IN
            ('queued','claimed','unknown','partial','applied','reconciled','expired')),
        evidence TEXT NOT NULL REFERENCES integration_records(digest),
        PRIMARY KEY(account,request)
    ) STRICT""",
    """CREATE UNIQUE INDEX guardian_one_active_target ON guardian_protective(account,target)
        WHERE status NOT IN ('reconciled','expired')""",
    """CREATE INDEX guardian_pending_outcome ON guardian_protective(account,status)""",
    """CREATE TABLE guardian_protective_history (
        id INTEGER PRIMARY KEY, intent TEXT NOT NULL REFERENCES guardian_protective(intent),
        status TEXT NOT NULL, evidence TEXT NOT NULL REFERENCES integration_records(digest), at TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE guardian_admission_proofs (
        account TEXT NOT NULL, intent TEXT NOT NULL,
        state TEXT NOT NULL REFERENCES integration_records(digest), expires TEXT NOT NULL,
        PRIMARY KEY(account,intent), FOREIGN KEY(account,intent) REFERENCES reservations(account,intent)
    ) STRICT""",
)


def stamp(at: datetime) -> str:
    return at.isoformat(timespec="microseconds")


def record[T: Contract](db: sqlite3.Connection, digest: str, kind: type[T]) -> T:
    row = db.execute(
        "SELECT payload,kind FROM integration_records WHERE digest=?", (digest,)
    ).fetchone()
    if row is None or row[1] != kind.__name__ or sha256(row[0]).hexdigest() != digest:
        raise ValueError("Guardian evidence integrity failure")
    return decode_contract(kind, row[0])


def unresolved_portfolio(db: sqlite3.Connection, portfolio: str) -> bool:
    return (
        db.execute(
            """SELECT 1 FROM accounts a WHERE a.portfolio_id=? AND
           (EXISTS(SELECT 1 FROM guardian_protective p WHERE p.account=a.id AND
            p.status IN ('claimed','unknown','partial','applied'))
           OR EXISTS(SELECT 1 FROM reservations r WHERE r.account=a.id AND r.status='unknown'))
           LIMIT 1""",
            (portfolio,),
        ).fetchone()
        is not None
    )


@dataclass(frozen=True, slots=True)
class GuardianClearance:
    state: str
    expires: datetime
    room: Decimal


def admission_guard(
    db: sqlite3.Connection,
    key: str,
    portfolio: str,
    request: RiskRequest,
    admission: PolicyAdmission,
    at: datetime,
) -> tuple[GuardianClearance | None, str]:
    saved = db.execute(
        """SELECT s.digest,p.digest FROM guardian_state s
           JOIN guardian_policy p ON p.account=s.account WHERE s.account=?""",
        (key,),
    ).fetchone()
    if saved is None:
        return None, "guardian_unavailable"
    state = record(db, saved[0], GuardianState)
    if state.session != request.session or state.mode != "healthy" or state.latch is not None:
        return None, "guardian_" + (state.mode if state.session == request.session else "fence")
    if state.policy != saved[1] or not state.at <= at < state.valid_until:
        return None, "guardian_stale_evidence"
    if state.observation is None:
        return None, "guardian_unavailable"
    observation = record(db, state.observation, GuardianObservation)
    policy = record(db, state.policy, GuardianPolicy)
    if (
        observation.session != request.session
        or policy.enrollment != admission.enrollment
        or (observation.checkpoint, observation.registry, observation.reconciliation)
        != (admission.checkpoint, admission.registry, admission.reconciliation)
        or observation.available_margin != request.snapshot.available_margin
        or not observation.connected
    ):
        return None, "guardian_evidence_changed"
    quote = next(
        (q for q in observation.quotes if q.instrument == request.signal.instrument_id), None
    )
    if quote is None:
        return None, "guardian_quote_unavailable"
    expiry = min(
        state.valid_until,
        quote.expires_at,
        quote.observed_at + timedelta(seconds=policy.max_evidence_age_seconds),
    )
    if (
        quote.observed_at != request.sizing.observed_at
        or request.sizing.entry != (quote.ask if request.signal.side == "buy" else quote.bid)
        or not quote.observed_at <= at < expiry
    ):
        return None, "guardian_quote_stale_or_changed"
    stale = db.execute(
        """SELECT 1 FROM accounts a LEFT JOIN guardian_state s ON s.account=a.id
           WHERE a.portfolio_id=? AND (s.account IS NULL OR s.shared_until<=?) LIMIT 1""",
        (portfolio, stamp(at)),
    ).fetchone()
    if stale is not None or unresolved_portfolio(db, portfolio):
        return None, "guardian_portfolio_uncertain"
    peers = db.execute(
        """SELECT min(s.shared_until) FROM accounts a
           JOIN guardian_state s ON s.account=a.id WHERE a.portfolio_id=?""",
        (portfolio,),
    ).fetchone()
    if peers is None or peers[0] is None:
        return None, "guardian_portfolio_uncertain"
    expiry = min(expiry, utc_datetime(peers[0]))
    amounts = db.execute(
        """SELECT a.reserved,a.committed,e.external FROM accounts a
           JOIN verified_exposure e ON a.id=e.account AND e.state='ready' WHERE a.id=?""",
        (key,),
    ).fetchone()
    if amounts is None:
        return None, "guardian_exposure_unavailable"
    checkpoint = record(db, admission.checkpoint, Checkpoint)
    limits = tuple(
        limit.allowance - limit.loss
        for limit in (*checkpoint.policies, checkpoint.legacy_daily, checkpoint.legacy_overall)
        if limit is not None
    )
    if not limits:
        return None, "guardian_drawdown_unavailable"
    room = (
        min(limits)
        - sum((exact_decimal(value) for value in amounts), Decimal(0))
        - policy.drawdown_buffer
    )
    if room <= 0:
        return None, "guardian_internal_drawdown_buffer"
    return GuardianClearance(saved[0], expiry, room), "guardian_healthy"
