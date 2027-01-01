# BRAHMA Integration Readiness Matrix — B6

> Historical B6 record. The current independent review, corrections and remaining gates are in [BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md](BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md). Earlier blanket PASS/completion claims are superseded by that review and its final qualification evidence.


**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

This matrix specifies BRAHMA's interfaces to VISHNU, Data Factory, SHIVA, MAM,
Risk Authority, Guardian, RulesWatcher, Notification Manager, Dashboard, and
System Launcher. BRAHMA emits readiness evidence only; it never authorizes
trades, submits orders, or alters risk policy. No changes to any existing
module in B1–B6.

A healthy feed is NOT authorization to trade. Unknown or stale evidence is
distinguishable from valid evidence. BRAHMA implements no financial
authorization decisions.

---

## 1. Integration matrix

| Module | Existing contract | Direction | BRAHMA action | Modified? | Gate |
|--------|------------------|-----------|---------------|-----------|------|
| VISHNU strategy runtime | `a24/` registry/features/runtime/lifecycle; `TradeSignal`, `RiskDecision` | BRAHMA → VISHNU (evidence only) | Publishes feed readiness; consumes no signals | No | G2 |
| Data Factory | `data_factory/ticks.py`, `calendar.py`, `store.py` | BRAHMA → Data Factory (read) | Reuses `Tick`, `normalize_quotes`, `Session`/`Bar`/`closed_bars`; read path `as_of` only | No | G2 |
| SHIVA | `shiva/execution.py` `Shiva` | BRAHMA → SHIVA (read-only evidence boundary) | Publishes feed health; no broker dispatch integration | No | G2 |
| MAM | `account_management.py` `allocate`/bounded writers | BRAHMA → MAM (read-only reference) | No allocation/reservation; bounded-writer pattern referenced | No | G2 |
| Risk Authority | `policy_integration.py` `ExposureFeed`/`PolicyAdmission`/`AdmissionProof` | BRAHMA → Risk Authority (evidence only) | Publishes readiness; never on admission hot path | No | G2 |
| Guardian | `risk_authority/guardian.py` `GuardianLedger` | BRAHMA → Guardian (read-only context) | Consumes guardian state as context only; never writes | No | G2 |
| RulesWatcher | `ruleswatcher/` `SourceHealth`/`RuleDefinition`/`WatchStore` | BRAHMA ← RulesWatcher (consume evidence) | Consumes `SourceHealth`/`RuleDefinition`; no parallel rules engine | No | G2 |
| Notification Manager | `notification_system/` `NotificationIntakePort`/`DispatchPort`/`Manager` | BRAHMA → Notification (emit events) | Publishes feed-health `NotificationEvent` via intake port | No | G2 |
| Dashboard | `dashboard/models.py` `DashboardSnapshot`/`ModuleView`/`Health`/`Provenance`; `service.py` `SnapshotSource` | BRAHMA → Dashboard (read-only snapshot) | Exposes `SnapshotSource`-compatible feed readiness view | No | G2 |
| System Launcher | `feature/system-launcher-readiness` at `07c330d` | BRAHMA ↔ Launcher | BLOCKED until launcher publishes stable contract | No | G4 (blocked) |

---

## 2. Per-module interface details

### VISHNU strategy runtime
- BRAHMA publishes `FeedHealth` (immutable, frozen contract) as market-readiness
  evidence through `integration.py` read-only projections.
- VISHNU consumes readiness independently; BRAHMA does not produce
  `TradeSignal` and does not evaluate strategies.
- Reference: `a24/brahma.py` `Brahma.remember_rule`/`rule` pattern (bounded rule
  scoping) is a design reference only; not duplicated.
- Contract: none new; reuse `Freshness`, `SourceHealth`, `FeedHealth`.

### Data Factory
- Reuse `Tick` (`data_factory/ticks.py:84`), `SymbolMapping`/`Instrument`/
  `resolve_symbol`, `normalize_quotes`.
- Reuse `Session`/`Bar`/`closed_bars`/`PERIOD_MINUTES` (`calendar.py`).
- Reuse `DatasetStore.as_of` read path only (historical snapshots). BRAHMA
  never writes to the active archive (HistData NO-GO).
- No second historical storage system created (assignment).

### SHIVA
- `Shiva` (`execution.py`) is offline-only, `SimulatedBroker`, Guardian-checked
  durable claims.
- BRAHMA integrates at the evidence boundary only: publishes feed health that
  SHIVA's consumers may read. BRAHMA does not call `submit`/`advance_protected`/
  `reconcile` and does not touch broker dispatch.
- Frozen SHIVA boundary preserved.

### MAM (Multi-Account Manager)
- `account_management.py` `allocate()`/`allocate_policy()`,
  `ReservationWriter`/`IntegratedWriter`, `SerializedWriter`/`BoundedPolicyWriter`.
- BRAHMA references bounded-writer patterns for its own bounded queues;
  performs no allocation or reservation.
- No BRAHMA-facing MAM interface exists at baseline; none created in B1–B6.

### Risk Authority
- `ExposureFeed`/`PolicyAdmission`/`AdmissionProof` (`policy_integration.py`).
  `AdmissionProof.authorizes_dispatch=False`.
- BRAHMA publishes feed readiness off the admission hot path; never
  participates in `RiskDecision.coherent_decision`.
- Phase 7.7 targets (p95 ≤50ms, p99 ≤150ms, ≥97% admission) remain owned by
  the Risk Authority workstream; BRAHMA introduces no blocking calls into
  admission.

### Guardian
- `GuardianLedger`, `guardian_state`, `balances` (read-only context, per
  `offline/observer.py` usage).
- BRAHMA consumes guardian state only as context; never writes to Guardian.

### RulesWatcher
- `SourceHealth`/`RuleDefinition`/`FieldEvidence`/`Capture` (`rule_evidence.py`);
  `WatchStore` (`store.py`); `research_sources`/`LAUNCH_FIRMS` (`registry.py`).
- BRAHMA consumes rule evidence; `RuleDefinition.blocks_new_risk()` informs
  readiness gating but BRAHMA never writes rules.
- No parallel rules engine; no invented prop-firm restrictions (assignment).
- `OfflineWatcher`/`OfflineAdapters.run_once`/`run_lease` (no background loop)
  is the offline pattern BRAHMA follows.

### Notification Manager
- `NotificationIntakePort`/`NotificationDispatchPort` (`ports/`); `NotificationManager`
  (`services/manager.py`): `notify`/`notify_batch`/`notify_risk_breach`/
  `notify_execution_failure`/`notify_infrastructure_event`.
- BRAHMA emits feed-health/readiness `NotificationEvent` via
  `NotificationIntakePort` only (`notifications.py` `NotificationPublisher`).
- No Telegram/SMTP/webhook delivery; no separate notification service (assignment).
- `FixtureObserver` (`offline/observer.py`) is the offline notification pattern
  reference.
- Notifications are bounded, deduplicated, and isolated from ingestion. Slow or
  unavailable notification consumers do not block feed processing (B-D08).

### Dashboard
- `DashboardSnapshot`/`ModuleView`/`AccountView`/… (`models.py`); `Health` =
  healthy|degraded|blocked|stale|unavailable|planned; `Provenance` =
  accepted_contract|synthetic_fixture|unavailable.
- `DashboardService`/`SnapshotSource`/`Principal`/bounded `max_age` (`service.py`)
  — read-only.
- BRAHMA conforms to `SnapshotSource` and publishes a feed-readiness `ModuleView`
  via `integration.py` `feed_health_module_view()`.
- A per-module view is NOT a complete `DashboardSnapshot` (B5) and never claims
  to satisfy the full dashboard contract.
- Dashboard branch (`feature/dashboard-backend` at `add6756`) is not modified.

### System Launcher
- Draft PR #31 `feature/system-launcher-readiness` at `07c330d` — separate
  workstream.
- BRAHMA readiness/startup/shutdown integration to the launcher is BLOCKED
  until the launcher publishes a stable contract.
- No launcher integration code in B1–B6.

---

## 3. Safety invariants (integration)

| # | Invariant | Status |
|---|-----------|--------|
| I1 | BRAHMA never produces `TradeSignal`, `RiskDecision`, or `AdmissionProof` with `authorizes_dispatch=True` | Verified — no such types in `src/trishul/brahma/` |
| I2 | Feed readiness is never authorization to trade | Verified — `FeedHealth` has no authorization fields |
| I3 | BRAHMA is off the synchronous admission hot path (Phase 7.7 latency targets protected) | Verified — no blocking provider calls, no Risk Authority imports |
| I4 | Unknown/stale evidence distinguishable from valid | Verified — `Freshness` `"unknown"`/`"stale"` vs `"fresh"`; `FeedHealth.state` distinct |
| I5 | No writes to SHIVA, Guardian, Risk Authority, MAM, RulesWatcher, Data Factory write path, Dashboard, or Notifications delivery | Verified — `integration.py` has no downstream imports |
| I6 | No direct `MetaTrader5` import or real terminal in offline qualification | Verified — grep clean |

---

## 4. Integration gates

| Gate | Condition | Status |
|------|-----------|--------|
| G1 | Owner design approval (B0 design docs) | Complete — approved |
| G2 | Implementation of `src/trishul/brahma/` package + offline synthetic tests | Complete — B1–B6 implemented, 162 tests pass |
| G3 | Cross-workstream integration review (Dashboard, Notification, RulesWatcher read-only contracts) | Pending — owner to schedule |
| G4 | System Launcher interface | BLOCKED on `feature/system-launcher-readiness` (`07c330d`) |

---

## 5. Independent vs blocked work

**Independent (BRAHMA-owned, complete in B1–B6):**
- `FeedHealth` publication through `NotificationIntakePort` and
  `DashboardService.SnapshotSource` (read-only conformance).
- Consumption of `SourceHealth`/`RuleDefinition` from RulesWatcher (read-only,
  via `integration.py` `rules_evidence_read_side()`).
- Read of `Tick`/`normalize_quotes`/`Session`/`Bar`/`closed_bars` from Data
  Factory (read-only).

**Blocked (external dependency):**
- System Launcher startup/shutdown/supervision integration — blocked on
  `feature/system-launcher-readiness` at `07c330d`.
- Any change to frozen V11, SHIVA broker dispatch, Guardian write path, Risk
  Authority admission, MAM allocation, RulesWatcher write path, Data Factory
  write/archive, Dashboard branch, or Notifications delivery — outside BRAHMA
  scope; requires separate approval.

No existing files modified.
