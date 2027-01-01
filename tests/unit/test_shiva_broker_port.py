"""Behavioral tests for the Phase 1 BrokerPort contract (offline substitutes)."""

from __future__ import annotations

import pytest

from trishul.contracts.execution import ExecutionReport
from trishul.contracts.types import ExactDecimal
from trishul.shiva.ports.broker import (
    BrokerPort,
    BrokerResult,
    CancelParams,
    CloseParams,
    ModifyParams,
    SubmitParams,
    require_offline,
)

from _phase1_common import FIXED_AT, accepted, make_account, make_intent, unknown_report


def test_submit_params_accepts_valid_market_and_limit():
    market = SubmitParams(
        intent=make_intent(order_type="market"), at=FIXED_AT, price=None
    )
    assert market.price is None
    limit = SubmitParams(
        intent=make_intent(order_type="limit", limit_price="1.10000"),
        at=FIXED_AT,
        price=ExactDecimal("1.10000"),
    )
    assert limit.price == ExactDecimal("1.10000")


def test_submit_params_rejects_market_with_price():
    with pytest.raises(ValueError, match="Market orders must not carry a price"):
        SubmitParams(
            intent=make_intent(order_type="market"),
            at=FIXED_AT,
            price=ExactDecimal("1.1"),
        )


def test_modify_params_rejects_empty_ticket():
    with pytest.raises(ValueError, match="ticket is required"):
        ModifyParams(ticket="", at=FIXED_AT, price=None, quantity=None)


def test_cancel_params_rejects_empty_ticket():
    with pytest.raises(ValueError, match="ticket is required"):
        CancelParams(ticket="", at=FIXED_AT)


def test_close_params_rejects_empty_position_id():
    with pytest.raises(ValueError, match="position_id is required"):
        CloseParams(position_id="", at=FIXED_AT, quantity=None)


def test_close_params_full_vs_partial():
    full = CloseParams(position_id="pos-1", at=FIXED_AT, quantity=None)
    assert full.quantity is None
    partial = CloseParams(position_id="pos-1", at=FIXED_AT, quantity=ExactDecimal("0.5"))
    assert partial.quantity == ExactDecimal("0.5")


def test_unknown_report_must_not_carry_cumulative_quantity():
    intent = make_intent()
    with pytest.raises(ValueError, match="Unknown acknowledgement cannot confirm"):
        ExecutionReport.model_validate(
            {
                "schema_version": 1,
                "kind": "execution_report",
                "report_id": "rep-u",
                "intent_id": intent.intent_id,
                "session": intent.session,
                "instrument_id": intent.instrument_id,
                "side": intent.side,
                "broker_order_id": None,
                "broker_event_id": None,
                "status": "unknown",
                "requested_quantity": intent.quantity,
                "fill_quantity": None,
                "fill_price": None,
                "cumulative_quantity": "0.5",
                "event_at": None,
                "received_at": FIXED_AT,
            }
        )
    # A well-formed unknown report carries no fill quantity.
    report = unknown_report(intent, at=FIXED_AT)
    assert report.status == "unknown"
    assert report.cumulative_quantity is None


def test_require_offline_rejects_demo_and_live():
    for env in ("demo", "live"):
        with pytest.raises(ValueError, match="offline-only"):
            require_offline(make_account(environment=env))
    require_offline(make_account(environment="offline"))  # offline is allowed
