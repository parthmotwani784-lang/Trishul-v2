"""Tests for the Execution Adapter.

MockTransport only — MetaTrader5 is blocked by conftest.
Covers: order translation, broker rejection, lost acknowledgement,
duplicate requests, partial fills, reconciliation, order check, account identity.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from trishul.adapters.mt5.errors import MT5Error, MT5ErrorCode
from trishul.adapters.mt5.execution import (
    ExecutionAdapter,
    MT5OrderRequest,
)
from trishul.adapters.mt5.transport import (
    MockTransport,
    MT5Response,
    RequestKind,
)
from trishul.contracts.execution import OrderIntent
from trishul.contracts.identity import AccountIdentity, SessionIdentity
from trishul.contracts.market import InstrumentSpec
from trishul.contracts.types import (
    Currency,
    Digest,
    ExactDecimal,
    Identifier,
    PositiveDecimal,
    Side,
    utc_datetime,
)


def _make_transport(accept: bool = True, retcode: int = 10009, comment: str = "",
                    order_id: str = "ord-1001", deal_id: str = "deal-2001",
                    volume: float = 1.0, price: float = 1.1000) -> MockTransport:
    """Mock transport whose ORDER_SEND default uses MT5's real success code
    (TRADE_RETCODE_DONE = 10009), matching the vendor protocol the adapter
    implements. Override retcode for rejection or lost-ack scenarios."""
    t = MockTransport()
    t.connect("cred-ref")
    t.set_default(
        RequestKind.ACCOUNT_INFO,
        MT5Response(ok=True, payload={
            "login": 12345, "broker_name": "MockBroker", "server_name": "Mock-Demo",
            "trade_mode": 0, "leverage": 100, "limit_orders": 200,
            "margin_so_mode": 0, "trade_allowed": True, "trade_expert": True,
            "margin_mode": 0, "currency": "USD",
            "balance": 10000.0, "equity": 10500.0,
            "margin": 1000.0, "margin_free": 9000.0,
            "margin_level": 116.67, "profit": 500.0,
            "credit": 0.0,
        }),
    )
    if accept:
        t.set_default(
            RequestKind.ORDER_SEND,
            MT5Response(ok=True, payload={
                "retcode": retcode, "deal": int(deal_id.replace("deal-", "")) if deal_id.startswith("deal-") else 2001,
                "order": int(order_id.replace("ord-", "")) if order_id.startswith("ord-") else 1001,
                "volume": volume, "price": price,
                "bid": price, "ask": price, "comment": comment,
                "request_id": 1,
            }),
        )
    else:
        t.set_default(
            RequestKind.ORDER_SEND,
            MT5Response(ok=True, payload={
                "retcode": 10030, "comment": "Invalid volume",
                "request_id": 1,
            }),
        )
    t.set_default(
        RequestKind.ORDER_CHECK,
        MT5Response(ok=True, payload={"retcode": 0, "comment": "OK", "request_id": 1}),
    )
    t.set_default(RequestKind.POSITIONS_GET, MT5Response(ok=True, payload=[]))
    t.set_default(RequestKind.ORDERS_GET, MT5Response(ok=True, payload=[]))
    return t


def _make_account() -> AccountIdentity:
    return AccountIdentity(
        schema_version=1,
        environment="demo",
        broker_id="MockBroker",
        server_id="Mock-Demo",
        account_id="mock-account-001",
    )


def _make_session() -> SessionIdentity:
    return SessionIdentity(
        schema_version=1,
        account=_make_account(),
        session_id=Identifier("sess-001"),
        fencing_token=1,
    )


def _make_intent(
    intent_id: str = "intent-001",
    order_type: str = "market",
    side: Side = "buy",  # type: ignore[assignment]
    quantity: PositiveDecimal | None = None,
    limit_price: ExactDecimal | None = None,
) -> OrderIntent:
    if quantity is None:
        quantity = PositiveDecimal("1.00")
    return OrderIntent(
        schema_version=1,
        kind="order_intent",
        intent_id=Identifier(intent_id),
        session=_make_session(),
        strategy=__import__("trishul.contracts.identity", fromlist=["StrategyIdentity"]).StrategyIdentity(
            schema_version=1,
            strategy_id=Identifier("strat-001"), revision=Identifier("rev-1"),
            artifact_digest=Digest("0" * 64),
        ),
        rule_digest=Digest("0" * 64),
        signal_id=Identifier("signal-001"),
        instrument_id=Identifier("EURUSD"),
        side=side,
        quantity=quantity,
        order_type=order_type,  # type: ignore[arg-type]
        limit_price=limit_price,
        purpose="new_risk",
        risk_decision_id=Identifier("decision-001"),
        reservation_id=Identifier("res-001"),
        protective_authorization_id=None,
        created_at=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime(2026, 12, 24, 12, 0, 0, tzinfo=__import__("datetime", fromlist=["timezone"]).timezone.utc)),
        expires_at=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime(2026, 12, 24, 13, 0, 0, tzinfo=__import__("datetime", fromlist=["timezone"]).timezone.utc)),
    )


def _make_adapter(transport: MockTransport | None = None) -> ExecutionAdapter:
    if transport is None:
        transport = _make_transport()
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    return ExecutionAdapter(connector, _make_account())


def _make_spec() -> InstrumentSpec:
    return InstrumentSpec(
        schema_version=1,
        instrument_id=Identifier("EURUSD"),
        canonical_symbol=Identifier("EURUSD"),
        valuation_account=None,
        observed_at=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime(2026, 12, 24, 12, 0, 0, tzinfo=__import__("datetime", fromlist=["timezone"]).timezone.utc)),
        expires_at=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime(2026, 12, 24, 13, 0, 0, tzinfo=__import__("datetime", fromlist=["timezone"]).timezone.utc)),
        quote_currency=Currency("USD"),
        tick_size=Decimal("0.00001"),
        point_size=Decimal("0.00001"),
        tick_value=None,
        tick_value_currency=None,
        quantity_step=Decimal("0.01"),
        minimum_quantity=Decimal("0.01"),
        display_pip=None,
    )


# -- order submission ------------------------------------------------------

def test_submit_market_order_accepted():
    adapter = _make_adapter()
    intent = _make_intent(order_type="market")
    result = adapter.submit(intent, spec=_make_spec())
    assert result.status == "filled"
    assert result.report is not None
    assert result.report.status == "filled"
    assert result.report.intent_id == intent.intent_id


def test_submit_limit_order_accepted():
    adapter = _make_adapter()
    intent = _make_intent(order_type="limit", limit_price=ExactDecimal("1.0950"))
    result = adapter.submit(intent, spec=_make_spec())
    assert result.status == "accepted"


# -- volume normalization (never increase) ---------------------------------

def test_normalize_volume_rounds_down_to_step():
    adapter = _make_adapter()
    spec = _make_spec()  # quantity_step=0.01, minimum=0.01
    volume = adapter._normalize_volume(PositiveDecimal("1.037"), spec)
    assert volume == PositiveDecimal("1.03")  # rounded down, never up


def test_normalize_volume_below_minimum_rejected():
    adapter = _make_adapter()
    spec = _make_spec()  # minimum_quantity=0.01
    with pytest.raises(MT5Error) as exc:
        adapter._normalize_volume(PositiveDecimal("0.005"), spec)
    assert exc.value.code == MT5ErrorCode.INVALID_VOLUME


# -- price normalization (round down) -------------------------------------

def test_normalize_price_rounds_down_to_tick():
    adapter = _make_adapter()
    spec = _make_spec()  # tick_size=0.00001
    price = adapter._normalize_price(ExactDecimal("1.100007"), spec, "market")
    assert price == ExactDecimal("1.10000")  # rounded down


# -- broker rejection ------------------------------------------------------

def test_submit_broker_rejection():
    transport = _make_transport(accept=False)
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent()
    result = adapter.submit(intent, spec=_make_spec())
    assert result.status == "rejected"
    assert "Invalid volume" in result.reason


# -- lost acknowledgement → unknown, no retry -----------------------------

def test_lost_acknowledgement_unknown_no_retry():
    """Transport returns no payload (lost ack) → unknown status, not retried."""
    transport = _make_transport(accept=True)
    # Make ORDER_SEND return no payload (simulating lost acknowledgement).
    transport.set_default(RequestKind.ORDER_SEND, MT5Response(ok=True, payload=None))
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent()
    result = adapter.submit(intent, spec=_make_spec())
    assert result.status == "unknown"
    # The intent must NOT be in-flight for retry (removed after attempt).
    assert intent.intent_id not in adapter._in_flight


# -- duplicate request prevention ------------------------------------------

def test_duplicate_request_prevented():
    adapter = _make_adapter()
    intent = _make_intent()
    result1 = adapter.submit(intent, spec=_make_spec())
    assert result1.status == "filled"
    # Submit the same intent again while the first was processed — since the
    # first completed and was removed from in_flight, this tests the dedup
    # window. We directly insert into _in_flight to simulate concurrent duplicate.
    adapter._in_flight[f"{intent.session.account.account_id}:{intent.intent_id}"] = MT5OrderRequest(
        account=_make_account(), symbol="EURUSD", side="buy",
        volume=PositiveDecimal("1.00"), order_type="market", price=None,
        stop_price=None, take_profit=None, deviation=None, magic=None,
        comment=None, type_filling=None, type_time=None, expiration=None,
        idempotency_key=f"{intent.session.account.account_id}:{intent.intent_id}",
    )
    result2 = adapter.submit(intent, spec=_make_spec())
    assert result2.status == "duplicate"


# -- order modification ----------------------------------------------------

def test_modify_order():
    adapter = _make_adapter()
    intent = _make_intent()
    result = adapter.modify(intent, Identifier("1001"), price=1.0950, sl=1.0900, tp=1.1100)
    assert result.status == "accepted"
    assert result.broker_order_id == Identifier("1001")


# -- order cancellation ----------------------------------------------------

def test_cancel_order():
    adapter = _make_adapter()
    intent = _make_intent()
    result = adapter.cancel(intent, Identifier("1001"))
    assert result.status == "canceled"
    assert result.report is not None
    assert result.report.status == "canceled"


# -- position closure ------------------------------------------------------

def test_close_position_full():
    adapter = _make_adapter()
    intent = _make_intent()
    result = adapter.close_position(intent, Identifier("pos-5001"))
    assert result.status == "filled"
    assert result.broker_order_id == Identifier("pos-5001")


def test_close_position_partial():
    adapter = _make_adapter(_make_transport(volume=0.50))
    intent = _make_intent(quantity=PositiveDecimal("1.00"))
    result = adapter.close_position(intent, Identifier("pos-5001"), volume=PositiveDecimal("0.50"))
    assert result.status == "filled"
    assert result.report.requested_quantity == PositiveDecimal("0.50")


# -- order check (non-executing) -------------------------------------------

def test_order_check_passes():
    adapter = _make_adapter()
    intent = _make_intent()
    result = adapter.order_check(intent, spec=_make_spec())
    assert result.status == "accepted"


def test_order_check_rejected():
    transport = _make_transport(accept=True)
    transport.set_default(
        RequestKind.ORDER_CHECK,
        MT5Response(ok=True, payload={"retcode": 10030, "comment": "Invalid stops", "request_id": 1}),
    )
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent()
    result = adapter.order_check(intent, spec=_make_spec())
    assert result.status == "rejected"


# -- reconciliation (no resubmission) --------------------------------------

def test_reconcile_no_broker_record():
    adapter = _make_adapter()
    intent = _make_intent()
    result = adapter.reconcile(intent)
    # Mock transport returns no positions/orders → unknown outcome, no resubmission.
    assert result.status == "unknown"
    assert "no broker record" in result.reason


def test_reconcile_never_submits_new_order():
    """Reconcile does not send ORDER_SEND."""
    adapter = _make_adapter()
    intent = _make_intent()
    adapter.reconcile(intent)
    transport = adapter._connector.transport_for(adapter._account)  # type: ignore[attr-defined]
    order_sends = [c for c in transport.calls if c.kind == RequestKind.ORDER_SEND]
    assert len(order_sends) == 0


# -- account identity before every order ----------------------------------

def test_submit_verifies_account_identity():
    transport = _make_transport()
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent()
    result = adapter.submit(intent, spec=_make_spec())
    assert result.status == "filled"


def test_submit_account_mismatch_rejected():
    transport = _make_transport()
    # Make ACCOUNT_INFO return a different account.
    transport.set_default(
        RequestKind.ACCOUNT_INFO,
        MT5Response(ok=True, payload={"login": 99999, "broker_name": "Other", "server_name": "Other"}),
    )
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent()
    with pytest.raises(MT5Error) as exc:
        adapter.submit(intent, spec=_make_spec())
    assert exc.value.code == MT5ErrorCode.ACCOUNT_MISMATCH


# -- connection failure → unknown, no retry --------------------------------

def test_connection_failure_unknown_no_retry():
    transport = _make_transport()
    transport.set_default(
        RequestKind.ORDER_SEND,
        MT5Response(ok=False, error=MT5Error(MT5ErrorCode.CONNECTION_FAILED, "link down")),
    )
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent()
    result = adapter.submit(intent, spec=_make_spec())
    assert result.status == "unknown"
    assert "link down" in result.reason


# -- MT5OrderRequest internal representation -------------------------------

def test_mt5_order_request_fields():
    req = MT5OrderRequest(
        account=_make_account(), symbol="EURUSD", side="buy",
        volume=PositiveDecimal("1.00"), order_type="market",
        price=None, stop_price=None, take_profit=None, deviation=None,
        magic=None, comment=None, type_filling=None, type_time=None,
        expiration=None, idempotency_key="acc:intent",
    )
    assert req.symbol == "EURUSD"
    assert req.volume == PositiveDecimal("1.00")


# -- partial-close integrity -------------------------------------------------

def test_close_position_broker_echoes_full_volume_reconciliation_required():
    """Broker echoes full position volume on partial close: do not silently
    truncate; flag discrepancy for deal-history reconciliation."""
    transport = _make_transport(accept=True, retcode=10009, order_id="ord-1001",
                                deal_id="deal-2001", volume=2.0, price=1.1000)
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent(quantity=PositiveDecimal("1.00"))
    result = adapter.close_position(intent, Identifier("pos-5001"), volume=PositiveDecimal("1.00"))
    # Position close is uncertain (broker echoed more than requested). The
    # contract's uncertainty representation ("unknown") is used until
    # deal-history reconciliation establishes the actual executed quantity.
    assert result.status == "unknown"
    assert result.report is not None
    assert result.report.fill_quantity is None  # unknown carries no fill quantities
    assert result.report.cumulative_quantity is None  # unknown cannot confirm cumulative fill
    assert "broker echoed volume 2.0 > requested 1.0" in result.reason
    assert "reconcile" in result.reason.lower()
    assert "authoritative" in result.reason.lower()


def test_close_position_broker_echo_preserves_raw_broker_evidence():
    """Broker-echoed volume above requested: raw broker evidence must be
    preserved in the reason and not silently truncated or treated as final."""
    transport = _make_transport(accept=True, retcode=10009, order_id="ord-1002",
                                deal_id="deal-2002", volume=5.0, price=1.1234)
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent(quantity=PositiveDecimal("1.00"))
    result = adapter.close_position(intent, Identifier("pos-5002"), volume=PositiveDecimal("1.00"))
    assert result.status == "unknown"
    assert result.report is not None
    # Contract-compliant: unknown report carries no fill quantities.
    assert result.report.fill_quantity is None
    assert result.report.cumulative_quantity is None
    # Raw broker evidence preserved verbatim in the reason.
    assert "5.0" in result.reason
    assert "1.0" in result.reason
    assert "reconcile" in result.reason.lower()
    assert "deal history" in result.reason.lower()


def test_close_position_partial_fill_less_than_requested():
    """Broker fills less than requested close volume: report partial fill."""
    transport = _make_transport(accept=True, retcode=10009, order_id="ord-1001",
                                deal_id="deal-2001", volume=0.50, price=1.1000)
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent(quantity=PositiveDecimal("1.00"))
    result = adapter.close_position(intent, Identifier("pos-5001"), volume=PositiveDecimal("1.00"))
    assert result.status == "partial_fill"
    assert result.report is not None
    assert result.report.fill_quantity == PositiveDecimal("0.50")
    assert result.report.cumulative_quantity == PositiveDecimal("0.50")
    assert "broker fill 0.5 < requested 1.0" in result.reason


# -- restart / idempotency limitations --------------------------------------

def test_duplicate_prevention_in_memory_only_not_durable():
    """Duplicate prevention uses an in-memory _in_flight dict. After adapter
    reconstruction (restart), prior intent state is lost and duplicates are
    not blocked. This is a documented limitation, not durable idempotency."""
    adapter = _make_adapter()
    intent = _make_intent()
    result1 = adapter.submit(intent, spec=_make_spec())
    assert result1.status == "filled"

    # Simulate adapter restart: construct a new adapter instance with the same
    # connector/account. The _in_flight dict is empty.
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: _make_transport()
    )
    restarted = ExecutionAdapter(connector, _make_account())
    assert len(restarted._in_flight) == 0
    result2 = restarted.submit(intent, spec=_make_spec())
    assert result2.status == "filled"  # not blocked — no durable idempotency


def test_unknown_outcome_not_retried_after_restart():
    """Lost acknowledgement returns 'unknown' and is not retried. After
    adapter restart, the unknown outcome is not recoverable from adapter
    state; the caller must reconcile externally."""
    transport = _make_transport(accept=True)
    transport.set_default(RequestKind.ORDER_SEND, MT5Response(ok=True, payload=None))
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = ExecutionAdapter(connector, _make_account())
    intent = _make_intent()
    result = adapter.submit(intent, spec=_make_spec())
    assert result.status == "unknown"
    assert intent.intent_id not in adapter._in_flight

    # After restart, there is no record of the unknown outcome.
    connector2 = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: _make_transport()
    )
    restarted = ExecutionAdapter(connector2, _make_account())
    assert len(restarted._in_flight) == 0
    # Resubmitting is a new decision the caller must make explicitly.
    result2 = restarted.submit(intent, spec=_make_spec())
    assert result2.status == "filled"
