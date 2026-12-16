# V3 validation and research architecture

```mermaid
flowchart LR
 Data[Shared synthetic Data Factory] --> Train[Research and training]
 Data --> Valid[Validation partition]
 Data --> Hold[Holdout manifest]
 Train --> Candidate[Strategy candidate and sealed parameters]
 Candidate --> Sim[Instrument and account simulation]
 Valid --> Sim
 Sim --> Metrics[Closed-trade and equity analytics]
 Metrics --> Review[Independent review]
 Hold --> Gate[One-shot local evaluation]
 Candidate --> Gate
 Gate --> Review
```

The V2 partitions function applies time intervals, purge and embargo. Anchored and rolling walk-forward enumerate bounded index windows. `validation_v3.leakage` identifies a feature observed after decision time and label windows crossing a boundary. It is an explicit input check rather than a complete data-flow proof. Seeded trade permutations, block bootstrap and randomized additional per-trade costs are bounded to 100 synthetic samples. Sensitivity evaluates a bounded declared configuration list. Robustness reports a descriptive positive fraction rather than a significance claim. Reports encode candidate and dataset digests, seed, metrics and attempt count in canonical JSON and provide a SHA-256 digest.

The local HoldoutGate binds dataset and strategy digests and consumes the opportunity before evaluation, including exceptions. Ordinary `ParquetResearchView` and `Registry` reject holdout-labelled data. A Python caller can read files directly, relabel a path, recreate a gate or capture future data in a strategy closure. These are process-local research guardrails. Enforced immutable manifests, dataset hash checking, a durable one-shot journal, source access controls, feature lineage, attempted configuration history and audited selection are still required.

`analytics` computes net equity change, maximum balance/equity drawdown, gross P&L, profit factor, expectancy, win fraction, average win/loss, recovery factor, positive/negative streaks and annualized Sharpe/Sortino using the documented V2 conventions. Duration mean and time exposure are computed only from caller-supplied measured intervals. Trading costs are caller-supplied. Undefined denominators return None. MAE/MFE are recorded on open lots and passed to each close fragment with the limitations above. Execution stress is a simplified seeded cost perturbation, not a replay of varying spreads, latency or partial fill queues.

## Brahma proposal

The requested future responsibility is live data and account-rule coordination without strategy prediction or execution authority. The accepted blueprint currently describes prediction/regime evidence and A10 disables execution influence until calibrated. Resolve that role change by a reviewed versioned decision record before changing official governance or connecting a live feed.

