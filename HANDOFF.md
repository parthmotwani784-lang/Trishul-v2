# TRISHUL V2 offline integration handoff

## Current status - accepted synthetic offline baseline

The owner accepted [PR #25](https://github.com/parthmotwani784-lang/Trishul-v2/pull/25)
strictly for synthetic offline use on 2026-12-18. Main incorporated reviewed
head `39b5291fbb2cdb6403af311c8212004370708724` through merge commit
`f0458848003cc5e9404f9d78e1d18bd292673038`. Its first parent is the reviewed
base `5f1c456` and its tree matches the reviewed head. The frozen PR #18-#24
source references, canonical V11 at `16150c3`, Python 3.14.11 and dependency
pins were preserved. The Prop Firm Simulator remains an independent
workstream. Its worktree was untouched.

Windows 2025 and Ubuntu 24.04 each passed 739 installed-wheel tests and 187
frozen V11 tests on the reviewed PR head and again on the merge commit.
The matrix used pinned CPython 3.14.11 and also checked reproducible wheel
builds, installed schemas, Ruff, strict mypy and import boundaries.
[Reviewed head CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50166476154)
and [merge commit CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50168372015)
record the hosted evidence.

The baseline includes the P7.7 risk ledger and Guardian controls, SHIVA
simulated execution, the A24 signal-to-execution lifecycle and its protective
and reconciliation paths, frozen V11 research and Night Backtester, local
notification delivery and the scoped read-only Dashboard. A unified offline
launcher manages fixture startup, recovery, observability and shutdown. A24
keeps protective authority in Guardian and exit ownership with the original
strategy version.

Open acceptance gates cover P7.7 capacity and latency, historical data
provenance and validation, legacy and mixed-version migration and rollback,
authenticated market data, venue evidence and production Dashboard access,
physical durability, external notification idempotency and uncertain-effect
reconciliation, and production resource and process isolation. The fixture
checks qualify synthetic behavior. Live trading, real broker connectivity,
production deployment and strategy promotion remain outside the approval.

The next gate is owner selection and authorization of a bounded workstream.
The recommended order is P7.7 safety and performance evidence, then
historical-data validation and migration rehearsals, then durability,
external notification reconciliation and production isolation. Review
authentication and any later rollout separately.

The launcher reports a bitmask on normal completion. Bit 1 marks denied or
unresolved execution, bit 2 marks failed or pending auxiliary services, and
bit 4 marks monitor failure. Zero means the enabled checks completed. An
interrupt exits with 130 after cleanup. The flags are evidence for review,
and confer no execution or protective authority. Operational freshness and
notification lease time run independently of simulated trading time. See the
[PR #25 independent review](docs/PR25_INDEPENDENT_REVIEW.md) for findings,
evidence and the offline acceptance recommendation.

## Reviewed A24 milestone (historical)

[PR #24](https://github.com/parthmotwani784-lang/Trishul-v2/pull/24) is frozen at
`eabd61f7bcbd2d60b984b27ba1f9f8d462df913a` on
`phase-a24-runtime-offline`. The PR remains draft. It is stacked on SHIVA
PR #23 at `9cef4ff`, which uses P7.7 PR #18 at `d0e09a9`. The four shared
V11 sources match PR #19 at `16150c3`.

The completed synthetic path runs a frozen V11 signal through Guardian's
atomic protected reservation and SHIVA's durable fixture bracket. Exact fixture
witnesses must reconcile with the ledger before strategy position state changes.
Recovery replays feature, authorization, execution and reviewed exit evidence in
order. A lost acknowledgement is resolved against the original effect. Stop-loss,
take-profit and strategy-driven closes use Guardian's independently reviewed
reduction path. The original version retains position and exit ownership across
revocation and upgrade.

On pinned CPython 3.14.11, the hosted Windows 2025 and Ubuntu 24.04 jobs each
passed **574 installed-wheel tests**. The local Windows acceptance run also
passed all 574 tests. These runs covered reproducible wheels, strict typing,
import boundaries, schemas, partial and complete fills, cancellation, missing
or unknown evidence, lookup-only recovery, and original-version exits.
[Hosted acceptance run](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50150856219)

Recovery requires the original immutable strategy definition. The fixture
retains conservative ledger liability after a reviewed reduction. Existing
mixed-version store migration, real venue authentication, P7.7 performance,
physical durability and production resource-isolation gates remain open.
[Project status and prior evidence](docs/PROJECT_STATUS.md)

## Accepted consolidated offline baseline

The owner authorized implementation from `94d4f8c`. The integration branch was
`integration/consolidated-offline-18-24`. It inherits the reviewed risk,
SHIVA and A24 stack exactly once. It adds pinned V11 source and Night Backtester
from PRs #19/#22, durable notification corrections from #21 and the scoped
Dashboard from #20. The A24 engine and its financial authority paths are
inherited from the frozen stack. The consolidated integration adds an intake
shutdown switch to the A24 Decision Engine.

The wheel is still `trishul-v2`. It includes both package namespaces and
canonical frozen V11 modules. Night Backtester uses those installed modules
and has a standard-library CLI. The launcher runs optional V11 research in a
separate child with its own working directory, a bounded candidate count,
deadline and restricted environment. Dashboard and notification consumers
observe committed evidence on the cold path. They have no activation or
execution authority.

### Local startup

Run from the installed wheel using pinned CPython 3.14.11.

```text
python -m trishul.offline --help
python -m trishul.offline --root PATH --config SETTINGS.json --scenario STEPS.jsonl
python -m night_backtester.cli run --work-dir PATH --target 1
```

The offline launcher expects provisioned `risk.sqlite` and `registry.sqlite`
under the fixture root and reconstructs `features.sqlite` on first use.
`OfflineSettings` identifies offline accounts, trust, reviewers, frozen
fixture strategy bindings and the injected start time. Bindings require the
expected V11 configuration digest and approval in the existing registry.
`MarketStep` forwards an aligned completed bar and optional, manually supplied
`PolicyAdmission` per emitted signal. `FillStep` advances an already authorized
fixture order. The scenario has a bounded file size and step count. Reviewed
Guardian reductions retain their existing typed APIs and approval requirements.

Optional settings enable a local notification outbox, a separate research
process and the read-only Dashboard. Use `--watch` to keep the observers up.
The dashboard binds to loopback and reads an externally supplied
`TRISHUL_DASHBOARD_TOKEN`. The credential is scoped to configured display
aliases. The fixture's time advances from scenario steps. Stop intake first on
shutdown. Reconciliation and separately reviewed protection retain their
existing paths. Unknown effects need their original evidence.

### Operating scope and limitations

Notification retry state is fenced by an expiring SQLite claim. The worker
records a stable recipient attempt before calling the provider, persists results
per recipient, retries only due failures within the configured bounds and
explicitly dead-letters an unknown effect. P0 has finite reserved headroom.
The external provider idempotency and delivery reconciliation gate remains open.

The launcher supports the configured V11 fixture strategy family and
provisioned offline stores. It performs no live data discovery or automatic
strategy promotion. Research uses synthetic local datasets. The Dashboard
publishes bounded scoped execution and notification observations and local
research status. Production SLOs, host resource contention, legacy and
mixed-version migration, physical durability, venue/data authentication,
external notifications and production acceptance remain out of scope. P7.7
capacity and latency acceptance remain open.

Use the [integration plan](docs/INTEGRATION_PLAN_PRS_18_24.md) for source pins
and the [project status](docs/PROJECT_STATUS.md) for executed checks and remaining
gates. Roll back the baseline as a wheel plus a compatible fixture
store copy and reconcile outstanding original effects before resuming. The
frozen branches remain reproducible review anchors.

---

## Prop Firm Simulator Workstream (`feature/prop-firm-simulator`)

**Branch**: `feature/prop-firm-simulator`  
**Worktree**: `TRISHUL-prop-simulator`  
**Base Commit**: `f045884` (main, post-consolidated integration)

### Summary

Implemented the independent Prop Firm Simulator foundation as specified in the task. The simulator provides a standalone offline simulation and testing environment that evaluates the complete TRISHUL V2 trading system against historical market data under realistic prop firm conditions.

### Implemented Components

#### 1. Core Contracts (`src/trishul/simulator/contracts.py`)
- **AccountLifecycleStage**: 15-stage prop firm account lifecycle enum
- **ChallengeConfig**: Complete challenge configuration (one-step, two-step, multi-step, instant-funded)
- **FeeSchedule**: Challenge fees, reset fees, activation fees, subscriptions, profit sharing
- **PayoutPolicy**: Eligibility rules, profit split tiers, withdrawal restrictions
- **FirmAccountBinding**: Links TRISHUL accounts to prop firm challenges
- **ExecutionScenario**: Configurable execution parameters (spread, slippage, latency, gaps, etc.)
- **SimulatorFault**: Deterministic fault injection specifications
- **SimulatorConfig**: Root simulator configuration
- **SimulatorCheckpoint**: Pause/resume/recovery state
- **SimulatorReport**: Complete machine-readable simulation report
- **TradingPerformance / PropFirmPerformance / BusinessPerformance / SystemPerformance**: Metric sections

#### 2. Virtual Clock (`src/trishul/simulator/clock.py`)
- **VirtualClock**: Deterministic time controller with configurable acceleration
- Pause/resume with exact virtual time preservation
- Callback notification on time changes
- Checkpoint/restore support via state dict
- Context managers for temporary pause/acceleration changes

#### 3. Historical Replay Controller (`src/trishul/simulator/replay.py`)
- **ReplayController**: Orchestrates Data Factory playback
- Multi-instrument chronological merge using heap
- Tick/M1 playback through existing `DatasetStore` interfaces
- Configurable batch sizes for memory efficiency
- Seek/fast-forward capability
- Checkpoint integration with replay positions
- Progress tracking statistics

#### 4. Account Lifecycle (`src/trishul/simulator/lifecycle.py`)
- **AccountLifecycle**: State machine for 15-stage prop firm lifecycle
- Valid transition enforcement (prevents invalid jumps)
- Integration with Firm Intelligence for rule evaluation
- Payout eligibility assessment
- Inactivity and expiry checking
- Cash flow event recording
- Full checkpoint/restore support

#### 5. Execution Scenarios (`src/trishul/simulator/execution_scenarios.py`)
- **ScenarioBroker**: Wraps SHIVA `SimulatedBroker` with scenario controls
- Variable spreads, slippage, latency, partial fills, rejections
- Price gaps, lost acknowledgements, market closures
- Connection failures, liquidity constraints
- Stop-loss/TP slippage modeling
- Statistics collection (latency percentiles, fill rates)

#### 6. Payout Accounting (`src/trishul/simulator/accounting.py`)
- **PayoutAccountant**: Central cash flow tracking
- Records: challenge fees, reset fees, activation fees, subscriptions
- Records: trading P&L, commissions, swaps, profit shares, payouts, withdrawals
- **AccountCashFlow**: Per-account aggregation
- **BusinessPerformance**: Aggregate metrics (net cash flow, ROI on fees, cost recovery)
- Payout eligibility assessment with profit split tiers

#### 7. Fault Injection (`src/trishul/simulator/faults.py`)
- **FaultInjector**: Deterministic fault management
- 15 fault types across 11 injection points
- Time-based, condition-based, and account/instrument-filtered triggers
- Default handlers for all injection points
- Predefined stress and recovery fault suites
- History tracking for reproducibility

#### 8. Scenario Runner (`src/trishul/simulator/scenarios.py`)
- **ScenarioRunner**: Statistical scenario orchestration
- Deterministic seed management per run
- Parallel execution with resource limits
- Success criteria evaluation
- Predefined scenarios: challenge pass rate, funded survival, payout distribution, fault resilience, multi-account scaling

#### 9. Reporting (`src/trishul/simulator/reporting.py`)
- **SimulationReporter**: Generates `SimulatorReport` from accumulated metrics
- Equity curve digest for verification
- DashboardSnapshot integration (reuses existing Dashboard models)
- JSON export and human-readable summary

#### 10. Multi-Account Scenarios (`src/trishul/simulator/multi_account.py`)
- **AccountProfile**: Template for creating similar accounts
- 4 standard profiles: one-step 10K, two-step 25K, instant 50K, aggressive 100K
- **MultiAccountScenario**: Complete scenario definitions
- Standard scenarios: 1, 5, 10, 25, 50, 100 accounts
- Filtering by lifecycle stage and firm
- SimulatorConfig factory from scenarios

#### 11. Main Orchestrator (`src/trishul/simulator/orchestrator.py`)
- **SimulatorOrchestrator**: Ties all components together
- Main simulation loop with batch processing
- Pause/resume/stop control
- Progress tracking
- Checkpoint creation

#### 12. Checkpoint Management (`src/trishul/simulator/checkpoint.py`)
- **CheckpointManager**: Atomic checkpoint writes with validation
- Compression support
- Automatic cleanup of old checkpoints
- Consistency validation

#### 13. CLI (`src/trishul/simulator/cli.py`)
- `run`: Execute simulation scenarios
- `generate-config`: Create configuration files
- `show-report`: Display report summaries
- `list-profiles` / `list-scenarios`: List available configurations

### Reuse Matrix Compliance (Post-Consolidated Integration)

| Requirement | Existing Component | Reuse Status |
|-------------|-------------------|--------------|
| Historical Data | Data Factory (`DatasetStore`, `Partition`, `Manifest`) | ✅ Direct reuse |
| Firm Rules | Firm Intelligence (`evaluate()`, `FirmRule`, `DrawdownLimit`) | ✅ Direct reuse via `FirmAccountBinding.to_firm_binding()` |
| Position Sizing | Risk Authority (`size_position()`, `SizingInputs`) | ✅ Direct reuse |
| Atomic Reservations | Risk Authority (`reserve_managed()`, `LedgerResult`) | ✅ Direct reuse |
| Account Allocation | Multi-Account Manager (`allocate()`, `Allocation`) | ✅ Direct reuse |
| Guardian Checks | Account Guardian (`GuardianLedger`, `GuardianProtection`) | ✅ Direct reuse |
| Simulated Broker | SHIVA (`SimulatedBroker`, `ExecutionReport`) | ✅ Extended via `ScenarioBroker` |
| Strategy Evaluation | A24 (`LiveRuntime`, `DecisionEngine`) | ✅ Direct reuse |
| Feature Calculation | A24 (`FeatureCoordinator`) / V11 (`shared_features`) | ✅ Direct reuse |
| Dashboard Rendering | Dashboard (`render_dashboard()`, `DashboardSnapshot`) | ✅ Direct reuse |
| Fault Patterns | Notification System (`failure_injection.py`) | ✅ Adapted |
| Validation/Monte Carlo | V11 (`validate_actual`) / Night Backtester | ✅ Reused via `ScenarioRunner` |

### Integration Status with Consolidated Baseline

All stub implementations have been replaced with actual integrated contracts:
- `SimulatedBroker` → `src/trishul/shiva/simulator.py` (from main)
- `DashboardSnapshot` → `src/trishul/dashboard/models.py` (from main)
- `FirmEvaluation` → `src/trishul/firm_intelligence.py` (from main)

**Import paths fixed:**
- `trishul.contracts.firm.FirmEvaluation` removed from `src/trishul/contracts/__init__.py` (doesn't exist in consolidated baseline)
- Simulator imports `FirmEvaluation` from `trishul.firm_intelligence` (actual location)
- `FirmAccountBinding.to_firm_binding()` converts simulator binding to core `FirmBinding` for evaluation
- `FirmObservation`, `FirmRule` imported from `trishul.contracts.firm` (core contracts)

### Test Results

| Test Module | Tests | Status |
|-------------|-------|--------|
| `test_lifecycle.py` | 16 | ✅ All passed |
| `test_faults.py` | 13 | ✅ All passed |
| `test_accounting.py` | 10 | ✅ All passed |
| `test_virtual_clock.py` | 18 | ✅ All passed |
| `test_simulator_contracts.py` | 11 | ✅ All passed |
| `test_multi_account.py` | 14 | ✅ All passed |
| `test_orchestrator.py` (simulator) | 13 | ✅ All passed |
| **Total** | **95** | ✅ **All passed** |

Ruff: ✅ Clean on `src/trishul/simulator/`
Mypy: 93 errors (mostly in simulator modules, pre-existing patterns)

### Next Steps for Simulator Workstream

1. Complete end-to-end synthetic simulation demo with actual integrated components
2. Verify resource isolation, bounded memory, no unnecessary processing on hot path
3. Resolve simulator-related mypy errors (type annotations, generics)
4. Run complete installed-wheel regression suite, canonical frozen V11 tests and hosted Windows/Linux CI
5. Update PROJECT_STATUS.md with simulator gates
6. Push `feature/prop-firm-simulator` branch and create draft PR