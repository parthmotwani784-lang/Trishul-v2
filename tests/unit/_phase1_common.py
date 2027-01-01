"""Shared helpers for SHIVA Phase 1 behavioral tests (not a test module)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from trishul.contracts.execution import ExecutionReport, OrderIntent
from trishul.contracts.identity import AccountIdentity, SessionIdentity, StrategyIdentity
from trishul.contracts.types import ExactDecimal, UtcTime, utc_datetime

UTC = timezone.utc

FIXED_AT = utc_datetime(datetime(2026, 12, 25, 10, 0, 0, tzinfo=UTC))


def make_account(environment: str = "offline", account_id: str = "acct-alpha") -> AccountIdentity:
    return AccountIdentity(
        schema_version=1,
        environment=environment,
        broker_id="broker-sim",
        server_id="server-sim",
        account_id=account_id,
    )


def make_session(account: AccountIdentity | None = None) -> SessionIdentity:
    return SessionIdentity(
        schema_version=1,
        account=account or make_account(),
        session_id="sess-1",
        fencing_token=1,
    )


def make_intent(
    session: SessionIdentity | None = None,
    *,
    order_type: str = "market",
    limit_price: object = None,
    purpose: str = "new_risk",
    intent_id: str = "intent-1",
    quantity: str = "1.0",
    created_at: object = None,
    expires_at: object = None,
) -> OrderIntent:
    session = session or make_session()
    now = FIXED_AT
    return OrderIntent(
        schema_version=1,
        kind="order_intent",
        intent_id=intent_id,
        session=session,
        strategy=StrategyIdentity(
            schema_version=1, strategy_id="strat-1", revision="r1", artifact_digest="a" * 64
        ),
        rule_digest="a" * 64,
        signal_id="sig-1",
        instrument_id="EURUSD",
        side="buy",
        quantity=ExactDecimal(quantity),
        order_type=order_type,
        limit_price=ExactDecimal(limit_price) if limit_price is not None else None,
        purpose=purpose,
        risk_decision_id="dec-1" if purpose == "new_risk" else None,
        reservation_id="res-1" if purpose == "new_risk" else None,
        protective_authorization_id=None if purpose == "new_risk" else "auth-1",
        created_at=utc_datetime(created_at) if created_at is not None else now,
        expires_at=utc_datetime(expires_at) if expires_at is not None else now + timedelta(hours=1),
    )


def accepted(intent: OrderIntent, at: object = None) -> ExecutionReport:
    at = utc_datetime(at) if at is not None else FIXED_AT
    return ExecutionReport(
        schema_version=1,
        kind="execution_report",
        report_id="rep-1",
        intent_id=intent.intent_id,
        session=intent.session,
        instrument_id=intent.instrument_id,
        side=intent.side,
        broker_order_id="ticket-1",
        broker_event_id="evt-1",
        status="accepted",
        requested_quantity=intent.quantity,
        fill_quantity=None,
        fill_price=None,
        cumulative_quantity=None,
        event_at=at,
        received_at=at,
    )


def unknown_report(intent: OrderIntent, at: object = None) -> ExecutionReport:
    at = utc_datetime(at) if at is not None else FIXED_AT
    return ExecutionReport(
        schema_version=1,
        kind="execution_report",
        report_id="rep-unknown",
        intent_id=intent.intent_id,
        session=intent.session,
        instrument_id=intent.instrument_id,
        side=intent.side,
        broker_order_id=None,
        broker_event_id=None,
        status="unknown",
        requested_quantity=intent.quantity,
        fill_quantity=None,
        fill_price=None,
        cumulative_quantity=None,
        event_at=None,
        received_at=at,
    )
