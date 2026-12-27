# VISHNU Frozen V11 Integration Design — V2

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — feature and frozen-V11 engine integration (V2)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V2: reuse of the existing Shared Feature Factory and frozen V11 engine interfaces for VISHNU, plus the adapter boundaries through which VISHNU consumes them. This is a design document only — no product code, and no modification to frozen V11 source, parameters, fixtures, behavior, or freeze manifests.

VISHNU integrates with frozen V11 **through adapters only**. All screening, economic replay, and validation are delegated to the frozen engine via `run_research_job()` / `V11JobExecutor` / `V11ResearchEngine`.

## 2. Existing baseline contracts reused (V2)

| Capability | Source | Reuse decision |
|---|---|---|
| Feature spec + stream + factory | `shared_features.py: FeatureSpec, FeatureStream, SharedFeatureFactory, Tick, CompletedBarAggregator` | Reuse unchanged |
| Composed strategy + component vocabulary | `strategy_v6.py: ComposedStrategy, Component, Expr` | Reuse unchanged |
| Executable strategy + signal + approval | `strategy_v5.py: ExecutableStrategy, Signal, Approval, StrategyRuntime` | Reuse unchanged |
| Research factory primitives | `research_factory.py: Bar, Dataset, SessionGap, features(), screen(), discover_mock()` | Reuse unchanged |
| Completed-bar validation | `pipeline_v6.py: validate_completed_batch(), simulate_composed(), fixture_approval()` | Reuse unchanged |
| Vectorized screen + checkpoint | `scalable_screen.py: ScreenWindow, FeatureTape, BatchCheckpoint, screen_batches()` | Reuse unchanged |
| Research job + lazy outcomes | `research_job.py: ResearchJob, run_research_job()` | Reuse unchanged (VISHNU bridge) |
| Walk-forward + Monte Carlo + stress | `validation_v8.py: validate_actual()` | Reuse unchanged |
| Trade attribution | `trade_analytics.py: summarize(), portfolio(), lifecycle_summary()` | Reuse unchanged |
| Frozen V11 adapter | `src/night_backtester/engine/v11_adapter.py: V11JobExecutor, V11ResearchEngine, _compute_v11_semantic_fingerprint` | Reuse unchanged (adapter only) |
| V11 strategy generator | `src/night_backtester/engine/v11_strategy_generator.py: V11StrategyGenerator, V11GenerationConfig` | Reuse unchanged |
| Night Backtester contracts | `src/night_backtester/contracts/research.py: ResearchDataset, ResearchStrategy, ResearchJob, ResearchOutcome, Eligibility, MorningReport` | Reuse unchanged |
| Night Backtester orchestrator | `src/night_backtester/orchestrator.py: NightOrchestrator, OrchestratorConfig` | Reuse unchanged |
| A24 runtime/registry | `src/trishul/a24/runtime.py: LiveRuntime`; `registry.py: StrategyRegistry` | Reuse unchanged (handover target) |

## 3. Frozen-engine boundary (preserved)

| Item | Rule |
|---|---|
| Frozen V11 source | Preserved unchanged at `research/backtesting/*` and `src/night_backtester/engine/v11_adapter.py` |
| V11 freeze commit | Local commit `d4a88159fd6e4e910d8ea33097a8aeb33a91640f` (per `V11_FROZEN_INTEGRATION_INTERFACE.md`) |
| V11 parameters/fixtures/behavior/manifests | Not modified |
| V11 integration path | Adapter-only: `vishnu` → `V11JobExecutor`/`V11ResearchEngine` → `run_research_job()` |
| V11 behavioral preservation | Existing tests `test_v11_final.py`, `test_v11_freeze.py` |

No V11 source is copied, ported, or altered. VISHNU does not become a V11 replacement or a "VISHNU-lite" backtesting engine.

## 4. V2 feature integration design

### 4.1 Feature configuration

VISHNU configures features through `FeatureSpec` (40 supported indicators; bounded periods; `max_bars <= 4096`). One `FeatureStream` per `(instrument, timeframe, spec)` via `SharedFeatureFactory.register()`. Capacity bounded by `max_streams` (1–4096).

Design: VISHNU feature configuration is a set of `FeatureSpec` instances, each bound to a `FeatureKey` (dataset version/lineage/partition/implementation/parameters/window) via `research_factory.feature_key()`.

### 4.2 Feature lineage

Every feature column is keyed by `FeatureKey`. VISHNU records feature lineage as part of the strategy artifact: the exact `FeatureKey` set used to produce each candidate's result.

### 4.3 Indicator and feature dependency graphs

`SharedFeatureFactory.by_scope` groups streams by `(instrument, timeframe)`. VISHNU builds per-scope dependency graphs: nodes = `FeatureSpec`, edges = shared bar input. Cross-timeframe (higher-timeframe) features are supplied explicitly as `higher_bars` (per `research_job` and `validation_v8`), never inferred.

### 4.4 Warm-up requirements

`FeatureStream.value` is `None` until the window fills. VISHNU treats pre-warmup bars as warm-up only: features `None` → no decision. `validate_actual` requires `decision_start` such that scoring uses only bars at or after the boundary; bars before feed warm-up only.

### 4.5 Missing-feature handling

Missing features (`None` values, or `LookupError("insufficient_feature_warmup")`) defer the candidate. VISHNU never substitutes an indicator. `screen_batches` records `status="deferred"` with reason `insufficient_feature_warmup`; `run_research_job` propagates `deferred_reason`.

### 4.6 Causal feature availability

Features update one completed bar at a time via `FeatureStream.update(bar)`, which rejects out-of-order/conflicting bars (`key <= last_key`). `CompletedBarAggregator` emits a bar only after the first tick of its successor. VISHNU computes features in availability-time order; `available_at <= availability_cutoff` is the causal bound.

### 4.7 Feature consistency across datasets and timeframes

`FeatureKey` includes `dataset_version`, `lineage`, `partition`, `start`, `end`, `availability_cutoff`. The same `FeatureSpec` on a different dataset version is a different lineage. VISHNU guarantees consistency by key.

### 4.8 Deterministic preprocessing

All feature math uses `Decimal` precision 80 (`localcontext`), deterministic iteration, no randomness in feature streams. Replay of the same dataset + feature specs yields identical values.

### 4.9 Strategy parameter identity and reproducible execution

`ExecutableStrategy.configuration_digest` and `identity` bind parameters to identity. `ComposedStrategy` (strategy_v6) carries components, buy/sell/exit expressions, stop/take/quantity. VISHNU reproduces engine execution only against the exact registered configuration digest.

### 4.10 Normalized result contracts

VISHNU normalizes results through baseline contracts: `screen()` dict, `screen_batch()` sorted list, `run_research_job()` `trishul.research.result.v1`, `validate_actual()` fold/replay dicts. No ad-hoc shapes.

## 5. Adapter boundaries

VISHNU adds three adapter modules (design only, no code) in `vishnu/adapters/`:

### 5.1 V11 adapter (`vishnu/adapters/v11_adapter.py` — design)

Wraps frozen V11 `run_research_job()` / `V11JobExecutor` / `V11ResearchEngine`. Translates VISHNU `ScreenWindow` + `candidate_factory` into `ResearchJob` and returns per-candidate outcomes.

- Does not duplicate V11 research logic.
- Delegates all screening/economic/validation to frozen V11.
- Binds `candidate_source_id = "local_vishnu"` (per `research_job.ResearchJob`).
- Respects `max_replays`, `higher_bars`, train/test/step, `decision_start`.

### 5.2 Night Backtester adapter (`vishnu/adapters/night_backtester_adapter.py` — design)

Adapts `NightOrchestrator` contracts to VISHNU: converts VISHNU research results into `ResearchOutcome`/`MorningReport` shapes, feeds checkpoint/resume via `SQLiteCheckpointStore`/`DuckDBResearchMemory`, uses `LocalProvider` (mock Kaggle optional).

- VISHNU is independently usable without Night Backtester.
- Night Backtester orchestrates VISHNU's interfaces; VISHNU does not duplicate scheduling.

### 5.3 A24 adapter (`vishnu/adapters/a24_adapter.py` — design)

Adapts VISHNU artifact output to A24 `StrategyRegistry` (`propose`/`approve`/`revoke`) and `LiveRuntime` (active approvals only, emits `TradeSignal`).

- No automatic promotion: research approval (VISHNU) ≠ activation (A24).
- VISHNU produces the artifact; A24 trusted reviewers decide deployment {shadow, active}.
- Account scope bounded {1..100}, unique accounts.

## 6. Data leakage prevention (V2)

| Leakage vector | Prevention (baseline) |
|---|---|
| Look-ahead bias | `CompletedBarAggregator` completed-bar emission; `FeatureStream` rejects out-of-order bars |
| Future-bar access | `available_at <= availability_cutoff` filter; `ParquetResearchView` rejects bars after cutoff |
| Training info into validation/test | `partitions()` purge/embargo; `walk_forward()` non-overlapping folds; `validate_actual` excludes pre-`decision_start` from scoring |
| Full-dataset preprocessing leakage | per-bar stream updates; no full-dataset fit/transform |
| Silent indicator substitution | `FeatureSpec.name` in supported set only; missing features defer |
| Fabricated execution | `screen()` is buy-hold proxy, "no P&L claim"; `simulate_composed`/`validate_actual` use `economic_simulator` |

## 7. Genuine V11 limitations (documented, not modified)

Cited from `V11_FINAL_REMEDIATION_REVIEW.md` and `V11_FROZEN_INTEGRATION_INTERFACE.md`:
- Declared `market_closed` gap is a synthetic assertion; not verified against an authenticated venue calendar; real holidays, DST/session transitions, feed completeness open.
- Validation resets simulated economic state between partitions; no cross-fold portfolio state continuity, secure holdout isolation, Guardian/F1/F2 integration, authenticated feedback, broker parity, production storage decision, or 1,000-candidate capacity measurement.
- V10 exact vector pass is a conservative no-entry prefilter; full risk/costs/lifecycle/eligibility require event-driven replay and owner review.
- Checkpoint SHA-256 detects accidental corruption, not malicious edits to both payload and digest or physical power-loss durability; single-writer SQLite is experimental.
- External scheduler must enforce its own job authorization, source identity, resource limits, retries, final result persistence, process isolation.
- No duplicate orchestration service introduced; no Kaggle requirement.

VISHNU documents these limitations; it does not silently fix them. Where V2 requires a capability the frozen engine lacks, VISHNU proposes an adapter or a separately gated extension (owner approval required).

## 8. Stop point

V2 frozen-V11 integration design complete: reuse contracts enumerated, frozen-engine boundary stated, adapter boundaries designed, leakage prevention and V11 limitations documented. No product code, no V11 modification. Proceed to design documents 6–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
