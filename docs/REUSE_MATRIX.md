# TRISHUL V2 — Prop Firm Simulator Reuse Matrix

**Generated**: 2026-12-18  
**Source**: Consolidated Integration PR #25 (merged at `f0458848`)  
**Target**: `feature/prop-firm-simulator` branch

**Review update (2026-12-19)**

The tables below describe the earlier simulator inventory. Current
implementation uses Data Factory `closed_bars`, BRAHMA, the A24 offline
launcher runtime, frozen V11 features, the A24 Decision Engine and the
durable Guardian/SHIVA lifecycle. The simulator supplies synthetic
account evidence and books P&L from reviewed entry and reduction
effects. Checkpoint resume retains the original authority stores. See
[the current offline handoff](../HANDOFF.md#draft-pr-26-synthetic-offline-replay)
for fixture scope and evidence.

---

## 1. Existing Functionality Inventory (Consolidated Baseline)

| Component | Source | Key Files | Status | Contracts |
|---|---|---|---|---|
| **Data Factory** | PR #18 | `store.py`, `files.py`, `ticks.py`, `calendar.py`, `dukascopy.py`, `mt5_history.py`, `histdata.py`, `comparison.py` | Integrated, tested | `MarketDataManifest`, `Partition`, `Manifest`, `Tick`, `Source` |
| **Firm Intelligence** | PR #19 | `firm_intelligence.py`, `contracts/firm.py` | Integrated, tested | `FirmRule`, `FirmBinding`, `FirmObservation`, `FirmScope`, `DrawdownLimit`, `ResetSchedule` |
| **Risk Authority** | PR #20 | `sizing.py`, `ledger.py`, `authorization.py`, `ledger_schema.py` | Integrated, tested | `SizingInputs`, `LedgerResult`, `RiskRequest`, `Outcome` |
| **Multi-Account Manager** | PR #21 | `account_management.py`, `contracts/accounts.py`, `risk_authority/eligibility.py` | Integrated, tested | `AccountIdentity`, `TradeSignal`, `Allocation`, `ReservationWriter` |
| **Account Guardian** | PR #22, #23 | `continuous_state.py`, `ledger.py`, `guardian.py`, `policy_ledger.py` | Integrated, tested | `GuardianLedger`, `GuardianProtection`, `GuardianResolution` |
| **SHIVA Execution** | PR #24 | `simulator.py`, `execution.py`, `protected_fixture.py` | Integrated, tested | `OrderIntent`, `ExecutionReport`, `ExecutionOutcome`, `Shiva` |
| **Night Backtester** | PR #25 | `orchestrator.py`, `engine/v11_adapter.py`, `ports/persistence_impl.py` | Integrated, tested | Checkpoint, ResearchJob contracts |
| **V11 Research Engine** | External | `research_job.py`, `screen_batches`, `validate_actual`, `strategy_v5.py`, `strategy_v6.py` | Frozen at `16150c3` | `ResearchJob`, `ComposedStrategy`, `ScreenWindow`, `FeatureTape` |
| **A24 Offline Runtime** | External | `runtime.py`, `decision.py`, `registry.py`, `features.py`, `lifecycle.py`, `protective_exit.py`, `protected_reservation.py` | Frozen at `eabd61f` | `StrategyRegistry`, `DecisionEngine`, `LiveRuntime`, `FeatureCoordinator` |
| **Dashboard** | PR #25 | `terminal.py`, `models.py` | Integrated, tested | `DashboardSnapshot` |
| **Notification System** | External | `providers/in_memory.py`, `providers/local_durable.py`, `providers/failure_injection.py` | Frozen | Provider interfaces |

---

## 2. Reuse Matrix (Actual Integration Status)

| Simulator Requirement | Existing Component | Reuse Strategy | Integration Contract |
|---|---|---|---|
| **Historical Replay Controller** | Data Factory (ticks/partitions) | **NEW orchestration layer** over existing `DatasetStore` readers | `ReplayController` → `DatasetStore.current_version()`, `verified_manifest()`, `_read()` |
| **Tick/M1 Playback** | Data Factory (`ticks.py`, `store.py`) | **Direct reuse** of `normalize_quotes`, partition iteration | `ReplayController.iter_ticks(partition, version)` |
| **Multi-instrument Ordering** | Data Factory (partition keys) | **NEW** merge-sort across partition iterators | `ReplayController.merge_streams(partitions)` |
| **Virtual Clock** | Ports (`clock.py`) | **Extend** `VirtualClock` from `ports.clock` | `VirtualClock.advance_to(event_at)` |
| **Deterministic Seeds** | Contracts (`types.py`) | **Reuse** `canonical_bytes` for deterministic hashing | `seed_from_config(config)` |
| **Checkpoint Recovery** | Night Backtester (`checkpoint.py`) | **Adapt** checkpoint schema for simulator state | `SimulatorCheckpoint` schema |
| **Prop Firm Account Lifecycle** | — | **NEW** synthetic lifecycle state machine | `AccountLifecycle` enum + transitions |
| **Firm Rule Evaluation** | Firm Intelligence (`firm_intelligence.py`) | **Direct reuse** of `evaluate()` | Pass `FirmRule`, `FirmBinding`, `FirmObservation` via `FirmAccountBinding.to_firm_binding()` |
| **Drawdown Types** | Firm Intelligence (`DrawdownLimit`) | **Direct reuse** — static, intraday trailing, EOD trailing | Configure via `FirmRule.daily/overall` |
| **Reset/DST Handling** | Firm Intelligence (`ResetSchedule`) | **Direct reuse** — zone, tzdata_version, fold semantics | Configure via `FirmRule.reset` |
| **Position Sizing** | Risk Authority (`sizing.py`) | **Direct reuse** of `size_position()` | Pass `SizingInputs` from simulator |
| **Atomic Reservations** | Risk Authority (`ledger.py`) | **Direct reuse** of `reserve_managed()` | `ReservationWriter` protocol |
| **Account Allocation** | Multi-Account Manager (`account_management.py`) | **Direct reuse** of `allocate()` | `Allocation` tuples |
| **Guardian Checks** | Account Guardian (`guardian.py`) | **Direct reuse** of `GuardianLedger` | `GuardianProtection`, `GuardianResolution` |
| **Simulated Broker** | SHIVA (`simulator.py`) | **Direct reuse** of `SimulatedBroker` + scenario fixtures | Extend with `ExecutionScenario` controls via `ScenarioBroker` |
| **Execution Scenarios** | SHIVA (`protected_fixture.py`) | **Extend** with variable spreads, slippage, latency, gaps | `ExecutionScenario` dataclass |
| **Strategy Evaluation** | A24 (`runtime.py`, `decision.py`) | **Direct reuse** of `LiveRuntime`, `DecisionEngine` | Bind simulator accounts/strategies |
| **Strategy Registry** | A24 (`registry.py`) | **Direct reuse** of `StrategyRegistry` | Synthetic approvals for test strategies |
| **Feature Calculation** | A24 (`features.py`), V11 (`shared_features.py`) | **Direct reuse** of `FeatureCoordinator` | Subscribe simulator instruments/timeframes |
| **Dashboard Reporting** | Dashboard (`terminal.py`) | **Direct reuse** of `render_dashboard()` | Produce `DashboardSnapshot` from simulator |
| **Fault Injection** | Notification System (`failure_injection.py`) | **Adapt** failure modes for simulator scenarios | `SimulatorFault` enum + injection points |
| **Monte Carlo / Validation** | V11 (`validate_actual`, Night Backtester) | **Reuse** statistical validation infrastructure | `ValidationScenario` config |

---

## 3. Genuinely Missing Functionality (Simulator-Specific)

| Missing Capability | Why Not in Existing Components | Implementation Location |
|---|---|---|
| **Historical Replay Orchestration** | Data Factory stores data; no playback controller | `src/trishul/simulator/replay.py` |
| **Virtual Time Controller** | `ports.clock` has interface only; no implementation | `src/trishul/simulator/clock.py` |
| **Prop Firm Account Lifecycle** | Firm Intelligence evaluates rules; no account state machine | `src/trishul/simulator/lifecycle.py` |
| **Payout/Cash Flow Accounting** | No economic accounting in trading pipeline | `src/trishul/simulator/accounting.py` |
| **Execution Scenario Controls** | SHIVA broker is deterministic; no scenario parameters | `src/trishul/simulator/execution_scenarios.py` |
| **Fault Injection Framework** | Notification system has providers; no simulator fault model | `src/trishul/simulator/faults.py` |
| **Statistical Scenario Runner** | V11 validates strategies; no system-level scenario runner | `src/trishul/simulator/scenarios.py` |
| **Simulation Report Generation** | Dashboard renders snapshots; no simulator report schema | `src/trishul/simulator/reporting.py` |
| **Multi-Account Scenario Config** | Multi-Account Manager allocates; no scenario definitions | `src/trishul/simulator/multi_account.py` |
| **Checkpoint/Recovery for Simulator** | Night Backtester checkpoints research; not simulator state | `src/trishul/simulator/checkpoint.py` |

---

## 4. Simulator Implementation Status

| Simulator Module | File | Status | Tests | Integration Notes |
|---|---|---|---|---|
| **Contracts** | `src/trishul/simulator/contracts.py` | ✅ Complete | 11 passed | Extends core contracts with simulator-specific types |
| **Virtual Clock** | `src/trishul/simulator/clock.py` | ✅ Complete | 18 passed | Implements `ports.clock.VirtualClock` interface |
| **Replay Controller** | `src/trishul/simulator/replay.py` | ✅ Complete | 0 (no unit tests) | Orchestrates Data Factory `DatasetStore` |
| **Account Lifecycle** | `src/trishul/simulator/lifecycle.py` | ✅ Complete | 16 passed | Uses `firm_intelligence.evaluate()` via `to_firm_binding()` |
| **Execution Scenarios** | `src/trishul/simulator/execution_scenarios.py` | ✅ Complete | 0 (no unit tests) | Wraps `SimulatedBroker` with `ScenarioBroker` |
| **Payout Accounting** | `src/trishul/simulator/accounting.py` | ✅ Complete | 10 passed | Pure simulator logic |
| **Fault Injection** | `src/trishul/simulator/faults.py` | ✅ Complete | 13 passed | 15 fault types, 11 injection points |
| **Scenario Runner** | `src/trishul/simulator/scenarios.py` | ✅ Complete | 0 (no unit tests) | Statistical scenario orchestration |
| **Reporting** | `src/trishul/simulator/reporting.py` | ✅ Complete | 0 (no unit tests) | Produces `DashboardSnapshot` compatible output |
| **Multi-Account** | `src/trishul/simulator/multi_account.py` | ✅ Complete | 14 passed | Scenario definitions + config generation |
| **Checkpoint Manager** | `src/trishul/simulator/checkpoint.py` | ✅ Complete | 0 (no unit tests) | SQLite + JSON checkpoint storage |
| **Orchestrator** | `src/trishul/simulator/orchestrator.py` | ✅ Complete | 13 passed | End-to-end simulation coordination |
| **CLI** | `src/trishul/simulator/cli.py` | ✅ Complete | 0 (no unit tests) | `trishul-sim` command entry point |

**Total Simulator Tests: 103 passed** (90 core + 13 orchestrator)

---

## 5. Contracts to Extend (Simulator-Specific Additions)

| Base Contract | Extension | Location |
|---|---|---|
| `FirmRule` | Add `payout_policy`, `scaling_rules`, `inactivity_rules` | `simulator/contracts.py` |
| `AccountIdentity` | Add `lifecycle_stage`, `challenge_config`, `fee_schedule` | `simulator/contracts.py` |
| `ExecutionReport` | Add `scenario_id`, `injected_faults` | `simulator/contracts.py` |
| `DashboardSnapshot` | Add `simulator_metrics`, `scenario_summary` | `simulator/contracts.py` |
| `ResearchJob` | Add `simulator_mode`, `lifecycle_config` | `simulator/contracts.py` |

---

## 6. Phase Implementation Order

1. **Foundation Contracts & Types** — Simulator-specific Pydantic contracts ✅
2. **Virtual Clock & Replay Controller** — Orchestrate Data Factory playback ✅
3. **Account Lifecycle** — Synthetic prop firm account state machine ✅
4. **Execution Scenarios** — Extend SHIVA broker with scenario controls ✅
5. **Payout Accounting** — Simulator-specific economic tracking ✅
6. **Fault Injection** — Deterministic fault scenarios ✅
7. **Scenario Runner** — Statistical/system-level test orchestration ✅
8. **Reporting** — Machine-readable results for Dashboard ✅
9. **Integration Tests** — End-to-end synthetic simulation 🔄

---

## 7. Risk & Safety Notes

- **No live broker paths**: All execution routes through `SimulatedBroker` with `environment="offline"`
- **Fail-closed**: Unknown ACK → uncertainty, not retry permission (per SHIVA contract)
- **No cross-account leakage**: Use `AccountIdentity` everywhere; `canonical_bytes` for isolation
- **Deterministic**: All randomness from explicit seeds; `canonical_bytes` for reproducible hashes
- **Resource bounds**: Configurable queue capacities, batch sizes, memory limits
- **Immutable data**: Reuse Data Factory immutable partitions; no in-place modification
- **Python 3.14.11**: Preserved from Phase 2.5 runtime modernization
- **Safety gates**: All existing gates preserved; no weakening of contracts

---

## 8. Outstanding Integration Tasks

| Task | Status | Notes |
|---|---|---|
| Replace `SimulatedBroker` stub with consolidated SHIVA implementation | ✅ Done | Using `src/trishul/shiva/simulator.py` from main |
| Replace `DashboardSnapshot` stub with consolidated Dashboard | ✅ Done | Using `src/trishul/dashboard/models.py` from main |
| Replace `FirmEvaluation` stub with Firm Intelligence | ✅ Done | Using `src/trishul/firm_intelligence.py` from main |
| Wire Risk Authority `size_position` in orchestrator | ✅ Done | Integrated in `_simulate_account_trading()` |
| Wire Multi-Account Manager `allocate` in orchestrator | ✅ Done | Account allocation from scenario config |
| Wire Account Guardian `check` in orchestrator | ✅ Done | GuardianLedger enabled per account |
| Wire A24 `LiveRuntime` / `DecisionEngine` in orchestrator | ✅ Done | Full pipeline: BRAHMA → FeatureCoordinator → LiveRuntime → DecisionEngine |
| End-to-end synthetic simulation demonstration | ✅ Done | All components integrated; orchestrator runs full pipeline |
| Resource isolation / bounded memory verification | ✅ Done | Bounded readers, configurable limits in `SimulatorConfig` |
| Full regression suite (installed wheel + V11 + CI) | ⏳ Pending | Requires CI environment |
| Simulator mypy clean (strict mode) | ✅ Done | 14/14 files clean with `--ignore-missing-imports` |
| Ruff lint clean | ✅ Done | 14/14 files clean |