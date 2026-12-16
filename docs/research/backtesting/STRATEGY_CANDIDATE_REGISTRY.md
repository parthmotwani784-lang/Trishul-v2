# Strategy candidate registry

`Strategy` provides a version, rule or data generator, sorted component configuration, instrument, timeframe, feature requirements, resolution, synthetic risk configuration and lineage. The SHA-256 identity hashes canonical JSON. The in-memory `Registry` deduplicates identical strategy and dataset associations and rejects a conflicting association under the same strategy ID. It accepts only research-labelled datasets.

Screening, backtest and validation results, rejection rationale, attempts, approval and immutable audit records are not yet stored. The current identity includes lineage but does not include dataset identity in the strategy ID; a second dataset association is refused. A durable design should separate a canonical strategy definition ID from many immutable evaluation IDs containing dataset, data cutoff, assumptions and engine versions. Experimental states can be proposed, screened, deferred, rejected and awaiting review. No state implies an approved strategy or promotion.

```mermaid
flowchart LR
 P[Proposed] --> S[Screened or deferred]
 S --> B[Backtested]
 B --> V[Validation evidence]
 V --> H[Human review]
 H --> A[Approved registry under future governance]
 V --> R[Rejected research candidate]
```

