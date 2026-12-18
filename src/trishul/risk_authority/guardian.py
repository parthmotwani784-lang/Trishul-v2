"""Offline account Guardian with durable latches and reviewed recovery."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..contracts.accounts import SessionLease
from ..contracts.guardian import (
    GuardianControl,
    GuardianMode,
    GuardianObservation,
    GuardianPolicy,
    GuardianProtection,
    GuardianProtectiveIntent,
    GuardianReceipt,
    GuardianResolution,
    GuardianState,
)
from ..contracts.identity import SessionIdentity
from ..contracts.policy_integration import Enrollment, EquityEvent, ExposureFeed, ExposureMember
from ..contracts.rule_evidence import ReviewApproval, record_digest
from ..contracts.types import decode_contract, exact_decimal, utc_datetime
from .exposure_index import account_exposure
from .guardian_adapter import FakeProtectiveAdapter
from .guardian_store import SCHEMA, record, stamp, unresolved_portfolio
from .integration_store import put
from .ledger import LedgerResult, _account_key, _exposure
from .ledger_schema import GUARDIAN_VERSION, INTEGRATED_VERSION
from .policy_ledger import PolicyLedger

# An experimental ceiling, not an operational latency bound.
MAX_PUBLICATION_ACCOUNTS = 10
PortfolioEvidence = tuple[EquityEvent, ExposureFeed, ExposureFeed, GuardianObservation]


@dataclass(frozen=True, slots=True)
class Assessment:
    mode: GuardianMode
    reason: str
    deadline: datetime
    shared_deadline: datetime
    evidence: str


class GuardianLedger(PolicyLedger):
    """Explicit migration target with an unbypassable transaction-time veto."""

    _guardian_required = True

    def enable_guardian(self) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            version = self._version(db)[1]
            if version == GUARDIAN_VERSION:
                self._guard(db)
                return LedgerResult("replayed", "guardian_schema_present")
            if version != INTEGRATED_VERSION:
                return LedgerResult("denied", "integrated_v5_required")
            self._guard(db)
            for statement in SCHEMA:
                db.execute(statement)
            db.execute(f"PRAGMA user_version={GUARDIAN_VERSION}")
            return LedgerResult("committed", "guardian_schema_enabled")

        return self._write(write)

    def _guardian_schema(self, db: sqlite3.Connection) -> None:
        self._guard(db)
        if self._version(db)[1] != GUARDIAN_VERSION:
            raise ValueError("Guardian schema required")

    @staticmethod
    def _guardian_policy(db: sqlite3.Connection, key: str) -> GuardianPolicy | None:
        row = db.execute("SELECT digest FROM guardian_policy WHERE account=?", (key,)).fetchone()
        return record(db, row[0], GuardianPolicy) if row else None

    @staticmethod
    def _get_guardian_state(db: sqlite3.Connection, key: str) -> GuardianState | None:
        row = db.execute("SELECT digest FROM guardian_state WHERE account=?", (key,)).fetchone()
        return record(db, row[0], GuardianState) if row else None

    def guardian_state(self, session: SessionIdentity) -> GuardianState | None:
        with self._connect() as db:
            self._guardian_schema(db)
            current = self._get_guardian_state(db, _account_key(session.account))
            return current if current is not None and current.session == session else None

    @staticmethod
    def _publish_state(db: sqlite3.Connection, key: str, state: GuardianState) -> None:
        digest = put(db, state)
        db.execute("INSERT INTO guardian_history VALUES(?,?,?)", (key, state.revision, digest))
        db.execute(
            """INSERT INTO guardian_state VALUES(?,?,?) ON CONFLICT(account) DO UPDATE
               SET digest=excluded.digest,shared_until=excluded.shared_until""",
            (key, digest, stamp(state.shared_until)),
        )

    def configure_guardian(
        self, policy: GuardianPolicy, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guardian_schema(db)
            item = GuardianPolicy.model_validate(policy)
            key = _account_key(item.scope.binding.account)
            at = utc_datetime(self._clock.now_utc())
            enrollment = self._enrollment(db, key, at)
            current = self._guardian_policy(db, key)
            if current == item:
                return LedgerResult("replayed", "same_guardian_policy")
            if (
                enrollment is None
                or item.scope != enrollment.scope
                or item.enrollment != record_digest(enrollment)
                or item.predecessor != (record_digest(current) if current else None)
                or not at < item.valid_until
            ):
                return LedgerResult("denied", "guardian_policy_scope_or_predecessor")
            if not self._review(db, item, record_digest(item.scope), approval, proposer, at):
                return LedgerResult("denied", "guardian_policy_unreviewed")
            db.execute(
                """INSERT INTO guardian_policy VALUES(?,?) ON CONFLICT(account)
                   DO UPDATE SET digest=excluded.digest""",
                (key, put(db, item)),
            )
            return LedgerResult("committed", "guardian_policy_reviewed")

        return self._write(write)

    def _current_scope(
        self, db: sqlite3.Connection, session: SessionIdentity, at: datetime
    ) -> tuple[str, GuardianPolicy, Enrollment, SessionLease] | None:
        key = _account_key(session.account)
        policy = self._guardian_policy(db, key)
        enrollment = self._enrollment(db, key, at)
        lease = self._lease(db, key)
        if (
            policy is None
            or enrollment is None
            or policy.enrollment != record_digest(enrollment)
            or policy.scope != enrollment.scope
            or at >= policy.valid_until
            or lease is None
            or lease[1]
            or lease[0].session != session
            or not lease[0].issued_at <= at < lease[0].claim.expires_at
        ):
            return None
        return key, policy, enrollment, lease[0]

    def _assess(
        self,
        db: sqlite3.Connection,
        scope: tuple[str, GuardianPolicy, Enrollment, SessionLease],
        item: GuardianObservation,
        at: datetime,
    ) -> Assessment:
        key, policy, enrolled, lease = scope
        max_age = timedelta(seconds=policy.max_evidence_age_seconds)
        expires = min(
            item.expires_at, item.event_at + max_age, lease.claim.expires_at, policy.valid_until
        )
        evidence = record_digest(item)
        if not item.received_at <= at < expires or not item.connected:
            return Assessment("hold", "connection_or_heartbeat_stale", expires, at, evidence)

        exposure = account_exposure(db, key, enrolled, item.session, at)
        rows = self._budget_rows(db, key)
        if (
            exposure is None
            or exposure.refs != (item.registry, item.reconciliation)
            or rows is None
        ):
            return Assessment("hold", "exposure_unverified", expires, at, evidence)
        shared = min(expires, exposure.ends)
        checkpoint = self._read_checkpoint(db, key)
        projection = self._projection(db, enrolled, at)
        if (
            checkpoint is None
            or projection is None
            or checkpoint.latest.session != item.session
            or record_digest(checkpoint) != item.checkpoint
            or checkpoint.policy_digest != projection[0].policy.revision_digest
            or not checkpoint.known_at <= item.received_at
            or exposure.source.as_of != checkpoint.latest.observation.event_at
        ):
            return Assessment("hold", "checkpoint_or_policy_unverified", expires, shared, evidence)
        mark = checkpoint.latest.observation
        deadline = min(
            shared,
            projection[1],
            mark.event_at + timedelta(seconds=enrolled.equity_age_seconds),
            checkpoint.next_boundary_before or expires,
        )
        if deadline <= at:
            return Assessment("hold", "checkpoint_expired", expires, shared, item.checkpoint)
        checks = (*checkpoint.policies, checkpoint.legacy_daily, checkpoint.legacy_overall)
        internal = {record_digest(rule) for rule in projection[0].policy.internal}
        if any(
            x is not None and x.breached_at is not None and x.rule_key not in internal
            for x in checks
        ):
            return Assessment(
                "breach", "provider_drawdown_breach", deadline, shared, item.checkpoint
            )
        if checkpoint.latched:
            return Assessment(
                "hold", "internal_drawdown_or_checkpoint_latch", deadline, shared, item.checkpoint
            )
        if any(
            x is not None
            and x.allowance - x.loss - _exposure(rows[0]).total - exposure.external
            <= policy.drawdown_buffer
            for x in checks
        ):
            return Assessment("hold", "internal_drawdown_buffer", deadline, shared, item.checkpoint)
        held = self._held(db, key)
        if held is not None and held[1] != "cleared":
            return Assessment("hold", "policy_hold", deadline, shared, held[0])
        for source in enrolled.watcher_sources if projection[0].mode != "manual" else ():
            healthy, end = self.watcher.health_within(db, source, at)
            if not healthy or end is None:
                return Assessment("hold", "mandatory_watcher_unavailable", deadline, shared, source)
            deadline = min(deadline, end)
        if item.available_margin is None or item.available_margin <= policy.minimum_free_margin:
            return Assessment(
                "hold", "margin_unavailable_or_below_buffer", deadline, shared, evidence
            )
        if not any(
            q.observed_at <= at < min(q.expires_at, q.observed_at + max_age) for q in item.quotes
        ):
            return Assessment("hold", "quote_unavailable", deadline, shared, evidence)
        # Portfolio uncertainties are dynamic checks, never used to latch an unaffected account.
        return Assessment("healthy", "verified_observation", deadline, shared, evidence)

    def publish_complete_portfolio(self, evidence: tuple[PortfolioEvidence, ...]) -> LedgerResult:
        """Publish an already assembled offline cohort in one ledger write.

        Use regular ingestion for separately arriving evidence. This entry point
        has no staging area and does not authorize or replace an admission.
        """
        if not 1 <= len(evidence) <= MAX_PUBLICATION_ACCOUNTS:
            return LedgerResult("denied", "portfolio_publication_size")
        event_at = evidence[0][0].observation.event_at
        keys = []
        for event, registry, reconciliation, observation in evidence:
            session = event.session
            if (
                registry.session != session
                or reconciliation.session != session
                or observation.session != session
                or registry.feed != "registry"
                or reconciliation.feed != "reconciliation"
                or registry.sequence != reconciliation.sequence
                or event.observation.event_at != event_at
                or registry.as_of != event_at
                or reconciliation.as_of != event_at
                or observation.event_at != event_at
                or not registry.complete
                or not reconciliation.complete
            ):
                return LedgerResult("denied", "portfolio_publication_incomplete")
            keys.append(_account_key(session.account))
        if len(set(keys)) != len(keys):
            return LedgerResult("denied", "portfolio_publication_duplicate_account")

        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guardian_schema(db)
            cohort = db.execute(
                """SELECT id FROM accounts WHERE portfolio_id=
                   (SELECT portfolio_id FROM accounts WHERE id=?) LIMIT ?""",
                (keys[0], MAX_PUBLICATION_ACCOUNTS + 1),
            ).fetchall()
            if {row[0] for row in cohort} != set(keys):
                return LedgerResult("denied", "portfolio_publication_incomplete")
            changed = False
            failure: LedgerResult | None = None
            for key, (event, registry, reconciliation, observation) in zip(
                keys, evidence, strict=True
            ):
                results = [self._append_equity(db, event)]
                if results[0].reason in {"checkpoint_updated", "same_equity_event"}:
                    results.extend(
                        self._observe_exposure(db, feed, refresh_replay=False)
                        for feed in (registry, reconciliation)
                    )
                    if all(r.status in {"committed", "replayed"} for r in results):
                        results.append(self._observe_guardian(db, observation))
                if len(results) == 4 and all(
                    r.status in {"committed", "replayed"} for r in results
                ):
                    changed |= any(r.status == "committed" for r in results)
                    continue

                # Persist original vetoes. If the checkpoint advanced without
                # both verified feeds, retire only this account's stale index.
                # A coherent pair remains usable by the protective path.
                if results[0].reason == "checkpoint_updated" and len(results) < 4:
                    db.execute(
                        "UPDATE verified_exposure SET state='reconcile' WHERE account=? AND state='ready'",
                        (key,),
                    )
                if failure is None:
                    failure = next(
                        (r for r in results if r.status not in {"committed", "replayed"}),
                        LedgerResult("denied", results[0].reason),
                    )
            if failure is not None:
                return failure
            if not changed:
                return LedgerResult("replayed", "portfolio_evidence_already_recorded")
            return LedgerResult("committed", "portfolio_evidence_recorded")

        return self._write(write)

    def observe_guardian(self, observation: GuardianObservation) -> LedgerResult:
        return self._write(lambda db: self._observe_guardian(db, observation))

    def _observe_guardian(
        self, db: sqlite3.Connection, observation: GuardianObservation
    ) -> LedgerResult:
        self._guardian_schema(db)
        item = GuardianObservation.model_validate(observation)
        at = utc_datetime(self._clock.now_utc())
        scope = self._current_scope(db, item.session, at)
        if scope is None or item.feed != self.trust.checkpoint_actor or item.received_at > at:
            return LedgerResult("denied", "guardian_unverified_feed_or_fence")
        key, policy, _, _ = scope
        previous = self._get_guardian_state(db, key)
        digest = record_digest(item)
        session_key = record_digest(item.session)
        stored = db.execute(
            "SELECT digest FROM guardian_observations WHERE account=? AND session=? AND sequence=?",
            (key, session_key, item.sequence),
        ).fetchone()
        if stored is not None and stored[0] == digest:
            return LedgerResult("replayed", "same_guardian_observation")
        prior = (
            record(db, previous.observation, GuardianObservation)
            if previous is not None and previous.observation is not None
            else None
        )
        expected = prior.sequence + 1 if prior is not None and prior.session == item.session else 1
        continuous = (
            stored is None
            and item.sequence == expected
            and item.predecessor == (previous.observation if previous else None)
            and (
                prior is None
                or (prior.event_at <= item.event_at and prior.received_at <= item.received_at)
            )
            and (previous is None or previous.at <= at)
        )
        if not continuous:
            if previous is not None and previous.at <= at:
                bad = put(db, item)
                fault = Assessment("hold", "guardian_sequence_conflict_or_gap", at, at, bad)
                self._transition(
                    db,
                    key,
                    previous.session,
                    previous.policy,
                    previous.observation,
                    previous,
                    fault,
                    at,
                )
            return LedgerResult("conflict", "guardian_sequence_conflict_or_gap")
        db.execute(
            "INSERT INTO guardian_observations VALUES(?,?,?,?)",
            (key, session_key, item.sequence, put(db, item)),
        )
        assessed = self._assess(db, scope, item, at)
        state = self._transition(
            db, key, item.session, record_digest(policy), digest, previous, assessed, at
        )
        return LedgerResult("committed", state.reason)

    def _transition(
        self,
        db: sqlite3.Connection,
        key: str,
        session: SessionIdentity,
        policy: str,
        observation: str | None,
        previous: GuardianState | None,
        assessed: Assessment,
        at: datetime,
    ) -> GuardianState:
        latch = previous.latch if previous else None
        latched_at = previous.latched_at if previous else None
        mode, reason = assessed.mode, assessed.reason
        if previous is not None:
            if previous.mode == "kill":
                mode, reason = "kill", previous.reason
            elif mode == "healthy" and (
                latch is not None
                or previous.session != session
                or at >= previous.valid_until
                or previous.policy != policy
            ):
                mode, reason = "recovery", "guardian_reviewed_reset_required"
        if mode != "healthy" and latch is None:
            latch, latched_at = assessed.evidence, at
        state = GuardianState(
            schema_version=1,
            session=session,
            revision=previous.revision + 1 if previous else 1,
            predecessor=record_digest(previous) if previous else None,
            policy=policy,
            observation=observation,
            at=at,
            valid_until=assessed.deadline,
            shared_until=assessed.shared_deadline,
            mode=mode,
            reason=reason,
            evidence=assessed.evidence,
            latch=latch,
            latched_at=latched_at,
        )
        self._publish_state(db, key, state)
        return state

    def control_guardian(
        self, control: GuardianControl, approval: ReviewApproval, proposer: str
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guardian_schema(db)
            item = GuardianControl.model_validate(control)
            at = utc_datetime(self._clock.now_utc())
            key = _account_key(item.session.account)
            previous = self._get_guardian_state(db, key)
            policy = self._guardian_policy(db, key)
            lease = self._lease(db, key)
            if (
                policy is None
                or (previous is not None and (previous.session != item.session or at < previous.at))
                or (record_digest(previous) if previous is not None else None)
                != item.expected_state
                or lease is None
                or lease[0].session != item.session
            ):
                return LedgerResult("denied", "guardian_control_scope_or_predecessor")
            if previous is None:
                if item.action != "kill" or not self._review(
                    db, item, record_digest(policy.scope), approval, proposer, at
                ):
                    return LedgerResult("denied", "guardian_control_unreviewed")
                digest = put(db, item)
                first = Assessment("kill", "manual_kill", at, at, digest)
                self._transition(
                    db, key, item.session, record_digest(policy), None, None, first, at
                )
                return LedgerResult("committed", "guardian_kill_recorded")
            if item.action == "reset":
                if previous.observation is None:
                    return LedgerResult("denied", "guardian_recovery_evidence_required")
                scope = self._current_scope(db, item.session, at)
                observation = record(db, previous.observation, GuardianObservation)
                balance = self._budget_rows(db, key)
                if (
                    scope is None
                    or balance is None
                    or previous.latch is None
                    or previous.policy != record_digest(policy)
                    or at >= previous.valid_until
                    or previous.latched_at is None
                    or observation.received_at <= previous.latched_at
                    or unresolved_portfolio(db, balance[0]["portfolio_id"])
                ):
                    return LedgerResult("denied", "guardian_recovery_evidence_required")
                assessed = self._assess(db, scope, observation, at)
                if assessed.mode != "healthy":
                    return LedgerResult("denied", "guardian_recovery_evidence_required")
            if not self._review(db, item, record_digest(policy.scope), approval, proposer, at):
                return LedgerResult("denied", "guardian_control_unreviewed")
            digest = put(db, item)
            if item.action == "kill":
                next_state = previous.model_copy(
                    update={
                        "at": at,
                        "mode": "kill",
                        "reason": "manual_kill",
                        "latch": digest,
                        "latched_at": at,
                    }
                )
            else:
                next_state = previous.model_copy(
                    update={
                        "at": at,
                        "mode": "healthy",
                        "reason": "reviewed_reset",
                        "latch": None,
                        "latched_at": None,
                    }
                )
            self._publish_state(
                db,
                key,
                next_state.model_copy(
                    update={
                        "predecessor": item.expected_state,
                        "revision": previous.revision + 1,
                        "evidence": digest,
                    }
                ),
            )
            return LedgerResult("committed", "guardian_" + item.action + "_recorded")

        return self._write(write)

    def expire_guardian(self, session: SessionIdentity) -> LedgerResult:
        """Evaluate a scheduled deadline using the injected clock."""

        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guardian_schema(db)
            key = _account_key(session.account)
            previous = self._get_guardian_state(db, key)
            at = utc_datetime(self._clock.now_utc())
            if previous is None or previous.session != session:
                return LedgerResult("denied", "guardian_unavailable")
            if previous.mode != "healthy" or at < previous.valid_until:
                return LedgerResult("replayed", "guardian_no_new_expiry")
            fault = Assessment(
                "hold", "guardian_evidence_expired", at, previous.shared_until, previous.evidence
            )
            self._transition(
                db, key, session, previous.policy, previous.observation, previous, fault, at
            )
            return LedgerResult("committed", fault.reason)

        return self._write(write)

    def _protective_target(
        self,
        db: sqlite3.Connection,
        scope: tuple[str, GuardianPolicy, Enrollment, SessionLease],
        action: GuardianProtection,
        at: datetime,
    ) -> tuple[ExposureMember, datetime] | None:
        key, policy, enrollment, lease = scope
        if (
            record_digest(policy) != action.policy
            or action.action not in policy.protection
            or not at < action.expires_at
        ):
            return None
        # Use the independent registry membership after cross-checking the pair.
        # Locally reserved but unacknowledged orders are absent from this source.
        indexed = account_exposure(db, key, enrollment, action.session, at)
        if indexed is None or indexed.refs != (action.registry, action.reconciliation):
            return None
        member = next(
            (m for m in indexed.source.members if m.obligation == action.obligation), None
        )
        if member is None or member.side != action.side:
            return None
        if action.action == "reduce":
            if (
                member.kind != "position"
                or action.target_id != member.obligation
                or not 0 < action.reduce_by <= member.quantity
                or (
                    enrollment.units == "contracts"
                    and action.reduce_by != action.reduce_by.to_integral_value()
                )
            ):
                return None
        else:
            order = db.execute(
                "SELECT broker_order,status,reserved FROM reservations WHERE account=? AND intent=?",
                (key, member.obligation),
            ).fetchone()
            if (
                member.kind != "reservation"
                or order is None
                or order[0] != action.target_id
                or order[1] not in {"accepted", "partial_fill"}
                or exact_decimal(order[2]) <= 0
            ):
                return None
        return member, min(
            action.expires_at, indexed.ends, policy.valid_until, lease.claim.expires_at
        )

    @staticmethod
    def _protective_status(
        db: sqlite3.Connection, digest: str, status: str, evidence: str, at: datetime
    ) -> None:
        db.execute(
            "UPDATE guardian_protective SET status=?,evidence=? WHERE intent=?",
            (status, evidence, digest),
        )
        db.execute(
            "INSERT INTO guardian_protective_history(intent,status,evidence,at) VALUES(?,?,?,?)",
            (digest, status, evidence, stamp(at)),
        )

    def queue_protection(
        self,
        request: GuardianProtection,
        approval: ReviewApproval,
        proposer: str,
        *,
        transaction: sqlite3.Connection | None = None,
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guardian_schema(db)
            action = GuardianProtection.model_validate(request)
            key = _account_key(action.session.account)
            prior = db.execute(
                "SELECT intent FROM guardian_protective WHERE account=? AND request=?",
                (key, action.request_id),
            ).fetchone()
            if prior:
                saved = record(db, prior[0], GuardianProtectiveIntent)
                return (
                    LedgerResult("replayed", "same_guardian_protection")
                    if saved.request == action
                    else LedgerResult("conflict", "guardian_protective_request_changed")
                )
            at = utc_datetime(self._clock.now_utc())
            scope = self._current_scope(db, action.session, at)
            verified = self._protective_target(db, scope, action, at) if scope else None
            if scope is None or verified is None:
                return LedgerResult("denied", "guardian_protective_target_unverified")
            member, expiry = verified
            if db.execute(
                """SELECT 1 FROM guardian_protective WHERE account=? AND target=?
                   AND status NOT IN ('reconciled','expired')""",
                (key, action.target_id),
            ).fetchone():
                return LedgerResult("busy", "guardian_protective_target_pending")
            if not self._review(db, action, record_digest(scope[1].scope), approval, proposer, at):
                return LedgerResult("denied", "guardian_protection_unreviewed")
            intent = GuardianProtectiveIntent(
                schema_version=1,
                request=action,
                opening_quantity=member.quantity,
                quote_instrument=member.instrument_id,
                approval=record_digest(approval),
                authorized_at=at,
                expires_at=min(expiry, approval.expires_at),
                adapter="synthetic_fixture",
            )
            if utc_datetime(self._clock.now_utc()) >= intent.expires_at:
                return LedgerResult("denied", "guardian_protection_expired")
            digest = put(db, intent)
            db.execute(
                "INSERT INTO guardian_protective VALUES(?,?,?,?,?,?)",
                (key, action.request_id, action.target_id, digest, "queued", digest),
            )
            db.execute(
                """INSERT INTO guardian_protective_history(intent,status,evidence,at)
                   VALUES(?, 'queued', ?, ?)""",
                (digest, digest, stamp(at)),
            )
            return LedgerResult("committed", "guardian_protection_queued")

        return self._write(write) if transaction is None else write(transaction)

    def protective_intent(
        self, session: SessionIdentity, request_id: str
    ) -> GuardianProtectiveIntent | None:
        with self._connect() as db:
            self._guardian_schema(db)
            saved = db.execute(
                "SELECT intent FROM guardian_protective WHERE account=? AND request=?",
                (_account_key(session.account), request_id),
            ).fetchone()
            intent = record(db, saved[0], GuardianProtectiveIntent) if saved else None
            return intent if intent is not None and intent.request.session == session else None

    def step_protection(
        self, session: SessionIdentity, request_id: str, adapter: FakeProtectiveAdapter
    ) -> LedgerResult:
        """Durably claim once, then allow only the built-in offline fixture adapter."""
        if type(adapter) is not FakeProtectiveAdapter:
            return LedgerResult("denied", "guardian_fixture_adapter_required")
        key = _account_key(session.account)

        def load(db: sqlite3.Connection) -> tuple[str, str, GuardianProtectiveIntent] | None:
            self._guardian_schema(db)
            row = db.execute(
                "SELECT intent,status FROM guardian_protective WHERE account=? AND request=?",
                (key, request_id),
            ).fetchone()
            if row is None:
                return None
            intent = record(db, row[0], GuardianProtectiveIntent)
            return (row[0], row[1], intent) if intent.request.session == session else None

        def execute(db: sqlite3.Connection, expected: str) -> LedgerResult:
            row = load(db)
            if row is None:
                return LedgerResult("denied", "guardian_protection_unknown_request")
            digest, status, intent = row
            if status != expected:
                if status in {"claimed", "unknown"}:
                    return LedgerResult("unknown", "guardian_protection_reconcile_original")
                return LedgerResult("replayed", "guardian_protection_already_processed")
            at = utc_datetime(self._clock.now_utc())
            scope = self._current_scope(db, session, at)
            verified = self._protective_target(db, scope, intent.request, at) if scope else None
            if (
                verified is None
                or verified[0].quantity != intent.opening_quantity
                or not intent.authorized_at <= at < min(intent.expires_at, verified[1])
            ):
                self._protective_status(db, digest, "expired", digest, at)
                return LedgerResult("denied", "guardian_protection_evidence_changed")
            if expected == "queued":
                self._protective_status(db, digest, "claimed", digest, at)
                previous = self._get_guardian_state(db, key)
                if previous is not None and previous.session == session:
                    pending = Assessment("hold", "protective_effect_unresolved", at, at, digest)
                    self._transition(
                        db,
                        key,
                        session,
                        previous.policy,
                        previous.observation,
                        previous,
                        pending,
                        at,
                    )
                return LedgerResult("committed", "guardian_protection_claimed")
            receipt = GuardianReceipt.model_validate(adapter.apply(intent, at))
            if not receipt_matches(intent, receipt):
                return LedgerResult("unknown", "guardian_protective_receipt_unverified")
            self._protective_status(db, digest, receipt.outcome, put(db, receipt), at)
            return LedgerResult(
                "unknown" if receipt.outcome == "unknown" else "committed",
                "guardian_protection_" + receipt.outcome,
            )

        claimed = self._write(lambda db: execute(db, "queued"))
        if claimed.status != "committed":
            return claimed
        finished = self._write(lambda db: execute(db, "claimed"))
        if finished.status == "busy":
            return LedgerResult("unknown", "guardian_protection_reconcile_original")
        return finished

    def reconcile_protection(
        self,
        resolution: GuardianResolution,
        approval: ReviewApproval,
        proposer: str,
        *,
        transaction: sqlite3.Connection | None = None,
    ) -> LedgerResult:
        def write(db: sqlite3.Connection) -> LedgerResult:
            self._guardian_schema(db)
            audited = GuardianResolution.model_validate(resolution)
            intent = record(db, audited.intent, GuardianProtectiveIntent)
            action, receipt = intent.request, audited.receipt
            key = _account_key(action.session.account)
            at = utc_datetime(self._clock.now_utc())
            current = self._lease(db, key)
            enrollment = self._enrollment(db, key, at)
            state = db.execute(
                "SELECT status,evidence FROM guardian_protective WHERE account=? AND intent=?",
                (key, audited.intent),
            ).fetchone()
            if state is not None and state[0] == "reconciled":
                return LedgerResult("replayed", "guardian_protection_reconciled")

            # Verify the protective action was authorized during a valid lease period.
            # Get the lease that was active at intent.authorized_at (original fence).
            authorized_at = utc_datetime(intent.authorized_at)
            original_lease = self._lease_at(db, key, authorized_at)
            if original_lease is None or original_lease[1]:
                return LedgerResult("denied", "guardian_resolution_no_original_lease")

            # Check if current lease fence differs from original fence.
            # If so, require explicit reviewed lineage via the reconciliation approval.
            fence_changed = (
                current is not None
                and current[0].session.fencing_token != original_lease[0].session.fencing_token
            )

            # The current lease may have expired, but reconciliation is allowed if:
            # 1. The original action was during a valid lease (checked above)
            # 2. The receipt matches and is verified (authenticated original-effect evidence)
            # 3. Current authoritative exposure evidence is available
            # 4. If fence changed, the approval provides explicit reviewed lineage for cross-fence reconciliation
            lease_valid_now = (
                current is not None
                and not current[1]
                and current[0].issued_at <= at < current[0].claim.expires_at
            )
            # Allow reconciliation after lease expiry for same-fence case.
            # The protective action was historically authorized; we only need current
            # authoritative exposure evidence and reviewed approval for the reconciliation itself.
            same_fence_after_expiry = not lease_valid_now and not fence_changed
            if same_fence_after_expiry:
                # Same-fence reconciliation after expiry is permitted with:
                # - Valid original lease at authorization time (already verified)
                # - Authenticated original-effect receipt (verified below)
                # - Current authoritative exposure pair (verified below)
                # - Reviewed approval for this reconciliation (verified below)
                pass

            if (
                state is None
                or state[0] not in {"applied", "partial", "unknown", "claimed"}
                or not receipt_matches(intent, receipt)
                or receipt.outcome == "unknown"
                or at < receipt.at
                or (current is None and not same_fence_after_expiry)
                or (current is not None and current[1])
                or enrollment is None
                or (state[0] in {"applied", "partial"} and record_digest(receipt) != state[1])
            ):
                return LedgerResult("denied", "guardian_resolution_unverified")

            # If fence changed, verify the approval explicitly authorizes reconciliation
            # under the new fence (reviewed lineage).
            if fence_changed:
                # The approval must be for this specific GuardianResolution record,
                # which binds the original protective intent, receipt, original fence,
                # and current fence. The scope is the enrollment scope (policy scope).
                # Use consume=False here; final verification at line 780 consumes the approval.
                if not self._review(
                    db,
                    audited,
                    record_digest(enrollment.scope),
                    approval,
                    proposer,
                    at,
                    consume=False,
                ):
                    return LedgerResult("denied", "guardian_resolution_unreviewed")

            verified = account_exposure(
                db,
                key,
                enrollment,
                current[0].session if current else original_lease[0].session,
                at,
            )
            if (
                verified is None
                or verified.refs != (audited.registry, audited.reconciliation)
                or verified.source.as_of <= receipt.at
                or audited.registry == action.registry
                or audited.reconciliation == action.reconciliation
            ):
                return LedgerResult("denied", "guardian_resolution_requires_fresh_pair")
            match = next(
                (m for m in verified.source.members if m.obligation == action.obligation), None
            )
            if action.action == "reduce":
                remaining = intent.opening_quantity - receipt.reduced_by
                if (remaining == 0 and match is not None) or (
                    remaining > 0
                    and (
                        match is None
                        or match.kind != "position"
                        or (match.quantity, match.side, match.instrument_id)
                        != (remaining, action.side, intent.quote_instrument)
                    )
                ):
                    return LedgerResult("denied", "guardian_resolution_quantity_unconfirmed")
            else:
                order = db.execute(
                    "SELECT broker_order,status,reserved FROM reservations WHERE account=? AND intent=?",
                    (key, action.obligation),
                ).fetchone()
                if (
                    order is None
                    or (order[0], order[1]) != (action.target_id, "canceled")
                    or exact_decimal(order[2]) != 0
                ):
                    return LedgerResult("denied", "guardian_resolution_cancel_unconfirmed")
            if not self._review(
                db, audited, record_digest(enrollment.scope), approval, proposer, at
            ):
                return LedgerResult("denied", "guardian_resolution_unreviewed")
            self._protective_status(db, audited.intent, "reconciled", put(db, audited), at)
            return LedgerResult("committed", "guardian_protection_reconciled")

        return self._write(write) if transaction is None else write(transaction)

    def _lease_at(
        self, db: sqlite3.Connection, account: str, at: datetime
    ) -> tuple[SessionLease, bool] | None:
        """Get the lease that was active at a specific time."""
        rows = db.execute(
            "SELECT payload, revoked_at FROM session_leases WHERE account = ? ORDER BY fence DESC",
            (account,),
        ).fetchall()
        for row in rows:
            lease = decode_contract(SessionLease, row["payload"])
            revoked = row["revoked_at"] is not None
            if lease.issued_at <= at < lease.claim.expires_at:
                return lease, revoked
        return None


def receipt_matches(intent: GuardianProtectiveIntent, receipt: GuardianReceipt) -> bool:
    action = intent.request
    if (
        receipt.intent != record_digest(intent)
        or receipt.session != action.session
        or receipt.target_id != action.target_id
        or not intent.authorized_at <= receipt.at < intent.expires_at
    ):
        return False
    if receipt.outcome == "unknown":
        return receipt.reduced_by == 0 and not receipt.canceled
    if action.action == "cancel":
        return receipt.outcome == "applied" and receipt.canceled and receipt.reduced_by == 0
    if receipt.canceled:
        return False
    if receipt.outcome == "applied":
        return receipt.reduced_by == action.reduce_by
    return 0 < receipt.reduced_by < action.reduce_by
