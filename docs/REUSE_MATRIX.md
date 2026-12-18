# TRISHUL V2 — Prop Firm Simulator Reuse Matrix

**Generated**: 2026-12-18  
**Source Branches**: PR #18–#24 (unmerged feature branches)  
**Target**: `feature/prop-firm-simulator` worktree

---

## 1. Existing Functionality Inventory

| Component | Source Branch | Key Files | Status | Contracts |
|---|---|---|---|---|
| **Data Factory** | `phase-03-data-factory` | `store.py`, `files.py`, `ticks.py`, `calendar.py`, `dukascopy.py`, `mt5_history.py`, `histdata.py`, `comparison.py` | Frozen, tested | `MarketDataManifest`, `Partition`, `Manifest`, `Tick`, `Source` |
| **Firm Intelligence** | `phase-04-firm-intelligence` | `firm_intelligence.py`, `contracts/firm.py` | Frozen, tested | `FirmRule`, `FirmBinding`, `FirmObservation`, `FirmScope`, `DrawdownLimit`, `ResetSchedule` |
| **Risk Authority** | `phase-05-risk-authority` | `sizing.py`, `ledger.py`, `authorization.py`, `ledger_schema.py` | Frozen, tested | `SizingInputs`, `LedgerResult`, `RiskRequest`, `Outcome` |
| **Multi-Account Manager** | `phase-06-multi-account-manager` | `account_management.py`, `contracts/accounts.py`, `risk_authority/eligibility.py` | Frozen, tested | `AccountIdentity`, `TradeSignal`, `Allocation`, `ReservationWriter` |
| **Account Guardian** | `phase-07-account-guardian`, `phase-077-risk-state-redesign` | `continuous_state.py`, `ledger.py`, `guardian.py`, `policy_ledger.py` | Frozen, tested | `GuardianLedger`, `GuardianProtection`, `GuardianResolution` |
| **SHIVA Execution** | `phase-08-shiva-offline` | `simulator.py`, `execution.py`, `protected_fixture.py` | Frozen, tested | `OrderIntent`, `ExecutionReport`, `ExecutionOutcome`, `Shiva` |
| **Night Backtester** | `night-backtester` | `orchestrator.py`, `engine/v11_adapter.py`, `engine/vishnu_adapters.py`, `ports/persistence_impl.py` | Frozen, tested | Checkpoint, ResearchJob contracts |
| **V11 Research Engine** | `research/backtesting-validation-factory` | `research_job.py`, `screen_batches`, `validate_actual`, `strategy_v5.py`, `strategy_v6.py` | Frozen at `16150c3` | `ResearchJob`, `ComposedStrategy`, `ScreenWindow`, `FeatureTape` |
| **A24 Offline Runtime** | `phase-a24-runtime-offline` | `runtime.py`, `decision.py`, `registry.py`, `features.py`, `lifecycle.py`, `protective_exit.py`, `protected_reservation.py` | Frozen at `eabd61f` | `StrategyRegistry`, `DecisionEngine`, `LiveRuntime`, `FeatureCoordinator` |
| **Dashboard** | `phase-13-dashboard-foundation` | `terminal.py`, `models.py` | Frozen | `DashboardSnapshot` |
| **Notification System** | `feature/notification-system` | `providers/in_memory.py`, `providers/local_durable.py`, `providers/failure_injection.py` | Frozen | Provider interfaces |

---

## 2. Reuse Matrix

| Simulator Requirement | Existing Component | Reuse Strategy | Integration Contract |
|---|---|---|---|
| **Historical Replay Controller** | Data Factory (ticks/partitions) | **NEW orchestration layer** over existing `DatasetStore` readers | `ReplayController` → `DatasetStore.current_version()`, `verified_manifest()`, `_read()` |
| **Tick/M1 Playback** | Data Factory (`ticks.py`, `store.py`) | **Direct reuse** of `normalize_quotes`, partition iteration | `ReplayController.iter_ticks(partition, version)` |
| **Multi-instrument Ordering** | Data Factory (partition keys) | **NEW** merge-sort across partition iterators | `ReplayController.merge_streams(partitions)` |
| **Virtual Clock** | Ports (`clock.py`) | **Extend** `VirtualClock` from `ports.clock` | `VirtualClock.advance_to(event_at)` |
| **Deterministic Seeds** | Contracts (`types.py`) | **Reuse** `canonical_bytes` for deterministic hashing | `seed_from_config(config)` |
| **Checkpoint Recovery** | Night Backtester (`checkpoint.py`) | **Adapt** checkpoint schema for simulator state | `SimulatorCheckpoint` schema |
| **Prop Firm Account Lifecycle** | — | **NEW** synthetic lifecycle state machine | `AccountLifecycle` enum + transitions |
| **Firm Rule Evaluation** | Firm Intelligence (`firm_intelligence.py`) | **Direct reuse** of `evaluate()` | Pass `FirmRule`, `FirmBinding`, `FirmObservation` |
| **Drawdown Types** | Firm Intelligence (`DrawdownLimit`) | **Direct reuse** — static, intraday trailing, EOD trailing | Configure via `FirmRule.daily/overall` |
| **Reset/DST Handling** | Firm Intelligence (`ResetSchedule`) | **Direct reuse** — zone, tzdata_version, fold semantics | Configure via `FirmRule.reset` |
| **Position Sizing** | Risk Authority (`sizing.py`) | **Direct reuse** of `size_position()` | Pass `SizingInputs` from simulator |
| **Atomic Reservations** | Risk Authority (`ledger.py`) | **Direct reuse** of `reserve_managed()` | `ReservationWriter` protocol |
| **Account Allocation** | Multi-Account Manager (`account_management.py`) | **Direct reuse** of `allocate()` | `Allocation` tuples |
| **Guardian Checks** | Account Guardian (`guardian.py`) | **Direct reuse** of `GuardianLedger` | `GuardianProtection`, `GuardianResolution` |
| **Simulated Broker** | SHIVA (`simulator.py`) | **Direct reuse** of `SimulatedBroker` + scenario fixtures | Extend with `ExecutionScenario` controls |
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

## 4. Integration Dependencies (Unmerged Branches)

| Dependency | Branch | Commit | Required For | Integration Approach |
|---|---|---|---|---|
| Firm Intelligence | `phase-04-firm-intelligence` | `7981221` | Rule evaluation | Import contracts + `firm_intelligence.py` |
| Risk Authority | `phase-05-risk-authority` | `9a58076` | Sizing, reservations | Import `sizing.py`, `ledger.py`, `authorization.py` |
| Multi-Account Manager | `phase-06-multi-account-manager` | `1a84f44` | Allocation | Import `account_management.py` |
| Account Guardian | `phase-077-risk-state-redesign` | `d0e09a9` | Guardian checks | Import `guardian.py`, `ledger.py`, `continuous_state.py` |
| SHIVA Execution | `phase-08-shiva-offline` | `9cef4ff` | Simulated broker | Import `simulator.py`, `execution.py` |
| Night Backtester | `night-backtester` | `7031ee7` | Checkpoint patterns | Import `checkpoint.py`, `orchestrator.py` |
| V11 Research | `research/backtesting-validation-factory` | `16150c3` | Strategy validation | Import `research_job.py`, `validation_v8.py` |
| A24 Runtime | `phase-a24-runtime-offline` | `eabd61f` | Decision engine, runtime | Import `runtime.py`, `decision.py`, `registry.py` |
| Dashboard | `phase-13-dashboard-foundation` | `c59dcc6` | Report rendering | Import `terminal.py`, `models.py` |
| Notification System | `feature/notification-system` | `05ef3ea` | Fault injection | Import `providers/failure_injection.py` |

> **Note**: Per AGENTS.md, do not copy source from unmerged branches. Document dependencies and prepare integration contracts. Full integration follows consolidated baseline approval.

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

1. **Foundation Contracts & Types** — Simulator-specific Pydantic contracts
2. **Virtual Clock & Replay Controller** — Orchestrate Data Factory playback
3. **Account Lifecycle** — Synthetic prop firm account state machine
4. **Execution Scenarios** — Extend SHIVA broker with scenario controls
5. **Payout Accounting** — Simulator-specific economic tracking
6. **Fault Injection** — Deterministic fault scenarios
7. **Scenario Runner** — Statistical/system-level test orchestration
7. **Reporting** — Machine-readable results for Dashboard
8. **Integration Tests** — End-to-end synthetic simulation

---

## 7. Risk & Safety Notes

- **No live broker paths**: All execution routes through `SimulatedBroker` with `environment="offline"`
- **Fail-closed**: Unknown ACK → uncertainty, not retry permission (per SHIVA contract)
- **No cross-account leakage**: Use `AccountIdentity` everywhere; `canonical_bytes` for isolation
- **Deterministic**: All randomness from explicit seeds; `canonical_bytes` for reproducible hashes
- **Resource bounds**: Configurable queue capacities, batch sizes, memory limits
- **Immutable data**: Reuse Data Factory immutable partitions; no in-place modification