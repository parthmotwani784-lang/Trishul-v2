# MT5 Adapter Family — Integration Plan

**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable main)
**Branch:** `feature/mt5-adapter-family`
**Worktree:** `TRISHUL-V2-adapters`
**HEAD:** `8449a53` (all adapter code committed, Stage A/B demo qualification complete)

## Integration boundaries

The three adapters are developed independently of SHIVA, BRAHMA, Risk Authority, Guardian, and Multi-Account Manager active runtimes. They use existing V2 contracts as the wire boundary but are NOT connected to any active production component.

| Adapter | Target consumer | Integration status |
|---------|----------------|-------------------|
| Market Data Adapter | BRAHMA | Not connected; BRAHMA active runtime not modified |
| Account Adapter | Multi-Account Manager / Risk Authority / Guardian | Not connected; active runtimes not modified |
| Execution Adapter | SHIVA | Not connected; SHIVA SimulatedBroker restriction preserved |

## What is NOT integrated (by design)

- No connection to SHIVA's active execution path.
- No modification of SHIVA, BRAHMA, Risk Authority, Guardian, or MAM.
- No shared contract changes without owner approval.
- No real MT5 terminal activation.
- No demo or live broker order submission outside Stage C approval.

## Demo qualification results (Stage A + B — complete)

**Stage A (read-only):** PASSED against owner's authenticated MT5 demo terminal.
- Terminal: build 6389, connected
- Account: demo (trade_mode=0), broker MetaQuotes Ltd., server MetaQuotes-Demo, login ****68
- 13,087 symbols discovered; live AUDUSD tick bid/ask/spread; instrument specs (volume_min=0.01, volume_max=500.0, volume_step=0.01, digits=5, filling_mode=1)
- Account: balance=100000.0 USD, equity=100000.0; missing fields (available_margin, margin_level) reported explicitly, not zero-filled
- 0 positions, 0 orders, 0 deals

**Stage B (preflight):** PASSED, zero order_send calls.
- trade_allowed=True; EURUSD specs verified
- order_check market buy 0.01: rejected (broker retcode) — no side effects
- order_check limit buy 0.01 @ 1.0: rejected — no side effects
- No account state modified

## Proposed Stage C bounded demo execution plan (requires owner approval)

### Test parameters

| Parameter | Value |
|-----------|-------|
| Selected symbol | EURUSD (confirmed trade_mode=4, filling_mode=1) |
| Minimum permitted volume | 0.01 (confirmed from symbol_info) |
| Maximum test orders | 5 |
| Maximum simultaneous positions | 2 |
| Maximum total exposure | 0.05 lots (5 × 0.01) |
| Test order identification | Comment prefix "trishul:test-" + unique intent ID |
| Test types | Market buy, pending buy limit, SL/TP, modification, cancellation, full closure, partial closure (if volume permits) |

### Test sequence

1. **Market buy order** — volume 0.01, no SL/TP. Verify order_send succeeds, deal/position IDs returned, ExecutionReport status transitions.
2. **Pending buy limit order** — volume 0.01, price below current market (e.g., current bid - 0.0100). Verify order is placed as pending.
3. **Modify pending order** — change price. Verify modification accepted.
4. **Cancel pending order** — verify cancellation accepted, order removed from pending orders.
5. **Close position from test #1** — full closure volume 0.01. Verify position closed, deal recorded.
6. **Partial closure test** — if position size allows, close 0.01 of a 0.02 position (requires opening a second position first). Verify partial fill handling.

### Reconciliation procedure

- After each order, query positions/orders to confirm expected state.
- After closure, query deal history to confirm deal record matches.
- Use `ExecutionAdapter.reconcile()` to verify unknown outcomes (never resubmit blindly).
- Cross-check adapter-reported quantities against raw MT5 deal history.

### Timeout handling

- Each order operation: 10-second timeout.
- If no response within timeout: report `status="unknown"`, do not retry.
- Reconcile externally before any subsequent order for the same intent.

### Cleanup procedure

- Close all positions opened by this test harness.
- Cancel all pending orders created by this test harness.
- Verify zero remaining exposure from test orders.
- Report any remaining test exposure.

### Termination conditions

- Any `account_id` mismatch → stop immediately.
- Any real account detected → stop immediately (fail closed).
- Any broker rejection on order_check → stop for that order type (do not escalate to order_send).
- Any `status="unknown"` outcome → stop and reconcile before proceeding.

### Safety rules

- Minimum practical volume (0.01 lots).
- Never touch owner-created positions or orders.
- Never blindly retry an uncertain execution.
- Clean up only test-created positions/orders.
- Tag all test orders with dedicated test identifiers ("trishul:test-*").

## Integration prerequisites (owner approval required)

Before any integration with active TRISHUL modules:

1. Stage A/B demo read-only qualification complete and evidenced. ✅ DONE
2. Stage C bounded demo execution test plan approved and executed. ⏳ PENDING OWNER APPROVAL
3. Multi-account isolation evidenced via mock transport (synthetic scenario). ✅ DONE (unit tests)
4. Python 3.14.11 / MetaTrader5 compatibility resolved or documented. ⚠️ 3.14.10 verified; 3.14.11 not available as managed install
5. Any shared contract extensions (e.g., stop order type) approved via versioned ADR. ⏳ PENDING

## Remaining integration blockers

- SHIVA, BRAHMA, Risk Authority, Guardian, MAM are planned future phases (blocked behind owner approval).
- No production fencing or authenticated broker evidence for live execution.
- Python 3.14.11 not available as managed uv install (venv uses 3.14.10).
- Stage C demo execution plan not yet approved.

## Rollback / fence

Adapter code lives only in `src/trishul/adapters/mt5/` on `feature/mt5-adapter-family`. It is not imported by any production component. Removing the directory fully unintegrates the adapters. No shared state, no database, no service.
