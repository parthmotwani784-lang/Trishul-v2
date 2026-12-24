"""Transport abstraction for MT5 connectivity.

Defines the ``MT5Transport`` protocol and provides:

1. ``MockTransport`` — deterministic, programmable transport for offline regression
   tests and failure injection. Never touches a real MT5 terminal.
2. ``MT5PythonApiTransport`` — wraps the official MetaTrader5 Python package for
   authorized demo qualification. Imported lazily; offline tests never trigger it.

The adapter never imports ``MetaTrader5`` at module load time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable

from .errors import MT5Error, MT5ErrorCode

_IDENT_SANITIZE_RE = re.compile(r"[^A-Za-z0-9_.:-]")


def _sanitize_identifier(value: str) -> str:
    """Sanitize a raw MT5 string into a valid V2 ``Identifier``.

    Replaces any character outside the Identifier pattern with an underscore.
    Ensures the result starts with an alphanumeric character.
    """
    sanitized = _IDENT_SANITIZE_RE.sub("_", value).strip("_")
    if not sanitized:
        sanitized = "unknown"
    if not sanitized[0].isalnum():
        sanitized = "id_" + sanitized
    return sanitized[:128]


class RequestKind(Enum):
    TERMINAL_INFO = "terminal_info"
    ACCOUNT_INFO = "account_info"
    SYMBOLS_GET = "symbols_get"
    SYMBOL_INFO = "symbol_info"
    SYMBOL_INFO_TICK = "symbol_info_tick"
    COPY_RATES_RANGE = "copy_rates_range"
    COPY_TICKS_FROM = "copy_ticks_from"
    ORDER_SEND = "order_send"
    ORDER_CHECK = "order_check"
    POSITIONS_GET = "positions_get"
    ORDERS_GET = "orders_get"
    HISTORY_DEALS_GET = "history_deals_get"


@dataclass(frozen=True, slots=True)
class MT5Request:
    kind: RequestKind
    account_id: str
    payload: dict
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class MT5Response:
    ok: bool
    payload: dict | None = None
    error: MT5Error | None = None


@dataclass(frozen=True, slots=True)
class ConnectionInfo:
    terminal_id: str
    broker_name: str
    server_name: str
    account_id: str
    account_login: int | None
    connected: bool


@dataclass(frozen=True, slots=True)
class HealthStatus:
    connected: bool
    latency_ms: float | None = None
    last_error: MT5Error | None = None


@runtime_checkable
class MT5Transport(Protocol):
    """Transport protocol for MT5 connectivity.

    Implementations are injectable into :class:`MT5Connector`. Offline tests
    use :class:`MockTransport`; demo qualification uses
    :class:`MT5PythonApiTransport`.
    """

    def connect(self, credential_ref: str) -> ConnectionInfo:
        """Establish a connection using an opaque credential reference.

        The credential reference is never logged or stored in plaintext.
        """
        ...

    def disconnect(self) -> None:
        """Close the connection and release resources."""
        ...

    def is_connected(self) -> bool:
        """Return True if the transport is currently connected."""
        ...

    def send(self, request: MT5Request) -> MT5Response:
        """Send a single MT5 request and return a normalized response."""
        ...

    def health(self) -> HealthStatus:
        """Return connection health without mutating state."""
        ...


class MockTransport:
    """Deterministic mock transport for offline tests.

    Configure a script of canned responses and failures via
    :meth:`set_response` / :meth:`set_failure`. Each call to
    :meth:`send` consumes the next scheduled entry for the request kind,
    falling back to a default response. Supports failure injection for
    connection loss, timeout, lost acknowledgement, unknown outcome,
    partial fill, duplicate request, broker rejection, and stale data.
    """

    def __init__(self) -> None:
        self._responses: dict[RequestKind, list[MT5Response]] = {}
        self._failures: dict[RequestKind, list[MT5Error]] = {}
        self._defaults: dict[RequestKind, MT5Response] = {}
        self.calls: list[MT5Request] = []
        self.connected = False
        self.connection_count = 0

    # -- configuration ---------------------------------------------------

    def set_response(self, kind: RequestKind, response: MT5Response) -> None:
        self._responses.setdefault(kind, []).append(response)

    def set_failure(self, kind: RequestKind, error: MT5Error) -> None:
        self._failures.setdefault(kind, []).append(error)

    def set_default(self, kind: RequestKind, response: MT5Response) -> None:
        self._defaults[kind] = response

    def set_connected(self, connected: bool) -> None:
        self.connected = connected

    # -- transport protocol ----------------------------------------------

    def connect(self, credential_ref: str) -> ConnectionInfo:
        self.calls.append(
            MT5Request(kind=RequestKind.TERMINAL_INFO, account_id="", payload={"credential_ref": credential_ref})
        )
        self.connection_count += 1
        self.connected = True
        return ConnectionInfo(
            terminal_id="mock-terminal-001",
            broker_name="MockBroker",
            server_name="Mock-Demo",
            account_id="mock-account-001",
            account_login=12345,
            connected=True,
        )

    def disconnect(self) -> None:
        self.connected = False

    def is_connected(self) -> bool:
        return self.connected

    def send(self, request: MT5Request) -> MT5Response:
        self.calls.append(request)
        if not self.connected:
            return MT5Response(ok=False, error=MT5Error(MT5ErrorCode.NOT_CONNECTED, "transport not connected"))
        failures = self._failures.get(request.kind)
        if failures:
            error = failures.pop(0)
            return MT5Response(ok=False, error=error)
        responses = self._responses.get(request.kind)
        if responses:
            return responses.pop(0)
        default = self._defaults.get(request.kind)
        if default is not None:
            return default
        return MT5Response(ok=True, payload={"mock": True, "kind": request.kind.value})

    def health(self) -> HealthStatus:
        return HealthStatus(connected=self.connected)


class MT5PythonApiTransport:
    """Wrapper around the official MetaTrader5 Python package.

    Only instantiated for authorized demo qualification. The ``MetaTrader5``
    package is imported lazily inside methods so that offline tests never
    trigger it. Not compatible with offline-only test execution.
    """

    def __init__(self) -> None:
        self._mt5 = None
        self._connected = False
        self._credential_ref: str | None = None

    def _ensure(self) -> None:
        if self._mt5 is None:
            # Imported lazily so offline test collection never imports MetaTrader5.
            import MetaTrader5 as mt5  # type: ignore[import-not-found]

            self._mt5 = mt5

    def connect(self, credential_ref: str) -> ConnectionInfo:
        self._ensure()
        mt5 = self._mt5
        if not mt5.initialize():
            raise MT5Error(MT5ErrorCode.CONNECTION_FAILED, "mt5.initialize() failed", vendor_code=mt5.last_error()[0])
        self._credential_ref = credential_ref
        self._connected = True
        return self._connection_info()

    def _connection_info(self) -> ConnectionInfo:
        mt5 = self._mt5
        terminal = mt5.terminal_info()
        account = mt5.account_info()
        return ConnectionInfo(
            terminal_id=str(terminal.build) if terminal else "",
            broker_name=_sanitize_identifier(getattr(account, "company", "")) if account else "",
            server_name=_sanitize_identifier(getattr(account, "server", "")) if account else "",
            account_id=str(account.login) if account else "",
            account_login=int(account.login) if account else None,
            connected=bool(getattr(terminal, "connected", False)) if terminal else False,
        )

    def disconnect(self) -> None:
        self._ensure()
        self._mt5.shutdown()
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def send(self, request: MT5Request) -> MT5Response:
        self._ensure()
        mt5 = self._mt5
        try:
            if request.kind == RequestKind.TERMINAL_INFO:
                info = mt5.terminal_info()
                return MT5Response(ok=True, payload=self._terminal_info_dict(info) if info else None)
            if request.kind == RequestKind.ACCOUNT_INFO:
                info = mt5.account_info()
                if info is None or info is False:
                    # MT5 account_info can return falsy after certain calls
                    # (e.g. copy_rates_range); re-initialize and retry once.
                    mt5.initialize()
                    info = mt5.account_info()
                return MT5Response(ok=True, payload=self._account_info_dict(info) if info else None)
            if request.kind == RequestKind.SYMBOLS_GET:
                symbols = mt5.symbols_get()
                return MT5Response(ok=True, payload=[s.name for s in symbols] if symbols else [])
            if request.kind == RequestKind.SYMBOL_INFO:
                info = mt5.symbol_info(request.payload["symbol"])
                return MT5Response(ok=True, payload=self._symbol_info_dict(info) if info else None)
            if request.kind == RequestKind.SYMBOL_INFO_TICK:
                tick = mt5.symbol_info_tick(request.payload["symbol"])
                if tick is None:
                    return MT5Response(ok=True, payload=None)
                payload = self._tick_dict(tick)
                payload["symbol"] = request.payload["symbol"]
                return MT5Response(ok=True, payload=payload)
            if request.kind == RequestKind.COPY_RATES_RANGE:
                rates = mt5.copy_rates_range(
                    request.payload["symbol"],
                    request.payload["timeframe"],
                    request.payload["date_from"],
                    request.payload["date_to"],
                )
                return MT5Response(ok=True, payload=[self._rate_dict(r) for r in rates] if rates else [])
            if request.kind == RequestKind.COPY_TICKS_FROM:
                ticks = mt5.copy_ticks_from(
                    request.payload["symbol"],
                    request.payload["date_from"],
                    request.payload["count"],
                    request.payload.get("flags", mt5.COPY_TICKS_ALL),
                )
                return MT5Response(ok=True, payload=[self._tick_dict(t) for t in ticks] if ticks else [])
            if request.kind == RequestKind.ORDER_SEND:
                result = mt5.order_send(request.payload["request"])
                return MT5Response(ok=True, payload=self._order_result_dict(result) if result else None)
            if request.kind == RequestKind.ORDER_CHECK:
                result = mt5.order_check(request.payload["request"])
                return MT5Response(ok=True, payload=self._order_result_dict(result) if result else None)
            if request.kind == RequestKind.POSITIONS_GET:
                positions = mt5.positions_get()
                return MT5Response(ok=True, payload=[self._position_dict(p) for p in positions] if positions else [])
            if request.kind == RequestKind.ORDERS_GET:
                orders = mt5.orders_get()
                return MT5Response(ok=True, payload=[self._order_dict(o) for o in orders] if orders else [])
            if request.kind == RequestKind.HISTORY_DEALS_GET:
                deals = mt5.history_deals_get(
                    request.payload["date_from"], request.payload["date_to"]
                )
                return MT5Response(ok=True, payload=[self._deal_dict(d) for d in deals] if deals else [])
        except Exception as exc:  # noqa: BLE001 — normalize any vendor exception into MT5Error
            return MT5Response(ok=False, error=MT5Error(MT5ErrorCode.UNKNOWN, str(exc)))
        return MT5Response(ok=False, error=MT5Error(MT5ErrorCode.UNSUPPORTED_OPERATION, request.kind.value))

    def health(self) -> HealthStatus:
        self._ensure()
        mt5 = self._mt5
        connected = self._connected
        last_error = None
        if connected:
            err_code, err_msg = mt5.last_error()
            if err_code != MT5ErrorCode.OK:
                last_error = MT5Error(MT5ErrorCode.UNKNOWN, err_msg, vendor_code=err_code, vendor_message=err_msg)
        return HealthStatus(connected=connected, last_error=last_error)

    # -- vendor response mappers -----------------------------------------

    @staticmethod
    def _terminal_info_dict(info) -> dict:
        return {
            "terminal_id": str(info.build),
            "broker_name": getattr(info, "company", ""),
            "server_name": getattr(info, "name", ""),
            "connected": bool(getattr(info, "connected", False)),
        }

    @staticmethod
    def _account_info_dict(info) -> dict:
        return {
            "login": int(info.login),
            "broker_name": _sanitize_identifier(getattr(info, "company", "")),
            "server_name": _sanitize_identifier(getattr(info, "server", "")),
            "trade_mode": int(info.trade_mode),
            "leverage": int(info.leverage),
            "limit_orders": int(info.limit_orders),
            "margin_so_mode": int(info.margin_so_mode),
            "trade_allowed": bool(info.trade_allowed),
            "trade_expert": bool(info.trade_expert),
            "margin_mode": int(info.margin_mode),
            "currency": info.currency,
            "balance": float(info.balance),
            "equity": float(info.equity),
            "margin": float(info.margin),
            "free_margin": float(info.margin_free),
            "margin_level": float(info.margin_level) if info.margin_level else None,
            "profit": float(info.profit),
            "credit": float(info.credit),
        }

    @staticmethod
    def _symbol_info_dict(info) -> dict:
        return {
            "name": info.name,
            "base_currency": getattr(info, "currency_base", ""),
            "profit_currency": getattr(info, "currency_profit", ""),
            "trade_mode": int(info.trade_mode),
            "filling_mode": int(info.filling_mode),
            "order_mode": int(info.order_mode),
            "digits": int(info.digits),
            "digits_lots": int(getattr(info, "digits_lots", 0)),
            "point": float(info.point),
            "trade_tick_size": float(info.trade_tick_size),
            "trade_tick_value": float(info.trade_tick_value),
            "trade_tick_value_currency": getattr(info, "trade_tick_value_currency", ""),
            "volume_min": float(info.volume_min),
            "volume_max": float(info.volume_max),
            "volume_step": float(info.volume_step),
            "trade_stops_level": int(info.trade_stops_level),
            "trade_freeze_level": int(info.trade_freeze_level),
            "trade_execution": int(getattr(info, "trade_calc_mode", 0)),
            "swap_mode": int(info.swap_mode),
            "swap_long": float(info.swap_long),
            "swap_short": float(info.swap_short),
        }

    @staticmethod
    def _tick_dict(tick) -> dict:
        return {
            "bid": float(tick.bid),
            "ask": float(tick.ask),
            "last": float(tick.last),
            "volume": float(tick.volume),
            "time_msc": int(tick.time_msc),
            "flags": int(tick.flags),
        }

    @staticmethod
    def _rate_dict(rate) -> dict:
        return {
            "time": int(rate.time),
            "open": float(rate.open),
            "high": float(rate.high),
            "low": float(rate.low),
            "close": float(rate.close),
            "tick_volume": float(rate.tick_volume),
            "spread": float(rate.spread),
            "real_volume": float(rate.real_volume),
        }

    @staticmethod
    def _order_result_dict(result) -> dict:
        return {
            "retcode": int(result.retcode),
            "deal": int(result.deal) if result.deal else None,
            "order": int(result.order) if result.order else None,
            "volume": float(result.volume) if result.volume else None,
            "price": float(result.price) if result.price else None,
            "bid": float(result.bid) if result.bid else None,
            "ask": float(result.ask) if result.ask else None,
            "comment": result.comment,
            "request_id": int(result.request_id) if result.request_id else None,
            "retcode_external": int(result.retcode_external) if result.retcode_external else None,
        }

    @staticmethod
    def _position_dict(position) -> dict:
        return {
            "ticket": int(position.ticket),
            "symbol": position.symbol,
            "type": int(position.type),
            "volume": float(position.volume),
            "price_open": float(position.price_open),
            "price_current": float(position.price_current),
            "sl": float(position.sl),
            "tp": float(position.tp),
            "profit": float(position.profit),
            "swap": float(position.swap),
            "commission": float(position.commission),
            "magic": int(position.magic),
            "identifier": int(position.identifier) if position.identifier else None,
            "reason": int(position.reason),
            "time": int(position.time),
            "time_msc": int(position.time_msc),
            "time_update": int(position.time_update),
            "time_update_msc": int(position.time_update_msc),
        }

    @staticmethod
    def _order_dict(order) -> dict:
        return {
            "ticket": int(order.ticket),
            "symbol": order.symbol,
            "type": int(order.type),
            "volume": float(order.volume),
            "price_open": float(order.price_open),
            "sl": float(order.sl),
            "tp": float(order.tp),
            "magic": int(order.magic),
            "identifier": int(order.identifier) if order.identifier else None,
            "time_setup": int(order.time_setup),
            "time_setup_msc": int(order.time_setup_msc),
            "time_expiration": int(order.time_expiration),
            "type_time": int(order.type_time),
            "type_filling": int(order.type_filling),
            "state": int(order.state),
            "comment": order.comment,
            "external_id": str(order.external_id) if order.external_id else None,
        }

    @staticmethod
    def _deal_dict(deal) -> dict:
        return {
            "ticket": int(deal.ticket),
            "order": int(deal.order),
            "symbol": deal.symbol,
            "type": int(deal.type),
            "entry": int(deal.entry),
            "volume": float(deal.volume),
            "price": float(deal.price),
            "profit": float(deal.profit),
            "swap": float(deal.swap),
            "commission": float(deal.commission),
            "magic": int(deal.magic),
            "identifier": int(deal.identifier) if deal.identifier else None,
            "reason": int(deal.reason),
            "position_id": int(deal.position_id) if deal.position_id else None,
            "time": int(deal.time),
            "time_msc": int(deal.time_msc),
        }
