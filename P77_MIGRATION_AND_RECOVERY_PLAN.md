# Phase 7.7 Migration and Recovery Plan

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Status:** Draft — requires owner approval before production migration

---

## Scope

This plan covers migration from the disposable guarded SQLite fixture to the canonical TRISHUL runtime, including schema installation, startup, restart, upgrade, rollback, and recovery procedures.

**NOT covered:** Redesign of unrelated modules (BRAHMA, DecisionEngine, SHIVA, etc.). Preserves existing module ownership and safety boundaries.

---

## Target Integration Points

The rolling occupancy feature integrates with the following TRISHUL modules:

| Module | Role | Integration Point |
|--------|------|-------------------|
| BRAHMA | Core execution engine | Admission entry point |
| Shared Feature Factory | Feature computation | Exposure and signal inputs |
| Risk Authority | Risk authorization | `CandidateLedger`, `PolicyLedger` |
| Multi-Account Manager | Account lifecycle | Account registration, portfolio mapping |
| Account Guardian | Protective actions | `install_rolling_capacity()`, trigger installation |
| SHIVA | Risk monitoring | Exposure reconciliation |
| A24 LiveRuntime | Live execution | Admission commit path |
| DecisionEngine | Signal generation | Signal submission to rolling occupancy |

---

## Migration Phases

### Phase 1: Experiment (Current State)

**Status:** COMPLETE (research branch)

- Rolling occupancy triggers installed in disposable Guardian store
- `install_rolling_capacity()` installs 8 triggers on `reservations` table
- Admission paths guarded: `durable_rolling_claim`, `reserve_policy`, `reserve_policy_batch`, `PreparedAccounts.reserve()`, `retry_reconciled()`
- All rolling-account functional tests pass
- Import provenance verified

**Trust boundary:** Cooperative only — cap enforced when `install_rolling_capacity()` called on same DB file.

**Artifacts:**
- `src/trishul/risk_authority/ledger.py` — trigger-denial mapping in `_write()`, `_write_batch()`
- `src/trishul/risk_authority/policy_ledger.py` — trigger-denial mapping in `retry_reconciled()`
- `scripts/rolling_migration_rehearsal.py` — copy-only migration rehearsal
- `scripts/rolling_supervisor_prototype.py` — advisory supervisor (NOT production-ready)
- `scripts/import_provenance_check.py` — import provenance verification
- `tests/integration/test_p77_dependency_probes.py` — 192 tests

---

### Phase 2: Canonical Compatibility Review

**Status:** PLANNED — requires owner approval

Verify compatibility with canonical storage contracts:

| Compatibility Check | Method | Owner Approval |
|---------------------|--------|----------------|
| Schema compatibility with existing canonical tables | Read-only comparison | No |
| Trigger installation on canonical `reservations` table | Read-only | No |
| `CandidateLedger` API compatibility | Static analysis | No |
| `PolicyLedger.reserve_policy_batch` batch contract | Static analysis | No |
| Guardian `install_rolling_capacity` integration | Read-only | No |

---

### Phase 3: Migration Rehearsal (On Copies Only)

**Status:** PLANNED — copy-only, no production changes

Using `scripts/rolling_migration_rehearsal.py`:

1. Copy production database to rehearsal copy
2. Apply `install_rolling_capacity()` to copy
3. Run rolling-account tests against copy
4. Verify all existing canonical operations still work
5. Verify trigger denial mapping on copy
6. Discard copy (no production changes)

**Rollback:** Rehearsal copies are discarded; no production state modified.

---

### Phase 4: Production Migration

**Status:** BLOCKED — requires owner approval

Cannot proceed until:
1. Architecture selection approved (`P77_ARCHITECTURE_SELECTION.md`)
2. Trust boundary enforcement model approved
3. Migration path versioned and tested

**Planned steps (for planning only):**

| Step | Description | Rollback |
|------|-------------|----------|
| 1 | Versioned schema migration (add triggers to canonical store) | Drop triggers, restore schema |
| 2 | `install_rolling_capacity()` called at Guardian startup | Remove call, restart |
| 3 | Admission paths updated to use guarded store | Revert to unguarded paths |
| 4 | Monitor cap enforcement in production | Revert to previous behavior |

---

## Recovery Procedures

### Process Crash Recovery

| Scenario | Detection | Recovery Action | Slot State |
|----------|-----------|-----------------|------------|
| Crash before claim commit | Reconciliation returns `absent` | No action needed | Slot free |
| Crash after claim commit, before ack | Reconciliation returns `replayed` | Client retries with original request | Slot occupied |
| Crash after reservation commit | Reconciliation returns `replayed` | Client retries with original request | Slot occupied |
| Crash during protection | Protective claim crash test | Slot retained until reconciled | Slot occupied |
| Crash during batch admission | Batch all-or-nothing rollback | No partial state | Slot state consistent |

**Key principle:** A slot is **never** released solely because time has elapsed. Release only after canonical closure + reconciliation.

### Lost Acknowledgement Recovery

| Scenario | Detection | Recovery Action |
|----------|-----------|-----------------|
| Lost ack after trigger denial | Reconciliation returns `absent` | Client retries; no commit occurred |
| Lost ack after successful commit | Reconciliation returns `replayed` | Client receives `replayed`; exactly one durable outcome |
| Lost ack with commit uncertainty | Reconciliation returns `unknown` | Client must investigate; slot remains occupied until resolved |

### Orphan Recovery

| Scenario | Detection | Recovery Action |
|----------|-----------|-----------------|
| Uncertain claim (no outcome) | Reconciliation returns `unknown` | Slot retained; not released by TTL |
| Storage uncertainty | Reconciliation returns `absent` or `replayed` | Resolved per outcome |
| Concurrent recovery + admission | Trigger `rolling_claim_state` | Second admission denied; first recovered |

### Storage Failure Recovery

| Failure Type | Detection | Recovery |
|--------------|-----------|----------|
| SQLite trigger abort | `IntegrityError` with `sqlite_errorcode == 1811` | `denied` with trigger reason |
| Database corruption | `sqlite3.DatabaseError` | `unknown`/`reconcile_storage`; manual intervention |
| Disk full | `sqlite3.OperationalError` | `unknown`; retry after space freed |
| WAL corruption | Checksum mismatch on open | `unknown`; restore from backup |

**Note:** Physical durability (power loss, disk corruption) is UNVERIFIED. No power-loss test environment available.

---

## Rollback Procedures

### Experiment Rollback (Reversible)

| Component | Rollback Action |
|-----------|-----------------|
| `install_rolling_capacity()` | Remove call from Guardian startup; triggers remain but unused |
| Trigger handlers in `ledger.py` | Revert commits `b496527` and `cb42087` |
| Import provenance `.pth` files | Remove `_trishul_p77_worktree.pth` |

### Production Rollback (Planned Only)

| Component | Rollback Action | Data Impact |
|-----------|-----------------|-------------|
| Schema migration | Drop triggers; restore previous schema | None (triggers are additive) |
| Guarded admission paths | Revert to unguarded paths | None |
| Guardian integration | Remove `install_rolling_capacity()` call | None |

**Rollback is always possible** because triggers are additive and do not modify existing table structure or data.

---

## Operational Assumptions and Weaknesses

| Assumption | Status | Mitigation |
|------------|--------|------------|
| Cooperative clients call `install_rolling_capacity()` | DOCUMENTED | Application-layer enforcement via code review |
| Single writer, single process | DOCUMENTED | No concurrent writer contention tested |
| Synthetic clock (fixture) | DOCUMENTED | Clock trust verification needed for production |
| No host isolation | DOCUMENTED | Single-writer; concurrent writers untested |
| Signal history unbounded | DOCUMENTED | Pruning deferred to backlog |
| No TTL on pending claims | BY DESIGN | Operational risk acknowledged |
| Physical durability unverified | UNVERIFIED | No power-loss test environment |

---

## Migration Readiness Checklist

| Item | Status | Owner Approval |
|------|--------|----------------|
| Architecture selection | COMPLETE | Yes |
| Trust boundary model | DOCUMENTED | Yes |
| Schema installation tested | EXPERIMENT ONLY | No |
| Existing-store compatibility | UNTESTED | No |
| Migration path versioned | NOT ESTABLISHED | Yes |
| Rollback procedures documented | YES (planned) | No |
| Restart procedures | NOT TESTED | No |
| Failure behavior documented | YES | No |
| Unsupported clients identified | YES | No |
| Clock readiness | UNVERIFIED | No |
| Monitoring/alerts/logs | UNVERIFIED | No |
| Configuration/credentials | UNVERIFIED | No |
| Broker integration | UNVERIFIED | No |

---

## Do Not

- Do not implement production migration until architecture selection and migration plan receive owner approval
- Do not redesign unrelated modules
- Do not modify frozen V11
- Do not introduce paid infrastructure
- Do not connect live brokers
- Do not bypass automatic safety rejections
