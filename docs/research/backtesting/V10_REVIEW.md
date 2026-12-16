# V10 independent research engine scalability review

Starting point: local V9 commit `f3041bcb4845acd82cf60082219fbb7a4e6c7184`; cumulative accepted-main base `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. Work stays in the isolated research branch. A24 and production financial authority boundaries are unchanged.

## Defects reproduced and corrected

Five focused tests initially failed against V9: training evidence received after the test source start was not explicitly rejected; `step < test` reused test observations; M5-spaced rows were accepted as an M1 batch; a 200-period strategy had no test-partition feature warm-up; and real/tick volume could mix inside one feature stream. The same tests pass after the corrections.

| Correction | Research boundary and test |
| --- | --- |
| Validation chronology | `validate_actual` and `walk_forward_select` validate full ordered completed-bar cadence and availability before replay. Train evidence must precede the next test source event. |
| Overlapping tests | Both validation paths skip candidate folds whose test starts before the prior test ends. No test observation is scored twice merely because `step < test`. Skipped folds reduce coverage and are not silently counted as independent samples. |
| Timeframe identity | `Bar` can carry explicit timeframe; Parquet projection checks it against the dataset. Replay and feature tapes require aligned, contiguous primary and higher completed-bar intervals. Mixed or missing intervals fail closed. |
| Long-period warm-up | `Runtime.prewarm_market` updates causal features and source state without emitting signals or orders. Test replay takes only earlier bars as warm-up. Crossovers formed solely in higher-timeframe warm-up are consumed before test evaluation. |
| Volume provenance | Completed-bar batches, Parquet research projection, shared feature factory and individual volume streams reject changes between real, tick and missing volume modes. Rejection occurs before a shared factory updates any stream for that bar. |

## Shared screening

`FeatureTape` binds one instrument, timeframe and at most 512 synthetic completed bars to an immutable digest. It caches at most 64 feature columns by full `FeatureSpec` by default and evicts least recently used columns. Identical features requested by several candidates are calculated once while cached. `vector_screen_candidates` uses installed PyArrow decimal compute kernels for exact `feature_above`/`feature_below` predicates, reuses identical predicate masks, and combines simple AND/OR entry expressions across bars. Each Decimal vector is checked by exact round-trip before use. A verified no-entry predicate is rejected; any candidate with a possible entry requires the existing event-driven financial replay. Unsupported predicates, insufficient warm-up and unrepresentable decimal vectors are deferred, never treated as accepted or as profitable.

```mermaid
flowchart LR
  W[Bounded synthetic window] --> T[FeatureTape / exact Decimal columns]
  G[Lazy candidate grid] --> B[Bounded batches]
  T --> V[Arrow predicate masks]
  B --> V
  V --> R{Exact result}
  R -->|No possible entry| X[Structured preliminary rejection]
  R -->|Possible or uncertain| E[Existing event replay required]
  B --> C[SQLite synthetic checkpoint]
  C --> B
```

`screen_batches` accepts a lazy predeclared plan of up to 100,000 candidates, processes at most 64 candidates per batch, removes semantic duplicates even when generated component keys differ, and commits each structured outcome to a local SQLite checkpoint. Resume verifies plan ID, expected candidate count, dataset/decision boundary digest, position, candidate identity and fingerprint. `screen_windows` consumes one bounded window at a time, with an explicit warm-up/decision boundary and a separate checkpoint per window. A synthetic 2,048-combination grid was sampled lazily for three candidates; a 70-candidate bounded batch test exercised multiple batches. Neither is a throughput or memory benchmark for 1,000+ full replays.

## Remaining blockers

The new vector pass is preliminary only; it does not compute trade P&L, exposure, Guardian state or final eligibility. Financial conclusions still require full synthetic event replay and later accepted risk/Guardian integration. Partition replay resets economic account state; warm-up transfers feature history only, so open positions and liabilities do not carry into test windows. Strict contiguous cadence needs an approved session/gap contract before real historical data. Volume mode consistency does not authenticate broker/source quality. Checkpoints are local single-writer synthetic evidence, not a selected production backend or proven physical-power-loss recovery. Large candidate plans, Kaggle overnight operation, resource isolation, secure holdout and historical data remain untested. No dependency, broker connection, push, merge or phase advancement occurred.

The feature-column cache is memory-only and is rebuilt after a process restart; the checkpoint preserves completed candidate outcomes and their provenance. Windows are reported separately and are not automatically combined into a trade-level result.

Next gate: independent review of V10 commit, cumulative patch, synthetic evidence and blockers.
