"""Atomic offline protection binding using the existing Guardian risk transaction."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from hashlib import sha256
from typing import Protocol

from ..contracts.policy_integration import PolicyAdmission
from ..contracts.strategy_protection import StrategyProtection
from ..contracts.types import canonical_bytes, utc_datetime
from ..risk_authority.eligibility import allocation_intent_id
from ..risk_authority.guardian import GuardianLedger
from ..risk_authority.ledger import GuardianCommitExpired, LedgerResult, _account_key


@dataclass(frozen=True, slots=True)
class SignalAcceptance:
    alias: str
    boundary: int
    at: datetime


class _ReservationGuard(Protocol):
    """Private extension point for isolated reservation experiments."""

    def check(self, db: sqlite3.Connection, admission: PolicyAdmission) -> LedgerResult | None: ...

    def record(
        self, db: sqlite3.Connection, admission: PolicyAdmission, result: LedgerResult
    ) -> None: ...


def reserve_protected(
    ledger: GuardianLedger,
    admission: PolicyAdmission,
    protection: StrategyProtection,
    *,
    acceptance: SignalAcceptance | None = None,
) -> LedgerResult:
    """Reserve and bind complete evidence atomically, without dispatching an order."""
    return _reserve_protected(ledger, admission, protection, acceptance=acceptance, guard=None)


def _reserve_protected(
    ledger: GuardianLedger,
    admission: PolicyAdmission,
    protection: StrategyProtection,
    *,
    acceptance: SignalAcceptance | None,
    guard: _ReservationGuard | None,
) -> LedgerResult:
    try:
        admission = PolicyAdmission.model_validate(admission)
        protection = StrategyProtection.model_validate(protection)
    except ValueError:
        return LedgerResult("denied", "invalid_protection")
    request = admission.request
    if (
        type(ledger) is not GuardianLedger
        or protection.account != request.session.account
        or canonical_bytes(protection.signal) != canonical_bytes(request.signal)
        or protection.reference_price != request.sizing.entry
        or protection.stop != request.sizing.stop
        or Fraction(admission.desired_quantity)
        > Fraction(protection.quantity_numerator, protection.quantity_denominator)
    ):
        return LedgerResult("denied", "protection_scope_or_sizing_mismatch")
    intent_id = allocation_intent_id(request.signal, request.session.account)
    request = request.model_copy(update={"intent_id": intent_id})
    admission = admission.model_copy(update={"request": request})
    prepared = ledger._prepare_admission(admission)
    payload = canonical_bytes(protection)
    digest = sha256(payload).hexdigest()
    key = _account_key(request.session.account)

    def write(db: sqlite3.Connection) -> LedgerResult:
        ledger._guardian_schema(db)
        if guard is not None:
            refusal = guard.check(db, admission)
            if refusal is not None:
                return refusal
        db.execute("""CREATE TABLE IF NOT EXISTS a24_protection_bindings (
            account TEXT NOT NULL, intent TEXT NOT NULL, digest TEXT NOT NULL,
            payload BLOB NOT NULL, PRIMARY KEY(account,intent),
            FOREIGN KEY(account,intent) REFERENCES intents(account,id)
        ) STRICT""")
        db.execute("""CREATE TABLE IF NOT EXISTS a24_authorization_evidence (
            account TEXT NOT NULL, intent TEXT NOT NULL, authorized_at TEXT NOT NULL,
            intent_payload BLOB NOT NULL, protection_payload BLOB NOT NULL,
            PRIMARY KEY(account,intent),
            FOREIGN KEY(account,intent) REFERENCES intents(account,id)
        ) STRICT""")
        prior = db.execute(
            "SELECT digest,payload FROM a24_protection_bindings WHERE account=? AND intent=?",
            (key, intent_id),
        ).fetchone()
        if prior is not None and (prior[0] != digest or prior[1] != payload):
            return LedgerResult("conflict", "protection_payload_changed")
        result = ledger._reserve(
            request, require_managed=True, admission=admission, prepared=prepared, transaction=db
        )
        if result.status == "replayed":
            evidence = db.execute(
                "SELECT intent_payload,protection_payload FROM a24_authorization_evidence "
                "WHERE account=? AND intent=?",
                (key, intent_id),
            ).fetchone()
            intent = db.execute(
                "SELECT payload FROM intents WHERE account=? AND id=?", (key, intent_id)
            ).fetchone()
            return (
                result
                if prior is not None
                and evidence is not None
                and intent is not None
                and evidence[0] == intent[0]
                and evidence[1] == payload
                else LedgerResult("denied", "existing_intent_has_no_authorization_evidence")
            )
        if result.status != "committed":
            return result
        if prior is not None or result.intent is None:
            raise ValueError("inconsistent protection binding")
        if Fraction(result.intent.quantity) > Fraction(
            protection.quantity_numerator, protection.quantity_denominator
        ):
            raise ValueError("authorization exceeds protected quantity")
        db.execute(
            "INSERT INTO a24_protection_bindings VALUES (?,?,?,?)",
            (key, intent_id, digest, payload),
        )
        proof = db.execute(
            "SELECT expires FROM guardian_admission_proofs WHERE account=? AND intent=?",
            (key, intent_id),
        ).fetchone()
        now = utc_datetime(ledger._clock.now_utc())
        if proof is None or not result.intent.created_at <= now < min(
            result.intent.expires_at, utc_datetime(proof[0])
        ):
            raise GuardianCommitExpired
        db.execute(
            "INSERT INTO a24_authorization_evidence VALUES (?,?,?,?,?)",
            (key, intent_id, now.isoformat(), canonical_bytes(result.intent), payload),
        )
        if guard is not None:
            guard.record(db, admission, result)
        if acceptance is not None:
            if (
                not acceptance.alias
                or acceptance.boundary < 1
                or protection.signal.freshness_at(acceptance.at) != "fresh"
                or acceptance.at > now
            ):
                raise ValueError("invalid runtime signal acceptance")
            db.execute("""CREATE TABLE IF NOT EXISTS a24_signal_acceptance (
                account TEXT NOT NULL, intent TEXT NOT NULL, signal TEXT NOT NULL,
                alias TEXT NOT NULL, boundary INTEGER NOT NULL, accepted_at TEXT NOT NULL,
                PRIMARY KEY(account,intent),
                FOREIGN KEY(account,intent) REFERENCES a24_authorization_evidence(account,intent)
            ) STRICT""")
            db.execute(
                "INSERT INTO a24_signal_acceptance VALUES (?,?,?,?,?,?)",
                (
                    key,
                    intent_id,
                    protection.signal.signal_id,
                    acceptance.alias,
                    acceptance.boundary,
                    utc_datetime(acceptance.at).isoformat(),
                ),
            )
        return result

    return ledger._write(write)
