"""Durable, single-host offline watcher registry, leases, and review history."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Literal

from ..contracts.rule_evidence import ActorScope, record_digest
from ..contracts.ruleswatcher import (
    AffectedBinding,
    Budget,
    CaptureRecord,
    ChangeSet,
    DiscoveryProposal,
    ResearchSeed,
    Source,
    SourceHealth,
    Task,
    UnsupportedFinding,
    WatchDecision,
    WatchReview,
)
from ..contracts.types import Contract, canonical_bytes, decode_contract, utc_datetime
from ..ports.clock import Clock
from ..rule_evidence.store import EvidenceStore, _commit, _stamp
from .content import Document, Extracted, checked_extraction, discovery_links, inert_document
from .registry import physical_key, reviewed_url
from .transport import MAX_DECODED, Retrieved, Validator, address, permit_url

QUEUE_MAX = 256
ATTEMPTS_PER_SLOT = 3
LEASE_TIME = timedelta(seconds=120)
HOST_SPACING = timedelta(seconds=2)
SCHEMA = (
    "CREATE TABLE watch_version (version INTEGER PRIMARY KEY CHECK(version=1)) STRICT",
    "INSERT INTO watch_version VALUES(1)",
    "CREATE TABLE watch_config (budget TEXT PRIMARY KEY) STRICT",
    """CREATE TABLE watch_records (
        kind TEXT NOT NULL, digest TEXT PRIMARY KEY, payload BLOB NOT NULL
    ) STRICT""",
    """CREATE TABLE watch_sources (
        id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
        digest TEXT NOT NULL UNIQUE REFERENCES watch_records(digest), host TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE watch_jobs (
        key TEXT PRIMARY KEY, source TEXT NOT NULL REFERENCES watch_records(digest),
        task TEXT NOT NULL, slot TEXT NOT NULL, due TEXT NOT NULL, priority INTEGER NOT NULL,
        host TEXT NOT NULL, state TEXT NOT NULL, attempt INTEGER NOT NULL,
        owner TEXT, fence INTEGER NOT NULL, until TEXT, reason TEXT,
        UNIQUE(source,task,slot)
    ) STRICT""",
    "CREATE INDEX watch_due ON watch_jobs(state,priority,due,key)",
    """CREATE TABLE watch_cursor (
        source TEXT NOT NULL, task TEXT NOT NULL, slot TEXT NOT NULL,
        PRIMARY KEY(source,task)
    ) STRICT""",
    """CREATE TABLE watch_hosts (
        host TEXT PRIMARY KEY, last_start TEXT NOT NULL, lease_key TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE watch_budget (
        day TEXT PRIMARY KEY, attempts INTEGER NOT NULL, extracts INTEGER NOT NULL,
        tokens INTEGER NOT NULL, money INTEGER NOT NULL
    ) STRICT""",
    """CREATE TABLE watch_captures (
        digest TEXT PRIMARY KEY REFERENCES watch_records(digest),
        body BLOB, document BLOB, route TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE watch_health (
        source TEXT PRIMARY KEY, last_capture TEXT, evidence_capture TEXT, validated TEXT, validated_semantic TEXT,
        etag TEXT, modified TEXT, final_url TEXT, observation TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE watch_outbox (
        seq INTEGER PRIMARY KEY, topic TEXT NOT NULL, digest TEXT NOT NULL,
        UNIQUE(topic,digest)
    ) STRICT""",
    """CREATE TABLE watch_discoveries (
        key TEXT PRIMARY KEY, digest TEXT NOT NULL REFERENCES watch_records(digest)
    ) STRICT""",
    """CREATE TABLE watch_changes (
        subject TEXT PRIMARY KEY, source TEXT NOT NULL, semantic TEXT NOT NULL,
        previous_capture TEXT NOT NULL, UNIQUE(source,semantic,previous_capture)
    ) STRICT""",
    """CREATE TABLE watch_reviews (
        seq INTEGER PRIMARY KEY, line TEXT NOT NULL, operation TEXT NOT NULL UNIQUE,
        digest TEXT NOT NULL UNIQUE REFERENCES watch_records(digest)
    ) STRICT""",
)
DEFAULT_BUDGET = Budget(
    schema_version=1,
    attempts_per_day=100,
    extracts_per_day=20,
    tokens_per_day=0,
    currency_microunits_per_day=0,
)


RECEIPT_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS watch_runs (
        id INTEGER PRIMARY KEY, lease TEXT NOT NULL, fence INTEGER NOT NULL,
        source TEXT NOT NULL, previous TEXT, representation TEXT, opened TEXT NOT NULL
    ) STRICT""",
    "CREATE INDEX IF NOT EXISTS watch_runs_lease ON watch_runs(lease,id)",
    """CREATE TABLE IF NOT EXISTS watch_permits (
        id INTEGER PRIMARY KEY, run INTEGER NOT NULL REFERENCES watch_runs(id),
        url TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS watch_responses (
        id INTEGER PRIMARY KEY, run INTEGER NOT NULL REFERENCES watch_runs(id),
        route TEXT NOT NULL, status INTEGER NOT NULL, raw TEXT, etag TEXT, modified TEXT,
        sent_etag TEXT, sent_modified TEXT, format TEXT NOT NULL, discovery_body BLOB
    ) STRICT""",
    """CREATE TABLE IF NOT EXISTS watch_receipt_captures (
        capture TEXT PRIMARY KEY REFERENCES watch_captures(digest),
        run INTEGER NOT NULL UNIQUE REFERENCES watch_runs(id)
    ) STRICT""",
)


@dataclass(frozen=True, slots=True)
class Lease:
    key: str
    source: str
    task: Task
    owner: str
    fence: int
    attempt: int
    until: datetime


@dataclass(frozen=True, slots=True)
class Permit:
    result: Literal["granted", "wait", "budget", "denied"]
    wait_seconds: float = 0


@dataclass(frozen=True, slots=True)
class Checkpoint:
    last_capture: str | None
    evidence_capture: str | None
    raw_sha256: str | None
    semantic: str | None
    validator: Validator
    url: str | None


@dataclass(frozen=True, slots=True)
class Completed:
    capture: CaptureRecord
    body: bytes | None = None
    document: bytes | None = None
    extracted: Extracted | None = None
    change: ChangeSet | None = None
    discoveries: tuple[DiscoveryProposal, ...] = ()
    unsupported: UnsupportedFinding | None = None
    validator: Validator = Validator()
    route: tuple[str, ...] = ()
    retry_seconds: int | None = None


def _add(db: sqlite3.Connection, record: Contract) -> str:
    data = canonical_bytes(record)
    digest = sha256(data).hexdigest()
    db.execute(
        "INSERT OR IGNORE INTO watch_records VALUES(?,?,?)", (type(record).__name__, digest, data)
    )
    return digest


def _read[T: Contract](db: sqlite3.Connection, digest: str, model: type[T]) -> T | None:
    row = db.execute("SELECT kind,payload FROM watch_records WHERE digest=?", (digest,)).fetchone()
    if row is None or row[0] != model.__name__:
        return None
    raw: bytes = row[1]
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Corrupt watcher record")
    return decode_contract(model, raw)


def review_payload(review: WatchReview) -> str:
    # Exclude only the field carrying this digest.
    return record_digest(review.model_copy(update={"request_digest": "0" * 64}))


def _slot(source: str, task: Task, now: datetime, active: bool) -> datetime:
    seed = int(sha256((source + task).encode("ascii")).hexdigest()[:12], 16)
    if task == "audit":
        phase = timedelta(seconds=seed % (28 * 86400))
        first = datetime(now.year, now.month, 1, tzinfo=UTC)
        if first + phase > now:
            prior = first - timedelta(days=1)
            first = datetime(prior.year, prior.month, 1, tzinfo=UTC)
        return first + phase
    period = 7 * 86400 if task == "discover" else (21600 if active else 86400)
    offset = seed % period
    seconds = int(now.timestamp())
    return datetime.fromtimestamp(((seconds - offset) // period) * period + offset, UTC)


class WatchStore(EvidenceStore):
    def __init__(
        self,
        path: Path,
        clock: Clock,
        actors: tuple[ActorScope, ...] = (),
        *,
        budget: Budget = DEFAULT_BUDGET,
        format_attestations: tuple[tuple[str, str, str], ...] = (),
        busy_ms: int = 200,
    ):
        super().__init__(path, clock, actors, busy_ms=busy_ms)
        self.budget = Budget.model_validate(budget)
        self._formats = frozenset(format_attestations)

    @staticmethod
    def _check_watch(db: sqlite3.Connection) -> None:
        if db.execute("SELECT version FROM watch_version").fetchall() != [(1,)]:
            raise ValueError("Unsupported watcher database extension")

    def enable_watcher(self) -> None:
        with self._connect("rw") as db:
            db.execute("BEGIN IMMEDIATE")
            self._check(db)
            if (
                db.execute("SELECT 1 FROM sqlite_schema WHERE name='watch_version'").fetchone()
                is None
            ):
                for statement in SCHEMA:
                    db.execute(statement)
                db.execute("INSERT INTO watch_config VALUES(?)", (record_digest(self.budget),))
            self._check_watch(db)
            self._check_budget_config(db)
            for statement in RECEIPT_SCHEMA:
                db.execute(statement)
            _commit(db)

    def _check_budget_config(self, db: sqlite3.Connection) -> None:
        if db.execute("SELECT budget FROM watch_config").fetchall() != [
            (record_digest(self.budget),)
        ]:
            raise ValueError("Watcher budget differs from pinned database configuration")

    @contextmanager
    def _txn(self, *, readonly: bool = False) -> Iterator[tuple[sqlite3.Connection, datetime]]:
        with self._connect("ro" if readonly else "rw") as db:
            db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
            self._check(db)
            self._check_watch(db)
            self._check_budget_config(db)
            yield db, utc_datetime(self._clock.now_utc())
            if not readonly:
                _commit(db)

    def import_seeds(self, seeds: tuple[ResearchSeed, ...]) -> int:
        with self._txn() as (db, _):
            for seed in seeds:
                _add(db, seed)
            return len(seeds)

    def seeds(self) -> tuple[ResearchSeed, ...]:
        with self._txn(readonly=True) as (db, _):
            rows = db.execute(
                "SELECT payload,digest FROM watch_records WHERE kind='ResearchSeed' ORDER BY digest"
            )
            seeds = []
            for payload, digest in rows:
                if sha256(payload).hexdigest() != digest:
                    raise ValueError("Corrupt watcher seed")
                seeds.append(decode_contract(ResearchSeed, payload))
            return tuple(seeds)

    def _authorized(self, review: WatchReview, scope: str, now: datetime) -> bool:
        return (
            review.scope == scope
            and review.issued_at <= now < review.expires_at
            and review.request_digest == review_payload(review)
            and self._actor(review.proposer, "proposer", scope)
            and self._actor(review.reviewer, "reviewer", scope)
        )

    def _decision(
        self, db: sqlite3.Connection, line: str, review: WatchReview, now: datetime
    ) -> str:
        at = utc_datetime(self._clock.now_utc())
        if not now <= at < review.expires_at:
            raise ValueError("Expired at watcher commit boundary")
        decision = WatchDecision(
            schema_version=1, review=review, decided_at=at, authorizes_new_risk=False
        )
        digest = _add(db, decision)
        db.execute(
            "INSERT INTO watch_reviews(line,operation,digest) VALUES(?,?,?)",
            (line, review.operation, digest),
        )
        return digest

    def _replay(self, db: sqlite3.Connection, review: WatchReview) -> str | None:
        row = db.execute(
            "SELECT digest FROM watch_reviews WHERE operation=?", (review.operation,)
        ).fetchone()
        if row is None:
            return None
        decision = _read(db, row[0], WatchDecision)
        if decision is None or decision.review != review:
            raise ValueError("Watcher operation identity conflict")
        return str(row[0])

    def register(self, source: Source, approval: WatchReview) -> str:
        source = Source.model_validate(source)
        approval = WatchReview.model_validate(approval)
        url = reviewed_url(source)
        if source.url != url:
            raise ValueError("Source requires canonical URL")
        digest = record_digest(source)
        with self._txn() as (db, now):
            if (
                approval.action != "register"
                or approval.subject != digest
                or source.authored_by != approval.proposer
            ):
                raise ValueError("Invalid source review")
            existing = self._replay(db, approval)
            if existing is not None:
                return digest
            if not self._authorized(approval, source.scope.policy_scope, now):
                raise ValueError("Invalid source review")
            prior = db.execute(
                "SELECT revision,digest FROM watch_sources WHERE id=?", (source.source_id,)
            ).fetchone()
            expected = (1, None) if prior is None else (prior[0] + 1, prior[1])
            if (
                source.revision,
                source.predecessor,
            ) != expected or approval.predecessor != expected[1]:
                raise ValueError("Source predecessor conflict")
            for other_id, other_digest in db.execute("SELECT id,digest FROM watch_sources"):
                other = _read(db, other_digest, Source)
                if other is None:
                    raise ValueError("Missing source")
                if other_id == source.source_id:
                    if other.scope != source.scope:
                        raise ValueError("Cannot change source scope in place")
                elif (
                    other.enabled and source.enabled and physical_key(other) == physical_key(source)
                ):
                    raise ValueError("Identical scoped source already registered")
            _add(db, source)
            db.execute(
                """INSERT INTO watch_sources VALUES(?,?,?,?) ON CONFLICT(id)
                   DO UPDATE SET revision=excluded.revision,digest=excluded.digest,host=excluded.host""",
                (source.source_id, source.revision, digest, address(url).host),
            )
            if prior is not None:
                db.execute(
                    "UPDATE watch_jobs SET state='done',reason='source_superseded' WHERE source=? AND state!='done'",
                    (prior[1],),
                )
            self._decision(db, "source:" + source.source_id, approval, now)
            return digest

    def current_source(self, source_id: str, policy_scope: str) -> Source | None:
        """Read the exact current registry record under the owning policy scope."""
        with self._txn(readonly=True) as (db, _):
            row = db.execute("SELECT digest FROM watch_sources WHERE id=?", (source_id,)).fetchone()
            source = _read(db, row[0], Source) if row else None
            return source if source and source.scope.policy_scope == policy_scope else None

    def registration_result(self, source: Source, review: WatchReview) -> str | None:
        """Lookup only. Return the exact committed decision for this registered source."""
        digest = record_digest(source)
        if (
            review.action != "register"
            or review.subject != digest
            or review.scope != source.scope.policy_scope
            or review.proposer != source.authored_by
            or review.predecessor != source.predecessor
            or review.request_digest != review_payload(review)
        ):
            raise ValueError("Invalid original registration lookup")
        with self._txn(readonly=True) as (db, now):
            row = db.execute(
                "SELECT line,digest FROM watch_reviews WHERE operation=?", (review.operation,)
            ).fetchone()
            if row is None:
                return None
            decision = _read(db, row[1], WatchDecision)
            if (
                row[0] != "source:" + source.source_id
                or decision is None
                or decision.review != review
                or not review.issued_at <= decision.decided_at < review.expires_at
                or decision.decided_at > now
                or _read(db, digest, Source) != source
            ):
                raise ValueError("Invalid retained registration evidence")
            return str(row[1])

    def _source(self, db: sqlite3.Connection, digest: str, now: datetime) -> Source | None:
        current = db.execute("SELECT 1 FROM watch_sources WHERE digest=?", (digest,)).fetchone()
        source = _read(db, digest, Source) if current else None
        if (
            source is None
            or not source.enabled
            or source.rights == "blocked"
            or not source.effective.covers(now)
        ):
            return None
        approved = db.execute(
            "SELECT digest FROM watch_reviews WHERE line=? ORDER BY seq DESC LIMIT 1",
            ("source:" + source.source_id,),
        ).fetchone()
        decision = _read(db, approved[0], WatchDecision) if approved is not None else None
        if (
            decision is None
            or decision.review.action != "register"
            or decision.review.subject != digest
            or decision.review.predecessor != source.predecessor
            or decision.decided_at > now
            or not self._authorized(decision.review, source.scope.policy_scope, decision.decided_at)
        ):
            return None
        return source

    def source(self, lease: Lease) -> Source | None:
        with self._txn(readonly=True) as (db, now):
            return self._source(db, lease.source, now) if self._valid(db, lease, now) else None

    def enqueue(self) -> int:
        with self._txn() as (db, now):
            self._recover(db, now)
            jobs = []
            for digest, host in db.execute("SELECT digest,host FROM watch_sources"):
                source = self._source(db, digest, now)
                if source is None:
                    continue
                active = source.priority == "active_mandatory"
                tasks: tuple[Task, ...] = ("refresh", "audit")
                if source.role in {"official_root", "help_center", "sitemap"}:
                    tasks += ("discover",)
                for task in tasks:
                    due_slot = _slot(source.source_id, task, now, active)
                    if due_slot < source.effective.start:
                        continue
                    priority = (
                        (0 if active else 1)
                        if task == "refresh"
                        else (2 if task == "discover" else 3)
                    )
                    jobs.append((priority, _stamp(due_slot), digest, task, host))
            queued = 0
            for priority, slot, digest, job, host in sorted(jobs):
                prior = db.execute(
                    "SELECT slot FROM watch_cursor WHERE source=? AND task=?", (digest, job)
                ).fetchone()
                if prior is not None and slot <= prior[0]:
                    continue
                if db.execute(
                    "SELECT 1 FROM watch_jobs WHERE source=? AND task=? AND state='leased'",
                    (digest, job),
                ).fetchone():
                    continue
                db.execute(
                    """UPDATE watch_jobs SET state='done',reason='coalesced'
                       WHERE source=? AND task=? AND state='pending' AND slot<?""",
                    (digest, job, slot),
                )
                if (
                    db.execute("SELECT COUNT(*) FROM watch_jobs WHERE state!='done'").fetchone()[0]
                    >= QUEUE_MAX
                ):
                    db.execute(
                        """INSERT INTO watch_health(source,observation) VALUES(?,'budget_exhausted')
                           ON CONFLICT(source) DO UPDATE SET observation=excluded.observation""",
                        (digest,),
                    )
                    continue
                key = sha256(f"{digest}:{job}:{slot}".encode("ascii")).hexdigest()
                db.execute(
                    """INSERT INTO watch_jobs(key,source,task,slot,due,priority,host,state,attempt,fence)
                       VALUES(?,?,?,?,?,?,?,'pending',0,0)""",
                    (key, digest, job, slot, slot, priority, host),
                )
                db.execute(
                    """INSERT INTO watch_cursor VALUES(?,?,?) ON CONFLICT(source,task)
                       DO UPDATE SET slot=excluded.slot""",
                    (digest, job, slot),
                )
                queued += 1
            return queued

    @staticmethod
    def _recover(db: sqlite3.Connection, now: datetime) -> None:
        expired = db.execute(
            "SELECT key,source,attempt FROM watch_jobs WHERE state='leased' AND until<=?",
            (_stamp(now),),
        ).fetchall()
        for key, source, attempt in expired:
            terminal = attempt >= ATTEMPTS_PER_SLOT
            db.execute(
                "UPDATE watch_jobs SET state=?,owner=NULL,until=NULL,reason='expired_lease' WHERE key=?",
                ("done" if terminal else "pending", key),
            )
            if terminal:
                db.execute(
                    """INSERT INTO watch_health(source,observation) VALUES(?,'transient')
                       ON CONFLICT(source) DO UPDATE SET observation='transient'""",
                    (source,),
                )

    def claim(self, owner: str) -> Lease | None:
        with self._txn() as (db, now):
            self._recover(db, now)
            active = db.execute("SELECT key,host FROM watch_jobs WHERE state='leased'").fetchall()
            if len(active) >= 2:
                return None
            hosts = {host for _, host in active}
            for key, source, task, attempt, fence, host in db.execute(
                """SELECT key,source,task,attempt,fence,host FROM watch_jobs
                   WHERE state='pending' AND due<=? ORDER BY priority,due,key""",
                (_stamp(now),),
            ).fetchall():
                if self._source(db, source, now) is None:
                    db.execute(
                        "UPDATE watch_jobs SET state='done',reason='source_unavailable' WHERE key=?",
                        (key,),
                    )
                    continue
                if host in hosts:
                    continue
                until = now + LEASE_TIME
                db.execute(
                    """UPDATE watch_jobs SET state='leased',owner=?,attempt=?,fence=?,until=?
                       WHERE key=?""",
                    (owner, attempt + 1, fence + 1, _stamp(until), key),
                )
                return Lease(key, source, task, owner, fence + 1, attempt + 1, until)
            return None

    @staticmethod
    def _valid(db: sqlite3.Connection, lease: Lease, now: datetime) -> bool:
        row = db.execute(
            """SELECT 1 FROM watch_jobs WHERE key=? AND source=? AND task=? AND owner=?
               AND fence=? AND attempt=? AND state='leased' AND until=? AND until>?""",
            (
                lease.key,
                lease.source,
                lease.task,
                lease.owner,
                lease.fence,
                lease.attempt,
                _stamp(lease.until),
                _stamp(now),
            ),
        ).fetchone()
        return row is not None

    @staticmethod
    def _budget(db: sqlite3.Connection, now: datetime) -> tuple[str, int, int, int, int]:
        day = now.date().isoformat()
        db.execute("INSERT OR IGNORE INTO watch_budget VALUES(?,0,0,0,0)", (day,))
        attempts, extracts, tokens, money = db.execute(
            "SELECT attempts,extracts,tokens,money FROM watch_budget WHERE day=?",
            (day,),
        ).fetchone()
        return day, attempts, extracts, tokens, money

    def request_permit(
        self,
        lease: Lease,
        host: str,
        *,
        run: int | None = None,
        target_url: str | None = None,
    ) -> Permit:
        with self._txn() as (db, now):
            src = self._source(db, lease.source, now)
            if (
                not self._valid(db, lease, now)
                or src is None
                or host not in {rule.host for rule in src.destinations}
            ):
                return Permit("denied")
            if run is not None:
                if target_url is None or permit_url(target_url, src.destinations).host != host:
                    raise ValueError("Permit destination mismatch")
                self._current_run(db, lease, run)
            elif target_url is not None:
                raise ValueError("Destination permit requires an active run")
            foreign = db.execute(
                "SELECT 1 FROM watch_jobs WHERE state='leased' AND until>? AND host=? AND key!=?",
                (_stamp(now), host, lease.key),
            ).fetchone()
            if foreign:
                return Permit("wait", 2)
            prior = db.execute(
                "SELECT last_start,lease_key FROM watch_hosts WHERE host=?", (host,)
            ).fetchone()
            if prior is not None:
                wait = utc_datetime(prior[0]) + HOST_SPACING - now
                if wait > timedelta(0):
                    return Permit("wait", wait.total_seconds())
                owner = db.execute(
                    "SELECT 1 FROM watch_jobs WHERE key=? AND state='leased' AND until>?",
                    (prior[1], _stamp(now)),
                ).fetchone()
                if owner and prior[1] != lease.key:
                    return Permit("wait", 2)
            day, used, _, _, _ = self._budget(db, now)
            if used >= self.budget.attempts_per_day:
                return Permit("budget")
            db.execute("UPDATE watch_budget SET attempts=attempts+1 WHERE day=?", (day,))
            db.execute(
                """INSERT INTO watch_hosts VALUES(?,?,?) ON CONFLICT(host)
                   DO UPDATE SET last_start=excluded.last_start,lease_key=excluded.lease_key""",
                (host, _stamp(now), lease.key),
            )
            if run is not None:
                db.execute("INSERT INTO watch_permits(run,url) VALUES(?,?)", (run, target_url))
            return Permit("granted")

    def extraction_permit(self, lease: Lease, *, tokens: int = 0, money: int = 0) -> bool:
        if type(tokens) is not int or type(money) is not int or tokens < 0 or money < 0:
            raise ValueError("Invalid extraction costs")
        with self._txn() as (db, now):
            if not self._valid(db, lease, now) or self._source(db, lease.source, now) is None:
                return False
            day, _, extracts, used_tokens, used_money = self._budget(db, now)
            if (
                extracts >= self.budget.extracts_per_day
                or used_tokens + tokens > self.budget.tokens_per_day
                or used_money + money > self.budget.currency_microunits_per_day
            ):
                return False
            db.execute(
                "UPDATE watch_budget SET extracts=extracts+1,tokens=tokens+?,money=money+? WHERE day=?",
                (tokens, money, day),
            )
            return True

    def usage(self, when: datetime) -> tuple[int, int, int, int]:
        with self._txn(readonly=True) as (db, _):
            row = db.execute(
                "SELECT attempts,extracts,tokens,money FROM watch_budget WHERE day=?",
                (utc_datetime(when).date().isoformat(),),
            ).fetchone()
            return (row[0], row[1], row[2], row[3]) if row else (0, 0, 0, 0)

    @staticmethod
    def _checkpoint(db: sqlite3.Connection, source: str) -> Checkpoint:
        row = db.execute(
            """SELECT last_capture,evidence_capture,etag,modified,final_url
               FROM watch_health WHERE source=?""",
            (source,),
        ).fetchone()
        if row is None:
            return Checkpoint(None, None, None, None, Validator(), None)
        body = _read(db, row[1], CaptureRecord) if row[1] is not None else None
        if row[1] is not None and (body is None or body.source_digest != source):
            raise ValueError("Invalid retained checkpoint")
        proven = (
            row[1] is not None
            and db.execute(
                "SELECT 1 FROM watch_receipt_captures WHERE capture=?",
                (row[1],),
            ).fetchone()
            is not None
        )
        return Checkpoint(
            row[0],
            row[1],
            body.raw_sha256 if body and proven else None,
            body.semantic_sha256 if body and proven else None,
            Validator(row[2], row[3]) if proven else Validator(),
            row[4] if proven else None,
        )

    def checkpoint(self, lease: Lease) -> Checkpoint:
        with self._txn(readonly=True) as (db, now):
            if not self._valid(db, lease, now):
                raise ValueError("Watcher lease lost")
            return self._checkpoint(db, lease.source)

    def begin_run(self, lease: Lease) -> tuple[int, Checkpoint]:
        with self._txn() as (db, now):
            if self._source(db, lease.source, now) is None or not self._valid(db, lease, now):
                raise ValueError("Watcher lease lost")
            prior = self._checkpoint(db, lease.source)
            row = db.execute(
                """INSERT INTO watch_runs(lease,fence,source,previous,representation,opened)
                   VALUES(?,?,?,?,?,?) RETURNING id""",
                (
                    lease.key,
                    lease.fence,
                    lease.source,
                    prior.last_capture,
                    prior.evidence_capture,
                    _stamp(now),
                ),
            ).fetchone()
            return int(row[0]), prior

    @staticmethod
    def _current_run(
        db: sqlite3.Connection, lease: Lease, run: int
    ) -> tuple[str | None, str | None, str]:
        record = db.execute(
            "SELECT id,fence,source,previous,representation,opened FROM watch_runs WHERE lease=? ORDER BY id DESC LIMIT 1",
            (lease.key,),
        ).fetchone()
        if record is None or tuple(record[:3]) != (run, lease.fence, lease.source):
            raise ValueError("Capture run has been replaced")
        return record[3], record[4], record[5]

    def note_response(self, lease: Lease, run: int, received: Retrieved, format_: str) -> None:
        with self._txn() as (db, now):
            source = self._source(db, lease.source, now)
            if source is None or not self._valid(db, lease, now):
                raise ValueError("Watcher lease lost")
            self._current_run(db, lease, run)
            permits = db.execute(
                "SELECT id,url FROM watch_permits WHERE run=? AND used=0 ORDER BY id",
                (run,),
            ).fetchall()
            if (
                not received.chain
                or len(received.chain) > 3
                or len(set(received.chain)) != len(received.chain)
                or tuple(row[1] for row in permits) != received.chain
                or received.url != received.chain[-1]
                or any(permit_url(url, source.destinations).url != url for url in received.chain)
                or received.status not in {200, 304}
                or (received.content is None) != (received.status == 304)
                or (received.content is not None and len(received.content) > MAX_DECODED)
            ):
                raise ValueError("Receipt does not match ordered approved hop permits")
            prior = self._checkpoint(db, lease.source)
            if received.status == 304 and (
                prior.url != received.url
                or prior.raw_sha256 is None
                or prior.validator != received.sent
                or not (received.sent.etag or received.sent.modified)
                or (
                    received.validator.etag is not None
                    and received.validator.etag != received.sent.etag
                )
                or (
                    received.validator.modified is not None
                    and received.validator.modified != received.sent.modified
                )
            ):
                raise ValueError("304 is not bound to the exact retained representation")
            raw = (
                sha256(received.content).hexdigest()
                if received.content is not None and source.rights == "synthetic_bytes"
                else None
            )
            db.execute(
                """INSERT INTO watch_responses(run,route,status,raw,etag,modified,sent_etag,sent_modified,format,discovery_body)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    run,
                    "\n".join(received.chain),
                    received.status,
                    raw,
                    received.validator.etag,
                    received.validator.modified,
                    received.sent.etag,
                    received.sent.modified,
                    format_,
                    received.content
                    if lease.task == "discover" and source.rights == "synthetic_bytes"
                    else None,
                ),
            )
            db.execute("UPDATE watch_permits SET used=1 WHERE run=?", (run,))

    def format_supported(self, format_: str, raw: bytes, parsed: bytes) -> bool:
        return (format_, sha256(raw).hexdigest(), sha256(parsed).hexdigest()) in self._formats

    def affected_bindings(
        self,
        source: Source,
        fixture: tuple[AffectedBinding, ...],
    ) -> tuple[AffectedBinding, ...]:
        return tuple(item for item in fixture if item.policy_scope == source.scope.policy_scope)

    def finish(self, lease: Lease, work: Completed, run: int) -> str:
        with self._txn() as (db, now):
            source = self._source(db, lease.source, now)
            if source is None or not self._valid(db, lease, now):
                raise ValueError("Watcher lease lost")
            previous, representation, opened = self._current_run(db, lease, run)
            committed = self._checkpoint(db, lease.source)
            capture = CaptureRecord.model_validate(work.capture)
            if (
                previous != committed.last_capture
                or representation != committed.evidence_capture
                or capture.previous_capture != representation
                or capture.observed_at < utc_datetime(opened)
            ):
                raise ValueError("Capture predecessor or chronology changed")
            prev = _read(db, previous, CaptureRecord) if previous else None
            if prev is not None and capture.observed_at < prev.observed_at:
                raise ValueError("Capture time regressed")
            self._validate_receipts(db, source, lease, work, run, committed)
            if (
                capture.source_digest != lease.source
                or capture.slot_key != lease.key
                or capture.observed_at > now
                or capture.retained != (work.body is not None)
            ):
                raise ValueError("Capture does not match lease")
            digest = record_digest(capture)
            self._validate_capture(work, source, digest)
            _add(db, capture)
            db.execute(
                "INSERT INTO watch_captures VALUES(?,?,?,?)",
                (digest, work.body, work.document, "\n".join(work.route)),
            )
            db.execute("INSERT INTO watch_receipt_captures VALUES(?,?)", (digest, run))
            if work.change is not None:
                self._record_proposal(db, work.change)
            for item in work.discoveries:
                if (
                    item.capture_digest != digest
                    or item.origin_source != lease.source
                    or item.scope != source.scope
                ):
                    raise ValueError("Discovery lineage mismatch")
                key = sha256((record_digest(item.scope) + item.url).encode("ascii")).hexdigest()
                if (
                    db.execute("SELECT 1 FROM watch_discoveries WHERE key=?", (key,)).fetchone()
                    is None
                ):
                    discovered = _add(db, item)
                    db.execute("INSERT INTO watch_discoveries VALUES(?,?)", (key, discovered))
                    db.execute(
                        "INSERT INTO watch_outbox(topic,digest) VALUES('discovery',?)",
                        (discovered,),
                    )
            if work.unsupported is not None:
                if (
                    work.unsupported.capture_digest != digest
                    or work.unsupported.source_digest != lease.source
                ):
                    raise ValueError("Unsupported capture lineage mismatch")
                db.execute(
                    "INSERT OR IGNORE INTO watch_outbox(topic,digest) VALUES('unsupported',?)",
                    (_add(db, work.unsupported),),
                )
            self._save_health(db, source, lease, work, digest)
            retry = (
                work.retry_seconds is not None
                and lease.attempt < ATTEMPTS_PER_SLOT
                and capture.result == "transient"
            )
            backoff = 30 * 2 ** (lease.attempt - 1) + int(lease.key[:4], 16) % 11
            due = now + timedelta(seconds=max(work.retry_seconds or 0, backoff))
            db.execute(
                "UPDATE watch_jobs SET state=?,owner=NULL,until=NULL,due=?,reason=? WHERE key=?",
                ("pending" if retry else "done", _stamp(due), capture.reason, lease.key),
            )
            return digest

    @staticmethod
    def _validate_receipts(
        db: sqlite3.Connection,
        source: Source,
        lease: Lease,
        work: Completed,
        run: int,
        prior: Checkpoint,
    ) -> None:
        capture = work.capture
        success = capture.result in {"changed", "noise", "unchanged", "not_modified", "discovered"}
        if not success:
            if work.route or work.body is not None or work.change is not None or work.discoveries:
                raise ValueError("A failed receipt cannot carry content or publish discoveries")
            return
        rows = db.execute(
            "SELECT route,status,raw,etag,modified,format,discovery_body FROM watch_responses WHERE run=? ORDER BY id",
            (run,),
        ).fetchall()
        if not rows or tuple(url for row in rows for url in row[0].splitlines()) != work.route:
            raise ValueError("Missing or reordered verified destination chain")
        end = rows[-1]
        if end[1] != capture.status_code or work.route[-1] != capture.final_url:
            raise ValueError("Capture does not match recorded response")
        if work.route[0] != source.url:
            raise ValueError("First destination differs from reviewed source")
        if capture.result == "discovered":
            if lease.task != "discover" or len(rows) > 8:
                raise ValueError("Discovery receipts do not match scheduled task")
            allowed = {source.url}
            derived = {}
            hosts = frozenset(rule.host for rule in source.destinations)
            for route, status, raw, _, _, format_, body in rows:
                chain = route.splitlines()
                if (
                    status != 200
                    or chain[0] not in allowed
                    or body is None
                    or sha256(body).hexdigest() != raw
                    or format_ not in {"html", "text", "sitemap"}
                ):
                    raise ValueError("Discovery traversal lacks verified parent evidence")
                document = inert_document(body, format_)
                for link, category in discovery_links(document, chain[-1], hosts):
                    allowed.add(link)
                    derived[link] = category
            if any(
                item.url == source.url or derived.get(item.url) != item.category
                for item in work.discoveries
            ):
                raise ValueError("Discovery claim is absent from retained responses")
            return
        if (
            lease.task == "discover"
            or len(rows) != 1
            or end[5] != source.format
            or (capture.result == "not_modified") != (end[1] == 304)
        ):
            raise ValueError("Receipt format, purpose or validators mismatch")
        if capture.result == "not_modified":
            if capture.raw_sha256 is not None or capture.semantic_sha256 != prior.semantic:
                raise ValueError("304 cannot introduce a representation")
        elif end[2] != capture.raw_sha256 or work.validator != Validator(end[3], end[4]):
            raise ValueError("Recorded response bytes or validators changed")
        if capture.result == "unchanged" and (end[2], capture.semantic_sha256) != (
            prior.raw_sha256,
            prior.semantic,
        ):
            raise ValueError("Unchanged response differs from retained evidence")
        if capture.result == "noise" and capture.semantic_sha256 != prior.semantic:
            raise ValueError("Noise cannot modify the checked semantics")
        if capture.result == "changed" and (
            work.change is None or capture.semantic_sha256 == prior.semantic
        ):
            raise ValueError("Changed response requires a distinct verified change")

    def _validate_capture(self, work: Completed, source: Source, digest: str) -> None:
        capture = work.capture
        if work.body is not None and (
            source.rights != "synthetic_bytes"
            or sha256(work.body).hexdigest() != capture.raw_sha256
        ):
            raise ValueError("Capture retention rights or bytes disagree")
        if work.document is not None and (work.body is None or work.extracted is None):
            raise ValueError("Document retention requires a linked extraction")
        if work.extracted is not None and (
            work.document is None
            or sha256(work.document).hexdigest() != work.extracted.claims.document_digest
            or work.extracted.semantic_digest != capture.semantic_sha256
        ):
            raise ValueError("Unbound extracted content")
        if work.extracted is not None and work.document is not None and work.body is not None:
            if (
                source.format in {"html", "text"}
                and inert_document(work.body, source.format).text != work.document
            ):
                raise ValueError("Inert document does not match retained body")
            if source.format in {"pdf", "dynamic"} and not self.format_supported(
                source.format,
                work.body,
                work.document,
            ):
                raise ValueError("Document lacks independently pinned fixture evidence")
            if checked_extraction(Document(work.document)) != work.extracted:
                raise ValueError("Retained extraction differs from verified spans")
        if work.change is not None and (
            work.extracted is None
            or work.change.capture_digest != digest
            or work.change.source_digest != capture.source_digest
            or work.change.previous_capture != capture.previous_capture
            or work.change.extracted != work.extracted.claims
            or work.change.semantic_digest != capture.semantic_sha256
        ):
            raise ValueError("Unbound change set")

    @staticmethod
    def _record_proposal(db: sqlite3.Connection, change: ChangeSet) -> None:
        if change.previous_capture is not None:
            prior = _read(db, change.previous_capture, CaptureRecord)
            if prior is None or prior.source_digest != change.source_digest:
                raise ValueError("Missing predecessor capture")
        existing = db.execute(
            """SELECT 1 FROM watch_changes WHERE source=? AND semantic=? AND previous_capture=?""",
            (change.source_digest, change.semantic_digest, change.previous_capture or ""),
        ).fetchone()
        if existing is None:
            subject = _add(db, change)
            db.execute(
                "INSERT INTO watch_changes VALUES(?,?,?,?)",
                (
                    subject,
                    change.source_digest,
                    change.semantic_digest,
                    change.previous_capture or "",
                ),
            )
            db.execute("INSERT INTO watch_outbox(topic,digest) VALUES('proposal',?)", (subject,))

    def _save_health(
        self,
        db: sqlite3.Connection,
        source: Source,
        lease: Lease,
        work: Completed,
        digest: str,
    ) -> None:
        capture = work.capture
        # Discovery stops at proposal generation. It does not refresh evidence or validators.
        if lease.task == "discover":
            return
        db.execute(
            """INSERT INTO watch_health(source,last_capture,observation) VALUES(?,?,?)
               ON CONFLICT(source) DO UPDATE SET last_capture=excluded.last_capture,
                                               observation=excluded.observation""",
            (lease.source, digest, capture.result),
        )
        if work.extracted is not None and source.rights == "synthetic_bytes":
            db.execute(
                """UPDATE watch_health SET evidence_capture=?,etag=?,modified=?,final_url=?,
                       validated=CASE WHEN validated_semantic=? THEN ? ELSE validated END
                   WHERE source=?""",
                (
                    digest,
                    work.validator.etag,
                    work.validator.modified,
                    capture.final_url,
                    capture.semantic_sha256,
                    _stamp(capture.observed_at),
                    lease.source,
                ),
            )

        elif capture.result == "unchanged" and capture.raw_sha256 is not None:
            previous = (
                _read(db, capture.previous_capture, CaptureRecord)
                if capture.previous_capture
                else None
            )
            if (
                previous is None
                or previous.raw_sha256 != capture.raw_sha256
                or previous.semantic_sha256 != capture.semantic_sha256
            ):
                raise ValueError("Identical response did not match retained representation")
            db.execute(
                """UPDATE watch_health SET etag=?,modified=?,final_url=?,
                       validated=CASE WHEN validated_semantic=? THEN ? ELSE validated END
                   WHERE source=?""",
                (
                    work.validator.etag,
                    work.validator.modified,
                    capture.final_url,
                    capture.semantic_sha256,
                    _stamp(capture.observed_at),
                    lease.source,
                ),
            )

    def health(self, source: str) -> SourceHealth:
        with self._txn(readonly=True) as (db, now):
            registered = self._source(db, source, now)
            row = db.execute(
                """SELECT validated,validated_semantic,evidence_capture,observation
                   FROM watch_health WHERE source=?""",
                (source,),
            ).fetchone()
            checked = utc_datetime(row[0]) if row is not None and row[0] is not None else None
            latest = _read(db, row[2], CaptureRecord) if row is not None and row[2] else None
            until = (
                checked + timedelta(seconds=registered.fresh_seconds)
                if checked and registered
                else None
            )
            hold = (
                until is None
                or now >= until
                or latest is None
                or latest.semantic_sha256 != row[1]
                or row[3] in {"blocked", "invalid", "missing", "unsupported"}
            )
            return SourceHealth(
                schema_version=1,
                source_digest=source,
                recorded_at=now,
                last_validated_at=checked,
                fresh_until=until,
                observation=row[3] if row else None,
                hold_recommended=hold,
                authorizes_new_risk=False,
            )

    def outbox(self) -> tuple[tuple[int, str, str], ...]:
        with self._txn(readonly=True) as (db, _):
            return tuple(db.execute("SELECT seq,topic,digest FROM watch_outbox ORDER BY seq"))

    def get[T: Contract](self, digest: str, model: type[T]) -> T | None:
        with self._txn(readonly=True) as (db, _):
            return _read(db, digest, model)

    def _review_effect(
        self,
        db: sqlite3.Connection,
        source: Source,
        change: ChangeSet,
        review: WatchReview,
        now: datetime,
        decision: str,
    ) -> None:
        """Extension hook for a co-located offline authority."""

    def review_change(self, review: WatchReview) -> str:
        review = WatchReview.model_validate(review)
        with self._txn() as (db, now):
            existing = self._replay(db, review)
            if existing is not None:
                return existing
            change = _read(db, review.subject, ChangeSet)
            source = self._source(db, change.source_digest, now) if change is not None else None
            if (
                change is None
                or source is None
                or review.action == "register"
                or not self._authorized(review, source.scope.policy_scope, now)
            ):
                raise ValueError("Invalid change review")
            line = "change:" + source.source_id
            head = db.execute(
                "SELECT digest FROM watch_reviews WHERE line=? ORDER BY seq DESC LIMIT 1",
                (line,),
            ).fetchone()
            if (head[0] if head else None) != review.predecessor:
                raise ValueError("Change review predecessor conflict")
            previous = _read(db, head[0], WatchDecision) if head is not None else None
            if previous is not None and previous.decided_at > now:
                raise ValueError("Review chronology conflict")
            if review.action == "revoke" and (
                previous is None
                or previous.review.subject != review.subject
                or previous.review.action not in {"approve", "rollback"}
            ):
                raise ValueError("Revocation requires the currently reviewed proposal")
            if review.action == "rollback":
                target = db.execute(
                    "SELECT 1 FROM watch_reviews WHERE line=? AND digest=?",
                    (line, review.rollback_target),
                ).fetchone()
                original = (
                    _read(db, review.rollback_target, WatchDecision)
                    if target and review.rollback_target
                    else None
                )
                if (
                    original is None
                    or original.review.subject != review.subject
                    or original.review.action != "approve"
                    or review.rollback_target == review.predecessor
                ):
                    raise ValueError("Rollback requires an earlier approval on this lineage")
            decision = self._decision(db, line, review, now)
            if review.action in {"approve", "rollback"}:
                current = db.execute(
                    "SELECT evidence_capture FROM watch_health WHERE source=?",
                    (change.source_digest,),
                ).fetchone()
                current_capture = (
                    _read(db, current[0], CaptureRecord) if current and current[0] else None
                )
                if (
                    current_capture is None
                    or current_capture.semantic_sha256 != change.semantic_digest
                    or now >= current_capture.observed_at + timedelta(seconds=source.fresh_seconds)
                ):
                    raise ValueError("Reviewed evidence is stale or superseded")
                db.execute(
                    "UPDATE watch_health SET validated=?,validated_semantic=? WHERE source=?",
                    (
                        _stamp(current_capture.observed_at),
                        change.semantic_digest,
                        change.source_digest,
                    ),
                )
            else:
                db.execute(
                    "UPDATE watch_health SET validated_semantic=NULL WHERE source=?",
                    (change.source_digest,),
                )
            self._review_effect(db, source, change, review, now, decision)
            db.execute("INSERT INTO watch_outbox(topic,digest) VALUES('review',?)", (decision,))
            return decision
