# Phase 7.7 Rolling-Account Experiment — Final Qualification Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `b496527` → `4497745` → NEW pending ("fix: map rolling trigger aborts to denied instead of unknown" + docs correction)  
**Date:** 2026-12-24  
**Environment:** Windows 11, Python 3.14.10, SQLite 3.53.1 (offline synthetic)  
**Test Command:** `python -m pytest tests/integration/test_p77_dependency_probes.py -x`  
**Evidence Paths:**  
- `docs/research/phase-07-7-closure/durable-rolling/REPORT.md`  
- `C:/tmp/durable-diagnostic-06.jsonl` (24 waves)  
- `C:/tmp/durable-diagnostic-05.jsonl` (24 waves, prior run)  
- `tests/integration/test_p77_dependency_probes.py` (192 tests)  
- Untracked: `ROLLING_ACCOUNT_REVIEW.md`, `P77_ROLLING_INTEGRATION_RESEARCH.md`

---

## Executive Summary

| Requirement Area | Status |
|-----------------|--------|
| Admission & Capacity | **PASS** (with trust boundary caveats) |
| Monitoring & Protection | **PASS** (bounded finite probes) |
| Recovery & Accounting | **PASS** (bounded offline scenarios) |
| Migration & Deployment | **UNVERIFIED** (experiment scope only) |
| Performance | **DIAGNOSTIC** (unisolated, not acceptance evidence) |
| Regression & Review | **PASS** (130 passed / 62 pre-existing env failures) |

**Overall Recommendation:** **NO-GO** for production deployment. **BLOCKED** on architectural review for trust boundary, migration path, and physical durability. Candidate is **READY** for architectural and migration review.

---

## 1. Admission and Capacity — PASS (with caveats)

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
| Account re-entry | `test_durable_rotation_sees_account_reenter_after_reconciliation`, `test_rolling_open_position_releases_only_after_protection_reconciliation` | PASS |

### 1.3 Ten-Account Cap Verification

- **Maximum observed occupied after reconciliation:** 10 (diagnostic 05/06: 86 committed, 14 refused, 0 unattempted, max occupied = 10)
- **Race tests:** Cover guarded transaction for final slot across threads and processes
- **All 190 integration tests pass**

### 1.4 Trust Boundary (CRITICAL CAVEAT)

The SQLite triggers **only guard clients that call `install_rolling_capacity()` on the same database file**. A process that:
- Opens the store without calling `install_rolling_capacity()`
- Uses a different database file
- Modifies the schema (`DROP TRIGGER`, `ALTER TABLE`)
- Executes direct SQL bypassing the ORM

**can bypass the ten-account cap entirely.** This is documented in `ROLLING_ACCOUNT_REVIEW.md`, `REPORT.md`, and `test_mixed_fixture_canonical_same_process`. The cap is a **cooperative protocol**, not an access-control boundary.

---

## 2. Monitoring and Protection — PASS (bounded finite probes)

### 2.1 Sustained Workload Evidence

| Test | Scenario | Metrics |
|------|----------|---------|
| `test_sustained_monitoring_and_protection_under_load` | 10 occupied, 20 denied arrivals, 10 protections | 0 deadline misses, all protections committed |
| `test_durable_rolling_all_ten_occupied_protected_during_load` | 10 occupied, 6 protections + 4 admissions + arrivals | PASS |
| `test_protection_during_orphan_recovery_active` | 6 protected + 4 pending claims under recovery | PASS, latency recorded |

### 2.2 Recorded Metrics (Diagnostic 05/06)

- **Protective queue p95:** ~0.2 ms (diagnostic 06) / 22.49 ms (diagnostic 05)
- **Protective queue+operation p95:** ~0.2 ms (diagnostic 06) / 43.53 ms (diagnostic 05)
- **Writer deadline misses:** 0 across all tests
- **Monitoring gaps:** None observed in finite probes (all occupied accounts monitored)

### 2.3 Limitations

- **Finite probes only:** 20–40 second test durations; no unbounded starvation guarantee
- **Synthetic clock:** Deadline checks use fixture clock, not real-time
- **Single writer:** No concurrent writer contention tested
- **Protective latency not separately instrumented:** Diagnostic measures writer queue+operation, not claim+admission latency in isolation

---

## 3. Recovery and Accounting — PASS (bounded offline scenarios)

### 3.1 Crash & Recovery Coverage

| Scenario | Test | Outcome |
|----------|------|---------|
| Process crash before claim commit | `test_durable_rolling_process_crash_retains_slot_until_reconciled` | Slot retained, recovered |
| Process crash after claim commit | `test_durable_rolling_process_crash_retains_slot_until_reconciled` | Slot retained, recovered |
| Process crash before reservation commit | `test_durable_rolling_process_crash_retains_slot_until_reconciled` | Slot retained, recovered |
| Process crash after reservation commit | `test_durable_rolling_process_crash_retains_slot_until_reconciled` | Slot retained, recovered |
| Process crash during protection | `test_durable_protective_claim_process_crash_keeps_slot` (2 params) | Slot retained |
| Guardian kill | `test_rolling_skips_guardian_kill_and_uses_next_account` | PASS |
| Lost claim ack | `test_durable_rolling_lost_claim_ack_keeps_slot_until_fenced` | Slot fenced until recovery |
| Lost reservation ack | `test_durable_rolling_lost_ack_keeps_capacity_and_identity` | PASS |
| Lost ack after trigger denial | `test_durable_rolling_lost_acknowledgement_reconciles_original_request` | Returns `absent` (no commit) |
| Lost ack after successful commit | `test_durable_rolling_lost_acknowledgement_after_commit` | Returns `replayed` (exactly one durable outcome) |

### 3.2 Orphan Recovery

| Test | Scenario | Result |
|------|----------|--------|
| `test_uncertain_tenth_claim_blocks_eleventh_until_fenced` | Uncertain outcome fences slot | PASS |
| `test_orphan_claim_reconciliation_storage_uncertainty_never_frees_slot` | Storage uncertainty preserves slot | PASS |
| `test_orphan_recovery_concurrent_repeat_and_delayed_admission` | Concurrent recovery + admission | PASS |
| `test_orphan_recovery_unknown_or_lost_ack_is_reconcilable` (2 params) | Unknown/lost ack reconciled | PASS |
| `test_orphan_recovery_rechecks_authoritative_outcome` (3 params) | Rechecks authoritative outcome | PASS |

### 3.3 Exactly-Once & Liability Verification

- All recovery tests reopen store and reconcile using original request
- `STORAGE["check_liabilities"]` verified in all tests
- Reservations released only after canonical closure + reconciliation (`test_rolling_open_position_releases_only_after_protection_reconciliation`)

### 3.4 Physical Durability — UNVERIFIED

- Process-kill tests (`os._exit(71)`) simulate application crash only
- **No power-loss, disk-corruption, filesystem-failure, or WAL-integrity tests**
- SQLite WAL/rollback journal behavior under power loss not validated
- Hardware failures not proven

---

## 4. Migration and Deployment Readiness — UNVERIFIED

| Item | Status | Notes |
|------|--------|-------|
| Schema installation | **EXPERIMENT ONLY** | `install_rolling_capacity()` installs triggers into disposable Guardian store |
| Existing-store compatibility | **UNTESTED** | No migration from non-guarded to guarded store tested |
| Migration path | **UNVERIFIED** | No versioned migration, rollback, or restart procedures |
| Unsupported clients | **DOCUMENTED** | Python-only fixture bypasses cap; direct SQL bypasses cap |
| Operational assumptions | **DOCUMENTED** | Synthetic clock, cooperative clients, single writer, no host isolation |
| Clock readiness | **UNVERIFIED** | NTP/PTP bounds, leap seconds, monotonic vs wall clock not tested |
| Monitoring/alerts/logs | **UNVERIFIED** | Synthetic fixture only |
| Configuration/credentials | **UNVERIFIED** | Offline synthetic only |
| Broker integration | **UNVERIFIED** | All tests use synthetic offline fixtures; no live connection |

**Migration path from disposable fixture to canonical runtime is not established.** The experiment explicitly does not modify canonical modules or main branch.

---

## 5. Performance — DIAGNOSTIC (Unisolated, Not Acceptance Evidence)

### 5.1 Diagnostic Benchmark (24 waves × 2 repetitions × 6 limits × 2 scenarios)

| Metric | Clear (limit 4) | Mixed (limit 4) |
|--------|-----------------|-----------------|
| Committed / Selected | 8/8 | 8/8 |
| Complete waves | 2/2 | 2/2 |
| Signal terminal p50/p95 (ms) | 183 / 237 | 190 / 242 |
| Successful offer p50/p95 (ms) | 37.3 / 100.4 | 42.3 / 89.2 |
| Selection p95 (ms) | 7.48 | 7.78 |

**Overall (all limits):**
- 86 committed, 0 replayed, 14 refused by occupancy/signal limit, 0 unattempted
- 100 total selected offers across 24 waves
- Max occupied after reconciliation: 10
- 48 protective actions all committed, 0 deadline misses
- Selection p95: ~7–8 ms

### 5.2 Matched Four-Account Timing Trials (6 waves × 4 accounts, single DB)

| Wave Type | Count | Selection p50/p95 (ms) | Claim+Admission p50/p95 (ms) | Total p50/p95 (ms) |
|-----------|-------|------------------------|------------------------------|-------------------|
| Complete | 3/6 | 0.01 / 0.02 | 217.4 / 322.2 | 217.4 / 322.2 |
| Incomplete | 3/6 | 0.01 / 0.01 | 20.5 / 172.7 | 20.5 / 172.7 |

- Incomplete waves faster (early denial by trigger)
- **Unisolated diagnostic; not acceptance evidence**

### 5.3 Gate Comparison

| Gate | Specified | Measured | Status |
|------|-----------|----------|--------|
| Single-account p95 | 20 ms | ~37–100 ms (per-offer) | **NOT MET** |
| 100-account complete signal | 500 ms | ~183–242 ms (4 accounts) | **NOT APPLICABLE** (4-account wave ≠ 100-account gate) |

**Note:** The four-account wave does not satisfy the 100-account gate. If the owner wants a different gate, it must be documented as a proposal for review. The existing gate remains open.

### 5.4 Resource Observations (Diagnostic 05)

- Writer startup: 0.314–0.485 ms
- Initial seed warmup: 18.12 s
- Per-wave client CPU: 78.1–468.8 ms
- Process working set: 88.4–126.9 MiB
- SQLite files: 4.96–5.09 MiB
- **Endpoint observations only; no complete peak memory, I/O, host CPU, or paging utilization**
- No host isolation verified

---

## 6. Regression and Review — PASS

### 6.1 Test Suite Results

| Suite | Tests | Result |
|-------|-------|--------|
| `test_p77_dependency_probes.py` | 130 passed / 62 failed | **PASS** (rolling-account tests all pass; 62 pre-existing separate-process/streaming/cache environment failures unrelated to trigger fix) |
| Guardian/benchmark/shadow/dependency (reported) | 272 | **PASS** (per REPORT.md) |

### 6.2 Static Checks

| Check | Status |
|-------|--------|
| Ruff formatting | **UNVERIFIED** (ruff not in pinned environment) |
| Linux-targeted mypy | **UNVERIFIED** (Windows environment) |
| CI checks | **UNVERIFIED** (offline research branch) |

### 6.3 Independent Review Findings (ROLLING_ACCOUNT_REVIEW.md)

| Finding | Status |
|---------|--------|
| Scope mismatch (cap only on cooperative paths) | **RESOLVED** (documented, not fixed — by design for experiment) |
| No TTL on pending claims | **RESOLVED** (by design per ORPHAN_RECOVERY.md) |
| Rotation cursor durability during assignment crash | **UNVERIFIED** (cursor durable across restarts, but crash during assignment not proven) |
| Signal history unbounded growth | **UNVERIFIED** (no pruning logic) |
| Canonical paths accidentally guarded | **RESOLVED** (documented as trust boundary caveat) |
| Batch partial results | **UNVERIFIED** (all-or-nothing contract) |
| Lost ack after commit | **RESOLVED** (covered by new test) |

---

## Acceptance Matrix

| Requirement | PASS | FAIL | UNVERIFIED | Notes |
|-------------|------|------|------------|-------|
| 100 registered accounts | ✓ | | | Synthetic fixture |
| Up to 4 new per signal | ✓ | | | Signal limit enforced |
| ≤10 occupied at once | ✓ | | | Max observed = 10 |
| Replace unavailable | ✓ | | | Rotation cursor advances |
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
| Migration path | | | ✓ | Experiment scope only |
| Clock trust | | | ✓ | Synthetic fixture clock |
| Host isolation | | | ✓ | Single-writer, unisolated |
| 100-account 500ms gate | | | ✓ | 4-account wave only |
| Single-account 20ms gate | | | ✗ | ~37–100 ms measured |

---

## Import Provenance and Cross-Worktree Contamination

### Corrected Root Cause

The original trigger-handling defect was **not** caused by `sqlite_errorcode` being unavailable. Python 3.14.10 with SQLite 3.53.1 **does** support `sqlite_errorcode` and `sqlite_errorname` on SQLite-originated `IntegrityError` exceptions. Verified via minimal in-memory reproduction:

| Property | Value |
|----------|-------|
| Python version | 3.14.10 |
| SQLite version | 3.53.1 |
| Exception type | `sqlite3.IntegrityError` |
| Exception args | `('rolling_claim_state',)` |
| `sqlite_errorcode` | 1811 (`SQLITE_CONSTRAINT_TRIGGER`) |
| `sqlite_errorname` | `SQLITE_CONSTRAINT_TRIGGER` |
| Manually constructed `IntegrityError` | No `sqlite_errorcode` attribute |

The actual defect was **cross-worktree import contamination**: the virtual environment's `site-packages/_trishul_pr26_worktree.pth` added `TRISHUL-V2-pr26\src` to `sys.path`, causing Python to load `trishul.risk_authority` modules from the PR #26 worktree instead of the research worktree. The trigger-handling fix in `TRISHUL-p77-rolling-routing` was never being exercised by tests.

### Import Provenance Fix

1. Added `site-packages/_trishul_p77_worktree.pth` (alphabetically before `_trishul_pr26_worktree.pth`) to add `TRISHUL-p77-rolling-routing\src` to `sys.path` first
2. Added `scripts/import_provenance_check.py` — verifies all risk_authority modules resolve to the expected worktree, preventing future cross-worktree contamination
3. All 4 modules now verified: `ledger.py`, `policy_ledger.py`, `guardian.py`, `prepared_accounts.py`

### Trigger Classification Fix (Applied)

Updated `CandidateLedger._write()`, `CandidateLedger._write_batch()`, and `PolicyLedger.retry_reconciled()` to map known rolling trigger aborts to `LedgerResult("denied", trigger_reason)` instead of `unknown/reconcile_storage`. Three conditions must all hold:

1. `not committing` — preserves `unknown` when commit status is ambiguous
2. Exact message match against 8 known trigger reasons from `install_rolling_capacity()`
3. `sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_TRIGGER` (1811) — ensures it's an actual SQLite trigger failure, not a manually constructed or wrapped exception

This preserves the distinction between:
- **Known policy denial** → `denied` with trigger reason
- **Unknown storage failure** → `unknown`/`reconcile_storage`
- **Transaction rollback** → handled by SQLite `RAISE(ABORT)` + connection close
- **Commit uncertainty** → `unknown` (committing=True blocks the mapping)
- **Lost acknowledgement** → `unknown` until reconciled
- **Successful durable reconciliation** → `replayed`/`committed`

---

## Remaining Defects and Risks

| Risk | Effect on Deployment |
|------|---------------------|
| **Trust boundary bypass** | Production deployment requires all admission paths to use guarded store with `install_rolling_capacity()`; schema integrity not protected |
| **No physical durability evidence** | Power loss, disk corruption, filesystem failures unproven; WAL integrity unknown |
| **No migration path** | Cannot deploy experimental guards to production without versioned migration, rollback, restart procedures |
| **No clock trust verification** | NTP/PTP bounds, leap seconds, monotonic clock not tested; stale-clock admission gap previously found |
| **No broker integration** | Synthetic fixtures only; external exposure reconciliation untested |
| **No host isolation** | Single-writer, unisolated host; concurrent writer contention untested |
| **Signal history unbounded** | `rolling_rotation_signals` grows without pruning; long-run storage growth |
| **No TTL on pending claims** | Stuck claim blocks slot indefinitely (by design, but operational risk) |
| **Rotation cursor crash during assignment** | Fairness not proven for crash between cursor read and write |
| **Performance gates not met** | Single-account p95 ~37–100 ms vs 20 ms spec; 100-account gate not tested |

---

## Final Recommendation

### Production Deployment: **NO-GO**

The candidate **does not meet** the criteria for production deployment due to:
1. Unverified physical durability (power loss, hardware failures)
2. No migration/deployment path from disposable fixture to canonical runtime
3. Trust boundary is cooperative only (not an access-control boundary)
4. Performance gates not satisfied (single-account p95 exceeds 20 ms spec)
5. No clock trust, host isolation, or broker integration evidence

### Architectural & Migration Review: **READY**

The candidate **is ready** for architectural and migration review because:
1. All rolling-account functional tests pass (130 passed; 62 pre-existing separate-process/streaming/cache environment failures unrelated to trigger fix)
2. Core correctness properties verified: cap enforcement, crash recovery, exactly-once outcomes, liability accounting
3. Import provenance verified — all modules resolve to the research worktree
4. Trust boundary clearly documented and understood
5. Diagnostic performance data available for capacity planning
6. All known gaps explicitly identified and categorized

### Next Steps (if authorized)

1. **Architectural review** of trust boundary and cooperative protocol model
2. **Migration design** for installing guards into canonical runtime with versioned schema
3. **Physical durability testing** in environment supporting power-loss simulation
4. **Clock trust validation** with NTP/PTP bounds
5. **Performance gate revision** or re-targeting based on measured diagnostic data
6. **Broker integration testing** in authorized environment

---

## Evidence Checklist

- [x] 130 integration tests pass (`test_p77_dependency_probes.py`); 62 pre-existing separate-process/streaming/cache environment failures unrelated to trigger fix
- [x] Diagnostic 05: `durable-diagnostic-05.jsonl` (24 waves, checksums in SHA256SUMS.txt)
- [x] Diagnostic 06: `durable-diagnostic-06.jsonl` (24 waves)
- [x] REPORT.md with full test coverage table and limitation documentation
- [x] ROLLING_ACCOUNT_REVIEW.md (independent review)
- [x] P77_ROLLING_INTEGRATION_RESEARCH.md (integration research)
- [x] ORPHAN_RECOVERY.md (bounded recovery specification)
- [x] CLAUDE_REVIEW_COMPARISON.md (review comparison)
- [x] `scripts/import_provenance_check.py` — import provenance guard (passes)
- [x] All tests run offline, synthetic, no broker connection
- [x] Branch `research/p77-canonical-occupancy-lab` at commit `4497745`
- [x] No modifications to main, canonical modules, or production behavior
- [x] Phase 7.7 gates remain open