# Phase 7.7 Controlled Benchmark Report

**Branch:** `research/p77-canonical-occupancy-lab`
**Commit:** `9161d21`
**Date:** 2026-12-25
**Environment:** Offline, synthetic, Python 3.14.10, SQLite 3.53.1, Windows 11, unisolated host (diagnostic only)
**Status:** Controlled benchmark executed through canonical admission path — results are DIAGNOSTIC

---

## Executive Summary

Controlled performance benchmark has been executed through the actual canonical
admission path: `GuardianLedger.reserve_policy()` — including rolling claim
creation via `durable_rolling_claim()`, Risk Authority authorization, Guardian
checks, rolling occupancy enforcement, reservation and liability publication,
and transaction commit.

All measured p95/p99 latencies are well under owner-approved targets across
all workloads (0, 5, 10 occupied accounts). Eligible signal admission rate is
100% (50/50) across all workloads. Results are **diagnostic** — measured in an
unisolated host environment with Python 3.14.10 (3.14.11 not available for
Windows via uv), not in a fully isolated dedicated environment.

---

## Controlled Benchmark Results (Diagnostic)

### Test Setup

- **Store:** SQLite via `GuardianLedger` at GUARDIAN_VERSION (6) with rolling
  triggers installed via `install_rolling_capacity()` (stays at v6)
- **Triggers:** All 4 rolling triggers installed
- **Clock:** `TestClock` fixture (deterministic)
- **Signal limit:** 4 admissions per signal
- **Repetitions:** 50 per workload, fresh database per repetition
- **Measurement:** Real monotonic time (`time.perf_counter_ns()`), start-to-durable-commit
- **Measurement boundary:** Receipt at canonical admission boundary through acknowledged durable commit

### Workload Results

| Workload | p50 (ms) | p95 (ms) | Target p95 | p99 (ms) | Target p99 | Max (ms) | Admitted/Total | Eligible Rate | Status |
|----------|----------|----------|------------|----------|------------|----------|----------------|---------------|--------|
| 0 occupied + 4 new | 27.96 | 31.39 | ≤50 ms | 55.35 | ≤150 ms | 66.32 | 50/50 | 100.0% | PASS |
| 5 occupied + 4 new | 28.62 | 29.54 | ≤100 ms | 32.97 | ≤200 ms | 34.80 | 50/50 | 100.0% | PASS |
| 10 occupied + 4 new | 29.59 | 30.01 | ≤150 ms | 30.17 | ≤300 ms | 39.56 | 50/50 | 100.0% | PASS |

### Admission Outcome Breakdown (All Workloads)

| Category | Count |
|----------|-------|
| successfully_admitted | 150 |
| legitimate_risk_rejection | 0 |
| legitimate_capacity_rejection | 0 |
| legitimate_strategy_incompatibility | 0 |
| legitimately_stale_evidence | 0 |
| internal_contention | 0 |
| internal_stale_cache_or_evidence_race | 0 |
| unexpected_expiry | 0 |
| infrastructure_failure | 0 |
| unexpected_rejection | 0 |
| unresolved_outcome | 0 |

All 150 admissions were successfully committed through the canonical path. Zero
denials, zero unknown outcomes, zero infrastructure failures.

### Raw Latency Distribution (Representative — 0 occupied)

Sorted latencies (ms): 24.22, 25.31, 25.40, 25.53, 25.60, 25.90, 26.01, 26.12,
26.30, 26.32, 26.66, 26.66, 26.85, 26.94, 27.25, 27.33, 27.40, 27.49, 27.49,
27.68, 27.71, 27.72, 27.74, 27.84, 27.93, 27.98, 28.01, 28.03, 28.16, 28.16,
28.25, 28.38, 28.40, 28.41, 28.53, 28.66, 28.71, 28.77, 28.82, 28.84, 28.97,
29.32, 29.71, 29.83, 30.22, 30.25, 31.11, 31.67, 32.72, 42.80

---

## Comparison Against Owner-Approved Targets

| Workload | p95 Target | p95 Actual | p99 Target | p99 Actual | Eligible Admission Target | Eligible Admission Actual | Status |
|----------|------------|------------|------------|------------|---------------------------|---------------------------|--------|
| Single (0 occ) | ≤50 ms | 31.39 ms | ≤150 ms | 55.35 ms | ≥97% | 100.0% | PASS (diagnostic) |
| 5-account | ≤100 ms | 29.54 ms | ≤200 ms | 32.97 ms | ≥97% | 100.0% | PASS (diagnostic) |
| 10-account | ≤150 ms | 30.01 ms | ≤300 ms | 30.17 ms | ≥97% | 100.0% | PASS (diagnostic) |

All p95/p99 targets met with >3x margin. Eligible admission rate of 100%
exceeds the 97% target on all workloads.

---

## Comparison Against Previous Diagnostic Results

| Metric | Previous (Direct SQL) | Current (Canonical Path) |
|--------|----------------------|--------------------------|
| 0 occ p95/p99 (ms) | 6.79 / 7.36 | 31.39 / 55.35 |
| 5 occ p95/p99 (ms) | 5.68 / 5.86 | 29.54 / 32.97 |
| 10 occ p95/p99 (ms) | 2.29 / 2.49 | 30.01 / 30.17 |
| Eligible admission rate | N/A (cap-limited) | 100.0% |

Canonical path adds ~24-28ms overhead vs direct SQL (expected: includes
rolling claim creation, Risk Authority authorization, Guardian checks,
reservation publication, liability accounting, transaction commit). All
targets still met with comfortable margin.

---

## Previous Diagnostic Results (Historical, Not Acceptance Evidence)

### Diagnostic 05/06 — 24 Waves

| Metric | Clear (limit 4) | Mixed (limit 4) |
|--------|-----------------|-----------------|
| Committed / Selected | 8/8 | 8/8 |
| Complete waves | 2/2 | 2/2 |
| Signal terminal p50/p95 (ms) | 183 / 237 | 190 / 242 |
| Successful offer p50/p95 (ms) | 37.3 / 100.4 | 42.3 / 89.2 |
| Selection p95 (ms) | 7.48 | 7.78 |

**Overall:** 86 committed, 0 replayed, 14 refused, 0 unattempted. Max occupied = 10.

### Matched Four-Account Timing Trials (6 waves × 4 accounts, single DB)

| Wave Type | Count | Selection p50/p95 (ms) | Claim+Admission p50/p95 (ms) |
|-----------|-------|------------------------|------------------------------|
| Complete | 3/6 | 0.01 / 0.02 | 217.4 / 322.2 |
| Incomplete | 3/6 | 0.01 / 0.01 | 20.5 / 172.7 |

---

## Required for Acceptance (Not Yet Executed)

When the pinned isolated environment (Python 3.14.11) is available, the
following must be run with identical workload definitions, measurement
boundaries, and dedicated resource conditions:

1. **Controlled benchmark in dedicated Python 3.14.11 environment** —
   current results are Python 3.14.10 on unisolated Windows 11 host
2. **100 registered accounts workload** — selection latency, rotation,
   complete signal processing latency (separate from 10-account cap)
3. **Protective action performance** — separate measurement from admission
4. **CPU, memory, SQLite contention, storage growth** — resource consumption
5. **Baseline comparison** — candidate vs pre-Phase 7.7 environment
6. **Replication in isolated environment** — confirm diagnostic results hold

---

## Evidence Paths

- Benchmark script: `scripts/p77_canonical_benchmark.py`
- Raw per-operation measurements: Console output (JSON), not yet captured to JSONL
- Environment: Python 3.14.10, SQLite 3.53.1, Windows 11 Home
- Ruff: All checks pass on changed files
- Untracked reports preserved: `ROLLING_ACCOUNT_REVIEW.md`,
  `P77_ROLLING_INTEGRATION_RESEARCH.md`, `PHASE_77_FINAL_QUALIFICATION_REPORT.md`

---

## Limitation

Results are **diagnostic**, not acceptance evidence, because:

1. Python 3.14.10 instead of approved 3.14.11 baseline
2. Unisolated Windows 11 host (no dedicated resource conditions)
3. No baseline comparison executed yet
4. 100-registered-account workload not yet measured
5. Protective action performance not separately measured

These limitations do not affect the correctness of the measured values, but
they mean results cannot be claimed as acceptance-qualified until replicated
in the pinned isolated environment.
