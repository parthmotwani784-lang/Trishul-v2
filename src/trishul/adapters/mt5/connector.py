"""Shared MT5 Connector — connection and session management.

The connector is the shared connection-management layer for all three MT5
adapters. It owns one transport per trading account and provides account-affine
routing: a session is bound to its account and never switched between accounts
during active operations.

The transport is injectable; :class:`MockTransport` is used for offline tests
and :class:`MT5PythonApiTransport` for authorized demo qualification.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from ...contracts.identity import AccountIdentity
from ...contracts.types import Identifier, UtcTime, utc_datetime
from .errors import MT5ErrorCode, vendor_error
from .transport import HealthStatus, MT5Request, MT5Transport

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


@dataclass(frozen=True, slots=True)
class TerminalIdentity:
    terminal_id: str
    build: int | None = None
    connected: bool = False


@dataclass(frozen=True, slots=True)
class BrokerIdentity:
    broker_name: str
    server_name: str


@dataclass(frozen=True, slots=True)
class SessionHandle:
    account: AccountIdentity
    session_id: Identifier
    opened_at: UtcTime
    connected: bool


class _AccountSession:
    __slots__ = ("account", "session", "transport", "handle", "request_queue", "max_queue")

    def __init__(self, account: AccountIdentity, transport: MT5Transport, max_queue: int) -> None:
        self.account = account
        self.transport = transport
        self.handle: SessionHandle | None = None
        self.request_queue: list[MT5Request] = []
        self.max_queue = max_queue


class MT5Connector:
    """Shared connection-management layer, account-affine.

    Parameters
    ----------
    transport_factory:
        Callable that creates a fresh :class:`MT5Transport` for a given account.
        Offline tests pass a factory returning :class:`MockTransport`.
    max_queue_per_account:
        Bound on the per-account in-flight request queue.
    connect_timeout_seconds:
        Connection attempt timeout.
    health_check_interval_seconds:
        Interval between health checks.
    """

    def __init__(
        self,
        transport_factory: Callable[[AccountIdentity], MT5Transport],
        *,
        max_queue_per_account: int = 1024,
        connect_timeout_seconds: float = 10.0,
        health_check_interval_seconds: float = 30.0,
    ) -> None:
        self._factory = transport_factory
        self._max_queue = max_queue_per_account
        self._connect_timeout = connect_timeout_seconds
        self._health_interval = health_check_interval_seconds
        self._sessions: dict[str, _AccountSession] = {}
        self._terminal: TerminalIdentity | None = None
        self._broker: BrokerIdentity | None = None
        self._session_counter: int = 0

    # -- terminal / broker identity -------------------------------------

    def identify_terminal(self) -> TerminalIdentity:
        """Return terminal identity from the first connected session.

        Raises :class:`MT5Error` if no session is connected.
        """
        session = self._first_connected()
        if session is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no connected session for terminal identification")
        response = session.transport.send(
            MT5Request(kind=__import__("trishul.adapters.mt5.transport", fromlist=["RequestKind"]).RequestKind.TERMINAL_INFO, account_id=session.account.account_id, payload={})
        )
        if not response.ok or response.payload is None:
            raise vendor_error(
                MT5ErrorCode.CONNECTION_FAILED,
                response.error.message if response.error else "terminal info failed",
                vendor_code=response.error.vendor_code if response.error else None,
                vendor_message=response.error.vendor_message if response.error else None,
            )
        payload = response.payload
        self._terminal = TerminalIdentity(
            terminal_id=str(payload.get("terminal_id", "")),
            build=payload.get("build"),
            connected=bool(payload.get("connected", False)),
        )
        return self._terminal

    def identify_broker(self) -> BrokerIdentity:
        """Return broker and server identity from the first connected session."""
        session = self._first_connected()
        if session is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no connected session for broker identification")
        from .transport import RequestKind

        response = session.transport.send(
            MT5Request(kind=RequestKind.ACCOUNT_INFO, account_id=session.account.account_id, payload={})
        )
        if not response.ok or response.payload is None:
            raise vendor_error(
                MT5ErrorCode.CONNECTION_FAILED,
                response.error.message if response.error else "broker info failed",
                vendor_code=response.error.vendor_code if response.error else None,
                vendor_message=response.error.vendor_message if response.error else None,
            )
        payload = response.payload
        self._broker = BrokerIdentity(
            broker_name=str(payload.get("broker_name", "")),
            server_name=str(payload.get("server_name", "")),
        )
        return self._broker

    # -- account identity ------------------------------------------------

    def identify_account(self, credential_ref: str) -> AccountIdentity:
        """Connect to a single account and return its verified identity.

        The credential reference is opaque: it is passed to the transport and
        never logged or stored in plaintext. The returned identity carries the
        terminal/broker/server/account values observed from the MT5 API.
        """

        transport = self._factory(AccountIdentity(schema_version=1, environment="demo", broker_id="mock", server_id="mock", account_id="mock"))
        info = transport.connect(credential_ref)
        if not info.connected:
            transport.disconnect()
            raise vendor_error(MT5ErrorCode.CONNECTION_FAILED, "transport connect returned disconnected")
        account = AccountIdentity(
            schema_version=1,
            environment="demo",
            broker_id=_sanitize_identifier(info.broker_name),
            server_id=_sanitize_identifier(info.server_name),
            account_id=info.account_id,
        )
        self._session_counter += 1
        session_id = Identifier(f"sess-{info.account_id}-{self._session_counter}")
        now = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
        handle = SessionHandle(account=account, session_id=session_id, opened_at=now, connected=True)
        sess = _AccountSession(account, transport, self._max_queue)
        sess.handle = handle
        self._sessions[info.account_id] = sess
        return account

    # -- session management ----------------------------------------------

    def open_session(self, account: AccountIdentity) -> SessionHandle:
        """Open (or reuse) a session for the given account.

        Account-affine: an existing session for the same account_id is reused;
        a new transport is created only when none exists. A session for a
        *different* account is never returned.
        """
        existing = self._sessions.get(account.account_id)
        if existing is not None and existing.handle is not None and existing.transport.is_connected():
            return existing.handle
        if existing is not None:
            self._close_session_unlocked(existing)

        transport = self._factory(account)
        info = transport.connect(credential_ref="adapter-managed")
        if not info.connected:
            raise vendor_error(MT5ErrorCode.CONNECTION_FAILED, f"cannot open session for account {account.account_id}")
        self._session_counter += 1
        session_id = Identifier(f"sess-{account.account_id}-{self._session_counter}")
        now = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
        handle = SessionHandle(account=account, session_id=session_id, opened_at=now, connected=True)
        sess = _AccountSession(account, transport, self._max_queue)
        sess.handle = handle
        self._sessions[account.account_id] = sess
        return handle

    def close_session(self, account: AccountIdentity) -> None:
        """Close the session for the given account."""
        sess = self._sessions.pop(account.account_id, None)
        if sess is not None:
            self._close_session_unlocked(sess)

    def _close_session_unlocked(self, sess: _AccountSession) -> None:
        try:
            sess.transport.disconnect()
        except Exception:  # noqa: BLE001 — disconnect is best-effort
            pass
        sess.handle = None

    # -- account-affine routing ------------------------------------------

    def route(self, account: AccountIdentity) -> SessionHandle:
        """Return the session for the given account, opening one if needed.

        This is the account-affine entry point used by all adapters. A session
        is bound to its account and never switched between accounts during
        active operations.
        """
        return self.open_session(account)

    # -- connection health ------------------------------------------------

    def check_health(self, account: AccountIdentity) -> HealthStatus:
        """Return health for the given account's session without mutating state."""
        sess = self._sessions.get(account.account_id)
        if sess is None or sess.handle is None:
            return HealthStatus(connected=False)
        return sess.transport.health()

    def reconnect(self, account: AccountIdentity) -> SessionHandle:
        """Reconnect the session for the given account.

        The old transport is discarded and a fresh one created. The account
        binding is preserved.
        """
        sess = self._sessions.get(account.account_id)
        if sess is not None:
            self._close_session_unlocked(sess)
        return self.open_session(account)

    # -- internal ---------------------------------------------------------

    def _first_connected(self) -> _AccountSession | None:
        for sess in self._sessions.values():
            if sess.handle is not None and sess.transport.is_connected():
                return sess
        return None

    def session_count(self) -> int:
        return len(self._sessions)

    def connected_count(self) -> int:
        return sum(1 for s in self._sessions.values() if s.handle is not None and s.transport.is_connected())

    def transport_for(self, account: AccountIdentity) -> MT5Transport | None:
        """Return the transport for the given account's session, if connected."""
        sess = self._sessions.get(account.account_id)
        if sess is None or sess.handle is None:
            return None
        return sess.transport
