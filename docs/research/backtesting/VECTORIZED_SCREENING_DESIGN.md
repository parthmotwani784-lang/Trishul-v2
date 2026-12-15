# Screening design

```mermaid
flowchart LR
 C[Bounded candidates] --> K[Compatibility]
 D[Research bars and reusable features] --> M[Preliminary model]
 K --> M
 M --> R[Ranked, rejected or deferred]
 R --> E[Event-driven replay of supported candidates]
```

`screen_batch` evaluates at most 128 candidates and ranks screened candidates deterministically by preliminary score then ID. `screen` implements only an explicitly labelled buy-and-hold synthetic proxy. It reports one assumed trade, return less a fixed approximate cost and a running return drawdown. It applies configured return and frequency thresholds. Tick-resolution candidates, feature-dependent candidates and any strategy without that explicit proxy are deferred with a reason. The implementation is a Python loop, not a vectorized NumPy engine. It makes no claim about a strategy's actual signals or execution. Parameter sets can be supplied through bounded `sensitivity`.

Future vectorized adapters must preserve feature availability, candidate lineage, account and instrument scopes, signs and costs, and must route intrabar-dependent candidates to suitable event replay rather than rejecting them based on insufficient resolution.

