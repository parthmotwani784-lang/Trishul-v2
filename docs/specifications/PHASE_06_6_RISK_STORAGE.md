# Phase 6.6 offline risk and storage optimization

Phase 6.6 moves append-only evidence verification and eligible policy compilation out of the main admission write transaction. SQLite remains a candidate. The integrated ledger still checks Phase 4–6 authority and limits. No live account, broker, provider, download, data modification or dispatch path was used.

## Verified exposure index and bounded admission

An approved registry and independent reconciliation pair must match exact scope, currency, sequence, as-of time and complete obligation membership before a snapshot becomes ready. Each snapshot binds the account enrollment, session digest, both feed digests, deadline and exact external exposure. The reconciler checks all positive ledger liabilities against the matched feed before materializing. Reservation, fill and cancellation changes continue to update reserved and committed account and portfolio cash in the original transaction. Those changes invalidate the affected verified snapshot in that same transaction. They grant no release against an obsolete feed. Profile, enrollment and session changes invalidate the scope. Policy lineage changes advance the generation independently.

Reconciliation replaces the affected account's prior contribution to the portfolio's exact fixed-point external sum and publishes the normalized position, idea and instrument aggregates in one transaction. The sum is usable only while every member is verified at the same as-of instant and remains within its expiry. Peer checks read compact indexed rows, and the system decodes peer member bodies only for a policy that needs them. An instrument quantity check compares the materialized quantity and count to the retained member evidence. The portfolio cash sum is stored in decimal text and updated with exact arithmetic. It is never combined with a second copy of ledger-owned cash.

Ordinary concurrent revision or liability changes produce a bounded retry or a busy result while a fresh pair is pending. Equal-sequence disagreement, missing enrollment or expired/unverified evidence fails closed. A genuine paired-feed disagreement retains a durable scoped hold. The explicit reconciliation retry accepts one refreshed admission after a known no-write refusal, binds the same request, policy and checkpoint, requires refreshed feed digests and rechecks its deadline. An unknown commit goes to reconciliation under the original request. Deliberate hold clearing still requires the approved recovery flow.

Eligible manual policies without news checks compile their verdict, strategy sizing and proof under a coherent read snapshot. The final transaction verifies the same generation, scope, session fence, account and portfolio usage and proof lifetime. A permitted source record is append-only by API. The generation advances on the mutable inputs that could invalidate a prepared decision, including holds, checkpoints, leases, budget changes, feed refresh and policy transitions. The gate still enforces the original account profile and authorization. A known generation failure gets at most one fresh compilation. Time-dependent news and automatic/hybrid policies use the locked validation path in this phase. Connection setup remains per operation. The short write path still validates and atomically persists the reservation, intent, outbox and proof under DELETE journaling, EXTRA synchronization and foreign keys.

The distinct stress drawdown estimate is compared with current drawdown room after liabilities. The order cap separately intersects the per-order ceiling, remaining account and shared budget, provider/internal drawdown and discrete validated profile. Expired or unverified inputs are unknown. Known unaffordable sizes can be rejected. There is no implicit rescaling or synthetic risk reset. An overall-only legacy breach produces the corresponding overall breach reason.

## Checkpoint recovery and protection

Incremental checkpoints remain the only drawdown state read at admission. Recovery can start or resume a durable cursor through `begin_checkpoint_rebuild` and `step_checkpoint_rebuild`. Each write batch covers at most 1,024 contiguous events. The immutable cursor binds the enrollment, policy, approval, original checkpoint/latch, fixed tail and prior cursor. On restart it rechecks the same target and resumes from the persisted verified prefix. New events, policy change, stale approval or a changed original checkpoint invalidate the old cursor. Missing reset evidence or a broken predecessor fails closed. A rebuilt checkpoint remains inert until a separately scoped approval binds its exact bytes. An existing latch is carried forward, and an explicit reset review is still necessary. The original small single-shot recovery remains available for compatibility.

The existing protective fixture gate checks identity, session/fence, two-source position or reservation evidence, exact quantity and direction, and a separate scoped review. It stays independent of ordinary policy holds. A future Guardian emergency path should pin an independently reconciled position or pending-order identifier and use one durable key per account, session fence, operation and target. The transaction would fetch current signed quantity/side and allow cancel or an exact reduction bounded by the open quantity. It would persist the review and intent atomically, require acknowledgement/reconciliation before considering any retry, and deny a reversal, stale fence, duplicate competing attempt or unverified position. Operational reset requires exact provider boundary observations, independent replay/reconciliation and an explicit owner-approved latch reset. Emergency dispatch, automation and Guardian remain separately gated.

## Migration and recovery

Retain a verified, quiesced copy of the managed or integrated candidate. Run `enable_policy_integration` on the candidate for the additive integrated version 4 migration. An existing version 3 file retains all policy, watch, audit, checkpoint, account and liability history. Reconcile its exposure feeds to populate the new index before new admission. The migration does not infer indexes from old unverified state or alter any production data. Older executables refuse the new writable schema. A rollback requires a reviewed code and evidence migration, preserving the version 4 file and all intervening holds, events, liabilities, outbox and proofs. Unknown commits require durable reconciliation. Restoring an older snapshot as a writable database would lose later state.

An opt-in bounded writer distinguishes expiry before starting from timeout after starting. The first result reports a known refusal, and the second reports uncertainty and requires original-request reconciliation. Queue acceptance and shutdown wait are bounded. This experiment keeps the original default writer and introduces no automated background behavior in deployment. A pooled connection would need thread confinement, confirmed transaction cleanup, resource and lifetime limits, and a discard-on-uncertainty policy. Atomic batching could reduce syncs but increases lock hold and couples failure domains. Neither pooling nor multi-admission batching is enabled for the measured matrix.

## Threat and test matrix

| Failure | Fixture coverage and response |
| --- | --- |
| Scope or amount substituted during compilation | Revalidated generation, current session fence, exact evidence and portfolio budget; a changed checkpoint cannot commit the prepared request |
| Ordinary refresh or unequal authoritative obligations | Transient no-write reconciliation and explicit retry; actual discrepancy persists scope hold; same-place totals compared with the retained full oracle |
| Double-counted broker liabilities or stale peer | Ledger-owned reservations stay separate from external positions, and all enrolled peer snapshots must be ready, versioned and current |
| Journal or proof write failure | Existing transaction failure, unknown-result and replay regressions are preserved; no authority from a historical replay |
| Rebuild interrupted or stale while recovering | Successfully resumed cursor after restart; stale tail invalidates completion; existing reset/DST and incomplete boundary tests retained |
| Stalled writer or queue overload | Started timeout returns unknown, queued timeout has no write, close returns a bounded liveness result |
| Protective exposure increases | Existing exact quantity, direction, idempotency, review and hold-separation tests retained; no emergency dispatch enabled |
| Authority or database altered out of band | File and fixture-authority trust are existing candidate prerequisites. Production signatures, durable external reconciliation and power-loss recovery remain gates |

## PostgreSQL design-only comparison

No `psql` or server executable was available on the Windows execution host. No dependency or service was installed or provisioned, and no PostgreSQL results were measured. SQLite provides one file and an existing local transaction/fencing model. Its single writer and rollback-mode read/write interaction remain meaningful constraints. A PostgreSQL design would store exact amounts in bounded `NUMERIC`, lock portfolio and account rows in a deterministic order, and validate evidence, expiry and fences inside the same transaction as liabilities, proof and outbox. Compare explicit locks plus checked predecessor reads against serializable transactions. Account/profile changes, source evidence and recovery would use equivalent transaction scopes. Report deadlocks, serialization retry cost and unknown commit independently. High availability, backup and point-in-time recovery, schema migration, role management, TLS and operating cost are additional system requirements.

A later trial requires explicit permission for an isolated pinned server and driver. Use a disposable single-host fixture service with at most two CPUs, 4 GiB RAM, 2 GiB allocated test storage and 90 minutes of wall time, zero provider fees and host-only access. Approve exact versions, hashes and license closure, and supply no real credentials or market data. Compare durability-equivalent fsync and synchronous commit settings, matched fixtures, at least three repetitions, kill/restart, verified backup and restore, and a bounded contention run. A separate multi-host design trial would measure network and replication failure instead of folding them into this local comparison. No backend selection follows from the present offline work.

## Reproducible benchmark and attribution

Run `python scripts/benchmark_risk_storage.py --revision <source-id> --profile`
from the Phase 6.6 checkout with the nominated revision's installed wheel
active. Keep the fixture script, runtime and drive fixed. The
[raw JSON Lines](../research/PHASE_06_6_BENCHMARK.jsonl) contain 156
replicates per revision, both query plans and the recovery measurement.
The baseline wheel came from `5835ebb36a97d216713716898d4931945b61551d`.
The optimized run used source from tree
`ae3f774e26141b7efcfa5ea73ad6adf4a8afb868` with the same wheel
environment. The delivered application sources match that tree.

Windows 11 build 26300, Intel Core i5-9300H (4 cores, 8 logical
processors), CPython 3.14.11, uv 0.13.14 and SQLite 3.55.0. Both
revisions used DELETE journals and EXTRA synchronization. Each
replicate reopened a quiesced copy of the same logical synthetic seed.
The matrix covers 1, 5, 8, 10, 25, 32, 50 and 100 accounts at zero
positions, 1 and 10 at 20 and 100 positions, and 100 at 20 positions.
Each count and position pair covers independent and shared portfolios,
with three repetitions each for 10 ms normal pacing and simultaneous
burst. Larger omitted position cells and Linux performance remain
unmeasured. The burst uses at most three simultaneous workers, sampled
from the first, middle and last accounts, for three waves. It does not
represent a 100-worker burst. Each wave advances checkpoints, then
admits requests and refreshes both sources. Where the baseline
latched on stale peer state, the harness required its signed
fixture reset after a matching refresh before the next wave.
Setup, checkpoint, source refresh and restart are outside the
reported admission throughput window. The window includes deliberate
normal pacing, arbitration and I/O. Profiling ran on one sample per
replicate in the 10-account, 20-position shared normal cell. Host
background activity and concurrent validation processes were not
excluded. The results are directional and use a single Windows host.

| Window and outcome | Baseline p50 / p95 / p99 / max (ms) | Optimized p50 / p95 / p99 / max (ms) |
| --- | ---: | ---: |
| Full matrix, all 1,188 outcomes per revision | 34.943 / 249.608 / 336.158 / 431.895 | 49.933 / 189.766 / 224.496 / 677.106 |
| Full matrix, successful outcomes | 33.436 / 135.394 / 336.158 / 431.895 | 45.823 / 168.184 / 202.474 / 666.079 |
| 100 shared, 20 positions, normal, all 27 | 47.297 / 335.571 / 349.286 / 349.286 | 28.113 / 40.970 / 41.708 / 41.708 |
| 100 shared, 20 positions, normal, 9 commits each | 268.280 / 349.286 / 349.286 / 349.286 | 29.551 / 41.708 / 41.708 / 41.708 |
| 100 shared, 20 positions, burst, all 27 | 293.871 / 424.475 / 431.895 / 431.895 | 122.447 / 157.770 / 165.746 / 165.746 |
| 100 shared, 20 positions, burst, 9 commits each | 352.127 / 431.895 / 431.895 / 431.895 | 67.850 / 78.271 / 78.271 / 78.271 |

All quantiles use nearest rank. In the large cells, p99 is the
observed maximum. The full matrix pools distinct workloads and
therefore does not estimate the tail of a production workload.

| Matrix measurement | Baseline | Optimized |
| --- | ---: | ---: |
| Commits / busy / denied / unknown | 828 / 24 / 336 / 0 | 744 / 444 / 0 / 0 |
| Offered / committed per admission-window second | 22.08 / 15.39 | 20.08 / 12.57 |
| Application queue p95 (ms) | 0.484 | 0.482 |
| BEGIN lock wait p95 (ms) | 139.882 | 51.715 |
| Write hold p95 including commit (ms) | 101.847 | 35.780 |
| Connection setup p95 (ms) | 2.378 | 4.765 |
| COMMIT wall p95 including sync (ms) | 3.565 | 13.700 |
| Checkpoint read / update p95 (ms) | 5.698 / 25.737 | 7.755 / 31.760 |
| Compatibility p95 (ms) | 249.052 | 30.862 |
| Admission-window process CPU (seconds) | 44.52 | 55.11 |
| DB / sampled journal / sampled RSS peak (bytes) | 5,169,152 / 49,760 / 126,803,968 | 5,382,144 / 66,176 / 121,585,664 |

Journal size and RSS were sampled every 5 ms. COMMIT timing includes
SQLite's configured sync and does not isolate OS fsync. Missing timing
fields indicate a stage was never reached, such as write hold after a
failed BEGIN. For the 100 shared, 20-position normal cell, measured
committed throughput rose from 2.57 to 8.38 per second. The analogous
burst rose from 2.77 to 6.88. Across the entire matrix, the larger busy
count included 360 pending reconciliations and 84 exhausted preflight
invalidations. Shared finite budgets must never be bypassed. The
database-wide generation also invalidates some otherwise independent
preflights, which warrants more targeted contention measurement.
The local queue remains opt-in and was not enabled for this matrix.

For the first profiled normal 10-account admission, cumulative
`reserve_policy` time went from 73.887 to 51.176 ms. Contract decode
went from 31.425 to 8.965 ms and canonical serialization from 14.198 to
15.397 ms. Baseline paired-feed verification consumed 23.753 ms across
ten calls, including work elsewhere in the call tree. Its peer exposure
operation alone reported 12.960 ms cumulative. The indexed peer
operation reported 0.455 ms. Authorization fell from 21.115 to
12.021 ms, sizing took 0.958 and 0.822 ms, and checkpoint lookup took
0.469 and 1.332 ms. Optimized read preflight consumed 26.386 ms.
The raw profiler identifies call counts and exclusive/cumulative time.
Call trees overlap, so these numbers cannot be summed to reconstruct
elapsed time. Canonical hashing includes serialization and was not
timed as an isolated CPU or syscall operation.

SQLite's baseline peer lookup scans the account key index. The
optimized join searches the covering portfolio index, then each
member's account key. Pending reconciliation searches the composite
portfolio/state index. The retained cold liability check uses the
intent and reservation composite keys on both revisions. There is
still per-peer membership validation, with expanded member reads when
a portfolio rule needs them. PostgreSQL, a connection pool and atomic
admission batches were not timed.

Earlier Phase 6 reported a 100-account shared burst p99 of 3,032.307 ms
for concurrent traffic with 151 of 200 commits and 200.456 ms for the
serialized variant with 9 of 200 commits. Phase 6.5E reported 2,725.292
ms on three normal 100-account, 20-position commits, and one of three
burst commits. Overall Phase 6.5E delivered 201 of 240 commits, 26 busy
and 13 unreconciled denials. Those fixtures, sample counts, pacing and
harnesses differ from the matched comparison above.

A separate fixture replayed 50,003 events in 49 bounded batches with
four reopens. Recovery took 242.869 seconds and the full in-memory
oracle took 5.220 seconds. The oracle lacks the durable batch commits
and per-event lineage checks used by recovery. The projected state
matched exactly, the reviewed checkpoint committed, and the prior
latch still required its separate reset.

Before accepting a performance gate, require zero invariant violations,
evidence of atomic recovery and no uncertain retry, and measure at least
1,000 completed reconciled admissions per selected representative cell
on each authorized OS. Report commit fraction, busy/reconciliation rate,
end-to-end latency including fresh evidence, and isolated commit and lock
timings separately. Set workload and thresholds by owner review before
measurement. The previously suggested internal p95 below 20 ms remains
a hypothesis, and this delivery leaves the pre-Phase-8 gate open.
