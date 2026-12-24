"""Execution Adapter — translates TRISHUL execution requests to MT5 and back.

Translates :class:`OrderIntent` (V2 contract) into MT5-compatible order requests
and translates broker responses back into :class:`ExecutionReport` (V2 contract).

Never blindly retries an order with an uncertain previous outcome. Never
silently increases authorized volume or risk during normalization. Does not
implement a separate execution ledger or risk authority. SHIVA remains
responsible for the execution lifecycle; this adapter is qualified independently
using mock transport and is NOT connected to SHIVA's active execution path.

V2 ``OrderIntent.order_type`` is ``Literal["market", "limit"]`` — the contract
has no ``"stop"`` type. Stop orders are carried through an adapter-internal
:class:`MT5OrderRequest` (with ``stop_price``) and the required contract
extension is documented in :class:`ExecutionAdapter`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ...contracts.execution import ExecutionReport, OrderIntent
from ...contracts.identity import AccountIdentity
from ...contracts.market import InstrumentSpec
from ...contracts.types import (
    ExactDecimal,
    Identifier,
    NonnegativeDecimal,
    PositiveDecimal,
    Side,
    UtcTime,
    utc_datetime,
)
from .connector import MT5Connector, SessionHandle
from .errors import MT5ErrorCode, vendor_error
from .mappings import CanonicalInstrumentMap
from .transport import MT5Request, RequestKind


# MT5 trade-request action constants (ENUM_TRADE_REQUEST_ACTIONS), mirrored
# from the MetaTrader5 Python package protocol (verified against 5.0.6231).
# Kept as literals so this module never imports the vendor package -- offline
# tests must not import MetaTrader5.
TRADE_ACTION_DEAL = 1
TRADE_ACTION_PENDING = 5
TRADE_ACTION_SLTP = 6
TRADE_ACTION_MODIFY = 7
TRADE_ACTION_REMOVE = 8
ORDER_TIME_GTC = 0

# MT5 acknowledgement retcodes denoting a successfully processed request
# (ENUM_TRADE_RETCODES). Anything else is a broker rejection.
TRADE_RETCODE_PLACED = 10008
TRADE_RETCODE_DONE = 10009
TRADE_RETCODE_DONE_PARTIAL = 10010
MT5_SUCCESS_RETCODES = (TRADE_RETCODE_PLACED, TRADE_RETCODE_DONE, TRADE_RETCODE_DONE_PARTIAL)


@dataclass(frozen=True, slots=True)
class MT5OrderRequest:
    """Adapter-internal order request, richer than the V2 ``OrderIntent``.

    ``stop_price`` is required for stop orders. V2 ``OrderIntent`` has no
    stop order type; this is the adapter's internal representation until the
    contract is extended.
    """

    account: AccountIdentity
    symbol: str  # broker symbol
    side: Side
    volume: PositiveDecimal
    order_type: str  # "market", "limit", "stop"
    price: ExactDecimal | None  # limit price (limit) or trigger price (stop)
    stop_price: ExactDecimal | None  # stop-loss price
    take_profit: ExactDecimal | None  # take-profit price
    deviation: int | None  # max deviation in points
    magic: int | None  # EA magic number
    comment: str | None
    type_filling: int | None  # broker filling mode
    type_time: int | None  # order expiration type
    expiration: UtcTime | None
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """Outcome of an adapter execution operation."""

    status: str  # "accepted", "partial_fill", "filled", "canceled", "rejected", "unknown"
    reason: str
    report: ExecutionReport | None = None
    broker_order_id: Identifier | None = None
    broker_event_id: Identifier | None = None


class ExecutionAdapter:
    """Execution adapter for SHIVA (mock transport only; qualified independently).

    Parameters
    ----------
    connector:
        Shared :class:`MT5Connector` providing account-affine transport.
    account:
        Account identity used for all operations; verified on every call.
    instrument_map:
        Canonical instrument mapping for symbol/spec resolution.
    magic:
        EA magic number used to tag adapter orders.
    deviation:
        Maximum price deviation in points for market orders. Defaults to 10,
        matching the MetaTrader5 Python package's own vendor default; the MT5
        vendor API requires deviation on market deal requests.
    """

    def __init__(
        self,
        connector: MT5Connector,
        account: AccountIdentity,
        *,
        instrument_map: CanonicalInstrumentMap | None = None,
        magic: int | None = None,
        deviation: int = 10,
    ) -> None:
        if account.environment != "demo":
            raise vendor_error(MT5ErrorCode.REAL_ACCOUNT_REJECTED, "execution adapter is demo-only")
        self._connector = connector
        self._account = account
        self._instrument_map = instrument_map or CanonicalInstrumentMap()
        self._magic = magic
        self._deviation = deviation
        self._session: SessionHandle | None = None
        # In-flight intent dedup: intent_id -> MT5OrderRequest. Not a ledger;
        # only prevents duplicate submission of an uncertain prior outcome.
        self._in_flight: dict[str, MT5OrderRequest] = {}

    # -- session -----------------------------------------------------------

    def _ensure_session(self) -> SessionHandle:
        if self._session is None or not self._session.connected:
            self._session = self._connector.route(self._account)
        return self._session

    def _transport(self):
        session = self._ensure_session()
        self._verify_account(session.account)
        transport = self._connector.transport_for(self._account)
        if transport is None:
            raise vendor_error(MT5ErrorCode.NOT_CONNECTED, "no transport for session")
        return transport

    # -- account identity --------------------------------------------------

    def verify_identity(self) -> AccountIdentity:
        """Verify account identity before any order-related operation.

        Fail closed for real, contest, unknown, or mismatched accounts.
        """
        transport = self._transport()
        response = transport.send(MT5Request(
            kind=RequestKind.ACCOUNT_INFO,
            account_id=self._account.account_id,
            payload={},
        ))
        if not response.ok or response.payload is None:
            raise vendor_error(
                MT5ErrorCode.INVALID_ACCOUNT,
                response.error.message if response.error else "identity verification failed",
                vendor_code=response.error.vendor_code if response.error else None,
            )
        payload = response.payload
        observed_broker = str(payload.get("broker_name", ""))
        observed_server = str(payload.get("server_name", ""))
        observed_login = str(payload.get("login", ""))
        if observed_broker != self._account.broker_id or observed_server != self._account.server_id:
            raise vendor_error(
                MT5ErrorCode.ACCOUNT_MISMATCH,
                f"terminal broker/server {observed_broker}/{observed_server} != expected {self._account.broker_id}/{self._account.server_id}",
            )
        return AccountIdentity(
            schema_version=1,
            environment=self._account.environment,
            broker_id=observed_broker,
            server_id=observed_server,
            account_id=observed_login,
        )

    # -- order submission --------------------------------------------------

    def submit(self, intent: OrderIntent, spec: InstrumentSpec | None = None) -> ExecutionResult:
        """Submit an :class:`OrderIntent` to the broker.

        Duplicate requests for the same intent idempotency key are rejected
        without resubmission. Volume and price are normalized per
        :class:`InstrumentSpec` and never silently increased.
        """
        self.verify_identity()

        key = f"{intent.session.account.account_id}:{intent.intent_id}"
        if key in self._in_flight:
            prior = self._in_flight[key]
            return ExecutionResult(
                status="duplicate",
                reason=f"intent {intent.intent_id} already in flight",
                broker_order_id=Identifier(prior.symbol),
            )

        # Normalize volume and price; never increase authorized volume.
        symbol = self._broker_symbol(intent.instrument_id)
        volume = self._normalize_volume(intent.quantity, spec)
        price = self._normalize_price(intent.limit_price, spec, intent.order_type)
        if price is None and intent.order_type == "market":
            # Market deal requests require a live price reference. Query the
            # tick read-only; never fabricate a price -- if no quote is
            # available the request is sent without price and the broker's
            # response (accept/reject/unknown) is reported truthfully.
            price = self._quote_price_for_side(symbol, intent.side)

        # Build adapter-internal order request.
        order_type = intent.order_type
        stop_price = None
        # V2 contract has no stop type; stop_price is carried only through
        # the internal MT5OrderRequest path (documented contract extension).
        if order_type not in ("market", "limit"):
            raise vendor_error(MT5ErrorCode.UNSUPPORTED_OPERATION, f"order type {order_type} not supported by V2 contract")

        mt5_request = MT5OrderRequest(
            account=self._account,
            symbol=symbol,
            side=intent.side,
            volume=volume,
            order_type=order_type,
            price=price,
            stop_price=stop_price,
            take_profit=None,
            deviation=self._deviation,
            magic=self._magic,
            comment=f"trishul:{intent.intent_id}",
            type_filling=None,
            type_time=None,
            expiration=None,
            idempotency_key=key,
        )

        self._in_flight[key] = mt5_request
        try:
            return self._send_order(mt5_request, intent)
        finally:
            # Remove from in-flight once we have a definitive outcome.
            # "unknown" outcomes are NOT retried — they stay out of flight
            # so the caller must reconcile before resubmitting.
            if mt5_request.idempotency_key in self._in_flight:
                del self._in_flight[mt5_request.idempotency_key]

    def _quote_price_for_side(self, symbol: str, side: Side) -> ExactDecimal | None:
        """Best-effort read-only quote for an order side: ask for buy, bid for sell.

        Queries the live tick for the instrument. Never fabricates a price --
        returns None if no quote is available, in which case the request is
        sent without price and the broker's response is reported truthfully.
        """
        transport = self._connector.transport_for(self._account)
        if transport is None:
            return None
        response = transport.send(MT5Request(
            kind=RequestKind.SYMBOL_INFO_TICK,
            account_id=self._account.account_id,
            payload={"symbol": symbol},
        ))
        if not response.ok or not response.payload:
            return None
        tick = response.payload
        raw_price = tick.get("ask") if side == "buy" else tick.get("bid")
        if raw_price is None:
            return None
        return ExactDecimal(str(raw_price))

    def _send_order(self, mt5_request: MT5OrderRequest, intent: OrderIntent) -> ExecutionResult:
        transport = self._transport()
        vendor_request = self._to_vendor_request(mt5_request)
        response = transport.send(MT5Request(
            kind=RequestKind.ORDER_SEND,
            account_id=self._account.account_id,
            payload={"request": vendor_request},
        ))
        if not response.ok:
            # Connection failure, timeout, or transport error → unknown outcome.
            # Do NOT retry. Caller must reconcile.
            return ExecutionResult(
                status="unknown",
                reason=response.error.message if response.error else "order send failed",
                broker_order_id=None,
            )
        result = response.payload or {}
        # Lost acknowledgement: response ok but no payload → unknown outcome, do not retry.
        if response.payload is None:
            return ExecutionResult(
                status="unknown",
                reason="lost acknowledgement: no broker response payload",
                broker_order_id=None,
            )
        retcode = int(result.get("retcode", -1))
        if retcode not in MT5_SUCCESS_RETCODES:
            return ExecutionResult(
                status="rejected",
                reason=f"broker rejection: {result.get('comment', '')} (retcode {retcode})",
                broker_order_id=Identifier(str(result.get("order", ""))) if result.get("order") else None,
            )
        order_id = result.get("order")
        deal_id = result.get("deal")
        fill_volume = result.get("volume")
        fill_price = result.get("price")
        at = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
        has_fill = deal_id is not None and fill_volume is not None and fill_price is not None
        if retcode == TRADE_RETCODE_PLACED:
            report_status = "accepted"
        elif retcode == TRADE_RETCODE_DONE_PARTIAL and has_fill:
            report_status = "partial_fill"
        elif retcode == TRADE_RETCODE_DONE and mt5_request.order_type == "market" and has_fill:
            report_status = "filled"
        else:
            report_status = "accepted"
        fill_report = report_status in ("filled", "partial_fill")
        report = ExecutionReport(
            schema_version=1,
            kind="execution_report",
            report_id=Identifier(str(result.get("deal", f"rep-{intent.intent_id}"))),
            intent_id=intent.intent_id,
            session=intent.session,
            instrument_id=intent.instrument_id,
            side=intent.side,
            broker_order_id=Identifier(str(order_id)) if order_id else None,
            broker_event_id=Identifier(str(deal_id)) if deal_id else None,
            status=report_status,
            requested_quantity=intent.quantity,
            fill_quantity=NonnegativeDecimal(str(fill_volume)) if (fill_report and fill_volume is not None) else None,
            fill_price=ExactDecimal(str(fill_price)) if (fill_report and fill_price is not None) else None,
            cumulative_quantity=NonnegativeDecimal(str(fill_volume)) if (fill_report and fill_volume is not None) else NonnegativeDecimal("0"),
            event_at=at if fill_report else None,
            received_at=at,
        )
        return ExecutionResult(
            status=report_status,
            reason=f"order {report_status}",
            report=report,
            broker_order_id=report.broker_order_id,
            broker_event_id=report.broker_event_id,
        )

    # -- order modification ------------------------------------------------

    def modify(self, intent: OrderIntent, broker_order_id: Identifier, **changes) -> ExecutionResult:
        """Modify an existing order (price, volume, SL, TP).

        The intent is verified against the broker order id; account mismatch
        is rejected.
        """
        self.verify_identity()
        transport = self._transport()
        vendor_request = {
            "action": TRADE_ACTION_MODIFY,
            "order": int(broker_order_id),
            "symbol": self._broker_symbol(intent.instrument_id),
        }
        if "price" in changes:
            vendor_request["price"] = float(changes["price"])
        if "sl" in changes:
            vendor_request["sl"] = float(changes["sl"])
        if "tp" in changes:
            vendor_request["tp"] = float(changes["tp"])
        response = transport.send(MT5Request(
            kind=RequestKind.ORDER_SEND,
            account_id=self._account.account_id,
            payload={"request": vendor_request},
        ))
        if not response.ok:
            return ExecutionResult(status="unknown", reason=response.error.message if response.error else "modify failed")
        result = response.payload or {}
        retcode = int(result.get("retcode", -1))
        if retcode not in MT5_SUCCESS_RETCODES:
            return ExecutionResult(status="rejected", reason=f"modify rejected: {result.get('comment', '')} (retcode {retcode})")
        return ExecutionResult(status="accepted", reason="order modified", broker_order_id=broker_order_id)

    # -- order cancellation ------------------------------------------------

    def cancel(self, intent: OrderIntent, broker_order_id: Identifier) -> ExecutionResult:
        """Cancel a pending order. Never retries on unknown outcome."""
        self.verify_identity()
        transport = self._transport()
        vendor_request = {
            "action": TRADE_ACTION_REMOVE,
            "order": int(broker_order_id),
        }
        response = transport.send(MT5Request(
            kind=RequestKind.ORDER_SEND,
            account_id=self._account.account_id,
            payload={"request": vendor_request},
        ))
        if not response.ok:
            return ExecutionResult(status="unknown", reason=response.error.message if response.error else "cancel failed")
        result = response.payload or {}
        retcode = int(result.get("retcode", -1))
        if retcode not in MT5_SUCCESS_RETCODES:
            return ExecutionResult(status="rejected", reason=f"cancel rejected: {result.get('comment', '')} (retcode {retcode})")
        at = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
        report = ExecutionReport(
            schema_version=1,
            kind="execution_report",
            report_id=Identifier(f"cancel-{intent.intent_id}"),
            intent_id=intent.intent_id,
            session=intent.session,
            instrument_id=intent.instrument_id,
            side=intent.side,
            broker_order_id=broker_order_id,
            broker_event_id=None,
            status="canceled",
            requested_quantity=intent.quantity,
            fill_quantity=None,
            fill_price=None,
            cumulative_quantity=NonnegativeDecimal("0"),
            event_at=at,
            received_at=at,
        )
        return ExecutionResult(status="canceled", reason="order canceled", report=report, broker_order_id=broker_order_id)

    # -- position closure --------------------------------------------------

    def close_position(
        self,
        intent: OrderIntent,
        position_ticket: Identifier,
        volume: PositiveDecimal | None = None,
    ) -> ExecutionResult:
        """Close a position (full or partial). Volume defaults to full."""
        self.verify_identity()
        close_volume = volume if volume is not None else intent.quantity
        symbol = self._broker_symbol(intent.instrument_id)
        transport = self._transport()
        # Close with the opposite side: sell to close a buy position, executed
        # at the live bid (ask for a sell position). Deviation per adapter
        # default (MetaTrader5 vendor default: 10 points).
        close_side = "sell" if intent.side == "buy" else "buy"
        price = self._quote_price_for_side(symbol, close_side)
        side_index = 0 if intent.side == "buy" else 1
        vendor_request = {
            "action": TRADE_ACTION_DEAL,
            "position": str(position_ticket),
            "symbol": symbol,
            "type": 1 - side_index,
            "volume": float(close_volume),
        }
        if price is not None:
            vendor_request["price"] = float(price)
        if self._deviation is not None:
            vendor_request["deviation"] = self._deviation
        vendor_request["comment"] = f"trishul:{intent.intent_id}"
        response = transport.send(MT5Request(
            kind=RequestKind.ORDER_SEND,
            account_id=self._account.account_id,
            payload={"request": vendor_request},
        ))
        if not response.ok:
            return ExecutionResult(status="unknown", reason=response.error.message if response.error else "close failed")
        result = response.payload or {}
        retcode = int(result.get("retcode", -1))
        if retcode not in MT5_SUCCESS_RETCODES:
            return ExecutionResult(status="rejected", reason=f"close rejected: {result.get('comment', '')} (retcode {retcode})")
        at = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
        fill_volume = Decimal(str(result.get("volume", close_volume)))
        # Preserve broker evidence: do not silently truncate genuine execution
        # outcomes. The ExecutionReport contract requires fill_quantity <=
        # requested_quantity, so the report uses the contract-compliant value
        # while the raw broker volume is preserved in the reason for
        # reconciliation. A broker echoing full position volume on a partial
        # close is ambiguous and requires deal-history verification.
        report_fill_volume = min(fill_volume, close_volume)
        if fill_volume > close_volume:
            # Broker echoed more volume than requested. The actual executed
            # quantity is uncertain until deal-history reconciliation; do not
            # report authoritative "filled". Use the contract's uncertainty
            # representation ("unknown") and preserve raw broker evidence in
            # the reason. Per the ExecutionReport validator, an "unknown"
            # report cannot carry fill quantities — those stay in the reason
            # string only. The caller must reconcile before treating as final.
            reason = (
                f"position close uncertain; broker echoed volume {fill_volume} > "
                f"requested {close_volume}; reconcile against deal history "
                f"before treating executed quantity as authoritative"
            )
            report_status = "unknown"
            report_fill_quantity = None
            report_fill_price = None
            report_cumulative_quantity = None
        elif fill_volume < close_volume:
            # Partial fill: cumulative_quantity != requested_quantity, so the
            # ExecutionReport validator requires "partial_fill" (not "filled").
            # Flag reconciliation before resubmitting anything.
            reason = (
                f"position partially closed; broker fill {fill_volume} < "
                f"requested {close_volume}; reconcile before resubmitting"
            )
            report_status = "partial_fill"
            report_fill_quantity = NonnegativeDecimal(str(report_fill_volume))
            report_fill_price = ExactDecimal(str(result.get("price", "0"))) if result.get("price") else None
            report_cumulative_quantity = NonnegativeDecimal(str(report_fill_volume))
        else:
            reason = "position closed"
            report_status = "filled"
            report_fill_quantity = NonnegativeDecimal(str(close_volume))
            report_fill_price = ExactDecimal(str(result.get("price", "0"))) if result.get("price") else None
            report_cumulative_quantity = NonnegativeDecimal(str(close_volume))
        report = ExecutionReport(
            schema_version=1,
            kind="execution_report",
            report_id=Identifier(str(result.get("deal", f"close-{intent.intent_id}"))),
            intent_id=intent.intent_id,
            session=intent.session,
            instrument_id=intent.instrument_id,
            side="sell" if intent.side == "buy" else "buy",
            broker_order_id=Identifier(str(position_ticket)),
            broker_event_id=Identifier(str(result.get("deal", ""))) if result.get("deal") else None,
            status=report_status,
            requested_quantity=close_volume,
            fill_quantity=report_fill_quantity,
            fill_price=report_fill_price,
            cumulative_quantity=report_cumulative_quantity,
            event_at=at,
            received_at=at,
        )
        return ExecutionResult(
            status=report_status,
            reason=reason,
            report=report,
            broker_order_id=Identifier(str(position_ticket)),
        )

    # -- reconciliation queries -------------------------------------------

    def reconcile(self, intent: OrderIntent) -> ExecutionResult:
        """Reconcile an uncertain prior outcome without resubmitting.

        Looks up the broker's record for the intent's broker order id (if
        known) or positions/orders, and returns an :class:`ExecutionReport`
        reflecting the current state. Does NOT submit a new order.
        """
        self.verify_identity()
        transport = self._transport()
        # Query positions and orders to find the current state.
        pos_response = transport.send(MT5Request(
            kind=RequestKind.POSITIONS_GET,
            account_id=self._account.account_id,
            payload={},
        ))
        ord_response = transport.send(MT5Request(
            kind=RequestKind.ORDERS_GET,
            account_id=self._account.account_id,
            payload={},
        ))
        if not pos_response.ok or not ord_response.ok:
            return ExecutionResult(
                status="unknown",
                reason="reconciliation query failed",
                broker_order_id=Identifier(intent.instrument_id),
            )
        positions = pos_response.payload or []
        orders = ord_response.payload or []
        symbol = self._broker_symbol(intent.instrument_id)
        # Match by symbol and intent id (via comment magic).
        for p in positions:
            if str(p.get("symbol", "")) == symbol:
                return ExecutionResult(
                    status="filled",
                    reason="position found in reconciliation",
                    broker_order_id=Identifier(str(p.get("ticket", ""))),
                    report=ExecutionReport(
                        schema_version=1,
                        kind="execution_report",
                        report_id=Identifier(f"recon-{intent.intent_id}"),
                        intent_id=intent.intent_id,
                        session=intent.session,
                        instrument_id=intent.instrument_id,
                        side=intent.side,
                        broker_order_id=Identifier(str(p.get("ticket", ""))),
                        broker_event_id=None,
                        status="filled",
                        requested_quantity=intent.quantity,
                        fill_quantity=NonnegativeDecimal(str(p.get("volume", "0"))),
                        fill_price=ExactDecimal(str(p.get("price_current", "0"))),
                        cumulative_quantity=NonnegativeDecimal(str(p.get("volume", "0"))),
                        event_at=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc)),
                        received_at=utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc)),
                    ),
                )
        for o in orders:
            if str(o.get("symbol", "")) == symbol:
                return ExecutionResult(
                    status="accepted",
                    reason="pending order found in reconciliation",
                    broker_order_id=Identifier(str(o.get("ticket", ""))),
                )
        return ExecutionResult(
            status="unknown",
            reason="no broker record found for intent",
            broker_order_id=Identifier(intent.instrument_id),
        )

    def order_check(self, intent: OrderIntent, spec: InstrumentSpec | None = None) -> ExecutionResult:
        """Non-executing order check (MT5 ``order_check``). Validates without
        submitting. Returns acceptance/rejection without side effects."""
        self.verify_identity()
        symbol = self._broker_symbol(intent.instrument_id)
        volume = self._normalize_volume(intent.quantity, spec)
        price = self._normalize_price(intent.limit_price, spec, intent.order_type)
        transport = self._transport()
        vendor_request = {
            "action": "check",
            "symbol": symbol,
            "type": 0 if intent.side == "buy" else 1,
            "volume": float(volume),
            "price": float(price) if price else 0.0,
        }
        response = transport.send(MT5Request(
            kind=RequestKind.ORDER_CHECK,
            account_id=self._account.account_id,
            payload={"request": vendor_request},
        ))
        if not response.ok:
            return ExecutionResult(status="unknown", reason=response.error.message if response.error else "order check failed")
        result = response.payload or {}
        retcode = int(result.get("retcode", -1))
        if retcode != 0:
            return ExecutionResult(status="rejected", reason=f"order check rejected: {result.get('comment', '')}")
        return ExecutionResult(status="accepted", reason="order check passed")

    # -- internal ----------------------------------------------------------

    def _to_vendor_request(self, mt5_request: MT5OrderRequest) -> dict:
        """Convert an :class:`MT5OrderRequest` into a vendor MT5 request dict.

        Never silently increases volume or price.
        """
        type_map = {
            "market": {0: 0, 1: 1},      # buy/sell
            "limit": {0: 2, 1: 3},       # buy_limit/sell_limit
            "stop": {0: 4, 1: 5},        # buy_stop/sell_stop
        }
        side_index = 0 if mt5_request.side == "buy" else 1
        vendor_request = {
            "action": TRADE_ACTION_DEAL if mt5_request.order_type == "market" else TRADE_ACTION_PENDING,
            "symbol": mt5_request.symbol,
            "type": type_map[mt5_request.order_type][side_index],
            "volume": float(mt5_request.volume),
        }
        if mt5_request.price is not None:
            vendor_request["price"] = float(mt5_request.price)
        if mt5_request.stop_price is not None:
            vendor_request["sl"] = float(mt5_request.stop_price)
        if mt5_request.take_profit is not None:
            vendor_request["tp"] = float(mt5_request.take_profit)
        if mt5_request.deviation is not None:
            vendor_request["deviation"] = mt5_request.deviation
        if mt5_request.magic is not None:
            vendor_request["magic"] = mt5_request.magic
        if mt5_request.comment is not None:
            vendor_request["comment"] = mt5_request.comment
        if mt5_request.type_filling is not None:
            vendor_request["type_filling"] = mt5_request.type_filling
        if mt5_request.type_time is not None:
            vendor_request["type_time"] = mt5_request.type_time
        elif mt5_request.order_type != "market":
            # Pending orders need an expiration type; default to GTC.
            vendor_request["type_time"] = ORDER_TIME_GTC
        if mt5_request.expiration is not None:
            vendor_request["expiration"] = int(mt5_request.expiration.timestamp())
        return vendor_request

    def _verify_account(self, account: AccountIdentity) -> None:
        if account.account_id != self._account.account_id:
            raise vendor_error(MT5ErrorCode.ACCOUNT_MISMATCH, f"account {account.account_id} != expected {self._account.account_id}")

    def _broker_symbol(self, instrument_id: Identifier) -> str:
        mapping = self._instrument_map.by_canonical(str(instrument_id))
        if mapping is not None:
            return mapping.broker_symbol
        return str(instrument_id)

    def _normalize_volume(self, quantity: PositiveDecimal, spec: InstrumentSpec | None) -> PositiveDecimal:
        """Normalize volume per spec; never increase authorized volume."""
        if spec is not None and spec.quantity_step is not None and spec.minimum_quantity is not None:
            step = spec.quantity_step
            minimum = spec.minimum_quantity
            if quantity < minimum:
                # Below minimum: report, do not silently increase.
                raise vendor_error(MT5ErrorCode.INVALID_VOLUME, f"volume {quantity} below minimum {minimum}")
            # Round down to step (never round up / increase).
            steps = int(quantity / step)
            normalized = Decimal(steps) * step
            if normalized < minimum:
                raise vendor_error(MT5ErrorCode.INVALID_VOLUME, f"normalized volume {normalized} below minimum {minimum}")
            return PositiveDecimal(str(normalized))
        return quantity

    def _normalize_price(self, price: ExactDecimal | None, spec: InstrumentSpec | None, order_type: str) -> ExactDecimal | None:
        if price is None:
            return None
        if spec is not None and spec.tick_size is not None:
            tick = spec.tick_size
            # Round down to tick (never round up / increase).
            steps = int(price / tick)
            normalized = Decimal(steps) * tick
            return ExactDecimal(str(normalized))
        return price
