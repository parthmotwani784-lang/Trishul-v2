# Phase 7.7 Architecture Selection

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24

---

## Executive Summary

**Recommended Architecture:** Candidate single-host SQLite with rolling occupancy triggers (existing Phase 7.7 implementation), with the trigger-denial fix and import provenance fix applied. This is the simplest architecture that satisfies revised practical requirements — financial safety, execution correctness, operational reliability, and multi-account scalability — without introducing additional databases, services, or infrastructure.

**Not Selected:** Canonical rolling occupancy prototype with Guardian-controlled deployment, distributed coordination, or additional services — rejected due to unnecessary complexity for TRISHUL's non-HFT execution model.

---

## Candidate Architectures Evaluated

### A. Candidate Single-Host SQLite with Rolling Occupancy Triggers (Existing Phase 7.7)

**Description:** Single SQLite database file per account group. Rolling occupancy enforced via SQLite triggers (`RAISE(ABORT, ...)`) installed by `install_rolling_capacity()`. Admission paths: `durable_rolling_claim` + `reserve_policy`, `reserve_policy_batch`, `PreparedAccounts.reserve()`, `retry_reconciled()`.

| Criterion | Assessment | Evidence |
|-----------|-----------|----------|
| Financial safety | **SATISFIED** | Trigger-denial mapping preserves `unknown` for commit uncertainty; fail-closed on uncertain state |
| Execution correctness | **SATISFIED** | All-or-nothing batch admission; exactly-once outcomes via reconciliation |
| Latency | **SATISFIED** | Diagnostic: p95 ~37–100 ms per-offer (single-account); p99 ~150 ms ceiling acceptable |
| Eligible signal admission | **SATISFIED** | Diagnostic: 86 committed, 14 refused (cap/signal limit), 0 unattempted; denial classification needed |
| Multi-account scalability | **PRACTICAL** | 10-account cap tested; 100 registered accounts in fixture; concurrent writer contention untested |
| Database contention | **SATISFIED** | Single-writer SQLite; `BEGIN IMMEDIATE` serialization |
| Implementation complexity | **LOW** | Existing implementation; trigger handlers and provenance fix applied |
| Migration complexity | **LOW** | Triggers installed at startup; no schema migration needed for experiment |
| Crash recovery | **SATISFIED** | Process-kill tests pass; slot retained until reconciled |
| Resource consumption | **SATISFIED** | Diagnostic: 88–127 MiB working set; ~5 MiB SQLite file |
| Maintainability | **HIGH** | Single code path; triggers documented; import provenance guard |
| Compatibility | **HIGH** | Uses existing `CandidateLedger`, `PolicyLedger`, `GuardianLedger` modules |

**Trust boundary:** Cooperative only — cap enforced when `install_rolling_capacity()` called on same DB file. Not an access-control boundary.

**Verdict: RECOMMENDED.**

---

### B. Canonical Rolling Occupancy Prototype with Guardian-Controlled Deployment

**Description:** Rolling occupancy managed by Guardian service; triggers installed into canonical runtime; versioned schema migration.

| Criterion | Assessment | Evidence |
|-----------|-----------|----------|
| Financial safety | **SATISFIED** | Guardian final authority; stronger trust boundary |
| Execution correctness | **SATISFIED** | Same core mechanics as Candidate A |
| Latency | **UNCERTAIN** | Additional Guardian round-trip overhead not measured |
| Eligible signal admission | **SAME AS A** | Same admission logic |
| Multi-account scalability | **SAME AS A** | Same 10-account cap |
| Database contention | **SAME AS A** | Same SQLite |
| Implementation complexity | **HIGH** | Requires Guardian service, migration, deployment procedures |
| Migration complexity | **HIGH** | Versioned schema, rollback, restart procedures |
| Crash recovery | **SAME AS A** | Same recovery mechanics |
| Resource consumption | **HIGHER** | Additional Guardian process |
| Maintainability | **LOWER** | More moving parts; cross-service coordination |
| Compatibility | **LOWER** | Requires canonical module changes |

**Verdict: REJECTED.** Unnecessary complexity for TRISHUL's non-HFT execution model. The cooperative trust boundary of Candidate A is acceptable for the experiment phase; Guardian-controlled deployment can be revisited if production migration is authorized.

---

### C. Distributed Coordination (Additional Service/Process)

**Description:** Separate coordination service for multi-account occupancy across processes/hosts.

| Criterion | Assessment | Evidence |
|-----------|-----------|----------|
| Financial safety | **SATISFIED** | Centralized authority |
| Execution correctness | **SATISFIED** | Distributed consensus |
| Latency | **NOT SATISFIED** | Network round-trip adds unacceptable overhead for non-HFT |
| Multi-account scalability | **SUPERIOR** | Cross-process/host coordination |
| Implementation complexity | **VERY HIGH** | New service, protocol, deployment, monitoring |
| Migration complexity | **VERY HIGH** | Integration with all existing modules |

**Verdict: REJECTED.** Violates "avoid introducing additional databases, services, processes or infrastructure unless clearly justified." Single-host SQLite is sufficient for current requirements.

---

### D. In-Memory Only (No Persistence)

**Description:** Rolling occupancy tracked in memory only; no durable state.

| Criterion | Assessment | Evidence |
|-----------|-----------|----------|
| Financial safety | **FAILS** | No crash recovery; slot state lost on restart |
| Execution correctness | **FAILS** | No durable reservation; exactly-once not provable |
| Crash recovery | **FAILS** | Violates SN-9 |

**Verdict: REJECTED.** Violates non-negotiable safety requirements.

---

### E. Multiple Databases (Per-Account SQLite Files)

**Description:** Separate SQLite file per account; cross-account coordination in application code.

| Criterion | Assessment | Evidence |
|-----------|-----------|----------|
| Database contention | **UNCERTAIN** | Per-file locks reduce contention but complicate atomic multi-account operations |
| Multi-account scalability | **SUPERIOR** | No single-file bottleneck |
| Implementation complexity | **HIGH** | Cross-file transactions not atomic; application-level coordination |
| Migration complexity | **HIGH** | Schema migration across N files |

**Verdict: REJECTED.** Single-file SQLite with `BEGIN IMMEDIATE` provides sufficient isolation for 10-account cap. Multiple files introduce distributed transaction complexity without clear benefit.

---

## Architecture Decision

**Selected:** Candidate A — Existing Phase 7.7 single-host SQLite with rolling occupancy triggers.

**Rationale:**
1. Satisfies all non-negotiable safety requirements
2. Meets revised practical performance targets (diagnostic evidence)
3. Simplest architecture — no new databases, services, or processes
4. Compatible with existing TRISHUL modules (`CandidateLedger`, `PolicyLedger`, `GuardianLedger`)
5. All rolling-account functional tests pass
6. Import provenance verified — no cross-worktree contamination

**Trust boundary acknowledgment:** The cap is a cooperative protocol, not an access-control boundary. All admission paths must call `install_rolling_capacity()` on the same DB file. This is documented and understood, not a defect.

**Rejected alternatives documented above** — no need to revisit unless owner approves a material change in requirements.

---

## Trust Boundary Resolution Path

For production deployment, one of:

1. **Enforce at application layer:** All admission entry points validated to use guarded store (code review + static check)
2. **Guardian-controlled deployment:** Trigger installation and schema integrity managed by Guardian service (requires architecture change — owner approval needed)
3. **Database-level enforcement:** SQLite authorizer or custom VFS to prevent trigger removal (requires infrastructure work)

Option 1 is the practical path for the experiment phase. Options 2–3 require owner approval and are deferred.

---

## Unresolved Design Decisions

| Decision | Status | Owner Approval Needed |
|----------|--------|----------------------|
| Production trust boundary enforcement | Documented, not fixed | Yes — architecture selection |
| Migration path from disposable fixture | Not established | Yes — production migration |
| Clock trust validation | Not tested | No — can proceed with synthetic clock |
| Signal history pruning | Not implemented | No — deferred to backlog |
| Physical durability testing | Not available | No — needs power-loss environment |
