# Research architecture update

The Data Factory is a shared provider. It supplies independently scoped views to Vishnu, screening, simulation and validation. The diagram below is the proposed target and its labels do not imply implemented authority.

```mermaid
flowchart TD
 KB[Strategy Knowledge Base] --> V[Vishnu]
 DF[Shared Data Factory] --> V
 V --> CR[Candidate Registry]
 CR --> VS[Vectorized Screening]
 DF --> VS
 VS --> EB[Event-Driven Backtesting]
 DF --> EB
 FI[Firm Intelligence] --> EB
 RA[Risk Authority Interfaces] --> EB
 EB --> VF[Validation Factory]
 DF --> VF
 FI --> VF
 VF --> R[Rejected Research Candidates]
 R --> V
 VF --> A[Validated Candidates]
 A --> SR[Reviewed Strategy Registry]
 SR --> DE[Future Decision Engine]
```

The experimental data view is an explicit synthetic Parquet file reader. Production lineage, authorization and bounded partition selection remain unimplemented. The reviewed governance assigns Brahma independent prediction/regime evidence and disables execution influence until calibrated. The owner's requested future role as live data management and account-rule coordination is recorded here as a proposed change requiring an approved decision record. This workstream does not implement price prediction or live connectivity.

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

## Backtest sequence and synthetic feedback

```mermaid
sequenceDiagram
 participant F as Shared Data Factory
 participant S as Screening
 participant B as Event replay
 participant R as Risk interface
 participant V as Validation
 participant C as Candidate review
 F->>S: Scoped bars and feature version
 S->>B: Supported candidate or deferred reason
 F->>B: Available quotes and instrument evidence
 B->>R: Future scoped policy request
 R-->>B: Allow, deny or unknown
 B->>V: Fills, assumptions and outcomes
 F->>V: Isolated validation view
 V-->>S: Research-only failure feedback
 V->>C: Frozen evidence for human review
```
