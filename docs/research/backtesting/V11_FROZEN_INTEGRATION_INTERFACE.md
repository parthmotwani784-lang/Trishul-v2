# V11 frozen research interface — local integration handoff

Research base: V11 local commit `d4a88159fd6e4e910d8ea33097a8aeb33a91640f`; accepted-main cumulative base remains `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. This final correction freezes the **local synthetic research engine** for independent review and Night Backtester interface integration. It is not an official phase gate, production authority, historical-data approval or broker adapter.

## Corrections

`validation_v8.validate_actual` now checks the union of required higher-timeframe sources across its primary and sensitivity candidates and supplies each replay only that candidate's sources. `walk_forward_select` does the same for its predeclared candidate set. Missing or extra higher streams fail closed. Base instrument/timeframe must still match across a selection or sensitivity set.

Both validation paths accept `decision_start` as an absolute index into the supplied primary bar tuple. Bars before that index feed feature warm-up only. Training, test, stress and sensitivity scores use only bars at or after the boundary. Returned fold bounds are absolute indices into the original input. Jobs forward `ScreenWindow.decision_start` to validation. A valid decision partition must contain at least six completed bars and satisfy the declared train/test lengths. The source chronology and declared session gaps are checked across the full tuple before partitioning.

## Stable local adapter surface

| Contract | Behavior |
| --- | --- |
| `ResearchJob(...)` | In-process runtime envelope with a deterministic lazy `candidate_factory`, bounded `ScreenWindow`, exact candidate count, synthetic instrument/account economics, explicit optional higher bars, local checkpoint path, train/test/step, replay budget and `candidate_source_id`. |
| `ResearchJob.to_record()` | JSON-serializable `trishul.research.job.v1` manifest. Includes job/source IDs, window ID/scope/count/decision boundary/digest, expected candidate count, instrument/account configuration digests, higher-stream digests, exact economics strings, validation configuration and replay budget. The callable and data bytes are deliberately supplied separately by the orchestrator. |
| `ResearchJob.from_record(record, *, window, candidate_factory, candidate_source_id, instrument, account, checkpoint_path, higher_bars)` | Resolves local runtime objects and rejects schema, source-ID, window/data, economics or configuration mismatches before executing. A record is a binding manifest, not a self-contained data transfer or authorization token. |
| `run_research_job(job)` | Lazy iterator of one `trishul.research.result.v1` JSON-serializable result per candidate in declared order. Each result has `job_id`, candidate identity/configuration digest, preliminary `screen`, optional `economic`, optional `validation`, `eligibility` and nullable `deferred_reason`. |

Financial values in results retain exactness as `{"fraction": [numerator, denominator]}` or `{"decimal": "value"}`. Tuples become JSON arrays. Consumers must not coerce these to binary floats for risk or performance decisions. `screen` may be `rejected`, `event_replay_required` or `deferred`; it is preliminary only. Candidate replay occurs for vector-unavailable and unsupported-predicate deferrals while budget remains. `insufficient_feature_warmup`, `economic_replay_budget` and `insufficient_validation_trades` stay explicitly deferred. An economic or validation result is never fabricated for a deferred stage. A valid positive validation result is labeled `awaiting_independent_review`, never automatically approved.

The checkpoint contains screening evidence only. Its configuration digest binds the serialized job manifest, and the existing checkpoint checks also bind dataset, decision boundary, engine version, candidate identity/configuration and payload digest. Reopen reruns economic replay and validation. The external orchestrator owns candidate-source resolution, scheduling, cancellation, final result storage, resource controls, retry policy and authentication. A Python generator is not portable across processes; its stable source ID and deterministic output order must be supplied and verified by the caller. This interface does not introduce another orchestration loop or require Kaggle.

## Verification and freeze scope

Focused serial regressions: **27 passed in 1.70 seconds**, including mixed single/M5 selection and sensitivity validation, predecision exclusion from train/test/stress/sensitivity scoring, JSON job/result round trips, source/dataset mismatch rejection and deferred warm-up/budget outcomes. Final complete serial research selection: **187 passed in 7.56 seconds** on pinned Python 3.14.11, one worker; Ruff and `git diff --check` passed. These are bounded synthetic fixture outcomes, not historical, capacity, live or broker proof.

The research engine is **frozen locally at the final V11 correction commit** after these tests. Further changes require a new explicit owner request and review. No push, merge, official phase advancement or change to Claude's worktree has occurred.

Open gates: authenticated market calendars and feedback, durable economic state across folds, secure holdout isolation, accepted Guardian/F1/F2 integration, production backend, 1,000-candidate capacity and historical/live evidence. The job manifest and payload checksum provide provenance/integrity checks in this local experiment, not adversarial authentication or physical durability.
