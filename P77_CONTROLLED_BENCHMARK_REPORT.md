# Phase 7.7 Controlled Benchmark Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Environment:** Offline, synthetic, unisolated (diagnostic only)  
**Status:** Controlled benchmark execution blocked — cannot run Python benchmarks in this environment

---

## Executive Summary

Controlled performance qualification has not been executed in this environment.
Diagnostic results from previous runs are available but are NOT acceptance
evidence. Controlled benchmarks require a dedicated isolated environment with
Python 3.14.11, pinned dependencies, and controlled resource conditions.

---

## Previous Diagnostic Results (Not Acceptance Evidence)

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

**Unisolated diagnostic; not acceptance evidence.**

---

## Controlled Benchmark Plan (Not Yet Executed)

When the pinned isolated environment is available, the following benchmarks
must be run with identical workload definitions, measurement boundaries, and
dedicated resource conditions.

### Workload Definitions

| Workload | Accounts | Admissions per Signal | Occupancy Cap |
|----------|----------|----------------------|---------------|
| Single-account | 1 | 1 | 10 |
| Five-account | 5 | 4 | 10 |
| Ten-account | 10 | 4 | 10 |
| 100 registered | 100 | 4 | 10 |

### Measurement Boundaries

**Start:** Receipt at canonical admission boundary  
**End:** Acknowledged durable commit  
**Included:** Queue waiting, eligibility checks, risk authorization, Guardian
checks, rolling occupancy enforcement, reservation, liability accounting,
transaction commit  
**Excluded:** Strategy computation, broker communication  
**Clock:** Real monotonic elapsed time

### Required Metrics

| Metric | Single (p95/p99) | 5-Account (p95/p99) | 10-Account (p95/p99) | 100 Registered |
|--------|------------------|---------------------|----------------------|----------------|
| Admission latency | ≤50 / ≤150 ms | ≤100 / ≤200 ms | ≤150 / ≤300 ms | Report separately |
| Eligible admission | ≥97% | ≥97% | ≥97% | ≥97% |
| Protective latency | — | — | — | Report separately |
| Deadline misses | 0 | 0 | 0 | 0 |
| CPU consumption | Report | Report | Report | Report |
| Memory consumption | Report | Report | Report | Report |
| SQLite contention | Report | Report | Report | Report |
| Storage growth | Report | Report | Report | Report |

### Benchmark Scenarios

1. **Single-account admission** — 1 account, repeated admissions
2. **Five-account admission** — 5 accounts, 4 per signal
3. **Ten-account admission** — 10 accounts, at-capacity
4. **100 registered accounts with rolling selection** — selection latency, rotation
5. **Admission while Guardian protection active** — protective actions concurrent
6. **Account replacement and rotation** — unavailable account replacement
7. **Recovery and admission contention** — crash recovery + new admissions
8. **At-capacity legitimate deferrals** — 10 occupied, new arrivals deferred
9. **Sustained bounded workload** — finite duration, continuous signals

---

## Blocker

| Blocker | Impact | Resolution |
|---------|--------|------------|
| Cannot run Python benchmarks | Controlled qualification not executed | Requires bash access, dedicated environment, Python 3.14.11 |

---

## Evidence Paths (When Available)

- Raw per-operation measurements: `C:/tmp/p77-benchmark-*.jsonl`
- Checksums: `C:/tmp/p77-benchmark-SHA256SUMS.txt`
- Environment details: Python version, SQLite version, dependency versions
