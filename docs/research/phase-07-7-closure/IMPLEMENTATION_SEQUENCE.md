# Phase 7.7 Closure — Minimal Implementation Sequence

**Status**: Recommended sequence based on Tasks 1-6 research; requires owner review before any code changes.

**Principle**: Minimal changes to existing infrastructure. No new modules, no semantic changes to Guardian authorization. All changes on branch `feature/p77-performance-closure` (draft PR #28).

---

## Phase 0: Prerequisites (Complete)

- [x] Task 1: Reuse Matrix — `docs/research/phase-07-7-closure/REUSE_MATRIX.md`
- [x] Task 2: Root-Cause Report — `docs/research/phase-07-7-closure/ROOT_CAUSE_REPORT.md`
- [x] Task 3: Latency Breakdown — `docs/research/phase-07-7-closure/LATENCY_BREAKDOWN.md`
- [x] Task 4: Shadow Guardian Contract — `docs/research/phase-07-7-closure/SHADOW_GUARDIAN_CONTRACT.md` (proposal only)
- [x] Task 5: Transaction/Scheduler Research — `docs/research/phase-07-7-closure/TRANSACTION_SCHEDULER_RESEARCH.md`
- [x] Task 6: Partitioning Research — `docs/research/phase-07-7-closure/GUARDIAN_PARTITIONING_RESEARCH.md`
- [x] Task 7: Benchmark Plan — `docs/research/phase-07-7-closure/BENCHMARK_PLAN.md`

---

## Phase 1: Core Transaction Fixes (Week 1-2)

### 1.1 Savepoint Group Commit in PolicyLedger
**File**: `src/trishul/risk_authority/policy_ledger.py`
**Change**: Add `_commit_policy_group()` using SQLite SAVEPOINT
**Impact**: Single COMMIT per batch, per-account outcomes preserved

```python
# New method in PolicyLedger
def _commit_policy_group(self, checked, keys, plans, strict=True, evaluate_missing=()):
    with self._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            outcomes = []
            uncertain = False
            for admission, key, plan in zip(checked, keys, plans):
                if uncertain:
                    outcomes.append(LedgerResult("busy", "prior_commit_uncertain"))
                    continue
                sp = f"sp_{key[:8]}"
                db.execute(f"SAVEPOINT {sp}")
                try:
                    result = self._reserve_single(db, admission, key, plan)
                    if result.status == "unknown":
                        db.execute(f"ROLLBACK TO {sp}")
                        outcomes.append(LedgerResult("busy", "prior_commit_uncertain"))
                        uncertain = True
                    else:
                        outcomes.append(result)
                finally:
                    db.execute(f"RELEASE {sp}")
            db.execute("COMMIT")
            return tuple(outcomes)
        except Exception:
            db.execute("ROLLBACK")
            raise
```

**Wire**: `reserve_policy_batch()` → call `_commit_policy_group()` instead of sequential `_commit_policy_batch()`

**Tests**: Existing `test_guardian.py` + new group commit unit test

---

### 1.2 Fix PreparedAccounts Refresh Order
**File**: `src/trishul/risk_authority/prepared_accounts.py:116`
**Change**: Move `self.refresh(account)` AFTER `self.reserve()` (match ContinuousRisk pattern)

```python
# Current (line 114-118):
for index in order:
    account = checked[index].request.session.account
    self.refresh(account)  # BEFORE — sees invalidated state
    results[index] = self.reserve(checked[index])

# Fixed:
for index in order:
    account = checked[index].request.session.account
    results[index] = self.reserve(checked[index])
    if results[index].status != "unknown":
        self.refresh(account)  # AFTER — rebuild from committed state
```

**Impact**: Eliminates `prepared_state_unavailable` cascade under maintenance

**Tests**: P2 maintenance experiment (individual vs group should now match)

---

### 1.3 Scoped Evidence Revision Checks in admission_guard
**File**: `src/trishul/risk_authority/guardian_store.py`
**Change**: Add optional `changed_accounts` parameter for fast path

```python
def admission_guard(
    db, key, portfolio, request, admission, at,
    changed_accounts: set[str] | None = None  # NEW
) -> tuple[GuardianClearance | None, str]:
    # Fast path: if portfolio not in changed_accounts and cached clearance valid
    if changed_accounts is not None:
        if portfolio not in changed_accounts:
            cached = get_cached_clearance(db, key, at)
            if cached and cached.expires > at:
                return cached, "guardian_healthy"
    # ... rest of existing logic unchanged
```

**Impact**: Avoids full evidence re-check for accounts unaffected by maintenance

**Safety**: Only fast path when evidence revisions unchanged; full check otherwise

---

### 1.4 Incremental Exposure Delta (exposure_index.py)
**File**: `src/trishul/risk_authority/exposure_index.py`
**Change**: Add `apply_exposure_delta()` for batch updates

```python
def apply_exposure_delta(db: sqlite3.Connection, deltas: list[ExposureDelta]):
    """Batch update exposure without full recompute."""
    for d in deltas:
        db.execute(
            "UPDATE verified_exposure SET external=external+?, state=? WHERE account=?",
            (d.delta_external, d.new_state, d.account)
        )
    # Single portfolio total update
    portfolio_delta = sum(d.delta_external for d in deltas)
    if portfolio_delta != 0:
        db.execute(
            "UPDATE verified_portfolio SET external=external+? WHERE portfolio=?",
            (portfolio_delta, deltas[0].portfolio)
        )
```

**Wire**: Call from group commit after all reservations committed

---

## Phase 2: Scheduler & Priority Enhancements (Week 2-3)

### 2.1 Time-Based Protective Starvation Bound
**File**: `src/trishul/risk_authority/priority_writer.py`
**Change**: Track regular lane wait time; force yield after threshold

```python
# In _run() loop:
REGULAR_MAX_WAIT_MS = 100  # configurable
if self._work[0] and self._work[0][0].enqueued < perf_counter_ns() - REGULAR_MAX_WAIT_MS * 1_000_000:
    # Force one regular job even if protective streak < 8
    queue = self._work[0]
    self._protective_streak = 0
```

**Tests**: Saturation test with continuous protective load

---

### 2.2 Group Commit Integration with PriorityWriter
**File**: `src/trishul/risk_authority/priority_writer.py:reserve_batch()`
**Change**: Use new group commit path for batches

```python
def reserve_batch(self, batch: _PreparedBatch, timeout=5) -> QueuedBatch:
    # batch.commit() now uses group commit internally
    outcome = self._submit(batch.commit, protective=False, timeout=timeout, batch_size=batch.size)
    ...
```

**Impact**: Batches commit atomically; protective jobs not blocked by long sequential commits

---

### 2.3 Open-Loop Saturation Test Infrastructure
**File**: `scripts/saturation_test.py` (new)
**Purpose**: Continuous admission + protective submission without pacing

```python
# Measures: sustainable throughput, p99 latency, starvation
# Run after Phase 1+2 complete
```

---

## Phase 3: Logical Guardian Partitioning (Week 3-4)

### 3.1 Domain Builder (Read-Only Analysis)
**File**: `src/trishul/risk_authority/guardian.py` (add to GuardianLedger)

```python
@property
def risk_domains(self) -> list[GuardianDomain]:
    """Logical domains by shared portfolio_id — no new tables."""
    if not hasattr(self, '_risk_domains'):
        self._risk_domains = build_risk_domains(self)
    return self._risk_domains
```

### 3.2 Domain-Aware admission_guard
**File**: `src/trishul/risk_authority/guardian_store.py`
**Change**: Optional domain-scoped check

```python
def admission_guard_domain(
    db, key, portfolio, request, admission, at,
    domain_accounts: set[str]
) -> tuple[GuardianClearance | None, str]:
    """Only check evidence for accounts in same risk domain."""
    # Portfolio uncertainty check limited to domain_accounts
    # Exposure check limited to domain_accounts
    ...
```

### 3.3 Partitioned Writer (Optional)
**File**: `src/trishul/risk_authority/priority_writer.py`
**Change**: One PriorityGuardianWriter per domain OR domain-aware queue

---

## Phase 4: Shadow Guardian (Research Only — Not Activated)

### 4.1 Shadow Evaluator Module
**File**: `src/trishul/risk_authority/shadow_guardian.py` (new — research)
**Purpose**: Non-authorizing evaluation alongside admission_guard

```python
def shadow_evaluate(db, admission, at) -> ShadowEvaluation:
    # Read-only evaluation per SHADOW_GUARDIAN_CONTRACT.md
    # Records comparison data for review
    ...
```

### 4.2 Safety Classification Registry
**File**: `src/trishul/risk_authority/shadow_classification.py` (new — research)
**Purpose**: Table-driven materiality predicates

---

## Phase 5: Validation & Benchmarking (Week 4-5)

### 5.1 Focused Benchmark Run
```bash
# Execute BENCHMARK_PLAN.md focused gate (10 cells × 5 reps)
uv run python scripts/benchmark_integrated_guardian.py \
  --revision $(git rev-parse HEAD) \
  --accounts 1 5 10 \
  --positions 0 \
  --shared --no-shared \
  --mode manual \
  --writer coordinated \
  --traffic burst \
  --waves 10 \
  --repetitions 5 \
  --quiet-evidence --no-quiet-evidence
```

### 5.2 Saturation Test
```bash
uv run python scripts/saturation_test.py --accounts 10 --shared --duration 60s
```

### 5.3 Restart Recovery Validation
- Reload each benchmark DB
- `check_liabilities()` 
- Guardian state match verification

### 5.4 Regression Test Suite
- All 753 installed + 187 frozen V11 tests
- Ruff strict, mypy strict
- Import boundary checks
- Windows + Linux CI

---

## Phase 6: Documentation & Handoff

### 6.1 Updated HANDOFF.md
- Record all changes, test results, limitations

### 6.2 Updated PROJECT_STATUS.md
- Phase 7.7 focused gate status
- Evidence references

### 6.3 Draft PR #28 Updates
- Push all changes to `feature/p77-performance-closure`
- No new branch, no merge, no production promotion

---

## Decision Points Requiring Owner Approval

| Decision | When | Required Evidence |
|----------|------|-------------------|
| Activate group commit as default | After Phase 1 benchmarks | Focused gate pass + no regression |
| Time-based starvation bound value | After Phase 2 saturation | Saturation test results |
| Guardian partitioning config | After Phase 3 tests | Cross-domain independence proof |
| Shadow Guardian activation | Separate ADR | Independent review + parity evidence |
| Freshness/materiality contract | Separate ADR | Safety review + owner approval |

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| Group commit breaks partial-wave semantics | Savepoint per account; test unknown outcome handling |
| Scoped evidence check misses cross-account constraint | Only skip when `changed_accounts` explicitly passed; default full check |
| Partitioning splits shared limit | Domain builder uses `portfolio_id` from accounts table — authoritative |
| Shadow evaluator accidentally authorized | Property test: zero writes; returns dataclass only |
| Performance regression under maintenance | P2 maintenance experiment must pass (individual ≈ group) |

---

## Files to Modify (Summary)

| File | Changes | Phase |
|------|---------|-------|
| `policy_ledger.py` | `_commit_policy_group()`, wire `reserve_policy_batch` | 1 |
| `prepared_accounts.py` | Fix refresh order in `reserve_independent` | 1 |
| `guardian_store.py` | Scoped `admission_guard` fast path | 1 |
| `exposure_index.py` | `apply_exposure_delta()` | 1 |
| `priority_writer.py` | Time-based starvation, group commit integration | 2 |
| `guardian.py` | `risk_domains` property | 3 |
| `guardian_store.py` | `admission_guard_domain()` | 3 |
| `shadow_guardian.py` | NEW — research only | 4 |
| `shadow_classification.py` | NEW — research only | 4 |
| `scripts/saturation_test.py` | NEW — test infrastructure | 2/5 |
| `HANDOFF.md` | Update | 6 |
| `PROJECT_STATUS.md` | Update | 6 |

**No new modules in production path**. Shadow Guardian files marked research-only.