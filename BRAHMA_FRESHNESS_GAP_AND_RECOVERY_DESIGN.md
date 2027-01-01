# BRAHMA Freshness, Gap Detection, and Recovery Design — B3/B4

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

## 1. Scope

Designs freshness tracking (B3), source sequence discontinuity detection (B3), clock integrity (B3), connection recovery with bounded reconnect/backoff (B4), bounded processing (B4), and clean shutdown (B4). Reuses existing primitives where possible; no product code in Stage B0.

Do not invent universal timing thresholds. Do not treat every quiet period as data loss. Do not fabricate sequence continuity for a provider that does not expose sequence numbers.

## 2. Freshness tracking by provider and instrument (B3)

Reuses `types.py` `Freshness = "fresh"\|"stale"\|"unknown"` and `classify_window(observed_at, expires_at, at)`.

```
FreshnessTracker (BRAHMA-owned)
  track(feed_id, instrument, observed_at, expires_at, at) -> Freshness
  fresh_until(feed_id, instrument) -> UtcTime | None
```

- Per (feed_id, instrument) pair — freshness is scoped by provider feed and instrument, not global.
- `observed_at` = source event time; `expires_at` = configured freshness boundary (config-validated per feed/instrument, no universal defaults).
- `classify_window` returns `"unknown"` when `at < observed_at` (future observation), `"fresh"` when `observed_at <= at < expires_at`, `"stale"` when `at >= expires_at`.
- Unknown calendar state: if no observation has ever been received for a pair, freshness is `"unknown"` — distinct from `"stale"` (had data, now expired).

Existing: `InstrumentSpec.freshness_at`, `MarketDataAdapter.snapshot_freshness`/`is_stale`, `SourceHealth.fresh_until`/`checked_at`/`last_validated_at`. BRAHMA reuses the 3-state lattice; adds a per-provider/instrument registry (new).

## 3. Source sequence discontinuity detection (B3)

Reuses `Tick.sequence` (int, 0..2^63) and `a24/brahma.py` pattern (blocks on `sequence != previous.sequence + 1`).

```
SequenceGapDetector (BRAHMA-owned)
  observe(feed_id, instrument, sequence, event_at, available_at) -> SequenceStatus
```

`SequenceStatus = "continuous" | "gap" | "unsupported" | "unknown"`

| Condition | Status | Rationale |
|-----------|--------|-----------|
| provider exposes sequences and `sequence == prev + 1` | continuous | expected |
| provider exposes sequences and `sequence != prev + 1` | gap | explicit discontinuity evidence |
| first observation for a feed/instrument with sequence | continuous (sequence 1 expected; otherwise gap) | baseline `a24/brahma.py` requires sequence 1 on first |
| provider does not expose sequences (`exposes_sequence == false`) | unsupported | never fabricate continuity |
| no observation yet | unknown | distinct from continuous |

On `gap`: feed transitions to `DEGRADED`; reconnect on a new `connection_epoch`; the gap is recorded in `FeedHealth.sequence_gap` with the last-seen and observed sequences. No sequence numbers are invented.

## 4. Reconnect epoch boundaries (B3/B4)

New concept at baseline — no epoch exists anywhere.

```
EpochManager (BRAHMA-owned)
  current_epoch(feed_id) -> int
  new_epoch(feed_id) -> int          # incremented on every reconnect
  subscription_epoch(subscription) -> int  # epoch at subscribe time; mismatch => re-subscribe required
```

- Every `FeedWorker` connection attempt increments `connection_epoch`.
- `FeedHealth.connection_epoch` records the epoch of the last successful connection.
- A subscription created on epoch N is invalid after a reconnect to epoch N+1; the consumer must re-subscribe. This prevents stale subscriptions from delivering after recovery.
- Epochs are never reset except on explicit `shutdown()`/`reset`.

## 5. Duplicate suppression (B3)

Reuses `normalize_quotes` identity dedup by `(source, instrument, source_symbol, tick_id)` — exact identity replays collapse; conflicting identity = rejection. Adds a bounded TTL dedup window per feed (configurable `dedup_window_seconds`) so old identity keys are evicted and memory stays bounded. No unbounded dedup table.

## 6. Clock anomalies and future timestamps (B3)

Reuses `Tick.__post_init__` (`available_at >= event_at`), `MarketEvent.causal_timestamp` (`received_at >= event_at`), `SourceHealth.evidence_window` (rejects `last_validated_at > checked_at`).

`ClockIntegrity` (BRAHMA-owned):
- Rejects observations where `event_at > now + clock_tolerance` (future timestamp).
- Rejects `received_at < event_at` (receipt before event).
- `clock_tolerance` is config-validated (no universal default).
- Clock anomaly recorded in `FeedHealth.clock_anomaly`; repeated anomalies transition feed to `DEGRADED`.

## 7. Stale and unavailable evidence (B3)

| State | Condition | Distinguished from |
|-------|-----------|--------------------|
| fresh | within [observed_at, expires_at) | — |
| stale | at >= expires_at, had prior data | unknown (never had data) |
| unknown | no observation yet, or future observation | stale |
| missing | source health reports missing | stale (data existed) |
| blocked | source health reports blocked | stale |
| budget_exhausted | monitoring budget exhausted | stale |

BRAHMA's `FeedHealth` state lattice: `healthy | degraded | failed | unknown | unsupported`. `"unknown"` and `"stale"` are always distinct in outputs.

Expected vs unexpected missing data: `DatasetStore.Manifest.empty_utc_hours` records hours with no ticks but the docstring explicitly says "Null/empty hours never imply a market closure." BRAHMA does not add a closure calendar in Stage B0 (open decision); quiet periods are treated as "no observation," not data loss, until a closure calendar is approved.

## 8. Connection lifecycle and bounded reconnect (B4)

```
ConnectionStateMachine states:
  IDLE -> CONNECTING -> CONNECTED
  CONNECTED -> (error) BACKOFF -> CONNECTING (retry)
  CONNECTING -> (max retries exceeded) FAILED (terminal, manual reset)
  Any -> shutdown() IDLE
  FAILED -> reset() IDLE
```

Bounded reconnect policy (`BRAHMACfg`, config-validated, no universal defaults):

| Parameter | Meaning | Constraint |
|-----------|---------|------------|
| max_retries | max reconnect attempts | int, >= 0, bounded |
| max_backoff | max backoff duration | positive duration, bounded |
| backoff_base | initial backoff | positive duration |
| max_queue_size | per-feed queue bound | int, > 0 |
| dedup_window_seconds | dedup TTL | positive, bounded |

Backoff is bounded (never exponential without cap). Retry count is bounded. On `FAILED`, no automatic restart — operator reset required (fail-closed). No unbounded retry loops.

Subscription recovery: on reconnect (new epoch), `FeedWorker` re-establishes the transport and re-announces subscriptions; consumers must re-subscribe on epoch mismatch. Incomplete recovery (epoch mismatch or reconnect failure) leaves the feed in `DEGRADED`/`FAILED`, never silently healthy.

## 9. Bounded processing (B4)

`BoundedFeedQueue` (BRAHMA-owned): per-feed queue with `max_queue_size`.

`OverflowPolicy` (config-validated): `drop_oldest` | `backpressure` | `block`. Chosen per feed in config; no universal default.

`SlowConsumerIsolator` (BRAHMA-owned): a slow consumer's queue hits `max_queue_size` and applies `OverflowPolicy` only to that consumer's feed; other feeds and the admission path are unaffected. No consumer can block the whole ingestion pipeline.

Memory/disk limits: bounded scopes (`max_scopes` [1,1024] pattern from `a24/brahma.py`), bounded queues (`QUEUE_MAX=256` from `ruleswatcher/store.py`, `tick_buffer_size=10_000` from MT5 adapter). BRAHMA never writes to disk for live feed (Data Factory `DatasetStore` is historical-only and read-only for BRAHMA).

## 10. Clean startup and shutdown (B4)

- `FeedManager.start()`: creates workers, opens connections, subscribes; all workers tracked in a registry.
- `FeedManager.shutdown()`: cancels all worker tasks, drains bounded queues, waits for worker termination, clears the worker registry. No untracked provider workers after cancellation.
- Cancellation propagates to all provider workers; `shutdown()` is synchronous and bounded.

## 11. Feed health and readiness evidence (B4)

```
FeedHealth (contract, frozen, schema_version=1)
  feed_id: Identifier
  provider: Identifier
  instrument: Identifier
  state: "healthy" | "degraded" | "failed" | "unknown" | "unsupported"
  connection_epoch: int
  freshness: Freshness             # fresh/stale/unknown
  sequence_status: SequenceStatus  # continuous/gap/unsupported/unknown
  clock_anomaly: bool
  last_valid_at: UtcTime | None
  fresh_until: UtcTime | None
  received_at: UtcTime
```

Published via `ReadinessPublisher` through `NotificationIntakePort` and `DashboardService.SnapshotSource` (existing ports, no new delivery mechanism). Readiness evidence is immutable and read-only for consumers.

## 12. Existing vs proposed contracts

| Concern | Existing (baseline) | Proposed (BRAHMA) |
|---------|---------------------|-------------------|
| Freshness 3-state | `Freshness`/`classify_window` (types.py) | Reused; `FreshnessTracker` per feed/instrument (new) |
| Source health | `SourceHealth` (rule_evidence.py) | Reused read-only |
| Sequence | `Tick.sequence` (ticks.py) | `SequenceGapDetector` with `unsupported` state (new) |
| Reconnect epoch | none | `EpochManager` (new) |
| Duplicate suppression | `normalize_quotes` (ticks.py) | Reused + bounded TTL dedup window (new) |
| Clock integrity | `MarketEvent.causal_timestamp`, `Tick.__post_init__` | Reused; `ClockIntegrity` (new) |
| Connection lifecycle | MT5 `_ensure_session`/`SessionHandle` (reference) | `ConnectionStateMachine` (new) |
| Bounded reconnect | none | bounded retry/backoff policy (new) |
| Bounded queues | `deque(maxlen=)` MT5, `QUEUE_MAX=256` ruleswatcher | `BoundedFeedQueue`/`OverflowPolicy` (new) |
| Slow-consumer isolation | none | `SlowConsumerIsolator` (new) |
| Clean shutdown | `NotificationManager.start/stop` (pattern) | `FeedManager.shutdown` (new) |
| Feed health | `DashboardSnapshot.ModuleView.Health` (pattern) | `FeedHealth` contract (new) |

## 13. Safety invariants (B3/B4)

1. No fabricated sequence continuity — `unsupported` for providers without sequences; gaps recorded truthfully.
2. `"unknown"` distinct from `"stale"` in all outputs.
3. Quiet periods are not data loss — no bar, no error, no fabricated observation.
4. Bounded retries/backoff/queues — no unbounded loops.
5. `FAILED` is terminal until manual reset — fail-closed, no automatic restart.
6. Epoch mismatch forces re-subscribe — no stale subscriptions after reconnect.
7. Clean shutdown leaves no untracked workers.
8. Slow consumers isolated — one slow feed cannot block others or the admission path.
9. No universal timing thresholds — all thresholds config-validated.

## 14. Open decisions (require owner input)

- Default `stale_seconds`, `max_retries`, `max_backoff`, `max_queue_size`, `dedup_window_seconds`, `clock_tolerance` (assignment forbids inventing universal thresholds; values are proposals).
- `OverflowPolicy` default per feed.
- Whether `FeedHealth` reports per-instrument or aggregate state.
- Closure calendar (expected vs unexpected market close) — deferred; not in Stage B0.

## 15. File inventory (design only)

| File | Status |
|------|--------|
| BRAHMA_FRESHNESS_GAP_AND_RECOVERY_DESIGN.md | new |
| src/trishul/brahma/freshness.py | not created (post-approval) |
| src/trishul/brahma/feed.py | not created (post-approval) |
| src/trishul/brahma/state.py | not created (post-approval) |
| src/trishul/brahma/queue.py | not created (post-approval) |
| src/trishul/brahma/evidence.py | not created (post-approval) |

No existing files modified.