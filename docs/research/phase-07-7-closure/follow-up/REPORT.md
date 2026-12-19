# Phase 7.7 fixture and preparation follow-up

[Draft PR #28](https://github.com/parthmotwani784-lang/Trishul-v2/pull/28) resumed at reviewed head `3cc2389`. The runtime correction and common benchmark harness are pinned at `754a7b5f35059cb3c0c3e79a2714e59c73c0d2f7`. The accepted offline source control is `eb60f493`. The original fixture mode and archived [independent results](../ROOT_CAUSE_REPORT.md) remain reproducible.

## Fixture evidence

The opt-in `--fixture-timing coherent` mode uses the existing synthetic checkpoint and exposure producers, Guardian observation builder and frame review. After maintenance commits the feeds and Guardian observation for a newer checkpoint, the harness reviews the matching operational frame and advances the snapshot in the request template. Future offers reference those records. Every captured offer keeps its original evidence. Checkpoint, feed, Guardian and frame writes still run while admission and protection compete. Publication uses the existing individual write paths.

The two-second deterministic control (`test_maintenance_evidence_for_future_offers`) shows the stale request and frame under the original mode. The corrected control aligns all five input times and commits a fresh offer. Guardian still refuses the unchanged prior offer as `guardian_evidence_changed`. The earlier isolated counterfactual found `unverified_operational_evidence` when only the request snapshot was advanced. Historical feed skew could produce `checkpoint_or_policy_unverified` or a consequential hold. An advanced predecessor, incomplete feed pair, mixed-time portfolio or new Guardian head can still invalidate a genuinely eligible original offer. Diagnose each refusal with its evidence cut and the maintenance stages because the reason string alone cannot establish causality.

Every arm uses the same prospective eligibility predicate. Coherent inputs can make more original offers eligible. Those additional offers count even when subsequent maintenance vetoes them.

## Preparation change

`_prepare_account()` now passes the same transaction's checkpoint and enrollment digests, lease fence, hold and Guardian head to the existing projection and exposure caches. This eliminates repeated checkpoint retrieval, repeated enrollment and checkpoint canonical serialization and hashing, repeated lease, hold and Guardian reads, and a repeated reconciliation probe on a cache miss. The verified immutable reader already reuses validated objects by exact model type, payload and digest. The optimization uses existing caches and retains their evidence identities and trust scope.

Current authority checks still run in their existing paths. In particular, `_ready_current()` verifies the durable revision tuple, applicable expiry and Guardian head and references. `_prepare_from_account()` continues to evaluate current policy, session and portfolio evidence. The pre-reservation refresh following earlier portfolio mutations still runs. The write transaction rechecks Guardian, exact liability and current expiry before committing.

## Diagnostic results

Each focused cell ran four waves in each of three fresh stores, with maintenance and auxiliary protection. The 1-account cell uses normal traffic and the 5/10-account cells use bursts. The four arms use one common harness with original timing on the accepted baseline, original timing on the reviewed source, coherent timing on the reviewed source, and coherent timing on the optimized source. Cells ran serially in rotating arm order. They use DELETE/EXTRA, manual policy and standard CPython 3.14.11 with SQLite 3.55.0 and locked dependencies. Host counters are point samples from an Intel Core i5-9300H machine with 4 cores, 8 logical CPUs and 15.8 GiB visible RAM. Across the start and end checks, CPU utilization was 33% and 38%, available memory was 5,965 and 5,889 MiB, page input was 21,413 and 46,513 pages/s, and disk throughput was 112 and 178 MB/s. The host was visibly active.

| Accounts | Accepted original | Reviewed original | Reviewed coherent | Optimized coherent |
| --- | ---: | ---: | ---: | ---: |
| 1 independent | 0/6 | 0/6 | 0/12 | 0/12 |
| 5 independent | 48/54 | 48/54 | 48/60 | 48/60 |
| 5 shared | 11/30 | 11/30 | 8/30 | 13/30 |
| 10 independent | 108/114 | 108/114 | 107/120 | 108/120 |
| 10 shared | 25/60 | 24/60 | 25/60 | 22/60 |

Eligible commits / eligible offers. There were 1,488 original offers across the four arms. The optimized coherent arm reached **108/120 (90.0%)** on ten independent accounts and **22/60 (36.7%)** on ten shared accounts. No arm reached 99%, no singleton committed under concurrent maintenance, and none of the 240 waves produced a complete durable signal.

| Accounts | Accepted original | Reviewed original | Reviewed coherent | Optimized coherent |
| --- | ---: | ---: | ---: | ---: |
| 1 independent | Unavailable | Unavailable | Unavailable | Unavailable |
| 5 independent | 993.0 / 1438.7 | 747.7 / 1170.8 | 886.2 / 1378.7 | 971.3 / 1448.1 |
| 5 shared | 1261.1 / 1698.3 | 1628.9 / 2081.4 | 1407.7 / 1919.1 | 1348.6 / 1743.0 |
| 10 independent | 2226.7 / 3121.8 | 2076.9 / 3341.0 | 1956.8 / 2963.3 | 1892.6 / 2685.0 |
| 10 shared | 3194.9 / 4386.2 | 3161.6 / 4294.4 | 2954.8 / 3889.3 | 2732.3 / 3552.7 |

Nearest-rank p95 in milliseconds for eligible commits, shown as offer-to-commit / original signal-to-commit. These measurements include fixture and queue time. The change reduced instrumented work per successful clean admission. Timing differences in the mixed matrix varied across cohorts and remain diagnostic.

| Optimized coherent cohort | Terminal p95 ms | Queue p95 ms | Lock acquisition p95 ms | Max writer hold ms | Max protective claim ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 independent | 277.7 | 1.0 | 26.7 | 99.6 | 289.6 |
| 5 independent | 1150.4 | 1.5 | 45.5 | 133.9 | 207.3 |
| 5 shared | 1386.2 | 1.6 | 45.4 | 96.7 | 404.5 |
| 10 independent | 2134.1 | 0.6 | 39.9 | 127.6 | 266.4 |
| 10 shared | 2290.5 | 1.2 | 45.9 | 107.8 | 357.1 |

All 762 committed focused offers reconciled to their original request after reopen. All 120 protective fixture actions applied and reconciled. The focused harness checked exact account and portfolio liabilities before and after reopening each store. Event-time skew appeared in 30 baseline and 30 reviewed-original offers and 0 coherent offers. The optimized shared ten-account refusals included 24 `exposure_unreconciled`, eight `reconciliation_pending` and six `guardian_evidence_changed` among eligible offers. Material publication races remain a larger availability bottleneck than duplicate preparation work.

### Clean singleton preparation profile

Five fresh successful singleton stores per runtime used the existing traced diagnostic driver. Each committed one offer, preserved exact liabilities and reconciled the original after reopen. Counts were identical within each arm. Times are medians of inclusive instrumented measurements in milliseconds and overlap.

| Operation | Reviewed calls | Optimized calls | Reviewed median ms | Optimized median ms |
| --- | ---: | ---: | ---: | ---: |
| `_refresh` | 1 | 1 | 24.432 | 23.071 |
| `_prepare_account` | 1 | 1 | 18.959 | 17.512 |
| `_ready_current` | 2 | 2 | 9.694 | 10.223 |
| `_prepare_from_account` | 1 | 1 | 16.575 | 17.822 |
| `canonical_bytes` | 53 | 46 | 18.848 | 17.085 |
| `record_digest` | 27 | 21 | 14.411 | 11.594 |
| Checkpoint reads | 2 | 1 | 0.333 | 0.228 |
| Lease reads | 5 | 3 | 1.456 | 1.058 |
| Hold reads | 3 | 1 | 0.246 | 0.132 |
| Reconciliation probes | 3 | 2 | 0.406 | 0.323 |

Per offer, traced SELECTs fell from 91 to 82 and PRAGMAs fell from 50 to 46. Both arms kept five BEGINs, ten INSERTs, fifteen UPDATEs and one COMMIT. Mutation and commit counts support a reduction in preparation work. They leave the latency target unqualified. Current-state checking, exact shared exposure, and SQLite contention remain measurable costs. A shared-peer prepared path also constructs a refreshed exposure context and calls integrated authorization. Any further reuse there should first prove identical exposure, expiry and mandatory validation inputs under peer changes.

### Unpaced protective contention

Parallel ingress at `754a7b5` produced nine `risk_wave_busy` regular outcomes out of twelve on each source, with three regular commits. The parallel-ingress files retain those outcomes and the actual offer span. Their legacy planned-span field contains the paced formula. Harness `1eb9a20` retains every original offer and uses one regular feeder to issue admissions while queued protection and independently submitted segmented maintenance compete. The planned unpaced span is zero, and the observed span is recorded separately. The runtime is identical to `754a7b5`.

| Feeder probe | Regular commits / offers | Protective applications / reconciliations | Protection starts with regular waiting | Max protective queue ms | Max durable claim ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Reviewed | 12/12 | 96/96 | 93 | 1838.4 | 1887.7 |
| Optimized | 12/12 | 96/96 | 93 | 1556.5 | 1592.7 |

Each arm completed 240 segmented evidence writes. All 24 regular offers reconciled to their original reservations after reopen. Every recorded protective claim preceded its single fake effect. Exact liabilities passed after reopen. The feeder produced overlap and progress under finite unpaced contention. The measured claim maxima leave the uninterrupted-load starvation bound open.


Reproduce the focused cells with `scripts/benchmark_p77_cell.py --phase p77 --positions 0 --journal delete --waves 4 --repetitions 3 --label non-isolated` and the source, fixture, portfolio, traffic and timing in each JSONL header. The fixture checkout is `e3514c79cfa668af520a775876745d43460fc594`. For unpaced contention use `--sustained --unpaced --portfolio-publication segmented --publication-accounts 5` with one independent primary account, one position, burst traffic and original timing. A separate synthetic maintenance portfolio competes through the existing writer. For the trace profile and independent-domain probe, run `profile.py SOURCE OUTPUT` with the same pinned interpreter. See the [raw evidence checksum manifest](raw/SHA256SUMS).

Complete signal requires every original offer to commit. The signal clock starts before offer construction, and the retained legacy `signal_ns` is earliest offer to final terminal outcome. Queue time is measured when the existing writer assigns it. Lock acquisition is elapsed time in `BEGIN IMMEDIATE`. Writer occupancy is acquisition through return from `COMMIT`. The SQL counts cover Python-issued statements and the I/O counters are process observations. The application observes commit return, and the experiment measures neither native flush time nor physical durability.

## Transaction boundaries and required decision

`reserve_policy_batch()` validates and forwards `max_group_size`. `_commit_policy_batch()` accepts it and puts the entire offer loop inside one `_write_batch()` call. That call owns one `BEGIN IMMEDIATE` and one commit. `PreparedAccounts` delegates its single-use batch to the same primitive. `ContinuousRisk` and `PriorityGuardianWriter.reserve_wave()` already supply the independent path. The priority writer submits one regular account job at a time in portfolio and account order, leaving boundaries where protection can start. A savepoint would leave the outer writer lock held.

The `3cc2389` trace measured 178.4 ms total shared-account writer occupancy over five independent transactions and 248.2 ms in a single grouped write. Requesting a maximum group size of two produced one transaction and 252.3 ms occupancy. Each case committed all five offers and passed exact liability and reopen reconciliation. The independent total is a sum over five holds with opportunities for protection between them.

For owner review, preserve the zero bound and collective behavior. Define a positive bound as whole portfolio cohorts packed into separate transactions, refusing a cohort that exceeds the bound before writing any group. Supporting oversized shared cohorts within a hard cap requires an explicit decision about partial shared-cohort outcomes. Preserve original result order and deterministic allocation order, verify membership at the durable boundary, and use the existing batch writer for each real transaction. Submit each group through the existing regular queue so protection can run between transactions. Recheck Guardian, exposure, current shared totals and original expiry for each group's writes. Stop at an uncertain group, retain results for earlier known groups, mark the suffix unattempted and reconcile uncertain offers by their original identities before retrying. Forced competition, expiry, conservation, lost acknowledgement and restart tests are prerequisites for activation. The present work retains the existing grouping and scheduler.

## Guardian risk domains

The [controlled peer and maintenance experiments](../ROOT_CAUSE_REPORT.md) showed that unrelated independent accounts retain ready snapshots and revisions across peer maintenance. Shared reservations can advance a peer revision even when Guardian remains clear and exposure remains ready. Durable SQLite writes still serialize. The new five-independent-account probe reproduced the distinction on both sources. Maintenance increased global generation from 50 to 53. The original account's ready state and revisions stayed identical. A repeated warm refresh issued zero exposure reads before unrelated maintenance and one after it. The global generation in the exposure context cache key explains the fresh-preparation miss.

Use connected components of actual enforceable shared constraints to define logical domains. A shared ceiling, shared reconciliation condition or portfolio common-time cut links the accounts it governs. A firm label or account count supplies no edge. Retain approved policy and watcher dependencies, fencing, holds and protection at their actual scopes. A component-scoped invalidation predicate can first be evaluated in shadow against the existing results under policy, exposure, account membership and recovery changes. Shadow results carry no authority. Keep shared limits and exact liability inside one canonical Guardian and one atomic durability domain. Physical partitioning remains research.

## Open gates

A focused qualification attempt requires the owner-coordinated isolated window, environmental checks and complete repeated evidence. Targets remain 99% eligible admissions, 20 ms single-account p95, 500 ms complete 100-account signal, bounded protective starvation, exact liability, durable restart and unique authorized execution. Owner decisions are still required for transaction grouping and scheduling activation, any change to evidence freshness or common-time portfolio policy, any scoped authorization, and any expansion beyond the focused 1/5/10-account cohorts.
