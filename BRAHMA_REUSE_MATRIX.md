# BRAHMA Reuse Matrix — Stage B0

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

## Reuse decision key

| Decision | Meaning |
|----------|---------|
| `PORT` | Adopt existing component unchanged into BRAHMA's layer (per MIGRATION_POLICY file-level matrix) |
| `REFACTOR` | Reuse with non-behavioral adaptation (new module, same contract) |
| `MERGE` | Extend an existing module owned by BRAHMA |
| `REBUILD` | Rebuild inside BRAHMA because no compatible component exists |
| `RETIRE` | Not applicable; existing approach superseded |
| `NEW` | New BRAHMA-owned component |
| `BENCHMARK` | Measure existing behavior before depending on it |
| `BLOCKED` | Dependent on another workstream; cannot decide yet |

## Component-by-component matrix

### Core contracts (src/trishul/contracts/)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `Contract` base (strict/frozen/extra=forbid, schema_version=1) | `contracts/types.py:119` | `PORT` | Direct reuse; BRAHMA contracts inherit this base. |
| `ExactDecimal` / `PositiveDecimal` / `NonnegativeDecimal` / `Confidence` | `contracts/types.py:100-108` | `PORT` | Exact wire decimal rules; BRAHMA prices use these. |
| `UtcTime` / `utc_datetime` / `classify_window` | `contracts/types.py:84-116` | `PORT` | UTC enforcement and freshness classification reused verbatim. |
| `Freshness` = fresh\|stale\|unknown | `contracts/types.py:34` | `PORT` | BRAHMA feed freshness uses the same 3-state lattice. |
| `Identifier` / `Digest` / `Currency` | `contracts/types.py:27-29` | `PORT` | Identity/digest types reused. |
| `decode_contract` / `verified_contract` / `canonical_bytes` | `contracts/types.py:151-181` | `PORT` | Immutable wire verification reused for feed evidence envelopes. |
| `InstrumentSpec` | `contracts/market.py:23` | `REFACTOR` | Reused as the instrument-spec contract; BRAHMA adds a feed-scoped instrument registry (new module) that produces `InstrumentSpec` instances without modifying `market.py`. |
| `Quote` / `MarketTrade` / `ClosedBar` / `MarketData` | `contracts/market.py:63-96` | `PORT` | Direct reuse as the normalized observation envelope. |
| `MarketEvent` | `contracts/market.py:99` | `PORT` | Direct reuse; causal timestamp validation (`received_at >= event_at`) is exactly BRAHMA's causality requirement. |
| `TradeSignal` / `RiskDecision` / `GuardianState` | `contracts/decision.py` | `PORT` (read-only) | Consumed only as evidence; BRAHMA never produces `TradeSignal` or `RiskDecision`. |
| `AccountIdentity` / `SessionIdentity` / `StrategyIdentity` / `AccountSnapshot` | `contracts/identity.py` | `PORT` | Account/session binding reuses these identities. |
| `RuleDefinition` / `SourceHealth` / `FieldEvidence` / `Capture` / `SourceRevision` | `contracts/rule_evidence.py` | `PORT` (read-only) | Rule evidence consumed; `blocks_new_risk()` and `SourceHealth.state` reused for readiness gating. BRAHMA does not write rules. |
| `ExposureFeed` / `PolicyAdmission` / `AdmissionProof` | `contracts/policy_integration.py` | `PORT` (read-only) | Consumed as admission evidence; `AdmissionProof.authorizes_dispatch=False` enforced. BRAHMA never writes these. |

### Data Factory (src/trishul/data_factory/)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `Tick` dataclass | `ticks.py:84` | `PORT` | Direct reuse; BRAHMA ticks are `Tick` instances (source/instrument/source_symbol/tick_id/sequence/event_at/available_at/availability/bid/ask/sizes). |
| `SymbolMapping` / `Instrument` / `resolve_symbol` / `price_increment` | `ticks.py:18-74` | `REFACTOR` | Symbol mappings reused; BRAHMA adds a feed-scoped mapping registry that resolves source symbols without modifying `ticks.py`. |
| `normalize_quotes` | `ticks.py:152` | `PORT` | Identity dedup + sort by `(event_at, sequence, tick_id)` reused for duplicate suppression and ordering. |
| `Session` / `Bar` / `closed_bars` / `PERIOD_MINUTES` | `calendar.py` | `REFACTOR` | Session/bar construction reused; BRAHMA adds closure-calendar awareness (expected vs unexpected missing data) without modifying `calendar.py`. |
| `DatasetStore` / `Partition` / `Manifest` / `publish`/`append`/`recover`/`as_of` | `store.py` | `BENCHMARK` + `PORT` (read path) | Immutable Parquet/Zstandard store with DuckDB read-only (`external_access=false`) reused for historical snapshots. BRAHMA does not write to the active historical archive (NO-GO). Read path `as_of` reused; write path not used by BRAHMA live feed. |
| `Source` Literal (dukascopy/histdata/mt5/synthetic) | `ticks.py:11` | `PORT` | Feed source taxonomy reused. |

### RulesWatcher (src/trishul/ruleswatcher/)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `WatchStore` | `store.py` | `PORT` (read-only) | SQLite store with `QUEUE_MAX=256`, leases, permits, health, outbox. BRAHMA reads rule evidence; does not write. |
| `research_sources` / `LAUNCH_FIRMS` (11 firms) | `registry.py` | `PORT` (read-only) | Firm catalog reused for source-scoped rule evidence. |
| `ControlledTransport` (deny-by-default, TLS binding, public DNS only) | `transport.py` | `PORT` (read-only) | Transport security pattern referenced for BRAHMA feed connections; BRAHMA does not modify `transport.py`. |
| `OfflineWatcher` / `OfflineAdapters` / `run_once`/`run_lease` (NO background loop) | `worker.py` | `REFERENCE` | Offline, no-background-loop pattern is the model BRAHMA follows for bounded workers. BRAHMA does not modify `worker.py`. |

### Notification System (src/trishul/notification_system/)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `NotificationPayload` / `Envelope` / `Outbox` / `Event` | `contracts/notification.py` | `PORT` | Event envelope reused for BRAHMA feed-health/readiness notification events. |
| `NotificationIntakePort` / `NotificationDispatchPort` | `ports/intake.py`, `ports/dispatch.py` | `PORT` | BRAHMA emits events through existing intake/dispatch ports; no new delivery provider. |
| `NotificationManager` (`notify`/`notify_batch`/category methods) | `services/manager.py` | `PORT` (read-only) | Durable manager reused; BRAHMA produces events only, does not implement Telegram/SMTP/webhook. |

### Dashboard (src/trishul/dashboard/)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `DashboardSnapshot` / `ModuleView` / `AccountView` / … | `models.py` | `REFACTOR` | Read-only snapshot model reused as the shape of BRAHMA readiness evidence; `Health`/`Provenance` enums reused. BRAHMA adds a feed-health module view without modifying `models.py`. |
| `DashboardService` / `SnapshotSource` / `Principal` / `max_age` | `service.py` | `PORT` (read-only) | Read-only service pattern and bounded max_age reused; BRAHMA exposes a `SnapshotSource` for feed readiness. BRAHMA does not modify the dashboard branch. |

### SHIVA (src/trishul/shiva/)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `Shiva` (offline-only, `SimulatedBroker`, Guardian-checked durable claims) | `execution.py` | `REFERENCE` (read-only) | Exec boundary inspected for market-data evidence requirements; BRAHMA does not integrate or modify SHIVA broker dispatch. |

### Account Management

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `allocate()`/`allocate_policy()`, `ReservationWriter`/`IntegratedWriter`, `SerializedWriter`/`BoundedPolicyWriter` | `account_management.py` | `PORT` (read-only) | Bounded writer patterns reused as reference for BRAHMA bounded queues; BRAHMA does not allocate or reserve. |

### A24 / existing Brahma prototype (reference only)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `Brahma` / `BarEvent` | `a24/brahma.py` | `REFERENCE` | Existing prototype: bounded completed-bar coordination with sequence/freshness checks, `max_scopes=128`, `max_age=2min`. Not a feed port; imported `Bar` from `research_factory`. BRAHMA redesign does not duplicate it; patterns (bounded scopes, sequence discontinuity blocking, freshness gating) are reused as design references. |

### MT5 adapter family (feature/mt5-adapter-family, read-only reference)

| Component | Path | Decision | Rationale |
|-----------|------|----------|-----------|
| `MT5Connector` / `SessionHandle` | `connector.py` | `REFERENCE` | Account-affine transport; not imported by BRAHMA (no direct MT5 dependency in offline qualification). |
| `MarketDataAdapter` (demo-only, tick_buffer_size=10_000, stale_seconds=60.0, bounded deque) | `market_data.py` | `REFERENCE` | Bounded tick buffer, staleness classification, `Quote`/`ClosedBar`/`MarketEvent` production are design references. Demo-only; BRAHMA must not import `MetaTrader5` or require a real terminal. |
| `CanonicalInstrumentMap` / `SymbolMapping` / `instrument_spec_from_mapping` | `mappings.py` | `REFERENCE` | Symbol-to-instrument mapping pattern reused conceptually; BRAHMA defines its own provider-independent mapping registry. |
| `MT5ErrorCode` / `vendor_error` | `errors.py` | `REFERENCE` | Error-code pattern referenced; BRAHMA defines its own feed errors without MT5 codes. |
| `MT5Request` / `RequestKind` / `ControlledTransport` | `transport.py` | `REFERENCE` | Request/response transport pattern referenced. |

### What BRAHMA must NOT reuse (restricted by assignment)

- No direct import of the `MetaTrader5` Python package or real terminal during offline qualification.
- No modification of `src/trishul/shiva/`, `risk_authority/`, `ruleswatcher/`, `data_factory/`, `dashboard/`, `notification_system/`, `account_management.py`, or frozen V11.
- No dependency additions or unapproved installations.
- No writes to the active historical archive (HistData NO-GO).
- No changes to the MT5 adapter branch, dashboard branch, notification-delivery branch, or system-launcher worktree.

## Reuse summary

| Category | PORT | REFACTOR | MERGE | REBUILD | NEW | BLOCKED | REFERENCE |
|----------|------|----------|-------|---------|-----|---------|-----------|
| Core contracts | 11 | 1 | 0 | 0 | 0 | 0 | 0 |
| Data Factory | 4 | 2 | 0 | 0 | 0 | 0 | 0 |
| RulesWatcher | 4 | 0 | 0 | 0 | 0 | 0 | 1 |
| Notification | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| Dashboard | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| SHIVA | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| Account Mgmt | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| A24 Brahma prototype | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| MT5 adapter branch | 0 | 0 | 0 | 0 | 0 | 0 | 5 |
| **Total** | **25** | **4** | **0** | **0** | **0** | **0** | **8** |

New BRAHMA-owned components (to be designed in Stage B0, implemented post-approval): ingestion port, feed identity/capability contract, tick/bar subscription lifecycle, reconnect epoch manager, bounded reconnect/backoff policy, slow-consumer isolation, feed health/readiness contract, synthetic test providers, disposable dataset harness, closure calendar, configuration interface.

Blocked: System Launcher integration interface (separate workstream `feature/system-launcher-readiness` at `07c330d`).