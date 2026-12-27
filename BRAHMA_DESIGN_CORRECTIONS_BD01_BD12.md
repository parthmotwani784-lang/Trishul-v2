# BRAHMA Design Corrections B-D01 through B-D12

> Historical B6 record. The current independent review, corrections and remaining gates are in [BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md](BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md). Earlier blanket PASS/completion claims are superseded by that review and its final qualification evidence.


**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Python baseline:** CPython 3.14.11 (declared in `.python-version`; installed interpreter is CPython 3.14.10 — see interpreter provenance note below)

This document records how each mandatory design correction B-D01 through B-D12
was incorporated into the BRAHMA B1–B6 implementation. The eight B0 design
documents and the original `TRISHUL_V2_BRAHMA_Design_Review.zip` are preserved
untouched as review evidence; this document supplements them without modifying
them.

---

## B-D01 — Preserve existing A24 Brahma

**Requirement:** Do not duplicate or replace `src/trishul/a24/brahma.py`.
Document the bridge between validated BRAHMA observations and A24 `BarEvent`
contracts. Offline interface qualification only; do not modify A24 or frozen V11.

**Incorporation:**

- The new `trishul.brahma` package lives entirely under
  `src/trishul/brahma/`. No file under `src/trishul/a24/` was touched.
  `git log eb60f493..HEAD -- src/trishul/a24/` is empty.
- `src/trishul/brahma/observation.py` defines the provider-independent
  `Observation` envelope (tick/bar bid/ask/OHLC, source vs receipt timestamps,
  source sequence) that can be bridged to A24 `BarEvent`.
- `src/trishul/brahma/ingest.py` `DataFactoryConverter` converts validated
  observations to `trishul.data_factory.ticks.Tick` only when every required
  historical field genuinely exists (source sequence, supported source taxonomy,
  bid/ask present). It never forces live observations into the historical
  `Tick` representation when fields are missing.
- `src/trishul/brahma/integration.py` `rules_evidence_read_side()` and
  `feed_health_module_view()` are pure read-only projections; no A24 import.
- The bridge contract is documented but not implemented: A24 `BarEvent`
  construction requires `research_factory` imports and sequence requirements
  that are out of scope for B1–B6. The conversion interface exists as a
  read-only, offline-qualified contract only.

**Evidence:** `src/trishul/brahma/ingest.py` (conversion guards), `src/trishul/brahma/integration.py` (read-only projections). No A24 file modified.

---

## B-D02 — Genuine provider independence

**Requirement:** Do not force all live observations into Data Factory `Tick`.
Use a typed immutable provider-independent observation envelope. Distinguish
provider-reported sequence, local ingestion ordering, source event time,
receipt time, historical event-time proxies, source identity, and observation
identity. A local ingestion counter is never evidence of provider continuity.
Providers without source sequences are explicitly unsupported. Convert to
Data Factory `Tick` only when all required historical fields genuinely exist.

**Incorporation:**

- `src/trishul/brahma/observation.py` defines `Observation` (frozen dataclass,
  slots) with:
  - `source_sequence: int | None` — provider-reported sequence, `None` when the
    provider does not expose sequences.
  - `local_sequence: int` — local ingestion ordering, never evidence of
    continuity.
  - `event_at` — source event time; `received_at` — actual receipt time.
  - `ObservationIdentity` binding provider, feed_id, source_symbol,
    observation_id, data_type, timeframe, price_basis.
- `src/trishul/brahma/ingest.py` `DataFactoryConverter.can_convert()` returns
  `False` when `source_sequence is None` or provider is outside the Data
  Factory taxonomy (`dukascopy`/`histdata`/`mt5`/`synthetic`) or bid/ask missing.
  `convert()` raises `FeedRejected` truthfully when preconditions fail.
- `src/trishul/brahma/capabilities.py` `FeedCapabilities.sequence_available`
  is `Literal["available", "unsupported", "unknown"]`; `exposes_sequences` is
  `False` only when `"unsupported"`. Continuity is never fabricated.
- No modification to `trishul.data_factory.ticks.Tick` or its fixed source
  taxonomy.

**Evidence:** `src/trishul/brahma/observation.py`, `src/trishul/brahma/ingest.py`, `src/trishul/brahma/capabilities.py`. Tests: `test_observation.py`, `test_ingest.py`, `test_capabilities.py`.

---

## B-D03 — Provider-specific sequence semantics

**Requirement:** Do not assume sequence starts at 1 or contiguous per-instrument
counters. Declare capabilities covering sequence availability, scope, ordering,
continuity. Handle arbitrary initial sequence, contiguous sequences, exact
duplicates, conflicting identity, out-of-order events, global vs instrument
sequence, unsupported/unknown semantics, provider resets/wraparound only where
supported. First observation establishes baseline, not proof of continuity.
Preserve arrival order; do not sort away out-of-order evidence.

**Incorporation:**

- `src/trishul/brahma/capabilities.py` `FeedCapabilities` declares
  `sequence_available`, `sequence_scope` (`"feed"`/`"instrument"`/`"unknown"`),
  `sequence_ordering` (`"ordered"`/`"unordered"`/`"unknown"`),
  `sequence_continuity` (`"contiguous"`/`"non_contiguous"`/`"unknown"`).
- `src/trishul/brahma/sequence.py` `SequenceGapDetector`:
  - First observation establishes baseline via `observe()` regardless of
    sequence value (not required to be 1).
  - Exact duplicates (`sequence == last`) return `"continuous"` without
    advancing state; dedup layer reports the duplicate.
  - Contiguous (`sequence == last + 1`) advances baseline; returns
    `"continuous"`.
  - Out-of-order (`sequence < last`) and discontinuity (`sequence > last + 1`)
    return `"gap"` and record gap evidence with `last_sequence`,
    `observed_sequence`, kind, `detected_at`.
  - `sequence_available == "unsupported"` → `"unsupported"`; `"unknown"` →
    `"unknown"`.
  - Gap evidence persists until explicit `resynchronize()` (B-D05).
  - Arrival order is preserved; no sorting of observations before validation.
- `src/trishul/brahma/state.py` `SequenceStatus =
  Literal["continuous", "gap", "unsupported", "unknown"]`.

**Evidence:** `src/trishul/brahma/sequence.py`, `src/trishul/brahma/capabilities.py`, `src/trishul/brahma/state.py`. Tests: `test_sequence.py` covers all 12 sequence cases (cases 1–5 of the mandatory matrix).

---

## B-D04 — Complete scope and epoch identity

**Requirement:** Bind every observation, subscription, queue and readiness
record to provider, feed instance, account/session, runtime instance, connection
epoch, subscription identity, canonical instrument, source symbol, data type,
timeframe, price basis, config version. No accidental state sharing across
feeds/accounts/timeframes/runtime instances. Process restart must not validate
old worker/subscription merely because a numeric epoch was reused. Separate
account-affine InstrumentSpec valuation evidence from generic market-data
identity; never invent broker tick value or valuation-account evidence.

**Incorporation:**

- `src/trishul/brahma/state.py` `ScopeKey` binds all 12 dimensions:
  provider, feed_id, account_id, session_id, runtime_instance,
  connection_epoch, subscription_id, canonical_instrument, source_symbol,
  data_type, timeframe, price_basis, config_version. `scope_id` is a
  pipe-joined derived key including account_id and session_id.
- `src/trishul/brahma/feed.py` `ResourceTracker` enforces per-feed, per-scope,
  per-subscription, per-worker hard bounds; each is keyed by its own
  identifier so scopes never share state.
- `src/trishul/brahma/dedup.py` `DedupTable` keys dedup entries by
  `(scope_key_tuple, observation_id)` where the scope tuple includes provider,
  feed_id, instrument, data_type, timeframe, price_basis — never shared across
  feeds.
- `src/trishul/brahma/feed.py` `FeedWorker` identity is bound to a connection
  epoch (`WorkerIdentity.worker_id` + `connection_epoch`). `FeedManager._deliver`
  rejects callbacks from retired epochs (`B-D11` fencing).
- `src/trishul/brahma/observation.py` `Observation` carries `account` and
  `session` as optional `AccountIdentity`/`SessionIdentity` references only;
  BRAHMA never computes or stores `tick_value` or valuation-account evidence.
- `src/trishul/brahma/readiness.py` `ReadinessRegistry` keys `FeedHealth` by
  `scope_key.scope_id`; per-scope isolation enforced by the lock and key.

**Evidence:** `src/trishul/brahma/state.py` (ScopeKey), `src/trishul/brahma/feed.py` (WorkerIdentity/FeedManager fencing), `src/trishul/brahma/dedup.py` (scoped dedup). Tests: `test_feed.py`, `test_readiness.py`, `test_dedup` (via test_ingest).

---

## B-D05 — Verified recovery after gaps

**Requirement:** Reconnect must not automatically erase unresolved gaps. Preserve
unresolved integrity evidence until explicit verified recovery/resync. Reject
observations/callbacks from stale epochs. Recovered transport is not recovered
feed. Distinguish restored current freshness from restored historical continuity.
Do not fabricate missing ticks/bars.

**Incorporation:**

- `src/trishul/brahma/sequence.py` `SequenceGapDetector`:
  - `gap_evidence` persists after a gap; later observations do not clear it
    (`observe()` returns `"gap"` while evidence unresolved).
  - `resynchronize(scope_id, source_sequence)` explicitly establishes a new
    baseline, records the recovery event with `recovered_at`,
    `baseline_sequence`, and `resolved_gap`, then clears gap evidence.
  - No synthetic observations are ever generated to fill gaps.
- `src/trishul/brahma/feed.py` `FeedManager.reconnect()`:
  - Retires old workers for the scope (`_retire_scope_workers`) before
    establishing a new epoch via `connect()`.
  - `_deliver` checks `connection_epoch` match; stale-epoch callbacks are
    dropped (returned without enqueue).
  - `reconnect_retries_exhausted` transitions to `failed` (terminal until
    manual reset).
- `src/trishul/brahma/state.py` `FeedHealth.gap_evidence` and
  `connection_epoch` record unresolved gaps and the epoch of the last
  successful connection, distinguishing freshness recovery from continuity
  recovery.

**Evidence:** `src/trishul/brahma/sequence.py`, `src/trishul/brahma/feed.py`, `src/trishul/brahma/state.py`. Tests: `test_sequence.py` (gap persistence, verified resync), `test_feed.py` (reconnect, stale-epoch rejection).

---

## B-D06 — Hard resource limits

**Requirement:** Deduplication TTL alone insufficient. Enforce validated hard
limits for configured feeds, active workers, subscriptions/consumers,
instrument/timeframe scopes, queue entries, observation/payload size, dedup
entries, reorder buffers, total retained work, aggregate queue capacity,
outstanding callbacks, retry operations. No unbounded task creation behind a
bounded queue. Eviction/overflow that invalidates continuity is visible and
affects the scope's readiness. Document duplicate detection limits after
expiry/eviction.

**Incorporation:**

- `src/trishul/brahma/config.py` `ResourceLimits` defines 10 validated hard
  bounds: `max_feeds`, `max_workers`, `max_subscriptions`, `max_consumers`,
  `max_scopes` (bounded [1,1024]), `max_queue_entries`, `max_observation_size`,
  `max_dedup_entries`, `max_outstanding_callbacks`, `max_outstanding_retries`.
  All `int > 0`; validated at `BRAHMACfg` load.
- `src/trishul/brahma/feed.py` `ResourceTracker` enforces each bound with
  `FeedError("feed_capacity_exceeded")`, `"scope_capacity_exceeded"`,
  `"subscription_capacity_exceeded"`, `"worker_capacity_exceeded"`.
- `src/trishul/brahma/queue.py` `BoundedFeedQueue` enforces `max_entries`
  hard cap; `drop_oldest` records dropped count as `OverflowEvidence`;
  `backpressure`/`block` raise `QueueFull` truthfully (never silent loss).
- `src/trishul/brahma/dedup.py` `DedupTable` enforces `max_entries` hard cap;
  raises `FeedRejected("dedup_capacity_exceeded", retryable=True)` when full.
  After TTL expiry or eviction, duplicate detection no longer applies for the
  evicted identity; callers must treat resumed evidence as unverified
  (documented in module docstring).
- `src/trishul/brahma/notifications.py` `NotificationPublisher` bounds
  `max_queue_size`, `max_dedup_entries`, `dedup_ttl_seconds`; queue_full and
  duplicate rejections are truthful `PublishResult` outcomes.
- `src/trishul/brahma/readiness.py` `ReadinessRegistry` bounds retained
  evidence by `max_scopes`; raises `FeedError("scope_capacity_exceeded")` for
  new scopes beyond the limit.

**Evidence:** `src/trishul/brahma/config.py`, `src/trishul/brahma/feed.py`, `src/trishul/brahma/queue.py`, `src/trishul/brahma/dedup.py`, `src/trishul/brahma/notifications.py`, `src/trishul/brahma/readiness.py`. Tests: `test_queue.py`, `test_readiness.py`, `test_notifications.py`, `test_config.py`.

---

## B-D07 — Owned worker lifecycle

**Requirement:** Explicitly owned, cooperatively cancellable synthetic provider
workers. Define connect/subscribe/unsubscribe/receive/reconnect/cancellation/
shutdown contracts including termination acknowledgement. Cancellation of an
await/Future does not prove the worker stopped. Require bounded operation
budgets, monotonic deadline handling, confirmed quiescence before ownership
release, no callbacks from retired worker identities, shutdown/restart fencing,
blocked/degraded state if termination unconfirmed, no overlapping reconnect
worker for unresolved old scope. No blocking real-provider calls or abandoned
background threads.

**Incorporation:**

- `src/trishul/brahma/feed.py` `FeedWorker`:
  - `connect()`/`acknowledge()` set connection state; `cancel()` sets a
    `threading.Event` checked between observations.
  - `run()` delivers a deterministic script; cancellation checked between
    observations; `finally` sets state `"shutdown"` and `_terminated.set()`.
  - `start()` launches an owned (daemon) thread; `join(deadline_seconds)` waits
    with a bounded budget and returns whether termination was acknowledged.
  - `is_terminated` reflects the termination event.
- `src/trishul/brahma/feed.py` `FeedManager`:
  - `unsubscribe()` cancels + joins the worker (deadline 2s); on failure sets
    state `"failed"` and raises `FeedError("worker_termination_blocked")`.
  - `reconnect()` retires scope workers before new epoch; if termination
    cannot be confirmed within 5s, raises `FeedError("worker_termination_blocked")`.
  - `shutdown()` cancels + joins every worker; on any failure raises
    `FeedError("shutdown_blocked")`; clears all registries only after confirmed
    quiescence.
  - `_deliver` rejects callbacks from retired epochs (epoch mismatch → drop).
- No real-provider blocking calls; synthetic workers are deterministic scripts.
- If a future real provider requires a terminable process boundary, that is a
  separately gated design requirement (documented, not claimed here).

**Evidence:** `src/trishul/brahma/feed.py`. Tests: `test_feed.py` (cancellation, termination acknowledgement, shutdown_blocked, no untracked workers).

---

## B-D08 — Truthful overflow and gap policies

**Requirement:** No policy conceals missing/conflicting data. `gap_handling=
"ignore"` must not permit healthy/continuous readiness after a detected gap.
Distinguish loss-sensitive consumers from latest-value monitoring consumers.
Report coalescing/dropping truthfully. Dropped observations must not silently
become apparently complete inputs. Backpressure/blocking bounded and isolated;
slow subscriber must not block unrelated feeds or risk admission.

**Incorporation:**

- `src/trishul/brahma/config.py` `BRAHMACfg.gap_handling` is
  `Literal["degrade", "block"]` — `"ignore"` is excluded at the type level.
- `src/trishul/brahma/sequence.py` `SequenceGapDetector` records gap evidence
  on discontinuity; `status()` returns `"gap"` until `resynchronize()`. A gap
  transitions feed to `DEGRADED` (via readiness recording), never concealed.
- `src/trishul/brahma/queue.py` `BoundedFeedQueue`:
  - `drop_oldest`: pops oldest, appends new, increments `_dropped`; `overflow_evidence()`
    reports `dropped_count` truthfully.
  - `backpressure`/`block`: raises `QueueFull` (never silent drop).
  - `overflow_count()` and `overflow_evidence()` expose drop evidence.
- `src/trishul/brahma/feed.py` `FeedManager._deliver` catches `QueueFull`,
  increments per-scope `_overflows`; `overflow_count(scope_id)` reports it.
- `src/trishul/brahma/notifications.py` `NotificationPublisher` publishes
  `queue_full`, `duplicate`, `publisher_closed`, `publisher_not_started` as
  truthful `PublishResult` reasons; slow consumers inflate `queue_depth` and
  `_delivery_errors`, never block the caller.
- Per-scope queue isolation: each subscription has its own
  `BoundedFeedQueue`; one slow consumer cannot block other feeds.
- `AggregateHealth.from_scope_health` counts degraded/failed/unknown scopes
  and lists `unhealthy_scopes` explicitly — cannot conceal unhealthy scopes.

**Evidence:** `src/trishul/brahma/queue.py`, `src/trishul/brahma/feed.py`, `src/trishul/brahma/notifications.py`, `src/trishul/brahma/state.py`, `src/trishul/brahma/config.py`. Tests: `test_queue.py`, `test_notifications.py`, `test_readiness.py`.

---

## B-D09 — Typed configuration and credentials

**Requirement:** No unrestricted `provider_options` dict. Typed, validated,
bounded configuration contracts. Reuse existing contracts; preserve future
DM-1/DM-2 credential/configuration interfaces. No Dashboard Management copy.
No real credential resolution or native credential-store mutation during
B1–B6. No passwords/API keys/secrets in config, source, logs, URLs, fixtures.
Only executable provider is explicitly authorized synthetic provider. Reject
configs attempting real connectivity (demo/live included).

**Incorporation:**

- `src/trishul/brahma/config.py` `BRAHMACfg` is a frozen dataclass with typed
  fields: `provider`, `feed_id`, `environment`, `connection_target`,
  `credential_ref`, `subscriptions`, `freshness_policies`, `resource_limits`,
  `max_retries`, `max_backoff_seconds`, `backoff_base_seconds`,
  `gap_handling` (`"degrade"`/`"block"` only), `overflow_policy`,
  `notification_enabled`, `config_version`. No `provider_options` dict.
- `__post_init__` raises `ValueError` when `environment == "live"` (B-D09).
- `FreshnessPolicy` (`scope_id`, `fresh_seconds > 0`, `stale_seconds >=
  fresh_seconds`), `ResourceLimits` (all `> 0`, `max_scopes` bounded [1,1024]),
  `SymbolMappingConfig` (`provider`, `source_symbol`, `canonical_instrument`,
  `config_version`) — all frozen, typed, bounded.
- `credential_ref` is an `Identifier` reference only; never stored, resolved,
  or mutated by BRAHMA. No credential store exists in the package.
- `connection_target`/`terminal_reference` are configuration references only;
  no `MetaTrader5` import, no real terminal in offline qualification.
- `src/trishul/brahma/synthetic.py` is not created — the only executable
  provider in scope is the deterministic synthetic worker script fed to
  `FeedWorker` in tests (offline-only, not a real provider).

**Evidence:** `src/trishul/brahma/config.py`. Tests: `test_config.py` (live rejection, invalid config).

---

## B-D10 — Freshness and clock integrity

**Requirement:** Per-feed/per-instrument configured freshness policies, no
universal defaults. Distinguish fresh/stale/never-observed/unknown, transport
connectivity, heartbeat health, source-clock health, instrument metadata
freshness, sequence/completeness integrity, market calendar availability.
Heartbeat cannot refresh an old quote. Publishing a snapshot cannot refresh
evidence timestamp. Re-evaluate expiry at read time and via bounded scheduled
updates. Injected wall/monotonic clocks. Detect backward clocks, future
observations, untrusted clock conditions. No stale-evidence-revival on rollback.
Expected market closures require approved calendar evidence; without it,
calendar state is unknown. No fabricated calendar.

**Incorporation:**

- `src/trishul/brahma/freshness.py` `FreshnessTracker`:
  - `record_observation(scope_id, at)` updates `last_valid_at` only on valid
    observation.
  - `heartbeat()` classifies without updating `last_valid_at` (heartbeat does
    not refresh price evidence).
  - `classify(scope_id, now)` re-evaluates at read time: `unknown` when no
    policy or no prior observation; `fresh` within `[observed_at, expires_at)`;
    `stale` at/after `expires_at`.
  - `evidence()` returns fresh_until/stale_until and `policy_configured`.
  - Missing policy → `"unknown"`, never fabricated freshness.
- `src/trishul/brahma/clock.py` `ClockIntegrity`:
  - Injected `now` callable; `max_skew_seconds` validated >= 0.
  - Returns `"backward"` when wall clock goes backward (never lets rollback
    revive stale evidence); `"future"` when `event_at > now`; `"skewed"` when
    event/receipt beyond tolerance; `"untrusted"` when any timestamp lacks
    `utcoffset`; `"healthy"` otherwise.
  - `reset()` drops wall-clock history on new connection epoch.
- `src/trishul/brahma/calendar.py` `MarketCalendar.state()` always returns
  `"unknown"` (`CalendarState = Literal["unknown"]`); no fabricated calendar.
- `src/trishul/brahma/observation.py` `Observation` preserves `event_at` and
  `received_at` separately; `ingest.py` `ObservationValidator` rejects
  `received_at < event_at` and `event_at > now`.
- `src/trishul/brahma/state.py` `FeedHealth` carries `freshness`,
  `sequence_status`, `clock_status`, `clock_anomaly`, `last_valid_at`,
  `fresh_until`, `received_at` — all distinct judgments.

**Evidence:** `src/trishul/brahma/freshness.py`, `src/trishul/brahma/clock.py`, `src/trishul/brahma/calendar.py`, `src/trishul/brahma/ingest.py`, `src/trishul/brahma/state.py`. Tests: `test_freshness.py`, `test_clock.py`, `test_calendar.py`, `test_ingest.py`.

---

## B-D11 — Subscription acknowledgement and readiness

**Requirement:** Separate subscription request, provider acknowledgement, first
valid observation, feed freshness, sequence integrity, verified readiness.
Observation receipt is not universally an authenticated subscription
acknowledgement. Connected+acknowledged subscription without valid current
observations remains unavailable/unknown for market readiness.

**Incorporation:**

- `src/trishul/brahma/ports.py` `Subscription.acknowledged = False` initially;
  set `True` only via `FeedManager.acknowledge()`. Subscription request
  (`subscribe`) is distinct from acknowledgement.
- `src/trishul/brahma/feed.py` `FeedManager.subscribe()` returns a
  `Subscription` with `acknowledged = False`; `acknowledge()` flips it after
  feed worker confirms. `ingest()` uses the worker's current epoch.
- `src/trishul/brahma/state.py` `FeedHealth.state` is `Literal["healthy",
  "degraded", "failed", "unknown", "unsupported"]`; `"unknown"` is distinct
  from `"healthy"` and represents no valid current observations.
- `src/trishul/brahma/freshness.py` `FreshnessTracker.classify()` returns
  `"unknown"` when no prior observation, even if the transport is connected.
- Readiness (`FeedHealth`) reflects observation freshness + sequence integrity
  + clock health, not merely connection or subscription state.

**Evidence:** `src/trishul/brahma/ports.py`, `src/trishul/brahma/feed.py`, `src/trishul/brahma/state.py`, `src/trishul/brahma/freshness.py`. Tests: `test_ports.py`, `test_feed.py`, `test_freshness.py`, `test_readiness.py`.

---

## B-D12 — Authority separation

**Requirement:** BRAHMA publishes factual market/source readiness evidence only.
RulesWatcher authoritative for rule evidence/versions. Risk Authority
authoritative for financial admission. Guardian authoritative for protective
obligations. SHIVA authoritative for execution. VISHNU responsible for strategy
research/qualification. Market-feed health separate from rule-evidence health
and financial authorization. No BRAHMA readiness state grants permission to
trade.

**Incorporation:**

- `src/trishul/brahma/integration.py` is pure read-only projection: no
  downstream imports (`RulesWatcher`, `Risk Authority`, `Guardian`, `SHIVA`,
  `VISHNU`, `Data Factory` write path). `feed_health_module_view()`,
  `aggregate_readiness_projection()`, `rules_evidence_read_side()` return
  dicts shaped to existing contracts without importing them.
- `src/trishul/brahma/notifications.py` emits `BrahmaNotificationEvent` via the
  existing `NotificationIntakePort` only; no Telegram/SMTP/webhook; no
  external delivery; no new notification service.
- `src/trishul/brahma/state.py` `FeedHealth` has no `authorizes_dispatch`,
  `trade_authorized`, `risk_admission`, or execution fields.
- `src/trishul/brahma/__init__.py` exports only observation/readiness/notification
  types — no trade signal, risk decision, or admission proof types.
- No BRAHMA code calls SHIVA `submit`/`advance_protected`/`reconcile`; no
  Risk Authority `ExposureFeed`/`PolicyAdmission`/`AdmissionProof` production;
  no Guardian writes; no RulesWatcher rule writes.

**Evidence:** `src/trishul/brahma/integration.py`, `src/trishul/brahma/notifications.py`, `src/trishul/brahma/state.py`, `src/trishul/brahma/__init__.py`. Tests: `test_integration.py` (no downstream imports, module view is not a full DashboardSnapshot).

---

## Interpreter provenance (deviation)

- `.python-version` declares `3.14.11`.
- Only CPython 3.14.10 is installed locally (venv at
  `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2\.venv`).
- CPython 3.14.11 is not available and no new installs are permitted.
- Tests and static analysis ran under CPython 3.14.10. This is an honest
  deviation, recorded here; 3.14.11 provenance must be re-verified when the
  interpreter is available.

---

**No existing files were modified.** All B1–B6 code is new under
`src/trishul/brahma/` and `tests/unit/brahma/`. The eight B0 design documents
and `TRISHUL_V2_BRAHMA_Design_Review.zip` are preserved untouched.
