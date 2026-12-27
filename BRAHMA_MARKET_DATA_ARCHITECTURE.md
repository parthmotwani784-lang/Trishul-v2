# BRAHMA Market Data Architecture — Stage B0

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Python baseline:** CPython 3.14.11

## 1. Intent and why

BRAHMA is TRISHUL V2's provider-independent live market-data ingestion, feed integrity, freshness, market readiness, and applicable rules-evidence coordination component. It ingests ticks and bars from one or more market-data providers, validates and normalizes them, tracks freshness and sequence gaps, and publishes immutable, typed feed-health and readiness evidence to downstream consumers (VISHNU, Data Factory, SHIVA evidence boundary, Risk Authority, Guardian, RulesWatcher, Notification Manager, Dashboard, System Launcher).

BRAHMA is explicitly NOT a prediction engine, strategy engine, broker execution engine, trading authority, or replacement for Data Factory, SHIVA, RulesWatcher, Guardian, or Risk Authority. It emits readiness evidence only; a healthy feed is never authorization to trade.

## 2. Goals, non-goals, anti-goals

**Goals**
- Provider-independent ingestion port supporting tick and bar subscriptions.
- Validation and normalization of bid/ask, spread, OHLC, numeric precision, UTC timestamps, source vs receipt timestamps.
- Freshness tracking by provider/instrument with configurable, validated thresholds.
- Source sequence discontinuity detection where evidence exists; explicit unknown/unsupported sequencing.
- Bounded reconnect policy with backoff/retry limits, subscription recovery, new connection/session epochs.
- Bounded queues/buffers, backpressure/overflow, slow-consumer isolation, memory/disk limits.
- Clean startup/shutdown with no untracked provider workers after cancellation.
- Immutable, typed feed-health/readiness evidence published through existing contracts (Notification, Dashboard).
- Offline-only qualification with deterministic synthetic providers and disposable datasets.

**Non-goals (Stage B0)**
- No product implementation before owner design approval.
- No real market-data, MT5, broker, or live connections.
- No changes to frozen V11, SHIVA, Guardian, Risk Authority, MAM, RulesWatcher, Data Factory, Dashboard, Notifications, or System Launcher outside future integration gates.
- No dependency additions or unapproved installations.
- No performance benchmarks while Phase 7.7 qualification runs elsewhere.

**Anti-goals (failure = architectural violation)**
- Fabricating prices, volume, timestamps, or readiness.
- Interpreting a healthy feed as trading authorization.
- Treating every quiet period as data loss.
- Unbounded queues, retry loops, or background tasks that survive shutdown.
- A parallel rules engine or invented prop-firm restrictions.

## 3. Current architecture (baseline)

Baseline `eb60f493` has no BRAHMA feed component. Market data reaches the system through three existing, independent paths:

```
Current state at baseline eb60f493
----------------------------------

[MT5 terminal] --(account-affine)--> [MT5Connector] --(MT5Request)--> [Transport]
                                                      |
                                              [MarketDataAdapter] (demo-only)
                                                      |
                                              [TickObservation] / [ClosedBar] / [MarketEvent]
                                                      |
                                              (one-shot reads; bounded deque per symbol)

[Data Factory]  ticks.py: Tick + normalize_quotes + SymbolMapping
                calendar.py: Session + Bar + closed_bars
                store.py:  DatasetStore (Parquet/Zstd, DuckDB read-only)
                                                      |
                                              Immutable historical partitions;
                                              NOT a live feed; not subscribable

[A24 prototype] a24/brahma.py: Brahma (BarEvent ingest, bounded max_scopes=128,
                max_age=2min, sequence/freshness checks, scope blocking)
                                                      |
                                              Reference only; imports Bar from
                                              research_factory; not a feed port

[Contracts]     market.py: InstrumentSpec/Quote/MarketTrade/ClosedBar/MarketEvent
                types.py:  Contract/ExactDecimal/UtcTime/Freshness/classify_window
                rule_evidence.py: SourceHealth/RuleDefinition
                identity.py:  AccountIdentity/SessionIdentity
                policy_integration.py: ExposureFeed/PolicyAdmission/AdmissionProof

Existing contracts are sound and reusable; there is no ingestion port, no
subscription lifecycle, no reconnect epoch, no feed-health contract, and no
synthetic test provider at baseline.
```

## 4. Proposed architecture (BRAHMA)

```
Proposed BRAHMA architecture
----------------------------

Providers                         BRAHMA (new package: src/trishul/brahma/)
----------                        ------------------------------------------
[Synthetic provider]              +------------------------------------+
[Provider A (adapter)]            |  brahma/ports.py                   |
[Provider B (adapter)]            |    FeedPort            <port>      |
                                  |    FeedSubscription      <port>    |
                                  +------------------------------------+
                                              |
                                  +------------------------------------+
                                  |  brahma/feed.py                    |
                                  |    FeedManager                     |-- owns provider workers
                                  |    FeedWorker (bounded, per feed)  |-- reconnect + backoff
                                  |    EpochManager                    |-- connection/session epochs
                                  +------------------------------------+
                                              |
                                  +------------------------------------+
                                  |  brahma/ingest.py                  |
                                  |    TickValidator                   |-- bid/ask/spread/crossed
                                  |    BarValidator                    |-- OHLC consistency
                                  |    Normalizer                      |-- normalize_quotes reuse
                                  |    SymbolResolver                  |-- SymbolMapping reuse
                                  +------------------------------------+
                                              |
                                  +------------------------------------+
                                  |  brahma/freshness.py               |
                                  |    FreshnessTracker                |-- per provider/instrument
                                  |    SequenceGapDetector             |-- discontinuity where seq exists
                                  |    ClockIntegrity                  |-- future timestamps, receipt>=event
                                  +------------------------------------+
                                              |
                                  +------------------------------------+
                                  |  brahma/state.py                   |
                                  |    FeedStateMachine                |-- DISCONNECTED..HEALTHY
                                  |    ConnectionStateMachine          |-- IDLE..BACKOFF..RECOVERY
                                  +------------------------------------+
                                              |
                                  +------------------------------------+
                                  |  brahma/evidence.py                |
                                  |    FeedHealth                      |-- immutable readiness record
                                  |    ReadinessPublisher              |-- Notification + Dashboard ports
                                  +------------------------------------+
                                              |
                                  +------------------------------------+
                                  |  brahma/config.py                  |-- Config (editable) vs
                                  |    RuntimeState                    |-- RuntimeState (observed)
                                  +------------------------------------+
                                              |
                                  +------------------------------------+
                                  |  brahma/queue.py                   |-- bounded queues,
                                  |    OverflowPolicy                  |-- backpressure, slow-consumer
                                  +------------------------------------+

Consumers (read-only evidence, no write access from BRAHMA):
-----------------------------------------------------------
[VISHNU strategy runtime]    <--- feed readiness evidence (typed, immutable)
[Data Factory]               <--- normalized ticks/bars (historical snapshot path only)
[SHIVA evidence boundary]    <--- feed health (read-only; no broker dispatch)
[Risk Authority / Guardian]  <--- readiness evidence off admission hot path
[RulesWatcher]               <--- source health coordination (consume RuleDefinition/SourceHealth)
[Notification Manager]       <--- NotificationIntakePort events
[Dashboard]                  <--- DashboardSnapshot-compatible module view
[System Launcher]            <--- BLOCKED until launcher contract published (07c330d)
```

## 5. Dependency graph (actual, at baseline)

```
Dependents (left) -> dependencies (right). Arrows = "imports / relies on".

BRAHMA (new)
  -> src/trishul/contracts/types.py          Contract, ExactDecimal, PositiveDecimal, UtcTime,
                                               Freshness, classify_window, utc_datetime,
                                               decode_contract, verified_contract, canonical_bytes
  -> src/trishul/contracts/market.py         InstrumentSpec, Quote, MarketTrade, ClosedBar,
                                               MarketEvent, MarketData
  -> src/trishul/contracts/rule_evidence.py  SourceHealth, RuleDefinition, blocks_new_risk
  -> src/trishul/contracts/identity.py       AccountIdentity, SessionIdentity
  -> src/trishul/contracts/policy_integration.py ExposureFeed, PolicyAdmission, AdmissionProof
  -> src/trishul/contracts/decision.py       TradeSignal, RiskDecision, GuardianState (read-only)
  -> src/trishul/data_factory/ticks.py       Tick, SymbolMapping, Instrument, normalize_quotes,
                                               price_increment, exact_difference, Source
  -> src/trishul/data_factory/calendar.py    Session, Bar, closed_bars, PERIOD_MINUTES,
                                               wall_utc, local_utc, pinned_zone
  -> src/trishul/data_factory/store.py       DatasetStore, Partition, Manifest (read path as_of;
                                              no writes to active archive)
  -> src/trishul/ruleswatcher/store.py       WatchStore (read-only rule evidence)
  -> src/trishul/ruleswatcher/registry.py    research_sources, LAUNCH_FIRMS (read-only)
  -> src/trishul/notification_system/ports/intake.py   NotificationIntakePort
  -> src/trishul/notification_system/ports/dispatch.py NotificationDispatchPort
  -> src/trishul/notification_system/services/manager.py NotificationManager (read-only)
  -> src/trishul/dashboard/models.py         DashboardSnapshot, ModuleView, Health, Provenance
  -> src/trishul/dashboard/service.py        DashboardService, SnapshotSource (read-only)
  -> src/trishul/account_management.py       SerializedWriter/BoundedPolicyWriter (pattern only)
  -> src/trishul/shiva/execution.py          Shiva (REFERENCE read-only; no integration)

External (restricted — no direct import in offline qualification):
  MetaTrader5 Python package            FORBIDDEN in BRAHMA offline qualification
  trishul.adapters.mt5.*                REFERENCE only (feature/mt5-adapter-family branch)

No cycles introduced: BRAHMA depends only on existing contracts and Data Factory;
all consumers depend on BRAHMA's evidence outputs, never the reverse.
```

## 6. Proposed package layout (all new, under `src/trishul/brahma/`)

```
src/trishul/brahma/
  __init__.py                  package exports (public API surface only)
  ports.py                     FeedPort, FeedSubscription, HealthPublisher ports
  config.py                    BRAHMACfg (editable config), RuntimeState (observed state)
  feed.py                      FeedManager, FeedWorker, EpochManager
  ingest.py                    TickValidator, BarValidator, Normalizer, SymbolResolver
  freshness.py                 FreshnessTracker, SequenceGapDetector, ClockIntegrity
  state.py                     FeedStateMachine, ConnectionStateMachine
  evidence.py                  FeedHealth, ReadinessPublisher
  queue.py                     BoundedFeedQueue, OverflowPolicy, SlowConsumerIsolator
  errors.py                    FeedError, FeedUnsupported, FeedSequenceGap, FeedStale
  synthetic.py                 SyntheticFeedProvider (offline test only, behind feature flag)
  tests/                       (offline qualification tests, synthetic datasets only)
    test_ingest_validation.py
    test_freshness_gap.py
    test_recovery.py
    test_synthetic_provider.py
    test_config.py
  fixtures/                    disposable synthetic datasets (gitignored, not committed)
```

No new package outside `src/trishul/brahma/`. No modification to any existing package.

## 7. Existing vs proposed contracts

| Concern | Existing contract (baseline) | Proposed BRAHMA contract |
|---------|------------------------------|--------------------------|
| Observation envelope | `Quote`, `MarketTrade`, `ClosedBar`, `MarketEvent` (market.py) | Reused unchanged |
| Instrument spec | `InstrumentSpec` (market.py) | Reused unchanged; produced by BRAHMA SymbolResolver |
| Feed identity | `Identifier` (types.py) | New `FeedIdentity` (provider + feed_id + instrument) |
| Tick | `Tick` (data_factory/ticks.py) | Reused unchanged |
| Normalization | `normalize_quotes` (ticks.py) | Reused unchanged |
| Freshness | `Freshness` (types.py), `classify_window` | Reused; new `FreshnessTracker` per provider/instrument |
| Source health | `SourceHealth` (rule_evidence.py) | Reused read-only; BRAHMA publishes `FeedHealth` |
| Sequence | `Tick.sequence` | New `SequenceGapDetector`, explicit `unsupported` state |
| Reconnect epoch | none | New `EpochManager`, `connection_epoch` on FeedHealth |
| Connection status | none | New `ConnectionStateMachine` states |
| Readiness publication | `DashboardSnapshot`, `NotificationIntakePort` | New `ReadinessPublisher` (ports only, no new delivery) |
| Config | none | New `BRAHMACfg` / `RuntimeState` |

## 8. Readiness state machine (FeedStateMachine)

```
                    start
                      |
                      v
              +-------------+
              | DISCONNECTED|<--------------------+
              +-------------+                     |
                      |                           |
              connect() |                           |
                      v                           |
              +-------------+      subscribed     |
              |  CONNECTING |---------------------+  (all feeds up + fresh)
              +-------------+                     |
                      |                           |
          feed healthy |                           |
                      v                           |
              +-------------+                     |
              |    HEALTHY  |---------------------+
              +-------------+
                      |  stale / seq gap / clock anomaly
                      v
              +-------------+
              |  DEGRADED   |<-------------------+
              +-------------+                     |
                      |  recoverable              |
                      |  (backoff within limits)  |
                      v                           |
              +-------------+      reconnect      |
              | RECONNECTING|---------------------+
              +-------------+
                      |  backoff exhausted        |
                      |  or unrecoverable error   |
                      v
              +-------------+
              |   FAILED    |-------------------+  terminal until manual reset
              +-------------+                   |
                      |  reset (operator)       |
                      +-------------------------+

Transitions:
- DISCONNECTED -> CONNECTING : connect() invoked, epoch incremented
- CONNECTING -> HEALTHY      : first valid observation received within freshness threshold
- CONNECTING -> FAILED       : connection error exceeds backoff/retry limits
- HEALTHY -> DEGRADED        : freshness breach, sequence gap, or clock anomaly detected
- DEGRADED -> HEALTHY        : valid observation restores freshness; gap resolved
- DEGRADED -> RECONNECTING   : reconnect attempted within bounded policy
- RECONNECTING -> HEALTHY    : subscription recovered on new epoch
- RECONNECTING -> FAILED     : backoff exhausted or unrecoverable
- Any -> DISCONNECTED        : shutdown() / cancellation
- FAILED -> DISCONNECTED     : explicit reset only (never automatic)
```

Feed health is reported as `FeedHealth` with state in {healthy, degraded, failed, unknown, unsupported} plus `connection_epoch`, `last_valid_at`, `fresh_until`, `sequence_gap`, `clock_anomaly`.

## 9. Connection state machine (per provider worker)

```
+-----------+     open()     +-----------+     connected   +-------------+
|   IDLE    |--------------->| CONNECTING|--------------->|  CONNECTED  |
+-----------+                +-----------+                +-------------+
      ^                              |  connection error   |  read loop  |
      |  shutdown()                  |  (within backoff)   |             |
      |                              v                     |  error      |
      +--------------------------- +-----------+           v             |
                             +-----------+           +-------------+     |
                             |  BACKOFF  |<----------|  RECONNECT  |     |
                             +-----------+  timer    +-------------+     |
                                   |  expired                |  max retries
                                   v                         |  exceeded
                             +-----------+                   v           |
                             | CONNECTING|---------------->|   FAILED  |<-- terminal
                             +-----------+   retry         +-------------+
                                                                |
                                                               shutdown()
                                                               v
                                                             +-----------+
                                                             |   IDLE    |
                                                             +-----------+

Bounded: retry count <= max_retries; backoff <= max_backoff; queue <= max_size.
On FAILED: no automatic restart; operator reset required.
```

## 10. Failure and recovery handling

| Failure | Detection | Recovery | Bound |
|---------|-----------|----------|-------|
| Crossed/invalid quote | `TickValidator` (bid > ask, non-finite) | Reject truthfully; emit rejection evidence; never fabricate | Per-observation, synchronous |
| Stale feed | `FreshnessTracker` (now > fresh_until) | DEGRADED; reconnect within backoff limits | Bounded by max_retries/max_backoff |
| Sequence gap | `SequenceGapDetector` (sequence != prev+1 where seq exists) | DEGRADED; new epoch on reconnect; `unsupported` if provider has no sequences | Bounded |
| Future timestamp | `ClockIntegrity` (event_at > now + tolerance) | Reject; clock anomaly evidence | Per-observation |
| Receipt before event | `MarketEvent.causal_timestamp` (received_at < event_at) | Reject | Per-observation |
| Slow consumer | `BoundedFeedQueue` overflow | OverflowPolicy (drop oldest / backpressure); isolate slow consumer | Queue max_size bound |
| Reconnect failure | `ConnectionStateMachine` retries exhausted | FAILED (terminal until manual reset) | max_retries bound |
| Cancellation/shutdown | `shutdown()` / cancellation token | Stop all workers; drain bounded queues; no untracked workers | Synchronous shutdown |
| Incomplete recovery | Epoch mismatch after reconnect | Reject stale subscription; require re-subscribe on new epoch | Per-epoch |

## 11. Safety invariants

1. **No fabricated data:** BRAHMA never synthesizes prices, volume, or timestamps for live feeds. `SyntheticFeedProvider` exists only behind an offline test flag and never connects to a real provider.
2. **No trading authority:** BRAHMA never produces `TradeSignal`, `RiskDecision`, or `AdmissionProof` with `authorizes_dispatch=True`. `AdmissionProof.authorizes_dispatch=False` is preserved.
3. **Off admission hot path:** BRAHMA publishes readiness evidence; it performs no blocking provider calls, heavy DB reads, or external requests in the risk admission path.
4. **Feed health != trade authorization:** A `healthy` FeedHealth is readiness evidence only, not authorization to trade.
5. **Bounded resources:** All queues, buffers, retry counts, and scopes have explicit upper bounds (`max_scopes` [1,1024] pattern from `a24/brahma.py`, `QUEUE_MAX=256` from `ruleswatcher/store.py`, `tick_buffer_size=10_000` from MT5 adapter).
6. **Clean shutdown:** Cancellation stops all provider workers; no untracked workers remain after `shutdown()`.
7. **Unknown distinguishable from valid:** `"unknown"` and `"stale"` Freshness/`SourceHealth` states are distinct from `"fresh"`/`"healthy"` in all BRAHMA outputs.
8. **No MT5 dependency:** BRAHMA imports no `MetaTrader5` package and requires no real terminal during offline qualification.
9. **Immutable evidence:** All BRAHMA evidence records are frozen/strict contracts (`Contract` base, `schema_version=1`, `extra="forbid"`).
10. **No archive writes:** BRAHMA never writes to the active historical archive (DatasetStore read path only; HistData NO-GO).

## 12. Architectural decisions requiring owner approval

1. **New package `src/trishul/brahma/`** — no BRAHMA package exists at baseline; creating it is a structural change.
2. **Feed state/reconnection semantics** — specific `max_retries`, `max_backoff`, `max_queue_size`, `stale_seconds` defaults are proposals requiring approval (no universal thresholds per assignment).
3. **`unsupported` sequence state** — for providers that do not expose sequence numbers; distinct from gap detection.
4. **Synthetic provider behind feature flag** — `SyntheticFeedProvider` is offline-test-only; approval needed to include it in the package (gated, not imported by product code paths).
5. **ReadinessPublisher via Notification/Dashboard ports only** — no new delivery mechanism; confirmation that existing ports are the correct integration surface.

## 13. Open design decisions (captured, not resolved)

- Default freshness thresholds per provider/instrument (assignment forbids inventing universal thresholds).
- OverflowPolicy choice (drop oldest vs backpressure vs block) per queue.
- Whether `FeedHealth` includes per-instrument breakdown or aggregate-only.
- Exact `RuntimeState` fields exposed to Dashboard vs editable `BRAHMACfg`.

## 14. Integration gates

- Gate G1 (this document set): owner design approval — no implementation before.
- Gate G2: implementation of `src/trishul/brahma/` package + offline synthetic tests.
- Gate G3: integration review with Dashboard, Notification, RulesWatcher workstreams (read-only contracts only).
- Gate G4: System Launcher interface — BLOCKED until `feature/system-launcher-readiness` (07c330d) publishes a stable contract.
- No gate permits real market-data, MT5, broker, or live connections.

## 15. Independent vs blocked work

**Independent (BRAHMA-owned, can proceed post-design-approval):**
- `src/trishul/brahma/` package: ports, config, feed manager, ingest, freshness, state, evidence, queue, errors.
- Offline synthetic provider + disposable fixture tests.
- Configuration interface document and schema.

**Blocked (external dependency):**
- System Launcher readiness/startup/shutdown integration — blocked on `feature/system-launcher-readiness` at `07c330d` publishing a stable contract.
- Any change to frozen V11, SHIVA broker dispatch, Guardian, Risk Authority, MAM, RulesWatcher, Data Factory write path, Dashboard, or Notifications — outside BRAHMA scope; requires separate approval.

## 16. File inventory (all new, under worktree)

| File | Status |
|------|--------|
| BRAHMA_EXISTING_CAPABILITY_AUDIT.md | new (this stage) |
| BRAHMA_REUSE_MATRIX.md | new (this stage) |
| BRAHMA_MARKET_DATA_ARCHITECTURE.md | new (this stage) |
| BRAHMA_INGESTION_AND_VALIDATION_DESIGN.md | new (this stage) |
| BRAHMA_FRESHNESS_GAP_AND_RECOVERY_DESIGN.md | new (this stage) |
| BRAHMA_CONFIGURATION_INTERFACE.md | new (this stage) |
| BRAHMA_MODULE_INTEGRATION_PLAN.md | new (this stage) |
| BRAHMA_IMPLEMENTATION_AND_QUALIFICATION_PLAN.md | new (this stage) |
| TRISHUL_V2_BRAHMA_Design_Review.zip | new (packaged deliverable) |
| src/trishul/brahma/ | not created (design only; implementation post-approval) |

No existing files modified.