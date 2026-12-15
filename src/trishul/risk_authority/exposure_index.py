"""Exact, transactionally invalidated exposure materialization for the candidate."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256

from ..contracts.identity import SessionIdentity
from ..contracts.policy_integration import Enrollment, ExposureFeed, ExposureMember
from ..contracts.rule_evidence import record_digest
from ..contracts.types import canonical_bytes, decode_contract, exact_decimal, utc_datetime
from .integration_store import get

SCHEMA = (
    "CREATE TABLE risk_generation (id INTEGER PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL) STRICT",
    "INSERT INTO risk_generation VALUES(1,0)",
    "CREATE INDEX accounts_by_portfolio ON accounts(portfolio_id,id)",
    """CREATE TABLE risk_rebuilds (
        account TEXT PRIMARY KEY REFERENCES accounts(id), cursor TEXT NOT NULL REFERENCES integration_records(digest)
    ) STRICT""",
    """CREATE TABLE verified_exposure (
        account TEXT PRIMARY KEY REFERENCES accounts(id), portfolio TEXT NOT NULL,
        enrollment TEXT NOT NULL, session TEXT NOT NULL, registry TEXT NOT NULL,
        reconciliation TEXT NOT NULL, sequence INTEGER NOT NULL, as_of TEXT NOT NULL,
        starts TEXT NOT NULL, expires TEXT NOT NULL, currency TEXT NOT NULL,
        external TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('ready','reconcile','scope'))
    ) STRICT""",
    "CREATE INDEX verified_exposure_portfolio ON verified_exposure(portfolio,state,as_of,expires)",
    """CREATE TABLE verified_exposure_groups (
        account TEXT NOT NULL REFERENCES verified_exposure(account), kind TEXT NOT NULL,
        label TEXT NOT NULL, count INTEGER NOT NULL, quantity TEXT NOT NULL, liability TEXT NOT NULL,
        PRIMARY KEY(account,kind,label)
    ) STRICT""",
    """CREATE TABLE verified_portfolio (
        portfolio TEXT PRIMARY KEY REFERENCES portfolios(id), external TEXT NOT NULL
    ) STRICT""",
)

# Observe actual mutations, including alternate reporting/reconciliation entry points.
INPUTS = (
    "accounts",
    "portfolios",
    "reservations",
    "account_profiles",
    "session_leases",
    "conflicts",
    "legacy_signals",
    "integration_enrollments",
    "integration_feeds",
    "integration_checkpoints",
    "integration_holds",
    "policy_lineage",
    "policy_baselines",
)
INVALIDATE = {
    "account_profiles": "scope",
    "session_leases": "scope",
    "integration_enrollments": "scope",
    "reservations": "reconcile",
    "integration_feeds": "reconcile",
}


def install(db: sqlite3.Connection) -> None:
    for sql in SCHEMA:
        db.execute(sql)
    for table in INPUTS:
        for event, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            status = INVALIDATE.get(table)
            # Skip invalidation for reservations INSERT - install_scoped handles exposure state
            if table == "reservations" and event == "INSERT":
                invalidation = ""
            else:
                invalidation = (
                    f"UPDATE verified_exposure SET state='{status}' WHERE account={row}.account;"
                    if status
                    else ""
                )
            db.execute(
                f"""CREATE TRIGGER risk_gen_{table}_{event.lower()} AFTER {event} ON {table}
                BEGIN
                  UPDATE risk_generation SET value=value+1 WHERE id=1;
                  {invalidation}
                END"""
            )


def generation(db: sqlite3.Connection) -> int:
    row = db.execute("SELECT value FROM risk_generation WHERE id=1").fetchone()
    if row is None or type(row[0]) is not int:
        raise ValueError("Risk generation unavailable")
    return row[0]


@dataclass(frozen=True, slots=True)
class IndexedExposure:
    refs: tuple[str, str]
    source: ExposureFeed
    external: Decimal
    ends: datetime


def stamp(at: datetime) -> str:
    return utc_datetime(at).isoformat(timespec="microseconds")


def publish(
    db: sqlite3.Connection,
    key: str,
    enrollment: Enrollment,
    session: SessionIdentity,
    feed_refs: tuple[str, str],
    at: datetime,
    expires: datetime,
) -> None:
    registry = get(db, feed_refs[0], ExposureFeed)
    account = db.execute("SELECT portfolio_id FROM accounts WHERE id=?", (key,)).fetchone()
    if registry is None or account is None or expires <= at:
        raise ValueError("Verified exposure lost its scope")
    portfolio = account[0]
    external = sum((item.risk for item in registry.members if item.kind == "position"), Decimal(0))
    old = db.execute(
        "SELECT portfolio,external FROM verified_exposure WHERE account=?", (key,)
    ).fetchone()
    total = db.execute(
        "SELECT external FROM verified_portfolio WHERE portfolio=?", (portfolio,)
    ).fetchone()
    if old is not None and (old[0] != portfolio or total is None):
        raise ValueError("Exposure contribution lost portfolio lineage")
    revised = (exact_decimal(total[0]) if total else Decimal(0)) + external
    if old is not None:
        revised -= exact_decimal(old[1])
    if revised < 0:
        raise ValueError("Negative verified portfolio total")
    db.execute(
        """INSERT INTO verified_portfolio VALUES(?,?) ON CONFLICT(portfolio)
           DO UPDATE SET external=excluded.external""",
        (portfolio, format(revised, "f")),
    )
    db.execute(
        """INSERT INTO verified_exposure VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'ready')
           ON CONFLICT(account) DO UPDATE SET portfolio=excluded.portfolio,
           enrollment=excluded.enrollment,session=excluded.session,registry=excluded.registry,
           reconciliation=excluded.reconciliation,sequence=excluded.sequence,as_of=excluded.as_of,
           starts=excluded.starts,expires=excluded.expires,currency=excluded.currency,
           external=excluded.external,state='ready'""",
        (
            key,
            portfolio,
            record_digest(enrollment),
            record_digest(session),
            *feed_refs,
            registry.sequence,
            stamp(registry.as_of),
            stamp(at),
            stamp(expires),
            registry.currency,
            format(external, "f"),
        ),
    )
    db.executemany(
        "DELETE FROM internal_exposure WHERE account=? AND intent=?",
        ((key, m.obligation) for m in registry.members if m.kind == "reservation"),
    )
    summary: dict[tuple[str, str], tuple[int, Decimal, Decimal]] = {}
    for member in registry.members:
        for dimension in (
            ("kind", member.kind),
            ("idea", member.group),
            ("instrument", member.instrument_id),
        ):
            count, qty, risk = summary.get(dimension, (0, Decimal(0), Decimal(0)))
            summary[dimension] = count + 1, qty + member.quantity, risk + member.risk
    db.execute("DELETE FROM verified_exposure_groups WHERE account=?", (key,))
    db.executemany(
        "INSERT INTO verified_exposure_groups VALUES(?,?,?,?,?,?)",
        (
            (key, kind, label, n, format(qty, "f"), format(risk, "f"))
            for (kind, label), (n, qty, risk) in sorted(summary.items())
        ),
    )


def account_exposure(
    db: sqlite3.Connection,
    key: str,
    enrollment: Enrollment,
    session: SessionIdentity,
    at: datetime,
) -> IndexedExposure | None:
    row = db.execute(
        """SELECT registry,reconciliation,external,expires,sequence
           FROM verified_exposure WHERE account=? AND enrollment=? AND session=?
           AND starts<=? AND expires>? AND state='ready'""",
        (key, record_digest(enrollment), record_digest(session), stamp(at), stamp(at)),
    ).fetchone()
    if row is None:
        return None
    source = get(db, row[0], ExposureFeed)
    if source is None or source.sequence != row[4]:
        raise ValueError("Verified exposure source unavailable")
    return IndexedExposure((row[0], row[1]), source, exact_decimal(row[2]), utc_datetime(row[3]))


def portfolio_exposure(
    db: sqlite3.Connection,
    portfolio: str,
    own: str,
    at: datetime,
    as_of: datetime,
    currency: str,
    *,
    need_members: bool,
) -> tuple[Decimal, datetime, tuple[ExposureMember, ...], str] | None:
    rows = db.execute(
        """SELECT a.id,e.registry,e.reconciliation,e.expires,e.state,e.as_of,e.currency,e.starts
           FROM accounts a LEFT JOIN verified_exposure e ON a.id=e.account AND e.portfolio=a.portfolio_id
           WHERE a.portfolio_id=? ORDER BY a.id""",
        (portfolio,),
    ).fetchall()
    now, observed = stamp(at), stamp(as_of)
    if not rows or any(
        r[4] != "ready" or r[5:7] != (observed, currency) or not r[7] <= now < r[3] for r in rows
    ):
        return None
    owners = sorted(rows, key=lambda r: (r[0] != own, r[0]))
    references = "".join(r[1] + r[2] for r in owners)
    members = []
    if need_members:
        for row in owners:
            feed = get(db, row[1], ExposureFeed)
            if feed is None:
                raise ValueError("Portfolio member evidence unavailable")
            local = internal_members(db, row[0])
            references += "".join(record_digest(item) for item in local)
            for member in (*sorted(feed.members, key=lambda item: item.obligation), *local):
                identity = sha256((row[0] + "|" + member.obligation).encode("ascii")).hexdigest()
                members.append(
                    member if row[0] == own else member.model_copy(update={"obligation": identity})
                )
    total = db.execute(
        "SELECT external FROM verified_portfolio WHERE portfolio=?", (portfolio,)
    ).fetchone()
    if total is None:
        raise ValueError("Portfolio contribution sum missing")
    return (
        exact_decimal(total[0]),
        utc_datetime(min(row[3] for row in rows)),
        tuple(members),
        sha256(references.encode("ascii")).hexdigest(),
    )


def reconciliation_pending(db: sqlite3.Connection, portfolio: str, at: datetime) -> bool:
    now = stamp(at)
    return (
        db.execute(
            """SELECT 1 FROM verified_exposure WHERE portfolio=? AND state='reconcile'
           AND starts<=? AND expires>? LIMIT 1""",
            (portfolio, now, now),
        ).fetchone()
        is not None
    )


# Versions cover writable admission inputs. Append-only content is bound by digest.
ACCOUNT_INPUTS = (
    ("accounts", "id"),
    ("reservations", "account"),
    ("account_profiles", "account"),
    ("session_leases", "account"),
    ("conflicts", "account"),
    ("legacy_signals", "account"),
    ("integration_enrollments", "account"),
    ("integration_checkpoints", "account"),
    ("integration_holds", "account"),
    ("policy_lineage", "account"),
    ("verified_exposure", "account"),
)

PORTFOLIO_INPUTS = (
    ("portfolios", "{row}.id"),
    ("accounts", "{row}.portfolio_id"),
    ("verified_exposure", "{row}.portfolio"),
)


def install_scoped(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS admission_versions (
        scope TEXT NOT NULL, key TEXT NOT NULL, value INTEGER NOT NULL,
        PRIMARY KEY(scope,key)
    ) STRICT""")
    db.execute("""CREATE TABLE IF NOT EXISTS internal_exposure (
        account TEXT NOT NULL, intent TEXT NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(account,intent),
        FOREIGN KEY(account,intent) REFERENCES reservations(account,intent)
    ) STRICT""")
    # Do not drop risk_gen_% triggers - they are managed by install() and needed for generation counter
    for scope, inputs in (
        ("account", tuple((table, "{row}." + key) for table, key in ACCOUNT_INPUTS)),
        ("portfolio", PORTFOLIO_INPUTS),
        ("baseline", (("policy_baselines", "'approved'"),)),
    ):
        for table, key in inputs:
            for event, rows in (
                ("INSERT", ("NEW",)),
                ("UPDATE", ("OLD", "NEW")),
                ("DELETE", ("OLD",)),
            ):
                changes = " ".join(
                    f"""INSERT INTO admission_versions VALUES('{scope}',{key.format(row=row)},1)
                    ON CONFLICT(scope,key) DO UPDATE SET value=value+1;"""
                    for row in rows
                )
                db.execute(
                    f"""CREATE TRIGGER IF NOT EXISTS version_{scope}_{table}_{event.lower()}
                    AFTER {event} ON {table} BEGIN {changes} END"""
                )
    for table, status in INVALIDATE.items():
        for event, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            if table == "reservations" and event == "INSERT":
                continue
            remove = (
                f"DELETE FROM internal_exposure WHERE account={row}.account AND intent={row}.intent;"
                if table == "reservations"
                else ""
            )
            db.execute(
                f"""CREATE TRIGGER IF NOT EXISTS exposure_{table}_{event.lower()}
                AFTER {event} ON {table} BEGIN
                  UPDATE verified_exposure SET state='{status}' WHERE account={row}.account;
                  {remove}
                END"""
            )


def versions(db: sqlite3.Connection, account: str, portfolio: str) -> tuple[int, int, int]:
    version = tuple(
        int(value)
        for value in db.execute(
            """SELECT COALESCE(a.value,0), COALESCE(p.value,0), COALESCE(b.value,0)
               FROM (SELECT 1)
               LEFT JOIN admission_versions a ON a.scope='account' AND a.key=?
               LEFT JOIN admission_versions p ON p.scope='portfolio' AND p.key=?
               LEFT JOIN admission_versions b ON b.scope='baseline' AND b.key='approved'""",
            (account, portfolio),
        ).fetchone()
    )
    return version[0], version[1], version[2]


def remember_internal(db: sqlite3.Connection, key: str, member: ExposureMember) -> None:
    db.execute(
        "INSERT INTO internal_exposure VALUES(?,?,?)",
        (key, member.obligation, canonical_bytes(member)),
    )


def internal_members(db: sqlite3.Connection, key: str) -> tuple[ExposureMember, ...]:
    return tuple(
        decode_contract(ExposureMember, row[0])
        for row in db.execute(
            "SELECT payload FROM internal_exposure WHERE account=? ORDER BY intent", (key,)
        )
    )
