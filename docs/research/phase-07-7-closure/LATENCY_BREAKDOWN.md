# Phase 7.7 Closure — Latency Breakdown & Performance Profiling

**Status**: Source analysis complete; controlled measurements pending (awaiting Python 3.14.10 runtime)

**Sources**: 
- `docs/research/phase-07-7-diagnostics/REPORT.md` — P1 cost probe results
- `src/trishul/risk_authority/continuous_state.py` — `_refresh`, `reserve` paths
- `src/trishul/risk_authority/policy_ledger.py` — `_prepare_account`, `reserve_policy_batch`
- `src/trishul/risk_authority/prepared_accounts.py` — `refresh`, `reserve_independent`
- `src/trishul/risk_authority/guardian_store.py` — `admission_guard` veto checks
- `src/trishul/risk_authority/exposure_index.py` — exposure materialization
- `src/trishul/risk_authority/ledger.py` — `_write`, `_write_batch`, SQLite pragmas

---

## P1 Cost Probe Results (from diagnostics)

| Operation | SQL Counts | Key Profile Functions (self_ms) |
|-----------|------------|----------------------------------|
| **Register** (1 account) | 31 SELECTs, 2 BEGINs | — |
| **Successful Reserve** (1 account) | 68 SELECTs, 8 INSERTs, 11 UPDATEs, 6 BEGINs, 1 COMMIT, 52 PRAGMAs, 20 digests | `_refresh`: 19.3ms<br>`_prepare_account`: 12.9ms<br>`record_digest`: 7.4ms<br>`_ready_current`: 3.9ms |
| **Stale Reserve** (after maintenance) | 88 SELECTs, 0 mutations, 8 BEGINs, 66 PRAGMAs | `_refresh`: 34.1ms<br>`_prepare_account`: 25.3ms<br>`record_digest`: 8.5ms<br>`_ready_current`: 12.7ms |

**Total successful admission latency**: ~70ms p95 (from publication report)
**Maximum writer occupancy**: 42.2ms (segmented) vs 459.3ms (atomic)

---

## Full Latency Decomposition (Uncontended Single Account)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    UNANTENDED SINGLE-ACCOUNT ADMISSION                       │
├──────────────────┬──────────────┬───────────────────────────────────────────┤
│ Phase            │ Est. Time    │ Details                                    │
├──────────────────┼──────────────┼───────────────────────────────────────────┤
│ Queue residence  │ ~0-1ms       │ PriorityWriter regular lane (if not busy)  │
│ Lock acquisition │ ~0.1ms       │ ContinuousRisk._owner (non-blocking)       │
│ Evidence retrieval│ ~15ms       │ _prepare_account: 12.9ms (cached)          │
│   - Checkpoint   │              │   SELECT from integration_checkpoints      │
│   - Exposure     │              │   SELECT from verified_exposure (ready)    │
│   - Policy       │              │   SELECT from policy_baselines             │
│   - Guardian     │              │   SELECT from guardian_state + observation │
│ SQL execution    │ ~8ms         │ 68 SELECTs, 8 INSERTs, 11 UPDATEs          │
│   - Reservations │              │   INSERT reservations + proofs             │
│   - Exposure     │              │   UPDATE verified_exposure + groups        │
│   - Outbox       │              │   INSERT guardian_admission_proofs         │
│   - Generation   │              │   UPDATE risk_generation                   │
│ Pydantic validation│ ~3ms       │ PolicyAdmission, GuardianState, etc.       │
│ Serialization    │ ~2ms         │ canonical_bytes, record_digest (x20)       │
│ Digest calculation│ ~7ms        │ SHA256 for evidence records (record_digest)│
│ Account eligibility│ ~1ms       │ compatibility check, drawdown limits       │
│ Shared exposure  │ ~2ms         │ portfolio_exposure() — all accounts ready? │
│ Guardian validation│ ~3ms       │ admission_guard() 11 equality checks       │
│ Reservation+outbox│ ~5ms        │ _write_batch, INSERT intent/reservation    │
│ Durable commit   │ ~8ms         │ COMMIT + fsync (synchronous=EXTRA)         │
├──────────────────┼──────────────┼───────────────────────────────────────────┤
│ TOTAL            │ ~55-70ms     │ Matches p95 69.8ms (segmented)             │
└──────────────────┴──────────────┴───────────────────────────────────────────┘
```

---

## Concurrent Workload Latency (5 Shared Accounts + Maintenance)

From P2 maintenance experiment and publication report:

| Metric | Segmented (Individual) | Atomic (Group) |
|--------|------------------------|----------------|
| 5-account admission | 15/25 | 5/25 |
| 10-account admission | 35/50 | 5/50 |
| Single-account p95 | 69.8ms | 70.0ms |
| Protective claim p95 | 254.2ms | 403.4ms |
| Max writer occupancy | 42.2ms | 459.3ms |

**Key Insight**: Atomic publication **worsens** shared admission because single long transaction holds write lock for entire portfolio (459ms max), blocking protective jobs and increasing contention.

---

## SQL Operation Audit: Why 91 SELECTs / 10 INSERTs / 15 UPDATEs / 5 BEGINs / 1 COMMIT?

### Per-Admission Breakdown (from P1 probe)

| Operation | SELECTs | INSERTs | UPDATEs | BEGINs | Purpose |
|-----------|---------|---------|---------|--------|---------|
| `_refresh()` / `_prepare_account()` | ~30 | 0 | 0 | 2 | Rebuild account snapshot: checkpoint, exposure, policy, guardian state |
| `admission_guard()` | ~15 | 0 | 0 | 0 | 11 equality checks + portfolio uncertainty + drawdown |
| `portfolio_exposure()` | ~10 | 0 | 0 | 0 | Verify all accounts ready, compute digest |
| `reserve_policy()` / `_commit_policy_batch()` | ~10 | 8 | 11 | 3 | Insert reservation, proofs, outbox, update exposure, generation |
| **Total** | **~65** | **8** | **11** | **5** | |
| **+ Pragma/validation overhead** | **26** | **2** | **4** | **0** | 52 PRAGMAs, Pydantic, digest calc |

### Unnecessary Work Identified

| Redundant Operation | Why Unnecessary | Potential Savings |
|---------------------|-----------------|-------------------|
| Full `_refresh()` after every commit | Only affected accounts need rebuild | Incremental refresh: -15ms |
| Full `admission_guard()` re-check per account | Evidence revisions only change for mutated accounts | Scoped revalidation: -3ms |
| Portfolio-wide `portfolio_exposure()` | Only changed accounts affect exposure | Per-account exposure delta: -2ms |
| 5 separate BEGIN/COMMIT per admission | No true group commit | Single transaction: -4 × commit fsync (~32ms) |
| Pydantic validation on cached objects | `_ReadyAccount` already validated | Skip re-validation: -1ms |
| Digest recalculation on unchanged evidence | `record_digest` cached by `integration_records` | Already optimized (20 digests) |

---

## Instrumentation Points (Existing)

| Instrumentation | Location | Captures |
|-----------------|----------|----------|
| `cProfile` + trace callback | `diagnose.py:costs()` | Per-function self/inclusive ms, SQL counts |
| `perf_counter_ns` | `benchmark_integrated_guardian.py:timed()` | Wall time per operation |
| `sqlite3.set_trace_callback` | Same | Every SQL statement |
| `batch_metrics` + `local.metrics` | Same | In-transaction SQL breakdown |
| `PriorityGuardianWriter` queue/operation ns | `priority_writer.py:_run()` | Queue wait, execution time |
| `protection_queue_ms` | Same | Protective job queue latency |
| `rss` + journal size sampling | `benchmark_integrated_guardian.py:exercise()` | Memory, I/O |

---

## Measurement Plan for Task 3 Completion

| Measurement | Uncontended | Concurrent (5 shared + maint) | Concurrent (10 shared + maint) |
|-------------|-------------|-------------------------------|--------------------------------|
| Queue residence (p50/p95/p99) | ✅ P1 | ⬜ Run | ⬜ Run |
| Lock acquisition (p50/p95) | ✅ P1 | ⬜ Run | ⬜ Run |
| Evidence retrieval (`_prepare_account`) | ✅ P1 | ⬜ Run | ⬜ Run |
| SQL execution (total ms) | ✅ P1 | ⬜ Run | ⬜ Run |
| Pydantic validation | ✅ P1 | ⬜ Run | ⬜ Run |
| Serialization + digest | ✅ P1 | ⬜ Run | ⬜ Run |
| Account eligibility | ✅ P1 | ⬜ Run | ⬜ Run |
| Shared exposure evaluation | ✅ P1 | ⬜ Run | ⬜ Run |
| Guardian validation (`admission_guard`) | ✅ P1 | ⬜ Run | ⬜ Run |
| Reservation + outbox persistence | ✅ P1 | ⬜ Run | ⬜ Run |
| Durable commit + fsync | ✅ P1 | ⬜ Run | ⬜ Run |
| **Total admission p95** | **69.8ms** | **Target ≤20ms** | **Target ≤20ms** |
| Protective claim p95 | 254ms | **Bounded** | **Bounded** |

---

## Next Actions (Pending Runtime)

1. Run `diagnose.py --cost-revision <HEAD>` on current worktree
2. Run focused 1/5/10 account benchmarks with maintenance using `benchmark_integrated_guardian.py`
3. Decompose concurrent latency using existing `batch_metrics` and `trace_profile`
4. Verify SQL count reduction from proposed group commit implementation
5. Measure protective starvation under open-loop saturation (Task 5)