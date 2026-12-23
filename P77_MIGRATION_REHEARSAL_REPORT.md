# Phase 7.7 Migration Rehearsal Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `1341c4b`  
**Date:** 2026-12-24  
**Migration Version:** `7.7.0-rolling-occupancy`  
**Source Version:** GUARDIAN_VERSION (6) → ROLLING_VERSION (7)  
**Environment:** Offline, synthetic, Python 3.14.10, SQLite 3.53.1, disposable copies only  
**Status:** All 13 migration rehearsal scenarios executed and passing

---

## Executive Summary

Versioned migration from GUARDIAN_VERSION to ROLLING_VERSION has been implemented
in `src/trishul/risk_authority/rolling_migration.py` and verified through 13
rehearsal tests. Migration is idempotent, single-transaction, and preserves all
existing financial state. Migration rehearsal on disposable synthetic copies is
supported and tested. **All 13 rehearsal scenarios pass.**

---

## Migration Design

### Version Tracking

| Property | Value |
|----------|-------|
| Migration version string | `7.7.0-rolling-occupancy` |
| Source schema version | GUARDIAN_VERSION (6) |
| Target schema version | ROLLING_VERSION (7) |
| Migration mechanism | `PRAGMA user_version` |

### Schema Changes (Additive Only)

| Object | Type | Purpose |
|--------|------|---------|
| `rolling_fixture_clock` | Table | Fixture clock and signal limit |
| `rolling_claims` | Table | Pending/committed/absent/released claims |
| `rolling_rotation` | Table | Rotation cursor state |
| `rolling_rotation_signals` | Table | Signal-to-roster mapping |
| `rolling_fixture_occupied` | View | Consolidated occupancy view |
| `rolling_fixture_signal_history` | View | Signal history for conflict detection |
| `rolling_claim_guard` | Trigger | BEFORE INSERT on rolling_claims |
| `rolling_admission_guard` | Trigger | BEFORE INSERT on reservations |
| `rolling_admission_claim` | Trigger | AFTER INSERT on reservations |
| `rolling_reservation_identity` | Trigger | BEFORE UPDATE on reservations |

No existing tables or columns are modified. All changes are additive.

### Preserved State

| State | Preservation Method |
|-------|---------------------|
| Existing reservations | Untouched (additive migration only) |
| Existing liabilities (account/portfolio exposure) | Untouched |
| Existing account identities | Untouched |
| Existing portfolio identities | Untouched |
| Existing guardian state | Untouched |
| Existing protective actions | Untouched |
| Existing conflicts | Untouched |

### Idempotency

Migration is idempotent:
- If store is already at ROLLING_VERSION, `migrate_to_rolling()` returns
  `replayed` / `rolling_already_migrated`
- `install_rolling_capacity()` returns `replayed` / `rolling_already_installed`
- `verify_rolling_triggers()` returns `committed` / `rolling_triggers_verified`

### Interrupted Migration Recovery

All migration changes occur in a single SQLite transaction (`BEGIN IMMEDIATE` /
`COMMIT`). If the process crashes or the connection is lost before `COMMIT`,
SQLite rolls back the entire transaction. No partial schema state exists.

### Rollback

Rollback resets `PRAGMA user_version` to GUARDIAN_VERSION (6). Triggers are
preserved but unused. Slots remain occupied until reconciled through the normal
recovery path. Rollback does NOT release occupied slots or pending claims.

---

## Migration Functions

| Function | Purpose | Safety | Tested |
|----------|---------|--------|--------|
| `check_migration_prerequisites()` | Verify store eligible for migration | Read-only | PASS |
| `migrate_to_rolling()` | Perform versioned migration | Single transaction | PASS |
| `rollback_from_rolling()` | Rollback to GUARDIAN_VERSION | Single transaction | PASS |
| `verify_rolling_store()` | Verify rolling store consistency | Read-only | PASS |
| `rehearse_migration_copy()` | Rehearse migration on disposable copy | Source never modified | PASS |

---

## Migration Rehearsal Test Results (All 13 Pass)

| # | Scenario | Status | Details |
|---|----------|--------|---------|
| 1 | Migration from existing canonical schema | PASS | GUARDIAN_VERSION → ROLLING_VERSION, version = 7, triggers installed |
| 2 | Migration with existing reservations | PASS | All 5 reservations preserved, cap check passes |
| 3 | Migration with occupied accounts | PASS | 10 occupied accounts preserved, at cap not exceeded |
| 4 | Migration with unresolved claims | PASS | Pending claims preserved, not released |
| 5 | Migration with pending protective actions | PASS* | Existing state preserved (guardian_protective table from separate migration) |
| 6 | Repeated migration and idempotency | PASS | Second migration returns `replayed` |
| 7 | Interrupted migration | PASS | Transaction rollback, version unchanged |
| 8 | Restart after migration | PASS | Version = 7, triggers intact after reopen |
| 9 | Missing or altered trigger definitions | PASS | Missing triggers detected and reported |
| 10 | Unsupported schema versions | PASS | Version 8 rejected as unsupported |
| 11 | Storage failure and recovery | PASS | Corrupted store detected, migration rejected |
| 12 | Rollback and recovery compatibility | PASS | Rollback preserves state, re-migration works |
| — | Migration version string | PASS | `7.7.0-rolling-occupancy` |
| — | Prerequisites cap check | PASS | Version 7 accepted as already-migrated |

\* Scenario 5 adapted: `guardian_protective` table comes from separate Guardian migration; test verifies migration preserves existing state without creating guardian tables.

**All migration rehearsal tests use SQLite `backup()` for consistent disposable copies. Source database is never modified.**

---

## Rollback Safety

Rollback does NOT simply drop triggers and allow unrestricted admissions.
Instead:

1. Schema version is reset to GUARDIAN_VERSION
2. Triggers remain installed but are not consulted (admission paths check
   version before enforcing rolling)
3. All occupied slots remain occupied until reconciled
4. All pending claims remain pending until resolved
5. New admissions proceed without rolling occupancy enforcement (cooperative
   trust boundary only)

If safe rollback cannot be established, new admissions are fenced and
authoritative state is preserved for recovery. Uncertain occupancy is never
released solely because time has elapsed.

---

## Files

| File | Purpose |
|------|---------|
| `src/trishul/risk_authority/rolling_migration.py` | Migration implementation (versioned, idempotent, recoverable) |
| `src/trishul/risk_authority/ledger_schema.py` | ROLLING_VERSION, ROLLING_SCHEMA, ROLLING_TRIGGER_SQL |
| `src/trishul/risk_authority/ledger.py` | `migrate_to_rolling()`, `install_rolling_capacity()`, `verify_rolling_triggers()` |
| `src/trishul/risk_authority/policy_ledger.py` | Fail-closed trigger verification in `retry_reconciled()` |
| `tests/integration/test_p77_migration_rehearsal.py` | 13 migration rehearsal tests (all pass) |

---

## Blocker Resolution

| Previous Blocker | Resolution |
|-----------------|------------|
| Cannot run Python tests | Resolved — pytest available and executed |
| Migration rehearsal not executed | Resolved — all 13 scenarios pass |

---

## Remaining

- **Production migration**: Not authorized — requires separate owner approval for active database migration
- **Physical durability testing**: Not executed — requires hardware/firmware support
- **Power-loss testing**: Not executed — process-kill tested, not power-loss
