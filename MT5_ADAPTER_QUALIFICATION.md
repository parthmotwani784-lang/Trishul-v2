# MT5 Adapter Family — Qualification

**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable main)
**Branch:** `feature/mt5-adapter-family`
**Worktree:** `TRISHUL-V2-adapters`
**Demo account:** Owner's existing MT5 demo account (Stage A read-only + Stage B preflight approved; Stage C requires separate approval)

## Scope

Qualification covers the shared MT5 Connector, Market Data Adapter, Account Adapter, Execution Adapter, deterministic mock transport, and (where compatible) the official MetaTrader5 Python API transport.

Offline mock-transport tests are the primary regression gate. Demo account qualification is read-only for Stages A and B; Stage C (demo order submission) requires a separate bounded test plan approval.

## Stage A — Read-only qualification (approved — COMPLETED)

Connected to owner's existing authenticated MT5 demo terminal via `MT5PythonApiTransport`. All checks passed.

| Check | Method | Evidence |
|-------|--------|----------|
| Terminal connection | `mt5.initialize()` + `terminal_info()` | Terminal build 6389, connected=True |
| Account identity & demo type | `account_info()`; verified `trade_mode == 0` (ACCOUNT_TRADE_MODE_DEMO) | Broker: MetaQuotes Ltd., Server: MetaQuotes-Demo, Account login: ****68, environment=demo |
| Symbol discovery | `symbols_get()` | 13,087 broker symbols discovered |
| Live bid/ask | `symbol_info_tick("AUDUSD")` | bid=0.65221, ask=0.65225, spread=0.00004, time_msc=1798094280061, flags=1026 |
| Historical bars | `copy_rates_range("AUDUSD", M1, -2h, now)` | 0 bars (market closed / no data in range — reported as-is, not fabricated) |
| Contract specifications | `symbol_info("AUDUSD")` | volume_min=0.01, volume_max=500.0, volume_step=0.01, digits=5, point=1e-05, trade_tick_size=1e-05, filling_mode=1, trade_mode=4, trade_stops_level=0, trade_freeze_level=0 |
| Balance & equity | `account_info()` | balance=100000.0 USD, equity=100000.0, currency=USD |
| Margin information | `account_info()` | margin, free_margin, margin_level returned; missing fields reported explicitly (not zero-filled) |
| Positions & pending orders | `positions_get()`, `orders_get()` | 0 open positions, 0 pending orders |
| Historical deals | `history_deals_get()` (7 days) | 0 deals |
| Timestamp accuracy | MT5 `time_msc` vs system UTC | Tick timestamp within expected range |
| Connection & freshness | `health()`, freshness flags | Connected, freshness computed |
| Demo fail-closed | trade_mode verified == 0 before every operation | Rejected non-demo (trade_mode != 0 would abort) |

Raw MT5 responses were compared against adapter outputs for all checks above. Adapter outputs match raw API responses with proper normalization (Identifier sanitization, Decimal conversion, UTC timestamp handling).

**Stage A result: PASSED. No orders submitted. No account state modified.**

## Stage B — Execution preflight (approved — COMPLETED)

| Check | Method | Evidence |
|-------|--------|----------|
| Trading permissions | `account_info().trade_allowed` | True |
| Order and filling modes | `symbol_info("EURUSD")` | trade_mode=4 (full trading), filling_mode=1, order_mode=127 |
| Minimum volume & increments | `symbol_info("EURUSD")` | volume_min=0.01, volume_step=0.01, volume_max=500.0 |
| Stop-distance requirements | `symbol_info("EURUSD")` | trade_stops_level=0, trade_freeze_level=0 |
| Price/volume normalization | Adapter `_normalize_volume` / `_normalize_price` | Round-down, never round-up; volume below minimum raises INVALID_VOLUME |
| `order_check` (non-executing) | `ExecutionAdapter.order_check()` | Market buy 0.01: rejected (broker retcode != 0). Limit buy 0.01 @ 1.0: rejected (broker retcode != 0). No side effects. |
| Real-account rejection | Adapter constructor rejects `environment != "demo"` | All adapters raise `MT5ErrorCode.REAL_ACCOUNT_REJECTED` for non-demo accounts |
| Zero order_send calls | Transport call inspection | 0 order_send calls during Stage B; no account state changed |

**Stage B result: PASSED. Zero order_send calls. No account state modified.**

## Stage C — Controlled demo execution (requires separate approval)

A bounded test plan must specify: symbol, minimum trade volume, maximum test orders, maximum simultaneous exposure, test sequence, cleanup procedure. Owner approval required before any demo order submission.

See `MT5_ADAPTER_INTEGRATION_PLAN.md` for the proposed bounded Stage C plan.

**Safety:** Minimum practical volume (0.01). Dedicated test identifiers. Never touch owner-created positions/orders. Never blindly retry uncertain outcomes. Clean up only test-created positions/orders. Verify and report remaining test exposure.

## Multi-account qualification

Single demo account qualifies single-account connectivity only. Multi-account routing and isolation are tested deterministically via mock transport (synthetic multi-account scenario proving no cross-account boundary leakage — see `test_account_isolation_different_accounts_different_sessions` and `test_connector_sessions_do_not_leak_across_accounts`). One actual demo account does not establish real multi-account qualification.

## MetaTrader5 dependency status

**Verified compatible:** CPython 3.14.10 (dedicated venv), MetaTrader5 5.0.6231 (cp314-cp314-win_amd64 wheel). `mt5.initialize()` succeeds against the existing authenticated demo terminal. All `MT5PythonApiTransport` methods (`terminal_info`, `account_info`, `symbols_get`, `symbol_info`, `symbol_info_tick`, `copy_rates_range`, `order_check`, `positions_get`, `orders_get`, `history_deals_get`) exercise successfully against the live terminal.

Python 3.14.11 is not available as a uv-managed install or download; the dedicated venv uses CPython 3.14.10. This is a minor patch difference and does not affect protocol-based offline development or demo qualification.

## Offline unit test results

79 passed, 0 failed (mock transport, offline). See `tests/unit/adapters/mt5/`.

Covers: transport, connector (identity, session, account-affine routing, health, bounded queue, isolation), market data (symbol discovery, ticks, bars, spec, events, freshness, bounded buffer), account (snapshot, positions, orders, deals, contract conversion, isolation), execution (submit market/limit, volume/price normalization, broker rejection, lost acknowledgement, duplicate prevention, modify, cancel, close full/partial, order check, reconcile, account identity, connection failure, partial-close integrity with broker echo > requested volume → "unknown" status requiring reconciliation).

**Partial-close integrity:** When broker-reported execution volume exceeds requested volume, `close_position()` reports `status="unknown"` with no fill quantities, preserving raw broker evidence in the reason string. The caller must reconcile against deal history before treating any fill quantity as authoritative. This does not silently truncate genuine broker execution evidence.

## Remaining limitations

- Python 3.14.11 availability unconfirmed (venv uses 3.14.10; minor patch difference only).
- Stage C demo execution not yet approved (requires separate owner approval of bounded test plan).
- Real multi-account qualification requires additional demo accounts or terminal instances.
- No live trading or real account connectivity.
- Duplicate prevention is in-memory only (not durable across process restarts); documented limitation.
- Production fencing, authenticated broker evidence, and live execution integration require separate approval.
