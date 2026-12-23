"""Tests for the Account Adapter.

MockTransport only — MetaTrader5 is blocked by conftest.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from trishul.adapters.mt5.account import (
    AccountAdapter,
    AccountObservation,
    DealObservation,
    OrderObservation,
    PositionObservation,
)
from trishul.adapters.mt5.errors import MT5Error, MT5ErrorCode
from trishul.adapters.mt5.mappings import CanonicalInstrumentMap
from trishul.adapters.mt5.transport import (
    MT5Request,
    MT5Response,
    MockTransport,
    RequestKind,
)
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.types import Currency, Environment, ExactDecimal, PositiveDecimal


def _make_transport(balance="10000.00", equity="10500.00", free_margin="9000.00",
                    margin_level="116.67", profit="500.00", leverage="100",
                    currency="USD", login=12345, broker="MockBroker", server="Mock-Demo") -> MockTransport:
    t = MockTransport()
    t.connect("cred-ref")
    t.set_default(
        RequestKind.ACCOUNT_INFO,
        MT5Response(ok=True, payload={
            "login": login, "broker_name": broker, "server_name": server,
            "trade_mode": 0, "leverage": int(leverage), "limit_orders": 200,
            "margin_so_mode": 0, "trade_allowed": True, "trade_expert": True,
            "margin_mode": 0, "currency": currency,
            "balance": float(Decimal(balance)) if balance is not None else None,
            "equity": float(Decimal(equity)) if equity is not None else None,
            "margin": float(Decimal("1000.00")), "margin_free": float(Decimal(free_margin)) if free_margin is not None else None,
            "margin_level": float(Decimal(margin_level)), "profit": float(Decimal(profit)),
            "credit": 0.0,
        }),
    )
    t.set_default(RequestKind.POSITIONS_GET, MT5Response(ok=True, payload=[]))
    t.set_default(RequestKind.ORDERS_GET, MT5Response(ok=True, payload=[]))
    t.set_default(RequestKind.HISTORY_DEALS_GET, MT5Response(ok=True, payload=[]))
    return t


def _make_account(account_id: str = "12345") -> AccountIdentity:
    return AccountIdentity(
        schema_version=1,
        environment="demo",
        broker_id="MockBroker",
        server_id="Mock-Demo",
        account_id=account_id,
    )


def _make_adapter() -> AccountAdapter:
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: _make_transport()
    )
    return AccountAdapter(connector, _make_account())


# -- account identity verification ---------------------------------------

def test_verify_identity_returns_observed_identity():
    adapter = _make_adapter()
    identity = adapter.verify_identity()
    assert identity.account_id == "12345"
    assert identity.broker_id == "MockBroker"
    assert identity.server_id == "Mock-Demo"


def test_verify_identity_broker_mismatch_raises():
    transport = _make_transport(broker="OtherBroker")
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = AccountAdapter(connector, _make_account())
    with pytest.raises(MT5Error) as exc:
        adapter.verify_identity()
    assert exc.value.code == MT5ErrorCode.ACCOUNT_MISMATCH


def test_verify_identity_server_mismatch_raises():
    transport = _make_transport(server="Other-Demo")
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = AccountAdapter(connector, _make_account())
    with pytest.raises(MT5Error) as exc:
        adapter.verify_identity()
    assert exc.value.code == MT5ErrorCode.ACCOUNT_MISMATCH


# -- account snapshot ----------------------------------------------------

def test_read_snapshot_complete():
    adapter = _make_adapter()
    obs = adapter.read_snapshot()
    assert isinstance(obs, AccountObservation)
    assert obs.complete is True
    assert obs.missing_fields == ()
    assert obs.balance == ExactDecimal("10000.00")
    assert obs.equity == ExactDecimal("10500.00")
    assert obs.available_margin == ExactDecimal("9000.00")
    assert obs.currency == Currency("USD")
    assert obs.leverage == 100
    assert obs.freshness in ("fresh", "stale", "unknown")


def test_read_snapshot_missing_fields_not_zero():
    """Missing fields are reported, never interpreted as zero exposure."""
    transport = _make_transport(balance=None, equity=None, free_margin=None)
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = AccountAdapter(connector, _make_account())
    obs = adapter.read_snapshot()
    assert obs.balance is None
    assert obs.equity is None
    assert obs.available_margin is None
    assert obs.complete is False
    assert "balance" in obs.missing_fields
    assert "equity" in obs.missing_fields
    assert "available_margin" in obs.missing_fields


# -- positions -----------------------------------------------------------

def test_read_positions():
    transport = _make_transport()
    transport.set_default(
        RequestKind.POSITIONS_GET,
        MT5Response(ok=True, payload=[
            {
                "ticket": "1001", "symbol": "EURUSD", "type": 0,
                "volume": float(Decimal("1.00")),
                "price_open": float(Decimal("1.1000")),
                "price_current": float(Decimal("1.1050")),
                "sl": float(Decimal("1.0950")), "tp": float(Decimal("1.1100")),
                "profit": float(Decimal("50.00")), "swap": float(Decimal("0.00")),
                "commission": float(Decimal("0.00")), "magic": 12345,
                "identifier": 5001, "reason": 0, "time": 1700000000,
                "time_msc": 1700000000000, "time_update": 1700000000,
                "time_update_msc": 1700000000000,
            },
        ]),
    )
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = AccountAdapter(connector, _make_account())
    positions = adapter.read_positions()
    assert len(positions) == 1
    pos = positions[0]
    assert isinstance(pos, PositionObservation)
    assert pos.symbol == "EURUSD"
    assert pos.type == "buy"
    assert pos.volume == PositiveDecimal("1.00")


def test_read_positions_empty():
    adapter = _make_adapter()
    positions = adapter.read_positions()
    assert positions == ()


# -- pending orders ------------------------------------------------------

def test_read_pending_orders():
    transport = _make_transport()
    transport.set_default(
        RequestKind.ORDERS_GET,
        MT5Response(ok=True, payload=[
            {
                "ticket": "2001", "symbol": "EURUSD", "type": 2,
                "volume": float(Decimal("0.50")),
                "price_open": float(Decimal("1.0950")),
                "sl": float(Decimal("1.0900")), "tp": float(Decimal("1.1000")),
                "magic": 12345, "identifier": 6001,
                "time_setup": 1700000000, "time_setup_msc": 1700000000000,
                "time_expiration": 0, "type_time": 0, "type_filling": 0,
                "state": 0, "comment": "", "external_id": None,
            },
        ]),
    )
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = AccountAdapter(connector, _make_account())
    orders = adapter.read_pending_orders()
    assert len(orders) == 1
    order = orders[0]
    assert isinstance(order, OrderObservation)
    assert order.type == "buy_limit"
    assert order.volume == PositiveDecimal("0.50")


# -- deal history --------------------------------------------------------

def test_read_deals():
    transport = _make_transport()
    transport.set_default(
        RequestKind.HISTORY_DEALS_GET,
        MT5Response(ok=True, payload=[
            {
                "ticket": "3001", "order": "2001", "symbol": "EURUSD", "type": 0,
                "entry": 0, "volume": float(Decimal("0.50")),
                "price": float(Decimal("1.1000")),
                "profit": float(Decimal("25.00")), "swap": float(Decimal("0.00")),
                "commission": float(Decimal("0.00")), "magic": 12345,
                "identifier": 7001, "reason": 0, "position_id": 1001,
                "time": 1700000000, "time_msc": 1700000000000,
            },
        ]),
    )
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: transport
    )
    adapter = AccountAdapter(connector, _make_account())
    from datetime import datetime, timezone
    start = datetime(2023, 11, 1, tzinfo=timezone.utc)
    end = datetime(2023, 12, 1, tzinfo=timezone.utc)
    deals = adapter.read_deals(start, end)
    assert len(deals) == 1
    deal = deals[0]
    assert isinstance(deal, DealObservation)
    assert deal.symbol == "EURUSD"
    assert deal.type == "buy"


# -- contract snapshot ---------------------------------------------------

def test_to_contract_snapshot():
    adapter = _make_adapter()
    obs = adapter.read_snapshot()
    snap = adapter.to_contract_snapshot(obs)
    assert snap is not None
    assert snap.kind == "account_snapshot"
    assert snap.balance == obs.balance
    assert snap.equity == obs.equity


# -- account isolation ---------------------------------------------------

def test_account_isolation_different_accounts_different_sessions():
    """Synthetic multi-account scenario: observations cannot cross boundaries."""
    connector = __import__("trishul.adapters.mt5.connector", fromlist=["MT5Connector"]).MT5Connector(
        lambda account: _make_transport(login=111 if account.account_id == "111" else 222,
                                         broker="BrokerA" if account.account_id == "111" else "BrokerB",
                                         server="Demo-A" if account.account_id == "111" else "Demo-B")
    )
    acc_a = AccountIdentity(schema_version=1, environment="demo", broker_id="BrokerA", server_id="Demo-A", account_id="111")
    acc_b = AccountIdentity(schema_version=1, environment="demo", broker_id="BrokerB", server_id="Demo-B", account_id="222")
    adapter_a = AccountAdapter(connector, acc_a)
    adapter_b = AccountAdapter(connector, acc_b)
    obs_a = adapter_a.read_snapshot()
    obs_b = adapter_b.read_snapshot()
    assert obs_a.account.account_id == "111"
    assert obs_b.account.account_id == "222"
    assert obs_a.account != obs_b.account
    # Verifying identity for account A must not return account B's data.
    ident_a = adapter_a.verify_identity()
    assert ident_a.broker_id == "BrokerA"
    assert ident_a.account_id == "111"
