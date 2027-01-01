# BRAHMA Implementation and Qualification Plan — B6

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

## 1. Scope

Stage B0 covers audit + design only. This plan defines the future implementation (post owner design approval) and offline qualification (B6). No product code exists yet. All qualification is offline with deterministic synthetic providers and disposable datasets; no real market-data, MT5, broker, or live connections.

## 2. Implementation sequence (post G1 approval)

| Step | Work | Exit criterion |
|------|------|----------------|
| 1 | Create `src/trishul/brahma/` package: `ports.py`, `config.py`, `errors.py` | Module imports under CPython 3.14.11; strict typing passes |
| 2 | `feed.py`: `FeedManager`, `FeedWorker`, `EpochManager`, connection state machine | Bounded workers; clean shutdown leaves no untracked workers |
| 3 | `ingest.py`: `TickValidator`, `BarValidator`, `Normalizer`, `SymbolResolver` | Valid observations accepted; invalid rejected truthfully |
| 4 | `freshness.py`: `FreshnessTracker`, `SequenceGapDetector`, `ClockIntegrity` | Fresh/stale/unknown; gap vs unsupported vs unknown distinguished |
| 5 | `queue.py`: `BoundedFeedQueue`, `OverflowPolicy`, `SlowConsumerIsolator` | Bounded queues; slow consumer isolated |
| 6 | `evidence.py`: `FeedHealth`, `ReadinessPublisher` via Notification/Dashboard ports | Immutable FeedHealth published; no new delivery |
| 7 | `synthetic.py`: `SyntheticFeedProvider` behind offline test flag | Deterministic synthetic provider; never imported by product paths |
| 8 | Unit + offline integration tests | All tests pass; no real connections |
| 9 | Configuration validation tests | Invalid config rejected; valid config accepted |
| 10 | Design review + owner approval | Gate G2 passed |

## 3. Offline test matrix (B6)

All tests use deterministic synthetic providers and disposable datasets under `tests/` (worktree-local, not committed as fixtures outside the test tree). No external connections.

| Test area | Case | Expected result |
|-----------|------|-----------------|
| Valid observation | well-formed tick within freshness | accepted, `FeedHealth.healthy` |
| Invalid observation | crossed quote (`bid > ask`) | rejected truthfully, reason recorded |
| Invalid observation | non-finite price | rejected |
| Invalid observation | receipt before event | rejected |
| Invalid observation | future timestamp (`event_at > now + tol`) | rejected + clock anomaly |
| Duplicate | identity replay `(source,instrument,source_symbol,tick_id)` | collapsed by `normalize_quotes` |
| Conflicting duplicate | same identity, different values | rejected (not silent overwrite) |
| Out of order | `sequence != prev+1` where seq exists | `DEGRADED`, `sequence_status = gap` |
| Unsupported sequence | provider `exposes_sequence == false` | `unsupported`, never fabricates continuity |
| Freshness | within [observed_at, expires_at) | `fresh` |
| Freshness | at >= expires_at | `stale` |
| Freshness | no observation yet | `unknown` (distinct from stale) |
| Clock anomaly | future event | rejected + anomaly flag |
| Reconnect | connection loss then recovery | new `connection_epoch`; re-subscribe required |
| Reconnect failure | max retries exceeded | `FAILED`, terminal until manual reset |
| Bounded queue | queue at `max_queue_size` | `OverflowPolicy` applied (drop/backpressure/block) |
| Slow consumer | one slow feed | isolated; other feeds unaffected |
| Shutdown | `FeedManager.shutdown()` | all workers stopped; none untracked |
| Config validation | invalid `provider` (not in Source taxonomy) | rejected at load |
| Config validation | `max_queue_size <= 0` | rejected at load |
| Config validation | `environment == "live"` | rejected (offline/demo only) |
| Notification | `FeedHealth` emitted via `NotificationIntakePort` | event accepted; no new delivery provider |
| Dashboard | `SnapshotSource`-compatible view | read-only snapshot; `Health`/`Provenance` correct |
| Data Factory | `normalize_quotes` dedup + sort | deterministic ordering |
| No fabrication | no live feed | `FeedHealth.unknown`, never `healthy` from nothing |

## 4. Performance and resource qualification

- No performance benchmarks, large historical scans, Night Backtester workloads, or stress tests while Phase 7.7 qualification runs elsewhere (assignment).
- After P7.7 qualification completes, BRAHMA may be measured for: per-observation validation latency, queue depth under bounded load, shutdown latency, memory per feed scope. Targets are not set in Stage B0.
- BRAHMA must not introduce blocking provider calls, heavy DB reads, external requests, or unbounded work into the risk admission path; it is off the admission hot path by design.

## 5. Acceptance criteria (implementation, post-approval)

1. Valid observations accepted; invalid observations rejected truthfully.
2. Duplicate/out-of-order evidence handled correctly.
3. Freshness and clock integrity (fresh/stale/unknown; future/clock-anomaly rejection).
4. Explicit sequence gaps and unsupported sequencing.
5. Correct provider/session/instrument isolation.
6. No fabricated readiness (`unknown` when no data).
7. Bounded memory and buffering (queues, scopes, dedup TTL).
8. Safe reconnect, cancellation, and shutdown (no untracked workers).
9. Slow-consumer isolation.
10. Correct configuration validation (invalid config rejected at load).
11. Compatible notification and dashboard status evidence.
12. Existing Data Factory functionality preserved (no modifications).
13. No trading authority granted.
14. No new dependency on frozen/unmerged workstreams without approval.
15. Strict typing, lint, and regression tests pass.
16. CPython 3.14.11 provenance.
17. All qualification offline.

## 6. Open decisions (owner input)

- Default values for `freshness_seconds`, `max_retries`, `max_backoff_seconds`, `max_queue_size`, `max_scopes`, `dedup_window_seconds`, `clock_tolerance_seconds`, `overflow_policy`.
- `OverflowPolicy` default per feed.
- Whether `FeedHealth` reports per-instrument or aggregate state.
- Closure calendar (expected vs unexpected market close) — deferred.
- `SyntheticFeedProvider` inclusion behind feature flag.

## 7. Integration gates

| Gate | Condition |
|------|-----------|
| G1 | Owner design approval (this document set) — current stop point |
| G2 | Implementation complete + offline tests pass |
| G3 | Cross-workstream integration review (Dashboard, Notification, RulesWatcher read-only) |
| G4 | System Launcher interface — BLOCKED on `feature/system-launcher-readiness` (07c330d) |

## 8. File inventory (design only)

| File | Status |
|------|--------|
| BRAHMA_IMPLEMENTATION_AND_QUALIFICATION_PLAN.md | new |
| src/trishul/brahma/ | not created (post-approval) |
| tests/ (brahma) | not created (post-approval) |

No existing files modified.