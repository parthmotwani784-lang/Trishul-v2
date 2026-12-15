# Backtesting Factory architecture and integration plan

The experimental simulator is a synthetic, one-instrument research fixture. A later integration must reuse Data Factory's immutable data lineage, Firm Intelligence and the accepted PolicyLedger evaluator. Strategy generation, lifecycle, decision and validation components are future boundaries.

```mermaid
flowchart LR
 D[Data Factory manifest and availability] --> A[Canonical market adapter]
 A --> S[Screening candidates]
 S --> V[Validation orchestration]
 V --> E[Event replay and synthetic execution]
 X[Vishnu strategy candidate] --> E
 F[Firm Intelligence and approved policy] --> R[Risk and Guardian oracle]
 E --> R
 R --> E
 E --> M[Metrics and evidence]
 M --> L[Strategy lifecycle review]
 L -. approved strategy .-> Q[Decision Engine]
```

```mermaid
sequenceDiagram
 participant Data as Versioned data
 participant Engine as Replay
 participant Strategy as Synthetic strategy
 participant Risk as Future accepted risk adapter
 participant Evidence as Validation evidence
 Data->>Engine: Event and availability time
 Engine->>Strategy: Current event only
 Strategy-->>Engine: Synthetic order
 Engine->>Risk: Future scoped decision request
 Risk-->>Engine: Decision and rule evidence
 Engine->>Engine: Later quote, fill, account and equity
 Engine->>Evidence: Ledger, assumptions and metrics
```

Current code receives accepted `MarketEvent` instances, invokes a callback and emits fills and equity in memory. There is no financial authority connection. Adapt Data Factory `Tick.available_at` into `MarketEvent.received_at`, retaining ID, instrument, source, quality and manifest digest. Canonical daily Parquet adapters must stream bounded row groups and preserve availability basis. Price-time causality must not infer an observed receipt from an event-time proxy.

Future integration should bind a candidate strategy revision and parameter hash to each run, submit simulated risk facts through the existing PolicyLedger and rule evaluator using isolated copied synthetic stores, retain every refusal and approved revision, and persist fills as non-executable fixtures. No second drawdown or prop-rule engine should be created. Connect validated results to the lifecycle only after its contract and review process exist.

On the i5/16 GB host this implementation uses one worker and a supplied in-memory list. It keeps output and pending orders in memory, so space grows with events and orders. The four five-event-or-smaller tests complete in under a second of pytest test time on the existing environment. This is no capacity measurement. No scans, RSS profiling or performance benchmark were run. GPU acceleration is not used.


The optional risk callback is an explicit synthetic test seam. It has no access to accepted ledger authority unless an adapter is separately implemented and reviewed.
