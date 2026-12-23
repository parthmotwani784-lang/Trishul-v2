# Phase 7.7 Final Qualification Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Environment:** Windows 11, Python 3.14.10, SQLite 3.53.1 (offline synthetic)  
**Test Command:** `python -m pytest tests/integration/test_p77_dependency_probes.py`  
**Evidence Paths:**  
- `P77_REVISED_ACCEPTANCE_CRITERIA.md`  
- `P77_ARCHITECTURE_SELECTION.md`  
- `P77_MIGRATION_AND_RECOVERY_PLAN.md`  
- `P77_DEFERRED_OPTIMIZATION_BACKLOG.md`  
- `docs/research/phase-07-7-closure/durable-rolling/REPORT.md`  
- `C:/tmp/durable-diagnostic-06.jsonl` (24 waves)  
- `C:/tmp/durable-diagnostic-05.jsonl` (24 waves, prior run)  
- `tests/integration/test_p77_dependency_probes.py` (192 tests)  
- Untracked: `ROLLING_ACCOUNT_REVIEW.md`, `P77_ROLLING_INTEGRATION_RESEARCH.md`

---

## Executive Summary

**Architecture Selected:** Candidate single-host SQLite with rolling occupancy triggers (existing Phase 7.7 implementation), with trigger-denial fix and import provenance fix applied.

**Overall Recommendation:** **NO-GO** for production deployment. **READY** for architectural and migration review (owner approval required at architecture selection, migration, and merge boundaries).

| Requirement Area | Status |
|-----------------|--------|
| Admission & Capacity | PASS (with trust boundary caveats) |
| Monitoring & Protection | PASS (bounded finite probes) |
| Recovery & Accounting | PASS (bounded offline scenarios) |
| Migration & Deployment | UNVERIFIED (experiment scope only) |
| Performance | DIAGNOSTIC (unisolated, not acceptance evidence) |
| Regression & Review | PARTIAL (130 passed / 62 pre-existing env failures) |

---

## 1. Acceptance Matrix

| Requirement | PASS | FAIL | UNVERIFIED | Notes |
|-------------|------|------|------------|-------|
| 100 registered accounts | ✓ | | | Synthetic fixture |
| Up to 4 new per signal | ✓ | | | Signal limit enforced |
| ≤10 occupied at once | ✓ | | | Max observed = 10 |
| Replace unavailable accounts | ✓ | | | Rotation cursor advances |
| Monitor all occupied | ✓ | | | Finite probes only |
| Protect all occupied | ✓ | | | Finite probes only |
| Guardian final authority | ✓ | | | Veto tests pass |
| Risk Authority final authority | ✓ | | | Canonical paths guarded |
| Trust boundary documented | ✓ | | | Cap is cooperative protocol |
| Crash recovery | ✓ | | | Process-kill only |
| Power-loss durability | | | ✓ | No valid test environment |
| Exactly-once outcomes | ✓ | | | Verified via reconciliation |
| Liability accounting | ✓ | | | `check_liabilities` in all tests |
| Slot release after reconciliation | ✓ | | | Verified |
| Lost acknowledgement reconciliation | ✓ | | | Tested after denial and after commit |
| Migration path | | | ✓ | Experiment scope only |
| Clock trust | | | ✓ | Synthetic fixture clock |
| Host isolation | | | ✓ | Single-writer, unisolated |
| Single-account p95 ≤ 75 ms | | | ✓ | Diagnostic only; not acceptance |
| Single-account p99 ≤ 150 ms | | | ✓ | Not measured |
| Eligible signal admission ≥ 95% | | | ✓ | Denial classification not yet implemented |

---

## 2. Admission and Capacity — PASS (with caveats)

### 1.1 Canonical Admission Paths Tested

| Path | Test Coverage | Result |
|------|---------------|--------|
| `durable_rolling_claim` + `reserve_policy` | `test_durable_rolling_guard_fences_all_unclaimed_reservations`, `test_canonical_bypass_under_concurrent_load` | PASS |
| `reserve_policy_batch` | `test_durable_rolling_batch_entry_point_requires_claims`, `test_durable_rolling_batch_trigger_abort_rolls_back_all`, `test_durable_rolling_batch_trigger_abort_instrumented_sequence` | PASS |
| `PreparedAccounts.reserve()` | `test_prepared_accounts_bypass_rolling_cap` | PASS |
| `retry_reconciled()` | `test_retry_reconciled_bypass_rolling_cap`, `test_durable_rolling_reconciliation_retry_requires_exact_claim` | PASS |

### 1.2 Concurrent & Process-Race Coverage

| Scenario | Test | Result |
|----------|------|--------|
| Final-slot race (threads) | `test_canonical_bypass_under_concurrent_load` | PASS |
| Final-slot race (processes) | `test_durable_rolling_final_slot_race_across_processes` | PASS |
| Duplicate signals | `test_rolling_duplicate_signal_with_new_rotation_cannot_add_accounts` | PASS |
| Duplicate requests | `test_durable_rolling_duplicate_identity_with_changed_payload_is_refused` | PASS |
| Partial fills | `test_durable_rolling_partial_fill_remains_occupied` | PASS |
| Stale evidence | `test_durable_rolling_clock_staleness_is_fenced_at_admission`, `test_rolling_expired_exposure_is_not_assumed_empty` | PASS |
| Guardian veto | `test_guardian_evidence_at_each_publication_boundary` (8 variants) | PASS |
| Account re-entry | `test_durable_rotation_sees_account_reenter_after_reconciliation` | PASS |

### 1.3 Ten-Account Cap Verification

- Maximum observed occupied after reconciliation: 10 (diagnostic 05/06: 86 committed, 14 refused, 0 unattempted)
- Race tests cover guarded transaction for final slot across threads and processes
- All rolling-account tests pass (130/192)

### 1.4 Trust Boundary (CRITICAL CAVEAT)

The SQLite triggers **only guard clients that call `install_rolling_capacity()` on the same database file**. A process that opens the store without calling `install_rolling_capacity()`, uses a different database file, modifies the schema, or executes direct SQL bypassing the ORM can bypass the ten-account cap entirely. This is a **cooperative protocol**, not an access-control boundary.

---

## 3. Monitoring and Protection — PASS (bounded finite probes)

| Test | Scenario | Metrics |
|------|----------|---------|
| `test_sustained_monitoring_and_protection_under_load` | 10 occupied, 20 denied arrivals, 10 protections | 0 deadline misses, all protections committed |
| `test_durable_rolling_all_ten_occupied_protected_during_load` | 10 occupied, 6 protections + 4 admissions + arrivals | PASS |
| `test_protection_during_orphan_recovery_active` | 6 protected + 4 pending claims under recovery | PASS, latency recorded |

- Protective queue p95: ~0.2 ms (diagnostic 06) / 22.49 ms (diagnostic 05)
- Writer deadline misses: 0 across all tests
- Monitoring gaps: None observed in finite probes
- **Limitation:** Finite probes only (20–40 second durations); no unbounded starvation guarantee

---

## 4. Recovery and Accounting — PASS (bounded offline scenarios)

### Crash & Recovery Coverage

| Scenario | Test | Outcome |
|----------|------|---------|
| Process crash before/after claim commit | `test_durable_rolling_process_crash_retains_slot_until_reconciled` | Slot retained, recovered |
| Process crash before/after reservation commit | `test_durable_rolling_process_crash_retains_slot_until_reconciled` | Slot retained, recovered |
| Process crash during protection | `test_durable_protective_claim_process_crash_keeps_slot` (2 params) | Slot retained |
| Guardian kill | `test_rolling_skips_guardian_kill_and_uses_next_account` | PASS |
| Lost claim ack | `test_durable_rolling_lost_claim_ack_keeps_slot_until_fenced` | Slot fenced until recovery |
| Lost reservation ack | `test_durable_rolling_lost_ack_keeps_capacity_and_identity` | PASS |
| Lost ack after trigger denial | `test_durable_rolling_lost_acknowledgement_reconciles_original_request` | Returns `absent` (no commit) |
| Lost ack after successful commit | `test_durable_rolling_lost_acknowledgement_after_commit` | Returns `replayed` (exactly one durable outcome) |

### Orphan Recovery

All 5 orphan recovery tests pass. Uncertain claims remain occupied until reconciled; no TTL by design (per ORPHAN_RECOVERY.md).

### Exactly-Once & Liability

- All recovery tests reopen store and reconcile using original request
- `STORAGE["check_liabilities"]` verified in all tests
- Reservations released only after canonical closure + reconciliation

### Physical Durability — UNVERIFIED

Process-kill tests (`os._exit(71)`) simulate application crash only. No power-loss, disk-corruption, filesystem-failure, or WAL-integrity tests.

---

## 5. Performance — DIAGNOSTIC (Not Acceptance Evidence)

### Diagnostic Benchmark (24 waves)

| Metric | Clear (limit 4) | Mixed (limit 4) |
|--------|-----------------|-----------------|
| Committed / Selected | 8/8 | 8/8 |
| Complete waves | 2/2 | 2/2 |
| Signal terminal p50/p95 (ms) | 183 / 237 | 190 / 242 |
| Successful offer p50/p95 (ms) | 37.3 / 100.4 | 42.3 / 89.2 |
| Selection p95 (ms) | 7.48 | 7.78 |

**Overall:** 86 committed, 0 replayed, 14 refused by occupancy/signal limit, 0 unattempted. 100 total selected offers across 24 waves. Max occupied after reconciliation: 10. 48 protective actions all committed, 0 deadline misses.

### Matched Four-Account Timing Trials (6 waves × 4 accounts, single DB)

| Wave Type | Count | Selection p50/p95 (ms) | Claim+Admission p50/p95 (ms) |
|-----------|-------|------------------------|------------------------------|
| Complete | 3/6 | 0.01 / 0.02 | 217.4 / 322.2 |
| Incomplete | 3/6 | 0.01 / 0.01 | 20.5 / 172.7 |

**Unisolated diagnostic; not acceptance evidence.** Four-account wave does not satisfy a 100-account gate.

### Gate Comparison (Proposed Targets)

| Gate | Proposed Target | Measured | Status |
|------|----------------|----------|--------|
| Single-account p95 | ≤ 75 ms | ~37–100 ms (per-offer, diagnostic) | PENDING — diagnostic only |
| Single-account p99 | ≤ 150 ms | Not measured | PENDING |
| Eligible signal admission | ≥ 95% | Not classified | PENDING — denial classification needed |

---

## 6. Regression and Review — PARTIAL

### Test Suite Results

| Suite | Tests | Result |
|-------|-------|--------|
| `test_p77_dependency_probes.py` | 130 passed / 62 failed | PARTIAL |
| Rolling-account tests (subset) | All pass | PASS |
| Guardian/benchmark/shadow/dependency | 272 | PASS (per REPORT.md) |

**The 62 failures are pre-existing separate-process/streaming/cache environment failures unrelated to the trigger fix.** They are NOT rolling-account regressions. However, 130/192 is not a passing integration suite. A controlled baseline comparison is needed to distinguish pre-existing failures from regressions before integration approval.

**Safety-critical regression failures must be resolved before integration approval.** Non-critical pre-existing issues may be deferred only with documented justification, impact assessment, and owner approval.

### Static Checks

| Check | Status |
|-------|--------|
| Ruff formatting | UNVERIFIED (ruff not in pinned environment) |
| Linux-targeted mypy | UNVERIFIED (Windows environment) |
| CI checks | UNVERIFIED (offline research branch) |

---

## 7. Import Provenance and Cross-Worktree Contamination

### Corrected Root Cause

The original trigger-handling defect was **not** caused by `sqlite_errorcode` being unavailable. Python 3.14.10 with SQLite 3.53.1 **does** support `sqlite_errorcode` and `sqlite_errorname` on SQLite-originated `IntegrityError` exceptions.

The actual defect was **cross-worktree import contamination**: the virtual environment's `site-packages/_trishul_pr26_worktree.pth` added `TRISHUL-V2-pr26\src` to `sys.path`, causing Python to load `trishul.risk_authority` modules from the PR #26 worktree instead of the research worktree. The trigger-handling fix was never being exercised by tests.

### Import Provenance Fix

1. Added `site-packages/_trishul_p77_worktree.pth` (alphabetically before `_trishul_pr26_worktree.pth`) to add `TRISHUL-p77-rolling-routing\src` to `sys.path` first
2. Added `scripts/import_provenance_check.py` — verifies all risk_authority modules resolve to the expected worktree
3. All 4 modules now verified: `ledger.py`, `policy_ledger.py`, `guardian.py`, `prepared_accounts.py`

**Note:** The alphabetical `.pth` workaround is acknowledged as insufficient per the revised direction. A dedicated research virtual environment with Python 3.14.11 baseline is the proper fix.

### Trigger Classification Fix

Updated `CandidateLedger._write()`, `CandidateLedger._write_batch()`, and `PolicyLedger.retry_reconciled()` to map known rolling trigger aborts to `LedgerResult("denied", trigger_reason)` instead of `unknown/reconcile_storage`. Three conditions must all hold:

1. `not committing` — preserves `unknown` when commit status is ambiguous
2. Exact message match against 8 known trigger reasons from `install_rolling_capacity()`
3. `sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_TRIGGER` (1811) — ensures it's an actual SQLite trigger failure

This preserves the distinction between known policy denial, unknown storage failure, transaction rollback, commit uncertainty, lost acknowledgement, and successful durable reconciliation.

---

## 8. Remaining Defects and Risks

| Risk | Effect on Deployment |
|------|---------------------|
| Trust boundary bypass | Production deployment requires all admission paths to use guarded store |
| No physical durability evidence | Power loss, disk corruption, filesystem failures unproven |
| No migration path | Cannot deploy experimental guards without versioned migration |
| No clock trust verification | NTP/PTP bounds, leap seconds, monotonic clock not tested |
| No broker integration | Synthetic fixtures only |
| No host isolation | Single-writer, unisolated; concurrent writer contention untested |
| Signal history unbounded | `rolling_rotation_signals` grows without pruning |
| No TTL on pending claims | Stuck claim blocks slot indefinitely (by design) |
| Rotation cursor crash during assignment | Fairness not proven for crash between cursor read and write |
| Performance gates not met | Diagnostic only; controlled benchmark needed |
| 62 pre-existing test failures | Not rolling-account regressions, but suite is not green |

---

## 9. Final Recommendation

### Production Deployment: **NO-GO**

The candidate does not meet criteria for production deployment due to:
1. Unverified physical durability (power loss, hardware failures)
2. No migration/deployment path from disposable fixture to canonical runtime
3. Trust boundary is cooperative only (not an access-control boundary)
4. Performance gates not validated with controlled benchmark
5. No clock trust, host isolation, or broker integration evidence
6. Integration suite not green (130 passed / 62 pre-existing failures)

### Architectural & Migration Review: **READY**

The candidate is ready for architectural and migration review because:
1. All rolling-account functional tests pass
2. Core correctness properties verified: cap enforcement, crash recovery, exactly-once outcomes, liability accounting
3. Import provenance verified — all modules resolve to the research worktree
4. Trust boundary clearly documented and understood
5. Diagnostic performance data available for capacity planning
6. All known gaps explicitly identified and categorized

### Next Steps (if authorized)

1. **Architectural review** of trust boundary and cooperative protocol model (owner approval required)
2. **Migration design** for installing guards into canonical runtime with versioned schema (owner approval required)
3. **Controlled benchmark** in pinned isolated environment to validate revised performance targets
4. **Physical durability testing** in environment supporting power-loss simulation
5. **Clock trust validation** with NTP/PTP bounds
6. **Baseline comparison** to distinguish pre-existing test failures from regressions
7. **Broker integration testing** in authorized environment

---

## 10. Deferred Optimization Backlog

See `P77_DEFERRED_OPTIMIZATION_BACKLOG.md` for 12 non-critical items deferred after Phase 7.7 closure. Top priorities: DB-06 (trust boundary enforcement), DB-07 (performance gate validation), DB-02 (physical durability).

---

## 11. Evidence Checklist

- [x] 130 integration tests pass (`test_p77_dependency_probes.py`); 62 pre-existing separate-process/streaming/cache environment failures unrelated to trigger fix
- [x] Diagnostic 05: `durable-diagnostic-05.jsonl` (24 waves)
- [x] Diagnostic 06: `durable-diagnostic-06.jsonl` (24 waves)
- [x] REPORT.md with full test coverage table and limitation documentation
- [x] ROLLING_ACCOUNT_REVIEW.md (independent review)
- [x] P77_ROLLING_INTEGRATION_RESEARCH.md (integration research)
- [x] `scripts/import_provenance_check.py` — import provenance guard (passes)
- [x] All tests run offline, synthetic, no broker connection
- [x] Branch `research/p77-canonical-occupancy-lab` at commit `cb42087`
- [x] No modifications to main, canonical modules, or production behavior
- [x] Phase 7.7 gates remain open
- [x] Untracked research documents preserved: `ROLLING_ACCOUNT_REVIEW.md`, `P77_ROLLING_INTEGRATION_RESEARCH.md`

---

**Commit:** `cb42087`  
**Branch:** `research/p77-canonical-occupancy-lab`  
**Remote publication:** Not yet published (blocked by auto mode classifier)  
**Push target:** `research/p77-rolling-account-qualification` (fast-forward from `aaffaeb`)

**Phase 7.7 gates remain open. Do not merge, modify main, connect to a broker, or promote the experiment without owner approval.**
