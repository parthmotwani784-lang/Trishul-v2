"""Offline execution of durable, Guardian-checked intents against a fixture broker."""

import sqlite3
from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter_ns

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
from .simulator import SimulatedBroker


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
            table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='a24_protection_bindings'"
            ).fetchone()
            if (
                table
                and db.execute(
                    "SELECT 1 FROM a24_protection_bindings WHERE account=? AND intent=?",
                    (key, intent_id),
                ).fetchone()
            ):
                return LedgerResult("denied", "protected_simulation_not_ready")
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
            return LedgerResult("committed", "simulated_claimed", intent)

        claimed = self._ledger._write(claim)
        claim_ns = perf_counter_ns() - started
        if claimed.status != "committed" or claimed.intent is None:
            return ExecutionOutcome(claimed.status, claimed.reason, claim_ns, 0, 0)
        try:
            with self._ledger._connect() as db:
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
                    or current_lease[0].session != claimed.intent.session
                    or hold is not None
                    and hold[1] != "cleared"
                    or not at
                    < min(
                        claimed.intent.expires_at,
                        guardian.valid_until,
                        current_lease[0].claim.expires_at,
                        utc_datetime(pinned[1]),
                    )
                ):
                    return ExecutionOutcome("unknown", "claim_guardian_changed", claim_ns, 0, 0)
        except sqlite3.Error, ValueError:
            return ExecutionOutcome("unknown", "claim_guardian_unavailable", claim_ns, 0, 0)
        began = perf_counter_ns()
        try:
            report = self._adapter.submit(
                claimed.intent, utc_datetime(self._ledger._clock.now_utc())
            )
        except ValueError, OSError:
            report = None
        adapter_ns = perf_counter_ns() - began
        if report is None:
            return ExecutionOutcome("unknown", "reconcile_original_claim", claim_ns, adapter_ns, 0)
        began = perf_counter_ns()
        outcome = self._record(claimed.intent, report)
        return ExecutionOutcome(
            outcome.status, outcome.reason, claim_ns, adapter_ns, perf_counter_ns() - began
        )

    def _record(self, intent: OrderIntent, report: ExecutionReport) -> LedgerResult:
        try:
            report.validate_for(intent)
        except ValueError:
            return LedgerResult("denied", "execution_scope_mismatch")
        witnessed = self._adapter.lookup(intent)
        if witnessed is None or canonical_bytes(witnessed) != canonical_bytes(report):
            return LedgerResult("denied", "simulated_evidence_mismatch")
        result = self._ledger.apply_report(report)
        if result.status not in {"committed", "replayed"} or report.status == "unknown":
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
            report = self._adapter.lookup(intent)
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
