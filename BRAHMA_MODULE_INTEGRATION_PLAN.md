# BRAHMA Module Integration Plan — B5

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

## 1. Scope

Specifies BRAHMA's interfaces to VISHNU, Data Factory, SHIVA, MAM, Risk Authority, Guardian, RulesWatcher, Notification Manager, Dashboard, and System Launcher. Uses existing authoritative contracts wherever possible. BRAHMA emits readiness evidence only; it never authorizes trades, submits orders, or alters risk policy. No changes to any existing module in Stage B0.

A healthy feed is NOT authorization to trade. Unknown or stale evidence is distinguishable from valid evidence. BRAHMA implements no financial authorization decisions.

## 2. Integration matrix

| Module | Existing contract | Direction | BRAHMA action | Modified? |
|--------|------------------|-----------|---------------|-----------|
| VISHNU strategy runtime | `a24/` registry/features/runtime/lifecycle; `TradeSignal`, `RiskDecision` | BRAHMA -> VISHNU (evidence only) | Publishes feed readiness; consumes no signals | No |
| Data Factory | `data_factory/ticks.py`, `calendar.py`, `store.py` | BRAHMA -> Data Factory (read) | Reuses `Tick`, `normalize_quotes`, `Session`/`Bar`/`closed_bars`; read path `as_of` only | No |
| SHIVA | `shiva/execution.py` `Shiva` | BRAHMA -> SHIVA (read-only evidence boundary) | Publishes feed health; no broker dispatch integration | No |
| MAM | `account_management.py` `allocate`/bounded writers | BRAHMA -> MAM (read-only reference) | No allocation/reservation; bounded writer pattern referenced | No |
| Risk Authority | `policy_integration.py` `ExposureFeed`/`PolicyAdmission`/`AdmissionProof` | BRAHMA -> Risk Authority (evidence only) | Publishes readiness; never on admission hot path | No |
| Guardian | `risk_authority/guardian.py` `GuardianLedger` | BRAHMA -> Guardian (read-only) | Consumes guardian state as context only | No |
| RulesWatcher | `ruleswatcher/` `SourceHealth`/`RuleDefinition`/`WatchStore` | BRAHMA <-> RulesWatcher (consume evidence) | Consumes `SourceHealth`/`RuleDefinition`; no parallel rules engine | No |
| Notification Manager | `notification_system/` `NotificationIntakePort`/`DispatchPort`/`Manager` | BRAHMA -> Notification (emit events) | Publishes feed-health `NotificationEvent` via intake port | No |
| Dashboard | `dashboard/models.py` `DashboardSnapshot`/`ModuleView`/`Health`/`Provenance`; `service.py` `SnapshotSource` | BRAHMA -> Dashboard (read-only snapshot) | Exposes `SnapshotSource`-compatible feed readiness view | No |
| System Launcher | `feature/system-launcher-readiness` at `07c330d` | BRAHMA <-> Launcher | BLOCKED until launcher publishes stable contract | No (blocked) |

## 3. Per-module interface details

### VISHNU strategy runtime
- BRAHMA publishes `FeedHealth` (immutable, frozen contract) as market-readiness evidence.
- VISHNU consumes readiness independently; BRAHMA does not produce `TradeSignal` and does not evaluate strategies.
- Reference: `a24/brahma.py` `Brahma.remember_rule`/`rule` pattern (bounded rule scoping) is a design reference only; not duplicated.
- Contract: none new; reuse `Freshness`, `SourceHealth`, `FeedHealth`.

### Data Factory
- Reuse `Tick` (`data_factory/ticks.py:84`), `SymbolMapping`/`Instrument`/`resolve_symbol`, `normalize_quotes`.
- Reuse `Session`/`Bar`/`closed_bars`/`PERIOD_MINUTES` (`calendar.py`).
- Reuse `DatasetStore.as_of` read path only (historical snapshots). BRAHMA never writes to the active archive (HistData NO-GO).
- No second historical storage system created (assignment).

### SHIVA
- `Shiva` (`execution.py`) is offline-only, `SimulatedBroker`, Guardian-checked durable claims.
- BRAHMA integrates at the evidence boundary only: publishes feed health that SHIVA's consumers may read. BRAHMA does not call `submit`/`advance_protected`/`reconcile` and does not touch broker dispatch.
- Frozen SHIVA boundary preserved.

### MAM (Multi-Account Manager)
- `account_management.py` `allocate()`/`allocate_policy()`, `ReservationWriter`/`IntegratedWriter`, `SerializedWriter`/`BoundedPolicyWriter`.
- BRAHMA references bounded-writer patterns for its own bounded queues; performs no allocation or reservation.
- No BRAHMA-facing MAM interface exists at baseline; none created in Stage B0.

### Risk Authority
- `ExposureFeed`/`PolicyAdmission`/`AdmissionProof` (`policy_integration.py`). `AdmissionProof.authorizes_dispatch=False`.
- BRAHMA publishes feed readiness off the admission hot path; never participates in `RiskDecision.coherent_decision`.
- Phase 7.7 targets (p95 ≤50ms, p99 ≤150ms, ≥97% admission) remain owned by the Risk Authority workstream; BRAHMA introduces no blocking calls into admission.

### Guardian
- `GuardianLedger`, `guardian_state`, `balances` (read-only context, per `offline/observer.py` usage).
- BRAHMA consumes guardian state only as context; never writes to Guardian.

### RulesWatcher
- `SourceHealth`/`RuleDefinition`/`FieldEvidence`/`Capture` (`rule_evidence.py`); `WatchStore` (`store.py`); `research_sources`/`LAUNCH_FIRMS` (`registry.py`).
- BRAHMA consumes rule evidence; `RuleDefinition.blocks_new_risk()` informs readiness gating but BRAHMA never writes rules.
- No parallel rules engine; no invented prop-firm restrictions (assignment).
- `OfflineWatcher`/`OfflineAdapters.run_once`/`run_lease` (no background loop) is the offline pattern BRAHMA follows.

### Notification Manager
- `NotificationIntakePort`/`NotificationDispatchPort` (`ports/`); `NotificationManager` (`services/manager.py`): `notify`/`notify_batch`/`notify_risk_breach`/`notify_execution_failure`/`notify_infrastructure_event`.
- BRAHMA emits feed-health/readiness `NotificationEvent` via `NotificationIntakePort` only.
- No Telegram/SMTP/webhook delivery; no separate notification service (assignment).
- `FixtureObserver` (`offline/observer.py`) is the offline notification pattern reference.

### Dashboard
- `DashboardSnapshot`/`ModuleView`/`AccountView`/… (`models.py`); `Health` = healthy|degraded|blocked|stale|unavailable|planned; `Provenance` = accepted_contract|synthetic_fixture|unavailable.
- `DashboardService`/`SnapshotSource`/`Principal`/bounded `max_age` (`service.py`) — read-only.
- BRAHMA conforms to `SnapshotSource` and publishes a feed-readiness `ModuleView`. Dashboard branch (`feature/dashboard-backend` at `add6756`) is not modified.

### System Launcher
- Draft PR #31 `feature/system-launcher-readiness` at `07c330d` — separate workstream.
- BRAHMA readiness/startup/shutdown integration to the launcher is BLOCKED until the launcher publishes a stable contract.
- No launcher integration code in Stage B0.

## 4. Safety invariants (integration)

1. BRAHMA never produces `TradeSignal`, `RiskDecision`, or `AdmissionProof` with `authorizes_dispatch=True`.
2. Feed readiness is never authorization to trade.
3. BRAHMA is off the synchronous admission hot path (Phase 7.7 latency targets protected).
4. Unknown/stale evidence is distinguishable from valid (`Freshness` `"unknown"`/`"stale"` vs `"fresh"`; `SourceHealth.state` `"unknown"`/`"missing"`/`"blocked"`).
5. No writes to SHIVA, Guardian, Risk Authority, MAM, RulesWatcher, Data Factory write path, Dashboard, or Notifications delivery.
6. No direct `MetaTrader5` import or real terminal in offline qualification.

## 5. Integration gates

| Gate | Condition | Status |
|------|-----------|--------|
| G1 | Owner design approval (this document set) | Pending |
| G2 | Implementation of `src/trishul/brahma/` package + offline synthetic tests | Post-G1 |
| G3 | Integration review with Dashboard, Notification, RulesWatcher workstreams (read-only contracts) | Post-G2 |
| G4 | System Launcher interface | BLOCKED on `feature/system-launcher-readiness` (07c330d) |

## 6. Independent vs blocked work

**Independent (BRAHMA-owned):**
- `FeedHealth` publication through `NotificationIntakePort` and `DashboardService.SnapshotSource`.
- Consumption of `SourceHealth`/`RuleDefinition` from RulesWatcher (read-only).
- Read of `Tick`/`normalize_quotes`/`Session`/`Bar`/`closed_bars` from Data Factory.

**Blocked (external dependency):**
- System Launcher startup/shutdown/supervision integration — blocked on `feature/system-launcher-readiness` at `07c330d`.
- Any change to frozen V11, SHIVA broker dispatch, Guardian write path, Risk Authority admission, MAM allocation, RulesWatcher write path, Data Factory write/archive, Dashboard branch, or Notifications delivery — outside BRAHMA scope.

## 7. File inventory (design only)

| File | Status |
|------|--------|
| BRAHMA_MODULE_INTEGRATION_PLAN.md | new |
| src/trishul/brahma/ | not created (post-approval) |

No existing files modified.