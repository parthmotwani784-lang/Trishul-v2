# VISHNU Screening and Validation Design — V3

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — strategy screening and validation (V3)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V3 strategy screening and validation workflows for VISHNU. Design document only — no product code. Reuses existing baseline screening/validation; where the baseline lacks a capability, the design proposes an adapter or a separately gated extension, never a new engine.

## 2. Existing baseline contracts reused (V3)

| Capability | Source | Reuse decision |
|---|---|---|
| Buy-hold screen proxy | `research_factory.py: screen()` | Reuse unchanged |
| Batch screen + rank | `research_factory.py: screen_batch()` | Reuse unchanged |
| Sensitivity / bounded parameter sets | `research_factory.py: sensitivity()` | Reuse unchanged |
| Vectorized pre-screen + fingerprint + dedup | `scalable_screen.py: ScreenWindow, semantic_fingerprint(), FeatureTape, BatchCheckpoint, screen_batches(), screen_windows()` | Reuse unchanged |
| Research job + lazy outcomes | `research_job.py: ResearchJob, run_research_job()` | Reuse unchanged |
| Walk-forward + Monte Carlo + stress | `validation_v8.py: validate_actual()` | Reuse unchanged |
| Purge/embargo split | `research_factory.py: partitions()` | Reuse unchanged |
| Walk-forward windows | `research_factory.py: walk_forward()` | Reuse unchanged |
| Bootstrap blocks | `research_factory.py: bootstrap_blocks()` | Reuse unchanged |
| Trade metrics | `research_factory.py: trade_metrics()` | Reuse unchanged |
| Return ratios | `research_factory.py: return_ratios()` | Reuse unchanged |
| Immutable validation journal | `validation_registry.py: ValidationRegistry` | Reuse unchanged |
| Leakage check | `validation_v3.py: leakage()` | Reuse unchanged |
| Night Backtester eligibility | `src/night_backtester/contracts/research.py: Eligibility` {screened,rejected,deferred,awaiting_independent_review,validated} | Reuse unchanged |

## 3. V3 screening design

### 3.1 Candidate configuration identity

Each candidate is bound to a content-addressed identity:
- `research_factory.Strategy.id` (SHA-256 of canonical JSON) for rule strategies.
- `strategy_v5.ExecutableStrategy.configuration_digest` + `identity` for executable strategies.
- `strategy_v6.ComposedStrategy.identity` + `configuration_digest` for composed strategies.
- `scalable_screen.semantic_fingerprint(candidate)` dedups by executable proposal (ignores research name/version).

VISHNU records candidate identity + configuration digest in every result.

### 3.2 Parameter search and combinations

`research_factory.combinations(options, instrument, timeframe, compatible)` lazily enumerates rule-only configurations without opening a dataset. `sensitivity(configurations, evaluate, limit=32)` runs a predeclared bounded parameter set and preserves every result. `strategy_v5.rule_candidates()` and `calibrated_candidate()` generate bounded candidates (limit 1–128).

Design: VISHNU parameter search is bounded (max 128 per batch, max 100000 per plan per `screen_batches` `max_candidates`), deterministic, and dataset-free at generation time.

### 3.3 Deterministic seeds

`bootstrap_blocks(values, block, samples, seed)` and `trade_sequence(profits, seed, samples)` use explicit `random.Random(seed)`. `V11GenerationConfig.seed = 42`. All research jobs declare a seed.

Design: VISHNU requires an explicit seed for every randomized operation (bootstrap, Monte Carlo, trade-path stress). No implicit randomness.

### 3.4 Research budget and bounded candidate counts

`scalable_screen.screen_batches` enforces `batch_size` (1–64), `expected_candidates` (1–max_candidates <= 100000), and raises if the plan ends before the declared count or exceeds it. `screen_windows` bounds `max_windows` (1–10000). `research_job.ResearchJob.expected_candidates` (1–100000), `max_replays` (1–32).

Design: VISHNU research is bounded by declared candidate counts, batch sizes, windows, and replay budgets. Unbounded sweeps are rejected.

### 3.5 Deduplication of equivalent configurations

`semantic_fingerprint` ignores research name/version while retaining every executable proposal. `screen_batches` rejects a fingerprint already in `seen` as `status="rejected"`, reason `duplicate_candidate`, engine `deduplication`. `BatchCheckpoint.get` rejects candidate order/identity changes on resume.

Design: VISHNU dedups candidates by semantic fingerprint; duplicate candidates are rejected, not re-evaluated.

### 3.6 Chronological train/validation/out-of-sample separation

`research_factory.partitions()` enforces strict `train_end < validation_end < test_start`, purging observations crossing boundaries and embargoing until `test_start`. `validation_v8.validate_actual()` uses non-overlapping folds via `_nonoverlapping_folds` (walk_forward, anchored=False), max 8 folds, `decision_start` boundary; bars before `decision_start` feed warm-up only.

Design: VISHNU segments chronologically only. No random cross-partition leakage.

### 3.7 Walk-forward validation

`research_factory.walk_forward(count, train, test, step, anchored)` yields `(start, middle, end)` folds. `validation_v8` caps at 8 folds and replays train/test per fold via `simulate_composed`.

Design: VISHNU walk-forward is bounded (≤8 folds), anchored or rolling, with `step` progression.

### 3.8 Purging and embargo

`partitions()` assigns crossing observations to `purged` (excluded from scoring). `validation_v8._nonoverlapping_folds` skips folds where `middle < previous_test_end`.

Design: VISHNU purges overlapping labels/holding periods and embargoes until `test_start`. Purged data is never scored.

### 3.9 Multiple instruments and market regimes

Each `ScreenWindow` / `Dataset` is single `(instrument, timeframe)`. `scalable_screen.screen_windows` iterates windows, each with its own checkpoint file. `FeatureTape` validates all candidates match `tape.instrument`/`tape.timeframe`.

Design: VISHNU runs one instrument/timeframe per job/window; multi-instrument research is a set of independent jobs, never a blended pool.

### 3.10 Trading-cost and slippage assumptions

`research_factory.screen(closes, cost=...)`. `research_job.ResearchJob` carries `spread`, `max_fill`, `portfolio_limit`. `validation_v8.validate_actual(spread, max_fill, portfolio_limit, stress_spreads=...)` tests cost sensitivity.

Design: VISHNU cost/slippage assumptions are explicit per job (spread, max_fill, portfolio_limit) plus optional stress spreads. No hidden cost model.

### 3.11 Rejected and incomplete runs

`screen()` returns `status="deferred"` for unsupported models or insufficient data; `screen_batch` ranks `rejected` before `screened`. `run_research_job` yields `eligibility` {rejected, deferred, awaiting_independent_review} with `deferred_reason` {insufficient_feature_warmup, economic_replay_budget, insufficient_validation_trades}. `Eligibility` enum includes `screened`, `rejected`, `deferred`, `awaiting_independent_review`, `validated`.

Design: VISHNU records every rejection and deferral with a reason; an economic or validation result is never fabricated for a deferred stage.

### 3.12 Selection bias and multiple-testing controls

`semantic_fingerprint` dedups equivalent configurations. `screen_batches` ranks results but makes no profitability claim (`screen` is a buy-hold proxy, "no P&L claim"). `validate_actual` returns fold-level metrics, not a single aggregated score.

Design: VISHNU does not use out-of-sample results to repeatedly tune the same candidate and then classify the dataset as untouched. Research exploration, validation, and final qualification evidence remain distinct.

### 3.13 Reproducible result aggregation

`BatchCheckpoint` binds results to `candidate.identity`, `configuration_digest`, and payload SHA-256; resume verifies digests. `research_job.to_record()` / `from_record()` produce a deterministic `trishul.research.job.v1` manifest (rejects on mismatch). `reproducible_report()` (validation_v3) hashes strategy+dataset+seed+metrics+attempts.

Design: VISHNU aggregates results bound to exact digests; re-run of the same manifest yields identical results.

## 4. V3 validation design

### 4.1 Validation stages

`validation_v8.validate_actual()` performs, per candidate:
1. Chronology validation (`validate_completed_batch`).
2. Exact higher-timeframe source union check (required == supplied, fail closed).
3. Walk-forward folds (≤8): train replay + test replay per fold via `simulate_composed`.
4. Trade-profit aggregation across folds.
5. Bootstrap blocks (Monte Carlo, seed, block=min(3,len), samples=16).
6. Parameter sensitivity (≤8 sensitivity candidates, exact higher-stream union).
7. Execution stress (≤8 stress spreads >= base spread).

Output: fold bounds, marked_net, max_equity_drawdown, complete_trades, complete_trade_net, open_liability, signals, trade_profits, Monte Carlo paths.

### 4.2 Out-of-sample separation

Test folds use bars at or after `decision_start`; bars before feed warm-up only. `decision_start` is an absolute index; validation accepts `0 <= decision_start <= len(bars) - 6`.

### 4.3 Eligibility verdict

`run_research_job` assigns:
- `rejected` — screen rejected, or economic rejected, or validation complete_trade_samples == 0 and not eligible.
- `deferred` — insufficient_feature_warmup / economic_replay_budget / insufficient_validation_trades.
- `awaiting_independent_review` — validation eligible (never automatically approved).

A valid positive validation result is labeled `awaiting_independent_review`, never automatically approved.

## 5. Stop point

V3 screening and validation design complete: identity, bounded search, seeds, budgets, dedup, chronological separation, walk-forward, purge/embargo, multi-instrument, cost assumptions, rejection handling, selection-bias controls, reproducibility, and validation stages all mapped to baseline contracts. No product code. Proceed to design documents 7–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
