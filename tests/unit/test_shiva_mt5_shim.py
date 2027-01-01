"""Behavioral tests for the MT5BrokerShim against offline substitutes.

No production MT5 transport is imported. The substitute adapter implements
``MT5AdapterLike`` and returns deterministic reports or ``None`` (lost ack).
"""

from __future__ import annotations

import pytest

from trishul.contracts.types import ExactDecimal
from trishul.shiva.adapters.mt5_shim import MT5AdapterLike, MT5BrokerShim
from trishul.shiva.ports.broker import (
    BrokerResult,
    CancelParams,
    CloseParams,
    ModifyParams,
    SubmitParams,
)

from _phase1_common import FIXED_AT, accepted, make_account, make_intent, make_session, unknown_report


class _SubstituteAdapter:
    """Offline substitute implementing MT5AdapterLike. No broker transport."""

    def __init__(self, mode: str = "accept", *, lose_ack: bool = False) -> None:
        self.mode = mode
        self.lose_ack = lose_ack
        self.calls: list[tuple[str, object]] = []

    def submit(self, intent, at):
        self.calls.append(("submit", intent.intent_id))
        if self.lose_ack:
            return None
        return accepted(intent, at) if self.mode == "accept" else None

    def modify(self, intent, ticket, at, *, price, quantity):
        self.calls.append(("modify", ticket))
        if self.lose_ack:
            return None
        return accepted(intent, at)

    def cancel(self, intent, ticket, at):
        self.calls.append(("cancel", ticket))
        if self.lose_ack:
            return None
        return accepted(intent, at)

    def close(self, intent, position_id, at, *, quantity):
        self.calls.append(("close", position_id))
        if self.lose_ack:
            return None
        return accepted(intent, at)


def _shim(adapter: _SubstituteAdapter) -> MT5BrokerShim:
    return MT5BrokerShim(adapter, account_environment="offline")


def test_shim_implements_broker_port():
    adapter = _SubstituteAdapter()
    shim = _shim(adapter)
    from trishul.shiva.ports.broker import BrokerPort

    assert isinstance(shim, BrokerPort)


def test_submit_maps_accepted_report():
    adapter = _SubstituteAdapter()
    intent = make_intent()
    shim = _shim(adapter)
    result = shim.submit_order(params=SubmitParams(intent=intent, at=FIXED_AT, price=None))
    assert result.kind == "submit"
    assert result.status == "accepted"
    assert result.report is not None
    assert result.report.broker_order_id == "ticket-1"
    assert adapter.calls == [("submit", intent.intent_id)]


def test_submit_lost_ack_is_unknown_not_permission_to_resubmit():
    adapter = _SubstituteAdapter(lose_ack=True)
    intent = make_intent()
    shim = _shim(adapter)
    result = shim.submit_order(params=SubmitParams(intent=intent, at=FIXED_AT, price=None))
    assert result.status == "unknown"
    assert result.report is None
    assert result.reason == "lost_acknowledgement"
    assert adapter.calls == [("submit", intent.intent_id)]


def test_submit_rejects_demo_environment():
    adapter = _SubstituteAdapter()
    shim = MT5BrokerShim(adapter, account_environment="demo")
    demo_account = make_account(environment="demo")
    intent = make_intent(session=make_session(demo_account))
    with pytest.raises(ValueError, match="offline-only"):
        shim.submit_order(params=SubmitParams(intent=intent, at=FIXED_AT, price=None))
    assert adapter.calls == []


def test_modify_uses_own_operation_identity_not_entry_authorization():
    adapter = _SubstituteAdapter()
    intent = make_intent()
    shim = _shim(adapter)
    result = shim.modify_order(
        intent=intent,
        params=ModifyParams(ticket="ticket-1", at=FIXED_AT, price=None, quantity=None),
    )
    assert result.kind == "modify"
    assert adapter.calls == [("modify", "ticket-1")]


def test_cancel_uses_own_operation_identity():
    adapter = _SubstituteAdapter()
    intent = make_intent()
    shim = _shim(adapter)
    result = shim.cancel_order(
        intent=intent, params=CancelParams(ticket="ticket-1", at=FIXED_AT)
    )
    assert result.kind == "cancel"
    assert result.status == "accepted"
    assert adapter.calls == [("cancel", "ticket-1")]


def test_close_position_full_and_partial_have_distinct_kinds():
    adapter = _SubstituteAdapter()
    intent = make_intent()
    shim = _shim(adapter)
    full = shim.close_position(
        intent=intent, params=CloseParams(position_id="pos-1", at=FIXED_AT, quantity=None)
    )
    partial = shim.close_position(
        intent=intent,
        params=CloseParams(position_id="pos-1", at=FIXED_AT, quantity=ExactDecimal("0.5")),
    )
    assert full.kind == "full_close"
    assert partial.kind == "partial_close"
    assert adapter.calls == [("close", "pos-1"), ("close", "pos-1")]


def test_unknown_cannot_carry_fill_quantity():
    adapter = _SubstituteAdapter(mode="unknown")
    intent = make_intent()
    shim = _shim(adapter)
    # substitute returns None for unknown mode -> lost ack
    result = shim.submit_order(params=SubmitParams(intent=intent, at=FIXED_AT, price=None))
    assert result.status == "unknown"
    assert result.report is None


def test_scope_mismatch_is_denied_without_broker_effect():
    adapter = _SubstituteAdapter()
    shim = _shim(adapter)
    intent = make_intent()
    other_session = make_session(make_account(account_id="acct-other"))
    mismatched = accepted(make_intent(session=other_session), at=FIXED_AT)

    def mismatched_submit(intent_arg, at):
        return mismatched

    adapter.submit = mismatched_submit
    result = shim.submit_order(params=SubmitParams(intent=intent, at=FIXED_AT, price=None))
    assert result.status == "denied"
    assert result.reason == "scope_mismatch"
    assert result.report is None


def test_repeated_identical_submit_records_adapter_call_each_time():
    adapter = _SubstituteAdapter()
    intent = make_intent()
    shim = _shim(adapter)
    params = SubmitParams(intent=intent, at=FIXED_AT, price=None)
    r1 = shim.submit_order(params=params)
    r2 = shim.submit_order(params=params)
    assert r1.status == "accepted"
    assert r2.status == "accepted"
    assert adapter.calls == [("submit", intent.intent_id), ("submit", intent.intent_id)]
