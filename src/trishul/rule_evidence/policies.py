"""Restricted offline account-policy repository and resolver."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal

from ..contracts.rule_evidence import ActorScope, ReviewApproval, record_digest
from ..contracts.rule_policy import (
    BaselinePolicy,
    CaptureExcerpt,
    CoverageManifest,
    PolicyChange,
    PolicyDraft,
    PolicyRevision,
    PolicyRule,
    PolicyScope,
    RetainedExcerpt,
    SourceAuthority,
)
from ..contracts.types import Contract, canonical_bytes, decode_contract, utc_datetime
from ..ports.clock import Clock
from .store import AuditEntry, EvidenceStore, WriteResult, _commit, _stamp

POLICY_STORE_VERSION = 1
REJECTION_LIMIT = 4096
SCHEMA = (
    "CREATE TABLE policy_meta (version INTEGER PRIMARY KEY CHECK(version=1)) STRICT",
    "INSERT INTO policy_meta VALUES(1)",
    """CREATE TABLE policy_records (
        kind TEXT NOT NULL, identity TEXT NOT NULL, digest TEXT NOT NULL UNIQUE,
        payload BLOB NOT NULL, PRIMARY KEY(kind,identity)
    ) STRICT""",
    """CREATE TABLE policy_lineage (
        seq INTEGER PRIMARY KEY, account TEXT NOT NULL, effective TEXT NOT NULL, known TEXT NOT NULL,
        digest TEXT NOT NULL UNIQUE REFERENCES policy_records(digest)
    ) STRICT""",
    "CREATE INDEX policy_lineage_account ON policy_lineage(account,seq)",
    """CREATE TABLE policy_baselines (
        baseline TEXT PRIMARY KEY REFERENCES policy_records(digest),
        approved TEXT NOT NULL UNIQUE REFERENCES policy_records(digest)
    ) STRICT""",
    """CREATE TABLE policy_audit (
        seq INTEGER PRIMARY KEY, event TEXT NOT NULL,
        digest TEXT NOT NULL REFERENCES policy_records(digest), at TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE policy_rejections (
        seq INTEGER PRIMARY KEY, reason TEXT NOT NULL, at TEXT NOT NULL,
        fingerprint TEXT NOT NULL UNIQUE
    ) STRICT""",
)


@dataclass(frozen=True, slots=True)
class PolicyLookup:
    status: Literal["recorded", "absent", "expired", "revoked", "unavailable"]
    revision: PolicyRevision | None = None


@dataclass(frozen=True, slots=True)
class ResolvedPolicy:
    status: Literal["resolved", "unavailable"]
    manifest: CoverageManifest | None = None
    provider: tuple[PolicyRule, ...] = ()
    internal: tuple[PolicyRule, ...] = ()
    revision_digest: str | None = None
    effective_from: datetime | None = None


def _find[T: Contract](db: sqlite3.Connection, digest: str, model: type[T]) -> T | None:
    row = db.execute("SELECT payload,kind FROM policy_records WHERE digest=?", (digest,)).fetchone()
    if row is None or row[1] != model.__name__:
        return None
    payload: bytes = row[0]
    if sha256(payload).hexdigest() != digest:
        raise ValueError("Policy record hash mismatch")
    return decode_contract(model, payload)


def _write_record(
    db: sqlite3.Connection,
    record: Contract,
    identity: str,
    at: datetime,
) -> WriteResult:
    kind = type(record).__name__
    prior = db.execute(
        "SELECT digest FROM policy_records WHERE kind=? AND identity=?",
        (kind, identity),
    ).fetchone()
    payload = canonical_bytes(record)
    digest = sha256(payload).hexdigest()
    if prior:
        if prior[0] == digest:
            return WriteResult("replayed", "identical_policy_record", digest)
        return WriteResult("conflict", "policy_identity_changed")
    db.execute("INSERT INTO policy_records VALUES(?,?,?,?)", (kind, identity, digest, payload))
    db.execute(
        "INSERT INTO policy_audit(event,digest,at) VALUES(?,?,?)", (kind, digest, _stamp(at))
    )
    return WriteResult("committed", "policy_recorded", digest)


def _scope_key(scope: PolicyScope) -> str:
    return record_digest(scope.binding.account)


def _contents(capture: CaptureExcerpt, authority: SourceAuthority) -> RetainedExcerpt | None:
    raw = capture.retained_ascii.encode("ascii")
    if (
        record_digest(authority) != capture.authority_digest
        or authority.destination != capture.destination
        or not authority.effective.covers(capture.observed_at)
        or not authority.effective.covers(capture.received_at)
        or authority.permitted_content != capture.content_sha256
        or sha256(raw).hexdigest() != capture.content_sha256
    ):
        return None
    excerpt = decode_contract(RetainedExcerpt, raw)
    if canonical_bytes(excerpt) != raw or (
        excerpt.issuer != authority.issuer or excerpt.scope != authority.scope
    ):
        return None
    return excerpt


def _policy_version(db: sqlite3.Connection) -> None:
    rows = [tuple(row) for row in db.execute("SELECT version FROM policy_meta")]
    if rows != [(POLICY_STORE_VERSION,)]:
        raise ValueError("Unsupported policy extension version")


class PolicyStore(EvidenceStore):
    """Uses the existing candidate transactions with an explicitly enabled policy namespace."""

    def __init__(
        self,
        path: Path,
        clock: Clock,
        actors: tuple[ActorScope, ...] = (),
        *,
        manifests: tuple[str, ...] = (),
        authorities: tuple[str, ...] = (),
        busy_ms: int = 200,
    ):
        super().__init__(path, clock, actors, busy_ms=busy_ms)
        self._manifests: frozenset[str] = frozenset(manifests)
        self._authorities: frozenset[str] = frozenset(authorities)

    def enable_policies(self) -> None:
        with self._connect("rw") as db:
            db.execute("BEGIN IMMEDIATE")
            self._check(db)
            exists = db.execute("SELECT 1 FROM sqlite_schema WHERE name='policy_meta'").fetchone()
            if exists is None:
                for sql in SCHEMA:
                    db.execute(sql)
            _policy_version(db)
            _commit(db)

    def save_manifest(self, manifest: CoverageManifest) -> WriteResult:
        return self._save(manifest, manifest.manifest_id)

    def register_authority(self, authority: SourceAuthority) -> WriteResult:
        return self._save(authority, authority.authority_id)

    def retain_excerpt(self, capture: CaptureExcerpt) -> WriteResult:
        try:
            digest = record_digest(capture)
        except ValueError:
            return WriteResult("denied", "invalid_capture")
        return self._save(capture, digest)

    def save_baseline(self, baseline: BaselinePolicy) -> WriteResult:
        return self._save(baseline, baseline.baseline_id)

    def save_draft(self, draft: PolicyDraft) -> WriteResult:
        return self._save(draft, draft.draft_id)

    def _save(self, record: Contract, identity: str) -> WriteResult:
        try:
            record = type(record).model_validate(record)
        except ValueError:
            return WriteResult("denied", "invalid_policy_record")

        def write(db: sqlite3.Connection, at: datetime) -> WriteResult:
            _policy_version(db)
            if (
                isinstance(record, CoverageManifest)
                and record_digest(record) not in self._manifests
            ):
                return WriteResult("denied", "manifest_not_pinned")
            if (
                isinstance(record, SourceAuthority)
                and record_digest(record) not in self._authorities
            ):
                return WriteResult("denied", "source_not_pinned")
            if isinstance(record, CaptureExcerpt):
                authority = _find(db, record.authority_digest, SourceAuthority)
                if (
                    authority is None
                    or record.authority_digest not in self._authorities
                    or record.received_at > at
                    or _contents(record, authority) is None
                ):
                    return WriteResult("denied", "retained_evidence_invalid")
            if isinstance(record, (PolicyDraft, BaselinePolicy)):
                reason = self._check_proposal(db, record)
                if reason is not None:
                    return WriteResult("denied", reason)
            return _write_record(db, record, identity, at)

        return self._write(write)

    def _check_proposal(
        self,
        db: sqlite3.Connection,
        record: PolicyDraft | BaselinePolicy,
    ) -> str | None:
        manifest = self._manifest(db, record.manifest_digest, record.scope)
        actor = record.author if isinstance(record, PolicyDraft) else record.proposer
        if (
            manifest is None
            or not manifest.effective.includes(record.interval)
            or not self._actor(actor, "proposer", record_digest(record.scope))
        ):
            return "invalid_proposal_scope_or_actor"
        if isinstance(record, PolicyDraft) and record.previous_draft is not None:
            prior = _find(db, record.previous_draft, PolicyDraft)
            if prior is None or prior.scope != record.scope or prior.author != record.author:
                return "draft_predecessor_mismatch"
        return None

    def _manifest(
        self,
        db: sqlite3.Connection,
        digest: str,
        scope: PolicyScope,
    ) -> CoverageManifest | None:
        manifest = _find(db, digest, CoverageManifest)
        if manifest is None or digest not in self._manifests or manifest.scope != scope:
            return None
        return manifest

    def _provider_evidence(
        self,
        db: sqlite3.Connection,
        rule: PolicyRule,
        scope: PolicyScope,
        *,
        effect: datetime,
        known: datetime,
        official: bool,
    ) -> bool:
        link = rule.evidence
        if link is None:
            return False
        capture = _find(db, link.capture_digest, CaptureExcerpt)
        if (
            capture is None
            or not capture.observed_at <= effect
            or not (capture.received_at <= known < capture.fresh_until)
        ):
            return False
        authority = _find(db, capture.authority_digest, SourceAuthority)
        if (
            authority is None
            or capture.authority_digest not in self._authorities
            or authority.scope != scope
            or not authority.effective.covers(effect)
        ):
            return False
        permitted = {"official_baseline"} if official else {"account_agreement"}
        if authority.kind not in permitted:
            return False
        excerpt = _contents(capture, authority)
        return excerpt is not None and any(
            clause.locator == link.locator
            and clause.field == rule.requirement.rule_id
            and record_digest(clause.claim) == record_digest(rule.claim)
            for clause in excerpt.clauses
        )

    def _coverage(
        self,
        db: sqlite3.Connection,
        manifest: CoverageManifest,
        rules: tuple[PolicyRule, ...],
        *,
        effect: datetime,
        known: datetime,
        official: bool,
    ) -> bool:
        present = {rule.requirement.rule_id: rule for rule in rules}
        return len(present) == len(rules) == len(manifest.requirements) and all(
            (rule := present.get(requirement.rule_id)) is not None
            and rule.requirement == requirement
            and rule.provenance != "internal_limit"
            and rule.claim.state in {"known", "disabled", "not_applicable"}
            and rule.claim.provider_consequence is not None
            and self._provider_evidence(
                db,
                rule,
                manifest.scope,
                effect=effect,
                known=known,
                official=official,
            )
            for requirement in manifest.requirements
        )

    @staticmethod
    def _baseline_revisions(
        db: sqlite3.Connection,
        scope: PolicyScope,
        known: datetime,
    ) -> tuple[tuple[BaselinePolicy, PolicyRevision, str], ...]:
        rows = []
        for digest, approval in db.execute("SELECT baseline,approved FROM policy_baselines"):
            revision = _find(db, approval, PolicyRevision)
            baseline = _find(db, digest, BaselinePolicy)
            if (
                revision is None
                or baseline is None
                or revision.change.baseline_digest != digest
                or revision.change.scope != baseline.scope
            ):
                raise ValueError("Missing or inconsistent approved baseline")
            if baseline.scope == scope and revision.known_at <= known:
                rows.append((baseline, revision, approval))
        return tuple(sorted(rows, key=lambda item: item[1].change.effective_at))

    @staticmethod
    def _applicable_baseline(
        db: sqlite3.Connection,
        scope: PolicyScope,
        effective: datetime,
        known: datetime,
    ) -> BaselinePolicy | None:
        visible = [
            (baseline, revision)
            for baseline, revision, _ in PolicyStore._baseline_revisions(db, scope, known)
            if revision.change.effective_at <= effective
        ]
        if not visible:
            return None
        if (
            len(visible) > 1
            and visible[-2][1].change.effective_at == visible[-1][1].change.effective_at
        ):
            raise ValueError("Ambiguous baseline revision")
        baseline, _ = visible[-1]
        return baseline if baseline.interval.covers(effective) else None

    def baseline_at(
        self,
        scope: PolicyScope,
        *,
        effective: datetime,
        known: datetime,
    ) -> BaselinePolicy | None:
        try:
            with self._connect("ro") as db:
                db.execute("BEGIN")
                self._check(db)
                _policy_version(db)
                return self._applicable_baseline(
                    db, scope, utc_datetime(effective), utc_datetime(known)
                )
        except sqlite3.Error, ValueError:
            return None

    def _approved_baseline(
        self,
        db: sqlite3.Connection,
        digest: str,
        draft: PolicyDraft,
        effect: datetime,
        known: datetime,
    ) -> BaselinePolicy | None:
        baseline = self._applicable_baseline(db, draft.scope, effect, known)
        if (
            baseline is None
            or record_digest(baseline) != digest
            or baseline.manifest_digest != draft.manifest_digest
            or not baseline.interval.includes(draft.interval)
        ):
            return None
        return baseline

    def _resolve(
        self,
        db: sqlite3.Connection,
        draft: PolicyDraft,
        *,
        effect: datetime,
        known: datetime,
    ) -> ResolvedPolicy:
        manifest = self._manifest(db, draft.manifest_digest, draft.scope)
        if manifest is None or not draft.interval.covers(effect):
            return ResolvedPolicy("unavailable")
        if draft.baseline_digest is None:
            providers = tuple(r for r in draft.entries if r.provenance != "internal_limit")
        else:
            baseline = self._approved_baseline(db, draft.baseline_digest, draft, effect, known)
            if baseline is None:
                return ResolvedPolicy("unavailable", manifest)
            providers = baseline.entries
        internal = tuple(r for r in draft.entries if r.provenance == "internal_limit")
        valid = self._coverage(
            db,
            manifest,
            providers,
            effect=effect,
            known=known,
            official=draft.baseline_digest is not None,
        )
        return ResolvedPolicy("resolved" if valid else "unavailable", manifest, providers, internal)

    def _head(self, db: sqlite3.Connection, scope: PolicyScope) -> str | None:
        row = db.execute(
            "SELECT digest FROM policy_lineage WHERE account=? ORDER BY seq DESC LIMIT 1",
            (_scope_key(scope),),
        ).fetchone()
        return row[0] if row is not None else None

    def change(self, change: PolicyChange, approval: ReviewApproval) -> WriteResult:
        try:
            change = PolicyChange.model_validate(change)
            approval = ReviewApproval.model_validate(approval)
            fingerprint = sha256(
                (record_digest(change) + record_digest(approval)).encode("ascii"),
            ).hexdigest()
        except ValueError:
            return self._rejected("invalid_policy_review", sha256(b"invalid").hexdigest())

        def write(db: sqlite3.Connection, now: datetime) -> WriteResult:
            _policy_version(db)
            scoped = record_digest(change.scope)
            previous = db.execute(
                "SELECT digest FROM policy_records WHERE kind='PolicyRevision' AND identity=?",
                (change.change_id,),
            ).fetchone()
            if previous is not None:
                revision = _find(db, previous[0], PolicyRevision)
                if (
                    revision is not None
                    and revision.change == change
                    and revision.approval_digest == record_digest(approval)
                ):
                    return WriteResult("replayed", "identical_policy_change", previous[0])
                return WriteResult("conflict", "policy_change_identity_taken")
            if (
                approval.reviewer == change.proposer
                or approval.request_digest != record_digest(change)
                or approval.scope_digest != scoped
                or not approval.issued_at <= now < approval.expires_at
                or not self._actor(change.proposer, "proposer", scoped)
                or not self._actor(approval.reviewer, "reviewer", scoped)
                or change.effective_at < now
            ):
                return WriteResult("denied", "invalid_policy_review")
            if db.execute(
                "SELECT 1 FROM policy_records WHERE kind='ReviewApproval' AND identity=?",
                (approval.approval_id,),
            ).fetchone():
                return WriteResult("denied", "review_already_used")
            if change.action in {"approve_baseline", "supersede_baseline"}:
                return self._approve_baseline(db, change, approval, now)
            return self._transition(db, change, approval, now)

        result = self._write(write)
        if result.status in {"denied", "conflict"}:
            recorded = self._rejected(result.reason, fingerprint)
            if recorded.status != "denied":
                return recorded
        return result

    def _archived_rejection(self, db: sqlite3.Connection, fingerprint: str) -> bool:
        return False

    def _rejected(self, reason: str, fingerprint: str) -> WriteResult:
        def log(db: sqlite3.Connection, at: datetime) -> WriteResult:
            _policy_version(db)
            existing = db.execute(
                "SELECT 1 FROM policy_rejections WHERE fingerprint=?",
                (fingerprint,),
            ).fetchone()
            if existing or self._archived_rejection(db, fingerprint):
                return WriteResult("replayed", "identical_rejection")
            if (
                db.execute("SELECT COUNT(*) FROM policy_rejections").fetchone()[0]
                >= REJECTION_LIMIT
            ):
                return WriteResult("unknown", "rejection_audit_capacity")
            db.execute(
                "INSERT INTO policy_rejections(reason,at,fingerprint) VALUES(?,?,?)",
                (reason, _stamp(at), fingerprint),
            )
            return WriteResult("committed", "rejection_recorded")

        result = self._write(log)
        if result.status in {"committed", "replayed"}:
            return WriteResult("denied", reason)
        return WriteResult("unknown", "rejection_audit_unavailable")

    def _record_change(
        self,
        db: sqlite3.Connection,
        change: PolicyChange,
        approval: ReviewApproval,
        draft: PolicyDraft | None,
        now: datetime,
    ) -> WriteResult:
        at = utc_datetime(self._clock.now_utc())
        if not now <= at < approval.expires_at or change.effective_at < at:
            return WriteResult("denied", "review_expired_at_boundary")
        saved = _write_record(db, approval, approval.approval_id, at)
        if saved.status != "committed" or saved.digest is None:
            raise ValueError("Duplicate policy approval")
        revision = PolicyRevision(
            schema_version=1,
            change=change,
            approval_digest=saved.digest,
            draft=draft,
            known_at=at,
            authorizes_new_risk=False,
        )
        result = _write_record(db, revision, change.change_id, at)
        if result.status != "committed" or result.digest is None:
            raise ValueError("Policy revision write conflict")
        if change.action in {"approve_baseline", "supersede_baseline"}:
            db.execute(
                "INSERT INTO policy_baselines VALUES(?,?)",
                (change.baseline_digest, result.digest),
            )
        else:
            db.execute(
                "INSERT INTO policy_lineage(account,effective,known,digest) VALUES(?,?,?,?)",
                (_scope_key(change.scope), _stamp(change.effective_at), _stamp(at), result.digest),
            )
        return result

    def _approve_baseline(
        self,
        db: sqlite3.Connection,
        change: PolicyChange,
        approval: ReviewApproval,
        now: datetime,
    ) -> WriteResult:
        assert change.baseline_digest is not None
        baseline = _find(db, change.baseline_digest, BaselinePolicy)
        if (
            baseline is None
            or baseline.scope != change.scope
            or baseline.proposer != change.proposer
            or not baseline.interval.covers(change.effective_at)
        ):
            return WriteResult("denied", "baseline_scope_mismatch")
        if db.execute(
            "SELECT 1 FROM policy_baselines WHERE baseline=?",
            (change.baseline_digest,),
        ).fetchone():
            return WriteResult("conflict", "baseline_already_approved")
        history = self._baseline_revisions(
            db, baseline.scope, datetime.max.replace(tzinfo=now.tzinfo)
        )
        if any(revision.known_at > now for _, revision, _ in history):
            return WriteResult("denied", "baseline_clock_regressed")
        if change.action == "supersede_baseline":
            if not history or history[-1][2] != change.predecessor:
                return WriteResult("conflict", "baseline_predecessor_mismatch")
            prior, prior_revision, _ = history[-1]
            if (
                change.effective_at != baseline.interval.start
                or change.effective_at <= prior_revision.change.effective_at
                or (prior.interval.end is not None and change.effective_at > prior.interval.end)
            ):
                return WriteResult("denied", "invalid_baseline_transition")
        elif any(
            prior.interval.covers(baseline.interval.start)
            or baseline.interval.covers(prior.interval.start)
            for prior, _, _ in history
        ):
            return WriteResult("conflict", "approved_baseline_overlap")
        manifest = self._manifest(db, baseline.manifest_digest, baseline.scope)
        if manifest is None or not self._coverage(
            db,
            manifest,
            baseline.entries,
            effect=change.effective_at,
            known=now,
            official=True,
        ):
            return WriteResult("denied", "baseline_incomplete")
        return self._record_change(db, change, approval, None, now)

    def _transition(
        self,
        db: sqlite3.Connection,
        change: PolicyChange,
        approval: ReviewApproval,
        now: datetime,
    ) -> WriteResult:
        head = self._head(db, change.scope)
        if head != change.predecessor:
            return WriteResult("conflict", "policy_predecessor_mismatch")
        previous = _find(db, head, PolicyRevision) if head is not None else None
        if head is not None and previous is None:
            raise ValueError("Missing policy predecessor")
        if previous is not None and (
            previous.change.scope != change.scope
            or previous.known_at > now
            or (change.action != "revoke" and previous.change.effective_at > change.effective_at)
        ):
            return WriteResult("denied", "invalid_transition_scope_or_time")
        if change.action == "revoke":
            return self._record_change(db, change, approval, None, now)
        if (
            previous is not None
            and previous.draft is not None
            and previous.draft.interval.end is not None
            and change.effective_at > previous.draft.interval.end
        ):
            return WriteResult("denied", "replacement_creates_gap")
        draft: PolicyDraft | None
        if change.action == "rollback":
            assert change.rollback_target is not None
            target = _find(db, change.rollback_target, PolicyRevision)
            if (
                target is None
                or target.draft is None
                or target.change.scope != change.scope
                or target.change.effective_at > now
                or target.known_at > now
                or change.rollback_target == head
            ):
                return WriteResult("denied", "invalid_rollback_target")
            draft = target.draft
        else:
            assert change.draft_digest is not None
            draft = _find(db, change.draft_digest, PolicyDraft)
            if draft is None or (
                draft.scope != change.scope
                or draft.author != change.proposer
                or draft.interval.start != change.effective_at
            ):
                return WriteResult("denied", "draft_scope_or_schedule_mismatch")
        if self._resolve(db, draft, effect=change.effective_at, known=now).status != "resolved":
            return WriteResult("denied", "mandatory_evidence_incomplete")
        return self._record_change(db, change, approval, draft, now)

    @staticmethod
    def _lookup(
        db: sqlite3.Connection,
        scope: PolicyScope,
        effective: datetime,
        known: datetime,
    ) -> PolicyLookup:
        row = db.execute(
            """SELECT digest FROM policy_lineage WHERE account=? AND effective<=? AND known<=?
               ORDER BY seq DESC LIMIT 1""",
            (_scope_key(scope), _stamp(effective), _stamp(known)),
        ).fetchone()
        if row is None:
            return PolicyLookup("absent")
        revision = _find(db, row[0], PolicyRevision)
        if revision is None or revision.change.scope != scope:
            return PolicyLookup("unavailable")
        if revision.change.action == "revoke":
            return PolicyLookup("revoked", revision)
        if revision.draft is None or not revision.draft.interval.covers(effective):
            return PolicyLookup("expired", revision)
        return PolicyLookup("recorded", revision)

    def historical_at(
        self, scope: PolicyScope, *, effective: datetime, known: datetime
    ) -> PolicyLookup:
        try:
            with self._connect("ro") as db:
                db.execute("BEGIN")
                self._check(db)
                _policy_version(db)
                return self._lookup(db, scope, utc_datetime(effective), utc_datetime(known))
        except sqlite3.Error, ValueError:
            return PolicyLookup("unavailable")

    def resolve_at(
        self, scope: PolicyScope, *, effective: datetime, known: datetime
    ) -> ResolvedPolicy:
        try:
            effective, known = utc_datetime(effective), utc_datetime(known)
            with self._connect("ro") as db:
                db.execute("BEGIN")
                self._check(db)
                _policy_version(db)
                found = self._lookup(db, scope, effective, known)
                revision = found.revision
                if found.status != "recorded" or revision is None or revision.draft is None:
                    return ResolvedPolicy("unavailable")
                result = self._resolve(db, revision.draft, effect=effective, known=known)
                return ResolvedPolicy(
                    result.status,
                    result.manifest,
                    result.provider,
                    result.internal,
                    record_digest(revision),
                    revision.change.effective_at,
                )
        except sqlite3.Error, ValueError:
            return ResolvedPolicy("unavailable")

    def rejection_history(self) -> tuple[tuple[int, str, str], ...]:
        with self._connect("ro") as db:
            self._check(db)
            _policy_version(db)
            return tuple(db.execute("SELECT seq,reason,at FROM policy_rejections ORDER BY seq"))

    def policy_audit_history(self) -> tuple[AuditEntry, ...]:
        with self._connect("ro") as db:
            self._check(db)
            _policy_version(db)
            return tuple(
                AuditEntry(seq, event, digest, utc_datetime(at))
                for seq, event, digest, at in db.execute(
                    "SELECT seq,event,digest,at FROM policy_audit ORDER BY seq"
                )
            )
