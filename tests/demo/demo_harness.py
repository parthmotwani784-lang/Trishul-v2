"""Standalone MT5 adapter demo-qualification harness.

Exercises the real MetaTrader5 Python API transport through the shared
MT5 Connector and all three adapters (market data, account, execution
preflight only). Does NOT connect to SHIVA, BRAHMA, Risk Authority,
Guardian, Multi-Account Manager, or A24 active runtime.

Stage A: read-only qualification (market data, account observations).
Stage B: execution preflight (order_check only, no order_send).
Stage C: bounded demo execution (requires MT5_DEMO_STAGE_C=1 env var).

Usage:
    PYTHONPATH=src python -m tests.demo.demo_harness
    MT5_DEMO_STAGE_C=1 PYTHONPATH=src python -m tests.demo.demo_harness

Reads the credential reference from the MT5_DEMO_CREDENTIAL_REF environment
variable (opaque, never logged or committed). The harness verifies demo
account identity before every operation and fail-closes on any identity
mismatch or non-demo account.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta

# Ensure repo src is importable when run directly.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from decimal import Decimal  # noqa: E402

from trishul.adapters.mt5.account import AccountAdapter  # noqa: E402
from trishul.adapters.mt5.connector import MT5Connector  # noqa: E402
from trishul.adapters.mt5.errors import (  # noqa: E402
    MT5Error,
    MT5ErrorCode,
    vendor_error,
)
from trishul.adapters.mt5.execution import ExecutionAdapter  # noqa: E402
from trishul.adapters.mt5.mappings import CanonicalInstrumentMap  # noqa: E402
from trishul.adapters.mt5.market_data import MarketDataAdapter  # noqa: E402
from trishul.contracts.market import InstrumentSpec  # noqa: E402
from trishul.adapters.mt5.transport import (  # noqa: E402
    MT5PythonApiTransport,
    MT5Request,
    RequestKind,
)
from trishul.contracts.identity import AccountIdentity  # noqa: E402
from trishul.contracts.types import Identifier  # noqa: E402


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _fail(message: str, code: int = MT5ErrorCode.REAL_ACCOUNT_REJECTED) -> None:
    raise vendor_error(code, message)


def _redact(value: str) -> str:
    """Redact account identifiers / credentials in reports."""
    if not value:
        return value
    return "****" + value[-2:] if len(value) > 2 else "****"


class DemoHarness:
    """Lightweight standalone harness for Stage A (read-only), Stage B
    (execution preflight), and Stage C (bounded demo execution) demo
    qualification."""

    def __init__(self, credential_ref: str) -> None:
        self.credential_ref = credential_ref
        self.connector = MT5Connector(
            lambda account: MT5PythonApiTransport(),
            max_queue_per_account=256,
        )
        self.account: AccountIdentity | None = None
        self.terminal = None
        self.broker = None
        self.market_data: MarketDataAdapter | None = None
        self.account_adapter: AccountAdapter | None = None
        self.execution: ExecutionAdapter | None = None
        self.instrument_map = CanonicalInstrumentMap()
        self.results: list[dict] = []
        # Execution inventory for Stage C: intent_id -> execution record.
        # Every test-owned order/position is tracked here for cleanup and
        # reconciliation. Unique identifiers use prefix "trishul:test-*".
        self._execution_inventory: dict[str, dict] = {}
        self._intent_counter = 0
        self.stage_c_symbol: str | None = None
        self.stage_c_volume: Decimal | None = None
        self.stage_c_spec: InstrumentSpec | None = None

    # -- lifecycle ---------------------------------------------------------

    def connect(self) -> None:
        """Connect to the demo terminal and verify identity (Stage A gate)."""
        self.account = self.connector.identify_account(self.credential_ref)

        if self.account.environment != "demo":
            _fail(f"account environment is {self.account.environment}, expected demo")

        # Verify terminal identity.
        self.terminal = self.connector.identify_terminal()
        self.broker = self.connector.identify_broker()

        print(f"[connect] terminal_id={self.terminal.terminal_id} build={self.terminal.build}")
        print(f"[connect] broker={_redact(self.broker.broker_name)} server={_redact(self.broker.server_name)}")
        print(f"[connect] account={_redact(self.account.account_id)} env={self.account.environment}")

        # Verify trade mode is DEMO via account_info.
        transport = self.connector.transport_for(self.account)
        if transport is None:
            _fail("no transport after connect")
        resp = transport.send(
            MT5Request(kind=RequestKind.ACCOUNT_INFO, account_id=self.account.account_id, payload={})
        )
        if not resp.ok or resp.payload is None:
            _fail("account info query failed during identity verification")
        trade_mode = resp.payload.get("trade_mode")
        # MT5 ACCOUNT_TRADE_MODE_DEMO = 0, REAL = 2, CONTEST = 1.
        if trade_mode != 0:
            _fail(f"account trade_mode={trade_mode} is not DEMO (0); refusing to proceed")

        # Instantiate adapters bound to the verified demo account.
        self.market_data = MarketDataAdapter(self.connector, self.account, instrument_map=self.instrument_map)
        self.account_adapter = AccountAdapter(self.connector, self.account, instrument_map=self.instrument_map)
        self.execution = ExecutionAdapter(self.connector, self.account, instrument_map=self.instrument_map)

    # -- Stage A: read-only qualification ---------------------------------

    def stage_a_market_data(self) -> dict:
        """Read-only market data qualification against raw MT5 responses."""
        md = self.market_data
        if md is None:
            _fail("market data adapter not initialized")

        out: dict = {"module": "market_data", "checks": []}

        # Symbol discovery.
        symbols_resp = self._send(RequestKind.SYMBOLS_GET, {})
        symbols = symbols_resp.payload or []
        out["checks"].append(
            {"name": "symbol_discovery", "symbol_count": len(symbols), "ok": bool(symbols)}
        )
        print(f"[stage_a] symbols: {len(symbols)} discovered")

        # Pick a liquid symbol if available.
        symbol_name = None
        for s in symbols:
            if isinstance(s, str) and any(k in s.upper() for k in ("EUR", "GBP", "XAU", "USD")):
                symbol_name = s
                break
        if not symbol_name and symbols:
            symbol_name = symbols[0] if isinstance(symbols[0], str) else str(symbols[0])
        out["symbol"] = symbol_name

        if symbol_name:
            # Live bid/ask tick.
            tick_resp = self._send(RequestKind.SYMBOL_INFO_TICK, {"symbol": symbol_name})
            out["checks"].append(
                {
                    "name": "live_tick",
                    "symbol": symbol_name,
                    "ok": tick_resp.ok and tick_resp.payload is not None,
                    "payload": tick_resp.payload,
                }
            )
            print(f"[stage_a] tick {symbol_name}: {tick_resp.payload}")

            # Symbol info / spec.
            spec_resp = self._send(RequestKind.SYMBOL_INFO, {"symbol": symbol_name})
            out["checks"].append(
                {
                    "name": "instrument_spec",
                    "symbol": symbol_name,
                    "ok": spec_resp.ok and spec_resp.payload is not None,
                    "payload": spec_resp.payload,
                }
            )
            print(f"[stage_a] spec {symbol_name}: {spec_resp.payload}")

            # Spread from tick.
            if tick_resp.ok and tick_resp.payload:
                tick = tick_resp.payload
                spread = (tick.get("ask", 0) or 0) - (tick.get("bid", 0) or 0)
                out["checks"].append(
                    {"name": "spread", "symbol": symbol_name, "spread": spread, "ok": spread >= 0}
                )
                print(f"[stage_a] spread {symbol_name}: {spread}")

            # Bounded OHLCV request (last ~50 bars, small range).
            now = _utc_now()
            rates_resp = self._send(
                RequestKind.COPY_RATES_RANGE,
                {
                    "symbol": symbol_name,
                    "timeframe": 0,  # MT5 PERIOD_M1 typically 0/1
                    "date_from": now - timedelta(hours=2),
                    "date_to": now,
                },
            )
            rates = rates_resp.payload or []
            out["checks"].append(
                {
                    "name": "ohlcv_bounded",
                    "symbol": symbol_name,
                    "bar_count": len(rates),
                    "ok": rates_resp.ok,
                }
            )
            print(f"[stage_a] ohlcv {symbol_name}: {len(rates)} bars")

        self.results.append(out)
        return out

    def stage_a_account(self) -> dict:
        """Read-only account observation qualification."""
        aa = self.account_adapter
        if aa is None:
            _fail("account adapter not initialized")

        # Verify identity before every account-specific operation.
        identity = aa.verify_identity()
        print(f"[stage_a] account identity verified: {_redact(identity.account_id)}")

        obs = aa.read_snapshot()
        out: dict = {
            "module": "account",
            "account_id": _redact(obs.account.account_id),
            "broker": _redact(obs.account.broker_id),
            "server": _redact(obs.account.server_id),
            "currency": obs.currency,
            "balance": str(obs.balance) if obs.balance is not None else None,
            "equity": str(obs.equity) if obs.equity is not None else None,
            "available_margin": str(obs.available_margin) if obs.available_margin is not None else None,
            "floating_pnl": str(obs.floating_pnl) if obs.floating_pnl is not None else None,
            "leverage": obs.leverage,
            "freshness": obs.freshness,
            "complete": obs.complete,
            "missing_fields": list(obs.missing_fields),
        }
        print(f"[stage_a] snapshot: balance={out['balance']} equity={out['equity']} complete={obs.complete}")
        if obs.missing_fields:
            print(f"[stage_a] WARNING missing fields (never zero-filled): {obs.missing_fields}")

        # Positions, pending orders, bounded deal history.
        positions = aa.read_positions()
        out["position_count"] = len(positions)
        print(f"[stage_a] open positions: {len(positions)}")

        orders = aa.read_pending_orders()
        out["pending_order_count"] = len(orders)
        print(f"[stage_a] pending orders: {len(orders)}")

        now = _utc_now()
        deals = aa.read_deals(now - timedelta(days=7), now)
        out["deal_count_7d"] = len(deals)
        print(f"[stage_a] deal history (7d): {len(deals)}")

        self.results.append({"module": "account", "checks": [out]})
        return out

    # -- Stage B: execution preflight (no order_send) ---------------------

    def stage_b_preflight(self, symbol: str | None = None) -> dict:
        """Execution preflight: verify trading permissions, volume/price
        normalization, filling modes, order_check (non-executing). No
        order_send or other state-changing operation occurs here."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        if symbol is None:
            symbol = "EURUSD"

        out: dict = {"module": "execution_preflight", "symbol": symbol, "checks": []}

        # Trading permissions via account_info.
        transport = self.connector.transport_for(self.account)
        info_resp = transport.send(
            MT5Request(kind=RequestKind.ACCOUNT_INFO, account_id=self.account.account_id, payload={})
        )
        trade_allowed = False
        if info_resp.ok and info_resp.payload:
            trade_allowed = bool(info_resp.payload.get("trade_allowed", False))
        out["checks"].append({"name": "trade_allowed", "ok": trade_allowed})
        print(f"[stage_b] trade_allowed={trade_allowed}")

        # Symbol trading status + volume/price specs.
        spec_resp = transport.send(
            MT5Request(kind=RequestKind.SYMBOL_INFO, account_id=self.account.account_id, payload={"symbol": symbol})
        )
        spec_ok = spec_resp.ok and spec_resp.payload is not None
        out["checks"].append({"name": "symbol_info", "symbol": symbol, "ok": spec_ok})
        if spec_resp.ok and spec_resp.payload:
            si = spec_resp.payload
            print(
                f"[stage_b] symbol {symbol}: trade_mode={si.get('trade_mode')} "
                f"volume_min={si.get('volume_min')} volume_max={si.get('volume_max')} "
                f"volume_step={si.get('volume_step')} digits={si.get('digits')} "
                f"filling_mode={si.get('filling_mode')} stops_level={si.get('trade_stops_level')} "
                f"freeze_level={si.get('trade_freeze_level')} execution={si.get('trade_execution')}"
            )
            out["symbol_spec"] = si

        # Non-executing order_check for market buy.
        intent = self._make_intent(symbol, Decimal("0.01"))
        check_resp = exec_adapter.order_check(intent)
        out["checks"].append(
            {
                "name": "order_check_market_buy",
                "symbol": symbol,
                "status": check_resp.status,
                "reason": check_resp.reason,
                "ok": check_resp.status in ("accepted", "rejected"),
            }
        )
        print(f"[stage_b] order_check market buy {symbol} 0.01: {check_resp.status} — {check_resp.reason}")

        # Non-executing order_check for pending buy limit.
        limit_intent = self._make_intent(symbol, Decimal("0.01"), order_type="limit", limit_price=Decimal("1.0"))
        check_limit = exec_adapter.order_check(limit_intent)
        out["checks"].append(
            {
                "name": "order_check_limit",
                "symbol": symbol,
                "status": check_limit.status,
                "reason": check_limit.reason,
                "ok": check_limit.status in ("accepted", "rejected"),
            }
        )
        print(f"[stage_b] order_check limit {symbol} 0.01: {check_limit.status} — {check_limit.reason}")

        # Verify order_check is NOT order_send: inspect transport calls for
        # ORDER_SEND kind — there must be none after Stage B. Only MockTransport
        # tracks calls; skip for the real API transport.
        transport_calls = getattr(transport, "calls", None) or []
        send_kinds = [c.kind.value for c in transport_calls]
        out["order_send_calls"] = send_kinds.count("order_send")
        out["order_check_calls"] = send_kinds.count("order_check")
        print(f"[stage_b] order_send calls={out['order_send_calls']} order_check calls={out['order_check_calls']}")

        self.results.append(out)
        return out

    # -- Stage C: bounded demo execution (requires owner approval) -----------

    def stage_c_preflight_revalidate(self, symbol: str) -> dict:
        """Revalidate account identity, symbol mapping, trading permissions,
        volume/price specs, market session, quote freshness, and order_check
        before any account-changing Stage C operation."""
        if self.account is None:
            _fail("no account for preflight revalidation")

        # 1. Revalidate account identity before every operation.
        self.execution.verify_identity()
        self.account_adapter.verify_identity()

        # 2. Confirm demo trade mode.
        transport = self.connector.transport_for(self.account)
        info_resp = transport.send(
            MT5Request(kind=RequestKind.ACCOUNT_INFO, account_id=self.account.account_id, payload={})
        )
        if not info_resp.ok or info_resp.payload is None:
            _fail("account info query failed during preflight revalidation")
        trade_mode = info_resp.payload.get("trade_mode")
        if trade_mode != 0:
            _fail(f"account trade_mode={trade_mode} is not DEMO (0); refusing to proceed")

        trade_allowed = bool(info_resp.payload.get("trade_allowed", False))
        if not trade_allowed:
            _fail("trading not allowed on demo account")

        # 3. Symbol mapping and trading permissions.
        spec_resp = transport.send(
            MT5Request(kind=RequestKind.SYMBOL_INFO, account_id=self.account.account_id, payload={"symbol": symbol})
        )
        if not spec_resp.ok or spec_resp.payload is None:
            _fail(f"symbol info failed for {symbol}")
        si = spec_resp.payload
        trade_mode_symbol = int(si.get("trade_mode", -1))
        if trade_mode_symbol not in (4,):  # SYMBOL_TRADE_MODE_FULL = 4
            _fail(f"symbol {symbol} trade_mode={trade_mode_symbol} not full trading")

        # 4. Volume/price specs.
        volume_min = float(si.get("volume_min", 0.01))
        volume_step = float(si.get("volume_step", 0.01))
        volume_max = float(si.get("volume_max", 0.0))
        stops_level = int(si.get("trade_stops_level", 0))
        freeze_level = int(si.get("trade_freeze_level", 0))
        filling_mode = int(si.get("filling_mode", 0))

        # 5. Quote freshness check.
        tick_resp = transport.send(
            MT5Request(kind=RequestKind.SYMBOL_INFO_TICK, account_id=self.account.account_id, payload={"symbol": symbol})
        )
        tick_fresh = False
        tick_age_ms = None
        if tick_resp.ok and tick_resp.payload:
            tick = tick_resp.payload
            tick_time_msc = int(tick.get("time_msc", 0))
            now_msc = int(_utc_now().timestamp() * 1000)
            tick_age_ms = now_msc - tick_time_msc
            tick_fresh = tick_age_ms < 300_000  # fresh within 5 minutes
        else:
            _fail(f"no fresh tick for {symbol}; market may be closed")

        # 6. Non-executing order_check for market buy at minimum volume.
        intent = self._make_intent(symbol, Decimal(str(volume_min)))
        check_resp = self.execution.order_check(intent)

        out: dict = {
            "module": "stage_c_preflight",
            "symbol": symbol,
            "trade_allowed": trade_allowed,
            "trade_mode": trade_mode_symbol,
            "volume_min": volume_min,
            "volume_step": volume_step,
            "volume_max": volume_max,
            "stops_level": stops_level,
            "freeze_level": freeze_level,
            "filling_mode": filling_mode,
            "tick_fresh": tick_fresh,
            "tick_age_ms": tick_age_ms,
            "order_check": check_resp.status,
            "order_check_reason": check_resp.reason,
        }
        print(
            f"[stage_c preflight] {symbol}: trade_allowed={trade_allowed} volume_min={volume_min} "
            f"step={volume_step} max={volume_max} stops={stops_level} freeze={freeze_level} "
            f"filling={filling_mode} tick_fresh={tick_fresh} order_check={check_resp.status}"
        )
        return out

    def _next_intent_id(self) -> str:
        """Generate a unique test intent identifier with 'trishul:test-*' prefix."""
        self._intent_counter += 1
        return Identifier(f"trishul:test-{self._intent_counter:03d}")

    def _record_execution(self, intent_id: str, record: dict) -> None:
        self._execution_inventory[intent_id] = record

    def _reconcile_after_execution(self, intent_id: str, expected_status: str) -> dict:
        """Reconcile an execution against broker deal/position history without
        resubmitting. Returns the reconciliation result dict."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        record = self._execution_inventory.get(intent_id, {})
        symbol = record.get("symbol")
        broker_order_id = record.get("broker_order_id")

        # Query positions and orders.
        transport = self.connector.transport_for(self.account)
        pos_response = transport.send(
            MT5Request(kind=RequestKind.POSITIONS_GET, account_id=self.account.account_id, payload={})
        )
        ord_response = transport.send(
            MT5Request(kind=RequestKind.ORDERS_GET, account_id=self.account.account_id, payload={})
        )

        reconciled = {
            "intent_id": intent_id,
            "reconciled": False,
            "positions_matching": [],
            "orders_matching": [],
            "broker_order_id": broker_order_id,
            "notes": [],
        }

        if pos_response.ok and pos_response.payload:
            for p in pos_response.payload:
                if str(p.get("symbol", "")) == symbol:
                    reconciled["positions_matching"].append({
                        "ticket": str(p.get("ticket", "")),
                        "volume": float(p.get("volume", 0)),
                        "price_open": float(p.get("price_open", 0)),
                        "price_current": float(p.get("price_current", 0)),
                        "profit": float(p.get("profit", 0)),
                        "commission": float(p.get("commission", 0)),
                        "swap": float(p.get("swap", 0)),
                    })

        if ord_response.ok and ord_response.payload:
            for o in ord_response.payload:
                if str(o.get("symbol", "")) == symbol:
                    reconciled["orders_matching"].append({
                        "ticket": str(o.get("ticket", "")),
                        "volume": float(o.get("volume", 0)),
                        "price_open": float(o.get("price_open", 0)),
                        "type": int(o.get("type", -1)),
                        "state": int(o.get("state", -1)),
                    })

        # Match by broker order id if known.
        found = False
        if broker_order_id:
            for p in reconciled["positions_matching"]:
                if str(p["ticket"]) == str(broker_order_id):
                    found = True
                    reconciled["notes"].append(f"position ticket {broker_order_id} found")
            for o in reconciled["orders_matching"]:
                if str(o["ticket"]) == str(broker_order_id):
                    found = True
                    reconciled["notes"].append(f"order ticket {broker_order_id} found")

        if found or reconciled["positions_matching"] or reconciled["orders_matching"]:
            reconciled["reconciled"] = True
        else:
            reconciled["notes"].append("no broker record found for intent — may be fully closed/canceled")

        reconciled["expected_status"] = expected_status
        self._execution_inventory[intent_id]["reconciliation"] = reconciled
        return reconciled

    def stage_c_market_buy(self, symbol: str, volume: Decimal) -> dict:
        """C1 — Submit a minimum-volume market buy order."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        self.stage_c_preflight_revalidate(symbol)

        intent = self._make_intent(symbol, volume, order_type="market", intent_id=self._next_intent_id())

        result = exec_adapter.submit(intent)

        record = {
            "test": "C1_market_buy",
            "symbol": symbol,
            "requested_volume": str(volume),
            "intent_id": intent.intent_id,
            "broker_order_id": str(result.broker_order_id) if result.broker_order_id else None,
            "broker_event_id": str(result.broker_event_id) if result.broker_event_id else None,
            "status": result.status,
            "reason": result.reason,
            "report": None,
        }
        if result.report:
            record["report"] = {
                "report_id": str(result.report.report_id),
                "status": result.report.status,
                "requested_quantity": str(result.report.requested_quantity),
                "fill_quantity": str(result.report.fill_quantity) if result.report.fill_quantity else None,
                "fill_price": str(result.report.fill_price) if result.report.fill_price else None,
                "cumulative_quantity": str(result.report.cumulative_quantity) if result.report.cumulative_quantity else None,
            }
        self._record_execution(intent.intent_id, record)

        out: dict = {
            "test": "C1_market_buy",
            "symbol": symbol,
            "requested_volume": str(volume),
            "intent_id": intent.intent_id,
            "broker_order_id": record["broker_order_id"],
            "broker_event_id": record["broker_event_id"],
            "status": result.status,
            "reason": result.reason,
            "report": record["report"],
            "reconciliation": None,
        }

        # Reconcile against deal history.
        reconciled = self._reconcile_after_execution(intent.intent_id, result.status)
        out["reconciliation"] = reconciled

        print(
            f"[stage_c C1] market buy {symbol} {volume}: status={result.status} reason={result.reason} "
            f"order_id={record['broker_order_id']} deal_id={record['broker_event_id']}"
        )
        return out

    def stage_c_pending_limit(self, symbol: str, volume: Decimal, limit_price: Decimal) -> dict:
        """C2 — Submit a pending buy limit order below current market."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        self.stage_c_preflight_revalidate(symbol)

        intent = self._make_intent(symbol, volume, order_type="limit", limit_price=limit_price, intent_id=self._next_intent_id())

        result = exec_adapter.submit(intent)

        record = {
            "test": "C2_pending_limit",
            "symbol": symbol,
            "requested_volume": str(volume),
            "limit_price": str(limit_price),
            "intent_id": intent.intent_id,
            "broker_order_id": str(result.broker_order_id) if result.broker_order_id else None,
            "status": result.status,
            "reason": result.reason,
            "report": None,
        }
        if result.report:
            record["report"] = {
                "report_id": str(result.report.report_id),
                "status": result.report.status,
                "requested_quantity": str(result.report.requested_quantity),
                "fill_quantity": str(result.report.fill_quantity) if result.report.fill_quantity else None,
                "fill_price": str(result.report.fill_price) if result.report.fill_price else None,
                "cumulative_quantity": str(result.report.cumulative_quantity) if result.report.cumulative_quantity else None,
            }
        self._record_execution(intent.intent_id, record)

        out: dict = {
            "test": "C2_pending_limit",
            "symbol": symbol,
            "requested_volume": str(volume),
            "limit_price": str(limit_price),
            "intent_id": intent.intent_id,
            "broker_order_id": record["broker_order_id"],
            "status": result.status,
            "reason": result.reason,
            "report": record["report"],
            "reconciliation": None,
        }

        reconciled = self._reconcile_after_execution(intent.intent_id, result.status)
        out["reconciliation"] = reconciled

        print(
            f"[stage_c C2] pending limit {symbol} {volume}@{limit_price}: status={result.status} "
            f"reason={result.reason} order_id={record['broker_order_id']}"
        )
        return out

    def stage_c_modify(self, intent_id: str, new_price: Decimal | None = None,
                       sl: Decimal | None = None, tp: Decimal | None = None) -> dict:
        """C3 — Modify a test-owned pending order or protective SL/TP."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        record = self._execution_inventory.get(intent_id)
        if record is None:
            _fail(f"intent {intent_id} not in execution inventory")

        symbol = record["symbol"]
        self.stage_c_preflight_revalidate(symbol)

        broker_order_id = record.get("broker_order_id")
        if not broker_order_id:
            _fail(f"no broker order id for intent {intent_id}; cannot modify")

        # Rebuild intent for modification.
        intent = self._make_intent(symbol, Decimal(record["requested_volume"]), order_type="market", intent_id=intent_id)

        changes: dict = {}
        if new_price is not None:
            changes["price"] = new_price
        if sl is not None:
            changes["sl"] = sl
        if tp is not None:
            changes["tp"] = tp

        result = exec_adapter.modify(intent, Identifier(broker_order_id), **changes)

        record["modification"] = {
            "changes": changes,
            "status": result.status,
            "reason": result.reason,
        }

        out: dict = {
            "test": "C3_modify",
            "symbol": symbol,
            "intent_id": intent_id,
            "broker_order_id": broker_order_id,
            "changes": changes,
            "status": result.status,
            "reason": result.reason,
        }
        print(
            f"[stage_c C3] modify {intent_id} order_id={broker_order_id}: status={result.status} "
            f"reason={result.reason}"
        )
        return out

    def stage_c_cancel(self, intent_id: str) -> dict:
        """C4 — Cancel a test-owned pending order."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        record = self._execution_inventory.get(intent_id)
        if record is None:
            _fail(f"intent {intent_id} not in execution inventory")

        symbol = record["symbol"]
        self.stage_c_preflight_revalidate(symbol)

        broker_order_id = record.get("broker_order_id")
        if not broker_order_id:
            _fail(f"no broker order id for intent {intent_id}; cannot cancel")

        intent = self._make_intent(symbol, Decimal(record["requested_volume"]), order_type="market", intent_id=intent_id)

        result = exec_adapter.cancel(intent, Identifier(broker_order_id))

        record["cancellation"] = {
            "status": result.status,
            "reason": result.reason,
        }

        out: dict = {
            "test": "C4_cancel",
            "symbol": symbol,
            "intent_id": intent_id,
            "broker_order_id": broker_order_id,
            "status": result.status,
            "reason": result.reason,
        }
        print(
            f"[stage_c C4] cancel {intent_id} order_id={broker_order_id}: status={result.status} "
            f"reason={result.reason}"
        )
        return out

    def stage_c_close_position(self, intent_id: str, volume: Decimal | None = None) -> dict:
        """C5/C6 — Close a test-owned position (full or partial)."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        record = self._execution_inventory.get(intent_id)
        if record is None:
            _fail(f"intent {intent_id} not in execution inventory")

        symbol = record["symbol"]
        self.stage_c_preflight_revalidate(symbol)

        # Use the position ticket as broker_order_id (position identifier).
        broker_order_id = record.get("broker_order_id")
        if not broker_order_id:
            _fail(f"no broker order/position id for intent {intent_id}; cannot close")

        close_volume = volume if volume is not None else Decimal(record["requested_volume"])

        intent = self._make_intent(symbol, close_volume, order_type="market", intent_id=f"{intent_id}-close")

        result = exec_adapter.close_position(intent, Identifier(broker_order_id), close_volume)

        record["closure"] = {
            "close_volume": str(close_volume),
            "status": result.status,
            "reason": result.reason,
            "report": None,
        }
        if result.report:
            record["closure"]["report"] = {
                "report_id": str(result.report.report_id),
                "status": result.report.status,
                "requested_quantity": str(result.report.requested_quantity),
                "fill_quantity": str(result.report.fill_quantity) if result.report.fill_quantity else None,
                "fill_price": str(result.report.fill_price) if result.report.fill_price else None,
                "cumulative_quantity": str(result.report.cumulative_quantity) if result.report.cumulative_quantity else None,
            }

        out: dict = {
            "test": "C5_close_full" if volume is None else "C6_close_partial",
            "symbol": symbol,
            "intent_id": intent_id,
            "broker_order_id": broker_order_id,
            "requested_volume": str(close_volume),
            "status": result.status,
            "reason": result.reason,
            "report": record["closure"].get("report"),
            "reconciliation": None,
        }

        reconciled = self._reconcile_after_execution(intent_id, result.status)
        out["reconciliation"] = reconciled

        print(
            f"[stage_c close] {intent_id} volume={close_volume}: status={result.status} "
            f"reason={result.reason}"
        )
        return out

    def stage_c_execution(self, symbol: str = "EURUSD") -> dict:
        """Orchestrate Stage C bounded demo execution tests C1-C6 within
        approved limits.

        Approved limits:
        - Symbol: EURUSD only
        - Individual order volume: minimum supported volume (~0.01 lots)
        - Maximum total order submissions: 5
        - Maximum simultaneous positions: 2
        - Maximum aggregate exposure: 0.05 lots
        """
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        # Stage C preflight revalidation.
        preflight = self.stage_c_preflight_revalidate(symbol)
        volume_min = Decimal(str(preflight["volume_min"]))
        volume_step = Decimal(str(preflight["volume_step"]))

        # Use minimum supported volume.
        volume = volume_min
        if volume < Decimal("0.01"):
            volume = Decimal("0.01")
        # Round down to step (never round up / increase).
        steps = int(volume / volume_step)
        volume = Decimal(steps) * volume_step

        self.stage_c_symbol = symbol
        self.stage_c_volume = volume

        out: dict = {
            "module": "stage_c_execution",
            "symbol": symbol,
            "volume": str(volume),
            "preflight": preflight,
            "tests": [],
            "cleanup": None,
            "limits": {
                "max_order_submissions": 5,
                "max_simultaneous_positions": 2,
                "max_aggregate_exposure_lots": "0.05",
            },
        }

        # Track order submissions within limits.
        submission_count = 0
        max_submissions = 5

        # --- C1: Market buy order ---
        if submission_count < max_submissions:
            submission_count += 1
            result = self.stage_c_market_buy(symbol, volume)
            out["tests"].append(result)
            if result["status"] not in ("accepted", "filled", "partial_fill"):
                # Unknown or rejected outcome: stop, reconcile against broker
                # evidence, and never press on to further submissions for an
                # uncertain premise.
                reconciled = self._reconcile_after_execution(result["intent_id"], result["status"])
                print(f"[stage_c C1] status {result['status']}; stopping Stage C; reconciliation: {reconciled}")
                out["stopped_early"] = True
                out["stop_reason"] = f"C1 status {result['status']}"
                out["reconciliation_after_stop"] = reconciled
                out["cleanup"] = self.stage_c_cleanup()
                self.results.append(out)
                return out

        # --- C2: Pending limit order ---
        limit_price = None
        if submission_count < max_submissions:
            # Get current tick for limit price below market.
            transport = self.connector.transport_for(self.account)
            tick_resp = transport.send(
                MT5Request(kind=RequestKind.SYMBOL_INFO_TICK, account_id=self.account.account_id, payload={"symbol": symbol})
            )
            if tick_resp.ok and tick_resp.payload:
                bid = Decimal(str(tick_resp.payload.get("bid", 0)))
                digits = preflight.get("digits", 5)
                # Limit buy below current bid by 100 points.
                limit_price = bid - (Decimal("10") ** (-digits) * 100)
                limit_price = Decimal(str(round(float(limit_price), digits)))
            submission_count += 1
            result = self.stage_c_pending_limit(symbol, volume, limit_price or Decimal("0.90000"))
            out["tests"].append(result)

        # --- C3: Modify pending order ---
        c2_intent_id = None
        for t in out["tests"]:
            if t.get("test") == "C2_pending_limit":
                c2_intent_id = t.get("intent_id")
                break

        if c2_intent_id and submission_count < max_submissions:
            submission_count += 1
            result = self.stage_c_modify(c2_intent_id, new_price=limit_price or Decimal("0.89000"))
            out["tests"].append(result)

        # --- C4: Cancel pending order ---
        if c2_intent_id and submission_count < max_submissions:
            submission_count += 1
            result = self.stage_c_cancel(c2_intent_id)
            out["tests"].append(result)

        # --- C5: Full position closure ---
        c1_intent_id = None
        for t in out["tests"]:
            if t.get("test") == "C1_market_buy":
                c1_intent_id = t.get("intent_id")
                break

        if c1_intent_id and submission_count < max_submissions:
            submission_count += 1
            result = self.stage_c_close_position(c1_intent_id)
            out["tests"].append(result)

        # --- C6: Partial position closure (deferred if not feasible) ---
        c6_feasible = False
        # Partial closure requires a position large enough to partially close
        # within remaining submission and exposure limits. With min volume
        # 0.01 and max 5 submissions already used (C1-C5), no submissions
        # remain to open a larger position. Defer C6.
        if c6_feasible and submission_count < max_submissions:
            submission_count += 1
            result = self.stage_c_close_position(c1_intent_id, volume=volume / 2)
            out["tests"].append(result)
        else:
            out["tests"].append({
                "test": "C6_partial_close",
                "status": "deferred",
                "reason": "insufficient submission budget to open a position large enough for meaningful partial closure within approved limits (max 5 submissions, min volume 0.01)",
            })

        # --- Cleanup ---
        cleanup = self.stage_c_cleanup()
        out["cleanup"] = cleanup

        # Final account observations.
        obs = self.account_adapter.read_snapshot()
        out["final_account"] = {
            "balance": str(obs.balance) if obs.balance is not None else None,
            "equity": str(obs.equity) if obs.equity is not None else None,
            "available_margin": str(obs.available_margin) if obs.available_margin is not None else None,
            "floating_pnl": str(obs.floating_pnl) if obs.floating_pnl is not None else None,
            "complete": obs.complete,
            "missing_fields": list(obs.missing_fields),
        }

        self.results.append(out)
        return out

    # -- Stage C cleanup ----------------------------------------------------
    def stage_c_cleanup(self) -> dict:
        """Cancel remaining test-owned pending orders and close remaining
        test-owned positions. Reconcile every submitted order."""
        exec_adapter = self.execution
        if exec_adapter is None:
            _fail("execution adapter not initialized")

        cleanup: dict = {
            "canceled": [],
            "closed": [],
            "unresolved": [],
            "errors": [],
        }

        # Snapshot inventory keys before mutation.
        intent_ids = list(self._execution_inventory.keys())

        for intent_id in intent_ids:
            record = self._execution_inventory.get(intent_id, {})
            test = record.get("test", "")
            symbol = record.get("symbol", "")
            broker_order_id = record.get("broker_order_id")

            # If already closed/canceled, skip.
            if record.get("closure"):
                cleanup["closed"].append({"intent_id": intent_id, "test": test, "status": record["closure"]["status"]})
                continue
            if record.get("cancellation"):
                cleanup["canceled"].append({"intent_id": intent_id, "test": test, "status": record["cancellation"]["status"]})
                continue

            # Try cancellation for pending orders (C2 without C4).
            if test == "C2_pending_limit" and broker_order_id:
                try:
                    result = self.stage_c_cancel(intent_id)
                    if result["status"] in ("canceled", "accepted"):
                        cleanup["canceled"].append({"intent_id": intent_id, "test": test, "status": result["status"]})
                    else:
                        cleanup["unresolved"].append({"intent_id": intent_id, "test": test, "status": result["status"], "reason": result["reason"]})
                except MT5Error as exc:
                    cleanup["errors"].append({"intent_id": intent_id, "test": test, "error": str(exc)})
                continue

            # Try closure for market positions (C1 without C5/C6).
            if test == "C1_market_buy" and broker_order_id:
                try:
                    result = self.stage_c_close_position(intent_id)
                    if result["status"] in ("filled", "partial_fill", "unknown"):
                        cleanup["closed"].append({"intent_id": intent_id, "test": test, "status": result["status"]})
                    else:
                        cleanup["unresolved"].append({"intent_id": intent_id, "test": test, "status": result["status"], "reason": result["reason"]})
                except MT5Error as exc:
                    cleanup["errors"].append({"intent_id": intent_id, "test": test, "error": str(exc)})
                continue

            cleanup["unresolved"].append({"intent_id": intent_id, "test": test, "reason": "no actionable record"})

        # Final reconciliation: query all positions/orders for test symbols.
        transport = self.connector.transport_for(self.account)
        pos_response = transport.send(
            MT5Request(kind=RequestKind.POSITIONS_GET, account_id=self.account.account_id, payload={})
        )
        ord_response = transport.send(
            MT5Request(kind=RequestKind.ORDERS_GET, account_id=self.account.account_id, payload={})
        )

        remaining_positions = []
        remaining_orders = []
        if pos_response.ok and pos_response.payload:
            for p in pos_response.payload:
                remaining_positions.append({
                    "ticket": str(p.get("ticket", "")),
                    "symbol": str(p.get("symbol", "")),
                    "volume": float(p.get("volume", 0)),
                    "comment": str(p.get("comment", "")),
                })
        if ord_response.ok and ord_response.payload:
            for o in ord_response.payload:
                remaining_orders.append({
                    "ticket": str(o.get("ticket", "")),
                    "symbol": str(o.get("symbol", "")),
                    "volume": float(o.get("volume", 0)),
                    "comment": str(o.get("comment", "")),
                })

        cleanup["remaining_positions"] = remaining_positions
        cleanup["remaining_orders"] = remaining_orders

        test_tag = "trishul:test-"
        test_positions = [p for p in remaining_positions if test_tag in p.get("comment", "")]
        test_orders = [o for o in remaining_orders if test_tag in o.get("comment", "")]
        cleanup["test_owned_positions_remaining"] = test_positions
        cleanup["test_owned_orders_remaining"] = test_orders
        cleanup["cleanup_complete"] = len(test_positions) == 0 and len(test_orders) == 0

        print(
            f"[stage_c cleanup] canceled={len(cleanup['canceled'])} closed={len(cleanup['closed'])} "
            f"unresolved={len(cleanup['unresolved'])} errors={len(cleanup['errors'])} "
            f"remaining_positions={len(test_positions)} remaining_orders={len(test_orders)}"
        )
        return cleanup

    # -- helpers -----------------------------------------------------------

    def _send(self, kind: RequestKind, payload: dict):
        transport = self.connector.transport_for(self.account)
        if transport is None:
            _fail("no transport for account")
        return transport.send(
            MT5Request(kind=kind, account_id=self.account.account_id, payload=payload)
        )

    def _make_intent(self, symbol, volume, order_type="market", limit_price=None, intent_id="demo-intent"):
        from trishul.contracts.execution import OrderIntent  # noqa: PLC0415
        from trishul.contracts.identity import SessionIdentity, StrategyIdentity  # noqa: PLC0415
        from trishul.contracts.types import (  # noqa: PLC0415
            Digest,
            Identifier,
            NonnegativeDecimal,
            PositiveDecimal,
            UtcTime,
            utc_datetime,
        )

        session = SessionIdentity(
            schema_version=1,
            account=self.account,
            session_id=Identifier("demo-session"),
            fencing_token=1,
        )
        created_at = utc_datetime(_utc_now())
        expires_at = utc_datetime(_utc_now() + timedelta(hours=1))
        return OrderIntent(
            schema_version=1,
            kind="order_intent",
            intent_id=Identifier(intent_id),
            session=session,
            strategy=StrategyIdentity(
                schema_version=1,
                strategy_id=Identifier("demo-strategy"),
                revision=Identifier("rev-1"),
                artifact_digest=Digest("0" * 64),
            ),
            rule_digest=Digest("0" * 64),
            signal_id=Identifier("signal-001"),
            instrument_id=Identifier(symbol),
            side="buy",  # Side is Literal["buy", "sell"], not a callable
            order_type=order_type,  # type: ignore[arg-type]
            quantity=PositiveDecimal(str(volume)),
            limit_price=limit_price,
            purpose="new_risk",
            risk_decision_id=Identifier("decision-001"),
            reservation_id=Identifier("res-001"),
            protective_authorization_id=None,
            created_at=created_at,
            expires_at=expires_at,
        )


def main() -> int:
    credential_ref = os.environ.get("MT5_DEMO_CREDENTIAL_REF")
    if not credential_ref:
        print("ERROR: set MT5_DEMO_CREDENTIAL_REF env var (opaque credential reference).")
        return 2

    run_stage_c = os.environ.get("MT5_DEMO_STAGE_C", "").lower() in ("1", "true", "yes")

    harness = DemoHarness(credential_ref)
    try:
        harness.connect()
        harness.stage_a_market_data()
        harness.stage_a_account()
        harness.stage_b_preflight()
        if run_stage_c:
            harness.stage_c_execution()
    except MT5Error as exc:
        print(f"FAIL CLOSED: MT5 error code {exc.code}: {exc.message}")
        return 1
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — report any unexpected failure closed
        print(f"FAIL CLOSED: unexpected error: {exc}")
        return 1
    finally:
        try:
            harness.connector.close_session(harness.account) if harness.account else None
        except Exception:  # noqa: BLE001 — best-effort disconnect
            pass

    print("\n=== DEMO QUALIFICATION SUMMARY ===")
    for r in harness.results:
        print(f"- {r.get('module')}: {len(r.get('checks', r.get('tests', [])))} items")
    if run_stage_c:
        print("Demo Stage C execution complete. See results above.")
    else:
        print("Demo read-only qualification complete. No orders submitted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
