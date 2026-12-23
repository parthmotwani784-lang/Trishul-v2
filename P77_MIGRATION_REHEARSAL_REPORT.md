# Phase 7.7 Migration Rehearsal Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Migration Version:** `7.7.0-rolling-occupancy`  
**Source Version:** GUARDIAN_VERSION (6) → ROLLING_VERSION (7)  
**Environment:** Offline, synthetic, disposable copies only

---

## Executive Summary

Versioned migration from GUARDIAN_VERSION to ROLLING_VERSION has been implemented
in `src/trishul/risk_authority/rolling_migration.py`. Migration is idempotent,
single-transaction, and preserves all existing financial state. Migration rehearsal
on disposable synthetic copies is supported. Actual rehearsal execution is blocked
by the inability to run Python tests in this environment.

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

| Function | Purpose | Safety |
|----------|---------|--------|
| `check_migration_prerequisites()` | Verify store eligible for migration | Read-only |
| `migrate_to_rolling()` | Perform versioned migration | Single transaction |
| `rollback_from_rolling()` | Rollback to GUARDIAN_VERSION | Single transaction |
| `verify_rolling_store()` | Verify rolling store consistency | Read-only |
| `rehearse_migration_copy()` | Rehearse migration on disposable copy | Source never modified |

---

## Rehearsal Test Plan (Not Yet Executed)

The following rehearsal tests are defined in code but cannot be executed
in this environment (bash restricted):

| Test | Scenario | Expected Result |
|------|----------|-----------------|
| Migration from existing canonical schema | GUARDIAN_VERSION store → ROLLING_VERSION | Migration commits, version = 7 |
| Migration with existing reservations | Store with 5 reserved accounts | All reservations preserved, cap check passes |
| Migration with occupied accounts | Store with 10 occupied accounts | Migration succeeds (at cap, not exceeded) |
| Migration with unresolved claims | Store with pending rolling claims | Claims preserved, not released |
| Migration with pending protective actions | Store with guardian protective actions | Actions preserved |
| Repeated migration | Migrate twice on same store | Second returns `replayed` |
| Interrupted migration | Crash during migration | Transaction rolled back, version unchanged |
| Restart after migration | Reopen store after migration | Version = 7, triggers intact |
| Lost acknowledgement | Lost ack after migration | Reconciliation returns correct status |
| Process crash before commit | Crash before migration COMMIT | Version unchanged, no partial state |
| Process crash after commit | Crash after migration COMMIT | Version = 7, all state intact |
| Storage failure | Corrupted store | Migration rejected, integrity check fails |
| Missing or invalid triggers | Store with partially installed triggers | Migration installs missing triggers |
| Recovery during concurrent admission | Admission during migration | Migration serializes via BEGIN IMMEDIATE |
| Rollback compatibility | Rollback then re-migrate | Both succeed, state preserved |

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

## Blockers

| Blocker | Impact | Resolution |
|---------|--------|------------|
| Cannot run Python tests | Migration rehearsal not executed | Requires bash access to run pytest |
| Cannot create dedicated venv | Environment isolation not established | Requires Python 3.14.11 and venv creation |
| Cannot push to remote | Migration code not published | Requires git push authorization |

---

## Files

| File | Purpose |
|------|---------|
| `src/trishul/risk_authority/rolling_migration.py` | Migration implementation (versioned, idempotent, recoverable) |
| `src/trishul/risk_authority/ledger_schema.py` | ROLLING_VERSION, ROLLING_SCHEMA, ROLLING_TRIGGER_SQL |
| `src/trishul/risk_authority/ledger.py` | `migrate_to_rolling()`, `install_rolling_capacity()`, `verify_rolling_triggers()` |
| `scripts/rolling_migration_rehearsal.py` | Existing copy-only rehearsal (preserved) |
