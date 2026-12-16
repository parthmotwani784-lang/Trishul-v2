# V6 research, runtime and feedback paths

Solid boxes below are implemented synthetic research prototypes unless labeled accepted or planned. A24 is an owner-approved direction, not accepted production wiring.

```mermaid
flowchart LR
  subgraph Research[Independent research process: synthetic]
    KB[Knowledge choices] --> V[Vishnu bounded component combinations]
    DF[Synthetic Data Factory view] --> V
    V --> CR[Candidate registry]
    CR --> SC[Composed strategy screening]
    SC --> BT[Economic simulator]
    BT --> AN[Close fragments and liability]
    AN --> VF[Train/validation evaluation]
    VF --> IA[Independent approval: planned]
    SC --> FB[Structured rejection feedback]
    FB --> V
  end
  subgraph Future[Future operational path]
    IA -. reviewed publication .-> AR[Approved registry: planned]
    BR[Brahma live data and rule coordination: A24] --> FF[Shared causal features: prototype]
    AR --> SR[Preloaded strategy runtime: offline prototype]
    FF --> SR
    SR --> S[Typed signals]
    S --> DE[Decision Engine: accepted boundary]
    DE --> MA[Multi-Account Manager: accepted]
    MA --> RA[Risk Authority and Guardian: accepted]
    RA --> DI[Durable intent: accepted]
    DI --> SH[Shiva: planned]
    SH --> RC[Broker reconciliation: planned]
    RC -. actual exposure feedback .-> SR
  end
  Research -. no synchronous live dependency .-> Future
```

```mermaid
sequenceDiagram
  participant M as Completed market bar
  participant R as V6 runtime
  participant A as Account A
  participant B as Account B
  participant C as Account C
  participant X as Synthetic execution feedback
  M->>R: sequence, source/availability times
  R->>R: shared feature and strategy conditions
  R-->>A: BUY signal (actual remains zero)
  R-->>B: BUY signal (actual remains zero)
  R-->>C: BUY signal (actual remains zero)
  X-->>A: accepted, authorized, submitted, complete fill
  X-->>B: accepted, order rejected
  X-->>C: accepted, authorized, submitted, partial fill
  Note over A,C: Actual: A 1/10, B 0, C 1/20; C pending 1/20
  X-->>C: cancellation preserves filled exposure
  X-->>A: stop closure
  X-->>C: take closure
```

```mermaid
flowchart TD
  Feed[Market event] --> Valid{Sequence, completion, freshness valid?}
  Valid -- yes --> Warm{Features warm?}
  Warm -- yes --> Signal[Account-scoped signal only]
  Warm -- no --> Wait[No new-risk signal]
  Valid -- no --> Block[Block new risk and require feed recovery]
  Signal --> Feedback{Authenticated feedback in future}
  Feedback -- accepted / authorized / submitted --> Pending[Pending execution]
  Pending -- partial fill --> Partial[Actual partial exposure + pending remainder]
  Pending -- complete fill --> Filled[Actual reconciled exposure]
  Pending -- rejection after submission / contradiction --> Quarantine[Quarantine, preserve uncertainty]
  Partial --> Protect[Protective closure remains available]
  Filled --> Protect
  Block --> Protect
  Quarantine --> Review[Explicit reviewed reconciliation]
```
