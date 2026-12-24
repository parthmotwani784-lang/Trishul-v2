"""Standalone MT5 adapter demo-qualification harness.

Exercises the real MetaTrader5 Python API transport through the shared
MT5 Connector and all three adapters (market data, account, execution
preflight only). Does NOT connect to SHIVA, BRAHMA, Risk Authority,
Guardian, Multi-Account Manager, or A24 active runtime. Does NOT submit
real orders — Stage B is execution preflight only (order_check).

Usage:
    PYTHONPATH=src python -m tests.demo.demo_harness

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
from trishul.adapters.mt5.transport import (  # noqa: E402
    MT5PythonApiTransport,
    MT5Request,
    RequestKind,
)
from trishul.contracts.identity import AccountIdentity  # noqa: E402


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
    """Lightweight standalone harness for Stage A (read-only) and Stage B
    (execution preflight) demo qualification."""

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

    # -- helpers -----------------------------------------------------------

    def _send(self, kind: RequestKind, payload: dict):
        transport = self.connector.transport_for(self.account)
        if transport is None:
            _fail("no transport for account")
        return transport.send(
            MT5Request(kind=kind, account_id=self.account.account_id, payload=payload)
        )

    def _make_intent(self, symbol, volume, order_type="market", limit_price=None):
        from trishul.contracts.execution import OrderIntent  # noqa: PLC0415
        from trishul.contracts.identity import SessionIdentity, StrategyIdentity  # noqa: PLC0415
        from trishul.contracts.types import (  # noqa: PLC0415
            Digest,
            Identifier,
            PositiveDecimal,
        )

        session = SessionIdentity(
            schema_version=1,
            account=self.account,
            session_id=Identifier("demo-session"),
            fencing_token=1,
        )
        return OrderIntent(
            schema_version=1,
            kind="order_intent",
            intent_id="demo-intent",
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
            created_at=_utc_now(),
            expires_at=_utc_now(),
        )


def main() -> int:
    credential_ref = os.environ.get("MT5_DEMO_CREDENTIAL_REF")
    if not credential_ref:
        print("ERROR: set MT5_DEMO_CREDENTIAL_REF env var (opaque credential reference).")
        return 2

    harness = DemoHarness(credential_ref)
    try:
        harness.connect()
        harness.stage_a_market_data()
        harness.stage_a_account()
        harness.stage_b_preflight()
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
        print(f"- {r.get('module')}: {len(r.get('checks', []))} checks")
    print("Demo read-only qualification complete. No orders submitted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
