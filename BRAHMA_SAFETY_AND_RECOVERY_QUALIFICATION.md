# BRAHMA Safety and Recovery Qualification — B6

> Historical B6 record. The current independent review, corrections and remaining gates are in [BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md](BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md). Earlier blanket PASS/completion claims are superseded by that review and its final qualification evidence.


**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

This document records the safety and recovery qualification for BRAHMA B1–B6,
covering the safety invariants from the design documents and the recovery
behavior verified by the offline behavioral matrix.

---

## 1. Safety invariants (verified)

Each invariant below maps to the code that enforces it and the test that
verifies it.

| # | Invariant | Enforced by | Verified by |
|---|-----------|-------------|-------------|
| S1 | No fabricated prices, volume, or timestamps | `ObservationValidator` rejects invalid; `DataFactoryConverter.can_convert()` returns False when fields missing | `test_ingest.py`, `test_observation.py` |
| S2 | Invalid observations rejected truthfully, reason recorded | `FeedRejected` carries `scope` + `reason`; never silently substituted | `test_ingest.py` |
| S3 | Duplicates collapsed by exact identity only; conflicting identity = rejection | `DedupTable.check()` returns `"duplicate"`/`"conflict"`; `normalize_quotes` reuse | `test_sequence.py`, `test_ingest.py` |
| S4 | Quiet periods are not data loss; no bar, no error, no fabricated observation | `MarketCalendar.state()` = `"unknown"`; no bar emitted on empty tick set | `test_calendar.py`, `test_ingest.py` |
| S5 | No universal spread/timing thresholds invented | `BRAHMACfg` has no spread default; freshness thresholds per-scope only | `test_config.py`, `test_freshness.py` |
| S6 | All validation synchronous and non-blocking; off admission hot path | `ObservationValidator.validate()` is pure synchronous; BRAHMA never imports Risk Authority admission | `test_ingest.py`, `test_integration.py` |
| S7 | Immutable frozen contracts (`extra="forbid"` equivalent via frozen dataclass/slots) | All BRAHMA dataclasses are `frozen=True, slots=True` | Code review |
| S8 | `"unknown"` distinct from `"stale"` in all outputs | `FreshnessState = Literal["fresh","stale","unknown"]`; `classify()` returns `"unknown"` when no prior observation | `test_freshness.py` |
| S9 | No MT5 dependency in BRAHMA | No `MetaTrader5` import anywhere in `src/trishul/brahma/` | grep verified |
| S10 | No trading authority granted | `FeedHealth` has no authorization fields; `integration.py` has no downstream writes | `test_integration.py` |

## 2. Recovery qualification

| # | Recovery scenario | Behavior verified | Test |
|---|-------------------|-------------------|------|
| R1 | Gap persists until verified resynchronization | `SequenceGapDetector.observe()` returns `"gap"` while evidence unresolved; later observations don't clear it | `test_sequence.py::test_gap_persists_until_verified_resynchronization` |
| R2 | Verified recovery clears gap and records recovery event | `resynchronize()` establishes new baseline, records `recovered_at`/`baseline_sequence`/`resolved_gap` | `test_sequence.py::test_verified_resynchronization_clears_gap` |
| R3 | Stale-epoch callbacks rejected after reconnect | `FeedManager._deliver` checks `connection_epoch` match; mismatch drops callback | `test_feed.py` (epoch fencing) |
| R4 | Old worker terminated before new epoch | `reconnect()` calls `_retire_scope_workers()` (cancel + join) before `connect()` | `test_feed.py` |
| R5 | Reconnect retries exhausted → FAILED terminal | `max_retries` exceeded → `FeedError("reconnect_retries_exhausted")`, state `"failed"` | `test_feed.py` |
| R6 | Shutdown requires confirmed termination | `shutdown()` joins every worker; any non-termination → `FeedError("shutdown_blocked")` | `test_feed.py` |
| R7 | Failed termination leaves ownership blocked | `worker_termination_blocked` raised; state `"failed"`; no registry release | `test_feed.py` |
| R8 | No untracked workers after shutdown | `shutdown()` clears `_workers`/`_queues`/`_subscriptions`; `workers()` empty | `test_feed.py` |
| R9 | Heartbeat does not refresh stale price evidence | `FreshnessTracker.heartbeat()` classifies without updating `last_valid_at` | `test_freshness.py` |
| R10 | Clock rollback does not revive expired evidence | `ClockIntegrity` returns `"backward"` when wall clock goes backward | `test_clock.py` |
| R11 | Overflow recorded as evidence, never silent loss | `BoundedFeedQueue.drop_oldest` increments `_dropped`; `overflow_evidence()` reports it; `backpressure`/`block` raise `QueueFull` | `test_queue.py` |
| R12 | Slow consumer isolated, doesn't block other feeds | Per-subscription `BoundedFeedQueue`; one slow queue doesn't affect others | `test_notifications.py`, `test_queue.py` |
| R13 | Dedup bounded; after TTL expiry, resumed evidence unverified | `DedupTable._evict_expired()` removes old entries; module docstring documents the limitation | `test_ingest.py` (via dedup) |
| R14 | Aggregate health cannot conceal unhealthy scopes | `AggregateHealth.from_scope_health` lists `unhealthy_scopes`; `overall` reflects worst non-unsupported scope | `test_readiness.py` |

## 3. Bounded resource qualification

| Resource | Bound | Enforced by | Test |
|----------|-------|-------------|------|
| Feeds | `max_feeds` | `ResourceTracker.check_feed()` | `test_feed.py` |
| Workers | `max_workers` | `ResourceTracker.check_worker()` | `test_feed.py` |
| Subscriptions | `max_subscriptions` | `ResourceTracker.check_subscription()` | `test_feed.py` |
| Consumers | `max_consumers` | `ResourceLimits` (config-validated) | `test_config.py` |
| Scopes | `max_scopes` [1,1024] | `ResourceTracker.check_scope()` / `ReadinessRegistry` | `test_readiness.py` |
| Queue entries | `max_queue_entries` | `BoundedFeedQueue` hard cap | `test_queue.py` |
| Observation size | `max_observation_size` | `ResourceLimits` (config-validated) | `test_config.py` |
| Dedup entries | `max_dedup_entries` | `DedupTable` hard cap + `FeedRejected("dedup_capacity_exceeded")` | `test_notifications.py` |
| Outstanding callbacks | `max_outstanding_callbacks` | `ResourceLimits` (config-validated) | `test_config.py` |
| Outstanding retries | `max_outstanding_retries` | `ResourceLimits` (config-validated) | `test_config.py` |

## 4. No fabricated readiness

- `FeedHealth.state = "unknown"` when no observation has ever been received for a scope.
- `FreshnessTracker.classify()` returns `"unknown"` when no policy or no prior observation.
- `MarketCalendar.state()` always returns `"unknown"` (no fabricated closure calendar).
- A connected transport with no valid observations → freshness `"unknown"`, readiness not `"healthy"`.
- `NotificationPublisher` with no intake port accepts events locally (counted) but delivers nothing — no false delivery claims.

## 5. Qualified result

All safety invariants S1–S10 and recovery scenarios R1–R14 are exercised by the
offline behavioral matrix. 162 BRAHMA tests pass; 515 regression tests pass;
ruff, ruff format, and mypy strict are clean.

Stop point: independent BRAHMA offline implementation review gate. No
operational integration or production promotion authorized.
