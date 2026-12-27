# BRAHMA Existing Capability Audit — Stage B0

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Python baseline:** CPython 3.14.11
**Status:** Source-grounded audit, no product code written

## Classification scale

| Class | Meaning |
|-------|---------|
| `implemented-reusable` | Already implemented at baseline and directly reusable by BRAHMA without modification |
| `existing-extension` | Exists at baseline but requires extension for BRAHMA's use |
| `genuinely-missing` | No component exists at baseline; new BRAHMA-owned implementation required |
| `independent` | BRAHMA can implement independently without touching another workstream |
| `blocked` | Dependent on another workstream's decision or interface |
| `deferred` | Out of Stage B0 scope; captured for later phases |

## Audit by capability

### B1 — Market-feed contracts and provider interfaces

| Capability | Classification | Evidence |
|------------|----------------|----------|
| Provider-independent ingestion port | `genuinely-missing` | No provider-independent ingestion port exists at baseline. `src/trishul/a24/brahma.py` defines a `Brahma` class and `BarEvent` but it is a bounded completed-bar coordination prototype that imports `Bar` from `research_factory`; it is not a feed port and is reference only. |
| Feed and instrument identities | `existing-extension` | `src/trishul/contracts/types.py` defines `Identifier` (bounded string pattern). `src/trishul/contracts/market.py` `InstrumentSpec` carries `instrument_id` and `canonical_symbol`. `src/trishul/data_factory/ticks.py` defines `Instrument` and `SymbolMapping` with `source`/`symbol`/`instrument`. No dedicated feed-identity contract exists. |
| Tick and bar subscriptions | `genuinely-missing` | No subscription model exists. `MarketDataAdapter.read_tick`/`read_bars` in the MT5 adapter branch are one-shot reads, not subscriptions. `a24/brahma.py` `ingest` pushes completed bars but has no subscribe/ack lifecycle. |
| Account/session binding | `existing-extension` | `src/trishul/contracts/identity.py` defines `AccountIdentity`, `SessionIdentity`, `StrategyIdentity`, `AccountSnapshot`. `MarketDataAdapter` binds to one `AccountIdentity` verified on every read. No feed-level session binding contract exists. |
| Source sequence and epoch evidence | `existing-extension` | `src/trishul/data_factory/ticks.py` `Tick` carries `sequence` (int, 0..2^63), `event_at`, `available_at`, `availability`. `store.py` `Manifest` carries `source_digests`. No explicit reconnect-epoch or sequence-gap contract exists. |
| Configured symbol mappings | `existing-extension` | `src/trishul/data_factory/ticks.py` `SymbolMapping` + `resolve_symbol`, `DUKASCOPY`/`GOLD`/`EURUSD`/`GBPUSD`/`USDJPY` fixtures. MT5 adapter branch `mappings.py` `CanonicalInstrumentMap`/`SymbolMapping`/`instrument_spec_from_mapping`. No BRAHMA-owned mapping registry exists. |
| Feed capabilities | `genuinely-missing` | No feed-capability advertisement contract exists. |
| Connection and ingestion status | `existing-extension` | `src/trishul/ruleswatcher/contracts/rule_evidence.py` `SourceHealth` (healthy/pending_review/stale/missing/blocked/unknown/budget_exhausted). `src/trishul/dashboard/models.py` `Health` enum. No feed-connection status contract exists. |
| Explicit missing/unavailable/unsupported states | `existing-extension` | `types.py` `Freshness = "fresh"\|"stale"\|"unknown"`; `rule_evidence.py` `Status` includes `"unknown"`/`"not_applicable"`/`"disabled"`. No BRAHMA feed-state contract combines these. |

### B2 — Ingestion, normalization and validation

| Capability | Classification | Evidence |
|------------|----------------|----------|
| Bid and ask validation | `existing-extension` | `src/trishul/data_factory/ticks.py` `Tick.__post_init__` rejects crossed quotes (`bid > ask`), non-finite prices, and enforces Parquet DECIMAL(38,18) range. `src/trishul/contracts/market.py` `Quote` validates `bid <= ask`. `MarketDataAdapter.TickObservation` spreads are recomputed from bid/ask. |
| Spread validation | `existing-extension` | `Tick.spread` property (`exact_difference(ask, bid)`); MT5 adapter recomputes spread. No instrument-spec-driven spread-limit validation exists. |
| Tick and bar normalization | `implemented-reusable` | `src/trishul/data_factory/ticks.py` `normalize_quotes` collapses exact-identity replays and sorts by `(event_at, sequence, tick_id)`. `calendar.py` `closed_bars` builds causal bid/ask bars from ticks within a session. |
| OHLC consistency | `existing-extension` | `ClosedBar.bounded_prices` validates `low <= min(open,close) <= max(open,close) <= high`. `closed_bars` computes OHLC from member ticks. No cross-feed bar consistency check exists. |
| Numeric precision and instrument specs | `existing-extension` | `types.py` `ExactDecimal`/`PositiveDecimal` with 128-char wire cap; `ticks.py` enforces exponent >= -18 and `adjusted() < 20`. `InstrumentSpec` carries `tick_size`, `point_size`, `display_pip`. No BRAHMA instrument-spec validation contract exists. |
| UTC timestamps | `existing-extension` | `types.py` `utc_datetime` requires aware UTC with <= microsecond precision; `UtcTime` annotated type serializes ISO-8601 Z. `calendar.py` `wall_utc`/`local_utc` resolve IANA wall time to UTC with fold handling. |
| Source timestamps vs local receipt timestamps | `existing-extension` | `Tick` carries both `event_at` and `available_at` with `availability` basis (`observed_receipt`/`event_time_proxy`). `MarketEvent` carries `event_at` and `received_at` with causal validation (`received_at >= event_at`). |
| Invalid/malformed/incomplete observations | `existing-extension` | `Tick.__post_init__` and `Contract` (`strict=True, frozen=True, extra="forbid"`) reject invalid input. `decode_contract`/`verified_contract` reject duplicate JSON members and nonfinite constants. No BRAHMA rejection telemetry contract exists. |
| Duplicate observations | `existing-extension` | `normalize_quotes` dedupes by `(source, instrument, source_symbol, tick_id)` and raises on conflicting identity. `DatasetStore` publishes immutable snapshots; identity replays collapse. No runtime duplicate-suppression counter or feed-level dedup window exists. |
| Out-of-order events | `existing-extension` | `normalize_quotes` sorts by `(event_at, sequence, tick_id)`. `a24/brahma.py` `ingest` raises on `event.sequence != previous.sequence + 1` or non-monotonic `event_at`/`available_at`, then blocks the scope. No bounded out-of-order buffer exists. |
| Source-specific symbol mappings | `existing-extension` | `SymbolMapping.source` scoped to `dukascopy`/`histdata`/`mt5`/`synthetic`; `resolve_symbol` requires exactly one mapping per (source, symbol). MT5 `CanonicalInstrumentMap.by_broker_symbol`. |
| Feed provenance | `existing-extension` | `Tick.source`, `MarketEvent.environment`, `Manifest.source_digests`, `rule_evidence.py` `Capture.source_digest`/`SourceRevision`. No BRAHMA feed-provenance envelope exists. |

### B3 — Freshness, sequencing and gap detection

| Capability | Classification | Evidence |
|------------|----------------|----------|
| Freshness tracking by provider and instrument | `existing-extension` | `types.py` `classify_window(observed_at, expires_at, at)` -> fresh/stale/unknown. `InstrumentSpec.freshness_at`. `MarketDataAdapter.snapshot_freshness`/`is_stale` with `stale_seconds`. `SourceHealth.fresh_until`/`checked_at`/`last_validated_at`. No BRAHMA per-provider/instrument freshness registry exists. |
| Configurable validated freshness thresholds | `existing-extension` | `MarketDataAdapter.stale_seconds` constructor param; `a24/brahma.py` `max_age` bounded to `(0, 1 hour]`. No validated freshness-threshold config contract exists. |
| Source sequence discontinuity detection | `existing-extension` | `Tick.sequence` int field; `a24/brahma.py` `ingest` detects `sequence != previous.sequence + 1` and blocks. No provider-agnostic sequence-gap contract or "unsupported sequencing" state exists. |
| Reconnect epoch boundaries | `genuinely-missing` | No reconnect-epoch concept exists anywhere at baseline. `a24/brahma.py` has no epoch; on reconnect it would re-ingest from sequence 1 via the `previous is None and event.sequence != 1` check. |
| Duplicate suppression | `existing-extension` | `normalize_quotes` identity dedup; `a24/brahma.py` `ingest` returns `False` for `event == previous`. No bounded duplicate-suppression window with TTL exists. |
| Clock anomalies and future timestamps | `existing-extension` | `Tick.__post_init__` requires `available_at >= event_at`; `MarketEvent.causal_timestamp` requires `received_at >= event_at`; `SourceHealth.evidence_window` rejects `last_validated_at > checked_at`. No future-timestamp (event_at > now) rejection contract exists. |
| Stale and unavailable evidence | `existing-extension` | `Freshness` includes `"stale"`/`"unknown"`; `SourceHealth.state` includes `"stale"`/`"missing"`/`"blocked"`/`"unknown"`/`"budget_exhausted"`; `DashboardSnapshot` Health includes `"stale"`/`"unavailable"`. |
| Expected market closures vs unexpected missing data | `existing-extension` | `calendar.py` `Session` start/end; `closed_bars` filters ticks to `[session.start, session.end)`; `store.py` `Manifest.empty_utc_hours` records hours with no ticks but docstring says "Null/empty hours never imply a market closure." No closure-calendar contract or expected-vs-unexpected distinction exists. |
| Explicit unknown calendar state | `genuinely-missing` | `Freshness` has `"unknown"` and `SourceHealth.state` has `"unknown"`, but no explicit unknown-calendar-state contract or API for "calendar state not yet known" exists. |

### B4 — Connection recovery and bounded processing

| Capability | Classification | Evidence |
|------------|----------------|----------|
| Explicit connection lifecycle | `existing-extension` | MT5 adapter `_ensure_session`/`SessionHandle.connected`; `ControlledTransport` (ruleswatcher/transport.py) connection handling; `NotificationManager.start`/`stop`. No BRAHMA connection-lifecycle state machine exists. |
| Bounded reconnect policy | `genuinely-missing` | No reconnect/backoff policy exists anywhere at baseline. `a24/brahma.py` has no retry/reconnect. |
| Backoff and retry limits | `genuinely-missing` | No backoff/retry implementation exists. `ruleswatcher/transport.py` is deny-by-default with TLS binding; no retry loop. |
| Subscription recovery | `genuinely-missing` | No subscription concept exists; nothing to recover. |
| New connection/session epochs | `genuinely-missing` | No epoch concept exists. |
| Safe handling of incomplete recovery | `genuinely-missing` | No recovery-safety contract exists. `DatasetStore.recover` repoints to a known-good manifest version (immutable records intact) — reusable pattern but not a feed-recovery contract. |
| Bounded event queues and buffers | `existing-extension` | MT5 adapter `tick_buffer_size` with `deque(maxlen=...)`. `ruleswatcher/store.py` `QUEUE_MAX=256`. `account_management.py` `SerializedWriter`/`BoundedPolicyWriter` bounded queues. `a24/brahma.py` `max_scopes` bounded to [1,1024]. No BRAHMA feed queue contract exists. |
| Backpressure and overflow policies | `existing-extension` | `deque(maxlen=...)` drops oldest on overflow (MT5 adapter). `WatchStore` leases/permits with queue bound. No explicit backpressure policy contract exists. |
| Memory and disk limits | `existing-extension` | `DatasetStore` immutable partitions with manifest checksums; `a24/brahma.py` bounded scopes. No explicit memory/disk budget contract exists. |
| Slow-consumer isolation | `genuinely-missing` | No slow-consumer isolation exists. |
| Clean startup and shutdown | `existing-extension` | `NotificationManager.start`/`stop`; `FixtureObserver.start`/`stop` (offline/observer.py); `OfflineRuntime.stop_intake`. No BRAHMA feed startup/shutdown contract exists. |
| Structured feed health and readiness evidence | `existing-extension` | `dashboard/models.py` `DashboardSnapshot`/`ModuleView` with `Health` and `Provenance`; `SourceHealth`. No BRAHMA feed-health contract exists. |

### B5 — Rules evidence and module integration interfaces

| Capability | Classification | Evidence |
|------------|----------------|----------|
| VISHNU strategy runtime | `existing-extension` | `a24/` modules (`registry.py` `StrategyRegistry`, `features.py` `FeatureCoordinator`, `runtime.py` `Emission`, `decision.py` `DecisionEngine`, `lifecycle.py` `Authorization`/`Receipt`, `offline/runtime.py` `OfflineRuntime`). No BRAHMA-facing VISHNU interface exists. |
| Data Factory | `implemented-reusable` | `src/trishul/data_factory/ticks.py`, `calendar.py`, `store.py` all directly reusable; MT5 adapter already imports `Tick`/`normalize_quotes` from `trishul.data_factory.ticks`. |
| SHIVA | `existing-extension` | `src/trishul/shiva/execution.py` `Shiva` (offline-only, `SimulatedBroker`, Guardian-checked durable claims). BRAHMA must not integrate SHIVA broker dispatch; read-only evidence boundary only. |
| Multi-Account Manager | `existing-extension` | `src/trishul/account_management.py` `allocate()`/`allocate_policy()`, `ReservationWriter`/`IntegratedWriter` protocols, bounded writers. No BRAHMA-facing MAM interface exists. |
| Risk Authority | `existing-extension` | `src/trishul/risk_authority/` — Guardian ledger, `PolicyAdmission`/`AdmissionProof` (`authorizes_dispatch=False`). BRAHMA must remain off the admission hot path. |
| Guardian | `existing-extension` | `GuardianLedger`, `guardian_state`, `balances` (offline/runtime.py observer usage). Read-only evidence only. |
| RulesWatcher | `existing-extension` | `src/trishul/ruleswatcher/` — `WatchStore` (store.py), `research_sources`/`LAUNCH_FIRMS` (registry.py), `SourceHealth`/`RuleDefinition` (rule_evidence.py), `OfflineWatcher` (worker.py, no background loop). BRAHMA consumes rule evidence; must not create a parallel rules engine. |
| Notification Manager | `existing-extension` | `src/trishul/notification_system/services/manager.py` `NotificationManager` (`notify`/`notify_batch`/category methods), `ports/intake.py` `NotificationIntakePort`, `ports/dispatch.py` `NotificationDispatchPort`. BRAHMA may emit notification-compatible events only. |
| Dashboard | `existing-extension` | `src/trishul/dashboard/models.py` `DashboardSnapshot` read-only, `service.py` `DashboardService` `SnapshotSource` protocol, bounded `max_age`. BRAHMA exposes compatible status/config; must not modify dashboard branch. |
| System Launcher | `blocked` | Draft PR #31 `feature/system-launcher-readiness` at `07c330d` is a separate workstream; BRAHMA integration interfaces to it are blocked until that workstream publishes a stable contract. |
| Healthy feed != trading authorization | `safety-invariant` | Design constraint, not a component. `AdmissionProof.authorizes_dispatch=False`; A10/A24 ADRs. BRAHMA emits readiness evidence only. |
| Unknown/stale vs valid evidence distinguishable | `existing-extension` | `Freshness` `"unknown"`/`"stale"`; `SourceHealth.state` `"unknown"`/`"missing"`/`"blocked"`. BRAHMA must preserve this distinction in its outputs. |

### B6 — Offline integrated qualification

| Capability | Classification | Evidence |
|------------|----------------|----------|
| Deterministic synthetic providers | `independent` | No synthetic provider exists at baseline; BRAHMA owns this. `tests/unit/test_data_factory.py` and `test_ruleswatcher.py` show existing synthetic-fixture test patterns (`provenance="synthetic_fixture"`). |
| Disposable datasets | `independent` | `DatasetStore` supports temp-root partitions; existing tests use synthetic fixtures. No dedicated disposable-dataset harness exists. |
| No real external connections | `safety-invariant` | `store.py` DuckDB `enable_external_access=false`; `transport.py` deny-by-default DNS public addresses only; A24 offline-by-default. |

## Genuinely missing components (BRAHMA-owned, Stage B0 design scope)

1. Provider-independent ingestion port (`FeedPort` / `FeedSubscription`) — no equivalent exists.
2. Feed identity and capability contract — `Identifier`/`InstrumentSpec` exist but no feed identity.
3. Tick/bar subscription lifecycle (subscribe/ack/unsubscribe/epoch) — one-shot reads only.
4. Reconnect epoch and bounded reconnect/backoff policy — none exists.
5. Slow-consumer isolation and backpressure overflow policy — bounded queues exist but no policy contract.
6. BRAHMA feed health/readiness contract — `SourceHealth`/`DashboardSnapshot` exist but are not feed-scoped.
7. Deterministic synthetic test providers and disposable dataset harness — none exists.
8. Expected-vs-unexpected market closure distinction — `empty_utc_hours` exists but no closure calendar.

## Components BRAHMA must NOT touch (restricted)

`src/trishul/shiva/`, `src/trishul/risk_authority/`, `src/trishul/ruleswatcher/`, `src/trishul/data_factory/`, `src/trishul/dashboard/`, `src/trishul/notification_system/`, `src/trishul/account_management.py`, frozen V11 (`src/night_backtester/engine/v11_adapter.py`), and the MT5 adapter branch `feature/mt5-adapter-family` (read-only reference only).

## Tests available at baseline (for reuse as patterns)

- `tests/unit/test_data_factory.py` — Tick/normalize_quotes/store behavior
- `tests/unit/test_ruleswatcher.py` — WatchStore/SourceHealth
- `tests/unit/test_dashboard.py` — DashboardSnapshot/Health
- `tests/unit/test_shiva.py` — Shiva offline execution
- `tests/unit/test_rule_evidence.py` — RuleDefinition/SourceHealth
- `tests/unit/test_policy_integration.py` — ExposureFeed/PolicyAdmission
- `tests/unit/test_a24_*.py` — A24 runtime/registry/features/lifecycle
- `tests/integration/test_p77_benchmark.py` — Phase 7.7 latency benchmark (do not run during controlled P7.7 qualification)

## Summary

- Reusable as-is: Data Factory tick/bar contracts, `MarketEvent`, `DatasetStore`, `Session`/`Bar`/`closed_bars`, `Contract`/`ExactDecimal`/`UtcTime`/`Freshness`/`classify_window`, `InstrumentSpec`/`Quote`/`ClosedBar`, `SourceHealth`/`RuleDefinition`, `NotificationIntakePort`/`NotificationDispatchPort`/`NotificationManager`, `DashboardSnapshot`/`DashboardService`, `Shiva` offline boundary, `AccountIdentity`/`SessionIdentity`, `ExposureFeed`/`PolicyAdmission`/`AdmissionProof`.
- Requires extension: freshness thresholds, symbol mappings, feed health, account/session binding, sequence/OHLC validation.
- Genuinely missing (BRAHMA-owned): ingestion port, feed identity, subscriptions, reconnect epochs, backoff/retry, slow-consumer isolation, feed readiness contract, synthetic providers, closure calendar.
- Blocked: System Launcher interface (separate workstream).
- No product code written; all implementation deferred to post-design-approval.