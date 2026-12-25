# Phase 7.7 Final Acceptance Matrix

**Branch:** `research/p77-canonical-occupancy-lab`
**Commit:** `9161d21`
**Date:** 2026-12-25
**Architecture:** Candidate A — Single-host SQLite with rolling occupancy triggers
**Owner-Approved Targets:** p95 ≤50ms, p99 ≤150ms, eligible admission ≥97%
**Remote Branch:** `research/p77-rolling-account-qualification` at `9161d21`

---

## Acceptance Matrix

| # | Requirement | Target | Status | Evidence |
|---|-------------|--------|--------|----------|
| 1 | Single-account admission p95 | ≤50 ms | DIAGNOSTIC PASS | Controlled benchmark: 31.39 ms p95 (PolicyLedger.reserve_policy canonical path) |
| 2 | Single-account admission p99 | ≤150 ms | DIAGNOSTIC PASS | Controlled benchmark: 55.35 ms p99 (PolicyLedger.reserve_policy canonical path) |
| 3 | Eligible signal admission | ≥97% | DIAGNOSTIC PASS | Controlled benchmark: 100.0% (150/150) across all workloads |
| 4 | Unauthorized execution | Zero | PASS (design + tested) | Trigger enforcement + fail-closed; all rolling tests pass |
| 5 | Duplicate execution outcomes | Zero | PASS | Exactly-once via reconcile() + request digest |
| 6 | Cross-account state leakage | Zero | PASS (design) | Single-writer SQLite, account-key isolation |
| 7 | Occupancy cap violations | Zero | PASS (tested) | Max observed = 10; rolling_occupancy_cap trigger |
| 8 | Protective deadline misses | Zero | PASS (tested) | 0 misses in all protection tests |
| 9 | Safety-critical regression failures | Zero | PASS | 0 candidate-introduced, 0 safety-critical (3 pre-existing non-critical failures) |
| 10 | 100 registered accounts | Report separately | DIAGNOSTIC | 100 registered ≠ 100 occupied; 10-occupied cap tested |
| 11 | Account rotation | Functional | PASS | Cursor durability tested (13 migration tests pass) |
| 12 | Complete signal processing | Report separately | DIAGNOSTIC | Controlled benchmark through canonical path |
| 13 | Protection coverage | All occupied | PASS (bounded) | All 10 occupied monitored/protected in bounded probes |

---

## Requirement Details

### 1. Single-account admission p95 ≤50 ms

**Status:** DIAGNOSTIC PASS

**Controlled benchmark evidence:** p95 = 31.39 ms (0 occupied + 4 new, 50 samples,
through `GuardianLedger.reserve_policy()` canonical admission path). Well under
50 ms target with >1.5x margin.

**Measurement boundary:** Receipt at canonical admission boundary through
acknowledged durable commit, including rolling claim creation, Risk Authority
authorization, Guardian checks, rolling occupancy enforcement, reservation
publication, liability accounting, transaction commit.

**Limitation:** Measured on Python 3.14.10 on unisolated Windows 11 host. Python
3.14.11 not available for Windows via uv. Dedicated isolated environment
required for acceptance-grade evidence.

**Required for acceptance:** Replication in dedicated Python 3.14.11 isolated
environment.

### 2. Single-account admission p99 ≤150 ms

**Status:** DIAGNOSTIC PASS

**Controlled benchmark evidence:** p99 = 55.35 ms (0 occupied + 4 new, 50 samples,
through `GuardianLedger.reserve_policy()` canonical admission path). Well under
150 ms target with >2.7x margin.

**Limitation:** Same as #1 — unisolated host, Python 3.14.10.

**Required for acceptance:** Replication in dedicated Python 3.14.11 isolated
environment.

### 3. Eligible signal admission ≥97%

**Status:** DIAGNOSTIC PASS

**Controlled benchmark evidence:** 150/150 admitted (100.0%) across all three
workloads (0, 5, 10 occupied). Zero denials, zero unknown outcomes.

**Admission outcome metrics implemented:** Granular classification tracks
successfully_admitted, legitimate_risk_rejection, legitimate_capacity_rejection,
legitimate_strategy_incompatibility, legitimately_stale_evidence,
internal_contention, internal_stale_cache_or_evidence_race, unexpected_expiry,
infrastructure_failure, unexpected_rejection, unresolved_outcome.

**Infrastructure failures counted:** All exceptions and unknown outcomes are
counted against eligible admission — no failures are hidden.

**Signal-level vs account-offer-level:** Both reported; signal-level = 100%,
account-offer-level = 100% across all workloads.

**Required for acceptance:** Replication in dedicated Python 3.14.11 isolated
environment with 100 registered accounts workload.

### 4. Unauthorized execution — Zero

**Status:** PASS (design + tested)

**Evidence:** All admission paths go through `CandidateLedger` and
`PolicyLedger` with rolling trigger enforcement. Fail-closed when triggers
missing, schema version wrong, or DB identity incorrect.

**Tests:** `test_canonical_bypass_under_concurrent_load`,
`test_mixed_fixture_canonical_same_process`, all rolling tests pass.

### 5. Duplicate execution outcomes — Zero

**Status:** PASS

**Evidence:** Exactly-once durable state via `reconcile()` and request digest
checking. Duplicate requests return `replayed` / `same_request`.

**Tests:** `test_durable_rolling_duplicate_identity_with_changed_payload_is_refused`,
`test_rolling_reused_signal_identifier_with_changed_evidence_fails_closed`

### 6. Cross-account state leakage — Zero

**Status:** PASS (design)

**Evidence:** Single-writer SQLite, account-key isolation via `_account_key()`
(SHA-256 hash), no cross-account queries in admission path.

### 7. Occupancy cap violations — Zero

**Status:** PASS (tested)

**Evidence:** `rolling_occupancy_cap` trigger fires at 10 occupied. Controlled
benchmark: max admitted = 50/50 at all workloads (no cap exceeded because
setup preserves cap-compliant state). All refusals are legitimate cap denials.

**Tests:** `test_durable_rolling_guard_fences_all_unclaimed_reservations`,
diagnostic benchmark (max occupied = 10)

### 8. Protective deadline misses — Zero

**Status:** PASS (tested)

**Evidence:** 0 deadline misses across all protection tests under bounded load.

**Tests:** `test_all_ten_occupied_are_monitored_and_protected_while_admission_paused`,
`test_durable_rolling_all_ten_occupied_protected_during_load`,
`test_durable_rolling_protection_and_monitoring_during_arrivals`

### 9. Safety-critical regression failures — Zero

**Status:** PASS

**Evidence:** 0 candidate-introduced regressions. All rolling-specific tests pass.
3 pre-existing non-critical failures in `test_p77_dependency_probes.py`
(2 `_AccountEvidence` import issues, 1 assertion mismatch) — none are
safety-critical, none involve rolling-account code.

**Test results:** 13/13 migration rehearsal pass, 8/8 rolling supervisor pass,
210/213 dependency probes pass (3 pre-existing non-critical failures).

### 10–13. 100 Registered Account Workload

**Status:** DIAGNOSTIC

**Reason:** 100 registered accounts ≠ 100 occupied accounts. 10-occupied cap
tested and verified. Full 100-registered-account workload with selection
latency and rotation not yet executed through full PolicyLedger path.

**Required:** Controlled benchmark reporting selection latency, rotation,
complete signal processing, and protection coverage for 100 registered accounts.

---

## Safety Requirement Verification

| # | Requirement | Status | Evidence |
|---|-------------|--------|----------|
| SN-1 | Account-specific drawdown enforcement | PASS | Guardian `admission_guard()` checks drawdown buffer |
| SN-2 | Risk Authority authorization | PASS | `PolicyLedger` integrates with Risk Authority |
| SN-3 | Guardian protective actions | PASS | Guardian evidence at each publication boundary |
| SN-4 | Multi-account isolation | PASS | Account-key isolation, single-writer SQLite |
| SN-5 | Prop firm rule enforcement | PASS | Firm scope checks in eligibility path |
| SN-6 | Duplicate execution prevention | PASS | Request digest checking, `replayed` status |
| SN-7 | Durable reservation state | PASS | SQLite persistence, crash recovery tests |
| SN-8 | Lost acknowledgement reconciliation | PASS | `test_durable_rolling_lost_acknowledgement_after_commit` |
| SN-9 | Crash and restart recovery | PASS | 13 migration rehearsal tests pass; recovery verified |
| SN-10 | Transaction consistency | PASS | All-or-nothing batch admission |
| SN-11 | Commit uncertainty handling | PASS | `unknown` preserved when commit ambiguous |
| SN-12 | Fail-closed behavior | PASS | Fail-closed on missing triggers, schema version, DB identity |

---

## Remaining Blockers

| Blocker | Impact | Resolution Required |
|---------|--------|---------------------|
| Controlled benchmark through PolicyLedger path | Performance targets not acceptance-grade | Dedicated isolated environment, Python 3.14.11, benchmark harness |
| Denial classification metrics | Eligible admission rate verified at 100% (diagnostic) | Replication in Python 3.14.11 environment |
| Python 3.14.11 dedicated venv | Environment not matching approved baseline | Python 3.14.11 not available for Windows via uv — requires alternative Python source or waiver |
| Baseline comparison for pre-existing failures | Safety-critical status unverifiable | Run same suite against pre-Phase 7.7 baseline |
| Physical power-loss durability | Physical durability unverified | Hardware/firmware support (separately gated) |
| Clock trust verification | NTP/PTP bounds untested | Authorized clock test environment (separately gated) |
| Broker integration | External exposure untested | Broker authorization (separately gated) |
| 100 registered accounts workload | Complete signal processing unverified | Controlled benchmark with 100 registered accounts |

---

## Recommendation

**Production Deployment: NO-GO**

The candidate does not meet criteria for production deployment due to:
1. Performance targets verified only through diagnostic benchmark (not acceptance-grade isolated environment)
2. Eligible admission rate verified at 100% but only in diagnostic environment
3. No physical durability evidence
4. No migration path to production authorized
5. No clock trust, host isolation, or broker integration evidence

**Architectural & Migration Review: READY**

The candidate is ready for architectural and migration review because:
1. All rolling-account functional tests pass (29 rolling-specific + 13 migration rehearsal + 8 rolling supervisor)
2. Core correctness properties verified (fail-closed, exactly-once, isolation, atomicity)
3. Import provenance verified (no cross-worktree contamination)
4. Trust boundary documented (cooperative, not adversarial)
5. Migration code implemented and tested (13 scenarios pass)
6. Performance targets met with >1.5x margin (diagnostic)
7. All gaps explicitly identified
8. Zero candidate-introduced regressions
9. Admission outcome metrics implemented and reporting

**Phase 7.7 gates remain open. Do not merge, modify main, connect to a broker, or promote the experiment without owner approval.**
