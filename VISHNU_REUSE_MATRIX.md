# VISHNU Reuse Matrix — Stage V0

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 — source-grounded audit, architecture design, implementation planning only
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

This document presents:
1. The **actual dependency graph** of existing research/validation/runtime components that VISHNU reuses.
2. An **existing-vs-missing capability inventory** across VISHNU, Shared Feature Factory, frozen V11, A24, and Night Backtester.
3. The **reuse decision** for each capability (reuse unchanged / adapter / approved extension / independent / blocked / deferred).

Every edge and node cites an actual baseline file, class, function, or contract. No product code is written by this matrix.

## 2. Actual dependency graph

Nodes are existing baseline components; arrows are "consumes / depends on" relationships verified by imports in the baseline source.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         VISHNU (new, Stage V0 design only)                  │
│  research/backtesting/   src/night_backtester/   src/trishul/a24/           │
│                                                                             │
│  research_factory.py   orchestrator.py          registry.py                 │
│  shared_features.py    contracts/research.py    runtime.py                  │
│  strategy_v5.py        engine/v11_adapter.py    decision.py                 │
│  strategy_v6.py        engine/v11_strategy_gen.  features.py                │
│  pipeline_v6.py        engine/mock_engines.py   feedback_journal.py         │
│  scalable_screen.py    ports/compute.py         protected_reservation.py    │
│  research_job.py       ports/persistence_*.py   protective_exit.py          │
│  validation_registry.py                                          lifecycle.py│
│  validation_v8.py                                                brahma.py   │
│  validation_v3.py                                                │           │
│  trade_analytics.py                                              │           │
│  economic_simulator.py                                           │           │
└───────────────┬───────────────┬───────────────┬───────────────┬─────────────┘
                │               │               │               │
                ▼               ▼               ▼               ▼
    ┌─────────────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
    │ research_factory    │ │ orchestrator │ │ registry     │ │ runtime      │
    │  ◄── shared_features│ │  ◄── v11_adapter│ │  ◄── strategy_v5│ │  ◄── registry│
    │  ◄── strategy_v5    │ │  ◄── contracts│ │  ◄── strategy_v6│ │  ◄── decision│
    │  ◄── strategy_v6    │ │  ◄── mock_engines│ │              │ │  ◄── features│
    │  ◄── pipeline_v6    │ │  ◄── ports/compute│ │              │ │  ◄── feedback│
    │  ◄── scalable_screen│ │  ◄── ports/persistence│ │ │          │ │  ◄── brahma│
    │  ◄── research_job   │ │                  │ │              │ │  ◄── lifecycle│
    │  ◄── validation_*   │ │                  │ │              │ │  ◄── protective│
    │  ◄── trade_analytics│ │                  │ │              │ │  ◄── exit      │
    │  ◄── economic_simulator│ │              │ │              │ └──────────────┘
    └─────────────────────┘ └──────────────┘ └──────────────┘
            ▲                       ▲                       ▲
            │                       │                       │
            └─────── pydantic ──────┘─────── sqlite/duckdb ─┘
                    (locked dependency, pyproject.toml)
```

Key dependencies (verified by import statements):
- `research_factory.py` → pydantic `BaseModel` only (plus stdlib). No cross-module product imports.
- `shared_features.py` → `research_factory.Bar` (type import).
- `strategy_v5.py` → `research_factory.Bar`, `research_factory.Dataset`.
- `strategy_v6.py` → `research_factory.Bar`, `shared_features.FeatureSpec`/`SharedFeatureFactory`, `strategy_v5.Approval`/`FeatureStream`/`digest`.
- `pipeline_v6.py` → `economic_simulator`, `research_factory`, `strategy_v5`, `strategy_v6`, `trade_analytics`, `validation_v3`.
- `scalable_screen.py` → `pipeline_v6`, `research_factory`, `shared_features`, `strategy_v5.digest`, `strategy_v6`.
- `research_job.py` → `economic_simulator`, `pipeline_v6`, `research_factory`, `scalable_screen`, `strategy_v5.digest`, `strategy_v6`, `validation_v8`.
- `validation_v8.py` → `economic_simulator`, `pipeline_v6`, `research_factory`, `strategy_v6`, `trade_analytics`.
- `validation_registry.py` → stdlib sqlite3/hashlib only.
- `src/night_backtester/engine/v11_adapter.py` → lazy `importlib.import_module` of V11 modules (research_job, research_factory, shared_features, strategy_v5, strategy_v6, scalable_screen, validation_v8, pipeline_v6, economic_simulator, trade_analytics).
- `src/trishul/a24/registry.py` → `strategy_v5.Approval`, `strategy_v6.ComposedStrategy`.
- `src/trishul/a24/runtime.py` → `strategy_v6` (AccountSignal, AccountState, ComposedStrategy, ExecutionFeedback, Runtime, BarEvent), `contracts.decision.TradeSignal`, `contracts.identity`, `contracts.rule_evidence.record_digest`, `contracts.strategy_protection.StrategyProtection`, `contracts.types`, `risk_authority.guardian.GuardianLedger`, `a24.brahma.BarEvent`, `a24.features.FeatureCoordinator`, `a24.lifecycle`, `a24.protective_exit.Exit`, `a24.registry.StrategyRegistry`.

Dependency direction rule (from `MASTER_BLUEPRINT.md`): dependencies point toward contracts/domain; adapters implement ports; research cannot invoke broker execution directly. No circular imports or shared mutable global account state. VISHNU design respects this.

## 3. Existing-vs-missing capability inventory

### 3.1 VISHNU research layer (baseline `research/backtesting/`)

| Capability | Existing? | Reuse decision | Evidence |
|---|---|---|---|
| Dataset identity + UTC bar model | Yes | Reuse unchanged | `research_factory.py: Dataset, Bar, SessionGap` |
| Dataset partition (research/validation/holdout) enforcement | Yes | Reuse unchanged | `Dataset.partition`; `ParquetResearchView` research-only |
| Causal feature computation (40 indicators) | Yes | Reuse unchanged | `shared_features.py: FeatureSpec, FeatureStream, SharedFeatureFactory` |
| Feature lineage key | Yes | Reuse unchanged | `research_factory.py: FeatureKey, feature_key()` |
| Strategy content-addressed identity | Yes | Reuse unchanged | `research_factory.py: Strategy.id` (SHA-256) |
| Executable strategy + Signal + Approval | Yes | Reuse unchanged | `strategy_v5.py` |
| Composed-bar strategy vocabulary | Yes | Reuse unchanged | `strategy_v6.py: Component, Expr, ComposedStrategy` |
| Bounded candidate generation | Yes | Reuse unchanged | `strategy_v5.py: rule_candidates(), calibrated_candidate()` |
| Buy-hold screening proxy | Yes | Reuse unchanged | `research_factory.py: screen()` |
| Batch screening + ranking | Yes | Reuse unchanged | `research_factory.py: screen_batch()` |
| Sensitivity / bounded parameter sets | Yes | Reuse unchanged | `research_factory.py: sensitivity()` |
| Sharpe/Sortino ratios | Yes | Reuse unchanged | `research_factory.py: return_ratios()` |
| Trade metrics (profit factor, win rate, expectancy) | Yes | Reuse unchanged | `research_factory.py: trade_metrics()` |
| Purge/embargo train/validation/test split | Yes | Reuse unchanged | `research_factory.py: partitions()` |
| Walk-forward windows | Yes | Reuse unchanged | `research_factory.py: walk_forward()` |
| Bootstrap blocks (Monte Carlo) | Yes | Reuse unchanged | `research_factory.py: bootstrap_blocks()` |
| In-memory research registry | Yes | Reuse unchanged | `research_factory.py: Registry` |
| Immutable validation journal (SQLite) | Yes | Reuse unchanged | `validation_registry.py: ValidationRegistry` |
| Vectorized pre-screen + digest-bound checkpoint + resume | Yes | Reuse unchanged | `scalable_screen.py` |
| Research job adapter (VISHNU bridge) | Yes | Reuse unchanged | `research_job.py: ResearchJob, run_research_job()` |
| Walk-forward + Monte Carlo + stress validation | Yes | Reuse unchanged | `validation_v8.py: validate_actual()` |
| Leakage check + reproducible report | Yes | Reuse unchanged | `validation_v3.py` |
| Trade attribution / lifecycle summary | Yes | Reuse unchanged | `trade_analytics.py` |
| Economic simulator | Yes | Reuse unchanged | `economic_simulator.py` |

**Missing in VISHNU research layer:** durable (non-in-memory) strategy registry with trusted reviewers — exists in A24 (`registry.py`), reused via adapter boundary, not duplicated.

### 3.2 Night Backtester layer (baseline `src/night_backtester/`)

| Capability | Existing? | Reuse decision | Evidence |
|---|---|---|---|
| 10-stage autonomous research pipeline | Yes | Reuse unchanged (VISHNU is orchestrated by it) | `orchestrator.py: NightOrchestrator` |
| Research contracts (dataset/strategy/job/outcome/eligibility) | Yes | Reuse unchanged | `contracts/research.py` |
| Checkpoint/resume contracts | Yes | Reuse unchanged | `contracts/checkpoint.py` |
| V11 frozen engine adapter | Yes | Reuse unchanged | `engine/v11_adapter.py: V11JobExecutor, V11ResearchEngine` |
| V11 strategy generator | Yes | Reuse unchanged | `engine/v11_strategy_generator.py` |
| Engine generation interface | Yes | Reuse unchanged | `engine/interfaces.py: GenerationContext` |
| Mock engines (offline tests) | Yes | Reuse unchanged | `engine/mock_engines.py` |
| Compute providers (LOCAL, optional Kaggle) | Yes | Reuse unchanged | `ports/compute.py: LocalProvider, MockKaggleProvider` |
| Persistence (checkpoint store, job queue, research memory) | Yes | Reuse unchanged | `ports/persistence_impl.py` |
| CLI + reporter | Yes | Reuse unchanged | `cli.py`, `reporter.py` |

**Missing:** none for Stage V0. Kaggle is optional (not required for VISHNU independence).

### 3.3 A24 live strategy runtime layer (baseline `src/trishul/a24/`)

| Capability | Existing? | Reuse decision | Evidence |
|---|---|---|---|
| Strategy registry (proposed→shadow→active→revoked) + trusted reviewers | Yes | Reuse unchanged (artifact approval input) | `registry.py: StrategyRegistry` |
| Live runtime evaluation (signals, not orders) | Yes | Reuse unchanged (handover target) | `runtime.py: LiveRuntime` |
| Decision/signal contract (TradeSignal) | Yes | Reuse unchanged | `decision.py` / `contracts.decision.TradeSignal` |
| Feature coordination | Yes | Reuse unchanged | `features.py: FeatureCoordinator` |
| Feedback journal / protected receipt | Yes | Reuse unchanged | `feedback_journal.py` |
| Protected reservation (atomic dispatch guard) | Yes | Reuse unchanged | `protected_reservation.py` |
| Protective exit (stop/take/strategy close via Guardian) | Yes | Reuse unchanged | `protective_exit.py: Exit` |
| Brahma market-data/freshness coordination | Yes | Reuse unchanged (not a predictor) | `brahma.py: BarEvent` |

**Missing:** none for Stage V0. A24 is the handover target; VISHNU produces artifacts compatible with it but grants no activation authority.

### 3.4 Dashboard / notification / risk / rule evidence (consumers, referenced only)

| Capability | Existing? | Reuse decision | Evidence |
|---|---|---|---|
| Scoped read-only dashboard (observes committed evidence) | Yes | Reuse unchanged (read-only) | `src/trishul/dashboard/` |
| Notification intake (read-only contracts) | Yes | Reuse unchanged | `src/trishul/notification_system/` |
| Risk authority / Guardian (financial admission) | Yes | Referenced only (not modified) | `src/trishul/risk_authority/` |
| Rule evidence / RulesWatcher | Yes | Referenced only (not replaced) | `src/trishul/rule_evidence.py`, `src/trishul/ruleswatcher.py` |

## 4. Genuinely missing capabilities (V1–V6 design scope)

These are **design artifacts only** (no product code before owner design approval). They are the 11 Stage V0 deliverables:

| # | Design document | What it defines |
|---|---|---|
| 1 | `VISHNU_EXISTING_CAPABILITY_AUDIT.md` | This audit (classification inventory) |
| 2 | `VISHNU_REUSE_MATRIX.md` | This matrix (dependency graph + reuse decisions) |
| 3 | `VISHNU_RESEARCH_ARCHITECTURE.md` | Current + proposed architecture diagrams, frozen-engine boundary, contracts |
| 4 | `VISHNU_DATASET_AND_FEATURE_QUALIFICATION_DESIGN.md` | V1 dataset qualification workflows |
| 5 | `VISHNU_FROZEN_V11_INTEGRATION_DESIGN.md` | V2 feature/engine integration + adapters |
| 6 | `VISHNU_SCREENING_AND_VALIDATION_DESIGN.md` | V3 screening/validation workflows |
| 7 | `VISHNU_ROBUSTNESS_AND_PROP_FIRM_COMPATIBILITY.md` | V4 robustness/prop-firm compatibility |
| 8 | `VISHNU_STRATEGY_ARTIFACT_AND_APPROVAL_DESIGN.md` | V5 artifact/approval lifecycle |
| 9 | `VISHNU_NIGHT_BACKTESTER_AND_RUNTIME_INTEGRATION_PLAN.md` | V6 Night Backtester/A24 integration plan |
| 10 | `VISHNU_CONFIGURATION_INTERFACE.md` | Dashboard configuration inventory |
| 11 | `VISHNU_IMPLEMENTATION_AND_QUALIFICATION_PLAN.md` | V1–V8 acceptance criteria, lifecycle, leakage prevention, safety invariants, resource requirements, unresolved decisions |

Plus:
- `TRISHUL_V2_VISHNU_Design_Review.zip` — the 11 design docs + `SHA256SUMS` manifest.

## 5. Reuse decisions (consolidated)

| Layer | Decision | Rationale |
|---|---|---|
| Research stack (`research/backtesting/`) | **Reuse unchanged** | R1–R24 are complete bounded synthetic primitives; no duplication needed |
| Night Backtester (`src/night_backtester/`) | **Reuse unchanged** | N1–N11 provide orchestration, contracts, V11 adapter, persistence, CLI |
| A24 runtime (`src/trishul/a24/`) | **Reuse unchanged** | A1–A8 provide registry, live runtime, signals, feedback, protective exit |
| Dashboard/notification/risk/rules | **Referenced only** | Read-only consumers; VISHNU does not replace or modify |
| Frozen V11 | **Preserved unchanged; adapter-only integration** | V11 frozen at `d4a88159`; integrated via `V11JobExecutor`/`run_research_job()` |
| New product code | **None before owner design approval** | Stage V0 = audit + design + planning only |

## 6. Blocked / deferred

| Item | Status | Reason |
|---|---|---|
| Historical archive qualification (Data Factory) | Blocked | Phase 3 paused by owner; VISHNU uses small disposable synthetic datasets |
| Kaggle GPU compute | Deferred | Optional; `MockKaggleProvider` exists; VISHNU independent without Kaggle |
| Production storage / durable research registry beyond A24 SQLite | Deferred | A24 `StrategyRegistry` SQLite suffices for Stage V0 design |
| New backtesting engine | Deferred / rejected | VISHNU must not create "VISHNU-lite"; reuses frozen V11 + research primitives |

## 7. Stop point

Reuse matrix complete. All reuse decisions cite actual baseline files. No product code written. Proceed to design documents 3–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
