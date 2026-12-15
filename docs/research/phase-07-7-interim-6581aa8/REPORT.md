# Phase 7.7 controlled benchmark window

The evening session began December 15, 2026 near 19:20 IST. The owner initially authorized four isolated hours and reported the historical migration paused. At 22:41 IST the owner withdrew the cutoff and directed the full suite to completion. The deadline supervisor was suspended while the same matrix runner and active worker continued on their original revisions, manifest and output directory.

The candidate was `6581aa83aa3e36f9b396f3eecbf216e427fff76c`. The P7.6 source and fixture baseline was `e3514c79cfa668af520a775876745d43460fc594`. Both worktrees stayed clean during measurement. The benchmark used standard CPython 3.14.11 with the GIL, SQLite 3.55.0 and the identical locked dependency set. The reference host is Windows x64, Core i5-9300H, four physical cores and eight logical processors, approximately 16 GiB RAM, SSD and external power.

An unrelated legacy MetaTrader5 pip installer had prevented isolation in the earlier attempt. The tree was verified and terminated under separate owner authorization. The follow-up sample found no remaining installer process, no active process matching the migration worker indicators, no additional sustained competing worker, and approximately 6.5 GiB free RAM. No application, service or migration process was stopped. Windows background activity remained present. See the preflight record in the evidence archive.

Each matrix cell used three independent copied stores with four waves per store. Stages pair the two source revisions on the same workload, alternate phase order by configuration and preserve all offered outcomes. A prospective eligibility check runs before concurrent maintenance and final admission. A later Guardian veto or changed evidence stays visible in the eligible denominator. Eligible busy outcomes are enumerated by reason as candidates for avoidable refusal review. Percentiles are descriptive. Offers within a wave and waves within a copied store can be correlated. A failed or incomplete signal has no complete-signal latency.

The runner checked the stored provenance, raw-content SHA-256, completion markers and repetition counts. The matrix worker checks accounting consistency and reopens its test store. The workload records process and cached I/O counters, sampled memory and paging, database and WAL sizes, reopen and passive checkpoint timings. Replay, crash injection, backup and restore, physical storage and production recovery remain separate gates.

The Windows worker profiler ran in a separate process on copied stores after the measured stage. Its counters can include concurrent maintenance and other activity in the instrumented process. A matching unprofiled diagnostic estimates observer overhead. Diagnostics neither contribute to acceptance estimates nor change the measured candidate or benchmark configuration.

The Stage A 10-account news burst diagnostic observed 8,427 versus 19,871 SQLite trace execute calls and 2,887 versus 6,071 record digests on P7.6 and P7.7 respectively. Repetition time was 2.03 vs 2.38 seconds unprofiled/profiled for P7.6 and 5.00 vs 6.70 seconds for P7.7. The Stage B 25-account shared WAL diagnostic observed 43,412 versus 118,937 SQL trace execute calls and 6,400 versus 14,216 record digests. Repetition time was 5.42 vs 8.16 seconds for P7.6 and 16.66 vs 22.01 seconds for P7.7. P7.7 admitted more accounts on that shared workload. Per-account durable work, repeated reads and validation, serialization and queue waits dominate the larger wave. The longer wave allows additional maintenance work, so the raw call counts are observations over different elapsed intervals.

The Stage C 100-account shared WAL diagnostic observed 416,196 versus 1,203,626 SQLite trace execute calls and 22,563 versus 55,545 record digests. P7.7 also spent time in policy lookups, repeated reads, record comparisons and writer waits. P7.6 repetition elapsed time was 33.35 vs 46.92 seconds unprofiled/profiled, and P7.7 was 106.70 vs 144.01 seconds. A single profiled repetition is diagnostic evidence. Its instrumentation and different admission counts preclude treating those counters as a controlled estimate of isolated per-commit cost.

## Stages A–C

All 28 phase cells verified. A ended at 19:23:08, B at 19:29:30 and C at 19:51:47 IST. Every completed repetition passed its liability consistency and reopen assertions. There were no observed unknown regular outcomes in A–C. The results do not certify financial safety outside the exercised synthetic paths.

P7.7 committed 251/348, 669/816 and 3,118/3,576 prospectively eligible offers in A, B and C, respectively. P7.6 committed 209/348, 419/816 and 1,794/3,576. These totals are descriptive counts across distinct workload cells. No P7.7 workload reached 99% eligible admissions. P7.7 had 62, 123 and 434 eligible busy outcomes in A, B and C. The raw reasons include write contention, preflight invalidation and reconciliation pending. These categories must be reviewed against the concurrent evidence before assigning exact avoidability.

P7.7 measured 170–194 ms all-terminal p95 in the two single-account cells. Each committed 0/6 prospectively eligible offers, so a successful admission p95 was unavailable. The observed latency exceeded 20 ms. The 100-account P7.7 shared and independent cells committed 921/1,194 and 1,182/1,194. Neither completed a fully eligible signal. The latter fell one commit short of 99%. Neither 100-account cell demonstrated the 500 ms complete-signal target. The all-terminal wave and account distributions are in the archive.

A–C recorded and reconciled all 84 P7.7 protective actions and all 84 P7.6 protective actions. One P7.7 claim exceeded the illustrative 500 ms target at 520.854 ms. None did on P7.6. In Stage C, peak sampled RSS was about 174 MiB for P7.7 and 178 MiB for P7.6. The largest P7.7 observed database and WAL sizes were about 43.0 MiB and 4.0 MiB. The largest Stage C reopen times were 1.208 s for P7.7 and 0.769 s for P7.6.

## Stage D reconciliation boundary

Both DELETE/EXTRA cells claimed and applied 160 distinct synthetic actions per repetition and committed all 20 regular admissions. The reconciliation loop committed attempts 1–119 and denied attempts 120–160 as `guardian_resolution_unverified` in every repetition on both revisions. The shared fixture clock starts at the lease issue time, and `reconcile_fixture` advances it one second per fake receipt. The baseline fixture sets the lease to expire at 120 seconds and `reconcile_protection` requires `issued_at <= at < expires_at`. This deterministic cutoff explains the refusals and the retained evidence. It leaves 41 fake effects unreconciled per repetition in that workload. The financial consistency assertions passed the verified cells. The harness neither renewed a lease nor retried an executable action to conceal the outcome. Sustained reconciliation and recovery remain unproven.

The same reconciliation boundary held for both WAL/FULL cells. Stage D verified all four phase cells and ended at 20:11:10 IST. Per revision, 960/960 protective offers reached a claim and a fake effect, 714/960 reconciled, and 120/120 regular admissions committed. Every cell showed protection starting with regular work waiting 420 times, with a maximum observed streak of eight protective completions between regular commits. Each repetition offered 20 bursts spaced two seconds apart, so these results do not establish a bound under uninterrupted saturation.

| Revision and journal | Claim p95 / max (ms) | Regular terminal p95 / max (ms) | Offer-to-fake-effect p95 (ms) | Reconciliation operation p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| P7.6 DELETE/EXTRA | 132.852 / 170.756 | 168.583 / 191.129 | 136.943 | 33.808 |
| P7.7 DELETE/EXTRA | 128.869 / 276.650 | 183.816 / 358.503 | 132.801 | 34.582 |
| P7.6 WAL/FULL | 150.945 / 323.131 | 182.173 / 366.517 | 156.746 | 42.263 |
| P7.7 WAL/FULL | 150.249 / 347.597 | 277.212 / 423.746 | 157.256 | 43.972 |

No Stage D protective claim exceeded 500 ms or missed the writer timeout. Reconciliation followed the load window, so its operation time excludes waiting until the batch drain and includes attempts that failed closed.

## Stage E checkpoints and resumption

E first paused at a phase-cell boundary after 210 completion markers. In the 1-account, zero-position independent normal news WAL configuration, P7.7 all-terminal p95 was 341.518 ms compared with 52.255 ms on P7.6. Four-wave unprofiled diagnostics observed maxima of 140.003 ms and 43.092 ms. Repetition elapsed time was 0.540 seconds unprofiled and 0.651 seconds profiled on P7.6, and 0.824 seconds unprofiled and 0.840 seconds profiled on P7.7. The profile recorded 1,728 versus 2,136 SQLite trace execute calls and 949 versus 1,133 validation calls. SQLite, waits and validation appeared again. The specific 342 ms tail result did not repeat in the shorter diagnostic. On resume, the runner reused all 210 verified phase cells and kept the original files.

To resume the same E results, use the original external output directory and a clean candidate worktree at the measured P7.7 SHA. The later evidence commit is a publication record, so the approved runner must be invoked from a detached worktree at the measured SHA. Keep the same verified Python, pinned baseline worktree, stage and options. Remove the `PAUSE` file once the owner confirms another isolated window, and use `--execute --resume`. Use the summary's phase manifest to see incomplete pairs and the exact untested workloads. The full raw archive includes the immutable plan, completion markers, hashes, results and applicable stderr for independent verification.

At 23:29 IST the owner requested an interim checkpoint. The current cell finished and the runner exited successfully before phase cell **825**, reaching **824/1,516 Stage E phase cells**. All 824 hashes and completion markers verified. This is 412 complete matched pairs, with no orphan side and no conflicting completion. Stages A–D verified all 32 cells. Stage E has 692 phase cells pending: 116 factorial cells at 25 accounts, 192 at 32, 188 at 50, 188 at 100, and eight longer tail cells. Combined with A–C, factorial coverage is complete at 1, 5, 8 and 10 accounts. No 32-account cell ran. The raw directory and pause marker remain intact.

## Matched comparison across A–C and E

Percentile ratios compare the two cells of the same shape. Their median gives each configuration equal weight and does not pool account latencies across workloads. Admission counts below retain the original eligibility denominator and include subsequent refusals.

| Matched scope | Pairs | P7.7 higher p95 | Median P7.7/P7.6 all-terminal p95 | P7.6 eligible commits | P7.7 eligible commits |
| --- | ---: | ---: | ---: | ---: | ---: |
| All A–C and completed E | 426 | 409 | 2.73× | 23,908/40,092 (59.63%) | 31,926/40,092 (79.63%) |
| Completed E | 412 | 395 | 2.72× | 21,486/35,352 (60.78%) | 27,888/35,352 (78.89%) |
| Shared burst | 107 | 98 | 4.26× | 717/10,770 (6.66%) | 7,081/10,770 (65.75%) |
| Independent burst | 106 | 105 | 3.46× | 9,841/10,476 | 9,827/10,476 |

P7.7 often turns a very fast P7.6 prepared-state refusal into a durable independent authorization. In shared bursts, P7.6 recorded 9,570 eligible `prepared_state_unavailable` results. P7.7 recorded 2,577 eligible `preflight_invalidated` and 469 `reconciliation_pending` results while committing many more accounts. The independent burst comparison is a useful control for this tradeoff because admission counts were nearly equal while P7.7 remained slower in 105 of 106 pairs.

| Representative shared burst | Journal | P7.6 p95 / eligible committed | P7.7 p95 / eligible committed |
| --- | --- | ---: | ---: |
| 10 accounts × 100 positions, news | DELETE/EXTRA | 263.054 ms / 11 of 114 | 1,991.296 ms / 66 of 114 |
| 25 accounts × 20 positions, hybrid | WAL/FULL | 577.648 ms / 20 of 294 | 3,274.478 ms / 214 of 294 |
| 50 accounts × 100 positions, hybrid | DELETE/EXTRA | 1,986.568 ms / 3 of 594 | 12,222.342 ms / 427 of 594 |
| 100 accounts × 100 positions, hybrid | WAL/FULL | 2,987.140 ms / 15 of 1,194 | 20,641.070 ms / 921 of 1,194 |

For the 100-account independent DELETE/EXTRA manual burst, eligible commits were 1,188/1,194 versus 1,182/1,194, and all-terminal p95 was 2,902.495 versus 13,921.329 ms. These are account terminal latencies. Neither column is a complete-signal p95.

## Acceptance and unresolved evidence

- **Single-account 20 ms.** P7.7 all-terminal p95 ranged from 99.496 to 346.092 ms across all 96 factorial one-account pairs. P7.7 admitted 0 of 576 prospectively eligible offers. The observed path missed 20 ms, and a successful authorization distribution could not be estimated.
- **Eligible admissions of at least 99%.** P7.7 reached 99% in zero of 426 completed workload pairs. The comparable total was 79.63%. The 100-account independent cell came closest at 1,182/1,194, one commit short.
- **Complete 100-account signal within 500 ms at p95.** P7.7 completed zero of 12 fully eligible waves across the two 100-account workloads. A latency percentile for successful complete signals is unavailable. Across A–C and E, P7.7 completed zero of 2,556 fully eligible waves versus 46 of 2,556 for P7.6. This availability failure blocks the latency gate.
- **At most 1% avoidable contention/refusals.** P7.7 returned 5,647 eligible busy results out of 40,092 eligible offers (14.09%) and 3,058 of 10,770 in shared bursts (28.39%). The raw refusal rate exceeds the budget. Its exact avoidable share is unadjudicated because some invalidated evidence and pending reconciliation must fail closed. Do not treat every busy outcome as avoidable or treat the unexplained portion as a pass.
- **Illustrative 500 ms Guardian claim.** Across A–C and E, three measured P7.7 claims exceeded the threshold and two claims were unobserved. The maximum was 1,102.814 ms. P7.6 had one measured claim above threshold and 15 unobserved claims. Stage D stayed below the threshold with the paced load, subject to its reconciliation limitation above.
- **Financial safety and recovery.** All verified worker repetitions passed their exact liability consistency and reopen assertions. The separate evidence audit found no duplicate observed fake effects or effect-before-claim timing. Stage E had 17 protective busy results and three P7.6 `guardian_protection_reconcile_original` outcomes. Each of those three had a durable claim, zero observed fake-effect calls, and no fixture receipt. The code returns this status when the step after claim cannot complete because the write is busy. The traces show lock time near the contention timeout. These original claims require reconciliation. No executable retry is evidenced. Their recovery remains open. Stage D's 492 reconciliation refusals on expired synthetic lease evidence are a separate limitation.

## Optimization priorities and remaining measurements

1. **Reduce repeated evidence work per durable authorization.** The strongest repeated signals are SQLite execution and reads, record digest and serialization, model validation and policy lookup, plus writer waits. Measure read and write transactions separately per offered account and per confirmed commit, including queue time and commit hold time. Reuse immutable policy and evidence references where their revisions, identity, fence, freshness and expiry can be rechecked. Compare to the accepted oracle with exact arithmetic and unchanged fail-closed behavior.
2. **Isolate shared contention from maintenance feedback.** Profile the same shared and independent burst at a fixed offered maintenance rate in a separate approved diagnostic. Compare bounded transaction groups and short commit intervals within the current durable authority design. Retain FIFO or documented deterministic allocation, visible partial outcomes, current-evidence validation, protective capacity and unknown-result reconciliation. Keep the measured continuous-maintenance workload as a separate control.
3. **Explain the single-account admission collapse.** Trace the sequence of prospective eligibility, each significant maintenance update and the final veto or stale-evidence check. Reproduce representative one-account cases before changing storage or scheduling. Resolve which cancellations are required financial vetoes and which are needless evidence invalidations. Preserve the original denominator in both cases.
4. **Validate reconcile-original and lease recovery.** Add an approved fixture diagnostic that separates legitimate expiry refusals from reviewed recovery of a claim with no fake receipt. Run the existing replay, crash and restore gates. Reconciliation timing should include time from effect or ambiguous outcome through confirmed resolution, with proper lease renewal or reviewed recovery where authorized. Do not retry the effect to manufacture a receipt.

No additional targeted cells were run in the two-hour allowance. The replicated independent and shared regressions, four matched profiling diagnostics and unmet admission/complete-signal gates make the optimization order clear. More cells may reveal a scaling knee or journal/policy interactions and are still required for eventual coverage. They are unlikely to change this interim ordering on the unchanged revision.

After review, a targeted diagnostic window could pair shared and independent bursts at 25 and the entirely untested 32 accounts with the same policy, position count and journal. Repeat the same matchup at 50 and 100 accounts for a light-position control against the completed 100-position stress cells. Add a matched WAL/DELETE contrast at one size and preserve the eight tail cells for later capacity evidence. Keep targeted diagnostics separate from the original Stage E manifest and defer the full remainder until review of these bottlenecks. No performance or phase gate was accepted in this interim checkpoint.

## Evidence files

[Raw evidence archive](raw-evidence.tar.gz) and [per-file SHA-256 manifest](evidence-manifest.json). Archive SHA-256 is `c53356314341e7507b697f13efeb56fe2bf3e8fabe35fcc1a992a101a23a2e31`. All 2,640 archive members were read back and checked against the checkpointed originals. Inside are the exact `interim-analysis.json` pair records, `stage-E.verified.json` remaining manifest, stage plans and raw cells, progress logs, diagnostic profiles and `evidence-audit.json`. The report and archive were published separately from the measured candidate revision.
