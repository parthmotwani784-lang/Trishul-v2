# A24 offline lifecycle integration � owner review pending

The owner approved the offline contracts on 2026-12-17 and authorized the
remaining integration in PR #24 at `2bfc2bf` on 2026-12-18. The synthetic path
now uses V11 signal evidence, managed Guardian authorization, SHIVA's durable
fixture bracket and exact reconciled receipts. Recovery replays ordered feature,
authorization, execution, and reviewed reduction evidence before new entries.
The original strategy version retains exit ownership. Review the evidence in
`docs/PROJECT_STATUS.md` and the checks for the milestone commit on PR #24.

Keep this experimental offline branch isolated. Preserve the frozen V11,
SHIVA and P7.7 baselines and their production gates. Mixed-version store
migration, real venue authentication, production resource and performance
acceptance, live connectivity, promotion and merge remain separate gates.

# Phase 8 — SHIVA simulated execution foundation

Owner authorized an isolated offline simulated SHIVA foundation based on the
frozen P7.7 safety baseline `d0e09a95466cca389297d829a3ae05bd07c672e1`.
Use existing Risk Authority, Guardian and execution contracts; preserve A24 and
the frozen V11 and dashboard branches. Simulated multi-account lifecycle,
idempotency, reconciliation, failure recovery and latency instrumentation are
in scope. No broker connection, real trade, production promotion or merge.
P7.7 performance, legacy migration and authenticated broker evidence remain
mandatory production gates. See `docs/specifications/PHASE_08_SHIVA_OFFLINE.md`.

## Historical P7.7 task (retained for evidence)

# P7.7 — Continuous Risk State and Durable Authorization Redesign
Status: AUTHORIZED — one focused offline phase, milestones A–E; stop for review.
Owner accepted P7.6 experimental only (PR17 merge 428520c612e3a73bede49d528fcfdc05b27ba525, CI 49157911506, 456 tests each OS). A11 proposed; A12–A23 approved directions in docs/adr/A12-A23-risk-state-redesign.md. Read AGENTS.md and governance, P7.6 spec/results/raw traces and docs/SYSTEM_REQUIREMENTS.md. Branch phase-077-risk-state-redesign from latest main. Verify 456-test baseline. No production promotion, broker access, actual orders, live firm fetch, paid services, historical data changes or P8. Preserve P3-D, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling and all prior gates.

## A — Safety parity and clean baseline
Fix strict prepared-path persistent policy-hold parity and diagnostics against accepted evaluator, including missing/unknown evidence, policy revisions, manual/auto/hybrid/news, Guardian veto/latches and reviewed recovery. Preserve P7.5 entry points as oracle/rollback. Reproduce matched baseline on isolated host, coordinate benchmark windows with owner to avoid historical processing; never stop unrelated jobs yourself. Record host, runtime, power, storage, clock, warm/cold and profiling overhead. Count SQL statements, reads/writes, rows/bytes, serialization/hash/validation, CPU, memory, I/O/fsync, queue/lock/transaction/commit per equity/exposure/Guardian update and signal. Distinguish overlapping timings and denominators. Prior shared 100 p95 4411.347ms, 1142/1200 prospective eligible, 46 preparation refusals, 12 legitimate vetoes, 0/12 complete; single 36.110ms; protective claims 606.919–837.453ms.

## B — Lightweight hot path
Profile before optimizing. Use slotted immutable dataclasses and cached verified canonical bytes/digests where parity demonstrated; Pydantic remains at untrusted boundaries. Preserve schemas, exact Decimal/Fraction, identity, expiry, evidence and all mandatory signal-specific checks. No bypass of validation for untrusted data, no native rewrite, no new dependency or lockfile changes without separate approval. Compare each change against oracle and baseline.

## C — Continuous account-affine risk state
Implement bounded logical account owners (benchmark serial and small worker pools, no assumed thread-per-account advantage), event-driven incremental state from committed evidence, deterministic sequence and gap detection, versioned snapshots, policy compilation, DD/checkpoint, exposure, liability, session/fence, Guardian and freshness. Do not sample away significant equity extrema or breaches. Continuous refresh, bounded backlog, startup/recovery and dropped notification detection; fail closed if stale, mixed or uncertain. Central logical risk coordinator orders shared allocations deterministically and atomically links them to durable reservations; RAM is rebuildable, never sole authority. Preserve per-signal sizing, strategy compatibility, news and final current evidence checks. Test reset/DST, policy revisions, peer changes, stale quotes, concurrent feeds, kill, fills/cancels and restart against full recomputation.

## D — Durable transaction redesign
Evaluate SQLite WAL + FULL against accepted DELETE + EXTRA on copied synthetic stores. Record actual pragmas, checkpoint behavior, storage and sync latency, restart/restore, uncertain commit, crash injection and rollback; physical power-loss proof remains separate. No production backend selection. Dedicated bounded writer, compare groups 1/5/10/20/25/50/100, independent account authorization default with explicit per-account durable outcomes and partial-wave semantics; retain legacy collective path. Deterministic shared budget allocation and exact headroom at each commit, atomic reservation/intent/outbox/proofs/holds/exposure; final Guardian veto, fence, expiry and scoped evidence. No dispatch before confirmed durable commit, no invisible partial mutations or duplicate liabilities. Known noncommit may be freshly evaluated only while valid; uncertain outcome reconcile original request, never executable replay. Guardian priority between short groups, reserved capacity, bounded starvation and actual concurrent protection; no active transaction preemption claim, separate protective database or RAM-only kill authority. Preserve independent reviewed subject-specific protective cancel/reduce and no auto resume. No autonomous liquidation.

## E — Verification and capacity
Benchmark exact final vs matched baseline 1/5/8/10/25/32/50/100 accounts, 0/20/100 positions, shared/independent, normal/burst, manual/automatic/hybrid/news, continuous synthetic feed/checkpoint/Guardian and sustained protection. >=3 independent repetitions per feasible cell and >=1000 observations per selected representative cell; adequate independent waves for tails, disclose omitted cells and correlation. Report all offers, prospective eligibility, legitimate vetoes, avoidable refusals, unknown, complete waves, per-account and all-terminal p50/p95/p99/max, first-last authorization skew, throughput, steady-state sustainable update rate, refresh and cold start, peak process-tree RSS, system RAM/paging, CPU, DB/WAL size, I/O and recovery. Measure protection queue-to-durable claim, fake effect, reconciliation, deadline misses and starvation. Keep targets zero invariant violations/duplicates/unsafe retries/unexplained exposure, >=99% eligible commits, <=1% avoidable contention, single internal p95 <=20ms, 100-account complete signal p95 <=500ms; 500ms protective claim illustrative offline target. No denominator manipulation. Replay >50k events, crash/restart and backup/restore with latches and liabilities preserved. Test bounded memory on current 16GB reference host; report actual capacity, no hardware guarantee. Keep prior PostgreSQL/free-threaded/native comparison findings and open questions; no mandatory repeat absent measured reason, no production selection. No paid infrastructure.

Deliver specification, threat model, implementation, parity/race/recovery tests, raw profiler and benchmark evidence, milestone results, rollback plan, capacity update if measured, project status and draft PR with Windows/Linux offline CI preserving 456 baseline tests. Time-box: prioritize A–D correctness and E representative evidence; report blockers and unmet targets rather than fabricate or silently extend. Stop for owner review. A11 remains proposed until parity reviewed; no automatic promotion, merge, P8, demo/live, or change to existing pre-P8 performance gate. Any future offline Shiva exception requires explicit owner decision; integrated performance acceptance mandatory before broker connectivity.
