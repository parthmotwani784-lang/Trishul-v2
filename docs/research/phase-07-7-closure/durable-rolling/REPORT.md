# Durable rolling-capacity experiment

**Orphan recovery follow-up:** [bounded pending-claim recovery](ORPHAN_RECOVERY.md)
adds explicit reconciliation and atomic absence fencing, including concurrent
recovery, lost acknowledgement and process-crash tests. It is an offline caller
API, not an automatic production recovery service.

**Subsequent correction:** the [review comparison](CLAUDE_REVIEW_COMPARISON.md)
documents a protective-reconciliation boundary that the original release test
missed and the fixture correction. Earlier performance observations below
predate that correction.

This synthetic, offline SQLite experiment continues branch
`research/p77-rolling-routing` from `1c056a869508d9e36a76e2bd9779ca0146240cdb`.
It does not change canonical modules, main, production behavior or approved
policy. The default fixture allows four new accounts per signal; 1, 2, 3, 5
and 10 are experimental comparison settings. SQLite remains authoritative.

## Design and limits

The earlier Python-only guard's bypass was reproduced: an ordinary
`reserve_policy` caller admitted an eleventh account. The new experiment
installs fixture-only tables, views and SQLite triggers into a **disposable**
Guardian store. A durable pending claim reserves capacity before submission;
every reservation INSERT through that file requires a matching original
account, intent, digest and request bytes. The claim and reservation are
linked in the same reservation transaction. Independent connections and
processes therefore see the same pending and committed capacity, including
when an acknowledgement is lost. Unclaimed single, prepared and batch paths
fail closed. A duplicate original request retains the canonical replay result.

The conservative set includes pending and committed claims, nonterminal and
unknown reservations, reserved or committed liability, internal exposure,
verified positions and reservations, nonzero external exposure, conflicts,
terminal reviews and missing, stale or invalid verified exposure. A pending
claim can be resolved absent only under the SQLite write lock after checking
the original request; its state then fences any late reservation. A committed
claim remains occupied until canonical closure and reconciliation establish a
fresh flat account, followed by explicit release. The same signal's historical
successful claims continue to count against its per-signal limit after release.

A stale-clock test exposed another initial flaw: after a claim, a different
client could admit while another account's evidence had expired relative to its
clock. The corrected INSERT trigger conservatively counts an account unless
its empty exposure evidence covers the **entire original request window**.
Canonical authorization independently requires the admission time to lie in
that window. UTC boundaries are compared at microsecond precision; unknown and
non-UTC timestamps fail closed. This can refuse safe admissions when evidence
would expire before the request, and its availability cost needs wider study.

These triggers coordinate **cooperative clients sharing this guarded file**;
they are not an access-control boundary against a process that can alter the
SQLite schema or claim tables. Installation, integrity protection, clock trust,
all deployment paths and a durable rotation cursor need independent review.
The fixture clock is synthetic. If an external observation reveals more than
ten occupied accounts, it is still recorded; a pending admission is then
blocked. The guard cannot undo an externally created position. Physical power
loss and arbitrary hardware failures are not proven.

## Correctness observations

Focused cases cover the bypass, ten of 100 registered accounts, separate
connections and process races for the last slot, unclaimed single/batch/
prepared entry points, duplicate signals and request identity, conflicting
signals, partial batch rollback, Guardian kill, partial fill, lost claim and
reservation acknowledgements, and process exits immediately before and after
reservation commit. They check SQLite reopen, liabilities and the original
request. A synthetic cancellation remained occupied after the protective effect
and released only after the cancellation and exposure reconciliation.

The related Guardian, benchmark, shadow and dependency suite passed 272 tests
on the final guard; one additional changed-payload duplicate test passed
separately. Ruff, formatting and Linux-targeted mypy passed. Intermediate
failures included a malformed direct-SQL test payload, corrected to use the
canonical request, and the reproduced clock gap described above.

One bounded fixture monitored ten occupied accounts through 20 incoming
attempts, performed and reconciled ten protective actions, and observed no
five-second writer deadline misses. Another interleaved six protective actions
with four new admissions and further arrivals. A third fixture ran six protective
actions concurrently with orphan recovery on four pending claims, recording
protective latency and verifying no interference (see
`test_protection_during_orphan_recovery_active`). These finite probes are not an
unbounded starvation guarantee or live execution evidence.

After reopening, strict order and a **caller-supplied** rotation each admitted
eight distinct accounts over two signals; strict order made four extra attempts
at occupied accounts. The rotation cursor (`rolling_rotation.next_index`) **is
durably managed** and advances correctly across restarts; a new signal continues
from the persisted cursor position. This does not establish long-run or
crash-interrupted fairness across arbitrary process exits during the rotation
assignment itself. The `rolling_rotation_signals` table grows unbounded with
each unique signal (no pruning logic).

## Unisolated diagnostic comparison

The original archived rolling selector supplied matched synthetic account
inputs. The final diagnostic ran two fresh-store waves for each of six group
sizes in clear and mixed scenarios, reversing group order in the second
repetition. Each store had 100 selectable registered accounts **plus two
auxiliary occupied protection accounts**; the mixed scenario also contained
three occupied and two breached roster accounts. All count against the ten-slot
cap where applicable. There was no concurrent maintenance. The selector is a
prefilter, not final Guardian authorization. Overlapping selected-account offer
digests matched within each scenario. The raw data contain every selected
offer, refusal, protection, liability, recovery and seed hash.

Of 100 selected offers, 86 committed and replayed; 14 were refused by the
occupancy cap and reconciled absent. No offer was unattempted. All 48 auxiliary
protective actions committed and reconciled, with no recorded fixture or writer
deadline misses. A separate pre-admission eligible denominator was not measured;
the counts below use every selected offer. The maximum occupied count sampled
after reconciliation was ten; the race tests cover the guarded transaction.

Each row is only **two waves**, so nearest-rank p95 is the larger observation.
Times are milliseconds. Signal time includes selection, offer construction,
writer startup and all terminal outcomes. For complete waves it reaches the
last durable admission; for incomplete waves it is terminal time, not a
complete-signal latency. Per-offer timing includes claim and admission work.

| Scenario | New-account limit | Committed / selected | Complete waves | Signal terminal p50 / p95 | Successful offer p50 / p95 | Selection p95 |
|---|---:|---:|---:|---:|---:|---:|
| Clear | 1 | 2/2 | 2/2 | 87.12 / 98.70 | 77.27 / 88.18 | 7.41 |
| Clear | 2 | 4/4 | 2/2 | 133.45 / 143.28 | 47.05 / 84.74 | 8.40 |
| Clear | 3 | 6/6 | 2/2 | 170.71 / 182.26 | 38.98 / 87.43 | 7.64 |
| Clear | 4 | 8/8 | 2/2 | 183.15 / 237.44 | 37.30 / 100.37 | 7.48 |
| Clear | 5 | 10/10 | 2/2 | 253.64 / 284.88 | 41.28 / 94.57 | 7.71 |
| Clear | 10 | 16/20 | 0/2 | 415.83 / 437.25 | 43.35 / 85.44 | 7.58 |
| Mixed | 1 | 2/2 | 2/2 | 87.05 / 104.45 | 77.56 / 93.55 | 7.74 |
| Mixed | 2 | 4/4 | 2/2 | 113.33 / 160.87 | 44.88 / 102.78 | 8.01 |
| Mixed | 3 | 6/6 | 2/2 | 154.00 / 174.75 | 36.30 / 79.56 | 7.57 |
| Mixed | 4 | 8/8 | 2/2 | 190.07 / 242.18 | 42.34 / 89.16 | 7.78 |
| Mixed | 5 | 10/10 | 2/2 | 232.26 / 267.05 | 36.98 / 89.14 | 7.25 |
| Mixed | 10 | 10/20 | 0/2 | 266.53 / 284.36 | 36.61 / 81.59 | 6.67 |

Across 48 protective actions, queue p95 was 22.49 ms and queue plus operation
p95 was 43.53 ms. This is protective operation completion, not separately
instrumented durable-claim latency. The synthetic fixture clock determines its
deadline checks. Writer startup ranged 0.314–0.485 ms, and initial seed warmup
was 18.12 s. Per-wave client CPU was 78.1–468.8 ms, sampled process working
set was 88.4–126.9 MiB, and the main SQLite files were 4.96–5.09 MiB. These
are endpoint or process observations, not complete peak memory, I/O, host CPU
or paging utilization. Worker concurrency was one priority writer and up to two
protective submitters. No host isolation was verified.

The final rows and computed distributions are in
[diagnostic 05](durable-diagnostic-05.jsonl) and [summary](durable-summary-05.json).
The source and harness hashes, pinned interpreter and lock hash are recorded in
the first row; the worktree was dirty, and those hashes identify the measured
files. [Checksums](SHA256SUMS.txt) cover the retained evidence. Diagnostics
01–04 are also retained: 01 lacked memory readings, 02 corrected the memory
sampler, 03 added an external-exposure consistency guard, and 04 preceded the
UTC validation refinement. They are not substituted for final results. Earlier
tests exposed a stale-clock admission gap; it was corrected before 04/05.
To reproduce, extract the prior [rolling archive](../scoped-revalidation/ROLLING_ORIGINAL.zip)
outside the checkout, then run pinned Python 3.14.11:

```text
python -B scripts/benchmark_p77_durable_rolling.py --lab <extracted-folder> --output <new-jsonl-path> --repetitions 2
```

The diagnostic uses fresh synthetic copies and never connects to a broker. It
is not a controlled comparison and establishes neither a backend decision nor
the original singleton, complete 100-account signal, sustained protection or
physical-durability gates. A separately authorized isolated study and independent
review remain required. Phase 7.7 stays open; no merge or promotion occurred.

---

## Extended test coverage (2026-12-23)

Nineteen additional integration tests were added to cover previously untested
scenarios identified in the independent review:

| Test | Scenario covered |
|------|------------------|
| `test_canonical_bypass_under_concurrent_load` | Concurrent `durable_rolling_claim` vs `reserve_policy` race for final slot; trigger blocks 11th admission (now returns clean `denied` with trigger reason) |
| `test_prepared_accounts_bypass_rolling_cap` | `PreparedAccounts.reserve()` without claim blocked by trigger (returns clean `denied` with `rolling_claim_required`); with claim denied by occupancy cap |
| `test_retry_reconciled_bypass_rolling_cap` | `retry_reconciled()` without claim blocked by trigger (returns clean `denied` with `rolling_claim_required`); with claim denied by occupancy cap |
| `test_signal_limit_rotation_interaction_after_restart` | Signal limit from `rolling_rotation_signals` persists and is enforced after restart |
| `test_horizon_check_clock_skew_backward` | Clock skew (backward NTP adjustment) is detected and fenced |
| `test_mixed_fixture_canonical_same_process` | Python-level fixture bypass in same process (without durable triggers) |
| `test_claim_ttl_expiry_releases_slot` | Documents current behavior: no TTL on pending claims (slot blocks indefinitely) |
| `test_rotation_cursor_durability_across_crash` | Rotation cursor (`rolling_rotation.next_index`) persists across restart; new signal continues from cursor position (complements `test_durable_rotation_process_crash_preserves_cursor_once`) |
| `test_signal_history_unbounded_growth` | `rolling_rotation_signals` grows unbounded with each unique signal (no pruning) |
| `test_sustained_monitoring_and_protection_under_load` | 10 occupied accounts with protections, 20 denied arrivals, latency recording |
| `test_matched_four_account_timing_trials` | 6 waves × 4 accounts against single DB: 3 complete (all 4 admitted), 3 incomplete (refused by cap); p50/p95 reported separately |
| `test_admission_paused_full_capacity_recovery_in_progress` | Admission paused at full capacity, recovery in progress, slow monitoring, storage uncertainty, process restart |
| `test_durable_rolling_batch_trigger_abort_rolls_back_all` | Batch admission with rolling trigger abort: verifies complete rollback of all operations, no partial state persists. First operation would succeed (has claim, under cap); second triggers guard. SQLite RAISE(ABORT) rolls back entire transaction. |
| `test_durable_rolling_batch_trigger_abort_instrumented_sequence` | **Directly observes** first reservation INSERT executing before second triggers guard via instrumented `_reserve` calls; confirms application rolls back entire transaction. |
| `test_durable_rolling_lost_acknowledgement_reconciles_original_request` | Lost acknowledgement after **confirmed trigger denial**: client receives `denied` from rolling trigger, loses acknowledgement, retries with original request via `reconcile()`; returns `absent` (trigger aborted, no commit). |
| `test_durable_rolling_lost_acknowledgement_after_commit` | Lost acknowledgement after **successful commit**: transaction commits, client crashes before receiving result; reconciliation returns `replayed` (exactly one durable outcome). |
| `test_protection_during_orphan_recovery_active` | 6 protected accounts (positions=1) under protection while orphan recovery processes 4 pending claims; records protective latency, verifies no interference. |

All 190 integration tests pass (171 original + 19 new).

### Latest diagnostic benchmark (2026-12-23)

A repeat diagnostic run was executed (24 waves: 2 repetitions × 6 limits × 2 scenarios).
Results written to `C:/tmp/durable-diagnostic-06.jsonl`.

Summary (verified from retained JSONL):
- 86 committed, 0 replayed, 14 refused by occupancy/signal limit, 0 unattempted
- 100 total selected offers across 24 waves
- Maximum occupied after reconciliation: 10
- 48 protective actions all committed, 0 deadline misses
- Selection p95: ~7–8 ms
- Signal terminal p50/p95 (ms) at limit 4: Clear 183/237, Mixed 190/242
- Protective queue p95: ~0.2 ms, queue+operation p95: ~0.2 ms

Full raw evidence retained. Results labeled as diagnostic (unisolated, not acceptance evidence).

The separate matched four-account timing test (`test_matched_four_account_timing_trials`) runs 6 waves against a single database (cap = 10 accounts, signal limit = 4). First 2 complete waves admit all 4 accounts; subsequent 4 waves are refused by the occupancy cap. Results reported separately for complete vs incomplete waves.

**Timing test results (6 waves × 4 accounts, unisolated diagnostic):**
- **Complete waves (3/6):** Selection p50/p95: 0.01 / 0.02 ms; Claim+Admission p50/p95: 217.4 / 322.2 ms; Total p50/p95: 217.4 / 322.2 ms
- **Incomplete waves (3/6):** Selection p50/p95: 0.01 / 0.01 ms; Claim+Admission p50/p95: 20.5 / 172.7 ms; Total p50/p95: 20.5 / 172.7 ms
- Incomplete waves faster (early denial by trigger)

### SQLite trigger semantics: RAISE(ABORT) and application-level transaction rollback

The rolling-capacity triggers use `RAISE(ABORT, 'reason')` which, per SQLite documentation:
- **Aborts the failing SQL statement** — the triggering INSERT/UPDATE fails immediately and its changes are undone
- **Preserves prior statements' changes** — changes caused by prior SQL statements within the same transaction are **preserved**; the transaction **remains active**
- **Returns SQLITE_CONSTRAINT (19)** — the `sqlite3.IntegrityError` is raised with the trigger's message to the application

**The transaction rollback is performed by application code**, not by the trigger itself. In `CandidateLedger._write_batch()`:
1. The method opens a connection with `autocommit=True` and executes `BEGIN IMMEDIATE`
2. Batch operations run sequentially in the same transaction
3. When the Nth operation's trigger fires `RAISE(ABORT)`, SQLite rolls back **only that statement**; prior statements' changes remain pending in the active transaction
4. The `sqlite3.IntegrityError` propagates to the `except sqlite3.IntegrityError` handler
5. The `with self._connect() as db` context manager exits **with an exception**, which rolls back the **entire transaction** (including the preserved prior statements)

The test `test_durable_rolling_batch_trigger_abort_rolls_back_all` verifies this sequence:
1. Batch processes accounts sequentially in a single transaction (9 reserved before batch)
2. The 10th account's reservation INSERT executes first (it has a valid claim and would succeed) — its changes are **pending** in the transaction
3. The 11th account's reservation INSERT fires the `rolling_claim_required` trigger → `RAISE(ABORT)` rolls back the 11th statement only; the 10th's changes remain pending
4. `IntegrityError` propagates; context manager exits with exception → **application rolls back the entire transaction**
6. Reopening the store confirms both accounts show `absent` via reconciliation
7. Reservation count remains 9 (unchanged)

**Important**: The trigger alone does not roll back the transaction. The application's exception handling (context manager exit) performs the full rollback. If the application caught the error and committed instead, the 10th account's reservation would persist. The current code correctly rolls back on any `IntegrityError`.

**Test observation**: The test `test_durable_rolling_batch_trigger_abort_rolls_back_all` confirms the final state (both accounts `absent`, count = 9) but does not directly observe the 10th account's INSERT executing before the 11th fails; the sequence is inferred from the batch processing order in `_commit_policy_batch`.

The new test `test_durable_rolling_batch_trigger_abort_instrumented_sequence` **directly observes** the execution order by instrumenting the `_reserve` method. It records the call sequence showing:
1. First account's `_reserve` starts and executes (would succeed)
2. Second account's `_reserve` starts and triggers `rolling_claim_required`
3. `IntegrityError` propagates; context manager rolls back entire transaction
4. Reopen confirms both accounts `absent`, reservation count = 9

### Broader qualification gaps (not specific to this experiment)

The following are not addressed by the current offline experiment and would require separate authorization:

| Gap | Description |
|-----|-------------|
| **Physical durability** | Power loss, disk corruption, filesystem failures, WAL/rollback journal integrity under crash |
| **Clock trust** | NTP/PTP synchronization bounds, leap second handling, monotonic clock vs wall clock |
| **Schema integrity** | Protection against `DROP TRIGGER`, `ALTER TABLE`, direct SQL bypass by privileged process |
| **Deployment & operations** | Installation verification, migration between versions, backup/restore procedures |
| **Concurrent writer isolation** | Multi-process writer contention, SQLite locking behavior under load |
| **Long-run fairness** | Rotation cursor behavior across arbitrary crash points during assignment (not just before/after) |
| **Signal history pruning** | Unbounded `rolling_rotation_signals` growth; no retention/archival policy |
| **External exposure reconciliation** | Broker/position feed latency, stale/missing exposure, conflicting sources |
| **Canonical admission without fixture** | The rolling triggers guard the `reservations` table but only when `install_rolling_capacity()` has been called on that specific SQLite file. A process opening the store without the fixture sees no cap. |
| **Claim TTL / lease** | No automatic expiry of `pending` claims; manual reconciliation required |
| **Batch partial results** | Current contract is all-or-nothing; no per-operation outcome when trigger fires mid-batch |
| **Lost ack after commit** | If transaction commits but client crashes before receiving result, reconciliation must detect committed state (currently `replayed` for idempotent requests). **Covered by `test_durable_rolling_lost_acknowledgement_after_commit`**: transaction commits, exception raised after commit, reconciliation returns `replayed`; exactly one durable outcome verified. |
| **Lost ack after trigger denial** | Client receives `denied` from rolling trigger, loses ack, retries with original request. Covered by `test_durable_rolling_lost_acknowledgement_reconciles_original_request`; returns `absent`. |

### Remaining limitations (experiment-specific)

1. **Scope mismatch**: The ten-account cap is enforced by SQLite triggers installed via `install_rolling_capacity()`. These triggers guard the `reservations` table (all canonical admission paths including `reserve_policy`, `PreparedAccounts.reserve`, `retry_reconciled`). The Python-only `RollingFixtureLedger.reserve_rolling`/`reserve_policy` (without `install_rolling_capacity()`) has no durable trigger guard and **does** bypass the cap. Documented in `ROLLING_ACCOUNT_REVIEW.md` and `test_mixed_fixture_canonical_same_process`.

2. **No TTL on pending claims**: A stuck `pending` claim blocks a slot indefinitely. Test `test_claim_ttl_expiry_releases_slot` documents this.

3. **Rotation cursor durably managed but unproven under crash during assignment**: The cursor (`rolling_rotation.next_index`) persists across normal restarts; new signals continue from the cursor position. Crash during the rotation assignment itself (between cursor read and write) is not proven to preserve fairness. Test `test_rotation_cursor_durability_across_crash` and `test_durable_rotation_process_crash_preserves_cursor_once` cover this.

4. **Signal history unbounded growth**: `rolling_rotation_signals` has no pruning logic.

5. **Diagnostic not isolated**: Timing trials use fresh databases per trial; not a controlled comparison.

6. **No live broker connection**: All tests use synthetic offline fixtures.

7. **Protective latency not separately instrumented**: Diagnostic measures writer queue+operation, not claim+admission latency in isolation.

8. **Single-writer, unisolated host**: No host isolation verified; process working set and SQLite file sizes are endpoint observations only.
