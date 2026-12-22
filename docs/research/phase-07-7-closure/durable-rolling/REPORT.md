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
with four new admissions and further arrivals. These finite probes are not an
unbounded starvation guarantee or live execution evidence.

After reopening, strict order and a **caller-supplied** rotation each admitted
eight distinct accounts over two signals; strict order made four extra attempts
at occupied accounts. The rotation cursor is not durably managed by the
prototype. This does not establish long-run or crash-interrupted fairness.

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

Fourteen additional integration tests were added to cover previously untested
scenarios identified in the independent review:

| Test | Scenario covered |
|------|------------------|
| `test_canonical_bypass_under_concurrent_load` | Canonical path under concurrent load surfaces as `unknown`/`reconcile_storage` not clean denial |
| `test_prepared_accounts_bypass_rolling_cap` | `PreparedAccounts.reserve()` bypasses rolling claims check |
| `test_retry_reconciled_bypass_rolling_cap` | `retry_reconciled()` bypasses rolling claims check |
| `test_signal_limit_rotation_interaction_after_restart` | Signal limit from `rolling_rotation_signals` persists and is enforced after restart |
| `test_horizon_check_clock_skew_backward` | Clock skew (backward NTP adjustment) is detected and fenced |
| `test_mixed_fixture_canonical_same_process` | Python-level fixture bypass in same process (without durable triggers) |
| `test_claim_ttl_expiry_releases_slot` | Documents current behavior: no TTL on pending claims (slot blocks indefinitely) |
| `test_rotation_cursor_durability_across_crash` | Rotation cursor persists across process crash (parametrized before/after commit) |
| `test_signal_history_unbounded_growth` | `rolling_rotation_signals` grows unbounded with each unique signal (no pruning) |
| `test_sustained_monitoring_and_protection_under_load` | 10 occupied accounts with protections, 20 denied arrivals, latency recording |
| `test_matched_four_account_timing_trials` | 10 trials × 4 accounts, unisolated diagnostic with p50/p95 latencies |

All 185 integration tests pass (171 original + 14 new).

### Latest diagnostic benchmark (2026-12-23)

A repeat diagnostic run was executed (24 waves: 2 repetitions × 6 limits × 2 scenarios).
Results written to `C:/tmp/durable-diagnostic-06.jsonl`.

Summary:
- 86 committed, 14 refused by occupancy cap, 0 unattempted
- Maximum occupied after reconciliation: 10
- 48 protective actions all committed, 0 deadline misses
- Selection p95: ~7–8 ms
- Signal terminal p50/p95 (ms) at limit 4: Clear 183/237, Mixed 190/242
- Protective queue p95: ~0.2 ms, queue+operation p95: ~0.2 ms

Full raw evidence retained. Results labeled as diagnostic (unisolated, not acceptance evidence).

### Remaining limitations

1. **Scope mismatch**: Ten-account cap only guards fixture entry points (`RollingFixtureLedger.reserve_rolling`, `durable_rolling_claim`, `RollingFixtureLedger.reserve_policy`). Canonical paths (`reserve_policy`, `PreparedAccounts.reserve`, `retry_reconciled`) bypass the cap. Documented in `ROLLING_ACCOUNT_REVIEW.md`.

2. **No TTL on pending claims**: A stuck `pending` claim blocks a slot indefinitely. Test `test_claim_ttl_expiry_releases_slot` documents this.

3. **Rotation cursor not durably managed**: New signals after restart start from index 0, not prior cursor position.

4. **Signal history unbounded growth**: `rolling_rotation_signals` has no pruning logic.

5. **Diagnostic not isolated**: Timing trials use fresh databases per trial; not a controlled comparison.

6. **No live broker connection**: All tests use synthetic offline fixtures.

7. **Protective latency not separately instrumented**: Diagnostic measures writer queue+operation, not claim+admission latency in isolation.

8. **Single-writer, unisolated host**: No host isolation verified; process working set and SQLite file sizes are endpoint observations only.
