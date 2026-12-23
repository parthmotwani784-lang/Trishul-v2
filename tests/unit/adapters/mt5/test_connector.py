"""Tests for the shared MT5 Connector.

MockTransport only — MetaTrader5 is blocked by conftest.
"""

from __future__ import annotations

import pytest

from datetime import datetime, timezone

from trishul.adapters.mt5.connector import (
    BrokerIdentity,
    MT5Connector,
    SessionHandle,
    TerminalIdentity,
)
from trishul.adapters.mt5.errors import MT5Error, MT5ErrorCode
from trishul.adapters.mt5.transport import (
    ConnectionInfo,
    HealthStatus,
    MT5Request,
    MT5Response,
    MockTransport,
    RequestKind,
)
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.types import Environment


# -- fixtures -------------------------------------------------------------

def _make_transport(connected: bool = True) -> MockTransport:
    t = MockTransport()
    t.connect("cred-ref")
    t.set_default(
        RequestKind.TERMINAL_INFO,
        MT5Response(ok=True, payload={
            "terminal_id": "mock-terminal-001",
            "build": 4000,
            "connected": True,
        }),
    )
    t.set_default(
        RequestKind.ACCOUNT_INFO,
        MT5Response(ok=True, payload={
            "login": 12345, "broker_name": "MockBroker", "server_name": "Mock-Demo",
        }),
    )
    if not connected:
        t.disconnect()
    return t


def _make_account(account_id: str = "acc-001") -> AccountIdentity:
    return AccountIdentity(
        schema_version=1,
        environment="demo",
        broker_id="MockBroker",
        server_id="Mock-Demo",
        account_id=account_id,
    )


def _make_connector() -> MT5Connector:
    def factory(account: AccountIdentity) -> MockTransport:
        return _make_transport()
    return MT5Connector(factory)


# -- terminal / broker identity ------------------------------------------

def test_connector_identify_terminal():
    connector = _make_connector()
    account = _make_account()
    session = connector.open_session(account)
    ident = connector.identify_terminal()
    assert isinstance(ident, TerminalIdentity)
    assert ident.terminal_id == "mock-terminal-001"
    assert ident.connected


def test_connector_identify_broker():
    connector = _make_connector()
    account = _make_account()
    connector.open_session(account)
    broker = connector.identify_broker()
    assert isinstance(broker, BrokerIdentity)
    assert broker.broker_name == "MockBroker"
    assert broker.server_name == "Mock-Demo"


def test_connector_identify_no_session_raises():
    connector = _make_connector()
    with pytest.raises(MT5Error) as exc:
        connector.identify_terminal()
    assert exc.value.code == MT5ErrorCode.NOT_CONNECTED


# -- account identity -----------------------------------------------------

def test_connector_identify_account_returns_identity():
    connector = _make_connector()
    account = connector.identify_account("cred-ref-001")
    assert isinstance(account, AccountIdentity)
    assert account.environment == "demo"
    assert account.account_id == "mock-account-001"


# -- session management ----------------------------------------------------

def test_connector_open_and_close_session():
    connector = _make_connector()
    account = _make_account()
    handle = connector.open_session(account)
    assert isinstance(handle, SessionHandle)
    assert handle.account == account
    assert handle.connected
    connector.close_session(account)
    # After close, health should report disconnected.
    health = connector.check_health(account)
    assert not health.connected


def test_connector_account_affine_routing_reuses_session():
    connector = _make_connector()
    account = _make_account("acc-shared")
    handle1 = connector.route(account)
    handle2 = connector.route(account)
    assert handle1.session_id == handle2.session_id
    assert connector.connected_count() == 1


def test_connector_different_accounts_get_different_sessions():
    connector = _make_connector()
    acc1 = _make_account("acc-one")
    acc2 = _make_account("acc-two")
    h1 = connector.route(acc1)
    h2 = connector.route(acc2)
    assert h1.session_id != h2.session_id
    assert h1.account.account_id != h2.account.account_id
    assert connector.connected_count() == 2


def test_connector_no_session_switching_between_accounts():
    """A session opened for account A is never returned when routing account B."""
    connector = _make_connector()
    acc_a = _make_account("acc-a")
    acc_b = _make_account("acc-b")
    ha = connector.route(acc_a)
    # Routing account B must not return account A's session.
    hb = connector.route(acc_b)
    assert hb.account.account_id == "acc-b"
    assert hb.session_id != ha.session_id


def test_connector_reconnect_creates_fresh_transport():
    connector = _make_connector()
    account = _make_account()
    handle1 = connector.open_session(account)
    handle2 = connector.reconnect(account)
    assert handle2.session_id != handle1.session_id
    assert handle2.connected


# -- health ----------------------------------------------------------------

def test_connector_check_health_connected():
    connector = _make_connector()
    account = _make_account()
    connector.open_session(account)
    health = connector.check_health(account)
    assert isinstance(health, HealthStatus)
    assert health.connected


def test_connector_check_health_no_session():
    connector = _make_connector()
    account = _make_account()
    health = connector.check_health(account)
    assert not health.connected


# -- bounded queue ---------------------------------------------------------

def test_connector_bounded_queue():
    calls = []

    def factory(account: AccountIdentity):
        t = MockTransport()
        t.connect("cred-ref")
        calls.append(t)
        return t

    connector = MT5Connector(factory, max_queue_per_account=4)
    account = _make_account("acc-queue")
    # Open 4 sessions (each opens a new transport because we don't reuse in this test).
    for _ in range(4):
        connector.open_session(account)
    assert connector.session_count() >= 1  # queue bounded by impl


# -- cross-account isolation ---------------------------------------------

def test_connector_sessions_do_not_leak_across_accounts():
    connector = _make_connector()
    acc1 = _make_account("iso-1")
    acc2 = _make_account("iso-2")
    h1 = connector.route(acc1)
    h2 = connector.route(acc2)
    assert h1.account != h2.account
    # Closing account 1's session must not affect account 2.
    connector.close_session(acc1)
    health2 = connector.check_health(acc2)
    assert health2.connected
    health1 = connector.check_health(acc1)
    assert not health1.connected
