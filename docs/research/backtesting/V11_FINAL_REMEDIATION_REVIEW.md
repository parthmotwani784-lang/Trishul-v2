# Final targeted research-engine remediation — local review

Base: accepted main `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`.
Starting research commit: V10 `929a7471fa68c0e62311419d49088d8e7ab33427`.
Scope: synthetic independent research only. A24 remains intact. This report proposes no official phase change.

## Corrections and evidence

| Finding | Correction | Focused synthetic evidence |
| --- | --- | --- |
| A screening batch containing M1-only and M1+M5 candidates passed the same higher-stream map to both, causing the M1-only replay to reject the extra stream. | `pipeline_v6.screen_composed` checks that the supplied map equals the batch's required scope union, then passes each candidate only its own required streams. Missing/extra streams fail closed. | `test_mixed_single_and_multi_timeframe_economic_batch`; research-job mixed-batch test. |
| V10 checkpoint restoration trusted the JSON payload and lacked an engine/configuration schema binding. | `scalable_screen.BatchCheckpoint` now binds plan, dataset and decision boundary, screening configuration, engine version, candidate identity, semantic fingerprint and candidate configuration digest. Each stored payload has a SHA-256 digest and strict shape/value checks on restore. Legacy schema is rejected for reviewed migration; no silent repair. | `test_checkpoint_binds_config_engine_and_payload`, `test_legacy_checkpoint_requires_reviewed_migration`, V10 resume tests. |
| Strict cadence rejected declared market closures. | `SessionGap(previous_at, next_at, "market_closed")` allows only a specifically declared, aligned missing interval. `validate_completed_batch`, Parquet projection, feature tape, economic replay and validation accept that declaration. All undeclared or mismatched gaps still fail closed. | `test_explicit_session_gap_flows_through_screen_replay_validation`, `test_parquet_projection_requires_the_same_declared_gap`, existing missing-cadence tests. |
| External scheduling lacked one typed entry point. | `ResearchJob`/`run_research_job` adapts an existing lazy VISHNU candidate factory to bounded shared screening, candidate-specific economic replay and unsealed chronological validation. It yields structured per-candidate screen/economic/validation and review eligibility. | `test_research_job_connects_generation_screen_replay_and_validation`, `test_research_job_reaches_actual_validation_without_promotion`. |

Serial research selection on pinned Python 3.14.11: **183 passed in 6.46 seconds**, one worker. Ruff passed; `git diff --check` passed. These are small synthetic tests, not historical, live, broker, capacity or Kaggle evidence. V10 baseline was 176 passed.

## Night Backtester adapter contract

An external orchestrator supplies a unique job ID, one immutable `ScreenWindow` of 6–512 UTC bars, a lazy deterministic `candidate_factory`, exact declared candidate count, synthetic instrument/account economics, explicit higher-timeframe streams, validation train/test/step, replay budget and a local SQLite checkpoint path. It consumes the iterator returned by `run_research_job`; each row contains candidate identity, preliminary screen outcome, optional economic result, optional validation result and review eligibility. A screening rejection is never treated as a financial performance result. Vector deferral proceeds to economic replay while budget remains. The adapter does not open historical archives, sealed holdout, Kaggle, brokers or accepted authority modules. Local VISHNU generators and standalone workflows remain usable directly.

The checkpoint stores screening results only; economic replay and validation rerun after restart. Configuration changes require a new checkpoint path or explicit reviewed migration. The stored SHA-256 digest detects accidental payload corruption, not malicious edits to both payload and digest or physical power-loss durability. The single-writer SQLite file is experimental evidence. An external scheduler must enforce its own job authorization, source identity, resource limits, retries, final result persistence and process isolation. No duplicate orchestration service was introduced.

## Remaining blockers and review gate

- A declared `market_closed` gap is an explicit synthetic assertion. It is not verified against an authenticated venue calendar; real holidays, DST/session transitions and feed completeness remain open. Features retain prior history across a declared closure; session-specific reset semantics need an approved rule.
- Validation resets simulated economic state between partitions. No cross-fold portfolio state continuity, secure holdout isolation, accepted Guardian/F1/F2 integration, authenticated feedback, broker parity, production storage decision or 1,000-candidate capacity measurement is claimed.
- The V10 exact vector pass remains a conservative no-entry prefilter. Full risk, costs, lifecycle and eligibility require the event-driven replay and owner review.

Next gate: independent review of the local commit and cumulative patch. Freeze this research engine **after successful review**; no automatic freeze, integration, push, merge or phase advancement is implied by this deliverable.
