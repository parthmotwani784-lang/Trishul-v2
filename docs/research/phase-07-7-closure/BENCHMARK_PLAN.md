# Phase 7.7 Closure — Controlled Benchmarking Plan

**Status**: Plan for Task 7; execution pending Task 3-6 implementation and Python 3.14.10 runtime.

**Requirements from brief**:
- Matched: 1 independent, 5 independent, 5 shared, 10 independent, 10 shared accounts
- Preserve: Original prospective eligibility denominator, ALL submitted offers, expired/delayed requests, every refusal category, signal-to-commit latency, offer-to-commit latency, complete signal latency, protective queue/claim latency, exact liabilities, restart recovery
- No advancement to 25/50/100 until focused evidence justifies it

---

## 1. Benchmark Matrix (Focused Gate)

| Test Cell | Accounts | Portfolio | Load | Maintenance | Waves | Repetitions |
|-----------|----------|-----------|------|-------------|-------|-------------|
| **F1** | 1 | Independent | Burst | No | 10 | 5 |
| **F2** | 5 | Independent | Burst | No | 10 | 5 |
| **F3** | 5 | Shared | Burst | No | 10 | 5 |
| **F4** | 10 | Independent | Burst | No | 10 | 5 |
| **F5** | 10 | Shared | Burst | No | 10 | 5 |
| **F6** | 1 | Independent | Burst | Yes | 10 | 5 |
| **F7** | 5 | Independent | Burst | Yes | 10 | 5 |
| **F8** | 5 | Shared | Burst | Yes | 10 | 5 |
| **F9** | 10 | Independent | Burst | Yes | 10 | 5 |
| **F10** | 10 | Shared | Burst | Yes | 10 | 5 |

**Total**: 10 cells × 5 reps = 50 runs (manageable)

---

## 2. Preserved Denominators & Refusal Categories

### Prospective Eligibility Denominator
- **Definition**: All offers where `offered_eligible() == True` at submission time
- **NOT** redefined to manufacture success
- Tracked per wave per repetition

### Refusal Categories (Exhaustive — from `admission_guard` + other paths)

| Category | Source | Must Report |
|----------|--------|-------------|
| `guardian_evidence_changed` | Evidence revision mismatch | ✅ |
| `admission_predecessor_changed` | Guardian sequence gap | ✅ |
| `checkpoint_not_current` | Checkpoint time mismatch | ✅ |
| `exposure_unavailable` / `guardian_exposure_unavailable` | Exposure state not ready | ✅ |
| `preflight_invalidated` | Cache miss / validation fail | ✅ |
| `write_contention` | Lock busy | ✅ |
| `prepared_state_unavailable` | PreparedAccounts cache miss | ✅ |
| `guardian_hold` | Policy/fence/kill/latch | ✅ |
| `guardian_portfolio_uncertain` | Shared_until / unresolved | ✅ |
| `guardian_stale_evidence` | State expired | ✅ |
| `guardian_quote_stale_or_changed` | Quote mismatch | ✅ |
| `guardian_internal_drawdown_buffer` | No drawdown room | ✅ |
| `risk_reconciliation_required` | Prior unknown | ✅ |
| `prior_commit_uncertain` | Earlier account unknown | ✅ |
| `busy` / `denied` (other) | All other reasons | ✅ |

### Latency Metrics (Per Offer, Per Wave)

| Metric | Definition | Reported As |
|--------|------------|-------------|
| **Signal-to-commit** | Signal emit → durable COMMIT | p50/p95/p99/max |
| **Offer-to-commit** | Offer created → durable COMMIT | p50/p95/p99/max |
| **Complete signal** | First offer → last commit in wave | p50/p95/p99/max |
| **Protective queue** | Protection enqueued → worker starts | p50/p95/p99/max |
| **Protective claim** | Worker starts → durable claim | p50/p95/p99/max |
| **First-last skew** | First commit - last commit in wave | ms |

---

## 3. Acceptance Targets (Unchanged)

| Target | Threshold | Measurement |
|--------|-----------|-------------|
| Eligible admissions | ≥ 99% | Committed / Eligible (per wave, aggregated) |
| Single-account admission p95 | ≤ 20 ms | F1, F6 (1 independent ± maintenance) |
| Complete 100-account signal | ≤ 500 ms | Extrapolated from F9/F10 (10 shared) |
| Protective starvation | Bounded | Max protective queue time ≤ 500ms illustrative |
| Risk/liability conservation | Exact | `check_liabilities()` passes |
| No duplicate execution | Zero | `guardian_admission_proofs` unique |
| Durable restart recovery | 100% | Reload ledger → state matches |

---

## 4. Benchmark Execution Script

```bash
# From worktree root with uv Python 3.14.10
cd C:/Users/motwa/Downloads/TradingProjects/TRISHUL-p77-performance

# Focused gate (10 cells)
for accounts in 1 5 10; do
  for shared in false true; do
    for quiet in false true; do
      uv run python scripts/benchmark_integrated_guardian.py \
        --revision $(git rev-parse HEAD) \
        --accounts $accounts \
        --positions 0 \
        ${shared:+--shared} \
        --mode manual \
        --writer coordinated \
        --traffic burst \
        --waves 10 \
        --repetitions 5 \
        ${quiet:+--quiet-evidence} \
        --out results/focused-${accounts}-${shared}-${quiet}.jsonl
    done
  done
done
```

**Note**: Use `--writer coordinated` (ContinuousRisk with PriorityGuardianWriter) as the canonical path matching production semantics.

---

## 5. Evidence Collection

### Per-Run Artifacts
- `results/focused-<config>.jsonl` — raw benchmark output
- `sqlite` database copy after each run — for `check_liabilities()` and restart recovery test

### Aggregated Report
```json
{
  "focused_gate": {
    "cells": 10,
    "repetitions": 5,
    "total_runs": 50,
    "cells_passed": N,
    "overall_admission_rate": X.XX,
    "single_account_p95_ms": Y.Y,
    "ten_account_signal_p95_ms": Z.Z,
    "protective_queue_p95_ms": A.A,
    "protective_claim_p95_ms": B.B,
    "max_writer_occupancy_ms": C.C,
    "liabilities_verified": true,
    "restart_recovery_verified": true,
    "refusal_breakdown": { ... }
  }
}
```

---

## 6. Restart Recovery Test (Per Cell)

```python
def test_restart_recovery(ledger_path):
    # After benchmark run completes
    ledger = GuardianLedger(ledger_path, clock, trust)
    trace["check_liabilities"](ledger)  # Exact conservation
    
    # Reload
    reloaded = GuardianLedger(ledger_path, clock, trust)
    
    # Guardian state must match
    for item in items:
        assert reloaded.guardian_state(item.request.session) == ledger.guardian_state(item.request.session)
    
    # All proofs recoverable
    with reloaded._connect() as db:
        count = db.execute("SELECT count(*) FROM guardian_admission_proofs").fetchone()[0]
        assert count == expected_committed_count
```

---

## 7. Open-Loop Saturation Test (Task 5 Integration)

After focused gate passes, run continuous saturation:

```bash
# Continuous admission submission (no pacing)
# Continuous protective submission (no pacing)  
# Measure: sustainable throughput, p99 latency, starvation
uv run python scripts/saturation_test.py \
  --accounts 10 --shared \
  --duration 60s \
  --admission-rate 100/s \
  --protective-rate 20/s
```

**Metrics**: Admission p99, protective queue p99, writer occupancy max, CPU/memory steady state.

---

## 8. Comparison Baseline (Must Match)

| Baseline | Value | Source |
|----------|-------|--------|
| Single-account admission p95 | 69.8ms | Segmented publication report |
| 5-shared admission rate | 15/25 = 60% | Segmented publication report |
| 10-shared admission rate | 35/50 = 70% | Segmented publication report |
| Protective claim p95 | 254.2ms | Segmented publication report |
| Max writer occupancy | 42.2ms | Segmented publication report |
| Liabilities exact | Pass | `check_liabilities()` |

**Goal**: Improve admission rate to ≥99% and single-account p95 to ≤20ms while NOT worsening protective latency beyond bounded threshold.

---

## 9. Regression Test Requirements

| Test | Scope | Must Pass |
|------|-------|-----------|
| Existing unit tests | All 753+ installed + 187 frozen V11 | ✅ |
| `test_guardian.py` regressions | All parametrized modes | ✅ |
| `diagnose.py` P0/P1/P2/P3 | Replicate diagnostic evidence | ✅ |
| `benchmark_integrated_guardian.py` | All writer modes | ✅ |
| Import boundary checks | Ruff/mypy strict | ✅ |
| Windows + Linux CI | Hosted evidence | ✅ |

---

## 10. Gating Rules

| Gate | Condition |
|------|-----------|
| Focused gate passed | All 10 cells: admission ≥99% (or documented exception), single p95 ≤20ms, liabilities exact, recovery verified |
| Protective starvation bounded | Max protective queue ≤ 500ms in focused + saturation tests |
| 100-account extrapolation | 10-shared p95 signal ≤ 50ms → 100-shared ≤ 500ms (linear scaling verified) |
| No regression | All existing tests pass; no new refusal categories introduced |
| Owner review | Evidence package presented for gate approval |

**No advancement to 25/50/100-account qualification until focused gate passed and owner authorizes.**