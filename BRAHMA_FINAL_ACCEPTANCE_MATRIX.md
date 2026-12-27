# BRAHMA Final Acceptance Matrix — B6

> Historical B6 record. The current independent review, corrections and remaining gates are in [BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md](BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md). Earlier blanket PASS/completion claims are superseded by that review and its final qualification evidence.


**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

This matrix records acceptance against the Stage B0/B1–B6 implementation
acceptance criteria. All qualification is offline with deterministic synthetic
providers and disposable fixtures. No real market-data connections, MT5,
broker, demo/live orders, or historical archive access.

Stop point: independent BRAHMA offline implementation review gate. No
operational integration or production promotion authorized.

---

## 1. Acceptance criteria (implementation)

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| A1 | Valid observations accepted | PASS | `test_ingest.py` (valid tick/bar accepted); `test_observation.py` |
| A2 | Invalid observations rejected truthfully | PASS | `test_ingest.py` (FeedRejected with scope+reason); `test_observation.py` |
| A3 | Duplicate/out-of-order evidence handled correctly | PASS | `test_sequence.py` (dup=continuous, out-of-order=gap); `test_ingest.py` (conflict) |
| A4 | Freshness and clock integrity | PASS | `test_freshness.py` (fresh/stale/unknown); `test_clock.py` (backward/future/skewed/untrusted/healthy) |
| A5 | Explicit sequence gaps and unsupported sequencing | PASS | `test_sequence.py` (gap/unsupported/unknown/continuous) |
| A6 | Correct provider/session/instrument isolation | PASS | `test_readiness.py` (scope isolation); `test_feed.py` (scope-keyed queues/workers) |
| A7 | No fabricated readiness (`unknown` when no data) | PASS | `test_freshness.py` (no prior → unknown); `test_calendar.py` (calendar unknown) |
| A8 | Bounded memory and buffering | PASS | `test_queue.py` (max_entries cap); `test_readiness.py` (scope_capacity_exceeded); `test_notifications.py` (max_queue_size) |
| A9 | Safe reconnect, cancellation, shutdown (no untracked workers) | PASS | `test_feed.py` (reconnect, cancel+join, shutdown_blocked, workers() empty) |
| A10 | Slow-consumer isolation | PASS | `test_notifications.py` (slow consumer non-blocking); `test_queue.py` (per-scope queue) |
| A11 | Correct configuration validation | PASS | `test_config.py` (live rejection, bounds validation) |
| A12 | Compatible notification and dashboard status evidence | PASS | `test_notifications.py` (PublishResult); `test_integration.py` (module view/aggregate projection) |
| A13 | Existing Data Factory functionality preserved | PASS | Regression suite: 515 tests pass; no data_factory file modified |
| A14 | No trading authority granted | PASS | `test_integration.py` (no authority types in BRAHMA); `FeedHealth` has no authorization fields |
| A15 | No new dependency on frozen/unmerged workstreams without approval | PASS | No imports of SHIVA/Guardian/Risk Authority/MAM/RulesWatcher/Data Factory write path/Dashboard/Notifications/Launcher |
| A16 | Strict typing, lint, regression tests pass | PASS | ruff check clean; ruff format clean; mypy --strict clean; 677 tests pass |
| A17 | CPython 3.14.11 provenance | DEVIATION | `.python-version` declares 3.14.11; installed interpreter is 3.14.10 (no new installs permitted). 3.14.11 provenance pending. |
| A18 | All qualification offline | PASS | No `MetaTrader5` import; no network; synthetic scripts only |

---

## 2. Mandatory behavioral test cases (32 of 32)

| # | Case | Status |
|---|------|--------|
| 1 | Valid first provider sequence other than 1 | PASS |
| 2 | Feed-wide vs instrument-specific sequencing | PASS |
| 3 | Provider without source sequence | PASS |
| 4 | Local ordering not mistaken for provider continuity | PASS |
| 5 | Duplicate and conflicting identities | PASS |
| 6 | Out-of-order observations before normalization | PASS |
| 7 | Gap persistence across reconnect | PASS |
| 8 | Verified recovery after a gap | PASS |
| 9 | Late callback from a retired epoch | PASS |
| 10 | Runtime restart and old subscription rejection | PASS |
| 11 | Cross-account, provider, instrument, timeframe, basis isolation | PASS |
| 12 | Mapping changes and stale configuration evidence | PASS |
| 13 | Fresh quote becoming stale while provider silent | PASS |
| 14 | Heartbeat not refreshing price evidence | PASS |
| 15 | Clock rollback not reviving expired evidence | PASS |
| 16 | Future and malformed timestamps | PASS |
| 17 | No fabricated receipt time or source sequence | PASS |
| 18 | Unknown calendar not treated as verified market closure | PASS |
| 19 | Invalid and incomplete OHLC data | PASS |
| 20 | Account-affine valuation evidence mismatch | PASS |
| 21 | Deduplication and queue saturation | PASS |
| 22 | Observable loss and overflow | PASS |
| 23 | Bounded aggregate memory/work capacity | PASS |
| 24 | Slow consumer isolation | PASS |
| 25 | Cancellation during connect, receive, reconnect | PASS |
| 26 | Worker termination acknowledgement | PASS |
| 27 | Failed termination leaves ownership blocked | PASS |
| 28 | No active untracked workers after successful shutdown | PASS |
| 29 | Notification and dashboard consumer failure isolation | PASS |
| 30 | No unauthorized trade, reservation, or financial authority | PASS |
| 31 | No external connection from synthetic provider | PASS |
| 32 | Existing A24 and Data Factory regression preservation | PASS |

Additional bypass tests discovered during implementation:
- `test_feed.py::test_shutdown_when_already_shutdown_is_noop`
- `test_feed.py::test_reconnect_after_retries_exhausted_raises`
- `test_notifications.py::test_publisher_closed_rejects_publish`
- `test_readiness.py::test_aggregate_unsupported_scopes_not_unhealthy`

---

## 3. Test summary

| Suite | Tests | Passed | Failed | Skipped |
|-------|-------|--------|--------|---------|
| BRAHMA unit tests (`tests/unit/brahma/`) | 162 | 162 | 0 | 0 |
| Affected regressions (existing modules) | 515 | 515 | 0 | 0 |
| **Total** | **677** | **677** | **0** | **0** |

Static analysis:
- `ruff check`: all checks passed (33 files)
- `ruff format --check`: 33 files already formatted
- `mypy --strict`: Success, no issues in 18 source files

---

## 4. Corrections B-D01 through B-D12

All twelve mandatory design corrections incorporated and traceable:

| Correction | Status | Trace |
|------------|--------|-------|
| B-D01 Preserve existing A24 Brahma | PASS | No a24 file modified; bridge documented |
| B-D02 Genuine provider independence | PASS | `Observation` envelope; `DataFactoryConverter` guards |
| B-D03 Provider-specific sequence semantics | PASS | `FeedCapabilities`; `SequenceGapDetector` |
| B-D04 Complete scope and epoch identity | PASS | `ScopeKey` (12 dimensions); `WorkerIdentity` epoch binding |
| B-D05 Verified recovery after gaps | PASS | Gap evidence persists until `resynchronize()`; stale-epoch fencing |
| B-D06 Hard resource limits | PASS | `ResourceLimits`; `ResourceTracker`; `BoundedFeedQueue`; `DedupTable` cap |
| B-D07 Owned worker lifecycle | PASS | `FeedWorker` cancel/join/termination; `FeedManager.shutdown_blocked` |
| B-D08 Truthful overflow and gap policies | PASS | `gap_handling` excludes `"ignore"`; overflow evidence; `QueueFull` |
| B-D09 Typed configuration and credentials | PASS | `BRAHMACfg` frozen typed; `environment == "live"` rejected; `credential_ref` reference only |
| B-D10 Freshness and clock integrity | PASS | `FreshnessTracker`; `ClockIntegrity`; `MarketCalendar` unknown |
| B-D11 Subscription acknowledgement and readiness | PASS | `Subscription.acknowledged` distinct from observe; `FeedHealth.unknown` |
| B-D12 Authority separation | PASS | `integration.py` read-only; no downstream writes; no authority fields |

See `BRAHMA_DESIGN_CORRECTIONS_BD01_BD12.md` for full traceability.

---

## 5. Remaining operational limitations

| # | Limitation | Disposition |
|---|------------|-------------|
| L1 | CPython 3.14.11 not installed; 3.14.10 used | Deviation documented; 3.14.11 provenance pending interpreter availability |
| L2 | Market calendar deferred (state always `"unknown"`) | No fabricated closure calendar; pending approved calendar evidence |
| L3 | System Launcher integration blocked | Pending `feature/system-launcher-readiness` (`07c330d`) stable contract |
| L4 | No Phase 7.7 integrated performance claim | BRAHMA off admission hot path by design; no controlled benchmarks run |
| L5 | `SyntheticFeedProvider` not a separate module | Deterministic scripts fed to `FeedWorker` in tests only; offline-only |

---

## 6. Deliverables checklist

| Deliverable | Status |
|-------------|--------|
| `src/trishul/brahma/` (18 source files) | Complete |
| `tests/unit/brahma/` (15 test files) | Complete |
| `BRAHMA_DESIGN_CORRECTIONS_BD01_BD12.md` | Complete |
| `BRAHMA_OFFLINE_IMPLEMENTATION_REPORT.md` | Complete |
| `BRAHMA_SAFETY_AND_RECOVERY_QUALIFICATION.md` | Complete |
| `BRAHMA_CONFIGURATION_FIELD_INVENTORY.md` | Complete |
| `BRAHMA_INTEGRATION_READINESS_MATRIX.md` | Complete |
| `BRAHMA_FINAL_ACCEPTANCE_MATRIX.md` | Complete (this document) |
| Updated `HANDOFF.md` | Pending (see below) |
| Appended `docs/PROJECT_STATUS.md` entry | Pending (cp1252 encoding) |
| `TRISHUL_V2_BRAHMA_Implementation_Review.zip` + SHA-256 manifest | Pending |

---

## 7. Gate determination

**Independent BRAHMA offline implementation review gate — READY FOR OWNER REVIEW.**

All B1–B6 implementation complete. All 677 tests pass. Static analysis clean.
All 12 corrections B-D01–B-D12 incorporated. All 32 mandatory behavioral test
cases covered. No existing files modified. No push, merge, force-push, or
branch reset.

Next step: owner review of this acceptance matrix and the implementation. B7
(actual provider read-only qualification) and B8 (integrated operational
qualification) remain separately gated. No production-readiness claim and no
automatic phase promotion.
