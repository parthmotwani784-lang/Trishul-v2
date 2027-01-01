# VISHNU Night Backtester and Runtime Integration Plan — V6

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — Night Backtester / A24 runtime integration plan (V6)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V6: how Night Backtester orchestrates VISHNU research jobs, how VISHNU artifacts reach the A24 runtime handover boundary, and how VISHNU remains independently usable without Night Backtester or Kaggle. Design document only — no product code. Reuses existing orchestrator, contracts, persistence, A24 registry/runtime, and compute providers unchanged.

## 2. Existing baseline contracts reused (V6)

| Mechanism | Source | Reuse decision |
|---|---|---|
| NightOrchestrator 10-stage pipeline | `src/night_backtester/orchestrator.py` | Reuse unchanged; VISHNU as strategy source stage |
| Research job contract | `src/night_backtester/contracts/research.py: ResearchJob, ResearchOutcome, Eligibility, MorningReport` | Reuse unchanged |
| Checkpoint contract | `src/night_backtester/contracts/checkpoint.py` | Reuse unchanged |
| Compute providers | `src/night_backtester/ports/compute.py: LocalProvider, MockKaggleProvider` | Reuse unchanged; mock as default |
| Persistence | `ports/persistence.py`, `ports/persistence_impl.py: DuckDBResearchMemory, SQLiteCheckpointStore, SQLiteJobQueue` | Reuse unchanged |
| V11 adapter engine | `engine/v11_adapter.py: V11JobExecutor, V11ResearchEngine` | Reuse unchanged (V11 frozen, adapter-only) |
| V11 strategy generator | `engine/v11_strategy_generator.py: V11StrategyGenerator, V11GenerationConfig` | Reuse unchanged |
| Research factory bridge | `research_job.py: run_research_job` (screen/economic/validation/eligibility; never promotes) | VISHNU bridge; returns artifacts not activation |
| A24 registry | `src/trishul/a24/registry.py: StrategyRegistry` (proposed→shadow→active→revoked; entry_fence) | Approval/activation boundary |
| A24 runtime | `src/trishul/a24/runtime.py: LiveRuntime` (active admission only) | Runtime boundary |
| Morning report | `orchestrator.py` stages: memory retention, `MorningReport` emission | VISHNU results feed report content |
| `night_backtester_research/` docs | Current HEAD docs referencing VISHNU integration | Reference for design context only |

## 3. Integration design (proposed, design only)

### 3.1 Orchestration boundary

Night Backtester owns scheduling, retries, persistence, job queue, checkpoint/resume and morning reporting. VISHNU owns strategy research and qualification. Night Backtester orchestrates VISHNU research through `run_research_job` via the V11 adapter; VISHNU never owns scheduling.

Integration points:
1. **Strategy source stage** — Night Backtester generation stage consumes VISHNU candidate configurations (digest-bound, deduplicated).
2. **Qualification stage** — Night Backtester vector screening/backtesting stage calls VISHNU screening and validation contracts.
3. **Checkpoint/resume** — VISHNU job state persisted through `BatchCheckpoint` / `SQLiteCheckpointStore`; resume fails closed on digest/order mismatch.
4. **Artifact handover** — Qualified VISHNU artifacts flow to `StrategyRegistry.approve` (shadow→active decision by trusted reviewer); `LiveRuntime` admits only active approvals.
5. **Morning report** — VISHNU qualification results, rejection reasons and eligibility states reported through `MorningReport`; no trading claims.

### 3.2 Job flow

1. NightOrchestrator picks up a queued research job.
2. Job candidates pass through `V11StrategyGenerator` → `run_research_job` (screen/economic/validation/eligibility).
3. `BatchCheckpoint` stores digest-bound per-candidate outcomes.
4. Eligible artifacts registered as `proposed` candidates in the artifact registry.
5. Trusted reviewer decides shadow vs active vs rejection via `StrategyRegistry.approve`.
6. `entry_fence` serializes activation; revocation of prior versions handled by registry.
7. `LiveRuntime` emits signals only for active approvals; Guardian/Risk/Shiva retain all admission authority.

### 3.3 Compute provider (no Kaggle by default)

- `LocalProvider`: offline local compute for synthetic dataset qualification.
- `MockKaggleProvider`: optional Kaggle-backed compute; Kaggle is optional and not required for VISHNU to operate.
- Design default: `LocalProvider` with small disposable synthetic datasets; no Kaggle credentials, no broker connectivity.

### 3.4 VISHNU independent usability

VISHNU research contracts (`run_research_job`, `screen`, `partitions`, `walk_forward`, `validate_actual`, `BatchCheckpoint`, artifact/approval records) are callable standalone outside Night Backtester. Night Backtester is an orchestrator convenience layer, not a dependency of VISHNU qualification logic.

## 4. Orchestration constraints

- Night Backtester owns retries, persistence, checkpoint, resume; VISHNU research jobs are stateless inputs producing digest-bound artifacts.
- Job deduplication via `SQLiteJobQueue`; duplicate candidates rejected by `semantic_fingerprint`.
- Unsupported stages fail closed (existing behavior); no new Night Backtester stages introduced by VISHNU.
- VISHNU grants no runtime activation, no orders, no broker access; activation is a separate A24 approval step.

## 5. Stop point

V6 integration plan complete: orchestration boundary, job flow, compute provider defaults, independent usability, and constraints — all mapped to baseline orchestrator/contracts/persistence/A24 contracts. No product code, no scheduler duplication, no Kaggle requirement, no broker connectivity. Proceed to design documents 10–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
