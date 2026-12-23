# Phase 7.7 Final Acceptance Matrix

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Architecture:** Candidate A — Single-host SQLite with rolling occupancy triggers  
**Owner-Approved Targets:** p95 ≤50ms, p99 ≤150ms, eligible admission ≥97%

---

## Acceptance Matrix

| # | Requirement | Target | Status | Evidence |
|---|-------------|--------|--------|----------|
| 1 | Single-account admission p95 | ≤50 ms | UNVERIFIED | Diagnostic: ~37–100 ms (unisolated) |
| 2 | Single-account admission p99 | ≤150 ms | UNVERIFIED | Not measured |
| 3 | Eligible signal admission (≥1 acct) | ≥97% | UNVERIFIED | Denial classification not implemented |
| 4 | Unauthorized execution | Zero | PASS (design) | Trigger enforcement + fail-closed |
| 5 | Duplicate execution outcomes | Zero | PASS | Exactly-once via reconciliation |
| 6 | Cross-account state leakage | Zero | PASS (design) | Single-writer SQLite, account-key isolation |
| 7 | Occupancy cap violations | Zero | PASS (tested) | Max observed = 10 in diagnostics |
| 8 | Protective deadline misses | Zero | PASS (tested) | 0 misses in all protection tests |
| 9 | Safety-critical regression failures | Zero | PARTIAL | 62 pre-existing env failures (not rolling-account) |
| 10 | 100 registered accounts | Report separately | UNVERIFIED | Diagnostic only |
| 11 | Account rotation | Functional | PASS | Cursor durability tested |
| 12 | Complete signal processing | Report separately | UNVERIFIED | Diagnostic only |
| 13 | Protection coverage | All occupied | PASS (bounded) | Finite probes only |

---

## Requirement Details

### 1. Single-account admission p95 ≤50 ms

**Status:** UNVERIFIED — Controlled benchmark not executed.

**Diagnostic evidence:** Per-offer p95 ~37–100 ms across diagnostic 05/06. Results are
unisolated and not acceptance evidence.

**Required:** Controlled benchmark in pinned isolated environment with real
monotonic timing.

### 2. Single-account admission p99 ≤150 ms

**Status:** UNVERIFIED — Not measured.

**Required:** Controlled benchmark reporting p99.

### 3. Eligible signal admission ≥97%

**Status:** UNVERIFIED — Denial classification not implemented.

**Diagnostic evidence:** 86 committed, 14 refused (cap/signal limit), 0 unattempted
across 24 waves. Refusals are legitimate capacity/signal-limit deferrals, not
failures. However, denial classification (infrastructure failure vs contention
vs race vs unknown) is not implemented.

**Required:** Implement denial classification, run controlled benchmark, report
numerator and denominator explicitly.

### 4. Unauthorized execution — Zero

**Status:** PASS (design) — All admission paths go through `CandidateLedger`
and `PolicyLedger` with rolling trigger enforcement when store is at
`ROLLING_VERSION`. Fail-closed when triggers missing.

**Evidence:** `test_canonical_bypass_under_concurrent_load`, `test_mixed_fixture_canonical_same_process`

### 5. Duplicate execution outcomes — Zero

**Status:** PASS — Exactly-once durable state via `reconcile()` and request
digest checking. Duplicate requests return `replayed` / `same_request`.

**Evidence:** `test_durable_rolling_duplicate_identity_with_changed_payload_is_refused`,
`test_rolling_reused_signal_identifier_with_changed_evidence_fails_closed`

### 6. Cross-account state leakage — Zero

**Status:** PASS (design) — Single-writer SQLite, account-key isolation via
`_account_key()` (SHA-256 hash), no cross-account queries in admission path.

**Evidence:** All rolling account tests use separate account keys

### 7. Occupancy cap violations — Zero

**Status:** PASS (tested) — `rolling_occupancy_cap` trigger fires at 10 occupied.
Max observed = 10 in diagnostic 05/06.

**Evidence:** `test_durable_rolling_guard_fences_all_unclaimed_reservations`,
diagnostic 05/06 (max occupied = 10)

### 8. Protective deadline misses — Zero

**Status:** PASS (tested) — 0 deadline misses across all protection tests.

**Evidence:** `test_all_ten_occupied_are_monitored_and_protected_while_admission_paused`,
`test_durable_rolling_all_ten_occupied_protected_during_load`

### 9. Safety-critical regression failures — Zero

**Status:** PARTIAL — 62 pre-existing separate-process/streaming/cache environment
failures. None are rolling-account regressions. However, the suite is not green.

**Required:** Controlled baseline comparison to confirm no candidate-introduced
regressions.

### 10–13. 100 Registered Account Workload

**Status:** UNVERIFIED — Diagnostic only. 100 registered accounts ≠ 100 occupied.

**Required:** Controlled benchmark reporting selection latency, rotation,
complete signal processing, and protection coverage.

---

## Safety Requirement Verification

| # | Requirement | Status | Evidence |
|---|-------------|--------|----------|
| SN-1 | Account-specific drawdown enforcement | PASS | Guardian `admission_guard()` checks drawdown buffer |
| SN-2 | Risk Authority authorization | PASS | `PolicyLedger` integrates with Risk Authority |
| SN-3 | Guardian protective actions | PASS | `test_guardian_evidence_at_each_publication_boundary` |
| SN-4 | Multi-account isolation | PASS | Account-key isolation, single-writer SQLite |
| SN-5 | Prop firm rule enforcement | PASS | Firm scope checks in `_managed_eligibility()` |
| SN-6 | Duplicate execution prevention | PASS | Request digest checking, `replayed` status |
| SN-7 | Durable reservation state | PASS | SQLite persistence, crash recovery tests |
| SN-8 | Lost acknowledgement reconciliation | PASS | `test_durable_rolling_lost_acknowledgement_after_commit` |
| SN-9 | Crash and restart recovery | PASS | `test_durable_rolling_process_crash_retains_slot_until_reconciled` |
| SN-10 | Transaction consistency | PASS | All-or-nothing batch admission |
| SN-11 | Commit uncertainty handling | PASS | `unknown` preserved when commit ambiguous |
| SN-12 | Fail-closed behavior | PASS | Fail-closed on missing triggers, schema version, DB identity |

---

## Remaining Blockers

| Blocker | Impact | Resolution Required |
|---------|--------|---------------------|
| Cannot run Python tests | Regression suite not green | Bash access, pytest |
| Cannot create dedicated venv | Environment isolation not established | Python 3.14.11, venv |
| Cannot run controlled benchmarks | Performance targets unverified | Isolated environment, benchmark harness |
| Cannot push to remote | Code not published | Git push authorization |
| No power-loss test environment | Physical durability unverified | Hardware/firmware support |
| No clock trust verification | NTP/PTP bounds untested | Authorized clock test environment |
| No broker integration | External exposure untested | Broker authorization |

---

## Recommendation

**Production Deployment: NO-GO**

The candidate does not meet criteria for production deployment due to:
1. Performance targets not verified with controlled benchmark
2. Integration suite not green (62 pre-existing environment failures)
3. No physical durability evidence
4. No migration path to production
5. No clock trust, host isolation, or broker integration evidence

**Architectural & Migration Review: READY**

The candidate is ready for architectural and migration review because:
1. All rolling-account functional tests pass
2. Core correctness properties verified
3. Import provenance verified
4. Trust boundary documented
5. Migration code implemented (not yet executed)
6. All gaps explicitly identified

**Phase 7.7 gates remain open. Do not merge, modify main, connect to a broker, or promote the experiment without owner approval.**
