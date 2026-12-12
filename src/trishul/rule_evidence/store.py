"""Single-host SQLite candidate for synthetic rule evidence and historical review."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal

from ..contracts.identity import AccountIdentity
from ..contracts.rule_evidence import (
    AccountBinding,
    ActorScope,
    Capture,
    ResearchObservation,
    ReviewApproval,
    RevisionRequest,
    RuleProposal,
    RuleRevision,
    SourceRevision,
    UnsupportedParameters,
    UnsupportedRule,
    record_digest,
)
from ..contracts.types import Contract, canonical_bytes, decode_contract, utc_datetime
from ..ports.clock import Clock

APPLICATION_ID = 0x54524556
SCHEMA_VERSION = 1
SCHEMA = (
    """CREATE TABLE records (
        kind TEXT NOT NULL, record_key TEXT NOT NULL, digest TEXT NOT NULL UNIQUE,
        payload BLOB NOT NULL, PRIMARY KEY(kind,record_key)
    ) STRICT""",
    """CREATE TABLE source_index (
        id TEXT NOT NULL, revision INTEGER NOT NULL,
        digest TEXT NOT NULL REFERENCES records(digest), PRIMARY KEY(id,revision)
    ) STRICT""",
    """CREATE TABLE revisions (
        seq INTEGER PRIMARY KEY, account TEXT NOT NULL, effective TEXT NOT NULL,
        known TEXT NOT NULL, digest TEXT NOT NULL UNIQUE REFERENCES records(digest),
        approval TEXT NOT NULL REFERENCES records(digest)
    ) STRICT""",
    "CREATE INDEX account_lineage ON revisions(account,seq)",
    """CREATE TABLE audit (
        seq INTEGER PRIMARY KEY, event TEXT NOT NULL,
        digest TEXT NOT NULL REFERENCES records(digest), at TEXT NOT NULL
    ) STRICT""",
)

RECORD_KINDS: dict[type[Contract], str] = {
    SourceRevision: "source_revision",
    Capture: "capture",
    RuleProposal: "rule_proposal",
    UnsupportedRule: "unsupported_rule",
    ResearchObservation: "research_observation",
    ReviewApproval: "review_approval",
    RuleRevision: "rule_revision",
}

ArchiveRecord = SourceRevision | Capture | RuleProposal | UnsupportedRule | ResearchObservation
Outcome = Literal["committed", "replayed", "conflict", "denied", "busy", "unknown"]


@dataclass(frozen=True, slots=True)
class WriteResult:
    status: Outcome
    reason: str
    digest: str | None = None


@dataclass(frozen=True, slots=True)
class HistoricalLookup:
    status: Literal["recorded", "revoked", "expired", "absent", "unavailable"]
    revision: RuleRevision | None = None


@dataclass(frozen=True, slots=True)
class AuditEntry:
    sequence: int
    event: str
    digest: str
    at: datetime


def _stamp(at: datetime) -> str:
    return utc_datetime(at).isoformat(timespec="microseconds")


def _commit(db: sqlite3.Connection) -> None:
    db.execute("COMMIT")


def _version(db: sqlite3.Connection) -> tuple[int, int]:
    return (
        int(db.execute("PRAGMA application_id").fetchone()[0]),
        int(db.execute("PRAGMA user_version").fetchone()[0]),
    )


def _load[T: Contract](db: sqlite3.Connection, digest: str, model: type[T]) -> T | None:
    row = db.execute("SELECT kind,payload FROM records WHERE digest = ?", (digest,)).fetchone()
    if row is None or row[0] != RECORD_KINDS.get(model):
        return None
    payload: bytes = row[1]
    if sha256(payload).hexdigest() != digest:
        raise ValueError("Stored payload hash mismatch")
    return decode_contract(model, payload)


def _existing(db: sqlite3.Connection, kind: str, identity: str, digest: str) -> WriteResult | None:
    row = db.execute(
        "SELECT digest FROM records WHERE kind = ? AND record_key = ?", (kind, identity)
    ).fetchone()
    if row is None:
        return None
    if row[0] == digest:
        return WriteResult("replayed", "identical_record", digest)
    return WriteResult("conflict", "identity_payload_changed")


def _insert(db: sqlite3.Connection, kind: str, identity: str, record: Contract) -> str:
    payload = canonical_bytes(record)
    digest = sha256(payload).hexdigest()
    db.execute("INSERT INTO records VALUES (?,?,?,?)", (kind, identity, digest, payload))
    return digest


def _audit(db: sqlite3.Connection, kind: str, digest: str, at: datetime) -> None:
    db.execute("INSERT INTO audit(event,digest,at) VALUES(?,?,?)", (kind, digest, _stamp(at)))


class EvidenceStore:
    def __init__(
        self, path: Path, clock: Clock, actors: tuple[ActorScope, ...] = (), *, busy_ms: int = 200
    ):
        if type(busy_ms) is not int or not 0 <= busy_ms <= 5000:
            raise ValueError("Expected bounded SQLite busy wait")
        registry = {actor.actor: ActorScope.model_validate(actor) for actor in actors}
        if len(registry) != len(actors):
            raise ValueError("Duplicate synthetic actor")
        self._actors = registry
        self._uri = path.resolve().as_uri()
        self._clock = clock
        self._busy_ms = busy_ms

    @contextmanager
    def _connect(self, mode: Literal["rwc", "rw", "ro"]) -> Iterator[sqlite3.Connection]:
        with closing(
            sqlite3.connect(
                f"{self._uri}?mode={mode}",
                uri=True,
                autocommit=True,
                timeout=self._busy_ms / 1000,
            )
        ) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=EXTRA")
            if (
                db.execute("PRAGMA journal_mode").fetchone()[0] != "delete"
                or db.execute("PRAGMA synchronous").fetchone()[0] != 3
                or db.execute("PRAGMA foreign_keys").fetchone()[0] != 1
            ):
                raise ValueError("Unexpected candidate durability settings")
            yield db

    @staticmethod
    def _check(db: sqlite3.Connection) -> None:
        if _version(db) != (APPLICATION_ID, SCHEMA_VERSION):
            raise ValueError("Unsupported candidate evidence store version")

    def initialize(self) -> None:
        with self._connect("rwc") as db:
            db.execute("BEGIN IMMEDIATE")
            if _version(db) == (0, 0):
                if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone() is not None:
                    raise ValueError("Refusing to adopt a nonempty database")
                for statement in SCHEMA:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self._check(db)
            _commit(db)

    def _write(
        self, operation: Callable[[sqlite3.Connection, datetime], WriteResult]
    ) -> WriteResult:
        committing = False
        try:
            with self._connect("rw") as db:
                db.execute("BEGIN IMMEDIATE")
                self._check(db)
                result = operation(db, utc_datetime(self._clock.now_utc()))
                if result.status != "committed":
                    return result
                committing = True
                _commit(db)
                return result
        except sqlite3.Error as error:
            code = getattr(error, "sqlite_errorcode", 0) & 255
            if not committing and code in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                return WriteResult("busy", "write_contention")
            return WriteResult("unknown", "reconcile_storage")
        except ValueError, OverflowError:
            return WriteResult("unknown", "storage_or_clock_invalid")

    def _actor(self, actor: str, role: Literal["proposer", "reviewer"], scope: str) -> bool:
        grant = self._actors.get(actor)
        return grant is not None and grant.role == role and scope in grant.scopes

    @staticmethod
    def _capture_source(
        db: sqlite3.Connection, digest: str
    ) -> tuple[Capture, SourceRevision] | None:
        capture = _load(db, digest, Capture)
        if capture is None:
            return None
        source = _load(db, capture.source_digest, SourceRevision)
        return (capture, source) if source is not None else None

    def append(self, incoming: ArchiveRecord) -> WriteResult:
        try:
            if not isinstance(
                incoming,
                (SourceRevision, Capture, RuleProposal, UnsupportedRule, ResearchObservation),
            ):
                return WriteResult("denied", "unsupported_record")
            record = type(incoming).model_validate(incoming)
            digest = record_digest(record)
        except ValueError:
            return WriteResult("denied", "invalid_record")
        if isinstance(record, SourceRevision):
            identity = f"{record.source_id}:{record.revision}"
        elif isinstance(record, Capture):
            identity = record.capture_id
        elif isinstance(record, RuleProposal):
            identity = record.proposal_id
        elif isinstance(record, UnsupportedRule):
            identity = record.entry_id
        else:
            identity = f"{record.corpus_digest}:{record.observation_id}"

        def write(db: sqlite3.Connection, at: datetime) -> WriteResult:
            prior = _existing(db, record.kind, identity, digest)
            if prior is not None:
                return prior
            reason = self._validate_archive(db, record, at)
            if reason is not None:
                return WriteResult("denied", reason)
            _insert(db, record.kind, identity, record)
            if isinstance(record, SourceRevision):
                db.execute(
                    "INSERT INTO source_index VALUES(?,?,?)",
                    (record.source_id, record.revision, digest),
                )
            _audit(db, record.kind, digest, at)
            return WriteResult("committed", "archived_evidence", digest)

        return self._write(write)

    def _validate_archive(
        self, db: sqlite3.Connection, record: ArchiveRecord, at: datetime
    ) -> str | None:
        if isinstance(record, SourceRevision):
            row = db.execute(
                "SELECT revision,digest FROM source_index WHERE id=? ORDER BY revision DESC LIMIT 1",
                (record.source_id,),
            ).fetchone()
            expected = (1, None) if row is None else (int(row[0]) + 1, row[1])
            if (record.revision, record.predecessor) != expected:
                return "source_predecessor_mismatch"
            if record.known_at > at:
                return "future_source"
            if record.predecessor is not None:
                predecessor = _load(db, record.predecessor, SourceRevision)
                if (
                    predecessor is None
                    or predecessor.scope != record.scope
                    or (
                        predecessor.provenance != record.provenance
                        or predecessor.known_at > record.known_at
                    )
                ):
                    return "source_scope_or_chronology_mismatch"
        elif isinstance(record, Capture):
            source = _load(db, record.source_digest, SourceRevision)
            if (
                source is None
                or not source.known_at <= record.observed_at <= record.received_at <= at
            ):
                return "capture_provenance_invalid"
            if record.content_digest is not None and source.retention not in {
                "fingerprint_permitted",
                "bytes_permitted",
            }:
                return "capture_retention_unverified"
            if record.previous_capture is not None:
                previous = _load(db, record.previous_capture, Capture)
                if (
                    previous is None
                    or previous.source_digest != record.source_digest
                    or previous.received_at > record.observed_at
                ):
                    return "capture_predecessor_mismatch"
                if record.state == "unchanged" and previous.state not in {"available", "unchanged"}:
                    return "unchanged_capture_requires_available_predecessor"
        elif isinstance(record, RuleProposal):
            if record.known_at > at or not self._actor(
                record.proposer, "proposer", record_digest(record.scope)
            ):
                return "proposal_actor_or_time_invalid"
            for rule in record.rules:
                for ref in rule.evidence:
                    linked = self._capture_source(db, ref.capture_digest)
                    if linked is None:
                        return "missing_field_capture"
                    capture, source = linked
                    if (
                        source.scope != record.scope
                        or source.provenance != record.provenance
                        or capture.received_at > record.known_at
                    ):
                        return "field_evidence_scope_or_time_mismatch"
                    if rule.status != "unknown" and (
                        capture.state != "available" or capture.content_digest is None
                    ):
                        return "field_evidence_requires_original_fingerprint"
        elif isinstance(record, UnsupportedRule):
            proposal = _load(db, record.proposal_digest, RuleProposal)
            linked = self._capture_source(db, record.source_capture)
            if (
                proposal is None
                or linked is None
                or proposal.scope != record.scope
                or linked[1].scope != record.scope
            ):
                return "unsupported_scope_mismatch"
            if not any(
                rule.rule_type == record.rule_type
                and rule.family == record.family
                and isinstance(rule.parameters, UnsupportedParameters)
                and (rule.parameters.capability_id, rule.parameters.required_version)
                == (record.required_capability, record.required_version)
                and any(ref.capture_digest == record.source_capture for ref in rule.evidence)
                for rule in proposal.rules
            ):
                return "unsupported_rule_not_in_proposal"
            if any(account.environment != "offline" for account in record.affected_accounts):
                return "unsupported_account_not_offline"
        return None

    def revise(self, raw: RevisionRequest, approval_input: ReviewApproval) -> WriteResult:
        try:
            request = RevisionRequest.model_validate(raw)
            approval = ReviewApproval.model_validate(approval_input)
            request_digest = record_digest(request)
            approval_digest = record_digest(approval)
        except ValueError:
            return WriteResult("denied", "invalid_revision")
        account = record_digest(request.binding.account)
        scope = record_digest(request.binding.scope)

        def write(db: sqlite3.Connection, at: datetime) -> WriteResult:
            prior = db.execute(
                "SELECT digest FROM records WHERE kind='rule_revision' AND record_key=?",
                (request.operation_id,),
            ).fetchone()
            if prior is not None:
                saved = _load(db, prior[0], RuleRevision)
                if saved is None:
                    raise ValueError("Missing revision payload")
                if (
                    record_digest(saved.request) == request_digest
                    and saved.approval_digest == approval_digest
                ):
                    return WriteResult("replayed", "identical_revision", prior[0])
                return WriteResult("conflict", "operation_payload_changed")

            if (
                approval.reviewer == request.proposer
                or approval.request_digest != request_digest
                or approval.scope_digest != scope
                or not approval.issued_at <= at < approval.expires_at
                or not self._actor(request.proposer, "proposer", scope)
                or not self._actor(approval.reviewer, "reviewer", scope)
            ):
                return WriteResult("denied", "invalid_review_authority")
            if request.interval.start < at:
                return WriteResult("denied", "retroactive_transition")

            head = db.execute(
                "SELECT digest FROM revisions WHERE account=? ORDER BY seq DESC LIMIT 1", (account,)
            ).fetchone()
            if request.predecessor != (head[0] if head is not None else None):
                return WriteResult("conflict", "predecessor_mismatch")
            previous = _load(db, head[0], RuleRevision) if head is not None else None
            if previous is not None and (
                previous.request.binding != request.binding or previous.known_at > at
            ):
                return WriteResult("denied", "binding_or_chronology_mismatch")

            proposal_digest = request.proposal_digest
            if request.action == "publish" and previous is not None:
                current = previous.request.interval
                if previous.request.action != "revoke" and (
                    current.end is None or request.interval.start < current.end
                ):
                    return WriteResult("conflict", "effective_interval_overlap")
                if request.interval.start < current.start:
                    return WriteResult("conflict", "effective_interval_regressed")
            if request.action == "rollback":
                assert request.rollback_target is not None and previous is not None
                target = _load(db, request.rollback_target, RuleRevision)
                if (
                    target is None
                    or target.request.binding != request.binding
                    or target.request.action == "revoke"
                    or target.known_at > at
                    or target.request.interval.start > at
                ):
                    return WriteResult("denied", "rollback_lineage_invalid")
                proposal_digest = target.resolved_proposal
            if proposal_digest is not None:
                proposal = _load(db, proposal_digest, RuleProposal)
                if proposal is None or not self._eligible(proposal, request.binding, request, at):
                    return WriteResult("denied", "proposal_not_eligible")
            elif request.action != "revoke":
                return WriteResult("denied", "missing_revision_evidence")

            approval_reuse = _existing(db, approval.kind, approval.approval_id, approval_digest)
            if approval_reuse is not None:
                return WriteResult("conflict", "approval_already_consumed")
            now = utc_datetime(self._clock.now_utc())
            if not at <= now < approval.expires_at or request.interval.start < now:
                return WriteResult("denied", "expired_at_write_boundary")
            _insert(db, approval.kind, approval.approval_id, approval)
            published = RuleRevision(
                schema_version=1,
                kind="rule_revision",
                request=request,
                approval_digest=approval_digest,
                resolved_proposal=proposal_digest,
                known_at=now,
                synthetic_only=True,
                authorizes_new_risk=False,
            )
            digest = _insert(db, published.kind, request.operation_id, published)
            db.execute(
                "INSERT INTO revisions(account,effective,known,digest,approval) VALUES(?,?,?,?,?)",
                (account, _stamp(request.interval.start), _stamp(now), digest, approval_digest),
            )
            _audit(db, request.action, digest, now)
            return WriteResult("committed", "synthetic_revision_recorded", digest)

        return self._write(write)

    @staticmethod
    def _eligible(
        proposal: RuleProposal, binding: AccountBinding, request: RevisionRequest, at: datetime
    ) -> bool:
        return (
            proposal.provenance == "synthetic_fixture"
            and proposal.known_at <= at
            and proposal.scope == binding.scope
            and (request.action != "publish" or proposal.proposer == request.proposer)
            and binding.purchased_at <= at
            and proposal.cohort.purchased.covers(binding.purchased_at)
            and proposal.provider_effective.includes(request.interval)
            and not any(rule.blocks_new_risk() for rule in proposal.rules)
        )

    def historical(
        self, account: AccountIdentity, *, effective_at: datetime, known_at: datetime
    ) -> HistoricalLookup:
        """Read the latest qualified historical fact without write access."""
        try:
            with self._connect("ro") as db:
                db.execute("BEGIN")
                self._check(db)
                row = db.execute(
                    """SELECT digest FROM revisions WHERE account=? AND effective<=? AND known<=?
                       ORDER BY seq DESC LIMIT 1""",
                    (record_digest(account), _stamp(effective_at), _stamp(known_at)),
                ).fetchone()
                if row is None:
                    return HistoricalLookup("absent")
                revision = _load(db, row[0], RuleRevision)
                if revision is None:
                    raise ValueError("Missing recorded revision")
                if revision.request.action == "revoke":
                    return HistoricalLookup("revoked", revision)
                if not revision.request.interval.covers(utc_datetime(effective_at)):
                    return HistoricalLookup("expired", revision)
                return HistoricalLookup("recorded", revision)
        except sqlite3.Error, ValueError:
            return HistoricalLookup("unavailable")

    def read[T: Contract](self, digest: str, model: type[T]) -> T | None:
        with self._connect("ro") as db:
            self._check(db)
            return _load(db, digest, model)

    def audit_history(self) -> tuple[AuditEntry, ...]:
        with self._connect("ro") as db:
            self._check(db)
            return tuple(
                AuditEntry(seq, event, digest, utc_datetime(at))
                for seq, event, digest, at in db.execute(
                    "SELECT seq,event,digest,at FROM audit ORDER BY seq"
                )
            )
