# Offline runtime prototype and proposed live architecture

The implemented runtime is an in-process, completed-bar evaluator. It preloads immutable definitions and fixture approvals, shares one bounded rolling feature per `(instrument,timeframe,period)`, evaluates the two supported modes, and emits typed signals. Historical and offline-live modes call exactly the same method. No broker or accepted financial authority is connected.

```mermaid
flowchart LR
  subgraph Research[Research process: experimental]
    K[Knowledge choices] --> V[Vishnu bounded rule generator]
    D[Synthetic Parquet Data Factory view] --> C[Vishnu synthetic calibration]
    V --> R[Candidate Registry]
    C --> R
    R --> S[Actual signal screen]
    S --> B[Event simulator]
    B --> A[Fragment analytics]
    A --> F[Train/validation report]
    F --> I[Independent approval: proposed]
  end
  subgraph Live[Offline live prototype / future governed path]
    AR[Reviewed strategy registry: proposed] --> W[Preloaded strategy runtime]
    MD[Brahma live data role: proposed ADR] --> FE[Shared causal feature semantics]
    FE --> W
    W --> SG[Strategy signals]
    SG --> DE[Decision Engine: accepted contract]
    DE --> MA[Multi-Account Manager: accepted]
    MA --> RA[Risk Authority and Guardian: accepted]
    RA --> O[Durable intent: accepted boundary]
    O --> SH[Shiva: planned]
  end
  I -. reviewed publication only .-> AR
```

```mermaid
sequenceDiagram
  participant M as Completed synthetic bar
  participant F as Incremental feature stream
  participant S as Executable strategy
  participant D as Synthetic decision
  participant L as Economic simulator
  M->>F: ordered bar, availability time
  F-->>S: causal rolling mean and state digest
  S-->>D: typed signal, expiry and proposal
  D->>D: dedupe, freshness, account eligibility
  D->>L: account-specific simulated order
  L->>L: quote, stop risk, policy, margin, liability
  L-->>D: synthetic fill / cancel / close evidence
```

For future production, run research and live evaluation in separate processes with independent resource budgets. A bounded market-event queue needs explicit replay sequence, staleness and gap handling; overload must stop new-risk signals while protective authority remains available. Feature caches need bounded per-instrument/timeframe state and warm-up after restart. The active runtime should never query research, historical scans or validation synchronously. Monotonic timestamps should mark ingest, feature complete, evaluate, publish, decision, authorization, submit and broker acknowledgment. Measure p50/p95/p99/max, queue depth, expirations and resources before any SLA. Approximately 10 ms is illustrative, not an accepted gate.

Atomic activation needs compatibility verification, warm-up, shadow observation, independent deployment authorization, a version fence and transition of open-position exit ownership. Version rollback or suspension must not abandon protective exits or duplicate new entries. Account-independent market signals may be reused; account-dependent strategy state needs account isolation. No such production deployment behavior is implemented here.
