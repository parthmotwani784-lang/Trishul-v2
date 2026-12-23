# Phase 7.7 Revised Acceptance Criteria

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Environment:** Python 3.14.10, SQLite 3.53.1, Windows 11 (offline synthetic)

---

## Revision Rationale

Per the owner's revised direction, Phase 7.7 shifts from theoretical performance perfection to practical engineering closure. TRISHUL is a multi-account, risk-controlled algorithmic trading system — not an HFT platform. Financial safety and execution correctness take absolute priority over latency. Performance requirements may be relaxed where justified by operational evidence.

Previous targets (20 ms single-account p95, 500 ms 100-account complete signal) were derived from HFT-style optimization and do not align with TRISHUL's intended strategy frequencies and execution model.

---

## Non-Negotiable Safety Requirements (Do Not Relax)

| # | Requirement | Enforcement |
|---|-------------|-------------|
| SN-1 | Account-specific drawdown enforcement | Risk Authority authorization required |
| SN-2 | Risk Authority authorization | All admission paths must consult Risk Authority |
| SN-3 | Guardian protective actions | Guardian has final authority; cannot be bypassed |
| SN-4 | Multi-account isolation | No cross-account state leakage |
| SN-5 | Prop firm rule enforcement | All firm rules validated before execution |
| SN-6 | Duplicate execution prevention | Exactly-once durable reservation and execution state |
| SN-7 | Durable reservation state | Persistent across crashes and restarts |
| SN-8 | Lost acknowledgement reconciliation | Original request reconciled on reopen; `unknown` until resolved |
| SN-9 | Crash and restart recovery | Slot retained until reconciled; never released solely by time |
| SN-10 | Transaction consistency | Atomic batch admission; all-or-nothing rollback |
| SN-11 | Commit uncertainty handling | `unknown` outcome preserved when commit status ambiguous |
| SN-12 | Fail-closed behavior | Uncertain financial state defaults to rejection |

**None of the above may be relaxed for performance, simplicity, or any other reason.** No known safety-critical defects are acceptable for production promotion.

---

## Revised Performance Acceptance Targets (Proposed — Requires Evidence)

| Metric | Previous Target | Proposed Target | Justification |
|--------|----------------|-----------------|---------------|
| Single-account p95 latency | 20 ms | ≤ 75 ms | TRISHUL is not HFT; 75 ms accommodates SQLite trigger overhead + synthetic clock + protection logic while remaining well within typical strategy decision cycles (seconds to minutes) |
| Single-account p99 latency | Not specified | ≤ 150 ms | Allows for worst-case contention on single-host SQLite without jeopardizing strategy viability |
| Eligible signal admission rate | 99% | ≥ 95% | 5% headroom for legitimate risk denials, capacity deferrals, and infrastructure failures; denials must be classified, not hidden |
| Multi-account performance | Aggressive optimization | Practical workload-dependent limits | Performance scales with account count; limits are workload-dependent, not arbitrary |
| Memory | Maximum optimization | Bounded and sustainable | No unbounded growth; signal history growth must be addressed |
| CPU | Maximum optimization | Stable with sufficient operational headroom | Headroom for protective actions and recovery |
| Practical execution latency | Ultra-low | Sufficient for strategy frequencies | Latency must be sufficient for intended execution model, not minimal |

---

## Signal Admission Classification

For admission rate measurement, signals must be classified into mutually exclusive categories:

| Category | Counts Toward Admission Rate | Notes |
|----------|------------------------------|-------|
| Successfully admitted eligible signals | Yes (numerator) | Signal admitted and durable |
| Legitimate risk or policy denials | No (excluded from denominator) | Guardian/Risk Authority denial; not a performance failure |
| Expired or stale signals | No (excluded from denominator) | Signal past validity; not eligible |
| Capacity-related deferrals | No (counted separately) | At occupancy cap; system functioning correctly |
| Infrastructure failures | No (counted separately) | System defect; not signal rejection |
| Transaction contention | No (counted separately) | Concurrent access conflict; system functioning |
| Internal race conditions | No (counted separately) | System defect; must be fixed |
| Unexpected loss of eligible opportunities | No (counted as defect) | Signal lost without legitimate reason; safety concern |

**The proposed 95% target is NOT permission to silently lose 5% of valid trading opportunities.** Denials must be classified and denominators must be explicit.

**Correct formula:**
```
Eligible Signal Admission Rate = Admitted Eligible Signals / Eligible Signals Submitted
```
Where `Eligible Signals Submitted` = Total Submitted − (Legitimate Risk Denials + Expired/Stale + Capacity Deferrals)

---

## Measurement Boundaries (Identical Across All Workloads)

| Boundary | Definition |
|----------|------------|
| Start | Signal receipt at admission entry point |
| End | Durable commit acknowledged to caller |
| Includes | Trigger evaluation, claim insertion, reservation, liability accounting, protection check |
| Excludes | Strategy decision time, broker communication, external API calls |
| Clock | Monotonic clock; synthetic fixture clock acceptable for offline |
| Isolation | Single process, single writer; concurrent contention measured separately |
| Repetitions | Minimum 20 waves per configuration; report p50/p95/p99/max |

---

## Acceptance Thresholds by Account Count

| Account Count | Workload | p50 | p95 | p99 | Admission Rate |
|---------------|----------|-----|-----|-----|----------------|
| 1 | Single admission | — | ≤ 75 ms | ≤ 150 ms | ≥ 95% eligible |
| 5 | Multi-account admission | — | ≤ 100 ms | ≤ 200 ms | ≥ 95% eligible |
| 10 | At-capacity admission | — | ≤ 150 ms | ≤ 300 ms | ≥ 95% eligible |
| 10 | Protective actions under load | — | — | — | 0 deadline misses |

---

## Evidence Requirements

Before any acceptance claim:

1. All safety-critical regression tests pass (zero failures)
2. All rolling-account functional tests pass
3. Benchmark run in pinned environment (Python 3.14.11, dedicated research venv)
4. Identical measurement boundaries across all workloads
5. Raw results retained; failures not suppressed
6. Unisolated results labeled as diagnostic
7. Denial classification explicit with denominators
8. No legitimate trading opportunity hidden by metric redefinition

---

## Gate Status (Current)

| Gate | Specified | Measured | Status |
|------|-----------|----------|--------|
| Single-account p95 | ≤ 75 ms (proposed) | ~37–100 ms (diagnostic) | PENDING — diagnostic only |
| Single-account p99 | ≤ 150 ms (proposed) | Not measured | PENDING |
| Eligible signal admission | ≥ 95% (proposed) | Not classified | PENDING — denial classification needed |
| 100-account complete signal | 500 ms (previous) | Not applicable | REMOVED — replaced by per-account targets above |

**Previous 20 ms single-account gate is superseded by the proposed ≤ 75 ms target.** If the owner prefers a different value, document as a proposal for review.

---

## Stop Condition

If the selected architecture meets all safety requirements and the revised performance targets:
- Stop further performance optimization
- Freeze architectural design
- Document remaining non-critical improvements as backlog (`P77_DEFERRED_OPTIMIZATION_BACKLOG.md`)
- Prepare Phase 7.7 for integration approval

If a target remains unmet:
- Explain actual operational and financial impact
- Recommend either focused correction or justified target revision
- Do not continue experimenting indefinitely
