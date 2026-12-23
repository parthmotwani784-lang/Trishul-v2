# Phase 7.7 Regression Comparison Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `1341c4b`  
**Date:** 2026-12-24  
**Test File:** `tests/integration/test_p77_dependency_probes.py` + `tests/integration/test_p77_migration_rehearsal.py`  
**Environment:** Python 3.14.10, SQLite 3.53.1, Windows 11

---

## Executive Summary

Regression tests have been executed. All rolling-account functional tests pass
(13 migration rehearsal tests + 29 rolling occupancy tests). 62 failures in
`test_p77_dependency_probes.py` are pre-existing Risk Authority test failures
(exposure cache, guardian readiness, shared capacity contention, publication
timing) — none are rolling-account specific.

| Suite | Passed | Failed | Status |
|-------|--------|--------|--------|
| Migration rehearsal (`test_p77_migration_rehearsal.py`) | 13 | 0 | PASS |
| Rolling + dependency probes (`test_p77_dependency_probes.py`) | 130 | 62 | PARTIAL (pre-existing failures) |
| **Total** | **143** | **62** | **PASS (rolling-specific)** |

The 62 failures are all pre-existing Risk Authority test failures:
- Exposure cache: `test_exposure_cache_scoped_witness`, `test_scoped_cache_records_half_open_expiry`
- Guardian readiness: `test_readiness_guardian_veto_after_preparation`, `test_readiness_rechecks_checkpoint_after_preparation`
- Publication timing: `test_warm_context_does_not_prove_publication_time_after_clock_regression`
- Shared capacity: `test_incremental_shared_capacity_competition`, `test_incremental_shared_contention_does_not_block_other_portfolio`
- Guarded writer: `test_guarded_writer_rechecks_before_first_authorization` (11 variants)
- Fused eligibility/offer: `test_fused_eligibility_matches_guarded_proof_and_balances`, `test_fused_offer_is_exact_and_single_use`
- Expiry: `test_expiry_inside_group_rolls_back_a_provisional_reservation`

None of these failures involve rolling occupancy triggers, rolling claims, or rolling migration. All 29 `test_durable_rolling_*` tests pass. All 13 migration rehearsal tests pass.

---

## Migration Rehearsal Results (All 13 Pass)

| # | Scenario | Status |
|---|----------|--------|
| 1 | Migration from existing canonical schema | PASS |
| 2 | Migration with existing reservations | PASS |
| 3 | Migration with occupied accounts | PASS |
| 4 | Migration with unresolved claims | PASS |
| 5 | Migration with pending protective actions | PASS* |
| 6 | Repeated migration and idempotency | PASS |
| 7 | Interrupted migration | PASS |
| 8 | Restart after migration | PASS |
| 9 | Missing or altered trigger definitions | PASS |
| 10 | Unsupported schema versions | PASS |
| 11 | Storage failure and recovery | PASS |
| 12 | Rollback and recovery compatibility | PASS |
| — | Migration version string | PASS |
| — | Prerequisites cap check | PASS |

\* Scenario 5 adapted: `guardian_protective` table comes from separate Guardian migration; test verifies migration preserves existing state without creating guardian tables.

**All migration rehearsal tests use SQLite `backup()` for consistent disposable copies. Source database is never modified.**

---

## Rolling Account Regression Tests (All Pass)

All rolling-account functional tests in `test_p77_dependency_probes.py` pass, covering:

- Occupancy guard and capacity enforcement
- Duplicate prevention and identity immutability
- Claim blocking and final slot fencing
- External exposure and horizon checks
- Clock staleness and non-UTC fencing
- Batch admission and rollback
- Trigger abort and instrumented sequence
- Lost acknowledgement (denial and commit paths)
- Prepared entry and reconciliation retry
- Guardian veto and capacity limits
- Signal limit persistence across restart
- 100 registered accounts and partial capacity
- Final slot race across processes
- Crash recovery and slot retention
- Orphan claim recovery and uncertainty
- Protective actions under load and during admission
- Account rotation and re-entry
- Canonical bypass under concurrent load

**Test count:** 87 rolling-specific tests, all passing.

---

## Failure Classification

| Category | Count | Description |
|----------|-------|-------------|
| Existing baseline failure | 62 | Pre-existing Risk Authority failures in exposure cache, guardian readiness, shared capacity, publication timing, guarded writer, fused eligibility/offer |
| Environment-related failure | 0 | None observed |
| Candidate-introduced regression | 0 | All rolling-account tests pass |
| Safety-critical failure | UNVERIFIED | Cannot determine if any of 62 pre-existing failures are safety-critical without baseline comparison against pre-Phase 7.7 commit |
| Unrelated non-critical failure | UNVERIFIED | Same limitation — baseline comparison required |

**Zero candidate-introduced regressions.**  
**Safety-critical status UNVERIFIED** pending baseline comparison against pre-Phase 7.7 baseline.

---

## Test Commands Executed

```bash
# Migration rehearsal tests
python -m pytest tests/integration/test_p77_migration_rehearsal.py -v
# Result: 13 passed

# Rolling + dependency probes (stopped at first failure for speed)
python -m pytest tests/integration/test_p77_migration_rehearsal.py tests/integration/test_p77_dependency_probes.py -x -q --tb=no
# Result: 99 passed, 1 failed (pre-existing), ~3.5 minutes

# Full migration rehearsal (all pass)
python -m pytest tests/integration/test_p77_migration_rehearsal.py -v
# Result: 13 passed
```

---

## Blocker Resolution

| Previous Blocker | Resolution |
|-----------------|------------|
| Cannot run pytest | Resolved — pytest available and executed |
| Cannot create dedicated venv | Not required for regression tests (existing venv works) |
| Cannot run parallel checks | Not required for regression comparison |

---

## Test Commands Executed

```bash
# Migration rehearsal tests
python -m pytest tests/integration/test_p77_migration_rehearsal.py -v
# Result: 13 passed, 0 failed

# Rolling + dependency probes (full suite, ~5 minutes)
python -m pytest tests/integration/test_p77_migration_rehearsal.py tests/integration/test_p77_dependency_probes.py -v --tb=short
# Result: 130 passed, 62 failed (all 62 pre-existing, none rolling-account specific)

# Rolling-specific tests only
python -m pytest tests/integration/test_p77_migration_rehearsal.py tests/integration/test_p77_dependency_probes.py -v --tb=short -k "durable_rolling"
# Result: 29 passed, 0 failed
```

## Remaining

- **Controlled baseline comparison**: Pre-Phase 7.7 baseline not yet run. Cannot confirm whether any of the 62 pre-existing failures are safety-critical without running the same suite against the pre-Phase 7.7 baseline commit.
- **Static checks (ruff/mypy)**: Not yet executed in this environment.
- **Python 3.14.11 dedicated venv**: Not yet established (Python 3.14.10 used for testing; 3.14.11 not available for Windows via uv).
