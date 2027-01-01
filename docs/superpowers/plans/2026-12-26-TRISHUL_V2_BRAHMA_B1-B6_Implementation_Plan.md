# TRISHUL V2 BRAHMA B1-B6 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement BRAHMA (provider-independent live market-data ingestion, freshness, gap detection, connection recovery, readiness evidence) as an offline synthetic-only package under `src/trishul/brahma/`, satisfying design corrections B-D01 through B-D12, with local checkpoint commits B1 through B6, then stop at the independent BRAHMA offline implementation review gate.

**Architecture:** New `trishul.brahma` package as an upstream ingestion/readiness service. It reuses existing `trishul.contracts` (market, types, identity, rule_evidence, policy_integration) and `trishul.data_factory` (ticks, calendar, store read path) without modifying them. A typed immutable `Observation` envelope wraps provider-independent market observations; conversion to Data Factory `Tick` happens only when all required historical fields genuinely exist. `FeedManager` owns explicitly cancellable synthetic provider workers with bounded queues, reconnect/backoff, epoch/scope fencing, and confirmed shutdown. Immutable `FeedHealth` is published per scope; aggregate health derives from per-scope health and cannot hide unhealthy scopes. Existing `src/trishul/a24/brahma.py` is preserved untouched and referenced only as a downstream bridge target (documented, not implemented).

**Tech Stack:** CPython 3.14.11 (`.python-version` declares 3.14.11; available interpreter is 3.14.10 — must verify provenance before coding), pydantic v2 strict/frozen contracts, pytest 9.2.0, ruff 0.17.7, mypy 2.4.1 strict, stdlib only (asyncio, dataclasses, enum, threading, decimal, datetime, pathlib, hashlib, json, typing). No new dependencies. No `MetaTrader5` import.

**Spec:** Owner B1–B6 authorization with corrections B-D01–B-D12 (user message); Stage B0 design documents (`BRAHMA_*.md`) remain authoritative and preserved.

## Global Constraints

- Worktree: `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
- Branch: `feature/brahma-market-data-readiness`
- Baseline HEAD: `eb60f493d304a03419e8dfd3364adc8162a50f59` (verify before coding)
- Interpreter: CPython 3.14.11 required; `.python-version` declares 3.14.11 (available interpreter shows 3.14.10 — must resolve provenance per spec section 2)
- No new dependencies; do not alter `.python-version`, `pyproject.toml`, or `uv.lock`
- No real provider connectivity; no MT5 terminal access; no demo/live orders; no real credentials
- No modifications to frozen V11 or existing A24 (`src/trishul/a24/brahma.py` preserved untouched)
- No modifications to SHIVA, MAM, Risk Authority, Guardian, RulesWatcher, Data Factory, Dashboard, Notifications, System Launcher source
- No cross-worktree changes; no push, merge, force-push, branch reset
- No weakening tests or fabricated measurements
- Synthetic provider is offline-only; reject configurations that attempt real connectivity (including demo/live)
- No `provider_options` unrestricted dict; typed, validated, bounded configuration contracts only
- Preserve all eight B0 design documents and original review ZIP; update design docs to incorporate corrections without destroying earlier review evidence
- Deterministic fixture clocks and explicit synchronization barriers — no fragile sleep-based tests
- Strict mypy and Ruff required
- Stop at independent BRAHMA offline implementation review gate (after B6 commit)

## Review Focus

These are input classes/failure modes the spec implies that must be pinned by tests:

1. First provider sequence other than 1 must be accepted as a baseline, not rejected as a gap (owned by B3 SequenceGapDetector).
2. Feed-wide vs instrument-specific sequencing must be tracked independently; a gap in one instrument must not mark another unhealthy (owned by B3 scope fencing).
3. Provider without source sequence must report `unsupported`, never fabricate continuity (owned by B2 capabilities + B3 SequenceGapDetector).
4. Local ingestion ordering must never be mistaken for provider continuity (owned by B2 observation envelope + B3 sequence analysis).
5. Duplicate and conflicting identities: exact duplicates collapse; conflicting identity (same ID, different values) rejects (owned by B2 duplicate handling).
6. Out-of-order observations before normalization must preserve arrival-order evidence, not be sorted away pre-validation (owned by B2 ingest).
7. Gap persistence across reconnect: unresolved gap evidence must survive reconnect until verified recovery (owned by B4/B5 recovery evidence).
8. Late callback from a retired epoch must be rejected (owned by B4 worker lifecycle + epoch fencing).
9. Runtime restart must reject old subscriptions/workers even if a numeric epoch is reused (owned by B4 epoch fencing).
10. Fresh quote becoming stale while provider remains silent: read-time + scheduled expiry must re-evaluate (owned by B3 FreshnessTracker).
11. Heartbeat must not refresh price evidence (owned by B3 ClockIntegrity/freshness separation).
12. Clock rollback must not revive expired evidence; backward clock changes detected (owned by B3 ClockIntegrity).
13. Future and malformed timestamps rejected (owned by B2 timestamp validation).
14. No fabricated receipt time or source sequence (owned by B2 provenance validation).
15. Unknown calendar state not treated as verified market closure (owned by B3/B10 calendar unknown).
16. Invalid/incomplete OHLC rejected (owned by B2 OHLC validation).
17. Account-affine InstrumentSpec valuation evidence mismatch must not invent tick value/valuation-account (owned by B-D04).
18. Deduplication and queue saturation must be visible and affect scope readiness (owned by B4/B6).
19. Observable loss/overflow must not silently appear as complete input (owned by B-D08 truthful overflow).
20. Bounded aggregate memory/work capacity enforced (owned by B-D06 hard resource limits).
21. Slow consumer isolation: one slow subscriber must not block unrelated feeds or admission path (owned by B4 slow-consumer isolation).
22. Cancellation during connect/receive/reconnect must terminate with acknowledged quiescence (owned by B4 worker lifecycle).
23. Worker termination acknowledgement required; failed termination leaves ownership blocked (owned by B4 shutdown).
24. No active untracked workers after successful shutdown (owned by B4 shutdown).
25. Notification/dashboard consumer failure must not block feed processing (owned by B5 isolation).
26. No unauthorized trade, reservation, or financial authority (owned by B-D12 authority separation).
27. No external connection from synthetic provider (owned by B-D09).
28. Existing A24 and Data Factory regressions preserved (owned by B6 regression preservation).

## File Structure

New files under `src/trishul/brahma/`:

- `__init__.py` — public API surface exports only
- `ports.py` — `FeedPort` protocol (subscribe/unsubscribe/capabilities/status)
- `observation.py` — `Observation` (immutable provider-independent envelope), `ObservationKind` (tick/bar), `ObservationIdentity`
- `capabilities.py` — `FeedCapabilities` (sequence availability/scope/ordering/continuity semantics)
- `config.py` — `BRAHMACfg` (typed, validated, bounded config), `ResourceLimits`, `FreshnessPolicy`, `SymbolMapping` config
- `errors.py` — `FeedError`, `FeedUnsupported`, `FeedSequenceGap`, `FeedStale`, `FeedClockAnomaly`, `FeedRejected`
- `ingest.py` — `ObservationValidator` (bid/ask/spread/OHLC/numeric/timestamp/provenance), `SymbolResolver`, `DataFactoryConverter` (Tick conversion only when valid)
- `freshness.py` — `FreshnessTracker` (per feed/instrument), `SequenceGapDetector` (unsupported/unknown/continuous/gap), `ClockIntegrity` (future/backward/malformed timestamps)
- `feed.py` — `FeedManager`, `FeedWorker` (synthetic, cancellable), `EpochManager`, `ConnectionStateMachine`
- `queue.py` — `BoundedFeedQueue`, `OverflowPolicy`, `SlowConsumerIsolator`, `ResourceTracker`
- `dedup.py` — `BoundedDedupTable` (TTL + hard entry cap)
- `state.py` — `FeedHealth` (immutable per-scope), `AggregateHealth` (derived, cannot hide unhealthy), `ScopeKey` (provider/feed/account/session/epoch/instrument/type/timeframe/basis/config-version)
- `evidence.py` — `ReadinessPublisher` (Notification intake port + Dashboard projection, bounded/deduplicated/isolated)
- `synthetic.py` — `SyntheticFeedProvider` (offline-only, explicitly injected, no external connections)
- `tests/` — `test_ports.py`, `test_observation.py`, `test_ingest.py`, `test_freshness.py`, `test_sequence.py`, `test_clock.py`, `test_feed_manager.py`, `test_worker_lifecycle.py`, `test_queue.py`, `test_dedup.py`, `test_health.py`, `test_synthetic.py`, `test_config.py`, `test_integration.py`
- `fixtures/` — deterministic synthetic datasets (gitignored, not committed)

Updated/modified files (design docs only; no existing source modified):
- `BRAHMA_EXISTING_CAPABILITY_AUDIT.md` — append B1-B6 implementation notes
- `BRAHMA_REUSE_MATRIX.md` — add new component rows
- `BRAHMA_MARKET_DATA_ARCHITECTURE.md` — add A24 bridge documentation (B-D01)
- `BRAHMA_INGESTION_AND_VALIDATION_DESIGN.md` — incorporate B-D02/B-D03/B-D04
- `BRAHMA_FRESHNESS_GAP_AND_RECOVERY_DESIGN.md` — incorporate B-D03/B-D04/B-D05/B-D10
- `BRAHMA_CONFIGURATION_INTERFACE.md` — incorporate B-D09 typed config
- `BRAHMA_MODULE_INTEGRATION_PLAN.md` — incorporate B-D12 authority separation
- `BRAHMA_IMPLEMENTATION_AND_QUALIFICATION_PLAN.md` — update to reflect actual implementation

New report documents:
- `BRAHMA_DESIGN_CORRECTIONS_BD01_BD12.md`
- `BRAHMA_OFFLINE_IMPLEMENTATION_REPORT.md`
- `BRAHMA_SAFETY_AND_RECOVERY_QUALIFICATION.md`
- `BRAHMA_CONFIGURATION_FIELD_INVENTORY.md`
- `BRAHMA_INTEGRATION_READINESS_MATRIX.md`
- `BRAHMA_FINAL_ACCEPTANCE_MATRIX.md`

Updated:
- `HANDOFF.md` — append BRAHMA B1-B6 status
- `docs/PROJECT_STATUS.md` — append entry preserving existing content and encoding

## Task List

### Task B1: Contracts, configuration, and ports

**Files:**
- Create: `src/trishul/brahma/__init__.py`
- Create: `src/trishul/brahma/ports.py`
- Create: `src/trishul/brahma/observation.py`
- Create: `src/trishul/brahma/capabilities.py`
- Create: `src/trishul/brahma/config.py`
- Create: `src/trishul/brahma/errors.py`
- Create: `src/trishul/brahma/state.py`
- Create: `tests/unit/brahma/test_ports.py`
- Create: `tests/unit/brahma/test_observation.py`
- Create: `tests/unit/brahma/test_config.py`

**Interfaces:**
- Consumes: existing `trishul.contracts.types` (Identifier, UtcTime, Freshness, ExactDecimal, Contract), `trishul.contracts.market` (InstrumentSpec, Quote, ClosedBar, MarketEvent), `trishul.contracts.identity` (AccountIdentity, SessionIdentity)
- Produces: `FeedPort` protocol, `ScopeKey`, `Observation`, `ObservationIdentity`, `ObservationKind`, `FeedCapabilities`, `BRAHMACfg`, `ResourceLimits`, `FreshnessPolicy`, `FeedHealth`, `AggregateHealth`, `FeedError`

- [ ] **Step 1: Write failing tests** — strict config validation, malformed inputs, conflicting configuration, prohibited real connectivity, scope isolation, Observation immutability, FeedCapabilities sequence semantics (unsupported/unknown/continuous/gap), FeedHealth immutability.

- [ ] **Step 2: Run tests to verify failure** — `pytest tests/unit/brahma/ -v` Expected: import/definition errors.

- [ ] **Step 3: Implement ports.py, observation.py, capabilities.py, config.py, errors.py, state.py, __init__.py** — typed contracts, pydantic strict/frozen, no `provider_options` dict, bounded config, `ScopeKey` binds provider/feed/account/session/epoch/instrument/type/timeframe/basis/config-version.

- [ ] **Step 4: Run tests** — `pytest tests/unit/brahma/test_ports.py test_observation.py test_config.py -v` Expected: PASS.

- [ ] **Step 5: Static analysis** — `python -m mypy src/trishul/brahma/ --strict` and `python -m ruff check src/trishul/brahma/ tests/unit/brahma/`. Expected: no issues.

- [ ] **Step 6: Commit** — `git add src/trishul/brahma/ tests/unit/brahma/ docs/... ; git commit -m "feat(brahma): B1 contracts, configuration, and ports"`.

### Task B2: Ingestion, normalization, and validation

**Files:**
- Create: `src/trishul/brahma/ingest.py`
- Create: `src/trishul/brahma/dedup.py`
- Create: `tests/unit/brahma/test_ingest.py`
- Create: `tests/unit/brahma/test_dedup.py`

**Interfaces:**
- Consumes: `Observation`/`ObservationIdentity` from B1; `InstrumentSpec`, `SymbolMapping` from existing `trishul.data_factory.ticks`; `normalize_quotes` from existing `trishul.data_factory.ticks`
- Produces: `ObservationValidator`, `SymbolResolver`, `DataFactoryConverter`, `BoundedDedupTable`, `validated_observation() -> Observation`, `convert_to_tick(observation) -> Tick | None` (None when conversion invalid)

- [ ] **Step 1: Write failing tests** — valid/invalid observations, bid/ask/spread validation, OHLC validation, exact numeric handling, timestamp/provenance validation, duplicate/conflicting identity, missing sequence, nonfinite values, unsupported conversions, causal availability, cross-feed isolation, first sequence != 1 accepted.

- [ ] **Step 2: Run tests to verify failure** — `pytest tests/unit/brahma/test_ingest.py test_dedup.py -v` Expected: definition errors.

- [ ] **Step 3: Implement ingest.py, dedup.py** — validator rejects crossed quotes/nonfinite/future timestamps; `SymbolResolver` wraps existing `resolve_symbol` (exactly one mapping per source/symbol); `DataFactoryConverter` returns None when required historical fields missing; `BoundedDedupTable` TTL + hard entry cap; arrival-order preserved pre-validation.

- [ ] **Step 4: Run tests** — `pytest tests/unit/brahma/test_ingest.py test_dedup.py -v` Expected: PASS.

- [ ] **Step 5: Static analysis** — mypy + ruff. Expected: no issues.

- [ ] **Step 6: Commit** — `git commit -m "feat(brahma): B2 ingestion, normalization, and validation"`.

### Task B3: Freshness, integrity, and gap detection

**Files:**
- Create: `src/trishul/brahma/freshness.py`
- Create: `src/trishul/brahma/clock.py`
- Create: `tests/unit/brahma/test_freshness.py`
- Create: `tests/unit/brahma/test_sequence.py`
- Create: `tests/unit/brahma/test_clock.py`

**Interfaces:**
- Consumes: `Observation`, `ScopeKey`, `FeedCapabilities` from B1/B2; `classify_window`, `utc_datetime` from existing `trishul.contracts.types`
- Produces: `FreshnessTracker`, `SequenceGapDetector`, `ClockIntegrity`, `FreshnessStatus` (fresh/stale/unknown), `SequenceStatus` (continuous/gap/unsupported/unknown), `ClockStatus` (healthy/skewed/backward/future/untrusted)

- [ ] **Step 1: Write failing tests** — first sequence != 1, feed-wide vs instrument-specific sequencing, provider without sequence (unsupported), local ordering != provider continuity, fresh→stale while silent, heartbeat doesn't refresh price, clock rollback doesn't revive expired, backward/future/malformed timestamps, unknown calendar not verified closure, read-time + scheduled expiry re-evaluation.

- [ ] **Step 2: Run tests to verify failure** — `pytest tests/unit/brahma/test_freshness.py test_sequence.py test_clock.py -v` Expected: definition errors.

- [ ] **Step 3: Implement freshness.py, clock.py** — per-feed/instrument `FreshnessTracker` with configured policies (no universal defaults); `SequenceGapDetector` handles arbitrary initial sequence, contiguous/duplicates/conflicting/out-of-order/global-vs-instrument/unsupported/unknown/reset-wraparound; `ClockIntegrity` detects backward clock/future observations/untrusted clock; injected wall/monotonic clock interfaces.

- [ ] **Step 4: Run tests** — `pytest tests/unit/brahma/test_freshness.py test_sequence.py test_clock.py -v` Expected: PASS.

- [ ] **Step 5: Static analysis** — mypy + ruff. Expected: no issues.

- [ ] **Step 6: Commit** — `git commit -m "feat(brahma): B3 freshness, integrity, and gap detection"`.

### Task B4: Feed lifecycle and resource control

**Files:**
- Create: `src/trishul/brahma/feed.py`
- Create: `src/trishul/brahma/queue.py`
- Create: `tests/unit/brahma/test_feed_manager.py`
- Create: `tests/unit/brahma/test_worker_lifecycle.py`
- Create: `tests/unit/brahma/test_queue.py`

**Interfaces:**
- Consumes: `ObservationValidator`, `BoundedDedupTable` from B2; `FreshnessTracker`/`SequenceGapDetector`/`ClockIntegrity` from B3; `BRAHMACfg`/`ResourceLimits` from B1
- Produces: `FeedManager`, `FeedWorker` (synthetic, cancellable), `EpochManager`, `ConnectionStateMachine`, `BoundedFeedQueue`, `OverflowPolicy`, `SlowConsumerIsolator`, `ResourceTracker`

- [ ] **Step 1: Write failing tests** — gap persistence across reconnect, verified recovery after gap, late callback from retired epoch, runtime restart rejects old subscription, cross-account/provider/instrument/timeframe/basis isolation, dedup/queue saturation, observable loss/overflow, bounded aggregate memory, slow consumer isolation, cancellation during connect/receive/reconnect, worker termination acknowledgement, failed termination leaves blocked, no untracked workers after shutdown.

- [ ] **Step 2: Run tests to verify failure** — `pytest tests/unit/brahma/test_feed_manager.py test_worker_lifecycle.py test_queue.py -v` Expected: definition errors.

- [ ] **Step 3: Implement feed.py, queue.py** — `FeedManager` owns workers; `FeedWorker` cooperatively cancellable with connect/subscribe/unsubscribe/receive/reconnect/shutdown contracts + termination acknowledgement; `EpochManager` monotonic epochs (restart doesn't reuse numeric epoch); bounded reconnect/backoff; `BoundedFeedQueue` with overflow policy; `SlowConsumerIsolator` per-feed isolation; `ResourceTracker` enforces hard limits; no callbacks from retired worker identities; no overlapping reconnect workers.

- [ ] **Step 4: Run tests** — `pytest tests/unit/brahma/test_feed_manager.py test_worker_lifecycle.py test_queue.py -v` Expected: PASS. Use deterministic fixture clocks + sync barriers (no sleep).

- [ ] **Step 5: Static analysis** — mypy + ruff. Expected: no issues.

- [ ] **Step 6: Commit** — `git commit -m "feat(brahma): B4 feed lifecycle and resource control"`.

### Task B5: Readiness and integration interfaces

**Files:**
- Create: `src/trishul/brahma/evidence.py`
- Create: `src/trishul/brahma/synthetic.py`
- Create: `tests/unit/brahma/test_health.py`
- Create: `tests/unit/brahma/test_synthetic.py`
- Create: `tests/unit/brahma/test_integration.py`

**Interfaces:**
- Consumes: `FeedHealth`/`AggregateHealth` from B1; `FeedManager` from B4; existing `NotificationIntakePort`/`NotificationDispatchPort` from `trishul.notification_system.ports`; existing `DashboardService`/`SnapshotSource` from `trishul.dashboard.service`; existing `DashboardSnapshot`/`ModuleView`/`Health`/`Provenance` from `trishul.dashboard.models`
- Produces: `ReadinessPublisher`, `SyntheticFeedProvider` (offline-only, explicitly injected), bounded read-only status projection, notification-compatible infrastructure events, dashboard-compatible readiness projections

- [ ] **Step 1: Write failing tests** — per-scope FeedHealth immutability, aggregate health cannot hide unhealthy scopes, notification/dashboard consumer failure isolation, bounded/deduplicated/isolated notifications, no external connection from synthetic provider, no unauthorized trade/reservation/financial authority, A24/Data Factory regression preservation.

- [ ] **Step 2: Run tests to verify failure** — `pytest tests/unit/brahma/test_health.py test_synthetic.py test_integration.py -v` Expected: definition errors.

- [ ] **Step 3: Implement evidence.py, synthetic.py** — `ReadinessPublisher` publishes via existing `NotificationIntakePort` only (no new delivery); `SyntheticFeedProvider` is offline-only and explicitly injected; aggregate health derived from per-scope health; notifications bounded/deduplicated/isolated from ingestion; no BRAHMA readiness grants trade authority; A24 bridge documented (not implemented).

- [ ] **Step 4: Run tests** — `pytest tests/unit/brahma/test_health.py test_synthetic.py test_integration.py -v` Expected: PASS.

- [ ] **Step 5: Static analysis** — mypy + ruff. Expected: no issues.

- [ ] **Step 6: Commit** — `git commit -m "feat(brahma): B5 readiness and integration interfaces"`.

### Task B6: Independent offline qualification

**Files:**
- Create: `tests/unit/brahma/conftest.py` (deterministic fixture clocks + sync barriers)
- Update: remaining test files as needed
- Update: `BRAHMA_OFFLINE_IMPLEMENTATION_REPORT.md`, `BRAHMA_SAFETY_AND_RECOVERY_QUALIFICATION.md`, `BRAHMA_CONFIGURATION_FIELD_INVENTORY.md`, `BRAHMA_INTEGRATION_READINESS_MATRIX.md`, `BRAHMA_FINAL_ACCEPTANCE_MATRIX.md`, `BRAHMA_DESIGN_CORRECTIONS_BD01_BD12.md`
- Update: `HANDOFF.md`, `docs/PROJECT_STATUS.md`
- Create: `TRISHUL_V2_BRAHMA_Implementation_Review.zip` + SHA-256 manifest

**Interfaces:**
- Consumes: all B1–B5 modules
- Produces: full offline behavioral matrix (32+ specified cases), provenance evidence, static analysis results, review ZIP

- [ ] **Step 1: Write remaining tests** — ensure all 32 specified cases + equivalents discovered during implementation are covered; deterministic clocks + sync barriers throughout.

- [ ] **Step 2: Run full test suite** — `pytest tests/unit/brahma/ -v` plus affected regressions `pytest tests/unit/test_data_factory.py tests/unit/test_a24_*.py -v`. Expected: PASS, 0 failures.

- [ ] **Step 3: Static analysis** — `python -m mypy src/trishul/brahma/ --strict` and `python -m ruff check src/trishul/brahma/ tests/unit/brahma/`. Expected: no issues.

- [ ] **Step 4: Write report documents** — all 5 report docs + corrections doc; update HANDOFF.md; append PROJECT_STATUS.md entry preserving encoding.

- [ ] **Step 5: Create review ZIP** — `TRISHUL_V2_BRAHMA_Implementation_Review.zip` with source, tests, contract references, design docs, git diffs, provenance, SHA-256 manifest. Exclude venv, caches, credentials, large datasets.

- [ ] **Step 6: Final commit** — `git commit -m "feat(brahma): B6 offline qualification complete"`.

- [ ] **Step 7: Stop at review gate** — report exact commits, test counts/failures/skips, interpreter provenance, static analysis results, ZIP checksum, remaining limitations. No automatic phase promotion.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-26-TRISHUL_V2_BRAHMA_B1-B6_Implementation_Plan.md`. Please review the plan. Does it capture what you want?