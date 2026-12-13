"""Additive co-located policy state for the integrated candidate ledger."""

import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

from ..contracts.policy_integration import Enrollment, IntegrationTrust
from ..contracts.rule_evidence import ReviewApproval, record_digest
from ..contracts.rule_policy import PolicyChange, PolicyDraft
from ..contracts.ruleswatcher import AffectedBinding, CaptureRecord, ChangeSet, Source, WatchReview
from ..contracts.types import Contract, canonical_bytes, decode_contract, utc_datetime
from ..ports.clock import Clock
from ..rule_evidence.policies import PolicyStore
from ..rule_evidence.store import WriteResult
from ..ruleswatcher.store import Completed, Lease, WatchStore, _read
from .ledger import CandidateLedger
from .ledger_schema import APPLICATION_ID, GUARDIAN_VERSION, INTEGRATED_VERSION

EXTENSION = (
    "CREATE TABLE integration_meta (trust TEXT PRIMARY KEY) STRICT",
    """CREATE TABLE integration_records (
        kind TEXT NOT NULL, digest TEXT PRIMARY KEY, payload BLOB NOT NULL
    ) STRICT""",
    """CREATE TABLE integration_enrollments (
        account TEXT PRIMARY KEY REFERENCES accounts(id), scope TEXT NOT NULL,
        digest TEXT NOT NULL REFERENCES integration_records(digest)
    ) STRICT""",
    """CREATE TABLE integration_reviews (
        id TEXT PRIMARY KEY, subject TEXT NOT NULL, approval TEXT NOT NULL REFERENCES integration_records(digest)
    ) STRICT""",
    """CREATE TABLE integration_events (
        account TEXT NOT NULL REFERENCES accounts(id), sequence INTEGER NOT NULL, event_id TEXT NOT NULL,
        digest TEXT NOT NULL REFERENCES integration_records(digest),
        PRIMARY KEY(account,sequence), UNIQUE(account,event_id)
    ) STRICT""",
    """CREATE TABLE integration_checkpoints (
        account TEXT PRIMARY KEY REFERENCES accounts(id), digest TEXT NOT NULL REFERENCES integration_records(digest)
    ) STRICT""",
    """CREATE TABLE integration_feeds (
        account TEXT NOT NULL REFERENCES accounts(id), feed TEXT NOT NULL,
        sequence INTEGER NOT NULL, digest TEXT NOT NULL REFERENCES integration_records(digest),
        PRIMARY KEY(account,feed)
    ) STRICT""",
    """CREATE TABLE integration_holds (
        id INTEGER PRIMARY KEY, account TEXT NOT NULL REFERENCES accounts(id), token TEXT NOT NULL UNIQUE,
        reason TEXT NOT NULL, at TEXT NOT NULL, evidence TEXT
    ) STRICT""",
    "CREATE INDEX integration_hold_order ON integration_holds(account,id)",
    """CREATE TABLE policy_admission_proofs (
        account TEXT NOT NULL, intent TEXT NOT NULL, admission_digest TEXT NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(account,intent), FOREIGN KEY(account,intent) REFERENCES reservations(account,intent)
    ) STRICT""",
    """CREATE TABLE integration_archives (
        id INTEGER PRIMARY KEY, digest TEXT NOT NULL UNIQUE REFERENCES integration_records(digest)
    ) STRICT""",
    """CREATE TABLE integration_archive_fingerprints (
        fingerprint TEXT PRIMARY KEY, archive TEXT NOT NULL REFERENCES integration_records(digest)
    ) STRICT""",
)


def integration_check(db: sqlite3.Connection, trust: str) -> None:
    application, version = CandidateLedger._version(db)
    if application != APPLICATION_ID or version not in {INTEGRATED_VERSION, GUARDIAN_VERSION}:
        raise ValueError("Integrated ledger version required")
    if [tuple(row) for row in db.execute("SELECT trust FROM integration_meta")] != [(trust,)]:
        raise ValueError("Integrated trust configuration mismatch")


def put(db: sqlite3.Connection, value: Contract) -> str:
    payload = canonical_bytes(value)
    digest = sha256(payload).hexdigest()
    db.execute(
        "INSERT OR IGNORE INTO integration_records VALUES(?,?,?)",
        (type(value).__name__, digest, payload),
    )
    return digest


def get[T: Contract](db: sqlite3.Connection, digest: str, kind: type[T]) -> T | None:
    row = db.execute(
        "SELECT kind,payload FROM integration_records WHERE digest=?", (digest,)
    ).fetchone()
    if row is None or row[0] != kind.__name__:
        return None
    value: bytes = row[1]
    if sha256(value).hexdigest() != digest:
        raise ValueError("Integrated record digest mismatch")
    return decode_contract(kind, value)


def append_hold(
    db: sqlite3.Connection, key: str, reason: str, at: datetime, evidence: str | None
) -> None:
    prior = db.execute(
        "SELECT token,reason FROM integration_holds WHERE account=? ORDER BY id DESC LIMIT 1",
        (key,),
    ).fetchone()
    if prior is not None and prior[1] == reason:
        return
    previous = prior[0] if prior else ""
    token = sha256(
        f"{key}|{previous}|{reason}|{at.isoformat()}|{evidence or ''}".encode("ascii")
    ).hexdigest()
    db.execute(
        "INSERT INTO integration_holds(account,token,reason,at,evidence) VALUES(?,?,?,?,?)",
        (key, token, reason, at.isoformat(), evidence),
    )


class CoLocatedPolicyStore(PolicyStore):
    def __init__(self, path: Path, clock: Clock, trust: IntegrationTrust, *, busy_ms: int):
        super().__init__(
            path,
            clock,
            trust.actors,
            manifests=trust.manifests,
            authorities=trust.authorities,
            busy_ms=busy_ms,
        )
        self._pin = record_digest(trust)

    def _check(self, db: sqlite3.Connection) -> None:
        integration_check(db, self._pin)

    def _archived_rejection(self, db: sqlite3.Connection, fingerprint: str) -> bool:
        return (
            db.execute(
                "SELECT 1 FROM integration_archive_fingerprints WHERE fingerprint=?",
                (fingerprint,),
            ).fetchone()
            is not None
        )

    def _record_change(
        self,
        db: sqlite3.Connection,
        change: PolicyChange,
        approval: ReviewApproval,
        draft: PolicyDraft | None,
        now: datetime,
    ) -> WriteResult:
        account = record_digest(change.scope.binding.account)
        previous = self._lookup(db, change.scope, now, now)
        result = super()._record_change(db, change, approval, draft, now)
        if (
            result.status != "committed"
            or not db.execute(
                "SELECT 1 FROM integration_enrollments WHERE account=?",
                (account,),
            ).fetchone()
        ):
            return result
        should_hold = change.action in {"replace", "revoke", "rollback"} or (
            change.action == "supersede_baseline"
            and previous.revision is not None
            and previous.revision.draft is not None
            and previous.revision.draft.mode in {"automatic", "hybrid"}
        )
        if should_hold:
            append_hold(db, account, "reviewed_policy_transition", now, result.digest)
        return result


class CoLocatedWatcher(WatchStore):
    def __init__(self, path: Path, clock: Clock, trust: IntegrationTrust, *, busy_ms: int):
        super().__init__(path, clock, trust.actors, busy_ms=busy_ms)
        self._pin = record_digest(trust)
        self._policy = CoLocatedPolicyStore(path, clock, trust, busy_ms=busy_ms)

    def _check(self, db: sqlite3.Connection) -> None:
        integration_check(db, self._pin)

    def affected_bindings(
        self,
        source: Source,
        fixture: tuple[AffectedBinding, ...],
    ) -> tuple[AffectedBinding, ...]:
        with self._txn(readonly=True) as (db, now):
            return tuple(self._bindings(db, source, now))

    def _bindings(
        self,
        db: sqlite3.Connection,
        source: Source,
        now: datetime,
    ) -> Iterator[AffectedBinding]:
        for account, digest in db.execute(
            "SELECT account,digest FROM integration_enrollments WHERE scope=? ORDER BY account LIMIT 201",
            (source.scope.policy_scope,),
        ):
            enrollment = get(db, digest, Enrollment)
            profile = CandidateLedger._profile(db, account)
            if (
                enrollment is None
                or profile is None
                or not profile.enabled
                or record_digest(profile) != enrollment.registry_profile_digest
            ):
                continue
            if (
                not enrollment.effective.covers(now)
                or record_digest(source) not in enrollment.watcher_sources
            ):
                continue
            found = self._policy._lookup(db, enrollment.scope, now, now)
            if found.revision is None or found.revision.draft is None:
                continue
            yield AffectedBinding(
                schema_version=1,
                account_scope=account,
                policy_scope=source.scope.policy_scope,
                mode=found.revision.draft.mode,
            )

    def _save_health(
        self,
        db: sqlite3.Connection,
        source: Source,
        lease: Lease,
        work: Completed,
        digest: str,
    ) -> None:
        super()._save_health(db, source, lease, work, digest)
        if lease.task != "discover" and work.capture.result in {
            "blocked",
            "missing",
            "unsupported",
            "invalid",
            "changed",
        }:
            for binding in self._bindings(db, source, work.capture.observed_at):
                if binding.mode != "manual":
                    append_hold(
                        db,
                        binding.account_scope,
                        "watcher_material_uncertainty",
                        work.capture.observed_at,
                        digest,
                    )

    def _review_effect(
        self,
        db: sqlite3.Connection,
        source: Source,
        change: ChangeSet,
        review: WatchReview,
        now: datetime,
        decision: str,
    ) -> None:
        if review.action in {"revoke", "reject"}:
            for binding in self._bindings(db, source, now):
                if binding.mode != "manual":
                    append_hold(
                        db, binding.account_scope, "watcher_material_uncertainty", now, decision
                    )

    @staticmethod
    def health_version(db: sqlite3.Connection, source: str) -> str:
        row = db.execute(
            """SELECT evidence_capture,validated,validated_semantic,observation
               FROM watch_health WHERE source=?""",
            (source,),
        ).fetchone()
        if row is None or any(value is None for value in row):
            raise ValueError("Watcher dependency unavailable")
        return sha256("\x1f".join(str(value) for value in row).encode("utf-8")).hexdigest()

    def health_within(
        self, db: sqlite3.Connection, source: str, now: datetime
    ) -> tuple[bool, datetime | None]:
        registered = self._source(db, source, now)
        if registered is None:
            return False, None
        row = db.execute(
            """SELECT validated,validated_semantic,evidence_capture,observation
               FROM watch_health WHERE source=?""",
            (source,),
        ).fetchone()
        if (
            row is None
            or not row[0]
            or not row[1]
            or not row[2]
            or row[3]
            in {
                "blocked",
                "missing",
                "unsupported",
                "invalid",
            }
        ):
            return False, None
        record = _read(db, row[2], CaptureRecord)
        if (
            record is None
            or record.source_digest != source
            or record.semantic_sha256 != row[1]
            or db.execute(
                "SELECT 1 FROM watch_receipt_captures WHERE capture=?", (row[2],)
            ).fetchone()
            is None
        ):
            return False, None
        end = utc_datetime(row[0]) + timedelta(seconds=registered.fresh_seconds)
        if registered.effective.end is not None:
            end = min(end, registered.effective.end)
        return utc_datetime(row[0]) <= now < end, end
