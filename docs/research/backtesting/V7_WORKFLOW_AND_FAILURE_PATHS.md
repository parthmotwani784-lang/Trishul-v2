# V7 synthetic workflow and failure paths

```mermaid
flowchart LR
  K[Knowledge choices] --> V[Vishnu bounded component generation]
  D[Synthetic research Data Factory view] --> V
  V --> R[Candidate registry]
  R --> S[Complete-lifecycle simulator screen]
  S --> A[Marked equity, drawdown, open liability]
  A --> F[Chronological validation]
  F -. independent review required .-> G[Approved registry: planned]
  B[Brahma data role: A24 direction] --> M[Completed sequenced market bars]
  G --> RT[Preloaded runtime: synthetic]
  M --> RT
  RT --> SG[Account-scoped signals only]
  SG --> DE[Decision and account eligibility: accepted boundary]
  DE --> RA[Risk Authority and Guardian: accepted]
  RA --> O[Durable intent: accepted boundary]
  O --> SH[Shiva: planned]
  SH --> X[Authenticated broker feedback: planned]
  X -. actual exposure only .-> RT
  S --> E[Explicit simulator lifecycle events]
  E -. synthetic feedback .-> RT
```

```mermaid
stateDiagram-v2
  [*] --> Signal: approved strategy emits signal
  Signal --> Pending: accepted, account quantity authorized, submitted
  Signal --> Clear: signal expired before acceptance
  Pending --> Partial: cumulative partial fill
  Pending --> Filled: complete fill
  Partial --> Filled: later complete fill
  Pending --> Terminal: confirmed cancellation or order expiry
  Partial --> Terminal: confirmed cancellation or order expiry
  Pending --> Quarantine: protective close, duplicate submit, contradiction
  Partial --> Quarantine: protective close or contradictory evidence
  Quarantine --> Terminal: matching terminal evidence, quarantine retained
  Quarantine --> Reviewed: explicit reviewed reconciliation
  Filled --> Protective: stop, take, external closure
  Protective --> Clear: actual position updated
  Terminal --> Clear: no ambiguity
  Clear --> [*]
```

The synthetic runtime never uses signal expiry as proof of submitted-order termination. Quarantine blocks new risk but accepts authenticated-in-future protective and matching terminal events. `reviewed_reconcile` is a prototype seam; durable raw evidence and reviewer identity remain separate production prerequisites.
