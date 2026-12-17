"""Offline execution of durable, Guardian-checked intents against a fixture broker."""

import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from time import perf_counter_ns
from typing import Literal

from ..contracts.events import EventEnvelope
from ..contracts.execution import ExecutionReport, OrderIntent
from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import AdmissionProof
from ..contracts.risk import RiskRequest
from ..contracts.rule_evidence import record_digest
from ..contracts.types import canonical_bytes, decode_contract, utc_datetime
from ..risk_authority.exposure_index import account_exposure, reconciliation_pending
from ..risk_authority.guardian import GuardianLedger
from ..risk_authority.guardian_store import stamp, unresolved_portfolio
from ..risk_authority.ledger import LedgerResult, _account_key
from ..risk_authority.ledger_schema import GUARDIAN_VERSION
from . import protected_fixture as fixture
from .simulator import SimulatedBroker, accepted_report, next_report


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    status: str
    reason: str
    claim_ns: int
    adapter_ns: int
    reconciliation_ns: int


class Shiva:
    """One durable claim per account/intent. Unknown claims are never resubmitted."""

    def __init__(self, ledger: GuardianLedger, adapter: SimulatedBroker) -> None:
        if type(adapter) is not SimulatedBroker:
            raise ValueError("Only the built-in simulated broker is allowed")
        self._ledger = ledger
        self._adapter = adapter

    @staticmethod
    def _schema(db: sqlite3.Connection) -> None:
        db.execute("""CREATE TABLE IF NOT EXISTS shiva_simulated_claims (
            account TEXT NOT NULL, intent TEXT NOT NULL, payload BLOB NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('claimed','confirmed')),
            PRIMARY KEY(account,intent),
            FOREIGN KEY(account,intent) REFERENCES intents(account,id)
        ) STRICT""")

    def submit(self, account: AccountIdentity, intent_id: str) -> ExecutionOutcome:
        if account.environment != "offline":
            return ExecutionOutcome("denied", "offline_only", 0, 0, 0)
        key = _account_key(account)
        started = perf_counter_ns()

        def claim(db: sqlite3.Connection) -> LedgerResult:
            self._ledger._guardian_schema(db)
            self._schema(db)
            existing = db.execute(
                "SELECT state FROM shiva_simulated_claims WHERE account=? AND intent=?",
                (key, intent_id),
            ).fetchone()
            if existing:
                return LedgerResult("unknown", "reconcile_original_claim")
            row = db.execute(
                """SELECT r.request,r.status,i.payload,o.payload AS outbox,
                   p.payload AS proof,g.state,g.expires
                   FROM reservations r JOIN intents i ON i.account=r.account AND i.id=r.intent
                   JOIN outbox o ON o.account=r.account AND o.intent=r.intent
                   JOIN policy_admission_proofs p ON p.account=r.account AND p.intent=r.intent
                   JOIN guardian_admission_proofs g ON g.account=r.account AND g.intent=r.intent
                   WHERE r.account=? AND r.intent=?""",
                (key, intent_id),
            ).fetchone()
            if row is None or row["status"] != "reserved":
                return LedgerResult("denied", "durable_authorization_required")
            intent = decode_contract(OrderIntent, row["payload"])
            request = decode_contract(RiskRequest, row["request"])
            proof = decode_contract(AdmissionProof, row["proof"])
            envelope = decode_contract(EventEnvelope, row["outbox"])
            protected = fixture.binding(db, intent)
            if protected is not None and fixture.acceptance(db, intent) is None:
                return LedgerResult("denied", "protected_signal_acceptance_required")
            at = utc_datetime(self._ledger._clock.now_utc())
            current = self._ledger._get_guardian_state(db, key)
            enrollment = self._ledger._enrollment(db, key, at)
            held = self._ledger._held(db, key)
            lease, reason = self._ledger._managed_eligibility(db, key, request, at)
            if lease is None:
                return LedgerResult("denied", reason)
            checkpoint = self._ledger._read_checkpoint(db, key)
            projection = self._ledger._projection(db, enrollment, at) if enrollment else None
            exposure = (
                account_exposure(db, key, enrollment, intent.session, at) if enrollment else None
            )
            portfolio = db.execute(
                "SELECT portfolio_id FROM accounts WHERE id=?", (key,)
            ).fetchone()
            stale_peer = (
                db.execute(
                    """SELECT 1 FROM accounts a LEFT JOIN guardian_state s ON s.account=a.id
                       WHERE a.portfolio_id=? AND (s.account IS NULL OR s.shared_until<=?) LIMIT 1""",
                    (portfolio[0], stamp(at)),
                ).fetchone()
                if portfolio
                else True
            )
            if (
                self._ledger._version(db)[1] != GUARDIAN_VERSION
                or intent.session.account != account
                or intent.session != request.session
                or intent.purpose != "new_risk"
                or not isinstance(envelope.payload, OrderIntent)
                or canonical_bytes(envelope.payload) != canonical_bytes(intent)
                or proof.session != intent.session
                or current is None
                or record_digest(current) != row["state"]
                or current.session != intent.session
                or current.mode != "healthy"
                or current.latch is not None
                or held is not None
                and held[1] != "cleared"
                or checkpoint is None
                or record_digest(checkpoint) != proof.checkpoint
                or checkpoint.event_digest != proof.equity_event
                or exposure is None
                or exposure.refs != (proof.registry, proof.reconciliation)
                or exposure.source.as_of != checkpoint.latest.observation.event_at
                or not portfolio
                or stale_peer is not None
                or unresolved_portfolio(db, portfolio[0])
                or reconciliation_pending(db, portfolio[0], at)
                or projection is None
                or projection[0].policy.revision_digest != proof.policy
                or not intent.created_at
                <= at
                < min(
                    intent.expires_at,
                    proof.expires_at,
                    current.valid_until,
                    lease.claim.expires_at,
                    utc_datetime(row["expires"]),
                    projection[1],
                )
            ):
                return LedgerResult("denied", "authorization_or_guardian_stale")
            db.execute(
                "INSERT INTO shiva_simulated_claims VALUES (?,?,?,'claimed')",
                (key, intent_id, canonical_bytes(intent)),
            )
            db.execute(
                "INSERT INTO conflicts VALUES (?, 'exposure_conflict', ?, ?)",
                (key, "shiva-claim:" + intent_id, sha256(canonical_bytes(intent)).hexdigest()),
            )
            final = utc_datetime(self._ledger._clock.now_utc())
            if (
                not at
                <= final
                < min(
                    intent.expires_at,
                    proof.expires_at,
                    current.valid_until,
                    lease.claim.expires_at,
                    utc_datetime(row["expires"]),
                    projection[1],
                )
            ):
                raise ValueError("authorization expired before commit")
            reason = "protected_claimed" if protected is not None else "simulated_claimed"
            return LedgerResult("committed", reason, intent)

        claimed = self._ledger._write(claim)
        claim_ns = perf_counter_ns() - started
        if claimed.status != "committed" or claimed.intent is None:
            return ExecutionOutcome(claimed.status, claimed.reason, claim_ns, 0, 0)
        intent = claimed.intent

        def check_and_attach(db: sqlite3.Connection) -> LedgerResult:
            self._ledger._guardian_schema(db)
            at = utc_datetime(self._ledger._clock.now_utc())
            guardian = self._ledger._get_guardian_state(db, key)
            pinned = db.execute(
                "SELECT state,expires FROM guardian_admission_proofs WHERE account=? AND intent=?",
                (key, intent_id),
            ).fetchone()
            current_lease = self._ledger._lease(db, key)
            hold = self._ledger._held(db, key)
            if (
                pinned is None
                or guardian is None
                or record_digest(guardian) != pinned[0]
                or guardian.mode != "healthy"
                or guardian.latch is not None
                or current_lease is None
                or current_lease[1]
                or current_lease[0].session != intent.session
                or hold is not None
                and hold[1] != "cleared"
                or not at
                < min(
                    intent.expires_at,
                    guardian.valid_until,
                    current_lease[0].claim.expires_at,
                    utc_datetime(pinned[1]),
                )
            ):
                return LedgerResult("unknown", "claim_guardian_changed")
            protected = fixture.binding(db, intent)
            if protected is None:
                if claimed.reason == "protected_claimed":
                    raise ValueError("protected claim lost its authorization")
                return LedgerResult("committed", "unprotected_fixture_ready")
            acceptance = fixture.acceptance(db, intent)
            if acceptance is None or not acceptance[1] <= protected[1] <= at:
                return LedgerResult("unknown", "protected_acceptance_changed")
            fixture.attach(db, intent, protected[0])
            fixture.append(db, accepted_report(intent, at), acceptance[0], None)
            if (
                not at
                <= utc_datetime(self._ledger._clock.now_utc())
                < min(
                    intent.expires_at,
                    protected[0].signal.expires_at,
                    guardian.valid_until,
                    current_lease[0].claim.expires_at,
                    utc_datetime(pinned[1]),
                )
            ):
                raise ValueError("protected effect validity expired before commit")
            return LedgerResult("committed", "bracket_attached")

        try:
            if claimed.reason == "protected_claimed":
                ready = self._ledger._write(check_and_attach)
            else:
                with self._ledger._connect() as db:
                    ready = check_and_attach(db)
        except sqlite3.Error, ValueError:
            return ExecutionOutcome("unknown", "claim_guardian_unavailable", claim_ns, 0, 0)
        if ready.status != "committed":
            return ExecutionOutcome("unknown", ready.reason, claim_ns, 0, 0)
        began = perf_counter_ns()
        try:
            if ready.reason == "bracket_attached":
                report = None if self._adapter.lose_ack else self._witness(intent)
            else:
                report = self._adapter.submit(intent, utc_datetime(self._ledger._clock.now_utc()))
        except sqlite3.Error, ValueError, OSError:
            report = None
        adapter_ns = perf_counter_ns() - began
        if report is None:
            return ExecutionOutcome("unknown", "reconcile_original_claim", claim_ns, adapter_ns, 0)
        began = perf_counter_ns()
        outcome = self._record(claimed.intent, report)
        return ExecutionOutcome(
            outcome.status, outcome.reason, claim_ns, adapter_ns, perf_counter_ns() - began
        )

    def _witness(self, intent: OrderIntent) -> ExecutionReport | None:
        with self._ledger._connect() as db:
            protected = fixture.binding(db, intent)
            if protected is not None:
                return fixture.witness(db, intent, *protected)
        return self._adapter.lookup(intent)

    def advance_protected(
        self,
        account: AccountIdentity,
        intent_id: str,
        status: Literal["partial_fill", "filled", "canceled"],
        *,
        cumulative: Decimal,
        boundary: int,
        fill_price: Decimal | None = None,
    ) -> ExecutionOutcome:
        """Advance an armed fixture order by one reconciled event."""

        def advance(db: sqlite3.Connection) -> LedgerResult:
            key = _account_key(account)
            intent = self._ledger._related_intent(db, key, intent_id)
            matched = fixture.binding(db, intent)
            row = fixture.latest(db, intent)
            if matched is None or row is None:
                return LedgerResult("denied", "armed_bracket_required")
            armed = db.execute(
                "SELECT payload FROM shiva_brackets WHERE account=? AND intent=?", (key, intent_id)
            ).fetchone()
            claim = db.execute(
                "SELECT state FROM shiva_simulated_claims WHERE account=? AND intent=?",
                (key, intent_id),
            ).fetchone()
            receipt = db.execute(
                "SELECT payload FROM broker_events WHERE account=? AND event=? AND intent=?",
                (key, "broker:" + row["event"], intent_id),
            ).fetchone()
            if (
                armed is None
                or armed[0] != canonical_bytes(matched[0])
                or claim is None
                or claim[0] != "confirmed"
                or receipt is None
                or receipt[0] != row["payload"]
            ):
                return LedgerResult("unknown", "fixture_prior_event_unreconciled")
            prior = decode_contract(ExecutionReport, row["payload"])
            at = utc_datetime(self._ledger._clock.now_utc())
            if status not in {"partial_fill", "filled", "canceled"}:
                return LedgerResult("denied", "unsupported_fixture_transition")
            if (
                status != "canceled"
                and fixture.exists(db, "a24_protective_exits")
                and db.execute(
                    "SELECT 1 FROM a24_protective_exits WHERE account=? AND intent=? LIMIT 1",
                    (key, intent_id),
                ).fetchone()
                is not None
            ):
                return LedgerResult("denied", "protective_exit_has_priority")
            if status != "canceled" and (
                fill_price is None
                or not min(matched[0].stop, matched[0].take)
                < fill_price
                < max(matched[0].stop, matched[0].take)
                or at >= intent.expires_at
            ):
                return LedgerResult("denied", "fixture_fill_outside_armed_bracket_or_expired")
            report = next_report(prior, status, at, cumulative=cumulative, fill_price=fill_price)
            fixture.append(db, report, boundary, row)
            db.execute(
                "UPDATE shiva_simulated_claims SET state='claimed' WHERE account=? AND intent=?",
                (key, intent_id),
            )
            db.execute(
                "INSERT INTO conflicts VALUES (?, 'exposure_conflict', ?, ?)",
                (key, "shiva-claim:" + intent_id, sha256(canonical_bytes(intent)).hexdigest()),
            )
            return LedgerResult("committed", "fixture_event_witnessed")

        if account.environment != "offline":
            return ExecutionOutcome("denied", "offline_only", 0, 0, 0)
        saved = self._ledger._write(advance)
        if saved.status != "committed":
            return ExecutionOutcome(saved.status, saved.reason, 0, 0, 0)
        return self.reconcile(account, intent_id)

    def _record(self, intent: OrderIntent, report: ExecutionReport) -> LedgerResult:
        try:
            report.validate_for(intent)
        except ValueError:
            return LedgerResult("denied", "execution_scope_mismatch")
        try:
            witnessed = self._witness(intent)
        except sqlite3.Error, ValueError:
            return LedgerResult("unknown", "fixture_evidence_unavailable")
        if witnessed is None or canonical_bytes(witnessed) != canonical_bytes(report):
            return LedgerResult("denied", "simulated_evidence_mismatch")
        result = self._ledger.apply_report(report)
        if (
            result.status not in {"committed", "replayed"}
            or report.status == "unknown"
            or result.reason != "same_report"
            and result.status == "replayed"
        ):
            return result

        def resolve(db: sqlite3.Connection) -> LedgerResult:
            self._ledger._guardian_schema(db)
            key = _account_key(intent.session.account)
            row = db.execute(
                "SELECT payload FROM shiva_simulated_claims WHERE account=? AND intent=?",
                (key, intent.intent_id),
            ).fetchone()
            if row is None or row[0] != canonical_bytes(intent):
                return LedgerResult("denied", "claim_payload_changed")
            if fixture.binding(db, intent) is not None:
                current = fixture.latest(db, intent)
                if current is None or current["payload"] != canonical_bytes(report):
                    return LedgerResult("unknown", "fixture_reconciliation_superseded")
                receipt = db.execute(
                    "SELECT payload FROM broker_events WHERE account=? AND event=? AND intent=?",
                    (key, "broker:" + str(report.broker_event_id), intent.intent_id),
                ).fetchone()
                if receipt is None or receipt[0] != canonical_bytes(report):
                    return LedgerResult("unknown", "exact_fixture_receipt_required")
            db.execute(
                "UPDATE shiva_simulated_claims SET state='confirmed' WHERE account=? AND intent=?",
                (key, intent.intent_id),
            )
            db.execute(
                "DELETE FROM conflicts WHERE account=? AND kind='exposure_conflict' AND key=? AND digest=?",
                (
                    key,
                    "shiva-claim:" + intent.intent_id,
                    sha256(canonical_bytes(intent)).hexdigest(),
                ),
            )
            return LedgerResult("committed", "simulated_report_recorded")

        return self._ledger._write(resolve)

    def recover_protected(self, account: AccountIdentity) -> None:
        """Reconcile witnessed effects after process loss without dispatching."""
        if account.environment != "offline":
            raise ValueError("offline account required")
        with self._ledger._connect() as db:
            if not fixture.exists(db, "shiva_bracket_events"):
                return
            rows = db.execute(
                """SELECT DISTINCT e.intent FROM shiva_bracket_events e
                   LEFT JOIN broker_events b ON b.account=e.account AND b.intent=e.intent
                    AND b.event='broker:' || e.event AND b.payload=e.payload
                   JOIN shiva_simulated_claims c ON c.account=e.account AND c.intent=e.intent
                   WHERE e.account=? AND (b.event IS NULL OR c.state='claimed') LIMIT 4097""",
                (_account_key(account),),
            ).fetchall()
        if len(rows) > 4096:
            raise ValueError("too many unresolved fixture claims")
        for (intent_id,) in rows:
            if self.reconcile(account, intent_id).status != "committed":
                raise ValueError("original protected fixture evidence unresolved")

    def reconcile(self, account: AccountIdentity, intent_id: str) -> ExecutionOutcome:
        started = perf_counter_ns()
        try:
            with self._ledger._connect() as db:
                self._ledger._guardian_schema(db)
                self._schema(db)
                row = db.execute(
                    "SELECT payload FROM shiva_simulated_claims WHERE account=? AND intent=?",
                    (_account_key(account), intent_id),
                ).fetchone()
                if row is None:
                    return ExecutionOutcome("absent", "no_claim", 0, 0, perf_counter_ns() - started)
                intent = decode_contract(OrderIntent, row[0])
            report = self._witness(intent)
            if report is None:
                return ExecutionOutcome(
                    "unknown", "fixture_evidence_unavailable", 0, 0, perf_counter_ns() - started
                )
            result = self._record(intent, report)
            return ExecutionOutcome(result.status, result.reason, 0, 0, perf_counter_ns() - started)
        except sqlite3.Error, ValueError:
            return ExecutionOutcome(
                "unknown", "reconcile_storage", 0, 0, perf_counter_ns() - started
            )

    def record(self, report: ExecutionReport) -> ExecutionOutcome:
        """Apply a simulated lifecycle report only for an existing durable claim."""
        started = perf_counter_ns()
        try:
            report = ExecutionReport.model_validate(report)
            with self._ledger._connect() as db:
                self._ledger._guardian_schema(db)
                row = db.execute(
                    "SELECT payload FROM shiva_simulated_claims WHERE account=? AND intent=?",
                    (_account_key(report.session.account), report.intent_id),
                ).fetchone()
                if row is None:
                    return ExecutionOutcome(
                        "denied", "durable_claim_required", 0, 0, perf_counter_ns() - started
                    )
                intent = decode_contract(OrderIntent, row[0])
            result = self._record(intent, report)
            return ExecutionOutcome(result.status, result.reason, 0, 0, perf_counter_ns() - started)
        except sqlite3.Error, ValueError:
            return ExecutionOutcome(
                "unknown", "reconcile_storage", 0, 0, perf_counter_ns() - started
            )

    def submit_many(
        self, requests: tuple[tuple[AccountIdentity, str], ...]
    ) -> tuple[ExecutionOutcome, ...]:
        if not 1 <= len(requests) <= 100:
            return (ExecutionOutcome("denied", "invalid_batch_size", 0, 0, 0),) * len(requests)
        return tuple(self.submit(account, intent_id) for account, intent_id in requests)
