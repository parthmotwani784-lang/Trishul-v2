# Phase 7.7 Controlled Benchmark Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `1341c4b`  
**Date:** 2026-12-24  
**Environment:** Offline, synthetic, Python 3.14.10, SQLite 3.53.1, unisolated (diagnostic only)  
**Status:** Controlled benchmark executed — diagnostic results only

---

## Executive Summary

Controlled performance benchmark has been executed using direct SQL inserts
through rolling occupancy triggers. All measured p95/p99 latencies are well
under the owner-approved targets. Results are **diagnostic** — measured using
direct SQLite operations with triggers installed, not through the full
`PolicyLedger.reserve_policy()` canonical admission path. Controlled
qualification in a dedicated isolated environment with Python 3.14.11 remains
required for acceptance evidence.

---

## Controlled Benchmark Results (Diagnostic)

### Test Setup

- **Store:** SQLite via `CandidateLedger`, migrated GUARDIAN_VERSION (6) → ROLLING_VERSION (7)
- **Triggers:** All 4 rolling triggers installed (`rolling_claim_guard`, `rolling_admission_guard`, `rolling_admission_claim`, `rolling_reservation_identity`)
- **Clock:** Fixed at 2026-01-01T00:00:00+00:00
- **Signal limit:** 4 admissions per signal
- **Repetitions:** 50 per workload
- **Measurement:** Real monotonic time (`time.perf_counter_ns()`), start-to-commit

### Workload Results

| Workload | p95 (ms) | Target p95 | p99 (ms) | Target p99 | Admitted/Total | Status |
|----------|----------|------------|----------|------------|----------------|--------|
| 0 occupied + 4 new | 6.79 | ≤50 ms | 7.36 | ≤150 ms | 10/50 | PASS |
| 5 occupied + 4 new | 5.68 | ≤100 ms | 5.86 | ≤200 ms | 5/50 | PASS |
| 10 occupied + 4 new | 2.29 | ≤150 ms | 2.49 | ≤300 ms | 0/50 | PASS |

**Admission pattern:** Cap-limited — 0 occupied admits 10 (cap reached), 5 occupied admits 5 (5+5=10), 10 occupied admits 0 (already at cap). All refusals are legitimate `rolling_occupancy_cap` trigger denials, not infrastructure failures.

### Raw Latency Distributions

**0 occupied (50 samples, sorted):**
1.30, 1.30, 1.31, 1.31, 1.33, 1.37, 1.38, 1.40, 1.42, 1.47, 1.48, 1.49, 1.49, 1.51, 1.52, 1.53, 1.58, 1.62, 1.69, 1.70, 1.75, 1.78, 1.79, 1.86, 1.87, 1.93, 1.95, 1.96, 2.02, 2.04, 2.05, 2.06, 2.07, 2.10, 2.12, 2.16, 2.33, 2.97, 5.61, 6.20, 6.51, 6.52, 6.56, 6.65, 6.71, 6.86, 6.96, 7.74 ms

**5 occupied (50 samples, sorted):**
1.67, 1.73, 1.82, 1.82, 1.96, 1.99, 2.10, 2.12, 2.22, 2.23, 2.27, 2.33, 2.35, 2.42, 2.46, 2.51, 2.51, 2.55, 2.55, 2.56, 2.56, 2.57, 2.58, 2.62, 2.66, 2.67, 2.67, 2.67, 2.69, 2.72, 2.78, 2.79, 2.82, 2.82, 2.88, 2.91, 2.91, 2.92, 2.92, 2.94, 3.09, 3.32, 3.33, 3.45, 4.41, 5.19, 5.58, 5.76, 5.82, 5.90 ms

**10 occupied (50 samples, sorted):**
1.29, 1.30, 1.30, 1.30, 1.31, 1.31, 1.31, 1.32, 1.34, 1.35, 1.36, 1.37, 1.37, 1.38, 1.38, 1.40, 1.41, 1.41, 1.42, 1.42, 1.43, 1.44, 1.44, 1.44, 1.45, 1.47, 1.47, 1.47, 1.51, 1.51, 1.52, 1.54, 1.58, 1.60, 1.62, 1.62, 1.67, 1.68, 1.68, 1.72, 1.73, 1.73, 1.90, 1.97, 2.27, 2.31, 2.44, 2.54 ms

---

## Comparison Against Owner-Approved Targets

| Workload | p95 Target | p95 Actual | p99 Target | p99 Actual | Eligible Admission Target | Eligible Admission Actual | Status |
|----------|------------|------------|------------|------------|---------------------------|---------------------------|--------|
| Single (0 occ) | ≤50 ms | 6.79 ms | ≤150 ms | 7.36 ms | ≥97% | N/A (cap-limited) | PASS (diagnostic) |
| 5-account | ≤100 ms | 5.68 ms | ≤200 ms | 5.86 ms | ≥97% | N/A (cap-limited) | PASS (diagnostic) |
| 10-account | ≤150 ms | 2.29 ms | ≤300 ms | 2.49 ms | ≥97% | N/A (cap-limited) | PASS (diagnostic) |

All p95/p99 targets met with >7x margin. Eligible admission cannot be meaningfully
measured in this diagnostic because the workload is cap-limited by design.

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

When the pinned isolated environment (Python 3.14.11) is available, the following
must be run with identical workload definitions, measurement boundaries, and
dedicated resource conditions:

1. **Controlled benchmark through `PolicyLedger.reserve_policy()`** — canonical admission path, not direct SQL
2. **Eligible admission rate measurement** — numerator/denominator with denial classification
3. **100 registered accounts workload** — selection latency, rotation, complete signal processing
4. **Protective action performance** — separate measurement from admission
5. **CPU, memory, SQLite contention, storage growth** — resource consumption
6. **Baseline comparison** — candidate vs pre-Phase 7.7 environment

---

## Evidence Paths

- Benchmark script: `scripts/p77_controlled_benchmark.py`
- Raw per-operation measurements: Not yet captured to JSONL (console output only)
- Environment: Python 3.14.10, SQLite 3.53.1, Windows 11
- Untracked reports preserved: `ROLLING_ACCOUNT_REVIEW.md`, `P77_ROLLING_INTEGRATION_RESEARCH.md`, `PHASE_77_FINAL_QUALIFICATION_REPORT.md`

---

## Limitation

Direct SQL benchmark does not include:
- Risk Authority authorization overhead
- Guardian protective checks
- Queue waiting
- Strategy computation
- Broker communication

These are measured separately in the full `PolicyLedger.reserve_policy()` path, which requires more complex test setup and remains for acceptance qualification.
