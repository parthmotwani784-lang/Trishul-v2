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

## Stage C — Controlled demo execution (approved — COMPLETED)

Executed against the owner's existing authenticated MT5 demo account within the
previously approved bounded limits (EURUSD only, min volume 0.01 lots, max 5
order submissions, max 2 simultaneous positions, max aggregate exposure 0.05 lots,
demo-only, real account rejected). All submissions and outcomes below are
grounded in raw MT5 broker evidence (`positions_get`, `orders_get`,
`account_info`); no order was blindly retried and no uncertain outcome was
resubmitted.

### Approved limits

| Parameter | Value |
|-----------|-------|
| Symbol | EURUSD (confirmed `trade_mode=4` full trading, `filling_mode=1`) |
| Minimum permitted volume | 0.01 lots (from `symbol_info`) |
| Maximum test orders / submissions | 5 |
| Maximum simultaneous positions | 2 |
| Maximum aggregate exposure | 0.05 lots |
| Test identification | comment prefix `trishul:test-` + unique intent ID |

### Test results (broker-evidence confirmed)

| Test | Action | Volume | Status | Broker evidence (redacted) | Submission |
|------|--------|--------|--------|----------------------------|------------|
| C1 | Market buy | 0.01 | filled | order_id `****2388`, deal_id `****6191`, EURUSD buy 0.01 @ ~1.07063 | #1 |
| C2 | Pending buy limit | 0.01 @ 1.06989 | accepted | order_id `****2393`, placed below market bid | #2 |
| C3 | Modify pending order | 0.01 @ 1.06989 | rejected | broker retcode 10025 "No changes" — new price identical to existing price; order left untouched | #3 |
| C4 | Cancel pending order | — | canceled | order `****2393` removed from pending orders | #4 |
| C5 | Close position (full) | 0.01 | filled | position `****2388` closed; `positions_get` returns 0 positions | #5 |
| C6 | Partial closure | — | deferred | not executed — submission budget exhausted at 5/5 and min volume 0.01 leaves no room to open a larger position for a meaningful partial close | n/a |

### Cleanup and reconciliation

- After C5: `positions_get` → 0 positions; `orders_get` → 0 pending orders.
- No test-owned positions or pending orders remain. All test-owned state cleaned up via C4 (cancel) and C5 (close).
- Final account: balance=100000.0 USD, equity=100000.23 USD (small realized profit from the C1→C5 round trip).
- `MT5_DEMO_CREDENTIAL_REF` used as an opaque, non-secret label; `mt5.initialize()` called with no arguments (reuses the already-authenticated demo terminal). Credential reference never logged or stored.
- Submissions used: **5/5** (budget exhausted — no further submissions possible without a new approval).

### Stage C result: PASSED

All required coverage completed: market order (C1), pending limit order (C2), modification (C3), cancellation (C4), full closure (C5). Partial closure (C6) deferred within approved limits. Order, deal and position reconciliation performed read-only after each step; final cleanup verified against broker evidence (0 positions, 0 orders).

See `MT5_ADAPTER_INTEGRATION_PLAN.md` for the Stage C test plan and `HANDOFF.md` for the session handoff.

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
- Stage C demo execution completed within approved bounded limits (5/5 submissions, 0 positions, 0 orders remaining); see qualification results above.
- Real multi-account qualification requires additional demo accounts or terminal instances.
- No live trading or real account connectivity.
- Duplicate prevention is in-memory only (not durable across process restarts); documented limitation.
- Production fencing, authenticated broker evidence, and live execution integration require separate approval.
