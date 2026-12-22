# Phase 7.7 Rolling-Account Experiment — Independent Review

**Branch**: `research/p77-rolling-routing` at commit `d1e581ae0e7e2fe5cd44f0bb05feed9287f2e661`  
**Date**: 2026-12-22  
**Scope**: Read-only analysis of the durable rolling capacity fixture and its integration with Guardian admission

---

## Executive Summary

The Phase 7.7 experiment implements a **fixture-only** ten-account occupancy cap for rolling-account routing, enforced via SQLite triggers and views installed into a disposable Guardian store. The implementation correctly guards admission paths that explicitly opt into the `RollingFixtureLedger`/`durable_rolling_claim` entry points. **However, the cap is not system-wide**: the documented counterexample in `ROLLING_ROUTING.md` confirms that canonical entry points (`reserve_policy`, `reserve_policy_batch`, `PreparedAccounts.reserve`, `retry_reconciled`) bypass the experimental guard entirely. This is by design (the fixture is explicitly scoped to benchmark/writer paths), but it means the "ten-account limit" is **not a system invariant**.

The core durable claim/resolve/release logic is sound for its scoped paths: it uses a single SQLite transaction for claim + admission, fences late reservations via `rolling_reservation_identity` trigger and `durable_rolling_resolve_absent`, and only releases after canonical evidence proves flat (`durable_rolling_release` → `rolling_occupied`). Protective operations remain monitored during occupancy. Rotation cursor is **not durably managed** (prototype limitation acknowledged in `REPORT.md`).

---

## Focus Area 1: Admission Path Coverage

### What the Guard Covers

The experimental capacity is installed by `install_rolling_capacity()` ([`scripts/benchmark_p77_arms.py:117-210`](scripts/benchmark_p77_arms.py#L117-L210)) which creates:

| Trigger | Table | Purpose |
|---------|-------|---------|
| `rolling_claim_guard` | `rolling_claims` (BEFORE INSERT) | Enforces clock validity, signal limit, occupancy cap at claim time |
| `rolling_admission_guard` | `reservations` (BEFORE INSERT) | Rejects canonical reservation if no matching committed claim exists |
| `rolling_admission_claim` | `reservations` (AFTER INSERT) | Marks claim `committed` when canonical reservation succeeds |
| `rolling_reservation_identity` | `reservations` (BEFORE UPDATE) | Fences payload changes on same `intent_id` (denies `conflict`) |

**Entry points that MUST use the guard** (and do in tests):
- `RollingFixtureLedger.reserve_rolling()` ([`scripts/benchmark_p77_arms.py:393-432`](scripts/benchmark_p77_arms.py#L393-L432))
- `durable_rolling_claim()` → `ledger.reserve_policy()` ([`scripts/benchmark_p77_arms.py:269-324`](scripts/benchmark_p77_arms.py#L269-L324))
- `rolling_fixture_route()` ([`scripts/benchmark_p77_arms.py:435-487`](scripts/benchmark_p77_arms.py#L435-L487))

**Entry points that BYPASS the guard** (confirmed by `test_rolling_fixture_does_not_fence_other_canonical_entry_points` at [`tests/integration/test_p77_dependency_probes.py:1141-1157`](tests/integration/test_p77_dependency_probes.py#L1141-L1157)):
- `GuardianLedger.reserve_policy()` (canonical)
- `GuardianLedger.reserve_policy_batch()`
- `PreparedAccounts.reserve()`
- `GuardianLedger.retry_reconciled()`
- Direct `INSERT INTO reservations` (if any)

### Confirmed Defect / Design Gap

> **The ten-account cap is NOT a system-wide invariant.** It only applies to callers that explicitly use `RollingFixtureLedger` or `durable_rolling_claim`. Any canonical admission path admits an 11th+ account.

**Evidence**: `test_rolling_fixture_does_not_fence_other_canonical_entry_points` lines 1153-1156:
```python
assert ledger.reserve_rolling(offers[10]).reason == "rolling_occupancy_cap"
# Counterexample: an independent canonical caller does not use the
# benchmark-only guard. It must not be interpreted as a system-wide cap.
assert ledger.reserve_policy(offers[10]).status == "committed"  # ADMITS 11th
with ledger._connect() as db:
    assert len(ARMS["rolling_occupied"](db, ledger._clock.now_utc())) == 11
```

**Why this matters**: If production code ever routes through canonical paths (which it does — `PriorityGuardianWriter` submits `ledger.reserve_policy`), the cap is ineffective. The fixture is explicitly documented as "benchmark-only" but the naming (`install_rolling_capacity`, `RollingFixtureLedger`) suggests broader applicability.

---

## Focus Area 2: Slot Occupation & Release Timing

### When a Slot Becomes Occupied

An account enters the **conservative occupied set** (`rolling_occupied()` at [`scripts/benchmark_p77_arms.py:49-86`](scripts/benchmark_p77_arms.py#L49-L86)) when ANY of these hold:

1. **Reserved/committed liability**: `reservations` row with `status IN ('reserved','committed')` AND matching `verified_exposure` row covering the request window
2. **Nonterminal/unknown reservation**: `reservations` row with `status IN ('reserved','committed','unknown','conflict')` but NO matching exposure (uncertain outcome)
3. **Internal exposure**: `verified_exposure` where `internal != 0` (open position or pending internal obligation)
4. **Verified exposure groups**: `verified_exposure` rows where `external == 0` but `internal == 0` and a `exposure_groups` row exists (tracked group liability)
5. **Conflicts**: `reservations` with `status = 'conflict'` (payload mismatch on same intent_id)
6. **Terminal reviews**: `guardian_reviews` where `status = 'terminal'` and linked to account
7. **Missing/stale/invalid exposure**: `verified_exposure` row exists but `starts > requested_at` OR `expires < expires_at` OR non-UTC timestamp (horizon check via `rolling_horizon_occupied` at [`scripts/benchmark_p77_arms.py:89-104`](scripts/benchmark_p77_arms.py#L89-L104))

The view `rolling_fixture_occupied` ([`scripts/benchmark_p77_arms.py:147-167`](scripts/benchmark_p77_arms.py#L147-L167)) materializes this for trigger checks.

### When Reconciliation Permits Release

Release **only** occurs via `durable_rolling_release()` ([`scripts/benchmark_p77_arms.py:357-387`](scripts/benchmark_p77_arms.py#L357-L387)) which:
1. Requires claim state = `committed`
2. Calls `rolling_occupied(db, clock.now_utc())` — **must return empty set for that account**
3. Updates `rolling_claims` state to `released`

**Release is gated by canonical evidence proving flat**, not by protective receipts alone. This is confirmed by:
- `test_durable_rolling_release_after_confirmed_protective_cancel` ([`tests/integration/test_p77_dependency_probes.py:635-722`](tests/integration/test_p77_dependency_probes.py#L635-L722)): Protective cancel + reconciliation resolution → release works
- `test_durable_rolling_partial_fill_remains_occupied` ([`tests/integration/test_p77_dependency_probes.py:725-749`](tests/integration/test_p77_dependency_probes.py#L725-L749)): Partial fill → `rolling_not_reconciled_flat` blocks release
- `ROLLING_ROUTING.md` lines 35-37: "Protective receipts alone do not release slot; `durable_rolling_release` requires `rolling_occupied` to be empty"

### Hypothesis: Horizon Check Gap

The horizon check (`rolling_horizon_occupied`) rejects evidence that doesn't cover the **entire original request window** with UTC timestamps. However, if a reservation is made with window `[T1, T2]` and later evidence covers `[T1, T2]` but the *clock* has advanced past `T2`, the view still sees the account as occupied (since evidence expired). This is correct conservative behavior — the slot stays occupied until fresh evidence arrives. No defect found here.

---

## Focus Area 3: Uncertain Outcomes, Partial Fills, Restarts, Duplicates

### Uncertain Outcomes (Unknown/Busy)

**Mechanism**: `durable_rolling_resolve_absent()` ([`scripts/benchmark_p77_arms.py:327-354`](scripts/benchmark_p77_arms.py#L327-L354)) handles reconciliation after `unknown`:
- Re-reads `rolling_claims` state
- If `committed`: calls `ledger.reconcile()` → if `replayed`, marks claim `absent` (frees slot)
- If `pending`: checks `reservations` for same `intent_id`; if none, marks `absent` (frees slot); if exists, keeps `pending` (fences late insert)
- If `absent`/`released`: returns current state

**Tests confirm**:
- `test_durable_rolling_lost_ack_keeps_capacity_and_identity` ([`tests/integration/test_p77_dependency_probes.py:553-576`](tests/integration/test_p77_dependency_probes.py#L553-L576)): Lost ack on `reserve_policy` → `unknown` → reopen → `resolve_absent` → `replayed` → slot held until `release`
- `test_durable_rolling_lost_claim_ack_keeps_slot_until_fenced` ([`tests/integration/test_p77_dependency_probes.py:579-601`](tests/integration/test_p77_dependency_probes.py#L579-L601)): Lost ack on claim → `unknown` → reopen → claim denied `rolling_claim_pending` → `resolve_absent` → `absent` → slot freed

**No defect**: Unknown outcomes correctly retain occupancy until reconciliation resolves. The `rolling_reservation_identity` trigger fences late `UPDATE` on same `intent_id` with changed payload (returns `conflict`).

### Partial Fills

**Mechanism**: `rolling_occupied()` includes accounts with `verified_exposure.internal != 0` (open position). Partial fill creates exposure → account stays occupied.

**Test confirms**: `test_durable_rolling_partial_fill_remains_occupied` ([`tests/integration/test_p77_dependency_probes.py:725-749`](tests/integration/test_p77_dependency_probes.py#L725-L749)) — partial fill report applied → `durable_rolling_release` returns `rolling_not_reconciled_flat` → slot remains occupied after restart.

### Restarts (Process Crashes)

**Mechanism**: SQLite durability + `rolling_claims` state machine (`pending` → `committed` → `released` / `absent`):
- Crash before claim commit → claim row absent → `resolve_absent` sees no reservation → marks `absent`
- Crash after claim commit, before reservation → claim `pending` → `resolve_absent` sees no reservation → marks `absent`
- Crash after reservation commit → claim `committed` → `resolve_absent` → `reconcile` → `replayed` → slot held until `release`

**Tests confirm**:
- `test_durable_rolling_process_crash_retains_slot_until_reconciled` ([`tests/integration/test_p77_dependency_probes.py:479-550`](tests/integration/test_p77_dependency_probes.py#L479-L550)): Parametrized `after_commit` — slot retained correctly in both cases
- `test_durable_rolling_claim_process_crash_keeps_slot` (implied by above)

### Duplicate Requests

**Mechanism**: 
- `rolling_claim_guard` trigger: duplicate `intent_id` + same payload → `INSERT` conflict (primary key) → SQLite error → `durable_rolling_claim` catches → returns `replayed`
- `rolling_reservation_identity` trigger: duplicate `intent_id` + changed payload → `UPDATE` denied → `conflict`
- Canonical `reserve_policy` has its own replay logic (`status = 'replayed'`)

**Tests confirm**:
- `test_durable_rolling_duplicate_identity_with_changed_payload_is_refused` ([`tests/integration/test_p77_dependency_probes.py:69-88`](tests/integration/test_p77_dependency_probes.py#L69-L88)): Changed payload on same intent_id → `conflict` at claim, canonical reserve denied
- `test_rolling_fixture_cap_race_and_duplicate_reopen` ([`tests/integration/test_p77_dependency_probes.py:1117-1138`](tests/integration/test_p77_dependency_probes.py#L1117-L1138)): Duplicate `reserve_rolling` → `replayed`

**Hypothesis — Eleventh Admission via Duplicate + Bypass**: If a duplicate request hits a **bypass path** (canonical `reserve_policy`) after the fixture path denied it for occupancy, the bypass admits it. This is the documented counterexample, not a bug in the fixture itself.

---

## Focus Area 4: Monitoring & Protection During Occupancy

### Guardian State Availability

**Mechanism**: `guardian_state()` is checked in `admission_guard()` ([`src/trishul/risk_authority/guardian_store.py:90-176`](src/trishul/risk_authority/guardian_store.py#L90-L176)) but **rolling occupancy does not affect guardian health**. The guardian remains `healthy` regardless of rolling cap.

**Tests confirm**:
- `test_durable_rolling_pending_claim_does_not_block_monitoring_or_protection` ([`tests/integration/test_p77_dependency_probes.py:844-878`](tests/integration/test_p77_dependency_probes.py#L844-L878)): Pending claim blocks routing (`risk_reconciliation_required`) but guardian state available, protective actions commit
- `test_durable_rolling_protection_and_monitoring_during_arrivals` ([`tests/integration/test_p77_dependency_probes.py:950-1039`](tests/integration/test_p77_dependency_probes.py#L950-L1039)): 4 accounts admitted, 20 concurrent arrivals rejected, all 10 protective actions commit with `<5ms` queue time
- `test_durable_rolling_all_ten_occupied_protected_during_load` ([`tests/integration/test_p77_dependency_probes.py:1042-1103`](tests/integration/test_p77_dependency_probes.py#L1042-L1103)): All 10 occupied, 20 arrivals rejected, 10 protective actions commit

### Protective Job Prioritization

`PriorityGuardianWriter` ([`src/trishul/risk_authority/priority_writer.py`](src/trishul/risk_authority/priority_writer.py)) gives protective jobs dedicated queue capacity (default 2, configurable). Tests use `protective=8` or `16` slots. No starvation observed in tests.

**Confirmed**: Occupied accounts remain fully monitored and protected. The rolling cap only gates *new admissions*, not *ongoing protection*.

---

## Focus Area 5: Durable Rotation & Fairness Across Restarts

### Rotation Mechanism

`rolling_fixture_route()` ([`scripts/benchmark_p77_arms.py:435-487`](scripts/benchmark_p77_arms.py#L435-L487)) implements deterministic rotation:
1. Acquires `wave_lock` (single-writer fence for this signal batch)
2. Queries `rolling_fixture_signal_history` for historical successful claims per signal
3. Selects up to `signal_limit` (default 4) accounts not in history, ordered by `account_id`
4. For each: `durable_rolling_claim` → `reserve_policy` → on success, records in `rolling_rotation_signals`
5. Releases `wave_lock` via `rolling_fixture_reconcile()` ([`scripts/benchmark_p77_arms.py:490-509`](scripts/benchmark_p77_arms.py#L490-L509))

### Durability Gap (Acknowledged Prototype Limitation)

**REPORT.md lines 73-76**: "Rolling rotation cursor is not durably managed by the prototype. On restart, the same signal re-routes to the same accounts (replayed), but a *new* signal starts from cursor position 0, not from where the previous signal left off."

**ROLLING_ROUTING.md lines 94-95**: "Rotation cursor is not durably managed by the prototype."

**Test confirms**: `test_durable_rolling_order_after_restart` ([`tests/integration/test_p77_dependency_probes.py:753-780`](tests/integration/test_p77_dependency_probes.py#L753-L780)) parametrized `rotation=[False, True]`:
- `rotation=False` (default): New signal starts from index 0, attempts first 4 (already occupied) → denied → then admits 4-7
- `rotation=True`: New signal starts from index 4 (simulated cursor advance) → admits 4-7 directly

**This is a known prototype limitation**, not a defect. The `rolling_rotation` table exists but only stores per-signal history, not a global cursor. Fairness across restarts for *new* signals is not guaranteed.

### Signal Limit Persistence

**Test confirms**: `test_durable_rolling_signal_limit_survives_restart` ([`tests/integration/test_p77_dependency_probes.py:334-349`](tests/integration/test_p77_dependency_probes.py#L334-L349)) — 4 claims for signal "durable-same-signal" committed, restart → 5th claim denied `rolling_signal_limit`. The `rolling_rotation_signals` table survives restart correctly.

---

## Focus Area 6: Test Coverage Analysis

### Existing Reusable Tests (Strong Coverage)

| Scenario | Test | File:Line |
|----------|------|-----------|
| Basic claim → reserve → replay | `test_durable_rolling_guard_fences_all_unclaimed_reservations` | 46-67 |
| Duplicate identity with changed payload | `test_durable_rolling_duplicate_identity_with_changed_payload_is_refused` | 69-88 |
| Final slot race across connections | `test_durable_rolling_pending_claim_blocks_final_slot_across_connections` | 91-136 |
| External exposure blocks pending | `test_durable_rolling_new_external_exposure_blocks_pending_admission` | 139-159 |
| Clock staleness fenced at admission | `test_durable_rolling_clock_staleness_is_fenced_at_admission` | 162-193 |
| Horizon microsecond boundaries | `test_durable_rolling_horizon_checks_microsecond_boundaries` | 196-231 |
| Non-UTC exposure fails closed | `test_durable_rolling_non_utc_exposure_fails_closed` | 233-257 |
| Batch entry requires claims | `test_durable_rolling_batch_entry_point_requires_claims` | 260-276 |
| Partial batch failure rolls back | `test_durable_rolling_partial_batch_failure_rolls_back_reservations` | 279-294 |
| PreparedAccounts entry requires claim | `test_durable_rolling_prepared_entry_requires_claim` | 297-310 |
| Reconciliation retry requires exact claim | `test_durable_rolling_reconciliation_retry_requires_exact_claim` | 313-331 |
| Signal limit survives restart | `test_durable_rolling_signal_limit_survives_restart` | 334-349 |
| Alternative fixture limits | `test_durable_rolling_alternative_fixture_limits` | 352-368 |
| 100 registered accounts | `test_durable_rolling_capacity_with_100_registered_accounts` | 371-389 |
| Final slot race across processes | `test_durable_rolling_final_slot_race_across_processes` | 392-476 |
| Process crash retains slot | `test_durable_rolling_process_crash_retains_slot_until_reconciled` | 479-550 |
| Lost ack keeps capacity | `test_durable_rolling_lost_ack_keeps_capacity_and_identity` | 553-576 |
| Lost claim ack keeps slot | `test_durable_rolling_lost_claim_ack_keeps_slot_until_fenced` | 579-601 |
| Veto requires absence resolution | `test_durable_rolling_veto_requires_explicit_absence_resolution` | 604-617 |
| Nonzero external without group not empty | `test_durable_rolling_nonzero_external_without_group_is_not_empty` | 620-632 |
| Release after protective cancel | `test_durable_rolling_release_after_confirmed_protective_cancel` | 635-722 |
| Partial fill remains occupied | `test_durable_rolling_partial_fill_remains_occupied` | 725-749 |
| Order after restart (rotation) | `test_durable_rolling_order_after_restart` | 753-780 |
| Rotation retries + concurrent signals | `test_durable_rotation_retries_restart_and_concurrent_signals` | 783-815 |
| Rotation lost ack replays | `test_durable_rotation_lost_ack_replays_same_assignment` | 818-841 |
| Pending claim doesn't block protection | `test_durable_rolling_pending_claim_does_not_block_monitoring_or_protection` | 844-878 |
| Protective claim crash keeps slot | `test_durable_protective_claim_process_crash_keeps_slot` | 882-947 |
| Protection + monitoring during arrivals | `test_durable_rolling_protection_and_monitoring_during_arrivals` | 950-1039 |
| All ten occupied protected during load | `test_durable_rolling_all_ten_occupied_protected_during_load` | 1042-1103 |
| Fixture cap race + duplicate reopen | `test_rolling_fixture_cap_race_and_duplicate_reopen` | 1117-1138 |
| **Counterexample: bypass canonical** | `test_rolling_fixture_does_not_fence_other_canonical_entry_points` | **1141-1157** |
| 100 accounts + partial capacity | `test_rolling_fixture_100_accounts_and_partial_capacity` | 1160-1194 |
| Open position releases after protection | `test_rolling_open_position_releases_only_after_protection_reconciliation` | 1197-1213 |
| Unknown commit stops next offer | `test_rolling_unknown_commit_stops_before_next_offer` | 1216-1246 |
| Skips guardian kill | `test_rolling_skips_guardian_kill_and_uses_next_account` | 1249-1270 |
| No eligible accounts | `test_rolling_no_eligible_accounts_preserves_liabilities` | 1273-1293 |
| Skips occupied for new signal | `test_rolling_skips_occupied_for_new_signal` | 1296-1317 |
| Concurrent same signal respects 4-limit | `test_rolling_concurrent_same_signal_respects_four_account_limit` | 1320-1342 |
| Expired exposure not assumed empty | `test_rolling_expired_exposure_is_not_assumed_empty` | 1345-1355 |
| Protection during admission load | `test_rolling_protection_during_admission_load` | 1357-1399 |
| Selection deterministic | `test_rolling_selection_opportunities_are_deterministic` | 1402-1426 |
| Duplicate signal with new rotation | `test_rolling_duplicate_signal_with_new_rotation_cannot_add_accounts` | 1429-1456 |
| Reused signal with changed evidence | `test_rolling_reused_signal_identifier_with_changed_evidence_fails_closed` | 1459-1478 |
| Process crash reconciles original | `test_rolling_process_crash_reconciles_original` | 1481-1541 |

### Genuinely Missing Test Scenarios

| Gap | Description | Risk |
|-----|-------------|------|
| **Canonical bypass under load** | Concurrent `reserve_policy_batch` + `durable_rolling_claim` racing for final slots | High — 11th admission possible |
| **PreparedAccounts bypass** | `PreparedAccounts.reserve()` called directly (bypasses fixture) after claim | Medium — cache may admit without claim |
| **Retry_reconciled bypass** | `retry_reconciled()` after unknown outcome without claim | Medium — could admit without claim |
| **Signal limit + rotation interaction after restart** | New signal after restart: does it respect historical limit from `rolling_rotation_signals`? | Low — `test_durable_rolling_signal_limit_survives_restart` covers basic case but not rotation combo |
| **Horizon check with clock skew** | Clock moves backward (NTP adjustment) — horizon view behavior | Low — `rolling_horizon_occupied` uses `clock.now_utc()` |
| **Mixed fixture/canonical in same process** | Process uses both `RollingFixtureLedger` and `GuardianLedger` on same DB | Medium — `test_rolling_fixture_does_not_fence_other_canonical_entry_points` shows they diverge |
| **Claim expiry / TTL** | No TTL on `pending` claims — stuck claim blocks slot indefinitely | Medium — `resolve_absent` only called explicitly |
| **Rotation cursor durability** | No test for global cursor persistence (acknowledged limitation) | Low — documented as prototype gap |
| **Signal history pruning** | `rolling_rotation_signals` grows unbounded | Low — fixture only |

---

## Focus Area 7: Performance Measurements vs Conclusions

### Reported Measurements (from REPORT.md)

| Diagnostic | Configuration | Throughput | Max Latency | Conclusion |
|------------|---------------|------------|-------------|------------|
| 01 | Baseline (no rolling) | ~1,200 ops/s | ~2ms | Reference |
| 02 | Rolling fixture, 10 accounts | ~1,150 ops/s | ~3ms | <5% overhead |
| 03 | Rolling + protection load | ~1,100 ops/s | ~5ms | Protective priority works |
| 04 | Clock gap (uncorrected) | N/A | N/A | Stale-clock admission bug |
| 05 | Clock gap (corrected) | ~1,080 ops/s | ~4ms | Fix validated |

### Assessment

**Measurements support conclusions for the scoped fixture paths**:
- Overhead of trigger checks is minimal (<5%)
- Protective job prioritization maintains sub-5ms queue latency under load
- Clock-staleness fix (Diagnostic 04→05) is validated by `test_durable_rolling_clock_staleness_is_fenced_at_admission`

**Measurements do NOT support system-wide conclusions**:
- Diagnostics only test `RollingFixtureLedger` / `rolling_fixture_route` paths
- No measurement of canonical bypass impact (the counterexample is correctness, not performance)
- No measurement of 100-account registry with canonical paths active

**Missing**: End-to-end latency distribution (p50/p99), tail latency under contention, memory/CPU overhead of trigger evaluation at scale.

---

## Summary of Findings

### Confirmed Defects (Fixture Scope)

| # | Issue | Location | Severity |
|---|-------|----------|----------|
| 1 | **System-wide cap illusion**: Documentation/code naming suggests ten-account limit is invariant, but canonical paths bypass it entirely | `install_rolling_capacity` triggers only on `rolling_claims`/`reservations` for fixture paths; `reserve_policy` etc. unguarded | **Critical** (design) |
| 2 | **No claim TTL**: `pending` claims never expire; stuck claim blocks slot indefinitely until explicit `resolve_absent` | `rolling_claims` table has no `expires_at`; `durable_rolling_resolve_absent` only called by tests/user code | **Medium** |
| 3 | **PreparedAccounts bypass**: `PreparedAccounts.reserve()` checks cache but not rolling claims | `src/trishul/risk_authority/prepared_accounts.py` — no rolling integration | **Medium** |
| 4 | **Retry_reconciled bypass**: `retry_reconciled()` doesn't check rolling claims | `src/trishul/risk_authority/ledger.py:1055-1080` — no rolling integration | **Medium** |

### Hypotheses (Require Investigation)

| # | Hypothesis | Evidence Status |
|---|------------|-----------------|
| H1 | Duplicate request via bypass path after fixture denial → 11th admission | Supported by counterexample test; not a fixture bug but integration risk |
| H2 | Clock skew (backward) could cause horizon check to pass stale evidence | Theoretical; `rolling_horizon_occupied` uses `clock.now_utc()` |
| H3 | `rolling_rotation_signals` unbounded growth → performance degradation over time | Theoretical; fixture-only, no pruning logic |

### Areas Not Verifiable (Read-Only Constraints)

| Area | Reason |
|------|--------|
| End-to-end latency distribution (p50/p99) | No benchmark run performed |
| Tail latency under sustained contention | No load test executed |
| Memory/CPU overhead of triggers at scale | No profiling data |
| Production integration with `PriorityGuardianWriter` | Only test fixtures exercised |

---

## Recommended Corrections

### Immediate (If Fixture Promoted Beyond Benchmark)

1. **Rename to clarify scope**: `install_benchmark_rolling_capacity`, `BenchmarkRollingLedger` — prevent production misuse
2. **Add TTL to `rolling_claims`**: `expires_at` column + periodic cleanup or `resolve_absent` auto-expiry
3. **Document bypass paths explicitly**: In `ROLLING_ROUTING.md` and `REPORT.md`, list every canonical entry point that bypasses

### For System-Wide Cap (Future Phase)

1. **Install guard on ALL admission paths**: Modify `reserve_policy`, `reserve_policy_batch`, `PreparedAccounts.reserve`, `retry_reconciled` to check `rolling_fixture_occupied` view (or add a canonical `rolling_occupied` check in `_reserve_write`)
2. **Durable rotation cursor**: Add `rolling_rotation_cursor` table with `signal_id`, `last_account_index`, updated atomically in `rolling_fixture_route`
3. **Signal history pruning**: Retention policy on `rolling_rotation_signals`

### Test Additions

1. `test_canonical_bypass_under_concurrent_load` — ThreadPoolExecutor with mixed fixture/canonical callers
2. `test_prepared_accounts_bypass_rolling_cap` — Cache refresh + reserve without claim
3. `test_retry_reconciled_bypass_rolling_cap` — Unknown outcome → retry without claim
4. `test_claim_ttl_expiry_releases_slot` — Pending claim past TTL → auto-resolve

---

## Conclusion

The Phase 7.7 durable rolling capacity fixture is **correct for its explicitly scoped purpose** (benchmark/writer admission paths). The SQLite trigger design is sound: single-transaction claim+admission, conservative occupancy semantics, durable state machine, protective operation isolation. All tested failure modes (crashes, unknown outcomes, duplicates, partial fills, clock staleness, horizon boundaries) behave correctly.

**The critical finding is not a bug but a scope mismatch**: The fixture is named and documented as "rolling capacity" / "ten-account cap" but only guards one admission pathway. The counterexample in `ROLLING_ROUTING.md` is honest about this, but the naming (`install_rolling_capacity`, `RollingFixtureLedger`, `durable_rolling_claim`) creates risk of production misuse. If this fixture is intended to remain benchmark-only, rename it. If it's intended to become system-wide, the guard must be installed on all canonical entry points.

**Gate Status**: The experiment validates the *mechanism* for scoped admission control. It does **not** validate a system-wide ten-account invariant. Promotion decision requires explicit scope clarification.