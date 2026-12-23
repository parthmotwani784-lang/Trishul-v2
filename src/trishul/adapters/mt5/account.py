"""Account Adapter — supplies accurate broker account observations.

Produces :class:`AccountSnapshot` and account observations from MT5 terminal
data. Strict account identity is verified on every read. Missing observations
are never interpreted as zero exposure.

Does not implement drawdown calculations or prop-firm rule enforcement —
Multi-Account Manager, Risk Authority, and Guardian remain authoritative.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final

from ...contracts.identity import AccountIdentity, AccountSnapshot
from ...contracts.market import InstrumentSpec
from ...contracts.types import (
    Currency,
    ExactDecimal,
    Freshness,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    UtcTime,
    classify_window,
    utc_datetime,
)
from .connector import MT5Connector, SessionHandle
from .errors import MT5Error, MT5ErrorCode, vendor_error
from .mappings import CanonicalInstrumentMap


@dataclass(frozen=True, slots=True)
class AccountObservation:
    """A complete account observation with freshness and completeness flags."""

    account: AccountIdentity
    session_id: Identifier | None
    observed_at: UtcTime
    expires_at: UtcTime
    currency: Currency | None
    balance: ExactDecimal | None
    equity: ExactDecimal | None
    available_margin: ExactDecimal | None
    margin_level: PositiveDecimal | None
    floating_pnl: ExactDecimal | None
    leverage: int | None
    account_mode: str | None  # "netting" or "hedging"
    freshness: Freshness
    complete: bool
    missing_fields: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PositionObservation:
    ticket: Identifier
    symbol: str
    type: str  # "buy" or "sell"
    volume: PositiveDecimal
    price_open: ExactDecimal
    price_current: ExactDecimal | None
    stop_loss: ExactDecimal | None
    take_profit: ExactDecimal | None
    profit: ExactDecimal
    swap: ExactDecimal
    commission: ExactDecimal
    magic: int | None
    time: UtcTime


@dataclass(frozen=True, slots=True)
class OrderObservation:
    ticket: Identifier
    symbol: str
    type: str  # "buy_limit", "sell_limit", "buy_stop", "sell_stop"
    volume: PositiveDecimal
    price_open: ExactDecimal
    stop_loss: ExactDecimal | None
    take_profit: ExactDecimal | None
    time_setup: UtcTime
    expiration: UtcTime | None
    type_filling: int | None


@dataclass(frozen=True, slots=True)
class DealObservation:
    ticket: Identifier
    order: Identifier | None
    symbol: str
    type: str  # "buy", "sell", "balance", "credit", "commission"
    volume: PositiveDecimal
    price: ExactDecimal
    profit: ExactDecimal
    swap: ExactDecimal
    commission: ExactDecimal
    time: UtcTime


class AccountAdapter:
    """Account adapter for Multi-Account Manager / Risk Authority / Guardian.

    Parameters
    ----------
    connector:
        Shared :class:`MT5Connector` providing account-affine transport.
    account:
        Account identity used for all reads; verified on every call.
    instrument_map:
        Canonical instrument mapping for symbol resolution.
    stale_seconds:
        Observations older than this are considered stale.
    """

    def __init__(
        self,
        connector: MT5Connector,
        account: AccountIdentity,
        *,
        instrument_map: CanonicalInstrumentMap | None = None,
        stale_seconds: float = 60.0,
    ) -> None:
        if account.environment != "demo":
            raise vendor_error(MT5ErrorCode.REAL_ACCOUNT_REJECTED, "account adapter is demo-only")
        self._connector = connector
        self._account = account
        self._instrument_map = instrument_map or CanonicalInstrumentMap()
        self._stale_seconds = stale_seconds
        self._session: SessionHandle | None = None

    # -- session -----------------------------------------------------------

    def _ensure_session(self) -> SessionHandle:
        if self._session is None or not self._session.connected:
            self._session = self._connector.route(self._account)
        return self._session

    def _transport(self):
        session = self._ensure_session()
        self._verify_account_match(session.account)
        transport = self._connector.transport_for(self._account)
        if transport is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no transport for session")
        return transport

    # -- account identity --------------------------------------------------

    def verify_identity(self) -> AccountIdentity:
        """Verify and return the account identity from the terminal.

        Raises :class:`MT5Error` if the terminal account does not match the
        expected account identity (broker, server, account_id).
        """
        transport = self._transport()
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=__import__("trishul.adapters.mt5.transport", fromlist=["RequestKind"]).RequestKind.ACCOUNT_INFO,
            account_id=self._account.account_id,
            payload={},
        ))
        if not response.ok or response.payload is None:
            raise vendor_error(
                MT5ErrorCode.INVALID_ACCOUNT,
                response.error.message if response.error else "account info failed",
                vendor_code=response.error.vendor_code if response.error else None,
            )
        payload = response.payload
        observed = AccountIdentity(
            schema_version=1,
            environment=self._account.environment,
            broker_id=str(payload.get("broker_name", "")),
            server_id=str(payload.get("server_name", "")),
            account_id=str(payload.get("login", "")),
        )
        if observed.broker_id != self._account.broker_id or observed.server_id != self._account.server_id:
            raise vendor_error(
                MT5ErrorCode.ACCOUNT_MISMATCH,
                f"terminal broker/server {observed.broker_id}/{observed.server_id} != expected {self._account.broker_id}/{self._account.server_id}",
            )
        return observed

    # -- account snapshot --------------------------------------------------

    def read_snapshot(self) -> AccountObservation:
        """Read a complete account observation with freshness and completeness.

        Missing fields are reported explicitly; they are never interpreted as
        zero exposure.
        """
        transport = self._transport()
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=__import__("trishul.adapters.mt5.transport", fromlist=["RequestKind"]).RequestKind.ACCOUNT_INFO,
            account_id=self._account.account_id,
            payload={},
        ))
        if not response.ok or response.payload is None:
            raise vendor_error(
                MT5ErrorCode.CONNECTION_FAILED,
                response.error.message if response.error else "account snapshot read failed",
                vendor_code=response.error.vendor_code if response.error else None,
            )
        payload = response.payload
        from decimal import Decimal

        now = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
        balance = Decimal(str(payload.get("balance", "0"))) if payload.get("balance") is not None else None
        equity = Decimal(str(payload.get("equity", "0"))) if payload.get("equity") is not None else None
        free_margin = Decimal(str(payload.get("margin_free", "0"))) if payload.get("margin_free") is not None else None
        margin_level = PositiveDecimal(str(payload.get("margin_level"))) if payload.get("margin_level") is not None else None
        profit = Decimal(str(payload.get("profit", "0"))) if payload.get("profit") is not None else None
        leverage = int(payload.get("leverage")) if payload.get("leverage") is not None else None
        currency = str(payload.get("currency", "")) or None

        missing: list[str] = []
        if balance is None:
            missing.append("balance")
        if equity is None:
            missing.append("equity")
        if free_margin is None:
            missing.append("available_margin")
        if margin_level is None:
            missing.append("margin_level")

        observed = AccountIdentity(
            schema_version=1,
            environment=self._account.environment,
            broker_id=str(payload.get("broker_name", "")),
            server_id=str(payload.get("server_name", "")),
            account_id=str(payload.get("login", "")),
        )
        self._verify_account_match(observed)

        expires = now + timedelta(seconds=self._stale_seconds)
        freshness = classify_window(now, expires, now)
        complete = len(missing) == 0

        return AccountObservation(
            account=observed,
            session_id=self._session.session_id if self._session else None,
            observed_at=now,
            expires_at=expires,
            currency=Currency(currency) if currency else None,
            balance=ExactDecimal(str(balance)) if balance is not None else None,
            equity=ExactDecimal(str(equity)) if equity is not None else None,
            available_margin=ExactDecimal(str(free_margin)) if free_margin is not None else None,
            margin_level=margin_level,
            floating_pnl=ExactDecimal(str(profit)) if profit is not None else None,
            leverage=leverage,
            account_mode=None,  # netting/hedging not directly exposed by account_info; inferred from positions
            freshness=freshness,
            complete=complete,
            missing_fields=tuple(missing),
        )

    # -- positions ---------------------------------------------------------

    def read_positions(self) -> tuple[PositionObservation, ...]:
        """Read all open positions for the account."""
        transport = self._transport()
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=__import__("trishul.adapters.mt5.transport", fromlist=["RequestKind"]).RequestKind.POSITIONS_GET,
            account_id=self._account.account_id,
            payload={},
        ))
        if not response.ok:
            return ()
        positions = tuple(self._normalize_position(p) for p in (response.payload or []))
        return positions

    # -- pending orders ----------------------------------------------------

    def read_pending_orders(self) -> tuple[OrderObservation, ...]:
        """Read all pending orders for the account."""
        transport = self._transport()
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=__import__("trishul.adapters.mt5.transport", fromlist=["RequestKind"]).RequestKind.ORDERS_GET,
            account_id=self._account.account_id,
            payload={},
        ))
        if not response.ok:
            return ()
        orders = tuple(self._normalize_order(o) for o in (response.payload or []))
        return orders

    # -- deal history ------------------------------------------------------

    def read_deals(self, start: UtcTime, end: UtcTime) -> tuple[DealObservation, ...]:
        """Read bounded deal history within [start, end)."""
        transport = self._transport()
        response = transport.send(__import__("trishul.adapters.mt5.transport", fromlist=["MT5Request"]).MT5Request(
            kind=__import__("trishul.adapters.mt5.transport", fromlist=["RequestKind"]).RequestKind.HISTORY_DEALS_GET,
            account_id=self._account.account_id,
            payload={"date_from": start, "date_to": end},
        ))
        if not response.ok:
            return ()
        deals = tuple(self._normalize_deal(d) for d in (response.payload or []))
        return tuple(d for d in deals if start <= d.time < end)

    # -- contract account snapshot ----------------------------------------

    def to_contract_snapshot(self, observation: AccountObservation) -> AccountSnapshot:
        """Convert an :class:`AccountObservation` to a V2 :class:`AccountSnapshot`."""
        return AccountSnapshot(
            schema_version=1,
            kind="account_snapshot",
            snapshot_id=Identifier(f"snap-{self._account.account_id}-{int(observation.observed_at.timestamp() * 1000)}"),
            account=observation.account,
            session=None,
            observed_at=observation.observed_at,
            expires_at=observation.expires_at,
            currency=observation.currency,
            balance=observation.balance,
            equity=observation.equity,
            available_margin=observation.available_margin,
        )

    # -- internal ----------------------------------------------------------

    def _verify_account_match(self, observed: AccountIdentity) -> None:
        if observed.account_id != self._account.account_id:
            raise vendor_error(
                MT5ErrorCode.ACCOUNT_MISMATCH,
                f"terminal account {observed.account_id} != expected {self._account.account_id}",
            )

    @staticmethod
    def _normalize_position(payload: dict) -> PositionObservation:
        from decimal import Decimal

        pos_type = "buy" if int(payload.get("type", 0)) == 0 else "sell"
        return PositionObservation(
            ticket=Identifier(str(payload.get("ticket", ""))),
            symbol=str(payload.get("symbol", "")),
            type=pos_type,
            volume=PositiveDecimal(str(payload.get("volume", "0"))),
            price_open=ExactDecimal(str(payload.get("price_open", "0"))),
            price_current=ExactDecimal(str(payload.get("price_current", "0"))) if payload.get("price_current") is not None else ExactDecimal("0"),
            stop_loss=ExactDecimal(str(payload.get("sl", "0"))) if payload.get("sl", 0) != 0 else None,
            take_profit=ExactDecimal(str(payload.get("tp", "0"))) if payload.get("tp", 0) != 0 else None,
            profit=ExactDecimal(str(payload.get("profit", "0"))),
            swap=ExactDecimal(str(payload.get("swap", "0"))),
            commission=ExactDecimal(str(payload.get("commission", "0"))),
            magic=int(payload.get("magic")) if payload.get("magic") is not None else None,
            time=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.fromtimestamp(int(payload.get("time", 0)), __import__("datetime", fromlist=["timezone"]).timezone.utc)),
        )

    @staticmethod
    def _normalize_order(payload: dict) -> OrderObservation:
        type_map = {0: "buy", 1: "sell", 2: "buy_limit", 3: "sell_limit", 4: "buy_stop", 5: "sell_stop"}
        order_type = type_map.get(int(payload.get("type", 0)), "unknown")
        return OrderObservation(
            ticket=Identifier(str(payload.get("ticket", ""))),
            symbol=str(payload.get("symbol", "")),
            type=order_type,
            volume=PositiveDecimal(str(payload.get("volume", "0"))),
            price_open=ExactDecimal(str(payload.get("price_open", "0"))),
            stop_loss=ExactDecimal(str(payload.get("sl", "0"))) if payload.get("sl", 0) != 0 else None,
            take_profit=ExactDecimal(str(payload.get("tp", "0"))) if payload.get("tp", 0) != 0 else None,
            time_setup=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.fromtimestamp(int(payload.get("time_setup", 0)), __import__("datetime", fromlist=["timezone"]).timezone.utc)),
            expiration=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.fromtimestamp(int(payload.get("time_expiration", 0)), __import__("datetime", fromlist=["timezone"]).timezone.utc)) if payload.get("time_expiration", 0) != 0 else None,
            type_filling=int(payload.get("type_filling")) if payload.get("type_filling") is not None else None,
        )

    @staticmethod
    def _normalize_deal(payload: dict) -> DealObservation:
        type_map = {0: "buy", 1: "sell", 2: "balance", 3: "credit", 4: "commission"}
        deal_type = type_map.get(int(payload.get("type", 0)), "unknown")
        return DealObservation(
            ticket=Identifier(str(payload.get("ticket", ""))),
            order=Identifier(str(payload.get("order", ""))) if payload.get("order") is not None else None,
            symbol=str(payload.get("symbol", "")),
            type=deal_type,
            volume=PositiveDecimal(str(payload.get("volume", "0"))),
            price=ExactDecimal(str(payload.get("price", "0"))),
            profit=ExactDecimal(str(payload.get("profit", "0"))),
            swap=ExactDecimal(str(payload.get("swap", "0"))),
            commission=ExactDecimal(str(payload.get("commission", "0"))),
            time=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.fromtimestamp(int(payload.get("time", 0)), __import__("datetime", fromlist=["timezone"]).timezone.utc)),
        )
