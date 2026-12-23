"""Tests for MT5 transport abstraction.

MockTransport only — MetaTrader5 is blocked by conftest.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from trishul.adapters.mt5.transport import (
    ConnectionInfo,
    HealthStatus,
    MT5Request,
    MT5Response,
    MT5Transport,
    MockTransport,
    RequestKind,
)
from trishul.adapters.mt5.errors import MT5Error, MT5ErrorCode


# -- helpers --------------------------------------------------------------

def _ok_response(payload=None):
    return MT5Response(ok=True, payload=payload or {})


def _fail_response(code, message):
    return MT5Response(ok=False, error=MT5Error(code, message))


# -- MockTransport lifecycle ----------------------------------------------

def test_mock_transport_connect_disconnect():
    transport = MockTransport()
    assert not transport.is_connected()
    info = transport.connect("cred-ref-001")
    assert transport.is_connected()
    assert isinstance(info, ConnectionInfo)
    assert info.connected
    assert info.terminal_id == "mock-terminal-001"
    transport.disconnect()
    assert not transport.is_connected()


def test_mock_transport_send_uses_canned_response():
    transport = MockTransport()
    transport.connect("cred-ref")
    transport.set_response(RequestKind.ACCOUNT_INFO, _ok_response({"login": 123}))
    resp = transport.send(
        MT5Request(kind=RequestKind.ACCOUNT_INFO, account_id="acc-1", payload={})
    )
    assert resp.ok
    assert resp.payload == {"login": 123}


def test_mock_transport_send_consumes_in_order():
    transport = MockTransport()
    transport.connect("cred-ref")
    transport.set_response(RequestKind.SYMBOLS_GET, _ok_response(["EURUSD"]))
    transport.set_response(RequestKind.SYMBOLS_GET, _ok_response(["GBPUSD"]))
    r1 = transport.send(MT5Request(kind=RequestKind.SYMBOLS_GET, account_id="a", payload={}))
    r2 = transport.send(MT5Request(kind=RequestKind.SYMBOLS_GET, account_id="a", payload={}))
    assert r1.payload == ["EURUSD"]
    assert r2.payload == ["GBPUSD"]


def test_mock_transport_send_default_response():
    transport = MockTransport()
    transport.connect("cred-ref")
    transport.set_default(RequestKind.SYMBOLS_GET, _ok_response(["XAUUSD"]))
    resp = transport.send(MT5Request(kind=RequestKind.SYMBOLS_GET, account_id="a", payload={}))
    assert resp.ok
    assert resp.payload == ["XAUUSD"]
    # Default persists across calls.
    resp2 = transport.send(MT5Request(kind=RequestKind.SYMBOLS_GET, account_id="a", payload={}))
    assert resp2.payload == ["XAUUSD"]


# -- Failure injection -----------------------------------------------------

def test_mock_transport_connection_failure():
    transport = MockTransport()
    transport.connect("cred-ref")
    transport.set_failure(RequestKind.ACCOUNT_INFO, MT5Error(MT5ErrorCode.CONNECTION_FAILED, "connect failed"))
    resp = transport.send(MT5Request(kind=RequestKind.ACCOUNT_INFO, account_id="a", payload={}))
    assert not resp.ok
    assert resp.error.code == MT5ErrorCode.CONNECTION_FAILED


def test_mock_transport_not_connected():
    transport = MockTransport()
    # Do not connect.
    resp = transport.send(MT5Request(kind=RequestKind.ACCOUNT_INFO, account_id="a", payload={}))
    assert not resp.ok
    assert resp.error.code == MT5ErrorCode.NOT_CONNECTED


def test_mock_transport_health_connected():
    transport = MockTransport()
    transport.connect("cred-ref")
    health = transport.health()
    assert isinstance(health, HealthStatus)
    assert health.connected


def test_mock_transport_health_disconnected():
    transport = MockTransport()
    health = transport.health()
    assert not health.connected


# -- Calls tracking --------------------------------------------------------

def test_mock_transport_tracks_calls():
    transport = MockTransport()
    transport.connect("cred-ref")
    req1 = MT5Request(kind=RequestKind.SYMBOLS_GET, account_id="a", payload={})
    req2 = MT5Request(kind=RequestKind.SYMBOL_INFO_TICK, account_id="a", payload={})
    transport.send(req1)
    transport.send(req2)
    assert len(transport.calls) == 3  # connect + 2 sends
    assert transport.calls[1] == req1
    assert transport.calls[2] == req2


def test_mock_transport_connection_count():
    transport = MockTransport()
    transport.connect("cred-1")
    transport.disconnect()
    transport.connect("cred-2")
    assert transport.connection_count == 2


# -- Protocol conformance --------------------------------------------------

def test_mock_transport_implements_protocol():
    transport = MockTransport()
    assert isinstance(transport, MT5Transport)


# -- MT5PythonApiTransport is NOT imported/used in offline tests -----------

def test_no_meta5_import():
    """Verify conftest blocks MetaTrader5 import."""
    with pytest.raises(ImportError):
        import MetaTrader5  # noqa: F401  (should be blocked)
