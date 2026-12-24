# MT5 Adapter Family — Integration Plan

**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable main)
**Branch:** `feature/mt5-adapter-family`
**Worktree:** `TRISHUL-V2-adapters`
**HEAD:** `37a4cb8` on `feature/mt5-adapter-family` (Stage C demo execution completed; docs/results recorded, pending commit)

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

## Demo qualification results (Stage A + B + C — complete)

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

**Stage C (bounded demo execution):** PASSED within approved limits (EURUSD, min 0.01 lots, max 5 submissions, max 2 positions, max 0.05 lots).
- C1 market buy 0.01: filled (order `****2388`, deal `****6191`) — submission #1
- C2 pending buy limit 0.01 @ 1.06989: accepted (order `****2393`) — submission #2
- C3 modify pending order: rejected — broker retcode 10025 "No changes" (new price identical to existing) — submission #3
- C4 cancel pending order: canceled — submission #4
- C5 close position (full) 0.01: filled — position closed — submission #5
- C6 partial closure: deferred (budget exhausted at 5/5; min volume 0.01 leaves no submissions to open a larger position)
- Cleanup verified against broker evidence: 0 positions, 0 pending orders remaining
- Final account: balance=100000.0 USD, equity=100000.23 USD
- Submissions used: 5/5

Full results and per-test evidence are recorded in `MT5_ADAPTER_QUALIFICATION.md`.

## Integration prerequisites (owner approval required)

Before any integration with active TRISHUL modules:

1. Stage A/B demo read-only qualification complete and evidenced. ✅ DONE
2. Stage C bounded demo execution test plan approved and executed. ✅ DONE — see results above (5/5 submissions, 0 positions, 0 orders remaining)
3. Multi-account isolation evidenced via mock transport (synthetic scenario). ✅ DONE (unit tests)
4. Python 3.14.11 / MetaTrader5 compatibility resolved or documented. ⚠️ 3.14.10 verified; 3.14.11 not available as managed install
5. Any shared contract extensions (e.g., stop order type) approved via versioned ADR. ⏳ PENDING

## Remaining integration blockers

- SHIVA, BRAHMA, Risk Authority, Guardian, MAM are planned future phases (blocked behind owner approval).
- No production fencing or authenticated broker evidence for live execution.
- Python 3.14.11 not available as managed uv install (venv uses 3.14.10).

## Rollback / fence

Adapter code lives only in `src/trishul/adapters/mt5/` on `feature/mt5-adapter-family`. It is not imported by any production component. Removing the directory fully unintegrates the adapters. No shared state, no database, no service.
