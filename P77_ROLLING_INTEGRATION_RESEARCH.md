# Phase 7.7 Rolling-Account Experiment — Integration Research Report

**Date:** 2026-12-23  
**Research branch:** `research/p77-rolling-routing` (worktree at `../TRISHUL-V2-research-p77`)  
**Draft PR #28 reference:** commit `6dfdb8c` (branch `feature/p77-performance-closure`)  
**Durable-rolling experiment head:** `ede231a`  
**Canonical runtime candidate:** `phase-077-risk-state-redesign` (Phase 7.7 risk state redesign)  
**Current main baseline:** `phase-02-5-runtime-modernization` (PR #3 under review)

---

## Executive Summary

This report investigates the integration requirements for promoting the Phase 7.7 rolling-account experiment (branch `research/p77-rolling-routing`, durable-rolling follow-ups at `d1e581a` → `58b2447` → `ede231a`) into the canonical TRISHUL V2 runtime (`phase-077-risk-state-redesign` and onward).

**Key finding:** The experiment is a **fixture-only, disposable SQLite guard** that coordinates cooperative clients sharing one guarded database file. It is **not** a production access-control boundary, does not enforce a system-wide cap across unguarded databases or processes that can alter the schema, and has **no migration path** for existing data. The four-account diagnostic results **do not** qualify the existing 100-account 500 ms complete-signal gate.

---

## 1. Canonical Entry Points Admitting, Retrying, Reserving, or Releasing Risk

The canonical `phase-077-risk-state-redesign` runtime exposes the following entry points (all in `src/trishul/risk_authority/`):

| Entry Point | Module | Purpose | Bypasses Rolling Guard? |
|-------------|--------|---------|-------------------------|
| `CandidateLedger.reserve()` | `ledger.py` | Basic reservation (unmanaged) | Yes — no managed schema check |
| `CandidateLedger.reserve_managed()` | `ledger.py` | Reservation with managed schema | Yes — no integrated authorization |
| `CandidateLedger.reserve_policy()` | `ledger.py` | Single policy admission | **Guarded** if `install_rolling_capacity()` ran |
| `PolicyLedger.reserve_policy_batch()` | `policy_ledger.py` | Batch policy admissions with preflight | **Guarded** if `install_rolling_capacity()` ran |
| `PreparedAccounts.reserve()` | `prepared_accounts.py` | Single prepared admission | **Guarded** if `install_rolling_capacity()` ran |
| `PreparedAccounts.reserve_independent()` | `prepared_accounts.py` | Independent ordered batch | **Guarded** if `install_rolling_capacity()` ran |
| `PreparedAccounts.prepare().commit()` | `prepared_accounts.py` | Prepared batch commit | **Guarded** if `install_rolling_capacity()` ran |
| `PolicyLedger.retry_reconciled()` | `policy_ledger.py` | Reconciliation retry after `busy` | **Guarded** if `install_rolling_capacity()` ran |
| `GuardianLedger.protective_intent()` | `guardian.py` | Queue protective action | No — separate protective lane |
| `GuardianLedger.step_protection()` | `guardian.py` | Execute protective step | No — separate protective lane |
| `GuardianLedger.reconcile_protection()` | `guardian.py` | Reconcile protective outcome | No — separate protective lane |
| `CandidateLedger.reconcile()` | `ledger.py` | Read durable outcome | Read-only |
| `CandidateLedger.apply_report()` | `ledger.py` | Apply broker execution report | Updates exposure, may release |
| `PriorityGuardianWriter.reserve()` | `priority_writer.py` | Writer queue for regular admission | Delegates to `reserve_policy()` |
| `PriorityGuardianWriter.reserve_batch()` | `priority_writer.py` | Writer queue for batch | Delegates to batch commit |
| `PriorityGuardianWriter.reserve_wave()` | `priority_writer.py` | Serialized wave with protection interleaving | Delegates per-account |
| `PriorityGuardianWriter.protect()` | `priority_writer.py` | Writer queue for protection | Protective lane |
| `RollingFixtureLedger.reserve_rolling()` | `benchmark_p77_arms.py` | **Experimental** Python-only precheck | **Bypassed by `reserve_policy()`** |

**Confirmed bypass (CLAUDE_REVIEW_COMPARISON.md):** The Python-only `RollingFixtureLedger` guard at `1c056a8` was bypassed by `reserve_policy()` when no database guard was installed. The installed SQLite trigger guard at `d1e581a` resolves this for the four canonical paths (`reserve_policy`, `reserve_policy_batch`, `PreparedAccounts.reserve`, `retry_reconciled`), but **only for connections using the guarded file**.

**Unverified assumption:** Any process opening the database without the trigger installation, or using a different database file, operates without the occupancy cap.

---

## 2. Where a Durable Occupancy Guard Must Be Enforced

The experiment installs its guard via `install_rolling_capacity()` (`benchmark_p77_arms.py:124`), which creates:

### Fixture-only tables
- `rolling_fixture_clock` — synthetic clock + per-signal limit (1–10)
- `rolling_claims` — pending/committed/absent/released claims (PK: account, intent)
- `rolling_rotation` — stable roster + next rotation index
- `rolling_rotation_signals` — per-signal digest, roster, start index

### Views (visible to all connections)
- `rolling_fixture_occupied` — conservative occupied set (see Section 3)
- `rolling_fixture_signal_history` — all claims + reservations for signal limiting

### Triggers (enforced at SQLite write time)
| Trigger | Table | Action |
|---------|-------|--------|
| `rolling_claim_guard` | `rolling_claims` (BEFORE INSERT) | Validates clock, occupancy ≤10, signal limit, claim state=pending |
| `rolling_admission_guard` | `reservations` (BEFORE INSERT) | **Requires matching pending claim**; checks occupancy ≤10 |
| `rolling_admission_claim` | `reservations` (AFTER INSERT) | Transitions claim `pending` → `committed` |
| `rolling_reservation_identity` | `reservations` (BEFORE UPDATE) | Immutability of account/intent/digest/request |

**Enforcement scope:** All SQLite connections sharing the **same guarded file** see the same pending/committed capacity. The trigger on `reservations` means any canonical entry point inserting into `reservations` (the four paths above) is blocked without a matching pending claim.

**Critical limitation (REPORT.md):** "These triggers coordinate **cooperative clients sharing this guarded file**; they are not an access-control boundary against a process that can alter the SQLite schema or claim tables. Installation, integrity protection, clock trust, all deployment paths and a durable rotation cursor need independent review."

**For canonical integration:** A system-wide cap would require either:
1. **Mandatory trigger installation** on every database at initialization (schema change)
2. **Centralized admission service** that all entry points must call (architecture change)
3. **PolicyLedger-level enforcement** in `_reserve()` before the write transaction (but this is bypassable by direct SQL)

The experiment chose option 1 (fixture-only triggers) for a disposable store only.

---

## 3. Occupancy Relation to Reservations, Positions, Partial Fills, Uncertain Outcomes, Protective Actions, and Reconciled Closure

### Conservative Occupied Set (`rolling_fixture_occupied` view)

An account is **occupied** if **ANY** of the following is true:

| Category | Condition | Source |
|----------|-----------|--------|
| Reserved liability | `accounts.reserved` non-zero (nonstandard decimals count) | `accounts` |
| Committed liability | `accounts.committed` non-zero | `accounts` |
| Nonterminal reservation | `reservations.status IN ('reserved','accepted','partial_fill')` | `reservations` |
| Unknown reservation | `reservations.status = 'unknown'` | `reservations` |
| Internal exposure | Any row in `internal_exposure` for account | `internal_exposure` |
| Verified exposure missing/not ready | `verified_exposure.state <> 'ready' OR verified_exposure.external IS NULL OR non-zero` | `verified_exposure` |
| Evidence window violation | `verified_exposure.starts > clock.at OR verified_exposure.expires <= clock.at` | `verified_exposure` |
| Conflicts | Any row in `conflicts` for account | `conflicts` |
| Terminal exposure reviews | Any row in `terminal_exposure_reviews` | `terminal_exposure_reviews` |
| Verified exposure groups | `kind='kind' AND label IN ('position','reservation') AND count>0` | `verified_exposure_groups` |
| Guardian protective active | `guardian_protective.status NOT IN ('reconciled','expired')` | `guardian_protective` |
| **Rolling claims** | `rolling_claims.state IN ('pending','committed')` | `rolling_claims` |

### Lifecycle Mapping

| State | Occupied? | Release Condition |
|-------|-----------|-------------------|
| Pending claim (`rolling_claims.state='pending'`) | **Yes** | Fenced to `absent` via `durable_rolling_resolve_absent()` under SQLite write lock after confirming no reservation |
| Committed claim (`rolling_claims.state='committed'`) | **Yes** | Only after `durable_rolling_release()` confirms flat exposure via `rolling_occupied()` |
| Reservation `reserved`/`accepted` | **Yes** | Filled → `committed` exposure; Canceled/Rejected → exposure released |
| Reservation `partial_fill` | **Yes** | Until fully filled or canceled; `apply_report()` adjusts reserved/committed |
| Reservation `unknown` | **Yes** | Until `reconcile()` returns `replayed` or `absent`; lost ACK keeps capacity |
| Guardian protective `claimed`/`unknown`/`partial`/`applied` | **Yes** | Until `reconcile_protection()` sets `reconciled` or `expired` |
| Verified exposure `ready` with zero external | **No** | Available for new admission |
| Verified exposure missing/stale/nonzero | **Yes** | Fresh authoritative evidence required |

### Critical Behavioral Notes

1. **Protective actions do not release on receipt alone** — `REPORT.md`: "A protective receipt alone does not release the slot: the synthetic closure case leaves it occupied until the canonical exposure reconciliation commits." The correction in `CLAUDE_REVIEW_COMPARISON.md` confirms `rolling_fixture_occupied` now includes non-reconciled protective statuses.

2. **Partial fills remain occupied** — `test_durable_rolling_partial_fill_remains_occupied` verifies this.

3. **Uncertain outcomes (`unknown`) retain capacity** — Lost acknowledgement, process crash before/after commit, storage failure during resolution all keep the slot occupied until explicit reconciliation.

4. **Release requires canonical flat evidence** — `durable_rolling_release()` calls `rolling_occupied()` which includes `verified_exposure` freshness checks. Stale evidence keeps account occupied even after claim release.

5. **Signal history persists after release** — `rolling_fixture_signal_history` includes all claims (except `absent`) AND all reservations. A released account still counts against its signal's per-signal limit (`signal_limit`).

---

## 4. Startup, Orphan-Claim Recovery, Monitoring, and Protection Requirements

### Startup / Installation
- `install_rolling_capacity(ledger, signal_limit=4)` — **must run before any admission**
- Checks initial occupancy via `rolling_occupied()`; fails if >10 (`rolling_initial_cap_exceeded`)
- Creates tables, views, triggers in one `BEGIN IMMEDIATE` transaction
- **Idempotent:** returns `denied/rolling_already_installed` if `rolling_claims` exists
- **No migration path** — disposable store only; existing data not supported

### Orphan-Claim Recovery (`durable_rolling_recover_pending()`)
- **Bounded offline caller API** — not an automatic background service
- Reads up to 100 pending claims in deterministic account/intent order
- For each: validates original request identity → calls `ledger.reconcile()` → if `absent`, acquires SQLite write lock → rechecks claim identity + reservation absence → fences to `absent`
- **Concurrent scans safe:** transaction recheck makes repeated absence resolution idempotent
- **Lost acknowledgement handling:** if reservation exists, returns `replayed` and keeps capacity occupied
- **Unknown/conflicting outcomes do not release** — requires retry or investigation
- **No TTL, no owner lease** — time alone never releases capacity
- **Evidence freshness not fabricated** — stale evidence keeps account occupied after fencing

### Monitoring
- **No background monitor implemented** — fixtures only
- Finite test: `test_durable_rolling_all_ten_occupied_protected_during_load` monitors 10 occupied through 20 attempts, reconciles 10 protective actions, no 5s writer deadline misses
- Paused fixture: `test_all_ten_occupied_are_monitored_and_protected_while_admission_paused` reads Guardian state and reconciles while admission fenced
- **Unverified:** always-running deployment monitor, unbounded arrival fairness, physical durability, sustained protection under continuing arrivals

### Protection
- **PriorityGuardianWriter** handles protective jobs in separate high-priority lane (8:1 protective:regular ratio)
- Protective jobs: `step_protection()` → `reconcile_protection()`
- Protective claims: `durable_rolling_claim()` for protective actions (separate from admission claims)
- `test_durable_protective_claim_process_crash_keeps_slot` verifies crash during protective claim retains slot
- **Writer deadline:** 5 seconds for protective jobs; `priority_queued_expired` if missed

### Gaps for Production Integration
| Requirement | Current State |
|-------------|---------------|
| Automatic recovery scheduler | **Not implemented** — manual/offline only |
| Operator workflow for unknown outcomes | **Not implemented** |
| Progress guarantee under lock contention | **Not provided** |
| Continuous monitoring service | **Not implemented** — finite fixtures only |
| Physical durability (power loss) | **Not proven** |
| Cross-process coordination beyond SQLite | **Not addressed** |

---

## 5. Schema Migration, Compatibility, Rollback, and Existing-Data Considerations

### Schema Changes (Fixture-Only)
```sql
-- Tables
CREATE TABLE rolling_fixture_clock (id INTEGER PRIMARY KEY CHECK(id=1), at TEXT NOT NULL, signal_limit INTEGER NOT NULL CHECK(signal_limit BETWEEN 1 AND 10)) STRICT;
CREATE TABLE rolling_claims (account TEXT NOT NULL, intent TEXT NOT NULL, digest TEXT NOT NULL, request BLOB NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','committed','absent','released')), PRIMARY KEY(account,intent), FOREIGN KEY(account) REFERENCES accounts(id)) STRICT;
CREATE TABLE rolling_rotation (id INTEGER PRIMARY KEY CHECK(id=1), roster TEXT NOT NULL, next_index INTEGER NOT NULL) STRICT;
CREATE TABLE rolling_rotation_signals (signal_id TEXT PRIMARY KEY, signal_digest TEXT NOT NULL, roster TEXT NOT NULL, start_index INTEGER NOT NULL) STRICT;

-- Views
CREATE VIEW rolling_fixture_occupied AS ...;
CREATE VIEW rolling_fixture_signal_history AS ...;

-- Triggers
CREATE TRIGGER rolling_claim_guard BEFORE INSERT ON rolling_claims ...;
CREATE TRIGGER rolling_admission_guard BEFORE INSERT ON reservations ...;
CREATE TRIGGER rolling_admission_claim AFTER INSERT ON reservations ...;
CREATE TRIGGER rolling_reservation_identity BEFORE UPDATE OF account,intent,request_digest,request ON reservations ...;
```

### Compatibility
- **No ALTER TABLE migration** — `install_rolling_capacity()` refuses if `rolling_claims` exists
- **No upgrade path** from earlier schema versions (`SCHEMA_VERSION`, `MANAGED_VERSION`, `INTEGRATED_VERSION`, `GUARDIAN_VERSION`)
- **CandidateLedger.initialize()** refuses non-empty databases
- **enable_account_management()** upgrades stopped candidate → managed schema only

### Rollback
- **No rollback procedure documented**
- Triggers and views cannot be cleanly removed without knowing dependent state
- `rolling_claims` state transitions are one-way: `pending` → `committed`/`absent` → `released`
- Dropping triggers would require exclusive database access and coordinated process shutdown

### Existing Data
- **Disposable store only** — benchmark creates fresh SQLite files per wave
- `rolling_occupied()` initial check fails if >10 accounts already occupied
- No provision for importing existing reservations, claims, or Guardian state
- Rotation cursor (`rolling_rotation.next_index`) not durably managed across restarts in prototype

### For Canonical Integration Would Require
1. **Schema migration ADR** (A01) with versioned upgrade path
2. **Data migration procedure** for existing reservations/claims
3. **Rollback procedure** with verified data integrity
4. **Rotation cursor durability** (currently `58b2447` added tables but "does not establish long-run or crash-interrupted fairness")
5. **Clock authority** — synthetic fixture clock (`lab.clock`) vs. production `Clock` port

---

## 6. Security and Operational Assumptions

### Trust Model (Explicitly Stated in REPORT.md)
| Assumption | Status |
|------------|--------|
| Cooperative clients only | **Required** — triggers not tamper-resistant |
| No process alters schema/claim tables | **Required** — outside fixture guarantee |
| SQLite file integrity protected | **Required** — installation/integrity protection needs review |
| Clock is trusted and synchronized | **Required** — synthetic in fixture; production needs `Clock` port |
| Physical power loss / hardware failure | **Not proven** |
| External observations >10 occupied | Recorded but pending admission blocked; guard cannot undo external positions |
| Deployment paths (all writers install guard) | **Needs independent review** |

### Processes That Can Modify Database/Schema
1. **Any process with file write access** to the SQLite file — can `DROP TRIGGER`, `DELETE FROM rolling_claims`, `UPDATE rolling_fixture_clock`
2. **Schema migration tools** — `CandidateLedger.initialize()`, `enable_account_management()`, `enable_guardian()`
3. **Direct SQL connections** — bypass Python entry points entirely
4. **Backup/restore operations** — may restore pre-guard state
5. **WAL mode / checkpointing** — not used (DELETE journal mode enforced)

### Operational Assumptions
- Single-writer SQLite (`BEGIN IMMEDIATE`, DELETE journal, EXTRA synchronous)
- `PriorityGuardianWriter` is the **only** writer in the fixture (one priority writer + up to 2 protective submitters)
- No concurrent maintenance during diagnostic waves
- Fixture clock (`lab.clock.at`) is synthetic and controllable
- 100 registered accounts + 2 auxiliary occupied + (mixed: 3 open + 2 breached) = max 107 roster accounts
- Signal limit: 4 new admissions per signal (configurable 1–10 in fixture)
- Occupancy cap: 10 accounts (hardcoded in trigger)

---

## 7. Tests and Evidence Still Needed for Safe Integration and Qualification

### Current Test Coverage (from REPORT.md, CLAUDE_REVIEW_COMPARISON.md, ORPHAN_RECOVERY.md)

| Test Suite | Passed | Scope |
|------------|--------|-------|
| Final guard focused | 272 | Bypass, 10/100 accounts, final-slot races, unclaimed entry points, duplicate signals, partial rollback, Guardian kill, partial fill, lost ACK, process exits |
| Orphan recovery | 60 | Concurrent sweeps, fresh admission after recovery, ACK loss, admission during recovery, unavailable state, stale evidence |
| Durable rotation | 47 | Rotation identity/concurrency, lost ACK, process crash, re-entry observation, protection during fenced wave |
| Broader dependency/benchmark/shadow/Guardian | 293 | Related existing tests |
| **Total unique passing** | **~300+** | Synthetic, offline, disposable stores only |

### Missing Evidence for Canonical Integration

| Category | Specific Gaps |
|----------|---------------|
| **Controlled benchmark** | No matched no-guard baseline; no percentage overhead measurement; unisolated host (shared CPU, memory, I/O) |
| **Live connectivity** | No broker connection; no MT5/NT8 adapter integration; no real market data |
| **Canonical risk change** | No modification to `phase-077-risk-state-redesign` modules; experiment is fixture-only in `benchmark_p77_arms.py` |
| **Production enforcement** | No mandatory trigger installation at ledger init; no access-control boundary |
| **Continuous monitoring** | No always-running monitor; no unbounded starvation proof; no sustained arrival fairness |
| **Physical durability** | No power-loss tests; no hardware failure tests; no WAL/recovery qualification |
| **Cross-process coordination** | Tests use separate processes but same file; no networked/clustered deployment |
| **Long-run fairness** | 20-signal test only; cursor not durably managed across restarts; roster changes denied |
| **100-account gate** | Diagnostic max 4-account signals; 100-account complete signal never measured |
| **Schema migration** | No upgrade/downgrade tests; no data migration tests |
| **Rollback** | No rollback procedure tested |
| **Clock authority** | Synthetic fixture clock vs. production `Clock` port not reconciled |
| **Security review** | No threat model for trigger bypass, schema alteration, clock manipulation |

### Required Before Integration
1. **Architecture Decision Record (A01)** for system-wide occupancy authority
2. **Schema migration plan** with versioned upgrades and rollback
3. **Controlled benchmark** with matched no-guard baseline on isolated hardware
4. **Continuous monitoring service** design and qualification
5. **Physical durability test plan** (power loss, disk failure, SQLite corruption)
6. **Security review** of trigger-based enforcement vs. centralized admission service
7. **Rotation cursor durability** implementation and crash-interrupted fairness proof
8. **Clock trust model** reconciliation with production `Clock` port

---

## 8. Four-Account Results vs. Existing 100-Account Performance Gate

### Existing Gate (ROADMAP.md, MASTER_BLUEPRINT.md)
- **Benchmark protocol:** Test 1/5/10/25/50/100 simulated accounts
- **Target:** Complete 100-account signal ≤ 500 ms (p95 implied)
- **Measurement:** Monotonic timestamps for decision, risk, queue, submission, ACK, fill separately
- **No performance target accepted until baseline reviewed**

### Experiment Results (REPORT.md, ROTATION_FOLLOWUP.md)

#### Diagnostic 05 (2 waves, 6 group sizes, clear/mixed)
| Scenario | Limit | Committed/Selected | Complete Waves | Signal Terminal p95 | Successful Offer p95 |
|----------|-------|-------------------|----------------|---------------------|----------------------|
| Clear | 4 | 8/8 | 2/2 | **237.44 ms** | 100.37 ms |
| Mixed | 4 | 8/8 | 2/2 | **242.18 ms** | 89.16 ms |
| Clear | 10 | 16/20 | 0/2 | 437.25 ms | 85.44 ms |
| Mixed | 10 | 10/20 | 0/2 | 284.36 ms | 81.59 ms |

#### Rotation Follow-up (4 waves)
| Scenario | Limit | Committed/Selected | Complete Waves | Complete Signal p95 |
|----------|-------|-------------------|----------------|---------------------|
| Clear | 4 | 16/16 | 4/4 | **453.62 ms** |
| Mixed | 4 | 16/16 | 4/4 | **665.61 ms** |
| Clear | 10 | 32/40 | 0/4 | — (incomplete) |
| Mixed | 10 | 20/40 | 0/4 | — (incomplete) |

### Critical Assessment

| Factor | Assessment |
|--------|------------|
| **Account count** | Max 4 new admissions per signal (10-account cap); 100-account signal never tested |
| **Wave count** | 2 waves (diagnostic 05) → nearest-rank p95 = max of 2 observations (not statistically valid) |
| **Complete waves** | 10-account limit: 0/2 complete waves (diagnostic 05); 0/4 (rotation follow-up) |
| **Signal composition** | 100 registered roster accounts, but only 4–10 selected per wave |
| **Selection included** | Signal time includes selection, offer construction, writer startup — not comparable to gate |
| **Protection concurrent** | 48–96 protective actions ran concurrently; not isolated measurement |
| **Host isolation** | None verified; shared CPU, memory, I/O |
| **Gate qualification** | **FAILS** — four-account results cannot support changing the 100-account 500 ms gate |

**Explicit statement from REPORT.md:** "Four accounts never qualify the existing complete 100-account 500 ms gate."

**Explicit statement from ROTATION_FOLLOWUP.md:** "Measurements are unisolated diagnostics, not qualification, and four accounts never qualify the existing complete 100-account 500 ms gate."

---

## 9. Confirmed Behavior vs. Proposed Changes vs. Unverified Assumptions

### ✅ Confirmed Behavior (Evidence in Reports)
| Behavior | Evidence |
|----------|----------|
| Python-only `RollingFixtureLedger` guard bypassed by `reserve_policy()` | `test_rolling_fixture_does_not_fence_other_canonical_entry_points` (intentional) |
| Installed SQLite trigger guard blocks all 4 canonical paths without pending claim | `test_installed_guard_blocks_unclaimed_entry_at_full_capacity` + per-path tests |
| Ten-account cap enforced via `rolling_admission_guard` trigger | 14/100 refusals audited at 10 occupied; 28 new refusals directly recorded 10 |
| Pending claim survives crash between claim and reservation | Process-crash tests before/after commit |
| Lost acknowledgement keeps capacity occupied | `test_durable_rolling_lost_ack_keeps_capacity_and_identity` |
| Absent original fenced under SQLite write lock; late insert rejected | `durable_rolling_resolve_absent()` + trigger |
| Protective actions do not release on receipt alone | `test_durable_rolling_release_after_confirmed_protective_cancel` (corrected) |
| Orphan recovery validates identity, reconciles, fences absent | 60 passing tests including concurrent/repeated sweeps |
| Rotation cursor advances once per signal; retries replay order | `durable_rolling_order()` + `rolling_rotation_signals` table |
| Duplicate signal with changed payload refused | `test_durable_rolling_duplicate_identity_with_changed_payload_is_refused` |

### 🔄 Proposed Changes (Not in Canonical Runtime)
| Change | Location | Status |
|--------|----------|--------|
| Fixture-only tables/views/triggers for rolling capacity | `benchmark_p77_arms.py:install_rolling_capacity()` | **Experimental only** |
| `durable_rolling_claim()` — hold slot before admission | `benchmark_p77_arms.py:277` | **Experimental only** |
| `durable_rolling_order()` — persistent rotation cursor | `benchmark_p77_arms.py:221` | **Experimental only** |
| `durable_rolling_resolve_absent()` — fence absent claims | `benchmark_p77_arms.py:335` | **Experimental only** |
| `durable_rolling_recover_pending()` — bounded offline recovery | `benchmark_p77_arms.py:367` | **Experimental only** |
| `durable_rolling_release()` — release after flat evidence | `benchmark_p77_arms.py:447` | **Experimental only** |
| `RollingFixtureLedger.reserve_rolling()` — Python precheck | `benchmark_p77_arms.py:525` | **Experimental only** |
| `rolling_fixture_route()` — deterministic rotation with cap | `benchmark_p77_arms.py:580` | **Experimental only** |

### ❓ Unverified Assumptions (Require Independent Review)
| Assumption | Risk if Wrong |
|------------|---------------|
| All admission paths use the guarded database file | Bypass → eleventh account admitted |
| No process alters schema/triggers after installation | Guard disabled → cap unenforced |
| Clock is synchronized and monotonic | Stale evidence → false occupancy or false admission |
| SQLite file integrity protected (no corruption) | Silent data loss or guard bypass |
| Writer is single `PriorityGuardianWriter` instance | Concurrent writers → race conditions |
| No concurrent maintenance during admission waves | Partial publication → inconsistent occupancy view |
| 10-account cap is appropriate for all portfolios | Over/under-admission |
| Signal limit (4) matches firm policy | Policy violation |
| Rotation cursor fairness over long runs | Starvation of some accounts |
| Recovery caller API invoked promptly | Stranded capacity |
| Physical durability not required | Data loss on power failure |
| Synthetic clock ≈ production `Clock` port | Timing violations in production |

---

## 10. Integration Path Assessment

### Option A: Fixture Promotion (Minimal)
Promote `benchmark_p77_arms.py` functions as opt-in experimental module.
- **Pros:** No canonical code change; isolated opt-in
- **Cons:** No system-wide enforcement; disposable store only; no migration
- **Verdict:** Does not satisfy Phase 7.7 "unbypassable transaction-time veto" (A04)

### Option B: Schema Integration (Moderate)
Add rolling tables/triggers to `GUARDIAN_VERSION` schema; make `install_rolling_capacity()` a standard ledger method.
- **Pros:** Enforced at SQLite level for all connections to that file
- **Cons:** Still per-file; no cross-database cap; migration required; trigger bypass via schema alteration
- **Requires:** ADR A01, schema migration plan, rollback procedure

### Option C: Centralized Admission Service (Architectural)
Single `AdmissionAuthority` process/service that all entry points must call; holds occupancy state.
- **Pros:** True system-wide cap; single source of truth; audit trail
- **Cons:** Major architecture change; latency hop; availability SLO; deployment complexity
- **Requires:** ADR A01, A05, A09; new service design; failover/recovery

### Option D: PolicyLedger-Level Enforcement (Code-Level)
Add occupancy check in `PolicyLedger._reserve()` before write transaction.
- **Pros:** Single code change; covers all Python entry points
- **Cons:** Bypassed by direct SQL; not transactional with reservation; race window
- **Verdict:** Insufficient for "unbypassable" requirement

### Recommended Next Steps
1. **Owner decision** on enforcement model (Option B vs C) via ADR A01
2. **Schema migration ADR** for rolling tables in `GUARDIAN_VERSION`+
3. **Controlled benchmark** on isolated hardware with matched baseline
4. **Continuous monitoring service** design (separate phase)
5. **Physical durability test plan** (separate phase)
6. **Security review** of trigger vs. centralized model
7. **Rotation cursor durability** implementation
8. **100-account gate measurement** before any performance claim

---

## 11. References and Evidence Index

| Document | Location | Commit |
|----------|----------|--------|
| Durable Rolling REPORT.md | `docs/research/phase-07-7-closure/durable-rolling/REPORT.md` | `ede231a` |
| Orphan Recovery | `docs/research/phase-07-7-closure/durable-rolling/ORPHAN_RECOVERY.md` | `ede231a` |
| Review Comparison | `docs/research/phase-07-7-closure/durable-rolling/CLAUDE_REVIEW_COMPARISON.md` | `ede231a` |
| Rotation Follow-up | `docs/research/phase-07-7-closure/durable-rolling/ROTATION_FOLLOWUP.md` | `58b2447` |
| Rolling Routing Prototype | `docs/research/phase-07-7-closure/scoped-revalidation/ROLLING_ROUTING.md` | `1c056a8` |
| Phase 7.7 Performance Closure (PR #28) | `docs/research/phase-07-7-closure/` | `6dfdb8c` |
| Implementation Sequence | `docs/research/phase-07-7-closure/IMPLEMENTATION_SEQUENCE.md` | `6dfdb8c` |
| Reuse Matrix | `docs/research/phase-07-7-closure/REUSE_MATRIX.md` | `6dfdb8c` |
| Root Cause Report | `docs/research/phase-07-7-closure/ROOT_CAUSE_REPORT.md` | `6dfdb8c` |
| Benchmark Arms (experiment) | `scripts/benchmark_p77_arms.py` | `ede231a` |
| Dependency Probes (tests) | `tests/integration/test_p77_dependency_probes.py` | `ede231a` |
| Canonical Ledger | `src/trishul/risk_authority/ledger.py` | `phase-077-risk-state-redesign` |
| Canonical Policy Ledger | `src/trishul/risk_authority/policy_ledger.py` | `phase-077-risk-state-redesign` |
| Canonical Guardian | `src/trishul/risk_authority/guardian.py` | `phase-077-risk-state-redesign` |
| Canonical Prepared Accounts | `src/trishul/risk_authority/prepared_accounts.py` | `phase-077-risk-state-redesign` |
| Canonical Priority Writer | `src/trishul/risk_authority/priority_writer.py` | `phase-077-risk-state-redesign` |
| Guardian Store (admission_guard) | `src/trishul/risk_authority/guardian_store.py` | `phase-077-risk-state-redesign` |
| Master Blueprint | `docs/MASTER_BLUEPRINT.md` | `main` |
| Roadmap | `docs/ROADMAP.md` | `main` |
| Architecture Decisions | `docs/ARCHITECTURE_DECISIONS.md` | `main` |
| Project Status | `docs/PROJECT_STATUS.md` | `phase-02-5-runtime-modernization` |

---

## 12. Report Location

This report is saved in the separate research worktree at:
**`../TRISHUL-V2-research-p77/P77_ROLLING_INTEGRATION_RESEARCH.md`**

The worktree is at `C:/Users/motwa/Downloads/TradingProjects/TRISHUL-p77-rolling-routing` on branch `research/p77-rolling-routing` at commit `ede231a`.

---

**End of Research Report**  
*No product code modified. No merge, push, broker connection, or architecture approval performed. Research only.*