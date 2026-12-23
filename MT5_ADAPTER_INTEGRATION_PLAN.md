# MT5 Adapter Family — Integration Plan

**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable main)
**Branch:** `feature/mt5-adapter-family`
**Worktree:** `TRISHUL-V2-adapters`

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

## Integration prerequisites (owner approval required)

Before any integration with active TRISHUL modules:

1. Stage A/B demo read-only qualification complete and evidenced.
2. Stage C bounded demo execution test plan approved and executed.
3. Multi-account isolation evidenced via mock transport (synthetic scenario).
4. Python 3.14.11 / MetaTrader5 compatibility resolved or documented.
5. Any shared contract extensions (e.g., stop order type) approved via versioned ADR.

## Remaining integration blockers

- SHIVA, BRAHMA, Risk Authority, Guardian, MAM are planned future phases (blocked behind owner approval).
- No production fencing or authenticated broker evidence for live execution.
- Python 3.14.11 not available as managed uv install (venv uses 3.14.10).
- MetaTrader5 package compatibility with Python 3.14.x unverified.
- Stage C demo execution plan not yet approved.

## Rollback / fence

Adapter code lives only in `src/trishul/adapters/mt5/` on `feature/mt5-adapter-family`. It is not imported by any production component. Removing the directory fully unintegrates the adapters. No shared state, no database, no service.
