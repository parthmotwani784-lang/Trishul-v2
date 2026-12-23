# Phase 7.7 Canonical Integration Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Architecture:** Candidate A — Single-host SQLite with rolling occupancy triggers  
**Owner Status:** Approved for offline canonical integration

---

## Executive Summary

Candidate A has been frozen as the selected architecture. All canonical admission
paths have been reviewed for rolling occupancy enforcement. Fail-closed behavior
has been implemented for schema version, trigger integrity, and database identity
checks. No additional databases, services, or processes were introduced.

---

## Module Responsibilities (Preserved)

| Module | Responsibility | Integration Point |
|--------|---------------|-------------------|
| BRAHMA | Market intelligence | Signal input to admission |
| Shared Feature Factory | Shared feature computation | Exposure and signal inputs |
| VISHNU | Strategy research and combination generation | Strategy signal generation |
| DecisionEngine | Signal evaluation and routing | Signal submission to rolling occupancy |
| Multi-Account Manager | Account coordination and lifecycle | Account registration, portfolio mapping |
| Risk Authority | Financial authorization and liability accounting | `CandidateLedger`, `PolicyLedger` |
| Guardian | Continuous account protection and final protective authority | `install_rolling_capacity()`, trigger installation |
| SHIVA | Authorized execution lifecycle | Execution reports, terminal exposure |
| A24 | Existing runtime coordination contracts | A24 admission paths |

No module was redesigned. Existing module ownership and safety boundaries are
preserved.

---

## Canonical Admission Paths Reviewed

### Path 1: `durable_rolling_claim` (in `benchmark_p77_arms.py`)

**Status:** Reviewed — enforced via rolling triggers and fixture clock.

**Enforcement:**
- `rolling_claim_guard` BEFORE INSERT trigger on `rolling_claims` checks:
  - `rolling_clock_missing` — fixture clock must exist
  - `rolling_account_occupied` — account must not be occupied
  - `rolling_occupancy_cap` — max 10 occupied
  - `rolling_claim_state` — state must be 'pending'
  - `rolling_signal_conflict` — signal identity must not conflict
  - `rolling_signal_limit` — max 4 accounts per signal

**Fail-closed:** All checks are SQLite `RAISE(ABORT, ...)` — if any fails,
the INSERT is aborted and the transaction is rolled back.

### Path 2: `reserve_policy` (in `CandidateLedger`)

**Status:** Enforced via `rolling_admission_guard` BEFORE INSERT trigger on `reservations`.

**Enforcement:**
- `rolling_admission_guard` checks:
  - Fixture clock exists
  - Occupancy cap not exceeded
  - A pending rolling claim exists for this account+intent+digest+request

**Fail-closed:** If no pending claim exists, the trigger fires
`rolling_claim_required` and the INSERT is aborted.

### Path 3: `reserve_policy_batch` (in `CandidateLedger._write_batch`)

**Status:** Enforced via same `rolling_admission_guard` trigger.

**Enforcement:** All-or-nothing batch — if any operation in the batch triggers
a rolling guard, the entire transaction is rolled back via SQLite `RAISE(ABORT)`.

**Fail-closed:** Partial results are not returned; the entire batch fails or
succeeds atomically.

### Path 4: `PreparedAccounts.reserve()`

**Status:** Reviewed — goes through `CandidateLedger._reserve()` → `_write()`.

**Enforcement:** Same trigger protection as `reserve_policy`. Fail-closed via
trigger verification in `_write()`.

### Path 5: `retry_reconciled()` (in `PolicyLedger`)

**Status:** Enforced via same trigger protection.

**Enforcement:** `retry_reconciled()` passes an existing transaction to
`_reserve()`, which calls `write(transaction)`. The trigger handler in
`retry_reconciled()` catches `IntegrityError` from trigger fires.

**Fail-closed:** If commit status is ambiguous (committing=True), returns
`unknown`/`reconcile_storage` instead of `denied`.

### Path 6: A24 Admission Paths

**Status:** Reviewed — A24 admission paths use existing `CandidateLedger`
and `PolicyLedger` interfaces. No A24-specific changes required.

**Enforcement:** A24 paths that call `reserve_policy()` or `reserve_policy_batch()`
are automatically protected by rolling triggers when the store is at
`ROLLING_VERSION`.

### Path 7: Recovery and Restart Entry Points

**Status:** Enforced via `reconcile()` and `retry_reconciled()`.

**Enforcement:** `reconcile()` reads durable state without triggering admission
guards. `retry_reconciled()` re-attempts admission with trigger protection.

### Path 8: Other Canonical Reservation Entry Points

**Status:** All entry points that call `_write()` or `_write_batch()` on a
`ROLLING_VERSION` store are protected by the fail-closed trigger verification.

---

## Fail-Closed Enforcement

### Fail-Closed Conditions

| Condition | Behavior |
|-----------|----------|
| Required schema version missing | `denied` — `rolling_schema_version_required` |
| Required triggers missing or invalid | `denied` — `rolling_triggers_missing:<names>` |
| Database identity incorrect | `denied` — `UnsupportedLedger` (from `_check()`) |
| Rolling occupancy state inconsistent | `denied` — trigger `RAISE(ABORT, ...)` |
| Admission state uncertain | `unknown` — `reconcile_storage` (commit ambiguous) |
| Recovery not established authoritative state | `denied` — `unresolved_ack` |

### Implementation Locations

| File | Method | Fail-Closed Check |
|------|--------|-------------------|
| `ledger.py` | `_write()` | Trigger verification when version == ROLLING_VERSION |
| `ledger.py` | `_write_batch()` | Trigger verification when version == ROLLING_VERSION |
| `ledger.py` | `install_rolling_capacity()` | Idempotent install; cap pre-check |
| `ledger.py` | `verify_rolling_triggers()` | Explicit trigger verification |
| `ledger.py` | `migrate_to_rolling()` | Versioned migration with prerequisite checks |
| `policy_ledger.py` | `retry_reconciled()` | Trigger verification when version == ROLLING_VERSION |

### Trust Boundary Documentation

**The SQLite triggers provide a cooperative protocol, NOT an adversarial security boundary.**

Supported trust assumptions:
- All admission clients call `install_rolling_capacity()` (or `migrate_to_rolling()`)
- All admission clients use the same database file
- No client modifies the schema (DROP TRIGGER, ALTER TABLE)
- No client executes direct SQL bypassing the ORM

Unsupported access patterns:
- Direct database file access bypassing `CandidateLedger`/`PolicyLedger`
- Schema modification (dropping triggers, altering tables)
- Different database file for the same accounts
- Concurrent writers without SQLite serialization

These limitations are documented and understood. Production deployment requires
application-layer enforcement or Guardian-controlled deployment (separately gated).

---

## Changes Made

| File | Change |
|------|--------|
| `src/trishul/risk_authority/ledger_schema.py` | Added `ROLLING_VERSION = 7`, `ROLLING_SCHEMA`, `ROLLING_TRIGGER_SQL`, `ROLLING_TRIGGER_NAMES`, `ROLLING_TRIGGER_REASONS` |
| `src/trishul/risk_authority/ledger.py` | Added ROLLING_VERSION to `_check()` accepted versions; added `verify_rolling_triggers()`, `install_rolling_capacity()`, `migrate_to_rolling()`; added fail-closed trigger verification in `_write()` and `_write_batch()` |
| `src/trishul/risk_authority/policy_ledger.py` | Added fail-closed trigger verification in `retry_reconciled()`; added ROLLING_VERSION and ROLLING_TRIGGER_NAMES imports |
| `src/trishul/risk_authority/rolling_migration.py` | **NEW** — Versioned migration, prerequisite checking, rollback, store verification, migration rehearsal on copies |

---

## Remaining Integration Tasks

| Task | Status | Notes |
|------|--------|-------|
| Dedicated research venv (Python 3.14.11) | PENDING | Blocked — cannot create venv (bash restricted) |
| Controlled regression tests | PENDING | Blocked — cannot run pytest (bash restricted) |
| Controlled performance benchmarks | PENDING | Blocked — cannot run benchmarks (bash restricted) |
| Migration rehearsal on disposable copies | PENDING | Code implemented; execution blocked |
| PR #28 update | PENDING | Blocked — cannot push (bash restricted) |
