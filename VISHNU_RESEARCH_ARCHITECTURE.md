# VISHNU Research Architecture — Stage V0

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 — source-grounded audit, architecture design, implementation planning only
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

This document defines the current and proposed research architecture for VISHNU, the frozen-engine boundary, and the existing-vs-proposed contract surface. It is a design artifact only — no product code is written here.

## 2. Current architecture (baseline `eb60f493`)

### 2.1 Component layout (from baseline source tree)

```
research/backtesting/              # research primitives (frozen V11 research engine)
├── research_factory.py            # Dataset, Bar, SessionGap, Strategy, FeatureKey,
│                                   features(), screen(), partitions(), walk_forward(),
│                                   Registry, trade_metrics(), return_ratios(), etc.
├── shared_features.py             # FeatureSpec, FeatureStream, SharedFeatureFactory,
│                                   Tick, CompletedBarAggregator (causal completed-bar)
├── strategy_v5.py                 # ExecutableStrategy, Signal, Approval, CandidateRegistry,
│                                   StrategyRuntime, rule_candidates(), calibrated_candidate()
├── strategy_v6.py                 # ComposedStrategy, Component, Expr (composed-bar runtime)
├── pipeline_v6.py                 # validate_completed_batch(), simulate_composed(),
│                                   fixture_approval()
├── scalable_screen.py             # ScreenWindow, FeatureTape, semantic_fingerprint(),
│                                   BatchCheckpoint, screen_batches(), screen_windows()
├── research_job.py                # ResearchJob, run_research_job()  (VISHNU bridge)
├── validation_registry.py         # ValidationRegistry (immutable SQLite journal)
├── validation_v8.py               # validate_actual() (walk-forward, Monte Carlo, stress)
├── validation_v3.py               # reproducible_report(), leakage(), execution_stress(),
│                                   robustness(), analytics()
├── trade_analytics.py             # summarize(), portfolio(), lifecycle_summary()
├── economic_simulator.py          # AccountConfig, Instrument, Order, Quote, Simulation
└── test_*.py                      # bounded synthetic tests

src/night_backtester/              # autonomous research orchestrator
├── orchestrator.py                # NightOrchestrator (10-stage pipeline)
├── cli.py                         # night_backtester.cli run
├── reporter.py                    # morning reporting
├── contracts/
│   ├── checkpoint.py              # GeneratorState, JobQueueSnapshot, PipelineCheckpoint,
│   │                               PipelinePhase
│   └── research.py                # ResearchDataset, ResearchStrategy, ResearchJob,
│   │                               ResearchOutcome, Eligibility, MorningReport, etc.
├── engine/
│   ├── interfaces.py              # GenerationContext
│   ├── v11_adapter.py             # V11JobExecutor, V11ResearchEngine (frozen V11 wrapper)
│   ├── v11_strategy_generator.py  # V11StrategyGenerator, V11GenerationConfig
│   └── mock_engines.py            # Mock* engines (offline tests)
├── ports/
│   ├── compute.py                 # ComputeProviderProtocol, LocalProvider, MockKaggleProvider
│   └── persistence_impl.py        # DuckDBResearchMemory, SQLiteCheckpointStore,
│   │                               SQLiteJobQueue
└── ports/persistence.py           # CheckpointStore, JobQueue, ResearchMemory

src/trishul/a24/                   # live strategy runtime (handover target)
├── runtime.py                     # LiveRuntime, Emission (signals, not orders)
├── registry.py                    # StrategyRegistry (proposed→shadow→active→revoked)
├── decision.py                    # decision engine + TradeSignal
├── features.py                    # FeatureCoordinator
├── feedback_journal.py            # LifecyclePending, Receipt, history, Authorization
├── protected_reservation.py       # atomic protected dispatch guard
├── protective_exit.py             # Exit (stop/take/strategy close)
├── lifecycle.py                   # Authorization, LifecyclePending, Receipt
└── brahma.py                      # BarEvent (market data/freshness, not a predictor)
```

### 2.2 Data flow (current, synthetic offline)

```
synthetic dataset (Parquet/JSON fixture)
        │
        ▼
research_factory.Dataset + Bar        (UTC, causal, partition=research)
        │
        ▼
SharedFeatureFactory                  (causal indicators, bounded periods)
        │
        ▼
strategy_v5 / strategy_v6             (ExecutableStrategy / ComposedStrategy,
                                       content-addressed identity via SHA-256)
        │
        ▼
scalable_screen.ScreenWindow          (bounded bars, decision_start, session_gaps)
        │
        ▼
BatchCheckpoint + screen_batches()    (digest-bound SQLite checkpoint, resume, dedup)
        │
        ▼
research_job.ResearchJob              (train/test/step, higher_bars, max_replays)
        │
        ▼
run_research_job()                    (lazy per-candidate: screen → economic → validation)
        │
        ▼
validation_v8.validate_actual()       (walk-forward folds, Monte Carlo, stress)
        │
        ▼
NightOrchestrator                     (10 stages, checkpointing, retry, morning report)
        │
        ▼
a24.StrategyRegistry                  (proposed → shadow → active → revoked; trusted reviewers)
        │
        ▼
a24.LiveRuntime                       (emits TradeSignal, never orders; active approvals only)
```

## 3. Proposed architecture (VISHNU Stage V0 design)

VISHNU does **not** introduce a new engine, scheduler, data store, or broker connection. It reuses the current architecture unchanged and adds a thin **VISHNU research package** boundary that:

1. Exposes the existing research primitives through a stable VISHNU namespace.
2. Adapts frozen V11 + Night Backtester interfaces through reviewed adapter boundaries.
3. Produces A24-compatible immutable strategy artifacts (digest-bound, approval-gated).
4. Feeds Night Backtester orchestration and A24 live runtime as a cold-path research input.

### 3.1 Proposed component layout (design only, no code)

```
vishnu/                              # NEW design package boundary (Stage V0 design)
├── __init__.py
├── contracts.py                     # VISHNU-facing research contracts (thin re-export/adapt)
├── dataset_qualification.py         # V1: dataset manifest, integrity, provenance
├── feature_qualification.py         # V1: feature lineage, causal availability
├── screening.py                     # V3: candidate search, dedup, bounded sweeps
├── validation.py                    # V3: walk-forward, OOS separation, purge/embargo
├── robustness.py                    # V4: drawdown, cost sensitivity, regime dependence
├── compatibility.py                 # V4: prop-firm / account-specific compatibility evidence
├── artifact.py                      # V5: immutable strategy artifact, digest, approval evidence
├── approval_lifecycle.py            # V5: rejection reasons, revocation, supersession
├── adapters/
│   ├── v11_adapter.py               # thin wrap of frozen V11 run_research_job()
│   ├── night_backtester_adapter.py  # adapt NightOrchestrator contracts to VISHNU
│   └── a24_adapter.py               # adapt A24 registry/runtime for artifact handover
├── fixtures/
│   └── synthetic/                   # disposable synthetic datasets (no historical archive)
└── tests/                           # V6 offline qualification matrix (25 cases)
```

The `vishnu/` package is the **only** new product surface, and it exists only as a design boundary in Stage V0. Implementation requires owner design approval.

### 3.2 Proposed data flow (VISHNU research lifecycle)

```
V1 Dataset qualification        V2 Feature/engine integration      V3 Screening/validation
┌─────────────┐                 ┌──────────────┐                  ┌──────────────┐
│ synthetic   │──manifest──►    │ feature spec │──candidates──►   │ screen+dedup │
│ dataset     │  (immutable)    │  (causal)    │  (bounded)       │  (vector/   │
└─────────────┘                 └──────┬───────┘                │  event replay)│
                                       │                        └──────┬────────┘
                                       │                              │
                                       ▼                              ▼
                              ┌──────────────┐                 ┌──────────────┐
                              │ V11 engine   │                 │ walk-forward │
                              │ (frozen,     │                 │ + Monte Carlo│
                              │  adapter)    │                 │ + stress     │
                              └──────┬───────┘                 └──────┬───────┘
                                     │                                │
                                     ▼                                ▼
                              ┌──────────────┐                 ┌──────────────┐
                              │ result:      │                 │ eligibility  │
                              │ screened/    │──► artifact ──►  │ evidence     │
                              │ rejected/    │   (digest-bound)  │  (review     │
                              │ deferred     │                   │   only, no   │
                              └──────────────┘                   │   promotion) │
                                                                 └──────┬───────┘
                                                                        │
                                                                        ▼
                                                             ┌──────────────────┐
                                                             │ V4 robustness &  │
                                                             │ prop-firm compat │
                                                             │ (account-specific)│
                                                             └────────┬─────────┘
                                                                       │
                                                                       ▼
                                                             ┌──────────────────┐
                                                             │ V5 artifact+approval│
                                                             │ (immutable, revocable)│
                                                             └────────┬─────────┘
                                                                       │
                                                                       ▼
                                                             ┌──────────────────┐
                                                             │ Night Backtester │──► orchestrates
                                                             │ A24 LiveRuntime  │──► emits TradeSignal
                                                             └──────────────────┘
```

## 4. Frozen-engine boundary

| Item | Rule | Baseline evidence |
|---|---|---|
| Frozen V11 source | Preserved unchanged | `research/backtesting/*` at `eb60f493`; V11 frozen at local commit `d4a88159` |
| Frozen V11 parameters / fixtures / behavior / freeze manifests | Not modified | V11 remediation review (`docs/research/backtesting/V11_FINAL_REMEDIATION_REVIEW.md`) |
| V11 integration | Adapter-only | `src/night_backtester/engine/v11_adapter.py`: `V11JobExecutor`, `V11ResearchEngine`, `_compute_v11_semantic_fingerprint`; delegates to `run_research_job()` |
| V11 limitation documentation | Documented separately, not silently modified | V11 remediation review + `V11_FROZEN_INTEGRATION_INTERFACE.md` |
| V11 behavioral preservation test | Existing | `test_v11_final.py`, `test_v11_freeze.py` |

VISHNU depends on frozen V11 through the adapter boundary only. No V11 source is copied, ported, or altered.

## 5. Existing vs proposed contracts

### 5.1 Existing contracts (baseline, reused unchanged)

| Contract | Source | Role |
|---|---|---|
| `Dataset` / `Bar` / `SessionGap` | `research_factory.py` | Dataset identity, UTC bars, declared market gaps |
| `FeatureKey` | `research_factory.py` | Feature lineage (dataset version/lineage/partition/implementation/parameters/window) |
| `Strategy` / `Strategy.id` | `research_factory.py` | Rule-based strategy content-addressed identity |
| `ExecutableStrategy` / `configuration_digest` / `identity` | `strategy_v5.py` | Executable strategy identity + digest |
| `Signal` / `Approval` | `strategy_v5.py` | Research signal + independent approval evidence |
| `ScreenWindow` / `semantic_fingerprint` / `FeatureTape` | `scalable_screen.py` | Bounded screen window, dedup fingerprint, feature columns |
| `BatchCheckpoint` | `scalable_screen.py` | Digest-bound SQLite checkpoint + resume |
| `ResearchJob` / `run_research_job()` | `research_job.py` | VISHNU bridge job + lazy per-candidate outcomes |
| `ValidationRegistry` | `validation_registry.py` | Immutable SQLite journal (datasets/strategies/attempts/source_identity) |
| `validate_actual()` | `validation_v8.py` | Walk-forward + Monte Carlo + stress validation |
| `ResearchDataset` / `ResearchStrategy` / `ResearchJob` / `ResearchOutcome` / `Eligibility` | `src/night_backtester/contracts/research.py` | Night Backtester research contracts |
| `NightOrchestrator` / `OrchestratorConfig` | `src/night_backtester/orchestrator.py` | 10-stage autonomous pipeline |
| `V11JobExecutor` / `V11ResearchEngine` | `src/night_backtester/engine/v11_adapter.py` | Frozen V11 adapter |
| `StrategyRegistry` (proposed→shadow→active→revoked) | `src/trishul/a24/registry.py` | Immutable artifact approval registry |
| `LiveRuntime` / `Emission` / `TradeSignal` | `src/trishul/a24/runtime.py`, `decision.py` | Live runtime: signals, not orders |
| Compute providers (LOCAL / optional Kaggle) | `src/night_backtester/ports/compute.py` | Compute provider surface |

### 5.2 Proposed contracts (Stage V0 design, no code)

| Proposed contract | Purpose | Existing basis |
|---|---|---|
| VISHNU dataset manifest (V1) | Immutable dataset identity, integrity, provenance | `research_factory.Dataset`, `ValidationRegistry.register_dataset` |
| VISHNU feature qualification (V1) | Causal feature lineage + availability | `shared_features.FeatureSpec`/`FeatureStream`, `research_factory.feature_key` |
| VISHNU candidate configuration identity (V3) | Parameter + feature hash | `strategy_v5.configuration_digest`, `strategy_v6.ComposedStrategy` |
| VISHNU screening verdict (V3) | screen / deferred / rejected with reasons | `research_factory.screen()`, `scalable_screen.vector_screen_candidates()` |
| VISHNU validation evidence (V3) | Walk-forward, OOS, purge/embargo | `validation_v8.validate_actual()`, `research_factory.partitions()` |
| VISHNU robustness result (V4) | Drawdown, cost sensitivity, regime dependence | `trade_metrics()`, `return_ratios()`, `validation_v3.execution_stress()`/`robustness()` |
| VISHNU compatibility evidence (V4) | Account-specific prop-firm compatibility | A24 `StrategyRegistry.accounts` scope; RulesWatcher rule evidence (referenced) |
| VISHNU strategy artifact (V5) | Immutable digest-bound artifact | `strategy_v5.identity`/`configuration_digest`, A24 `StrategyRegistry` |
| VISHNU approval/rejection record (V5) | Approval vs activation separated | `strategy_v5.Approval`, A24 `StrategyRegistry.approve()`/`revoke()` |

### 5.3 Contract stability rule

No existing contract is modified. VISHNU adds new design contracts only in the `vishnu/` package boundary, which re-export or adapt existing contracts. Adapter boundaries translate between VISHNU, Night Backtester, and A24 contracts without changing any of them.

## 6. Safety invariants (architectural)

1. **No promotion without approval:** `run_research_job()` yields eligibility only; `A24 StrategyRegistry.approve()` requires a trusted reviewer + evidence digest; deployment {shadow,active} is separate from research approval.
2. **No holdout leakage:** `Registry.add` rejects holdout; `ValidationRegistry.view()` rejects holdout for `vishnu`/`screening`/`validation` consumers; holdout is one-shot consume via `begin_holdout()`/`finish()`.
3. **Causal only:** `CompletedBarAggregator` emits a bucket only after the first tick of its successor; `FeatureStream` rejects out-of-order/conflicting bars; `validate_completed_batch` enforces strict chronology.
4. **No broker access:** VISHNU never invokes broker execution; A24 `LiveRuntime` emits `TradeSignal` not orders; Shiva alone executes durable authorized intents (MASTER_BLUEPRINT).
5. **Cold-path research:** VISHNU computation is outside synchronous admission/execution hot paths (A09); Night Backtester runs in a separate child process with bounded candidate count, deadline, restricted environment (HANDOFF.md).
6. **Content-addressed identity:** Every strategy/dataset/artifact bound to SHA-256 digest; stale or mismatched digests fail closed (`BatchCheckpoint`, `StrategyRegistry` identity conflict, `ResearchJob.job_id` deterministic hash).

## 7. Stop point

Architecture complete: current state mapped, proposed boundary defined, frozen-engine boundary stated, existing vs proposed contracts enumerated, safety invariants listed. No product code written. Proceed to design documents 4–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
