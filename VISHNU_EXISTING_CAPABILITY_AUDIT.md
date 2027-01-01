# VISHNU Existing Capability Audit — Stage V0

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 — source-grounded audit, architecture design, implementation planning only
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-vishnu` on branch `feature/vishnu-strategy-qualification`

---

## 1. Purpose and method

This document is the Stage V0 capability audit. It inventories existing VISHNU / research / validation functionality in the verified consolidated baseline `eb60f493` and classifies every capability:

- **Reusable unchanged** — existing, frozen, usable as-is by VISHNU.
- **Existing but needs an adapter** — present but requires a reviewed adapter around an approved interface before VISHNU can consume it.
- **Existing but requires an approved extension** — present but incomplete for VISHNU; extension needs owner approval.
- **Genuinely missing** — no existing implementation; candidate for independent implementation (no product code before owner design approval).
- **Independently implementable** — missing but can be implemented by VISHNU without cross-workstream dependency.
- **Blocked by another workstream** — depends on another workstream's approved interface.
- **Deferred** — acknowledged gap, not in V1–V6 scope.

Every claim cites an actual baseline file path, class, function, contract, or test. Nothing is inferred from architecture documents alone. No product code is written by this audit.

## 2. Scope boundary

VISHNU owns:
- Research dataset suitability, feature generation/reuse, candidate strategy configurations, strategy screening, backtesting coordination, train/validation/out-of-sample separation, walk-forward validation, robustness/sensitivity analysis, trading-cost assumptions, research-result interpretation, prop-firm compatibility analysis, strategy artifact provenance, qualification/rejection evidence, approved immutable strategy handover.

VISHNU must NOT become:
- A replacement for frozen V11, a second market-data downloader, a replacement for BRAHMA/Data Factory, a separate Night Backtester scheduler, a prop-firm rule authority, a live order execution system, or a risk admission/Guardian authority.

Governing ADRs: A06 (research validation), A08 (immutable artifact approval), A10 (Brahma prediction policy), A24 (live strategy runtime). Frozen V11 source, parameters, fixtures, behavior, and freeze manifests are preserved unchanged.

## 3. Capability inventory — research stack (`research/backtesting/`)

All files below exist at baseline `eb60f493` under `research/backtesting/`. Tests are in the same directory (`test_*.py`).

| # | Capability | Source | Classification | Basis / notes |
|---|---|---|---|---|
| R1 | Dataset identity + UTC bar model | `research_factory.py` — `Dataset`, `Bar`, `SessionGap` | Reusable unchanged | Pydantic frozen models; UTC enforced; bar OHLC validity + timeframe enum {M1,M5,M15,H1}; `SessionGap` only allows `reason="market_closed"` |
| R2 | Dataset lineage/partition | `research_factory.py` — `Dataset.partition` Literal["research","validation","holdout"] | Reusable unchanged | Partition enforced at read (`ParquetResearchView` research-only; `Registry.add` rejects holdout) |
| R3 | Causal feature computation | `shared_features.py` — `FeatureSpec`, `FeatureStream`, `SharedFeatureFactory`, `CompletedBarAggregator` | Reusable unchanged | 40 supported indicators; bounded periods; causal updates; out-of-order fail closed; volume provenance pairing |
| R4 | Feature lineage key | `research_factory.py` — `FeatureKey`, `feature_key()` | Reusable unchanged | Binds dataset version/lineage/partition/implementation/parameters/time window |
| R5 | Rule-based strategy identity | `research_factory.py` — `Strategy` + `Strategy.id` (SHA-256 of canonical JSON) | Reusable unchanged | Content-addressed identity; sorted-unique components |
| R6 | Executable strategy + signal + approval | `strategy_v5.py` — `ExecutableStrategy`, `Signal`, `Approval`, `StrategyRuntime` | Reusable unchanged | `configuration_digest`/`identity`; `Approval` with reviewer/evidence_digest/deployment {shadow,active,suspended}; runtime never queries research/validation services |
| R7 | Composed-bar strategy vocabulary | `strategy_v6.py` — `Component`, `Expr`, `ComposedStrategy` | Reusable unchanged | Supported (category, operation) set; advanced feature predicates; bounded periods/lookbacks |
| R8 | Candidate generation | `strategy_v5.py` — `rule_candidates()`, `calibrated_candidate()` | Reusable unchanged | Bounded (limit 1–128); `rule_candidates` needs no historical-data service; `calibrated_candidate` research-partition only |
| R9 | Buy-hold screening proxy | `research_factory.py` — `screen()` | Reusable unchanged | Bounded; drawdown/score; deferred for unsupported models; "screening rejection is never treated as a financial performance result" (V11 remediation review) |
| R10 | Batch screening + ranking | `research_factory.py` — `screen_batch()` | Reusable unchanged | Bounded batch (1–128); sorted by status then score |
| R11 | Sensitivity / parameter sets | `research_factory.py` — `sensitivity()` | Reusable unchanged | Bounded limit 1–128; preserves every result |
| R12 | Return ratios (Sharpe/Sortino) | `research_factory.py` — `return_ratios()` | Reusable unchanged | Undefined samples yield None; Decimal precision 80 |
| R13 | Trade metrics (profit factor, win rate, expectancy) | `research_factory.py` — `trade_metrics()` | Reusable unchanged | Gross profit/loss, profit factor, win rate, expectancy |
| R14 | Purge/embargo train/validation/test split | `research_factory.py` — `partitions()` | Reusable unchanged | Strict chronological boundaries; purged bucket for overlapping intervals |
| R15 | Walk-forward windows | `research_factory.py` — `walk_forward()` | Reusable unchanged | Anchored or rolling; bounded positive windows |
| R16 | Bootstrap blocks | `research_factory.py` — `bootstrap_blocks()` | Reusable unchanged | Bounded block/samples; deterministic seed |
| R17 | In-memory research registry | `research_factory.py` — `Registry` | Reusable unchanged | Research-only; rejects holdout; scope-mismatch check |
| R18 | Immutable validation journal | `validation_registry.py` — `ValidationRegistry` | Reusable unchanged | SQLite; immutable datasets/strategies/attempts/source_identity via triggers; holdout one-shot consume; `view()` partitions consumer access {vishnu,screening,validation} |
| R19 | Vectorized pre-screen (no P&L claim) | `scalable_screen.py` — `ScreenWindow`, `FeatureTape`, `semantic_fingerprint()`, `vector_screen_candidates()`, `BatchCheckpoint`, `screen_batches()`, `screen_windows()` | Reusable unchanged | Arrow decimal exact masks; `BatchCheckpoint` digest-bound SQLite with resume; dedup via fingerprint; SCREEN_ENGINE_VERSION="research-screen-v11.1"; bounded batches/windows |
| R20 | Research job adapter (VISHNU bridge) | `research_job.py` — `ResearchJob`, `run_research_job()` | Reusable unchanged | Lazy per-candidate outcomes {screen, economic, validation, eligibility}; never promotes; checkpoint_path; candidate_source_id; train/test/step; higher_bars; max_replays; result schema `trishul.research.result.v1` |
| R21 | Walk-forward + Monte Carlo + stress validation | `validation_v8.py` — `validate_actual()` | Reusable unchanged | Non-overlapping folds (max 8); bootstrap_blocks; stress_spreads; exact higher-timeframe source union; decision_start boundary |
| R22 | Reproducible report + leakage check | `validation_v3.py` — `reproducible_report()`, `leakage()`, `execution_stress()`, `robustness()` | Reusable unchanged | SHA-256 payload digest; future_feature / label_overlaps_boundary flags |
| R23 | Trade attribution / lifecycle summary | `trade_analytics.py` — `summarize()`, `portfolio()`, `lifecycle_summary()` | Reusable unchanged | Exact Fraction P&L; MAE/MFE; duration |
| R24 | Economic simulator | `economic_simulator.py` — referenced by `pipeline_v6`, `validation_v8`, `research_job` | Reusable unchanged | AccountConfig, Instrument, Order, Quote, Simulation |

Existing tests in `research/backtesting/`: `test_economic_v3.py`, `test_prototype.py`, `test_research_factory.py`, `test_v10_defects.py`, `test_v10_scalable.py`, `test_v11_final.py`, `test_v11_freeze.py`, `test_v4.py`–`test_v9_*.py`.

**Audit finding:** R1–R24 constitute a complete, bounded, synthetic research stack. VISHNU can reuse all of them unchanged. None constitute a backtesting engine replacement — they are research primitives with explicit bounds and no promotion/execution authority.

## 4. Capability inventory — frozen V11 + Night Backtester (`src/night_backtester/`)

All files below exist at baseline `eb60f493` under `src/night_backtester/`.

| # | Capability | Source | Classification | Basis / notes |
|---|---|---|---|---|
| N1 | 10-stage autonomous research pipeline | `orchestrator.py` — `NightOrchestrator`, `OrchestratorConfig` | Reusable unchanged (as orchestrator of VISHNU) | Stages: generation → dedup → features → vector screening → backtesting → optimization → walk-forward/Monte Carlo/stress → ranking → memory → morning report; checkpointing, retry, fail-closed unsupported stages |
| N2 | Research contracts | `contracts/research.py` — `ResearchDataset`, `ResearchStrategy`, `ResearchJob`, `ResearchOutcome`, `Eligibility`, `MorningReport`, `ComputeProvider`, `Partition`, `JobStatus`, `BacktestMetrics`, `ValidationEvidence`, `ScreeningResult`, `BacktestResult` | Reusable unchanged | Content-addressed fingerprints; deterministic job_id (SHA-256 of strategy+dataset+config); eligibility enum {screened,rejected,deferred,awaiting_independent_review,validated} |
| N3 | Checkpoint contracts | `contracts/checkpoint.py` — `GeneratorState`, `JobQueueSnapshot`, `PipelineCheckpoint`, `PipelinePhase` | Reusable unchanged | Checkpoint/resume surface |
| N4 | V11 frozen engine adapter | `engine/v11_adapter.py` — `V11JobExecutor`, `V11ResearchEngine`, `_compute_v11_semantic_fingerprint` | Reusable unchanged | Thin wrapper; delegates all screening/economic/validation to frozen V11 `run_research_job()`; loads V11 modules (research_job, research_factory, shared_features, strategy_v5, strategy_v6, scalable_screen, validation_v8, pipeline_v6, economic_simulator, trade_analytics); V11 frozen at local commit `d4a88159` |
| N5 | V11 strategy generator | `engine/v11_strategy_generator.py` — `V11StrategyGenerator`, `V11GenerationConfig` | Reusable unchanged | Delegates to V11 `strategy_v6` combinators; executable_components + risk_configs; max_candidates/seed |
| N6 | Engine interfaces | `engine/interfaces.py` — `GenerationContext` | Reusable unchanged | Generation context contract |
| N7 | Mock engines | `engine/mock_engines.py` — MockBacktestingEngine, MockOptimizationEngine, MockRankingEngine, MockScreeningEngine, MockSharedFeatureFactory, MockStrategyGenerator, MockValidationEngine | Reusable unchanged | Offline mock compute for tests |
| N8 | Compute providers | `ports/compute.py` — `ComputeProviderProtocol`, `LocalProvider`, `MockKaggleProvider` | Reusable unchanged | LOCAL + optional Kaggle (CPU/GPU/VPS); Kaggle optional |
| N9 | Persistence ports/impl | `ports/persistence.py`, `ports/persistence_impl.py` — `CheckpointStore`, `JobQueue`, `ResearchMemory`, `DuckDBResearchMemory`, `SQLiteCheckpointStore`, `SQLiteJobQueue` | Reusable unchanged | Checkpoint store, job queue, persistent research memory |
| N10 | CLI | `cli.py` | Reusable unchanged | `night_backtester.cli run --work-dir PATH --target 1` |
| N11 | Reporter | `reporter.py` | Reusable unchanged | Morning reporting |

## 5. Capability inventory — A24 live strategy runtime (`src/trishul/a24/`)

All files below exist at baseline `eb60f493` under `src/trishul/a24/`.

| # | Capability | Source | Classification | Basis / notes |
|---|---|---|---|---|
| A1 | Strategy registry (proposed→shadow→active→revoked) | `registry.py` — `StrategyRegistry` | Reusable unchanged | Trusted reviewers frozenset; bounded capacity 128; immutable identity conflict; approval requires trusted reviewer + evidence digest; bounded unique account scope {1..100}; revoke; entry_fence serialization |
| A2 | Live runtime evaluation | `runtime.py` — `LiveRuntime`, `Emission` | Reusable unchanged | Binded active approvals only; emits `TradeSignal` (not orders); GuardianLedger optional; max_pending 4096 |
| A3 | Decision + signal contract | `decision.py` (via `contracts.decision.TradeSignal`) | Reusable unchanged | Strategy version/configuration, source event, feature state, expiry, typed protective proposals |
| A4 | Feature coordination | `features.py` — `FeatureCoordinator` | Reusable unchanged | Shared feature coordination for live runtime |
| A5 | Feedback journal | `feedback_journal.py` — `LifecyclePending`, `Receipt`, `history`, `Authorization` | Reusable unchanged | Protected feedback; recovery requires ledger + accounts |
| A6 | Protected reservation | `protected_reservation.py` | Reusable unchanged | Atomic protected dispatch guard |
| A7 | Protective exit | `protective_exit.py` — `Exit` | Reusable unchanged | Stop-loss/take-profit/strategy closes via Guardian reduction path |
| A8 | Brahma feed coordination | `brahma.py` — `BarEvent` | Reusable unchanged | Brahma coordinates market data/freshness; not a predictor (A10/A24) |

## 6. Capability inventory — dashboard, risk, rule evidence (VISHNU-relevant consumers)

| # | Capability | Source | Classification | Basis / notes |
|---|---|---|---|---|
| D1 | Scoped read-only dashboard | `src/trishul/dashboard/` — `terminal.py`, `web.py`, `adapters.py`, `models.py`, `service.py`, `synthetic.py` | Reusable unchanged (read-only observation) | Dashboard observes committed evidence; no activation/execution authority |
| D2 | Notification system | `src/trishul/notification_system/` | Reusable unchanged (intake only) | Read-only notification contracts; VISHNU reuses intake, no new provider |
| Rsk1 | Risk authority / Guardian | `src/trishul/risk_authority/` | Referenced only | Retains all financial admission/protective authority; VISHNU reports only |
| Rul1 | Rule evidence / RulesWatcher | `src/trishul/rule_evidence.py`, `src/trishul/ruleswatcher.py` | Referenced only | Versioned rule evidence; VISHNU reuses, does not replace |

## 7. Classification summary

| Classification | Count | Examples |
|---|---|---|
| Reusable unchanged | ~38 | R1–R24, N1–N11, A1–A8, D1, D2 |
| Existing but needs an adapter | 0 identified in baseline | All V11/Night Backtester/A24 interfaces are already directly consumable by VISHNU |
| Existing but requires an approved extension | 0 identified | Baseline scope is sufficient for Stage V0 design |
| Genuinely missing | V1–V6 design artifacts (docs) | These design documents themselves; no product code yet |
| Independently implementable | V1–V6 design docs + synthetic fixtures | Design artifacts only, no product code before owner approval |
| Blocked by another workstream | Historical archive qualification | Gated by Data Factory / owner (Phase 3 paused); VISHNU uses synthetic datasets |
| Deferred | Kaggle GPU compute, production storage | Kaggle optional; not required for VISHNU independence |

## 8. Frozen-engine boundary

Frozen V11 modules (baseline `research/backtesting/` + `src/night_backtester/engine/v11_adapter.py`) are preserved unchanged:
- Source, parameters, fixtures, behavior, freeze manifests: **not modified**.
- V11 frozen at local commit `d4a88159fd6e4e910d8ea33097a8aeb33a91640f` (per `V11_FROZEN_INTEGRATION_INTERFACE.md`).
- VISHNU integrates **through adapters only** (`V11JobExecutor`, `V11ResearchEngine`, `run_research_job()`).
- Genuine V11 limitations documented separately (see Section 9), not silently modified.

## 9. Genuine V11 limitations (documented, not modified)

Cited from `docs/research/backtesting/V11_FINAL_REMEDIATION_REVIEW.md` and `V11_FROZEN_INTEGRATION_INTERFACE.md` (baseline):
- Declared `market_closed` gap is an explicit synthetic assertion; not verified against an authenticated venue calendar; real holidays, DST/session transitions, feed completeness open.
- Validation resets simulated economic state between partitions; no cross-fold portfolio state continuity, secure holdout isolation, Guardian/F1/F2 integration, authenticated feedback, broker parity, production storage decision, or 1,000-candidate capacity measurement claimed.
- V10 exact vector pass remains a conservative no-entry prefilter; full risk/costs/lifecycle/eligibility require event-driven replay and owner review.
- Checkpoint SHA-256 detects accidental corruption, not malicious edits to both payload and digest or physical power-loss durability; single-writer SQLite is experimental.
- External scheduler must enforce its own job authorization, source identity, resource limits, retries, final result persistence, process isolation.
- No duplicate orchestration service introduced; no Kaggle requirement.

## 10. Existing VISHNU references (current HEAD `night_backtester_research/`)

- `ARCHITECTURE_DIAGRAMS.md`, `AUTONOMOUS_RESEARCH_WORKFLOW.md`, `NIGHT_BACKTESTER_ARCHITECTURE.md`, `NIGHT_BACKTESTER_FEASIBILITY.md`, `TRISHUL_INTEGRATION_AUDIT.md` — mention VISHNU; used for the Night Backtester integration plan (doc 9).
- `MASTER_BLUEPRINT.md` names "Vishnu / Research Factory — Typed hypotheses, strategy generation, screening and candidate signals".
- ROADMAP.md Phase 10 = Vishnu.

No VISHNU product package exists yet in the baseline. All 11 Stage V0 deliverables are new design documents; no product code.

## 11. Stop point

Stage V0 ends here: audit complete. No product code written. Next: design documents 2–11, then the design-review ZIP + SHA-256 manifest, then stop and await owner approval before V1–V6.
