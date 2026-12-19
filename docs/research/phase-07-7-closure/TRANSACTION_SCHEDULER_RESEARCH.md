# Phase 7.7 Closure — Transaction & Scheduler Research

**Status**: Design proposal based on existing infrastructure; implementation pending Task 3/7 measurements.

**Sources**: 
- `src/trishul/risk_authority/policy_ledger.py:reserve_policy_batch()` — existing batch path
- `src/trishul/risk_authority/continuous_state.py:ContinuousRisk.reserve()` — sequential commit
- `src/trishul/risk_authority/prepared_accounts.py:PreparedAccounts.reserve_independent()` — group mode
- `src/trishul/risk_authority/priority_writer.py:PriorityGuardianWriter` — two-lane scheduling
- `src/trishul/risk_authority/ledger.py:CandidateLedger._write_batch()` — batch write primitive
- `docs/research/phase-07-7-diagnostics/REPORT.md` — P2: individual 11/15 vs group 3/15 under maintenance

---

## 1. Shorter Write-Lock Occupancy

### Current State
- Each account commits in separate `BEGIN IMMEDIATE` / `COMMIT` (5 BEGINs + 1 COMMIT per admission)
- `synchronous=EXTRA` → fsync on EVERY commit
- Max writer occupancy: 42.2ms (segmented) → 459.3ms (atomic)

### Proposed: Savepoint-Based Group Commit

```python
# In PolicyLedger._commit_policy_batch (or new _commit_policy_group)
def _commit_policy_group(self, checked, keys, plans, strict=True):
    with self._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for i, (admission, key, plan) in enumerate(zip(checked, keys, plans)):
                savepoint = f"sp_{key[:8]}"
                db.execute(f"SAVEPOINT {savepoint}")
                try:
                    result = self._reserve_single(db, admission, key, plan)
                    if result.status == "unknown":
                        # Rollback THIS account only
                        db.execute(f"ROLLBACK TO {savepoint}")
                        db.execute(f"RELEASE {savepoint}")
                        outcomes.append(LedgerResult("busy", "prior_commit_uncertain"))
                        uncertain = True
                    else:
                        db.execute(f"RELEASE {savepoint}")
                        outcomes.append(result)
                except Exception:
                    db.execute(f"ROLLBACK TO {savepoint}")
                    db.execute(f"RELEASE {savepoint}")
                    raise
            # Single COMMIT + fsync for entire group
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
```

**Benefits**:
- 1 COMMIT + fsync per batch (vs N)
- Per-account outcomes preserved (A16 partial-wave semantics)
- Atomic portfolio exposure update (no intermediate states visible)
- Rollback to savepoint isolates failures

**Estimated lock reduction**: 459ms → ~50ms for 10-account batch

---

## 2. Bounded Maintenance Transactions

### Current State
- Maintenance (checkpoint + exposure + guardian) = 3 separate `BEGIN IMMEDIATE` transactions
- "Half-pair states" where checkpoint committed but exposure not yet → `prepared_state_unavailable`
- Each maintenance transaction holds write lock

### Proposed: Atomic Maintenance Batch

```python
def publish_complete_maintenance(self, evidence: MaintenanceEvidence) -> LedgerResult:
    """Single transaction for checkpoint + exposure + guardian observation."""
    with self._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for event, registry, reconciliation, observation in evidence:
                self._append_equity(db, event)      # checkpoint
                self._observe_exposure(db, registry) # registry feed
                self._observe_exposure(db, reconciliation) # reconciliation feed
                self._observe_guardian(db, observation) # guardian obs
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
```

**Bound**: Single transaction per maintenance cycle (max 10 accounts × 4 records = 40 records)

---

## 3. Existing Batch Reservation Capabilities

### `reserve_policy_batch()` (PolicyLedger)

```python
def reserve_policy_batch(self, admissions, preflight_workers=0, max_group_size=10):
    # Preflight phase (parallel if workers > 0)
    with ThreadPoolExecutor(preflight_workers) as executor:
        plans = list(executor.map(self._prepare_from_account, admissions))
    # Commit phase — currently SEQUENTIAL per account
    for admission, plan in zip(admissions, plans):
        self._commit_policy_batch((admission,), (key,), (plan,))
```

**Gap**: Preflight is batched; commit is not. Need atomic commit wrapper.

### `PreparedAccounts.reserve_independent()`

```python
def reserve_independent(self, admissions):
    # Refresh BEFORE each account (problematic under maintenance!)
    for index in portfolio_order:
        self.refresh(account)  # Line 116 — sees invalidated state
        results[index] = self.reserve(checked[index])
```

**Fix**: Move refresh AFTER commit (like ContinuousRisk) OR use group commit where refresh happens once after entire batch.

---

## 4. Scoped Evidence Revision Checks

### Current Problem
- `admission_guard()` checks ALL evidence revisions for EVERY account
- Maintenance increments revisions globally → all accounts fail

### Proposed: Account-Scoped Revalidation

```python
def admission_guard_scoped(
    db, key, portfolio, request, admission, at,
    changed_accounts: set[str] | None = None  # NEW: accounts with evidence changes
) -> tuple[GuardianClearance | None, str]:
    # If portfolio not in changed_accounts and not in unresolved, skip full check
    if changed_accounts is not None:
        if portfolio not in changed_accounts:
            # Fast path: use cached clearance if still valid
            cached = get_cached_clearance(db, key, at)
            if cached and cached.expires > at:
                return cached, "guardian_healthy"
    # Full check for changed accounts
    return admission_guard(db, key, portfolio, request, admission, at)
```

**Evidence change tracking**: Use `admission_versions` table (exposure_index.py:289-335) — already tracks per-account, per-portfolio, baseline versions.

---

## 5. Reuse of Verified Account Context

### Current Waste
- `_prepare_account()` called per account in `_refresh()` (12-25ms each)
- Called AGAIN in `_commit_policy_batch()` for preflight
- Same evidence re-queried, re-validated, re-digested

### Proposed: Single Context Per Batch

```python
def _prepare_batch_context(self, admissions, keys):
    """One query per evidence type for entire batch."""
    # Single SELECT with IN clause for all accounts
    checkpoints = db.execute(
        "SELECT account, digest FROM integration_checkpoints WHERE account IN (...)", keys
    ).fetchall()
    exposures = db.execute(
        "SELECT account, registry, reconciliation FROM verified_exposure WHERE account IN (...) AND state='ready'", keys
    ).fetchall()
    # ... build per-account ReadyAccount from batch results
```

**Estimated savings**: 10 accounts × 15ms = 150ms → ~20ms total

---

## 6. Incremental Risk Calculations

### Current: Full Recalculation
- `admission_guard()` computes drawdown room from scratch (lines 161-173)
- `portfolio_exposure()` aggregates all accounts from scratch

### Proposed: Incremental Delta

```python
# Track per-account exposure deltas
@dataclass(frozen=True, slots=True)
class ExposureDelta:
    account: str
    delta_external: Decimal
    old_state: str  # 'ready' | 'reconcile' | 'scope'
    new_state: str

def apply_exposure_delta(db, deltas: list[ExposureDelta]):
    for d in deltas:
        db.execute(
            "UPDATE verified_exposure SET external=external+?, state=? WHERE account=?",
            (d.delta_external, d.new_state, d.account)
        )
    # Update portfolio total
    portfolio_delta = sum(d.delta_external for d in deltas)
    db.execute(
        "UPDATE verified_portfolio SET external=external+? WHERE portfolio=?",
        (portfolio_delta, portfolio)
    )
```

**Benefit**: Avoid full `portfolio_exposure()` aggregation on each admission.

---

## 7. Group Commit Suitability

| Requirement | Current | Proposed Group Commit |
|-------------|---------|----------------------|
| Atomicity per account | ✅ (own transaction) | ✅ (savepoint) |
| Per-account outcomes | ✅ | ✅ (outcome list) |
| Partial-wave semantics | ✅ (stops on unknown) | ✅ (stops on unknown savepoint) |
| Durable outbox | ✅ | ✅ (single outbox flush) |
| Exact risk conservation | ✅ | ✅ (single commit = atomic) |
| Recovery from unknown | ✅ | ✅ (reconcile original request) |
| SQLite support | N/A | ✅ (SAVEPOINT since 3.6.8) |

**Constraint**: Group size bounded by lock time budget (target ≤50ms writer occupancy) and transaction log size.

---

## 8. Protective Priority Under Continuous Load

### Current Scheduler (PriorityGuardianWriter)
- Two lanes: `regular` (admissions), `protective` (protection steps)
- 8:1 streak bound (max 8 consecutive protective before 1 regular)
- No time-based starvation bound
- `reserve_wave()` serializes accounts in regular lane

### Research Findings Needed (Task 5 Experiments)

| Scenario | Question | Test Method |
|----------|----------|-------------|
| Sustained protective load | Does regular admission starve? | Open-loop saturation: submit protective jobs continuously, measure regular admission latency |
| Burst protective + regular | Is 8:1 streak sufficient? | Vary streak bound; measure p99 regular latency |
| Maintenance + admission | Does maintenance block protective? | Run maintenance cycle while protective queue full |
| Group commit + protective | Can protective preempt group? | Non-preemptive: group commit runs to completion; measure protective queue time |

### Proposed Enhancements

1. **Time-based starvation bound**: Max `X` ms regular lane wait before forced yield
2. **Reserved protective capacity**: Always keep 1 protective slot free (reduce regular capacity by 1)
3. **Priority inheritance**: If protective job waits > threshold, boost its priority
4. **Open-loop saturation test**: Continuous submission without pacing — measure actual sustainable throughput vs paced bursts

---

## 9. Durability Preservation (Mandatory)

| Aspect | Must Preserve | How |
|--------|---------------|-----|
| `synchronous=EXTRA` | ✅ | Single COMMIT still fsyncs |
| Outbox persistence | ✅ | Single batch INSERT into outbox tables |
| Intent idempotency | ✅ | `intent_id` primary key prevents duplicates |
| Reservation proof | ✅ | `guardian_admission_proofs` written in batch |
| Exposure state | ✅ | `verified_exposure` updated atomically |
| Risk generation | ✅ | Single increment per group commit |
| Unknown outcome handling | ✅ | Savepoint rollback + reconciliation path |

---

## 10. Implementation Sequence (Minimal)

| Step | Change | Files | Risk |
|------|--------|-------|------|
| 1 | Add `_commit_policy_group` with savepoints | `policy_ledger.py` | Low — internal |
| 2 | Wire `reserve_policy_batch` to use group commit | `policy_ledger.py` | Low — same interface |
| 3 | Add scoped evidence check to `admission_guard` | `guardian_store.py` | Medium — core safety |
| 4 | Fix `PreparedAccounts.reserve_independent` refresh order | `prepared_accounts.py` | Low — logic only |
| 5 | Add incremental exposure delta | `exposure_index.py` | Medium — trigger interaction |
| 6 | Add batch context preparation | `policy_ledger.py` | Low — optimization |
| 7 | Integrate group commit with `PriorityGuardianWriter.reserve_batch` | `priority_writer.py` | Medium — scheduling |
| 8 | Add time-based starvation bound | `priority_writer.py` | Medium — new behavior |
| 9 | Benchmark and validate (Task 7) | — | — |

All changes on existing branch `feature/p77-performance-closure`. No new modules, no new deps, no semantic changes to Guardian authorization.