# Validation Factory design

## Implemented research boundary

`chronological_split` uses received/availability time and an explicit positive embargo. It returns training and holdout lists. This supports an offline split fixture. It does not lock a dataset, prevent a caller from inspecting it, purge overlapping labels, or prove absence of leakage.

## Required future capabilities

| Capability | Proposed contract and checks |
| --- | --- |
| Locked holdout | Immutable manifest hash, authorized reviewer and append-only access log, with a sealed parameter and strategy hash before reveal. A local Python list is not a security boundary. |
| In/out separation | Versioned half-open time ranges with source availability, revision and universe membership. Purge labels whose outcome windows overlap a boundary. Apply embargo and detect overlapping sample and asset IDs. |
| Walk forward | Predeclare expanding or rolling training, purge and test windows. Fit all transformations on training only. Record every fold, failed run, parameter and selection decision. |
| Look-ahead | Replay each received event and reject a feature whose availability exceeds decision time. Detect revised fundamentals and future-sourced corporate action adjustments. The strategy callback can still close over external future data, so process isolation and lineage checks are needed. |
| Sensitivity and comparison | Run declared neighboring parameter points with identical data and random seeds; retain discarded candidates, failures and effective trial counts. Use a fixed objective and out-of-sample evaluation. |
| Monte Carlo | A bounded, explicitly seeded resampling contract with block or trade-level assumptions. Preserve temporal dependence where needed and report sample count, uncertainty and limitations. No resampling workload ran. |
| Spread/slippage stress | Predeclare scenarios and adverse cost parameters. Replay identical chronological data and retain denominators and failed orders. |
| Firm compliance | Feed time-scoped observations to accepted `rule_evidence.evaluate_at` and PolicyLedger with pinned policy, checkpoint and session. Preserve unknown and denied outcomes. No parallel rule implementation. |

## Metrics contract

Use Decimal for exact monetary inputs and account values; store numerator, denominator, interval, currency and undefined reason. Daily returns and ratios require explicit calendar, return convention and sampling.

| Metric | Definition and current implementation |
| --- | --- |
| Net profit / return | Final marked equity minus initial cash, divided by initial cash for return. Implemented for synthetic unit-notional positions. |
| Max balance / equity drawdown | Largest running peak minus subsequent cash/equity respectively. Prototype samples at event boundaries and has no separately reconstructed broker balance. |
| Profit factor | Gross positive closed-trade P&L divided by absolute gross negative closed-trade P&L. Undefined without losses. Interface currently returns None. |
| Win rate | Winning closed trades divided by all closed trades, with zero-P&L convention specified. None until lot matching exists. |
| Risk-to-reward | Mean realized reward divided by initial risk per closed trade; define weighting and zero-risk exclusion. None. |
| Expectancy | Mean net P&L per closed trade, including allocated costs. None. |
| Sharpe | Mean periodic excess return divided by sample return standard deviation, annualized by stated periods. None when sample is inadequate or volatility zero. |
| Sortino | Mean periodic excess return divided by downside deviation relative to a stated target, with stated annualization. None for undefined denominator. |
| Recovery factor | Net profit divided by absolute max equity drawdown; None for zero drawdown. |
| Consecutive losses / duration | Maximum chronological run of losing closed trades and entry-to-final-exit elapsed time. None until trades are matched. |
| Exposure | Time-weighted fraction of elapsed time with nonzero position; state time basis and denominator. None. |
| Rule violations | Count and identity of breached accepted-policy evaluations, separately tracking unknowns. None without the policy adapter. |
| Execution costs | Explicit commissions, signed synthetic swap and adverse slippage. Spread affects P&L via bid/ask and is not separately included in the cost total. |

Successful validation requires independent event-engine parity, appropriate sample counts and reviewed holdout controls. Synthetic results do not establish trading performance.


## V2 synthetic primitives

partitions purges overlapping observation intervals and applies a test embargo.
walk_forward enumerates anchored or rolling index boundaries. bootstrap_blocks
uses a local seed and at most 100 synthetic samples. sensitivity enforces an
explicit bounded list. These functions do not lock the holdout, manage data
entitlements, prevent parameter tuning on test results, or establish causal
lineage for derived labels. Durable access control, experiment lineage,
attempt counts, cost scenarios, regime and cross-instrument orchestration remain
design work.

## Data isolation and feedback design

```mermaid
flowchart LR
 D[Versioned dataset] --> T[Research and training]
 D --> V[Validation]
 D --> H[Holdout manifest and controlled access]
 T --> S[Predeclared candidate and parameters]
 S --> V
 V --> F[Research rejection feedback]
 F --> T
 V --> C[Candidate frozen before holdout]
 H --> C
 C --> O[Final review evidence]
```

These are governance requirements for a future trusted service. The present
partition label and list split do not enforce secrecy or one-shot use.
