# MT5 Adapter Family — Qualification

**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable main)
**Branch:** `feature/mt5-adapter-family`
**Worktree:** `TRISHUL-V2-adapters`
**Demo account:** Owner's existing MT5 demo account (Stage A read-only + Stage B preflight approved; Stage C requires separate approval)

## Scope

Qualification covers the shared MT5 Connector, Market Data Adapter, Account Adapter, Execution Adapter, deterministic mock transport, and (where compatible) the official MetaTrader5 Python API transport.

Offline mock-transport tests are the primary regression gate. Demo account qualification is read-only for Stages A and B; Stage C (demo order submission) requires a separate bounded test plan approval.

## Stage A — Read-only qualification (approved)

| Check | Method | Evidence required |
|-------|--------|-------------------|
| Terminal connection | Connect to intended authenticated demo terminal | Terminal ID, build, connected flag |
| Account identity & demo type | `account_info()`; verify `environment == "demo"` | Broker, server, account ID, demo classification |
| Symbol discovery | `symbols_get()` | List of broker symbols |
| Live bid/ask | `symbol_info_tick()` | Bid, ask, spread, timestamp |
| Historical ticks/bars | `copy_ticks_from()`, `copy_rates_range()` (bounded) | Small bounded requests only |
| Contract specifications | `symbol_info()` | Tick/point size, volume step, min volume |
| Balance & equity | `account_info()` | Balance, equity, currency |
| Margin information | `account_info()` | Margin, free margin, margin level |
| Positions & pending orders | `positions_get()`, `orders_get()` | Open positions, pending orders |
| Historical deals | `history_deals_get()` (bounded) | Deal history |
| Timestamp accuracy | Compare MT5 time to system UTC | Within tolerance |
| Connection & freshness | Health check, stale detection | Connected, freshness flags |

**Fail-closed rule:** Reject real, contest, unknown, or mismatched account types. Fail closed if demo status cannot be verified.

## Stage B — Execution preflight (approved)

| Check | Method | Evidence required |
|-------|--------|-------------------|
| Trading permissions | `account_info().trade_allowed` | True for demo |
| Order and filling modes | `symbol_info()` | Supported order types, filling modes |
| Minimum volume & increments | `symbol_info().volume_min`, `volume_step` | Numeric values |
| Stop-distance requirements | `symbol_info().trade_stops_level` | Numeric value |
| Price/volume normalization | Adapter normalization logic | Round-down, never round-up |
| `order_check` (non-executing) | `ExecutionAdapter.order_check()` | Acceptance/rejection without side effects |
| Real-account rejection | Adapter rejects `environment != "demo"` | Rejection confirmed |

## Stage C — Controlled demo execution (requires separate approval)

A bounded test plan must specify: symbol, minimum trade volume, maximum test orders, maximum simultaneous exposure, test sequence, cleanup procedure. Owner approval required before any demo order submission.

Planned tests (once approved): market order, pending order, SL/TP, modification, cancellation, position closure, partial closure, execution receipts, deal/position IDs, reconciliation queries, broker response translation.

**Safety:** Minimum practical volume. Dedicated test identifiers. Never touch owner-created positions/orders. Never blindly retry uncertain outcomes. Clean up only test-created positions/orders. Verify and report remaining test exposure.

## Multi-account qualification

Single demo account qualifies single-account connectivity only. Multi-account routing and isolation are tested deterministically via mock transport (synthetic multi-account scenario proving no cross-account boundary leakage). One actual demo account does not establish real multi-account qualification.

## MetaTrader5 dependency status

Python 3.14.11 is not available as a uv-managed install or download; the dedicated venv uses CPython 3.14.10. The official MetaTrader5 package compatibility with 3.14.x has not yet been verified. If incompatible:

- Continue protocol-based offline development.
- Document the incompatibility here.
- Recommend the simplest isolated transport solution.
- Do not downgrade the core TRISHUL runtime.
- Do not introduce C#, gRPC, or another sidecar.

## Offline unit test results

To be populated after test execution (see `tests/unit/adapters/mt5/`).

## Remaining limitations

- Python 3.14.11 availability unconfirmed.
- MetaTrader5 package compatibility unverified.
- Stage C demo execution not yet approved.
- Real multi-account qualification requires additional demo accounts or terminal instances.
- No live trading or real account connectivity.
