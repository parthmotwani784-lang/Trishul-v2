"""Deterministic simulated broker with lookup-only recovery of acknowledgements."""

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from threading import Lock
from typing import Literal

from ..contracts.execution import ExecutionReport, OrderIntent
from ..contracts.types import canonical_bytes


class SimulatedBroker:
    """Process-local fixture; loss of its evidence is uncertainty, not permission to resend."""

    def __init__(self, *, lose_ack: bool = False) -> None:
        self.lose_ack = lose_ack
        self._events: dict[tuple[str, str], ExecutionReport] = {}
        self._digests: dict[tuple[str, str], str] = {}
        self._calls = 0
        self._lock = Lock()

    @property
    def calls(self) -> int:
        with self._lock:
            return self._calls

    def submit(self, intent: OrderIntent, at: datetime) -> ExecutionReport | None:
        if (
            intent.session.account.environment != "offline"
            or intent.purpose != "new_risk"
            or not intent.created_at <= at < intent.expires_at
        ):
            raise ValueError("Only offline authorized fixture orders are supported")
        key = (sha256(canonical_bytes(intent.session.account)).hexdigest(), intent.intent_id)
        digest = sha256(canonical_bytes(intent)).hexdigest()
        with self._lock:
            if key in self._events:
                if self._digests[key] != digest:
                    raise ValueError("Conflicting fixture intent")
                return None if self.lose_ack else self._events[key]
            self._calls += 1
            report = accepted_report(intent, at)
            self._events[key] = report
            self._digests[key] = digest
            return None if self.lose_ack else report

    def lookup(self, intent: OrderIntent) -> ExecutionReport | None:
        key = (sha256(canonical_bytes(intent.session.account)).hexdigest(), intent.intent_id)
        with self._lock:
            if self._digests.get(key) != sha256(canonical_bytes(intent)).hexdigest():
                return None
            return self._events.get(key)

    def lookup_by_id(self, account_key: str, intent_id: str) -> ExecutionReport | None:
        """Look up execution report by account key and intent ID.

        Useful when the full OrderIntent is not available but the account
        identity and intent ID are known (e.g., from SHIVA execution outcomes).
        """
        key = (account_key, intent_id)
        with self._lock:
            return self._events.get(key)

    def transition(
        self,
        intent: OrderIntent,
        status: Literal["partial_fill", "filled", "canceled", "rejected"],
        at: datetime,
        *,
        cumulative: Decimal,
        fill_price: Decimal | None = None,
    ) -> ExecutionReport:
        key = (sha256(canonical_bytes(intent.session.account)).hexdigest(), intent.intent_id)
        with self._lock:
            prior = self._events[key]
            if self._digests[key] != sha256(canonical_bytes(intent)).hexdigest():
                raise ValueError("Conflicting fixture intent")
            report = next_report(prior, status, at, cumulative=cumulative, fill_price=fill_price)
            self._events[key] = report
            return report


def accepted_report(intent: OrderIntent, at: datetime) -> ExecutionReport:
    key = (sha256(canonical_bytes(intent.session.account)).hexdigest(), intent.intent_id)
    event_id = sha256((key[0] + ":" + key[1]).encode()).hexdigest()
    return ExecutionReport(
        schema_version=1,
        kind="execution_report",
        report_id="sim-report-" + event_id,
        intent_id=intent.intent_id,
        session=intent.session,
        instrument_id=intent.instrument_id,
        side=intent.side,
        broker_order_id="sim-order-" + event_id,
        broker_event_id="sim-event-" + event_id,
        status="accepted",
        requested_quantity=intent.quantity,
        fill_quantity=None,
        fill_price=None,
        cumulative_quantity=Decimal(0),
        event_at=at,
        received_at=at,
    )


def next_report(
    prior: ExecutionReport,
    status: Literal["partial_fill", "filled", "canceled", "rejected"],
    at: datetime,
    *,
    cumulative: Decimal,
    fill_price: Decimal | None,
) -> ExecutionReport:
    previous = prior.cumulative_quantity or Decimal(0)
    if (
        prior.event_at is None
        or at < prior.event_at
        or prior.status not in {"accepted", "partial_fill"}
        or cumulative < previous
        or status in {"canceled", "rejected"}
        and cumulative != previous
    ):
        raise ValueError("Invalid simulated order transition")
    fill = cumulative - previous if status in {"partial_fill", "filled"} else None
    event = sha256(canonical_bytes(prior) + status.encode() + str(cumulative).encode()).hexdigest()
    return ExecutionReport.model_validate(
        prior.model_dump()
        | {
            "report_id": "sim-report-" + event,
            "broker_event_id": "sim-event-" + event,
            "status": status,
            "fill_quantity": fill,
            "fill_price": fill_price,
            "cumulative_quantity": cumulative,
            "event_at": at,
            "received_at": at,
        }
    )
