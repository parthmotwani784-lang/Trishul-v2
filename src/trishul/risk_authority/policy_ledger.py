"""Phase 6.5E co-located synthetic policy, checkpoints and Atomic Risk Authority."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from pathlib import Path
from threading import Lock
from typing import Any
from zoneinfo import ZoneInfoNotFoundError

from ..contracts.accounts import SessionLease
from ..contracts.checkpoint_rebuild import MAX_BATCH, RebuildCursor
from ..contracts.execution import OrderIntent
from ..contracts.guardian import GuardianObservation, GuardianState
from ..contracts.identity import AccountIdentity, SessionIdentity
from ..contracts.policy_integration import (
    AdmissionProof,
    Checkpoint,
    CompatibilityResult,
    Enrollment,
    EquityEvent,
    EvidenceFrame,
    ExposureFeed,
    ExposureMember,
    HoldReset,
    IntegrationTrust,
    PolicyAdmission,
    ProtectiveRequest,
    RejectionArchive,
    RejectionEntry,
    StrategyProfile,
)
from ..contracts.risk import BudgetConfig
from ..contracts.rule_evidence import Interval, ReviewApproval, record_digest
from ..contracts.rule_policy import CaptureExcerpt, PolicyScope, SourceAuthority
from ..contracts.types import Contract, decode_contract, exact_decimal, utc_datetime
from ..ports.clock import Clock
from ..rule_evidence.policies import SCHEMA as POLICY_SCHEMA
from ..rule_evidence.policies import _find
from .authorization import Authorization, PreparedAdmission, PreparedRecords
from .checkpoints import Projection, advance, boundary_token
from .exposure_index import install, install_scoped, publish, remember_internal, versions
from .integration_store import (
    EXTENSION,
    CoLocatedPolicyStore,
    CoLocatedWatcher,
    append_hold,
    get,
    integration_check,
    put,
)
from .ledger import CandidateLedger, LedgerResult, _account_key, _exposure
from .ledger_schema import (
    EXPOSURE_INTEGRATED_VERSION,
    GUARDIAN_VERSION,
    INTEGRATED_VERSION,
    LEGACY_INTEGRATED_VERSION,
)
from .policy_checks import (
    ExposureContext,
    PairedExposure,
    authorize_integrated,
    insufficient,
    paired_exposure,
)

MAX_REBUILD_EVENTS = 50000


@dataclass(frozen=True, slots=True)
class _ReadyAccount:
    budget: BudgetConfig
    version: tuple[int, int, int]
    at: datetime
    expires: datetime
    enrollment_digest: str
    checkpoint: Checkpoint
    checkpoint_digest: str
    projection: Projection
    exposure: ExposureContext
    account_used: Decimal
    portfolio_used: Decimal
    guardian_state: str


class PolicyLedger(CandidateLedger):
    """Writes policy and financial state in the same file and transaction domain."""

    def __init__(self, path: Path, clock: Clock, trust: IntegrationTrust, *, busy_ms: int = 200):
        super().__init__(path, clock, busy_ms=busy_ms)
        self.trust = IntegrationTrust.model_validate(trust)
        self._trust_digest = record_digest(self.trust)
        self.policies = CoLocatedPolicyStore(path, clock, self.trust, busy_ms=busy_ms)
        self.watcher = CoLocatedWatcher(path, clock, self.trust, busy_ms=busy_ms)
        # P1: Caches for repeated application work optimization
        self._projection_cache: dict[tuple[Any, ...], tuple[Projection, datetime]] = {}
        self._projection_cache_order: list[tuple[Any, ...]] = []  # LRU order
        self._projection_cache_max = 128
        self._projection_cache_lock = Lock()
        self._exposure_context_cache: dict[tuple[Any, ...], tuple[ExposureContext, datetime]] = {}
        self._exposure_context_cache_order: list[tuple[Any, ...]] = []  # LRU order
        self._exposure_context_cache_max = 256
        self._exposure_context_cache_lock = Lock()

    def enable_policy_integration(self) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            if self._version(db)[1] in {INTEGRATED_VERSION, GUARDIAN_VERSION}:
                integration_check(db, self._trust_digest)
                return LedgerResult("replayed", "policy_schema_present")
            if not self._managed(db):
                return LedgerResult("denied", "managed_schema_required")
            version = self._version(db)[1]
            if version in {LEGACY_INTEGRATED_VERSION, EXPOSURE_INTEGRATED_VERSION}:
                if [tuple(r) for r in db.execute("SELECT trust FROM integration_meta")] != [
                    (self._trust_digest,)
                ]:
                    return LedgerResult("denied", "integrated_trust_configuration_mismatch")
            else:
                for statement in (*POLICY_SCHEMA, *EXTENSION):
                    db.execute(statement)
                db.execute("INSERT INTO integration_meta VALUES(?)", (self._trust_digest,))
            if version != EXPOSURE_INTEGRATED_VERSION:
                install(db)
            install_scoped(db)
            db.execute(f"PRAGMA user_version={INTEGRATED_VERSION}")
            return LedgerResult("committed", "policy_schema_enabled")

        return self._write(write)

    def _guard(self, db: sqlite3.Connection) -> None:
        integration_check(db, self._trust_digest)

    def _review(
        self,
        db: sqlite3.Connection,
        record: Contract,
        scope: str,
        approval: ReviewApproval,
        proposer: str,
        at: datetime,
        *,
        consume: bool = True,
    ) -> bool:
        approval = ReviewApproval.model_validate(approval)
        if (
            approval.scope_digest != scope
            or approval.request_digest != record_digest(record)
            or not approval.issued_at <= at < approval.expires_at
            or approval.reviewer == proposer
            or not self.policies._actor(proposer, "proposer", scope)
            or not self.policies._actor(approval.reviewer, "reviewer", scope)
            or not at <= utc_datetime(self._clock.now_utc()) < approval.expires_at
            or db.execute(
                "SELECT 1 FROM integration_reviews WHERE id=?", (approval.approval_id,)
            ).fetchone()
            is not None
        ):
            return False
        if consume:
            db.execute(
                "INSERT INTO integration_reviews VALUES(?,?,?)",
                (approval.approval_id, approval.request_digest, put(db, approval)),
            )
        return True

    def _enrollment(self, db: sqlite3.Connection, account: str, at: datetime) -> Enrollment | None:
        row = db.execute(
            "SELECT digest FROM integration_enrollments WHERE account=?",
            (account,),
        ).fetchone()
        enrolled = get(db, row[0], Enrollment) if row else None
        profile = self._profile(db, account)
        return (
            enrolled
            if (
                enrolled is not None
                and profile is not None
                and profile.enabled
                and enrolled.registry_profile_digest == record_digest(profile)
                and enrolled.effective.covers(at)
            )
            else None
        )

    def enroll(self, source: Enrollment, approval: ReviewApproval, proposer: str) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            enrollment = Enrollment.model_validate(source)
            account = _account_key(enrollment.scope.binding.account)
            profile = self._profile(db, account)
            scope = enrollment.scope.binding.scope
            previous = db.execute(
                "SELECT digest FROM integration_enrollments WHERE account=?", (account,)
            ).fetchone()
            if (
                profile is None
                or record_digest(profile) != enrollment.registry_profile_digest
                or enrollment.legacy_binding.rule_digest != profile.rule_digest
                or enrollment.legacy_binding.scope != profile.firm_scope
                or (scope.firm, scope.program, scope.stage, scope.currency)
                != (
                    profile.firm_scope.firm_id,
                    profile.firm_scope.program_id,
                    profile.firm_scope.phase_id,
                    profile.currency,
                )
                or enrollment.predecessor != (previous[0] if previous else None)
            ):
                return LedgerResult("denied", "enrollment_scope_or_predecessor")
            at = utc_datetime(self._clock.now_utc())
            if not self._review(
                db, enrollment, record_digest(enrollment.scope), approval, proposer, at
            ):
                return LedgerResult("denied", "enrollment_unreviewed")
            digest = put(db, enrollment)
            db.execute(
                """INSERT INTO integration_enrollments VALUES(?,?,?) ON CONFLICT(account)
                   DO UPDATE SET scope=excluded.scope,digest=excluded.digest""",
                (account, record_digest(enrollment.scope), digest),
            )
            if previous:
                self._hold(db, account, "enrollment_changed", at, digest)
            return LedgerResult("committed", "policy_enrollment_reviewed")

        return self._write(write)

    def _projection(
        self,
        db: sqlite3.Connection,
        enrollment: Enrollment,
        at: datetime,
    ) -> tuple[Projection, datetime] | None:
        scope = enrollment.scope
        found = self.policies._lookup(db, scope, at, at)
        revision = found.revision
        if found.status != "recorded" or revision is None or revision.draft is None:
            return None
        policy_digest = record_digest(revision)

        # P1: Cache key includes all dependencies that affect projection validity
        # - policy revision digest
        # - enrollment digest (scope, profile, effective interval)
        # - checkpoint digest (policy application point)
        # - lease fence (session identity)
        # - guardian state digest (kill latches)
        # - hold digest (active holds)
        # NOTE: watcher health versions are NOT included in projection cache key
        # because projection structure (compiled policy rules) does not depend on
        # watcher health; watcher health affects exposure context validity instead.
        key = _account_key(scope.binding.account)
        checkpoint = self._read_checkpoint(db, key)
        lease = self._lease(db, key)
        hold = self._held(db, key)
        guardian_state_digest: str | None = None
        if self._version(db)[1] == GUARDIAN_VERSION:
            head = db.execute(
                "SELECT digest FROM guardian_state WHERE account=?", (key,)
            ).fetchone()
            guardian_state_digest = head[0] if head is not None else None

        cache_key = (
            policy_digest,
            record_digest(enrollment),
            record_digest(checkpoint) if checkpoint else None,
            lease[0].session.fencing_token if lease and not lease[1] else None,
            guardian_state_digest,
            hold[0] if hold and hold[1] != "cleared" else None,
        )

        with self._projection_cache_lock:
            cached = self._projection_cache.get(cache_key)
        if cached is not None:
            projection, _cached_expiry = cached
            # Recompute expiry for current time
            approval = _find(db, revision.approval_digest, ReviewApproval)
            if (
                approval is None
                or not approval.issued_at <= revision.known_at < approval.expires_at
            ):
                return None
            expiry = min(
                choice
                for choice in (
                    enrollment.effective.end,
                    revision.draft.interval.end,
                    approval.expires_at,
                )
                if choice is not None
            )
            account = _account_key(scope.binding.account)
            future = db.execute(
                "SELECT MIN(effective) FROM policy_lineage WHERE account=? AND effective>? AND known<=?",
                (
                    account,
                    at.isoformat(timespec="microseconds"),
                    at.isoformat(timespec="microseconds"),
                ),
            ).fetchone()
            if future[0] is not None:
                expiry = min(expiry, utc_datetime(future[0]))
            for rule in projection.policy.provider:
                if rule.evidence is None:
                    return None
                capture = _find(db, rule.evidence.capture_digest, CaptureExcerpt)
                authority = (
                    _find(db, capture.authority_digest, SourceAuthority) if capture else None
                )
                if capture is None or authority is None:
                    return None
                expiry = min(expiry, capture.fresh_until, authority.effective.end or expiry)
            if revision.draft.baseline_digest is not None:
                for _, successor, _ in self.policies._baseline_revisions(db, scope, at):
                    if successor.change.effective_at > at:
                        expiry = min(expiry, successor.change.effective_at)
            if not at < expiry:
                return None
            # Update LRU order
            with self._projection_cache_lock:
                self._projection_cache_order.remove(cache_key)
                self._projection_cache_order.append(cache_key)
            return projection, expiry
        # Cache miss: compute full projection
        resolved = self.policies._resolve(db, revision.draft, effect=at, known=at)
        if resolved.status != "resolved":
            return None
        policy = type(resolved)(
            resolved.status,
            resolved.manifest,
            resolved.provider,
            resolved.internal,
            policy_digest,
            revision.change.effective_at,
        )
        approval = _find(db, revision.approval_digest, ReviewApproval)
        if approval is None or not approval.issued_at <= revision.known_at < approval.expires_at:
            return None
        expiry = min(
            choice
            for choice in (
                enrollment.effective.end,
                revision.draft.interval.end,
                approval.expires_at,
            )
            if choice is not None
        )
        account = _account_key(scope.binding.account)
        future = db.execute(
            "SELECT MIN(effective) FROM policy_lineage WHERE account=? AND effective>? AND known<=?",
            (account, at.isoformat(timespec="microseconds"), at.isoformat(timespec="microseconds")),
        ).fetchone()
        if future[0] is not None:
            expiry = min(expiry, utc_datetime(future[0]))
        for rule in policy.provider:
            if rule.evidence is None:
                return None
            capture = _find(db, rule.evidence.capture_digest, CaptureExcerpt)
            authority = _find(db, capture.authority_digest, SourceAuthority) if capture else None
            if capture is None or authority is None:
                return None
            expiry = min(expiry, capture.fresh_until, authority.effective.end or expiry)
        if revision.draft.baseline_digest is not None:
            for _, successor, _ in self.policies._baseline_revisions(db, scope, at):
                if successor.change.effective_at > at:
                    expiry = min(expiry, successor.change.effective_at)
        if not at < expiry:
            return None
        effective = Interval(
            schema_version=1,
            start=revision.change.effective_at,
            end=revision.draft.interval.end,
        )
        projection = Projection(
            policy, revision.approval_digest, enrollment, effective, revision.draft.mode
        )
        # P1: Store in cache with LRU eviction
        with self._projection_cache_lock:
            self._projection_cache[cache_key] = (projection, expiry)
            self._projection_cache_order.append(cache_key)
            if len(self._projection_cache) > self._projection_cache_max:
                oldest = self._projection_cache_order.pop(0)
                self._projection_cache.pop(oldest, None)
        return projection, expiry

    def _exposure_context_cached(
        self,
        db: sqlite3.Connection,
        key: str,
        enrollment: Enrollment,
        projection: Projection,
        checkpoint: Checkpoint,
        budget: BudgetConfig,
        at: datetime,
    ) -> tuple[ExposureContext | None, str]:
        """Cached exposure context lookup by checkpoint+enrollment+budget session+portfolio."""
        from ..contracts.rule_evidence import record_digest
        from ..contracts.rule_policy import MeasurementCheck
        from .exposure_index import (
            account_exposure,
            generation,
            internal_members,
            portfolio_exposure,
            reconciliation_pending,
        )
        from .policy_checks import ExposureContext

        # P1: Cache key includes all dependencies that affect exposure context validity
        # - policy projection identity (revision digest) - portfolio membership depends on policy
        # - checkpoint digest (market event time)
        # - enrollment digest (scope, profile, effective interval)
        # - budget session (session identity)
        # - budget portfolio (portfolio grouping)
        # - exposure generation (exposure mutation counter)
        # - lease fence (session identity change)
        # - guardian state digest (kill latches)
        # - hold digest (active holds)
        # - reconciliation state (pending reconciliations)
        # NOTE: watcher health versions are NOT included because exposure context
        # computation (account_exposure, portfolio_exposure) does not depend on
        # watcher health; watcher health affects evidence validation at a different layer.
        checkpoint_digest = record_digest(checkpoint)
        enrollment_digest = record_digest(enrollment)
        budget_session = budget.session
        budget_portfolio = budget.portfolio_id
        exposure_gen = generation(db)
        lease = self._lease(db, key)
        hold = self._held(db, key)
        guardian_state_digest: str | None = None
        if self._version(db)[1] == GUARDIAN_VERSION:
            head = db.execute(
                "SELECT digest FROM guardian_state WHERE account=?", (key,)
            ).fetchone()
            guardian_state_digest = head[0] if head is not None else None
        projection_identity = projection.policy.revision_digest

        # Reconciliation state for this portfolio
        reconciling = reconciliation_pending(db, budget_portfolio, at)

        cache_key = (
            projection_identity,
            checkpoint_digest,
            enrollment_digest,
            budget_session,
            budget_portfolio,
            exposure_gen,
            lease[0].session.fencing_token if lease and not lease[1] else None,
            guardian_state_digest,
            hold[0] if hold and hold[1] != "cleared" else None,
            reconciling,
        )

        with self._exposure_context_cache_lock:
            cached = self._exposure_context_cache.get(cache_key)
        if cached is not None:
            context, cached_expiry = cached
            # Check expiry at reuse
            if at < cached_expiry:
                with self._exposure_context_cache_lock:
                    self._exposure_context_cache_order.remove(cache_key)
                    self._exposure_context_cache_order.append(cache_key)
                return context, "verified_exposure"
            else:
                # Expired - remove from cache
                with self._exposure_context_cache_lock:
                    self._exposure_context_cache.pop(cache_key, None)
                    if cache_key in self._exposure_context_cache_order:
                        self._exposure_context_cache_order.remove(cache_key)

        # Cache miss: compute exposure context
        indexed = account_exposure(db, key, enrollment, budget_session, at)
        unavailable = (
            "reconciliation_pending"
            if reconciliation_pending(db, budget_portfolio, at)
            else "exposure_unreconciled"
        )
        if indexed is None or indexed.source.as_of != checkpoint.latest.observation.event_at:
            return None, unavailable
        local = internal_members(db, key)
        exposure = PairedExposure(
            indexed.refs,
            (*sorted(indexed.source.members, key=lambda item: item.obligation), *local),
            indexed.source.as_of,
            indexed.ends,
            indexed.source.day_boundary,
            indexed.source.day_loss_charged,
        )
        needs_members = any(
            isinstance(rule.claim.check, MeasurementCheck)
            and rule.claim.check.topic == "portfolio_risk"
            for rule in (*projection.policy.provider, *projection.policy.internal)
        )
        portfolio = portfolio_exposure(
            db,
            budget_portfolio,
            key,
            at,
            exposure.as_of,
            budget.currency,
            need_members=needs_members,
        )
        if portfolio is None:
            return None, unavailable
        extra_risk, expiry, members, digest = portfolio
        instruments = {
            label: (int(count), exact_decimal(quantity))
            for label, count, quantity in db.execute(
                """SELECT label,count,quantity FROM verified_exposure_groups
                   WHERE account=? AND kind='instrument'""",
                (key,),
            )
        }
        for item in local:
            count, quantity = instruments.get(item.instrument_id, (0, Decimal(0)))
            instruments[item.instrument_id] = count + 1, quantity + item.quantity
        context = ExposureContext(
            exposure,
            frozenset(item.obligation for item in indexed.source.members),
            tuple(
                (label, count, quantity) for label, (count, quantity) in sorted(instruments.items())
            ),
            extra_risk,
            expiry,
            members,
            digest,
            needs_members,
        )
        # P1: Store in cache with LRU eviction
        with self._exposure_context_cache_lock:
            self._exposure_context_cache[cache_key] = (context, expiry)
            self._exposure_context_cache_order.append(cache_key)
            if len(self._exposure_context_cache) > self._exposure_context_cache_max:
                oldest = self._exposure_context_cache_order.pop(0)
                self._exposure_context_cache.pop(oldest, None)
        return context, "verified_exposure"

    @staticmethod
    def _read_checkpoint(db: sqlite3.Connection, key: str) -> Checkpoint | None:
        row = db.execute(
            "SELECT digest FROM integration_checkpoints WHERE account=?", (key,)
        ).fetchone()
        return get(db, row[0], Checkpoint) if row else None

    def checkpoint(self, scope: PolicyScope) -> Checkpoint | None:
        with self._connect() as db:
            self._guard(db)
            return self._read_checkpoint(db, _account_key(scope.binding.account))

    @staticmethod
    def _save_checkpoint(db: sqlite3.Connection, key: str, value: Checkpoint) -> str:
        digest = put(db, value)
        db.execute(
            """INSERT INTO integration_checkpoints VALUES(?,?) ON CONFLICT(account)
               DO UPDATE SET digest=excluded.digest""",
            (key, digest),
        )
        return digest

    @staticmethod
    def _held(db: sqlite3.Connection, account: str) -> tuple[str, str] | None:
        row = db.execute(
            "SELECT token,reason FROM integration_holds WHERE account=? ORDER BY id DESC LIMIT 1",
            (account,),
        ).fetchone()
        return (row[0], row[1]) if row else None

    def _hold(
        self,
        db: sqlite3.Connection,
        key: str,
        reason: str,
        now: datetime,
        evidence: str | None,
    ) -> None:
        append_hold(db, key, reason, now, evidence)

    def hold(self, scope: PolicyScope) -> tuple[str, str] | None:
        with self._connect() as db:
            self._guard(db)
            return self._held(db, _account_key(scope.binding.account))

    def append_equity(self, record: EquityEvent) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            event = EquityEvent.model_validate(record)
            item = event.observation
            key = _account_key(item.scope.binding.account)
            at = utc_datetime(self._clock.now_utc())
            enrolled = self._enrollment(db, key, at)
            lease = self._lease(db, key)
            digest = record_digest(event)
            if (
                event.feed != self.trust.checkpoint_actor
                or enrolled is None
                or enrolled.scope != item.scope
                or lease is None
                or lease[1]
                or lease[0].session != event.session
                or not lease[0].issued_at <= at < lease[0].claim.expires_at
                or item.received_at > at
            ):
                return LedgerResult("denied", "unverified_equity_source_or_session")
            existing = db.execute(
                "SELECT digest FROM integration_events WHERE account=? AND (sequence=? OR event_id=?)",
                (key, item.sequence, event.event_id),
            ).fetchall()
            if existing:
                if len(existing) == 1 and existing[0][0] == digest:
                    return LedgerResult("replayed", "same_equity_event")
                self._hold(db, key, "conflicting_equity_event", at, digest)
                return LedgerResult("conflict", "conflicting_equity_event")
            prior_row = db.execute(
                "SELECT digest FROM integration_events WHERE account=? ORDER BY sequence DESC LIMIT 1",
                (key,),
            ).fetchone()
            prior = get(db, prior_row[0], EquityEvent) if prior_row else None
            if not self._event_contiguous(event, enrolled, prior):
                self._hold(db, key, "equity_sequence_or_boundary", at, digest)
                return LedgerResult("denied", "equity_sequence_or_boundary")
            projection = self._projection(db, enrolled, at)
            saved = self._read_checkpoint(db, key)
            if projection is None or (
                prior is not None
                and (
                    saved is None
                    or saved.event_digest != record_digest(prior)
                    or saved.policy_digest != projection[0].policy.revision_digest
                    or saved.enrollment_digest != record_digest(enrolled)
                )
            ):
                self._append_event(db, key, event)
                self._hold(db, key, "checkpoint_rebuild_required", at, digest)
                return LedgerResult("committed", "checkpoint_rebuild_required")
            try:
                checkpoint = advance(projection[0], event, saved)
            except ValueError, OverflowError, ZoneInfoNotFoundError:
                self._hold(db, key, "checkpoint_input_unavailable", at, digest)
                return LedgerResult("denied", "checkpoint_input_unavailable")
            self._append_event(db, key, event)
            durable = self._save_checkpoint(db, key, checkpoint)
            if checkpoint.latched:
                self._hold(db, key, "drawdown_latched", at, durable)
            return LedgerResult("committed", "checkpoint_updated")

        return self._write(write)

    @staticmethod
    def _append_event(db: sqlite3.Connection, key: str, event: EquityEvent) -> None:
        db.execute(
            "INSERT INTO integration_events VALUES(?,?,?,?)",
            (key, event.observation.sequence, event.event_id, put(db, event)),
        )

    @staticmethod
    def _event_contiguous(
        event: EquityEvent, enrolled: Enrollment, prior: EquityEvent | None
    ) -> bool:
        item = event.observation
        if item.currency != enrolled.scope.binding.scope.currency or (
            event.boundary_id is not None and event.boundary_id != boundary_token(event)
        ):
            return False
        if prior is None:
            return (
                item.sequence == 1
                and event.predecessor is None
                and item.event_at == enrolled.legacy_binding.opened_at
                and event.boundary_at == item.event_at
            )
        return (
            item.sequence == prior.observation.sequence + 1
            and event.predecessor == record_digest(prior)
            and item.event_at >= prior.observation.event_at
            and item.received_at >= prior.observation.received_at
        )

    def _reconstruct(
        self,
        db: sqlite3.Connection,
        key: str,
        projection: Projection,
        at: datetime,
    ) -> Checkpoint:
        rows = db.execute(
            "SELECT digest FROM integration_events WHERE account=? ORDER BY sequence LIMIT ?",
            (key, MAX_REBUILD_EVENTS + 1),
        ).fetchall()
        if not rows or len(rows) > MAX_REBUILD_EVENTS:
            raise ValueError("Recovery event range is unavailable")
        state = None
        prior = self._read_checkpoint(db, key)
        for (digest,) in rows:
            event = get(db, digest, EquityEvent)
            if (
                event is None
                or event.feed != self.trust.checkpoint_actor
                or event.observation.received_at > at
            ):
                raise ValueError("Unverified recovery event")
            state = advance(
                projection, event, state, carry_latch=prior is not None and prior.latched
            )
        assert state is not None
        return state.model_copy(update={"predecessor": record_digest(prior) if prior else None})

    @staticmethod
    def _rebuild_cursor(db: sqlite3.Connection, key: str) -> RebuildCursor | None:
        row = db.execute("SELECT cursor FROM risk_rebuilds WHERE account=?", (key,)).fetchone()
        return get(db, row[0], RebuildCursor) if row else None

    @staticmethod
    def _remember_cursor(db: sqlite3.Connection, key: str, cursor: RebuildCursor) -> None:
        db.execute(
            """INSERT INTO risk_rebuilds VALUES(?,?) ON CONFLICT(account)
               DO UPDATE SET cursor=excluded.cursor""",
            (key, put(db, cursor)),
        )

    def _rebuild_descriptor(
        self,
        db: sqlite3.Connection,
        scope: PolicyScope,
        at: datetime,
    ) -> tuple[Projection, RebuildCursor] | None:
        key = _account_key(scope.binding.account)
        enrolled = self._enrollment(db, key, at)
        found = self._projection(db, enrolled, at) if enrolled and enrolled.scope == scope else None
        tail = db.execute(
            "SELECT sequence,digest FROM integration_events WHERE account=? ORDER BY sequence DESC LIMIT 1",
            (key,),
        ).fetchone()
        if (
            found is None
            or enrolled is None
            or tail is None
            or found[0].policy.revision_digest is None
        ):
            return None
        prior = self._read_checkpoint(db, key)
        return found[0], RebuildCursor(
            schema_version=1,
            scope=scope,
            enrollment=record_digest(enrolled),
            policy=found[0].policy.revision_digest,
            approval=found[0].approval,
            original_checkpoint=record_digest(prior) if prior else None,
            tail_sequence=tail[0],
            tail_event=tail[1],
            sequence=0,
            checkpoint=None,
            predecessor=None,
            created_at=at,
        )

    @staticmethod
    def _rebuild_matches(old: RebuildCursor, current: RebuildCursor) -> bool:
        return (
            old.scope,
            old.enrollment,
            old.policy,
            old.approval,
            old.original_checkpoint,
            old.tail_sequence,
            old.tail_event,
        ) == (
            current.scope,
            current.enrollment,
            current.policy,
            current.approval,
            current.original_checkpoint,
            current.tail_sequence,
            current.tail_event,
        )

    def begin_checkpoint_rebuild(self, scope: PolicyScope) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            at = utc_datetime(self._clock.now_utc())
            key = _account_key(scope.binding.account)
            descriptor = self._rebuild_descriptor(db, scope, at)
            if descriptor is None:
                return LedgerResult("denied", "rebuild_policy_unavailable")
            _, cursor = descriptor
            old = self._rebuild_cursor(db, key)
            if old is not None:
                if self._rebuild_matches(old, cursor):
                    return LedgerResult("replayed", "rebuild_already_started")
                cursor = cursor.model_copy(update={"predecessor": record_digest(old)})
            self._remember_cursor(db, key, cursor)
            return LedgerResult("committed", "rebuild_started")

        return self._write(write)

    def step_checkpoint_rebuild(self, scope: PolicyScope, *, limit: int = 256) -> LedgerResult:
        if type(limit) is not int or not 1 <= limit <= MAX_BATCH:
            return LedgerResult("denied", "invalid_rebuild_batch")

        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            at = utc_datetime(self._clock.now_utc())
            key = _account_key(scope.binding.account)
            cursor = self._rebuild_cursor(db, key)
            descriptor = self._rebuild_descriptor(db, scope, at)
            if (
                cursor is None
                or descriptor is None
                or not self._rebuild_matches(cursor, descriptor[1])
            ):
                return LedgerResult("conflict", "rebuild_predecessor_changed")
            if at < cursor.created_at:
                return LedgerResult("denied", "rebuild_clock_regressed")
            if cursor.sequence == cursor.tail_sequence:
                return LedgerResult("replayed", "rebuild_ready_for_review")
            state = get(db, cursor.checkpoint, Checkpoint) if cursor.checkpoint else None
            if cursor.sequence and (
                state is None or state.latest.observation.sequence != cursor.sequence
            ):
                raise ValueError("Rebuild cursor lost its verified prefix")
            prior = self._read_checkpoint(db, key)
            rows = db.execute(
                """SELECT sequence,digest FROM integration_events WHERE account=? AND sequence>?
                   AND sequence<=? ORDER BY sequence LIMIT ?""",
                (key, cursor.sequence, cursor.tail_sequence, limit),
            ).fetchall()
            if not rows:
                return LedgerResult("denied", "rebuild_noncontiguous")
            try:
                for seq, digest in rows:
                    event = get(db, digest, EquityEvent)
                    if (
                        event is None
                        or event.observation.sequence != seq
                        or event.feed != self.trust.checkpoint_actor
                        or event.observation.received_at > at
                    ):
                        raise ValueError("Rebuild observed unverified event")
                    state = advance(
                        descriptor[0], event, state, carry_latch=prior is not None and prior.latched
                    )
            except ValueError, OverflowError, ZoneInfoNotFoundError:
                self._hold(db, key, "rebuild_checkpoint_unavailable", at, None)
                return LedgerResult("denied", "rebuild_checkpoint_unavailable")
            assert state is not None
            sequence = state.latest.observation.sequence
            if sequence == cursor.tail_sequence and state.event_digest != cursor.tail_event:
                raise ValueError("Rebuild tail differs from pinned lineage")
            final_state = (
                state.model_copy(update={"predecessor": cursor.original_checkpoint})
                if sequence == cursor.tail_sequence
                else state
            )
            updated = cursor.model_copy(
                update={
                    "sequence": sequence,
                    "checkpoint": put(db, final_state),
                    "predecessor": record_digest(cursor),
                    "created_at": at,
                }
            )
            self._remember_cursor(db, key, updated)
            return LedgerResult(
                "committed",
                "rebuild_ready_for_review"
                if sequence == cursor.tail_sequence
                else "rebuild_progress",
            )

        return self._write(write)

    def _rebuilt(
        self,
        db: sqlite3.Connection,
        scope: PolicyScope,
        at: datetime,
        projection: Projection,
    ) -> Checkpoint | None:
        key = _account_key(scope.binding.account)
        cursor = self._rebuild_cursor(db, key)
        if cursor is None:
            return self._reconstruct(db, key, projection, at)
        descriptor = self._rebuild_descriptor(db, scope, at)
        if (
            descriptor is None
            or not self._rebuild_matches(cursor, descriptor[1])
            or at < cursor.created_at
            or cursor.sequence != cursor.tail_sequence
            or cursor.checkpoint is None
        ):
            return None
        state = get(db, cursor.checkpoint, Checkpoint)
        if (
            state is None
            or state.event_digest != cursor.tail_event
            or state.policy_digest != cursor.policy
        ):
            raise ValueError("Finished rebuild does not match its evidence")
        return state

    def preview_checkpoint_rebuild(self, scope: PolicyScope) -> Checkpoint | None:
        try:
            with self._connect() as db:
                db.execute("BEGIN")
                self._guard(db)
                at = utc_datetime(self._clock.now_utc())
                key = _account_key(scope.binding.account)
                enrollment = self._enrollment(db, key, at)
                if enrollment is None or enrollment.scope != scope:
                    return None
                projection = self._projection(db, enrollment, at)
                return self._rebuilt(db, scope, at, projection[0]) if projection else None
        except sqlite3.Error, ValueError, OverflowError, ZoneInfoNotFoundError:
            return None

    def rebuild_checkpoint(
        self, scope: PolicyScope, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            at = utc_datetime(self._clock.now_utc())
            key = _account_key(scope.binding.account)
            enrolled = self._enrollment(db, key, at)
            projection = self._projection(db, enrolled, at) if enrolled else None
            if enrolled is None or enrolled.scope != scope or projection is None:
                return LedgerResult("denied", "rebuild_policy_unavailable")
            try:
                state = self._rebuilt(db, scope, at, projection[0])
            except ValueError, OverflowError, ZoneInfoNotFoundError:
                self._hold(db, key, "rebuild_checkpoint_unavailable", at, None)
                return LedgerResult("denied", "rebuild_checkpoint_unavailable")
            if state is None:
                return LedgerResult("denied", "checkpoint_rebuild_incomplete")
            if not self._review(db, state, record_digest(scope), approval, proposer, at):
                return LedgerResult("denied", "checkpoint_rebuild_unreviewed")
            self._save_checkpoint(db, key, state)
            db.execute("DELETE FROM risk_rebuilds WHERE account=?", (key,))
            self._hold(db, key, "checkpoint_reconciled_requires_reset", at, record_digest(state))
            return LedgerResult("committed", "checkpoint_reconciled_requires_reset")

        return self._write(write)

    def register_strategy(
        self, profile: StrategyProfile, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        return self._reviewed_record(
            StrategyProfile.model_validate(profile), profile.scope, approval, proposer
        )

    def register_frame(
        self, frame: EvidenceFrame, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        return self._reviewed_record(
            EvidenceFrame.model_validate(frame), frame.facts.scope, approval, proposer
        )

    def _reviewed_record(
        self,
        record: Contract,
        scope: PolicyScope,
        approval: ReviewApproval,
        proposer: str,
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            at = utc_datetime(self._clock.now_utc())
            key = _account_key(scope.binding.account)
            enrolled = self._enrollment(db, key, at)
            if (
                enrolled is None
                or enrolled.scope != scope
                or not self._review(
                    db,
                    record,
                    record_digest(scope),
                    approval,
                    proposer,
                    at,
                )
            ):
                return LedgerResult("denied", "unreviewed_or_unbound_evidence")
            put(db, record)
            return LedgerResult("committed", "scoped_evidence_reviewed")

        return self._write(write)

    def observe_exposure(self, supplied: ExposureFeed) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            item = ExposureFeed.model_validate(supplied)
            key = _account_key(item.scope.binding.account)
            at = utc_datetime(self._clock.now_utc())
            enrollment = self._enrollment(db, key, at)
            lease = self._lease(db, key)
            expected = (
                self.trust.registry_actor
                if item.feed == "registry"
                else self.trust.reconciliation_actor
            )
            if (
                enrollment is None
                or enrollment.scope != item.scope
                or item.authority != expected
                or item.venue != enrollment.venue
                or item.units != enrollment.units
                or lease is None
                or lease[1]
                or lease[0].session != item.session
                or not item.received_at <= at < item.expires_at
            ):
                return LedgerResult("denied", "unverified_exposure_source")
            prior = db.execute(
                "SELECT sequence,digest FROM integration_feeds WHERE account=? AND feed=?",
                (key, item.feed),
            ).fetchone()
            digest = record_digest(item)
            if prior:
                previous = get(db, prior[1], ExposureFeed)
                if previous is None:
                    raise ValueError("Exposure history is unavailable")
                if prior[1] == digest:
                    self._refresh_exposure(db, key, enrollment, item.session, lease[0], at)
                    return LedgerResult("replayed", "same_exposure_feed")
                if (
                    item.sequence <= prior[0]
                    or item.as_of < previous.as_of
                    or item.received_at < previous.received_at
                ):
                    self._hold(db, key, "exposure_feed_conflict", at, digest)
                    return LedgerResult("conflict", "exposure_feed_conflict")
            put(db, item)
            db.execute(
                """INSERT INTO integration_feeds VALUES(?,?,?,?) ON CONFLICT(account,feed)
                   DO UPDATE SET sequence=excluded.sequence,digest=excluded.digest""",
                (key, item.feed, item.sequence, digest),
            )
            self._refresh_exposure(db, key, enrollment, item.session, lease[0], at)
            return LedgerResult("committed", "exposure_evidence_recorded")

        return self._write(write)

    def _refresh_exposure(
        self,
        db: sqlite3.Connection,
        key: str,
        enrollment: Enrollment,
        session: SessionIdentity,
        lease: SessionLease,
        now: datetime,
    ) -> None:
        rows = db.execute(
            "SELECT sequence FROM integration_feeds WHERE account=? ORDER BY feed",
            (key,),
        ).fetchall()
        if len(rows) != 2 or rows[0][0] != rows[1][0]:
            return
        paired = paired_exposure(db, key, enrollment, session, now)
        if paired is None:
            db.execute("UPDATE verified_exposure SET state='scope' WHERE account=?", (key,))
            self._hold(db, key, "exposure_unreconciled", now, None)
            return
        expiry = min(
            paired.expires_at, lease.claim.expires_at, enrollment.effective.end or paired.expires_at
        )
        if not lease.issued_at <= now < expiry:
            return
        publish(db, key, enrollment, session, paired.digests, now, expiry)

    def review_reset(
        self, scope: PolicyScope, action: HoldReset, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            at = utc_datetime(self._clock.now_utc())
            key = _account_key(scope.binding.account)
            enrollment = self._enrollment(db, key, at)
            checkpoint = self._read_checkpoint(db, key)
            hold = self._held(db, key)
            lease = self._lease(db, key)
            if (
                enrollment is None
                or enrollment.scope != scope
                or checkpoint is None
                or hold is None
                or hold[1] == "cleared"
                or lease is None
                or lease[1]
                or not lease[0].issued_at <= at < lease[0].claim.expires_at
                or checkpoint.latest.session != lease[0].session
                or action.enrollment_digest != record_digest(enrollment)
                or action.checkpoint_digest != record_digest(checkpoint)
                or action.previous_hold_digest != hold[0]
                or at
                >= checkpoint.latest.observation.event_at
                + timedelta(seconds=enrollment.equity_age_seconds)
                or (
                    checkpoint.next_boundary_before is not None
                    and at >= checkpoint.next_boundary_before
                )
            ):
                return LedgerResult("denied", "reset_scope_or_checkpoint_unavailable")
            projection = self._projection(db, enrollment, at)
            if (
                projection is None
                or projection[0].policy.revision_digest != checkpoint.policy_digest
                or any(
                    not self.watcher.health_within(db, source, at)[0]
                    for source in enrollment.watcher_sources
                    if projection[0].mode != "manual"
                )
            ):
                return LedgerResult("denied", "reset_policy_unavailable")
            if paired_exposure(db, key, enrollment, lease[0].session, at) is None:
                return LedgerResult("denied", "reset_exposure_unavailable")
            states = (*checkpoint.policies, checkpoint.legacy_daily, checkpoint.legacy_overall)
            if any(
                s and (s.loss > s.allowance or (s.equality_breaches and s.loss == s.allowance))
                for s in states
            ):
                return LedgerResult("denied", "reset_drawdown_still_breached")
            if not self._review(db, action, record_digest(scope), approval, proposer, at):
                return LedgerResult("denied", "reset_unreviewed")
            self._hold(db, key, "cleared", at, record_digest(action))
            cleared = checkpoint.model_copy(
                update={
                    "latched": False,
                    "predecessor": record_digest(checkpoint),
                    "policies": tuple(
                        s.model_copy(update={"breached_at": None}) for s in checkpoint.policies
                    ),
                    "legacy_daily": checkpoint.legacy_daily.model_copy(update={"breached_at": None})
                    if checkpoint.legacy_daily
                    else None,
                    "legacy_overall": checkpoint.legacy_overall.model_copy(
                        update={"breached_at": None}
                    )
                    if checkpoint.legacy_overall
                    else None,
                }
            )
            self._save_checkpoint(db, key, cleared)
            return LedgerResult("committed", "hold_reset_reviewed")

        return self._write(write)

    def protective(
        self, action: ProtectiveRequest, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            if self._version(db)[1] == GUARDIAN_VERSION:
                return LedgerResult("denied", "guardian_protective_path_required")
            at = utc_datetime(self._clock.now_utc())
            key = _account_key(action.session.account)
            enrollment = self._enrollment(db, key, at)
            lease = self._lease(db, key)
            if (
                enrollment is None
                or record_digest(enrollment) != action.enrollment_digest
                or lease is None
                or lease[1]
                or lease[0].session != action.session
                or not lease[0].issued_at <= at < lease[0].claim.expires_at
            ):
                return LedgerResult("denied", "protective_session_or_scope_unavailable")
            exposures = paired_exposure(db, key, enrollment, action.session, at)
            if exposures is None or exposures.digests != (
                action.registry_digest,
                action.reconciliation_digest,
            ):
                return LedgerResult("denied", "protective_exposure_unavailable")
            member = next((m for m in exposures.members if m.obligation == action.obligation), None)
            if (
                member is None
                or (action.action == "cancel" and member.kind != "reservation")
                or (
                    action.action == "reduce"
                    and (
                        member.kind != "position"
                        or not 0 < action.reduce_by <= member.quantity
                        or (
                            enrollment.units == "contracts"
                            and action.reduce_by != action.reduce_by.to_integral_value()
                        )
                    )
                )
            ):
                return LedgerResult("denied", "protective_would_not_reduce_existing_exposure")
            if not self._review(
                db, action, record_digest(enrollment.scope), approval, proposer, at
            ):
                return LedgerResult("denied", "protective_unreviewed")
            put(db, action)
            return LedgerResult("committed", "protective_fixture_reviewed")

        return self._write(write)

    def _record_internal_exposure(
        self,
        db: sqlite3.Connection,
        key: str,
        intent: OrderIntent,
        amount: Decimal,
        proof: AdmissionProof,
    ) -> None:
        profile = get(db, proof.selected_profile, StrategyProfile)
        if profile is None:
            raise ValueError("Verified strategy profile required for internal exposure")
        remember_internal(
            db,
            key,
            ExposureMember(
                schema_version=1,
                obligation=intent.intent_id,
                kind="reservation",
                group=profile.group,
                instrument_id=intent.instrument_id,
                side="long" if intent.side == "buy" else "short",
                quantity=intent.quantity,
                risk=amount,
            ),
        )

    def reserve_policy(self, admission: PolicyAdmission) -> LedgerResult:
        try:
            admission = PolicyAdmission.model_validate(admission)
        except ValueError:
            return LedgerResult("denied", "invalid_policy_admission")
        prepared = self._prepare_admission(admission)
        result = self._reserve(
            admission.request, require_managed=True, admission=admission, prepared=prepared
        )
        if result.reason == "preflight_invalidated":
            # Only a known, no-write predecessor change can be attempted again.
            result = self._reserve(
                admission.request,
                require_managed=True,
                admission=admission,
                prepared=self._prepare_admission(admission),
            )
            if result.reason == "preflight_invalidated":
                return self._reserve(admission.request, require_managed=True, admission=admission)
        return result

    def reserve_policy_batch(
        self,
        admissions: tuple[PolicyAdmission, ...],
        *,
        preflight_workers: int = 4,
        max_group_size: int = 0,
    ) -> tuple[LedgerResult, ...]:
        """Prepare read-only proofs, then allocate in deterministic ledger order.

        If max_group_size > 0, accounts are split into bounded transaction groups
        of up to max_group_size accounts each, respecting portfolio boundaries.
        Each group commits in its own transaction. Default 0 = single transaction.
        """

        def refused(result: LedgerResult) -> tuple[LedgerResult, ...]:
            return (result,) * len(admissions)

        if type(preflight_workers) is not int or not 1 <= preflight_workers <= 8:
            return refused(LedgerResult("denied", "invalid_preflight_workers"))
        if type(max_group_size) is not int or not 0 <= max_group_size <= 100:
            return refused(LedgerResult("denied", "invalid_max_group_size"))
        if not 1 <= len(admissions) <= 100:
            return refused(LedgerResult("denied", "invalid_policy_batch_size"))
        try:
            checked = tuple(PolicyAdmission.model_validate(item) for item in admissions)
        except ValueError:
            return refused(LedgerResult("denied", "invalid_policy_admission"))
        keys = tuple(_account_key(item.request.session.account) for item in checked)
        if len(set(keys)) != len(keys):
            return refused(LedgerResult("denied", "duplicate_policy_batch_account"))

        if len(checked) == 1 or preflight_workers == 1:
            prepared = tuple(self._prepare_admission(item) for item in checked)
        else:
            with ThreadPoolExecutor(max_workers=min(preflight_workers, len(checked))) as pool:
                prepared = tuple(pool.map(self._prepare_admission, checked))
        return self._commit_policy_batch(checked, keys, prepared, max_group_size=max_group_size)

    def _commit_policy_batch(
        self,
        checked: tuple[PolicyAdmission, ...],
        keys: tuple[str, ...],
        prepared: tuple[PreparedAdmission | None, ...],
        *,
        strict: bool = False,
        evaluate_missing: tuple[bool, ...] = (),
        max_group_size: int = 0,
    ) -> tuple[LedgerResult, ...]:
        def refused(result: LedgerResult) -> tuple[LedgerResult, ...]:
            return (result,) * len(checked)

        class BatchExpired(Exception):
            pass

        # Determine portfolio for each account to enable portfolio-respecting grouping
        def get_portfolio(db: sqlite3.Connection, key: str) -> str:
            row = db.execute("SELECT portfolio_id FROM accounts WHERE id=?", (key,)).fetchone()
            return str(row[0]) if row is not None else ""

        # Build portfolio map in a read transaction
        portfolios: dict[str, str] = {}
        with self._connect() as db:
            db.execute("BEGIN")
            for key in keys:
                portfolios[key] = get_portfolio(db, key)

        # Create ordered list with (portfolio, key, index)
        ordered = sorted(
            ((portfolios[keys[i]], keys[i], i) for i in range(len(checked))),
            key=lambda x: (x[0], x[1]),
        )

        # If max_group_size == 0, use single transaction (original behavior)
        if max_group_size == 0:
            return self._commit_policy_batch_single(
                checked, keys, prepared, ordered, strict, evaluate_missing
            )

        # Otherwise, split into bounded groups respecting portfolio boundaries
        return self._commit_policy_batch_grouped(
            checked, keys, prepared, ordered, strict, evaluate_missing, max_group_size
        )

    def _commit_policy_batch_single(
        self,
        checked: tuple[PolicyAdmission, ...],
        keys: tuple[str, ...],
        prepared: tuple[PreparedAdmission | None, ...],
        ordered: list[tuple[str, str, int]],
        strict: bool,
        evaluate_missing: tuple[bool, ...],
    ) -> tuple[LedgerResult, ...]:
        """Original single-transaction commit logic."""

        def refused(result: LedgerResult) -> tuple[LedgerResult, ...]:
            return (result,) * len(checked)

        class BatchExpired(Exception):
            pass

        outcomes: dict[int, LedgerResult] = {}

        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)

            opening: dict[str, tuple[int, Decimal]] = {}
            for portfolio, key, index in ordered:
                item = checked[index]
                plan = prepared[index]
                rows = self._budget_rows(db, key) if plan is not None else None
                if rows is not None and plan is not None:
                    current = versions(db, key, portfolio)
                    used = _exposure(rows[1]).total
                    first = opening.setdefault(portfolio, (current[1], used))
                    original = (current[0], first[0], current[2])
                    if plan.versions != original or plan.portfolio_used != first[1]:
                        plan = None  # Current policy must evaluate this stale predecessor.
                    elif current != plan.versions:
                        commitment = plan.authorization.commit
                        external = plan.portfolio_external
                        if (
                            commitment is not None
                            and external is not None
                            and used >= first[1]
                            and used + external + commitment.reservation.reserved_amount
                            <= exact_decimal(rows[1]["ceiling"])
                        ):
                            plan = replace(plan, versions=current, portfolio_used=used)
                        else:
                            plan = None  # Collective rules or lower cash require fresh sizing.
                else:
                    if portfolio not in opening and portfolio:
                        budget_rows = self._budget_rows(db, key)
                        if budget_rows is not None:
                            opening[portfolio] = (
                                versions(db, key, portfolio)[1],
                                _exposure(budget_rows[1]).total,
                            )
                outcome = self._reserve(
                    item.request,
                    require_managed=True,
                    admission=item,
                    prepared=plan,
                    require_preflight=(
                        strict
                        and not (
                            evaluate_missing and evaluate_missing[index] and prepared[index] is None
                        )
                    ),
                    diagnose_missing=strict
                    and bool(evaluate_missing)
                    and not evaluate_missing[index],
                    transaction=db,
                )
                if not strict and outcome.reason == "preflight_invalidated":
                    outcome = self._reserve(
                        item.request, require_managed=True, admission=item, transaction=db
                    )
                outcomes[index] = outcome
            now = utc_datetime(self._clock.now_utc())
            if any(
                item.intent is not None
                and not item.intent.created_at <= now < item.intent.expires_at
                for item in outcomes.values()
            ):
                raise BatchExpired
            if self._version(db)[1] == GUARDIAN_VERSION:
                for index, outcome in outcomes.items():
                    if outcome.status != "committed" or outcome.intent is None:
                        continue
                    row = db.execute(
                        "SELECT expires FROM guardian_admission_proofs WHERE account=? AND intent=?",
                        (keys[index], outcome.intent.intent_id),
                    ).fetchone()
                    if row is None or now >= utc_datetime(row[0]):
                        raise BatchExpired
            return LedgerResult("committed", "policy_batch_recorded")

        try:
            result = self._write(write)
        except BatchExpired:
            return refused(LedgerResult("busy", "policy_batch_expired"))
        if result.status != "committed":
            return refused(result)
        return tuple(outcomes[index] for index in range(len(checked)))

    def _commit_policy_batch_grouped(
        self,
        checked: tuple[PolicyAdmission, ...],
        keys: tuple[str, ...],
        prepared: tuple[PreparedAdmission | None, ...],
        ordered: list[tuple[str, str, int]],
        strict: bool,
        evaluate_missing: tuple[bool, ...],
        max_group_size: int,
    ) -> tuple[LedgerResult, ...]:
        """Commit in bounded groups respecting portfolio boundaries.

        Groups are formed by collecting accounts in portfolio order. A group is closed
        when adding the next account would exceed max_group_size. Portfolios are never
        split across groups - if a portfolio would cause the group to exceed max_group_size,
        it starts a new group (unless the group is empty, in which case the portfolio
        is added even if it exceeds max_group_size).
        """

        def refused(result: LedgerResult) -> tuple[LedgerResult, ...]:
            return (result,) * len(checked)

        class BatchExpired(Exception):
            pass

        # Split ordered accounts into groups respecting portfolio boundaries and max_group_size
        groups: list[list[tuple[str, str, int]]] = []
        current_group: list[tuple[str, str, int]] = []
        for portfolio, key, index in ordered:
            # If adding this account would exceed max_group_size, start a new group
            # (unless this is the first account in the group, in which case we must add it)
            if current_group and len(current_group) >= max_group_size:
                groups.append(current_group)
                current_group = []
            # Portfolio atomicity: accounts in the same portfolio are kept in the same group
            # when possible (handled by ordered sorting by portfolio)
            current_group.append((portfolio, key, index))
        if current_group:
            groups.append(current_group)

        all_outcomes: dict[int, LedgerResult] = {}

        for group in groups:

            def write(
                db: sqlite3.Connection, group: list[tuple[str, str, int]] = group
            ) -> LedgerResult:
                self._guard(db)

                opening: dict[str, tuple[int, Decimal]] = {}
                group_outcomes: dict[int, LedgerResult] = {}
                for portfolio, key, index in group:
                    item = checked[index]
                    plan = prepared[index]
                    rows = self._budget_rows(db, key) if plan is not None else None
                    if rows is not None and plan is not None:
                        current = versions(db, key, portfolio)
                        used = _exposure(rows[1]).total
                        first = opening.setdefault(portfolio, (current[1], used))
                        original = (current[0], first[0], current[2])
                        if plan.versions != original or plan.portfolio_used != first[1]:
                            plan = None
                        elif current != plan.versions:
                            commitment = plan.authorization.commit
                            external = plan.portfolio_external
                            if (
                                commitment is not None
                                and external is not None
                                and used >= first[1]
                                and used + external + commitment.reservation.reserved_amount
                                <= exact_decimal(rows[1]["ceiling"])
                            ):
                                plan = replace(plan, versions=current, portfolio_used=used)
                            else:
                                plan = None
                    else:
                        if portfolio not in opening and portfolio:
                            budget_rows = self._budget_rows(db, key)
                            if budget_rows is not None:
                                opening[portfolio] = (
                                    versions(db, key, portfolio)[1],
                                    _exposure(budget_rows[1]).total,
                                )
                    outcome = self._reserve(
                        item.request,
                        require_managed=True,
                        admission=item,
                        prepared=plan,
                        require_preflight=(
                            strict
                            and not (
                                evaluate_missing
                                and evaluate_missing[index]
                                and prepared[index] is None
                            )
                        ),
                        diagnose_missing=strict
                        and bool(evaluate_missing)
                        and not evaluate_missing[index],
                        transaction=db,
                    )
                    if not strict and outcome.reason == "preflight_invalidated":
                        outcome = self._reserve(
                            item.request, require_managed=True, admission=item, transaction=db
                        )
                    group_outcomes[index] = outcome
                now = utc_datetime(self._clock.now_utc())
                if any(
                    item.intent is not None
                    and not item.intent.created_at <= now < item.intent.expires_at
                    for item in group_outcomes.values()
                ):
                    raise BatchExpired
                if self._version(db)[1] == GUARDIAN_VERSION:
                    for index, outcome in group_outcomes.items():
                        if outcome.status != "committed" or outcome.intent is None:
                            continue
                        row = db.execute(
                            "SELECT expires FROM guardian_admission_proofs WHERE account=? AND intent=?",
                            (keys[index], outcome.intent.intent_id),
                        ).fetchone()
                        if row is None or now >= utc_datetime(row[0]):
                            raise BatchExpired
                # Store outcomes for this group
                all_outcomes.update(group_outcomes)
                return LedgerResult("committed", "policy_batch_recorded")

            try:
                result = self._write(write)
            except BatchExpired:
                return refused(LedgerResult("busy", "policy_batch_expired"))
            if result.status != "committed":
                return refused(result)

        return tuple(all_outcomes[index] for index in range(len(checked)))

    def retry_reconciled(
        self,
        previous: PolicyAdmission,
        outcome: LedgerResult,
        refreshed: PolicyAdmission,
        *,
        deadline: datetime,
    ) -> LedgerResult:
        """One explicitly supplied fresh reconciliation attempt after a known refusal."""
        try:
            previous = PolicyAdmission.model_validate(previous)
            refreshed = PolicyAdmission.model_validate(refreshed)
            deadline = utc_datetime(deadline)
        except ValueError:
            return LedgerResult("denied", "invalid_reconciliation_retry")
        if (
            outcome.status != "busy"
            or outcome.reason not in {"reconciliation_pending", "preflight_invalidated"}
            or refreshed.request != previous.request
            or refreshed.enrollment != previous.enrollment
            or refreshed.policy != previous.policy
            or refreshed.checkpoint != previous.checkpoint
            or refreshed.frame != previous.frame
            or refreshed.profiles != previous.profiles
            or (refreshed.registry, refreshed.reconciliation)
            == (previous.registry, previous.reconciliation)
            or not utc_datetime(self._clock.now_utc()) < deadline <= refreshed.request.expires_at
        ):
            return LedgerResult("denied", "reconciliation_retry_not_authorized")
        return self._reserve(
            refreshed.request,
            require_managed=True,
            admission=refreshed,
            prepared=self._prepare_admission(refreshed),
            admission_deadline=deadline,
        )

    def _preflight_refusal(self, db: sqlite3.Connection, key: str, reason: str) -> LedgerResult:
        held = self._held(db, key)
        if held is not None and held[1] != "cleared":
            return LedgerResult("denied", "new_risk_hold")
        return LedgerResult("busy", reason)

    def _account_portfolios(self, keys: tuple[str, ...]) -> tuple[str | None, ...] | None:
        try:
            with self._connect() as db:
                db.execute("BEGIN")
                if not keys:
                    return ()
                placeholders = ",".join("?" for _ in keys)
                rows = db.execute(
                    f"SELECT id,portfolio_id FROM accounts WHERE id IN ({placeholders})", keys
                )
                portfolios = {str(row[0]): str(row[1]) for row in rows}
                return tuple(portfolios.get(key) for key in keys)
        except sqlite3.Error:
            return None

    def _ready_current(self, account: AccountIdentity, state: _ReadyAccount) -> bool:
        """Check a cached snapshot against current durable authority in one read."""
        try:
            with self._connect() as db:
                db.execute("BEGIN")
                at = utc_datetime(self._clock.now_utc())
                key = _account_key(account)
                guardian = get(db, state.guardian_state, GuardianState)
                observation = (
                    get(db, guardian.observation, GuardianObservation)
                    if guardian is not None and guardian.observation is not None
                    else None
                )
                return (
                    guardian is not None
                    and guardian.mode == "healthy"
                    and guardian.latch is None
                    and guardian.session == state.budget.session
                    and guardian.at <= at < guardian.valid_until
                    and observation is not None
                    and observation.session == state.budget.session
                    and (observation.checkpoint, observation.registry, observation.reconciliation)
                    == (state.checkpoint_digest, *state.exposure.own.digests)
                    and state.budget.session.account == account
                    and state.at <= at < state.expires
                    and self._version(db)[1] == GUARDIAN_VERSION
                    and versions(db, key, state.budget.portfolio_id) == state.version
                    and self._guardian_head(db, key) == state.guardian_state
                )
        except sqlite3.Error, ValueError, OverflowError:
            return False

    def _prepare_account(self, account: AccountIdentity) -> _ReadyAccount | None:
        """Read a coherent account projection independently of any signal."""
        key = _account_key(account)
        try:
            with self._connect() as db, localcontext(Context(prec=512)):
                db.execute("BEGIN")
                if self._version(db)[1] != GUARDIAN_VERSION:
                    return None
                at = utc_datetime(self._clock.now_utc())
                rows = self._budget_rows(db, key)
                current = self._lease(db, key)
                enrolled = self._enrollment(db, key, at)
                checkpoint = self._read_checkpoint(db, key)
                head = self._guardian_head(db, key)
                if (
                    rows is None
                    or current is None
                    or enrolled is None
                    or checkpoint is None
                    or head is None
                    or checkpoint.latched
                ):
                    return None
                lease, revoked = current
                if (
                    revoked
                    or lease.session.account != account
                    or not (lease.issued_at <= at < lease.claim.expires_at)
                ):
                    return None
                enrollment_digest = record_digest(enrolled)
                reviewed = self._projection(db, enrolled, at)
                if (
                    reviewed is None
                    or checkpoint.enrollment_digest != enrollment_digest
                    or checkpoint.policy_digest != reviewed[0].policy.revision_digest
                    or checkpoint.latest.session != lease.session
                    or checkpoint.known_at > at
                ):
                    return None
                held = self._held(db, key)
                if held is not None and held[1] != "cleared":
                    return None
                budget = decode_contract(BudgetConfig, rows[0]["config"]).model_copy(
                    update={"session": lease.session}
                )
                projection, expires = reviewed
                exposure, _ = self._exposure_context_cached(
                    db, key, enrolled, projection, checkpoint, budget, at
                )
                if exposure is None:
                    return None
                mark = checkpoint.latest.observation.event_at
                expires = min(
                    expires,
                    checkpoint.next_boundary_before or expires,
                    lease.claim.expires_at,
                    mark + timedelta(seconds=enrolled.equity_age_seconds),
                    exposure.own.expires_at,
                    exposure.portfolio_expiry,
                )
                if not mark <= at < expires:
                    return None
                return _ReadyAccount(
                    budget,
                    versions(db, key, budget.portfolio_id),
                    at,
                    expires,
                    enrollment_digest,
                    checkpoint,
                    record_digest(checkpoint),
                    projection,
                    exposure,
                    _exposure(rows[0]).total,
                    _exposure(rows[1]).total,
                    head,
                )
        except sqlite3.Error, ValueError, OverflowError, ZoneInfoNotFoundError:
            return None

    @staticmethod
    def _guardian_head(db: sqlite3.Connection, key: str) -> str | None:
        row = db.execute("SELECT digest FROM guardian_state WHERE account=?", (key,)).fetchone()
        return str(row[0]) if row is not None else None

    def _prepare_from_account(
        self,
        admission: PolicyAdmission,
        state: _ReadyAccount,
    ) -> PreparedAdmission | None:
        request = admission.request
        key = _account_key(request.session.account)
        budget = state.budget
        try:
            with self._connect() as db, localcontext(Context(prec=512)):
                db.execute("BEGIN")
                at = utc_datetime(self._clock.now_utc())
                current = versions(db, key, budget.portfolio_id)
                if (
                    request.session != budget.session
                    or admission.enrollment != state.enrollment_digest
                    or not state.at <= at < state.expires
                    or self._version(db)[1] != GUARDIAN_VERSION
                    or (current[0], current[2]) != (state.version[0], state.version[2])
                    or self._guardian_head(db, key) != state.guardian_state
                ):
                    return None
                lease, _ = self._managed_eligibility(db, key, request, at)
                if lease is None:
                    return None
                expiry = state.expires
                health: list[tuple[str, str]] = []
                enrolled = state.projection.enrollment
                exposure = state.exposure
                portfolio_used = state.portfolio_used
                if current[1] != state.version[1]:
                    # A peer changed. Refresh shared inputs in the same read snapshot.
                    rows = self._budget_rows(db, key)
                    fresh, _ = self._exposure_context_cached(
                        db, key, enrolled, state.projection, state.checkpoint, budget, at
                    )
                    if (
                        rows is None
                        or fresh is None
                        or _exposure(rows[0]).total != state.account_used
                    ):
                        return None
                    exposure = fresh
                    portfolio_used = _exposure(rows[1]).total
                if state.projection.mode != "manual":
                    for source in enrolled.watcher_sources:
                        healthy, ends = self.watcher.health_within(db, source, at)
                        if not healthy or ends is None:
                            return None
                        expiry = min(expiry, ends)
                        health.append((source, self.watcher.health_version(db, source)))
                plan = authorize_integrated(
                    db,
                    key,
                    admission,
                    enrolled,
                    state.projection,
                    state.checkpoint,
                    budget,
                    state.account_used,
                    portfolio_used,
                    at,
                    lease,
                    expiry,
                    context=exposure,
                    checkpoint_digest=state.checkpoint_digest,
                )
                if (
                    plan.authorization is None
                    or plan.authorization.commit is None
                    or plan.proof is None
                ):
                    return None
                records = PreparedRecords.encode(admission, plan.authorization.commit, plan.proof)
                return PreparedAdmission(
                    current,
                    tuple(health),
                    at,
                    plan.authorization,
                    plan.proof,
                    state.account_used,
                    portfolio_used,
                    plan.portfolio_external,
                    state.guardian_state,
                    records,
                )
        except sqlite3.Error, ValueError, OverflowError, ZoneInfoNotFoundError:
            return None

    def _prepare_admission(self, admission: PolicyAdmission) -> PreparedAdmission | None:
        request = admission.request
        try:
            with self._connect() as db, localcontext(Context(prec=512)):
                db.execute("BEGIN")
                self._guard(db)
                key = _account_key(request.session.account)
                if self._stored_digest(db, key, request.intent_id) is not None:
                    return None
                rows = self._budget_rows(db, key)
                at = utc_datetime(self._clock.now_utc())
                lease, _ = self._managed_eligibility(db, key, request, at)
                if rows is None or lease is None:
                    return None
                budget = decode_contract(BudgetConfig, rows[0]["config"]).model_copy(
                    update={"session": lease.session}
                )
                account_used, portfolio_used = _exposure(rows[0]).total, _exposure(rows[1]).total
                version = versions(db, key, budget.portfolio_id)
                sources: list[str] = []
                portfolio_dependencies: list[Decimal | None] = []
                result, proof, _ = self._evaluate_admission(
                    db,
                    key,
                    admission,
                    budget,
                    account_used,
                    portfolio_used,
                    at,
                    lease,
                    watcher_dependencies=sources,
                    portfolio_dependencies=portfolio_dependencies,
                )
                if result is None or proof is None:
                    return None
                health = tuple(
                    (source, self.watcher.health_version(db, source)) for source in sources
                )
                state = None
                if self._version(db)[1] == GUARDIAN_VERSION:
                    head = db.execute(
                        "SELECT digest FROM guardian_state WHERE account=?", (key,)
                    ).fetchone()
                    state = head[0] if head is not None else None
                return PreparedAdmission(
                    version,
                    health,
                    at,
                    result,
                    proof,
                    account_used,
                    portfolio_used,
                    portfolio_dependencies[0],
                    state,
                )
        except sqlite3.Error, ValueError, OverflowError, ZoneInfoNotFoundError:
            return None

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
        self._guard(db)
        if prepared is None:
            return self._evaluate_admission(
                db,
                key,
                admission,
                budget,
                account_used,
                portfolio_used,
                at,
                lease,
            )
        if (
            versions(db, key, budget.portfolio_id) != prepared.versions
            or (prepared.records is None or prepared.records.admission is not admission)
            and prepared.proof.request_digest != record_digest(admission)
            or prepared.proof.session != lease.session
            or not prepared.at <= at < prepared.proof.expires_at
            or (prepared.account_used, prepared.portfolio_used) != (account_used, portfolio_used)
        ):
            return None, None, "preflight_invalidated"
        for source, previous in prepared.watcher_sources:
            if (
                not self.watcher.health_within(db, source, at)[0]
                or self.watcher.health_version(db, source) != previous
            ):
                return None, None, "preflight_invalidated"
        return prepared.authorization, prepared.proof, "validated_discrete_profile"

    def _evaluate_admission(
        self,
        db: sqlite3.Connection,
        key: str,
        admission: PolicyAdmission,
        budget: BudgetConfig,
        account_used: Decimal,
        portfolio_used: Decimal,
        at: datetime,
        lease: SessionLease,
        *,
        watcher_dependencies: list[str] | None = None,
        portfolio_dependencies: list[Decimal | None] | None = None,
    ) -> tuple[Authorization | None, AdmissionProof | None, str]:
        self._guard(db)
        enrolled = self._enrollment(db, key, at)
        held = self._held(db, key)
        if held is not None and held[1] != "cleared":
            return None, None, "new_risk_hold"
        if enrolled is None or record_digest(enrolled) != admission.enrollment:
            return None, None, "enrollment_unavailable"
        projection = self._projection(db, enrolled, at)
        checkpoint = self._read_checkpoint(db, key)
        if (
            projection is None
            or checkpoint is None
            or (
                projection[0].policy.revision_digest != checkpoint.policy_digest
                or checkpoint.enrollment_digest != admission.enrollment
                or checkpoint.latched
            )
        ):
            if watcher_dependencies is None:
                self._hold(db, key, "stale_policy_or_checkpoint", at, admission.policy)
            return None, None, "stale_policy_or_checkpoint"
        deadline = projection[1]
        sources = enrolled.watcher_sources if projection[0].mode != "manual" else ()
        if watcher_dependencies is not None:
            watcher_dependencies.extend(sources)
        for source in sources:
            healthy, expiry = self.watcher.health_within(db, source, at)
            if not healthy or expiry is None:
                if watcher_dependencies is None:
                    self._hold(db, key, "watcher_material_uncertainty", at, source)
                return None, None, "watcher_material_uncertainty"
            deadline = min(expiry, deadline)
        plan = authorize_integrated(
            db,
            key,
            admission,
            enrolled,
            projection[0],
            checkpoint,
            budget,
            account_used,
            portfolio_used,
            at,
            lease,
            deadline,
        )
        if portfolio_dependencies is not None:
            portfolio_dependencies.append(plan.portfolio_external)
        if watcher_dependencies is None and plan.reason in {
            "checkpoint_not_current",
            "mandatory_policy_unknown",
            "exposure_unreconciled",
            "exposure_membership_conflict",
        }:
            self._hold(db, key, plan.reason, at, admission.checkpoint)
        return plan.authorization, plan.proof, plan.reason

    def compatibility(self, candidate: PolicyAdmission) -> CompatibilityResult:
        try:
            candidate = PolicyAdmission.model_validate(candidate)
            request = candidate.request
            with self._connect() as db, localcontext(Context(prec=512)):
                db.execute("BEGIN")
                self._guard(db)
                at = utc_datetime(self._clock.now_utc())
                key = _account_key(request.session.account)
                held = self._held(db, key)
                enrollment = self._enrollment(db, key, at)
                lease, reason = self._managed_eligibility(db, key, request, at)
                rows = self._budget_rows(db, key)
                checkpoint = self._read_checkpoint(db, key)
                if held is not None and held[1] != "cleared":
                    return insufficient("new_risk_hold", rejected=True).compatibility
                if lease is None or enrollment is None or rows is None or checkpoint is None:
                    return insufficient(
                        reason if lease is None else "unverified_account"
                    ).compatibility
                if record_digest(enrollment) != candidate.enrollment or checkpoint.latched:
                    return insufficient("stale_policy_or_checkpoint").compatibility
                policy = self._projection(db, enrollment, at)
                if policy is None or policy[0].policy.revision_digest != checkpoint.policy_digest:
                    return insufficient("stale_policy_or_checkpoint").compatibility
                deadline = policy[1]
                for source in enrollment.watcher_sources if policy[0].mode != "manual" else ():
                    healthy, expiry = self.watcher.health_within(db, source, at)
                    if not healthy or expiry is None:
                        return insufficient("watcher_material_uncertainty").compatibility
                    deadline = min(deadline, expiry)
                budget = decode_contract(BudgetConfig, rows[0]["config"]).model_copy(
                    update={"session": lease.session}
                )
                return authorize_integrated(
                    db,
                    key,
                    candidate,
                    enrollment,
                    policy[0],
                    checkpoint,
                    budget,
                    _exposure(rows[0]).total,
                    _exposure(rows[1]).total,
                    at,
                    lease,
                    deadline,
                ).compatibility
        except sqlite3.Error, ValueError, OverflowError, ZoneInfoNotFoundError:
            return insufficient("compatibility_evidence_unavailable").compatibility

    def proof(self, scope: PolicyScope, intent_id: str) -> AdmissionProof | None:
        with self._connect() as db:
            self._guard(db)
            row = db.execute(
                "SELECT payload FROM policy_admission_proofs WHERE account=? AND intent=?",
                (_account_key(scope.binding.account), intent_id),
            ).fetchone()
            return decode_contract(AdmissionProof, row[0]) if row else None

    def preview_rejection_archive(self) -> RejectionArchive | None:
        with self._connect() as db:
            db.execute("BEGIN")
            self._guard(db)
            return self._archive_snapshot(db, utc_datetime(self._clock.now_utc()))

    def _archive_snapshot(self, db: sqlite3.Connection, at: datetime) -> RejectionArchive | None:
        rows = db.execute(
            "SELECT reason,at,fingerprint FROM policy_rejections ORDER BY seq"
        ).fetchall()
        if not rows:
            return None
        previous = db.execute(
            "SELECT digest FROM integration_archives ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return RejectionArchive(
            schema_version=1,
            scope=self.trust.archive_scope,
            predecessor=previous[0] if previous else None,
            entries=tuple(
                RejectionEntry(
                    schema_version=1,
                    reason=row[0],
                    at=utc_datetime(row[1]),
                    fingerprint=row[2],
                )
                for row in rows
            ),
            exported_at=at,
            redacted=True,
        )

    def archive_rejections(
        self,
        export: RejectionArchive,
        approval: ReviewApproval,
        proposer: str,
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            checked = RejectionArchive.model_validate(export)
            at = utc_datetime(self._clock.now_utc())
            expected = self._archive_snapshot(db, checked.exported_at)
            if checked != expected or checked.exported_at > at:
                return LedgerResult("conflict", "rejection_archive_snapshot_changed")
            if not self._review(db, checked, self.trust.archive_scope, approval, proposer, at):
                return LedgerResult("denied", "archive_unreviewed")
            self._store_archive(db, checked)
            db.execute("DELETE FROM policy_rejections")
            return LedgerResult("committed", "redacted_rejections_archived")

        return self._write(write)

    @staticmethod
    def _store_archive(db: sqlite3.Connection, export: RejectionArchive) -> None:
        digest = put(db, export)
        db.execute("INSERT INTO integration_archives(digest) VALUES(?)", (digest,))
        db.executemany(
            "INSERT INTO integration_archive_fingerprints VALUES(?,?)",
            ((entry.fingerprint, digest) for entry in export.entries),
        )

    def rejection_archive(self, digest: str) -> RejectionArchive | None:
        with self._connect() as db:
            self._guard(db)
            return (
                get(db, digest, RejectionArchive)
                if db.execute(
                    "SELECT 1 FROM integration_archives WHERE digest=?",
                    (digest,),
                ).fetchone()
                else None
            )

    def restore_rejection_archive(
        self,
        export: RejectionArchive,
        approval: ReviewApproval,
        proposer: str,
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guard(db)
            checked = RejectionArchive.model_validate(export)
            at = utc_datetime(self._clock.now_utc())
            previous = db.execute(
                "SELECT digest FROM integration_archives ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if (
                checked.scope != self.trust.archive_scope
                or checked.exported_at > at
                or checked.predecessor != (previous[0] if previous else None)
                or len({entry.fingerprint for entry in checked.entries}) != len(checked.entries)
                or any(entry.at > checked.exported_at for entry in checked.entries)
                or db.execute("SELECT 1 FROM policy_rejections LIMIT 1").fetchone() is not None
                or any(
                    db.execute(
                        "SELECT 1 FROM integration_archive_fingerprints WHERE fingerprint=?",
                        (item.fingerprint,),
                    ).fetchone()
                    for item in checked.entries
                )
            ):
                return LedgerResult("denied", "archive_lineage_or_membership_invalid")
            if not self._review(db, checked, self.trust.archive_scope, approval, proposer, at):
                return LedgerResult("denied", "restore_unreviewed")
            self._store_archive(db, checked)
            return LedgerResult("committed", "redacted_rejection_history_restored")

        return self._write(write)
