# Phase 7.7 Deferred Optimization Backlog

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Status:** Non-critical improvements deferred after Phase 7.7 integration approval

---

## Backlog Policy

Per the revised direction: canonical admission enforcement, denial classification,
and controlled performance qualification have been reclassified from deferred
optimization items to **mandatory closure requirements**. The remaining items
below are non-critical — they do not block Phase 7.7 integration approval.

---

## Reclassified Items (Now Mandatory Closure Requirements)

| Item | Previous Status | New Status | Reason |
|------|----------------|------------|--------|
| Canonical admission enforcement | Deferred | **MANDATORY** | Owner requires all admission paths guarded |
| Denial classification metrics | Deferred | **MANDATORY** | Required for 97% eligible admission target |
| Controlled performance qualification | Deferred | **MANDATORY** | Required for p95/p99 acceptance targets |

---

## Deferred Items (Non-Critical)

### DB-01: Signal History Pruning

**Description:** `rolling_rotation_signals` grows unbounded; no pruning logic exists.

**Impact:** Low — no measured storage pressure in offline tests.

**Effort:** Small

**Blocked by:** No production migration path yet

**Owner decision needed:** Yes — pruning policy must be defined

---

### DB-02: Physical Durability Testing

**Description:** No power-loss, disk-corruption, filesystem-failure, or WAL-integrity tests.

**Impact:** Medium — production deployment requires physical durability evidence.

**Effort:** Medium — requires power-loss test environment

**Blocked by:** No power-loss test environment available

**Owner decision needed:** Yes — environment approval

---

### DB-03: Clock Trust Validation

**Description:** NTP/PTP bounds, leap seconds, monotonic vs wall clock not tested.

**Impact:** Medium — stale-clock admission gap previously found.

**Effort:** Small — clock bounds testing

**Blocked by:** No authorized clock test environment

**Owner decision needed:** No — synthetic clock acceptable for experiment

---

### DB-04: Host Isolation / Concurrent Writer Contention

**Description:** Single-writer, unisolated host. Concurrent writer contention untested.

**Impact:** Medium — production may have multiple writers.

**Effort:** Medium — multi-process contention testing

**Blocked by:** No multi-writer test environment

**Owner decision needed:** No — documented as operational assumption

---

### DB-05: Broker Integration Testing

**Description:** All tests use synthetic offline fixtures; no live broker connection.

**Impact:** High — production requires broker integration, but outside Phase 7.7 scope.

**Effort:** Large — separate workstream

**Blocked by:** Owner authorization for live broker connection

**Owner decision needed:** Yes — separate authorization needed

---

### DB-06: Production Trust Boundary Enforcement

**Description:** Cap is currently a cooperative protocol. Production needs application-layer enforcement.

**Impact:** High — production deployment requires all admission paths to use guarded store.

**Effort:** Medium — code review + static check

**Blocked by:** Architecture selection approved; production migration not authorized

**Owner decision needed:** Yes — trust boundary model for production

---

### DB-07: Dedicated Research Virtual Environment

**Description:** The alphabetical `.pth` precedence workaround is insufficient. Need dedicated research venv with Python 3.14.11 baseline.

**Impact:** Medium — cross-worktree import contamination risk remains.

**Effort:** Small — venv creation + dependency install

**Blocked by:** Cannot create venv (bash restricted in current environment)

**Owner decision needed:** No — environment setup

---

### DB-08: Protective Latency Separate Instrumentation

**Description:** Protective latency not separately instrumented.

**Impact:** Low — protective actions all committed, 0 deadline misses.

**Effort:** Small — add latency metrics

**Blocked by:** No benchmark environment

**Owner decision needed:** No

---

### DB-09: Rotation Cursor Crash During Assignment

**Description:** Fairness not proven for crash between cursor read and write.

**Impact:** Low — cursor durability across restart tested; assignment crash unproven.

**Effort:** Small — targeted crash test

**Blocked by:** No test environment for assignment-phase crash

**Owner decision needed:** No

---

### DB-10: Static Checks and CI

**Description:** Ruff formatting, Linux-targeted mypy, CI checks unverified.

**Impact:** Low — code quality, not safety-critical.

**Effort:** Small — run in CI environment

**Blocked by:** No Linux/CI environment access

**Owner decision needed:** No

---

## Prioritization (Deferred Items Only)

| Priority | Item | Reason |
|----------|------|--------|
| P1 | DB-06 (Trust boundary) | Blocks production deployment |
| P1 | DB-07 (Research venv) | Prevents cross-worktree contamination |
| P2 | DB-02 (Physical durability) | Blocks production deployment |
| P2 | DB-01 (Signal pruning) | Long-run storage concern |
| P3 | DB-04 (Host isolation) | Multi-writer production concern |
| P3 | DB-03 (Clock trust) | Production readiness |
| P4 | DB-08 (Protective latency) | Observability |
| P4 | DB-05 (Broker integration) | Separate workstream |
| P5 | DB-09 (Cursor crash) | Edge case |
| P5 | DB-10 (Static checks) | Code quality |

---

## Review Cadence

Review backlog quarterly or after any production deployment decision.
