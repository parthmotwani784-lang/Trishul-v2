"""Versioned event envelope and pure record-link validation."""

import hashlib
import json
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .decision import GuardianState, Prediction, RiskDecision, TradeSignal
from .execution import ExecutionReport, OrderIntent, RiskReservation
from .identity import AccountSnapshot
from .market import MarketEvent
from .types import Contract, Counter, Digest, Environment, Identifier, UtcTime, canonical_bytes

EventPayload = Annotated[
    MarketEvent
    | TradeSignal
    | Prediction
    | AccountSnapshot
    | RiskDecision
    | RiskReservation
    | OrderIntent
    | ExecutionReport
    | GuardianState,
    Field(discriminator="kind"),
]
EventKey = tuple[Environment, str, str]
EventComparison = Literal["new", "duplicate", "conflict"]


class EventEnvelope(Contract):
    environment: Environment
    producer_id: Identifier
    event_id: Identifier
    correlation_id: Identifier
    causation_id: Identifier | None
    event_at: UtcTime
    received_at: UtcTime
    processing_duration_ns: Counter | None
    payload: EventPayload

    @model_validator(mode="after")
    def coherent_envelope(self) -> Self:
        if self.received_at < self.event_at:
            raise ValueError("Envelope receipt must not precede the event")
        if self.event_id == self.causation_id:
            raise ValueError("An event cannot cause itself")
        payload = self.payload
        if isinstance(payload, (AccountSnapshot, RiskDecision, GuardianState)):
            environment = payload.account.environment
        elif isinstance(payload, (OrderIntent, RiskReservation, ExecutionReport)):
            environment = payload.session.account.environment
        else:
            environment = payload.environment
        if environment != self.environment:
            raise ValueError("Envelope environment does not match payload scope")
        return self

    @property
    def identity(self) -> EventKey:
        return self.environment, self.producer_id, self.event_id

    def content_digest(self) -> Digest:
        # Consumer receipt metadata can differ on redelivery, independently of payload.
        checked = type(self).model_validate(self)
        document = checked.model_dump(
            mode="json", exclude={"received_at", "processing_duration_ns"}
        )
        canonical = json.dumps(
            document, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("ascii")
        return hashlib.sha256(canonical).hexdigest()


def compare_event(existing: EventEnvelope | None, incoming: EventEnvelope) -> EventComparison:
    """Describe same-key content without performing or promising an append."""
    if existing is None:
        return "new"
    if existing.identity != incoming.identity:
        raise ValueError("Existing event must have the incoming event identity")
    return "duplicate" if existing.content_digest() == incoming.content_digest() else "conflict"


class ReservationCommit(Contract):
    """Validated inputs for a future all-or-none ledger write."""

    decision: RiskDecision
    reservation: RiskReservation
    intent: OrderIntent
    outbox: EventEnvelope

    @model_validator(mode="after")
    def coherent_commit(self) -> Self:
        decision, reservation, intent = self.decision, self.reservation, self.intent
        if decision.outcome != "approved" or intent.purpose != "new_risk":
            raise ValueError("Reservation commit requires an approved new-risk intent")
        if not reservation.session == intent.session == decision.session:
            raise ValueError("Reservation, decision and intent must share a fenced account")
        if not reservation.decision_id == intent.risk_decision_id == decision.decision_id:
            raise ValueError("Reservation and intent must reference the same decision")
        if reservation.reservation_id != intent.reservation_id:
            raise ValueError("Intent must reference the committed reservation")
        signal = decision.signal
        if (
            intent.strategy,
            intent.rule_digest,
            intent.signal_id,
            intent.instrument_id,
            intent.side,
        ) != (
            signal.strategy,
            decision.rule_digest,
            signal.signal_id,
            signal.instrument_id,
            signal.side,
        ):
            raise ValueError("Intent provenance or direction differs from the decision")
        if decision.approved_quantity is None or intent.quantity > decision.approved_quantity:
            raise ValueError("Intent quantity exceeds the approved quantity")
        if decision.snapshot is None or reservation.currency != decision.snapshot.currency:
            raise ValueError("Reservation currency must match the approved account snapshot")
        if not (
            decision.decided_at
            <= reservation.created_at
            <= intent.created_at
            <= self.outbox.event_at
            < intent.expires_at
            <= reservation.expires_at
            <= decision.expires_at
        ):
            raise ValueError("Commit must fit inside the decision and reservation lifetime")
        if not isinstance(self.outbox.payload, OrderIntent) or canonical_bytes(
            self.outbox.payload
        ) != canonical_bytes(intent):
            raise ValueError("Outbox payload must match the exact intent")
        return self
