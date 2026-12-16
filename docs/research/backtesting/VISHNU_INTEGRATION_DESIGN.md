# Vishnu integration design

```mermaid
flowchart LR
 K[Versioned concept catalogue] --> C[Lazy combinations]
 C --> F[Compatibility filter and canonical ID]
 F --> R[Research candidate registry]
 D[Shared Data Factory] --> Q[Scoped research query]
 Q --> P[Pattern and regime discovery]
 P --> R
 R --> S[Screening]
 S --> T[Research failure feedback]
 T --> C
```

Rule generation consumes versioned component choices without market data. Components can describe ICT, SMC, indicators, entry, confirmation, exit, stop, take, risk/reward, session, timeframe, instrument, regime and position management. In this prototype they are sorted string pairs with deterministic SHA-256 IDs. `combinations` yields lazily, removes duplicate choices and takes a compatibility callback. It holds the input option lists and does not build the cross product. Actual syntax, semantic compatibility, concept taxonomy and versioned approved lifecycle are unimplemented. No strategy logic or ROLEX code was imported.

Data-driven research may request only research-labelled views. Discovery output must bind code version, data manifest, cutoff and configuration. The callback currently receives a path selected by the caller and is not an access-control security boundary. A genuine service must enforce rights independently and prevent holdout exposure. Research failures may feed proposal generation. Holdout outcomes must remain sealed from iterative feedback.


The synthetic discover_mock reads at most 10,000 already scoped bars and emits an observation-only candidate. It does not infer a trading rule.
