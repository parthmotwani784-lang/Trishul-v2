"""Isolated, additive policy fence around the canonical protected reservation.

This experiment still requires the existing separately reviewed exact profiles.
It is not a replacement for them or an entry point for a live account.
"""

import sqlite3

from trishul.a24.protected_reservation import SignalAcceptance, _reserve_protected
from trishul.contracts.policy_integration import PolicyAdmission
from trishul.contracts.rule_evidence import ReviewApproval, record_digest
from trishul.contracts.rule_policy import PolicyScope
from trishul.contracts.strategy_protection import StrategyProtection
from trishul.contracts.types import (
    Contract,
    Digest,
    Identifier,
    UtcTime,
    canonical_bytes,
    utc_datetime,
)
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.integration_store import get, put
from trishul.risk_authority.ledger import LedgerResult, _account_key
from trishul.simulator.sizing_experiment import ExperimentalSizingPolicy, compare_quote_sizing


class ExperimentalRevocation(Contract):
    policy_digest: Digest
    effective_at: UtcTime
    reason: Identifier


def _schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS fixture_sizing_policies (
        account TEXT NOT NULL, policy_id TEXT NOT NULL, revision TEXT NOT NULL,
        digest TEXT NOT NULL UNIQUE REFERENCES integration_records(digest),
        PRIMARY KEY(account,policy_id,revision)
    ) STRICT""")
    db.execute("""CREATE TABLE IF NOT EXISTS fixture_sizing_revocations (
        policy TEXT PRIMARY KEY REFERENCES fixture_sizing_policies(digest),
        digest TEXT NOT NULL REFERENCES integration_records(digest), effective_at TEXT NOT NULL
    ) STRICT""")
    db.execute("""CREATE TABLE IF NOT EXISTS fixture_sizing_authorizations (
        account TEXT NOT NULL, intent TEXT NOT NULL, policy TEXT NOT NULL,
        admission BLOB NOT NULL, PRIMARY KEY(account,intent),
        FOREIGN KEY(account,intent) REFERENCES a24_authorization_evidence(account,intent),
        FOREIGN KEY(policy) REFERENCES fixture_sizing_policies(digest)
    ) STRICT""")


def register_policy(
    ledger: GuardianLedger,
    scope: PolicyScope,
    policy: ExperimentalSizingPolicy,
    approval: ReviewApproval,
    proposer: str,
) -> LedgerResult:
    """Register a single immutable, independently reviewed offline policy revision."""
    policy = ExperimentalSizingPolicy.model_validate(policy)
    scope = PolicyScope.model_validate(scope)
    if (
        policy.account.environment != "offline"
        or policy.account != scope.binding.account
        or policy.firm_scope_digest != record_digest(scope)
        or policy.currency != scope.binding.scope.currency
    ):
        return LedgerResult("denied", "experimental_policy_scope_mismatch")

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guard(db)
        _schema(db)
        now = utc_datetime(ledger._clock.now_utc())
        key = _account_key(policy.account)
        enrolled = ledger._enrollment(db, key, now)
        prior = db.execute(
            "SELECT digest FROM fixture_sizing_policies WHERE account=? AND policy_id=?",
            (key, policy.policy_id),
        ).fetchone()
        if prior is not None:
            return LedgerResult("conflict", "experimental_revision_exists")
        if (
            enrolled is None
            or enrolled.scope != scope
            or not ledger._review(db, policy, record_digest(scope), approval, proposer, now)
        ):
            return LedgerResult("denied", "unreviewed_or_unbound_evidence")
        db.execute(
            "INSERT INTO fixture_sizing_policies VALUES(?,?,?,?)",
            (
                key,
                policy.policy_id,
                policy.revision,
                put(db, policy),
            ),
        )
        return LedgerResult("committed", "experimental_policy_registered")

    return ledger._write(write)


def revoke_policy(
    ledger: GuardianLedger,
    scope: PolicyScope,
    revocation: ExperimentalRevocation,
    approval: ReviewApproval,
    proposer: str,
) -> LedgerResult:
    """Permanently fence a reviewed revision, with independently reviewed evidence."""
    revocation = ExperimentalRevocation.model_validate(revocation)

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guard(db)
        _schema(db)
        now = utc_datetime(ledger._clock.now_utc())
        key = _account_key(scope.binding.account)
        policy = get(db, revocation.policy_digest, ExperimentalSizingPolicy)
        if (
            policy is None
            or policy.account != scope.binding.account
            or policy.firm_scope_digest != record_digest(scope)
            or ledger._enrollment(db, key, now) is None
            or revocation.effective_at > now
            or db.execute(
                "SELECT 1 FROM fixture_sizing_policies WHERE digest=? AND account=?",
                (revocation.policy_digest, key),
            ).fetchone()
            is None
            or db.execute(
                "SELECT 1 FROM fixture_sizing_revocations WHERE policy=?",
                (revocation.policy_digest,),
            ).fetchone()
            is not None
            or not ledger._review(db, revocation, record_digest(scope), approval, proposer, now)
        ):
            return LedgerResult("denied", "experimental_revocation_invalid")
        db.execute(
            "INSERT INTO fixture_sizing_revocations VALUES(?,?,?)",
            (
                revocation.policy_digest,
                put(db, revocation),
                revocation.effective_at.isoformat(),
            ),
        )
        return LedgerResult("committed", "experimental_policy_revoked")

    return ledger._write(write)


class _PolicyGuard:
    def __init__(self, ledger: GuardianLedger, policy_digest: str):
        self.ledger = ledger
        self.policy_digest = policy_digest

    def check(self, db: sqlite3.Connection, admission: PolicyAdmission) -> LedgerResult | None:
        _schema(db)
        request = admission.request
        key = _account_key(request.session.account)
        row = db.execute(
            "SELECT 1 FROM fixture_sizing_policies WHERE digest=? AND account=?",
            (self.policy_digest, key),
        ).fetchone()
        policy = get(db, self.policy_digest, ExperimentalSizingPolicy)
        enrolled = self.ledger._enrollment(db, key, utc_datetime(self.ledger._clock.now_utc()))
        prior = db.execute(
            "SELECT policy,admission FROM fixture_sizing_authorizations WHERE account=? AND intent=?",
            (key, request.intent_id),
        ).fetchone()
        if prior is not None:
            if prior[0] != self.policy_digest or prior[1] != canonical_bytes(admission):
                return LedgerResult("conflict", "experimental_authorization_changed")
            return None
        if db.execute(
            "SELECT 1 FROM intents WHERE account=? AND id=?", (key, request.intent_id)
        ).fetchone():
            return LedgerResult("denied", "experimental_binding_missing")
        if (
            row is None
            or policy is None
            or enrolled is None
            or db.execute(
                "SELECT 1 FROM fixture_sizing_revocations WHERE policy=?", (self.policy_digest,)
            ).fetchone()
            is not None
            or policy.firm_scope_digest != record_digest(enrolled.scope)
            or request.snapshot.currency != policy.currency
            or request.snapshot.available_margin is None
        ):
            return LedgerResult("denied", "experimental_policy_unavailable")
        result = compare_quote_sizing(
            policy,
            request.session.account,
            record_digest(enrolled.scope),
            request.signal.strategy,
            request.sizing,
            request.signal.side,
            admission.desired_quantity,
            request.snapshot.available_margin,
            utc_datetime(self.ledger._clock.now_utc()),
        )
        if result.size is None or result.size.quantity != admission.desired_quantity:
            return LedgerResult("denied", "experimental_sizing_refused")
        return None

    def record(
        self, db: sqlite3.Connection, admission: PolicyAdmission, result: LedgerResult
    ) -> None:
        if result.intent is None or result.intent.quantity != admission.desired_quantity:
            raise ValueError("experimental authorization lacks the exact requested quantity")
        db.execute(
            "INSERT INTO fixture_sizing_authorizations VALUES(?,?,?,?)",
            (
                _account_key(admission.request.session.account),
                result.intent.intent_id,
                self.policy_digest,
                canonical_bytes(admission),
            ),
        )


def reserve_experimental(
    ledger: GuardianLedger,
    admission: PolicyAdmission,
    protection: StrategyProtection,
    policy_digest: str,
    *,
    acceptance: SignalAcceptance | None = None,
) -> LedgerResult:
    """Add an offline-only reviewed policy fence to the unchanged exact-profile route."""
    if admission.request.session.account.environment != "offline":
        return LedgerResult("denied", "experimental_offline_only")
    return _reserve_protected(
        ledger,
        admission,
        protection,
        acceptance=acceptance,
        guard=_PolicyGuard(ledger, policy_digest),
    )
