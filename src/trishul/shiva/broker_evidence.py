"""Broker evidence correlation and durable operation identity for Phase 1.

Read-only helpers that correlate broker-reported evidence to a durable SHIVA
intent using the existing single authority ledger
(``broker_order_ownership`` + ``broker_events``). No second ownership ledger is
introduced and no new persisted columns are added.

These helpers are pure where possible and read-only against the ledger. They do
not dispatch, retry, or release any reservation, liability or exposure.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from ..contracts.execution import ExecutionReport, OrderIntent
from ..contracts.identity import AccountIdentity
from ..contracts.types import canonical_bytes, Digest

EvidenceClass = Literal[
    "authoritative",
    "conflicting",
    "unavailable",
    "incomplete",
    "delayed",
]


@dataclass(frozen=True, slots=True)
class OperationIdentity:
    """Durable, scoped identity for one broker operation.

    Bound to account, environment, session/approved recovery identity, target
    broker order or position, immutable operation parameters and authorization
    evidence. Repeated identical operations and conflicting payloads produce
    different digests and are distinguishable.
    """

    kind: str
    account: AccountIdentity
    session_id: str
    intent_id: str
    target: str  # broker_order_id or position_id
    parameters_digest: Digest
    authorization_digest: Digest

    @property
    def account_key(self) -> str:
        return sha256(canonical_bytes(self.account)).hexdigest()

    @property
    def dedup_key(self) -> tuple[str, str, str, str]:
        return (self.account_key, self.intent_id, self.kind, self.target)


def operation_identity_digest(identity: OperationIdentity) -> Digest:
    """Stable digest of a durable operation identity for dedup storage."""
    document = {
        "kind": identity.kind,
        "account": identity.account_key,
        "session": identity.session_id,
        "intent": identity.intent_id,
        "target": identity.target,
        "parameters": identity.parameters_digest,
        "authorization": identity.authorization_digest,
    }
    return sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def same_intent_scope(report: ExecutionReport, intent: OrderIntent) -> bool:
    """True when report matches the intent and fenced account (report.validate_for scope)."""
    return (
        report.intent_id == intent.intent_id
        and report.session == intent.session
        and report.instrument_id == intent.instrument_id
        and report.side == intent.side
        and report.requested_quantity == intent.quantity
    )


def broker_event_key(report: ExecutionReport) -> tuple[AccountIdentity, str] | None:
    """Account-scoped correlation key from a broker report."""
    return report.broker_event_key


def classify_evidence(
    existing: ExecutionReport | None,
    incoming: ExecutionReport,
    *,
    time_received: bool = True,
) -> EvidenceClass:
    """Classify one piece of broker evidence against an existing observation.

    Multiple plausible matches remain unresolved -- this helper never
    auto-resolves ambiguity.
    """
    if existing is None:
        return "unavailable"
    if existing == incoming:
        return "authoritative"
    # Same event key, different payload => conflicting evidence.
    if existing.broker_event_id == incoming.broker_event_id:
        return "conflicting"
    if time_received and incoming.event_at is not None and existing.event_at is not None:
        if incoming.event_at < existing.event_at:
            return "delayed"
    return "incomplete"


def is_ambiguous_correlation(matches: list[ExecutionReport]) -> bool:
    """True when more than one plausible match exists -- must stay unresolved."""
    return len(matches) > 1


def proven_no_dispatch(
    broker_events_for_intent: list[ExecutionReport],
    ownership_rows_for_intent: list[str],
) -> bool:
    """Proven no-dispatch: no broker evidence and no ownership row for the intent.

    An absent record alone is not proof; this requires both absence of broker
    events and absence of any broker_order_ownership binding for the intent.
    """
    return not broker_events_for_intent and not ownership_rows_for_intent


def uncertain_dispatch(
    broker_events_for_intent: list[ExecutionReport],
    ownership_rows_for_intent: list[str],
) -> bool:
    """Uncertain dispatch: some evidence exists but the outcome is not authoritative."""
    return bool(broker_events_for_intent or ownership_rows_for_intent)
