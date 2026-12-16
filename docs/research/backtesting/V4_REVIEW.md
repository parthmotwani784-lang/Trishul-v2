# V4 experimental review

Branch research/backtesting-validation-factory, based on V3 commit f007005 and ultimately accepted main 5f1c456. The scope is offline synthetic research.

## Implementation status

| Area | Implemented | Open |
| --- | --- | --- |
| Atomic state | A mutation journal snapshots mutable lot and pending-order records per account, scalar balances and cursor metadata. Histories and trade/event lists are append-only and truncated on exception. Offer, cancel and quote handling roll back on exceptions. A duplicate of the latest identical quote is idempotent; other out-of-order or conflicting duplicates are refused. | The journal still copies all active lots and pending orders for every event, plus quote/rollover maps. Cost has not been measured. External policy callback side effects cannot be rolled back. Process crash recovery and durable simulation checkpoints are unimplemented. |
| Modeled risk | New-risk orders require a stop. The simulator independently computes a conservative rounded tick distance from available bid/ask, entry or trigger, stop, contract/tick economics, conversion, commissions, slippage and gap stress. It ignores the old caller-supplied risk amount. Pending and position liabilities are repriced upward, transferred on partial fill and released proportionally on close. Account and shared limits apply. | This is a modeled stop scenario, not a maximum loss. Gaps, spread, conversion and liquidity can exceed stress inputs; stops can fail. A breached position retains at least its previous liability until closure, so actual loss can exceed it. Currency valuation uses synthetic scalar conversion. Integrated accepted Risk Authority/Guardian decisions remain a separate gate. The accepted pure sizing oracle is exposed read-only by risk_oracle_adapter. |
| Validation registry | SQLite stores SHA-256-addressed immutable dataset manifests and strategy configurations, and atomically records a one-shot attempt per holdout dataset before evaluation. A restarted registry refuses repeats, including different registered configurations. Failed attempts remain consumed. Ordinary research views reject holdout labels. | This is application-level protection. A caller with filesystem/SQLite access can alter schema, read data, relabel files or create a different registry. Manifest hash does not prove source-file bytes. There is no authenticated identity, signed review, access-control service, backup policy or holdout result privacy enforcement. |
| Trade analytics | Partial entry and exit fragments allocate entry and exit commission and accrued synthetic swap proportionally. Fragment records retain realized P&L, lot-level MAE/MFE, time, symbol and modeled-risk multiple. Accounts remain separate and an instrument grouping is available. V3 balance/equity metrics and ratios remain available. | MAE/MFE are lot-level marked snapshots, not pro-rated or intrabar extrema. Spread is implicit in executable prices and has no separately attributed per-trade field. Closed-trade grouping, portfolio equity aggregation, session breakdown, unrealized analytics, exact exposure duration and robust risk multiples after repricing are incomplete. These are not complete lifecycle analytics. |
| Synthetic workflow | A temporary Parquet dataset feeds mock rule and data-driven generation, features, registry, screening, quote replay and the persistent validation journal. The demonstration includes rejection, unsupported screening and policy, invalid volume, an attributed close fragment, denied holdout access and repeat attempt. Eligibility is awaiting review. | It has no sealed separate process, accepted policy adapter, complete trade analytics in its output or automated approved-candidate promotion. Screening remains a bounded buy-and-hold proxy. |

## Financial evidence

With 0.10 EURUSD lots, quote 1.1000/1.1002, stop 1.0900, contract 100,000, tick 0.00001, USD tick value 1 and round-trip commission 2 USD/lot each way, the model reserves 104.4 USD. This includes the quote spread twice conservatively relative to the executable ask and rounds the adverse distance up to whole ticks. A caller-supplied zero risk does not change the result. A configurable adverse gap makes the calculated amount larger. The policy callback remains an explicitly synthetic seam.

The fault-injection test raises after one account's operation and checks balances, positions, orders, quote cursor, rollover state and events match their prior state. A retry succeeds, and a repeated identical last quote does not apply twice. Partial entry, close and cost attribution fixtures preserve the modeled liability sum. These are in-process synthetic checks, not proof of physical durability or complete portfolio risk.

## Workflow

```mermaid
flowchart LR
 K[Synthetic knowledge choices] --> G[Rule / data mock candidate]
 D[Shared synthetic Parquet view] --> G
 D --> F[Causal features]
 G --> R[Candidate registry]
 F --> R
 R --> S[Bounded screening]
 S --> B[Event replay and modeled exposure]
 B --> A[Fragment analytics]
 A --> V[SQLite validation attempts]
 V --> H[Await independent review]
 S --> X[Research rejection / unsupported]
 X --> G
 D --> L[Holdout manifest]
 L --> V
```

The executable demonstration is `research/backtesting/workflow_v4.py`. In the pinned Windows environment the serial research suite passed **23 tests** and Ruff passed. The demonstration reported screened, rejected, deferred, invalid-volume, unsupported policy, holdout-denied, repeat-denied and awaiting-review outcomes, with synthetic closed net P&L 9 USD. Inputs are small and synthetic; no latency, RAM capacity or throughput benchmark was performed.

## Integration and blockers

Preserve the separation from Phase 7.7 and the independent F1/F2 remediation. Before any shared implementation, review current authoritative policy contracts, conflict quarantine, order ownership, account fences, revisions, protective exits and reconciled exposure. The simulator's accepted sizing bridge invokes the existing pure `size_position` only when explicitly called and does not make a durable authorization. No changes to accepted financial modules are included.

The role of Brahma as live-data and account-rule coordinator, with no prediction or execution authority, remains proposed and requires a decision record resolving the existing blueprint. Production connectivity, cross-account transaction guarantees, secure holdout governance, realistic market models and comprehensive analytics remain review blockers.

