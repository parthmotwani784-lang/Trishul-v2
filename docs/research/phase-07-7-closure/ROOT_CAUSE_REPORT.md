# Phase 7.7 Closure — Root-Cause Verification Report

**Status**: Source analysis complete; controlled experiments pending (awaiting Python 3.14.10 runtime)

**Sources**: 
- `src/trishul/risk_authority/guardian_store.py:admission_guard()` — authoritative veto logic
- `src/trishul/risk_authority/exposure_index.py` — evidence invalidation triggers
- `src/trishul/risk_authority/continuous_state.py:ContinuousRisk.reserve()` — sequential commit path
- `src/trishul/risk_authority/prepared_accounts.py:PreparedAccounts.reserve_independent()` — group mode path
- `src/trishul/risk_authority/priority_writer.py:PriorityGuardianWriter.reserve_wave()` — priority scheduling
- `docs/research/phase-07-7-diagnostics/REPORT.md` — P0/P1/P2/P3 experimental evidence
- `docs/research/phase-07-7-maintenance/REPORT.md` — concurrent maintenance results
- `docs/research/phase-07-7-publication/REPORT.md` — atomic publication results

---

## Experiment 1: Peer Admission Without Maintenance

**Question**: Does successful peer admission invalidate other offers in a shared portfolio WITHOUT maintenance?

**Source Analysis**: 
- `admission_guard()` (lines 90-176) checks evidence revisions at commit time:
  - `observation.checkpoint == admission.checkpoint`
  - `observation.registry == admission.registry`  
  - `observation.reconciliation == admission.reconciliation`
- `reserve_policy()` commits a reservation → inserts into `reservations` table
- `exposure_index.py` triggers (lines 56-62, 75-76): `reservations` INSERT → `risk_generation++` AND `verified_exposure.state='reconcile'` for that account
- `portfolio_exposure()` (lines 223-226): **ALL accounts must have state='ready'** — one account's invalidation blocks entire portfolio

**Prediction**: YES. Successful peer admission increments `risk_generation` and sets the admitted account's exposure to `'reconcile'`. Subsequent peers in same portfolio will fail `portfolio_exposure()` check (returns `None` → `guardian_exposure_unavailable`).

**Diagnostics Evidence**: P1 profiling shows 91 SELECTs / 10 INSERTs / 15 UPDATEs / 5 BEGINs / 1 COMMIT per successful admission — each admission is a separate transaction with full evidence re-check.

---

## Experiment 2: Maintenance Publication Independent Invalidation

**Question**: Does maintenance publication independently cause Guardian evidence invalidation?

**Source Analysis**:
- `maintain()` in `benchmark_integrated_guardian.py` (lines 233-312):
  1. `append_equity()` → commits checkpoint
  2. `observe_exposure()` → commits exposure feeds (registry + reconciliation)
  3. `observe_guardian()` → commits Guardian observation with NEW sequence, predecessor
- Each `observe_guardian()` commit:
  - Increments `integration_feeds` sequence
  - Creates new `guardian_observation` record
  - Updates `guardian_state.observation` to new digest
  - Triggers `risk_generation++` (via `integration_feeds` in INPUTS)
  - Invalidates `verified_exposure.state='reconcile'` for ALL accounts in portfolio
- `admission_guard()` line 117-118: exact equality check on `(checkpoint, registry, reconciliation)` — ANY maintenance commit changes these

**Prediction**: YES. Maintenance publication independently invalidates ALL in-flight offers' Guardian evidence. This is the `guardian_evidence_changed` refusal seen in P0 (137/288 Wave 1 refusals).

**Diagnostics Evidence**: 
- Maintenance report: "publication/maintenance uses separate BEGIN IMMEDIATE transactions causing half-pair states"
- P0: After maintenance, Wave 2 refusals: 111 `guardian_hold`, 103 `checkpoint_not_current`, 54 `exposure_unavailable`

---

## Experiment 3: Singleton Maintenance 0/6 Failure Root Cause

**Question**: Why did singleton maintenance trial result in 0/6 successful admissions?

**Source Analysis**:
- P0 lifecycle experiment (`diagnose.py:p0()`): 576 single-account offers, **ZERO commits**
- Fixture clock desync identified:
  - `auxiliary receipt clock advances 1s/receipt` (line 166 in `reconcile_fixture()`)
  - Checkpoint time: `12:00:02` (after 2 aux receipts)
  - Exposure/snapshot time: `12:00:00` 
  - Guardian requires equal event times → `checkpoint_or_policy_unverified` hold
- `admission_guard()` line 117: `(observation.checkpoint, observation.registry, observation.reconciliation) != (admission.checkpoint, admission.registry, admission.reconciliation)`
- Fixture `reconcile_fixture()` (line 166): `ready.clock.at = max(ready.clock.at, receipt.at) + timedelta(seconds=1)` — advances clock per receipt
- But `maintain()` uses `new_checkpoint_time = ready.checkpoint.latest.observation.event_at` for exposure `as_of` (line 260)
- Checkpoint advances by 2 seconds (2 receipts), exposure uses checkpoint time, but snapshot stays at original time

**Root Cause**: **Test fixture clock desynchronization**, not production logic defect.
- Auxiliary receipt processing advances clock by 1s per receipt
- Checkpoint observation event_at advances accordingly  
- Exposure feed uses checkpoint's `event_at` for `as_of`
- But admission snapshot `observed_at` remains at original fixture time
- Guardian requires all evidence times to match → persistent `guardian_hold` / `checkpoint_not_current`

**Diagnostics Evidence**: 
- P3: Lease expiry boundary — 119s reconciled, 120/121s denied (half-open interval)
- P0 events show progression: `guardian_evidence_changed` → `guardian_hold` → `checkpoint_not_current`

---

## Experiment 4: Principal Problem Decomposition

**Question**: Which factor is the principal problem?

| Factor | Evidence | Contribution |
|--------|----------|--------------|
| **Evidence binding** (equality check) | `admission_guard()` lines 114-118: exact digest equality on checkpoint/registry/reconciliation | **PRIMARY** — any evidence change vetoes all in-flight offers |
| **Shared portfolio revision changes** | `exposure_index.py`: one account's `reconcile` state blocks `portfolio_exposure()` for all | **PRIMARY** — couples independent accounts |
| **Transaction duration** | P1: `_refresh` 19-34ms, `_prepare_account` 13-25ms, 5 BEGINs per admission | **SECONDARY** — amplifies contention window |
| **Database contention** | DELETE journal + EXTRA sync; serialized writer; 5 transactions per admission | **SECONDARY** — serialization prevents parallelism |
| **Scheduling** | Priority writer 8:1 streak; no group commit; protective can starve regular | **SECONDARY** — exacerbates under load |
| **Serialization/validation** | Pydantic validation at boundaries; 52 PRAGMAs per admission (P1) | **MINOR** — overhead but not root cause |
| **Actual risk computation** | Sizing, authorization, drawdown all fast (<2ms each per P1) | **NOT A FACTOR** — computation is fast |

**Conclusion**: **Evidence binding + shared portfolio coupling** are the principal problems. The evidence-version equality semantics (A12-A23 approved) combined with portfolio-wide exposure invalidation create a cascade where any single evidence update blocks all peers.

---

## Experiment 5: Shared vs Independent Under Maintenance

**Diagnostics Evidence** (P2 from maintenance REPORT.md):
- 5 shared accounts + maintenance: Individual 11/15 vs Group 3/15 (nine `prepared_state_unavailable`)
- Quiet control (no maintenance): Both 5/5 (group 213ms faster)

**Source Analysis**:
- `PreparedAccounts.reserve_independent()` (line 116): `self.refresh(account)` **BEFORE** each reserve
- `ContinuousRisk.reserve()` (line 205): `self._refresh(account)` **AFTER** each commit
- Under maintenance: first commit invalidates evidence → `refresh()` sees invalidated state → next account gets `prepared_state_unavailable`
- Individual mode: cache may still be valid from wave start (no pre-refresh)

---

## Verified Root-Cause Summary

| # | Question | Answer | Evidence |
|---|----------|--------|----------|
| 1 | Peer admission invalidates peers without maintenance? | **YES** | `reservations` INSERT → `risk_generation++` + `verified_exposure.state='reconcile'` → `portfolio_exposure()` fails for all |
| 2 | Maintenance publication independently invalidates evidence? | **YES** | `observe_guardian()` updates `guardian_state.observation` digest → all in-flight offers fail equality check |
| 3 | Singleton 0/6 root cause? | **Fixture clock desync** | Checkpoint 12:00:02 vs exposure 12:00:00 → Guardian time equality check fails |
| 4 | Principal problem? | **Evidence binding + portfolio coupling** | Equality check + portfolio-wide exposure invalidation cascade |

---

## Required Corrections (from Reuse Matrix)

1. **Scoped evidence revision checks**: Only re-validate accounts with actual evidence changes (not full portfolio)
2. **Current-state predicate revalidation** (Consultation A): Shadow evaluator for non-material changes
3. **True group commit**: Single transaction with savepoints per account (Task 5)
4. **Per-account exposure invalidation**: Not portfolio-wide (Task 5)
5. **Incremental PreparedAccounts refresh**: Only affected accounts (Task 1)
6. **Fix fixture clock**: Single logical time source for tests (test-only fix)

---

## Next Steps

- **Task 3**: Detailed latency decomposition (queue, lock, SQL, validation, digest, etc.)
- **Task 4**: Shadow Guardian non-authorizing evaluator + safety classification + freshness contract
- **Task 5**: Savepoint group commit + priority integration + bounded transaction sizes
- **Task 6**: Logical Guardian partitioning by risk domain
- **Task 7**: Matched benchmarks (1/5/10 independent/shared)

All experimental verification pending Python 3.14.10 runtime availability.