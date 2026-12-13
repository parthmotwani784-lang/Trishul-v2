# Phase 6.6B performance closure and database evaluation

Phase 6.6B compares offline risk and storage candidates. The accepted baseline
is main at `5caac1cb4f3671bec8fe863d898fc9d32fb5dc6c`. Phase 6.6 acceptance
covered the optimization foundation. Its earlier 100-account burst used three
workers. Phase 7, Phase 8, the production backend decision and the pre-Phase-8
performance gate require owner approval.

## Admission and exposure invariants

The version 5 candidate uses monotone account and portfolio tokens. Account
tokens cover lease, profile, enrollment, policy lineage, checkpoint, holds and
reservation state. Portfolio tokens cover shared budget, membership and the
verified exposure state of every member. Approved baseline changes advance a
separate policy token. Pass the same normalized request, proof digest,
account and portfolio headroom, active session/fence and validity window into
the final SQLite transaction. Immutable reviewed strategy, frame, policy and
approval content binds by digest. Enrolled automatic/hybrid watcher sources
also bind their observed health version and are checked for valid authority
and freshness in the write transaction. The transaction remains responsible
for the reservation, intent, outbox, proof and totals.

Manual, automatic and hybrid preflight use the same read-snapshot evaluator.
The latest proof cannot outlive policy, checkpoint, frame, profile, session or
watcher evidence. A news decision expires before its next blackout transition
or coverage edge, and a future receipt bounds visibility. At a simultaneous
cutoff the final transaction reevaluates rather than reusing the earlier
verdict. A changed version causes one fresh preflight and, only if that also
returns a known no-write version failure, one locked evaluation. A storage
result with an uncertain commit goes to original-request reconciliation.
Replay never grants dispatch authority.

An internally committed reservation immediately consumes both ledger cash
budgets and is visible to the scoped idea, instrument and portfolio checks.
The independent broker exposure verification remains current until its scope,
source or expiry changes. A local-only reservation is carried separately
while it has no broker lifecycle report and has never been independently
acknowledged by a verified pair. When a pair reports it, the payload must
match against ledger amount, instrument, side and quantity and the reviewed
strategy group. It is then represented once. A broker status/fill/cancel
report updates exact reserved and committed cash atomically and requests
fresh reconciliation for affected exposure. A confirmed cancellation can
release only the quantity permitted by the accepted ledger rules. Stale or
conflicting external evidence blocks new risk. An overlapping position ID,
unexpected exposure and durable latches remain fail-closed and require the
reviewed recovery path.

The opt-in batch candidate accepts one request per account and at most
100 accounts. It orders participating accounts by portfolio and account
identity, applies original admission policy at each predecessor and checks
committed intents have a live common commit boundary. A legitimate denial
can coexist with other admissions in the result. A storage failure before
the shared commit rolls back the whole transaction. A commit failure returns
uncertainty for the whole batch and requires durable lookup. The existing
per-request path remains the default. The bounded writer distinguishes a
queued refusal from an unknown started result. The experimental connection
cache is confined to the benchmark. It leases a SQLite connection exclusively
and rolls back read transactions before reuse, discards failed leases and
retains at most eight idle connections.

## Threat model and verification

| Failure | Control and verification |
| --- | --- |
| Unrelated portfolio mutation during read preflight | Scoped token regression verifies the unaffected request uses its original proof |
| Shared budget changes or competing request | All participant liabilities rechecked under the write lock; exact per-account results and ledger/replay parity tested |
| Revoked policy, stale checkpoint, or closed news window | Existing atomic revocation race retained; new boundary and scoped-version tests ensure the old proof is rejected |
| Unauthorized scope or missing broker obligation | Preserve identity, complete independent pair and expiry requirements; compare the verified index against cold full recomputation |
| Outbox or commit interruption | Existing crash/unknown/replay coverage plus new injected batch commit failure and atomicity checks |
| Duplicate and uncertain requests | Stable account/intent keys and original-request durable lookup; unknown is never retried as a fresh admission |
| Recovery interrupted or stale | Reviewed bounded checkpoint cursor and explicit latch reset gates retained |
| Missed protective action | Independent existing protective approval, verified scope and exact reduce/cancel checks remain. Emergency Guardian work remains a later gate |
| Database/file trust lost | The offline prototype assumes protected files and trusted fixture evidence. Production authentication, signing, backup validation and power-loss verification remain required |

## Migration and rollback

Quiesce the candidate, verify and retain the previous database and evidence,
then run `enable_policy_integration` against a candidate copy. Version 4
migration retains verified rows, record history, cursors, balances,
reservations, proofs and outbox. Existing integrations have no inferred
local-only reservations. Newly committed records gain the overlay
transactionally. Version 3 follows the prior verified index rebuild
requirements. Old executables refuse the version 5 writable schema.

A rollback requires reviewed replay or explicit reverse migration with
comparison of exact balances, latches, evidence, intent identity and pending
outbox across the cutover boundary. A pre-change snapshot must remain
read-only until reconciled against subsequent state. Uncertain commitments
are quarantined for original-request reconciliation. Keep exports and
cluster files outside Git.

## Isolated PostgreSQL executable trial

The trial used PostgreSQL 18.7 x64, a supported branch security update.
The vendor ZIP was 389,515,503 bytes. Its published SHA-256 was
`ead0bbc27fb678fa24dcf86b738981323042abd073c744103bf7f3aed23f9a33`.
The verified archive was unpacked under an ignored workspace directory.
Only `bin`, `lib`, `share` and license files were extracted, 151,017,063
uncompressed bytes. The project license is the PostgreSQL License. The
vendor archive also includes third-party notices for its client/server
components. The trial used psql from that archive and added no Python
or project runtime dependency. PGDG's release advisories were reviewed
for the pinned minor. This was an isolated test with synthetic fixture
roles, with no evidence of production dependency approval.
[Windows binaries](https://www.postgresql.org/download/windows/)
[EDB binaries and checksums](https://www.enterprisedb.com/download-postgresql-binaries)
[Published archive digest](https://get.enterprisedb.com/postgresql/postgresql-18.7-1-windows-x64-binaries.zip.sha256)
[18.7 security notes](https://www.postgresql.org/docs/release/18.7/)
[License](https://www.postgresql.org/about/licence/)

Reproduce with the same archive and digest. Download over HTTPS with a
420,000,000-byte cap and 480-second limit, then verify with `Get-FileHash
-Algorithm SHA256`. Extract the selected paths into a private work area.
Run the tested pinned Windows toolchain with
`python -I -B scripts/trial_postgres_reservations.py --bin <pgsql-bin> --scratch <new-private-dir>`.
The script creates a disposable password-authenticated cluster bound to
IPv4 loopback only, uses separate random synthetic administrative and
application passwords, and stops the cluster in a finally block. It
uses a 32 MiB shared buffer, 32 connections, 128 MiB WAL target and bounded
locks, statements and subprocess timeouts. Check `postmaster.pid` is
absent and remove only the resolved trial scratch and binaries. The
workspace trial used an existing Windows host and installed no service
or OS feature.

Actual settings returned `18.7 | 127.0.0.1 | on | on | on | 32` for
version, bind address, fsync, synchronous commit, full-page writes
and maximum connections. The replaceable trial adapter exercises
exact NUMERIC, transaction-defined reservation/outbox, portfolio-first
locking and account version checks. It recovered a transaction after
an immediate restart and synthetic discarded acknowledgement by durable
lookup, rejected a stale version, preserved rollback, and proved
a data-only dump/restore. Deliberately inverted row locks produced
one committed probe and one rolled-back deadlock. Production locking
continues to use the deterministic order.
[PostgreSQL durability settings](https://www.postgresql.org/docs/18/runtime-config-wal.html)

The PostgreSQL workload measures the storage prototype with a new psql
process and login per request. It excludes the full signed policy,
watcher, evidence and checkpoint path exercised by the SQLite benchmark.
Independent rows can commit concurrently. Shared portfolio locking
remains a serialization point. The latency includes client spawn and
loopback auth, so these timings cannot choose a production backend.
Three repeats at each tested account/portfolio/isolation cell suffice
to observe mechanics, with no reliable tail estimates. Operational
evaluation still requires a pooled client, the same end-to-end path,
replayed migration from an integrated ledger, equivalent durability,
backup/PITR evidence and documented multi-host failures and costs.

Recommendation for independent review. Retain SQLite as the offline
reference and keep PostgreSQL as the next bounded comparison candidate.
Benchmark its actual policy/admission path with equivalent evidence and
durability before selecting a backend. Existing metrics leave the
performance gate open.



## Benchmark protocol and results

The [JSON Lines evidence](../research/PHASE_06_6B_PERFORMANCE.jsonl)
contains raw per-offer timings and outcomes, policy compatibility samples,
checkpoint timing, process CPU, sampled peak RSS and SQLite file sizes,
PostgreSQL trial results and the long recovery run. Reproduce from the
Phase 6.6B checkout with the baseline or v5 package active. Run
`python -I -B scripts/benchmark_risk_storage.py --revision <revision> --closure
--accounts 100 --positions 0 --portfolio shared --traffic burst --repetitions 4`
for the direct comparison. Use `--writer batch`, `--writer queue` or
`--writer pool` for candidates and `--mode automatic --news`,
`--mode hybrid --news`, `--updates` or `--profile` for variant evidence.
The v5 application source tree is
`37a4d1c0ff2cf3a2c1f5f1dc8bc71e21a6f9fe7d`. The direct 100-account
measurements used the benchmark before addition of the per-wave signed
liability audit output. The application source matched delivery.
Baseline ran from its installed wheel. The v5 measurements imported its
source under the same dependency environment.

CPython 3.14.11, uv 0.13.14, SQLite 3.55.0 and DELETE journal, EXTRA sync
on Windows 11 build 26300, Intel i5-9300H with four physical and eight
logical cores. Some acceptance, checkpoint and benchmark processes
overlapped on the host. Timings represent this host and synthetic clock.
The data include startup/read/queue/write contention where observable.
They exclude broker latency and the time to obtain new live evidence.
The admission window excludes setup and post-wave refresh and includes
normal 10 ms pacing and actual slot scheduling. A burst uses one
worker per offered account at a common barrier. An atomic batch offers
the same fan-out to one transaction. Each eligible denominator records a
successful compatibility preview before offer. Legitimate predecessor
changes during deliberate interference are visible in raw outcomes and
cannot be treated as committed or reclassified to raise the success rate.

The matrix covers every requested account count, all three position
counts, shared and independent portfolios, both traffic patterns and
manual, automatic and hybrid policies including fixture calendar rules.
These are selected cells. It does not form the full cross-product.
The 100-account main cell uses four independently copied replicates and
three waves each. The automatic and hybrid news cells use 10 accounts
and 20 positions under both portfolio and traffic patterns. The
100-position cells use 1 and 10 accounts with a deliberately competing
checkpoint and pair publication. The manual zero-position sweep covers
1, 5, 8, 25, 32 and 50 accounts with true burst on both portfolio shapes.
Large news/100-position fan-out, full 100 independent, Linux
performance, every combined cell and live-source timing remain open.
Single-account and alternate writer measurements use fewer than 1,000
observations. The 100-account per-request series each have 1,200
observations, including correlated admissions within 12 signals.
Fan-out quantiles with 12 signals are descriptive maxima, not robust
tail estimates. Quantiles in the raw series use nearest rank.

| 100 shared, zero positions | Accepted direct | v5 direct |
| --- | ---: | ---: |
| Eligible / committed / busy / unknown | 1,200 / 12 / 1,183 / 5 | 1,200 / 113 / 1,083 / 4 |
| All-outcome p50 / p95 / p99 / max (ms) | 3,285.75 / 3,751.85 / 3,820.75 / 3,924.16 | 2,885.84 / 3,610.78 / 3,867.27 / 4,268.12 |
| Committed p50 / p95 / p99 / max (ms) | 3,029.86 / 3,386.23 / 3,386.23 / 3,386.23 | 3,163.55 / 3,927.84 / 4,171.61 / 4,268.12 |
| Signal completion p95 (ms), including failed waves | 4,029.62 | 4,321.12 |
| Complete all-eligible signals | 0 / 12 | 0 / 12 |
| Offered / committed per admission-window second | 26.61 / 0.27 | 28.63 / 2.70 |
| Scheduling / lock wait / write hold p95 (ms) | 115.45 / 579.77 / 776.81 | 86.50 / 630.96 / 703.84 |
| Connection / COMMIT p95 (ms) | 79.25 / 78.37 | 58.29 / 168.83 |
| Admission-window process CPU (seconds) | 98.88 | 104.55 |
| DB / sampled journal / sampled RSS peaks (bytes) | 5,775,360 / 66,176 / 204,128,256 | 6,299,648 / 66,176 / 220,594,176 |

The direct v5 run returned zero routine `reconciliation_pending` in this
cell, down from 127. The remaining 1,083 known failures were write
contention. Unknowns were recorded as uncertainty. No automatic retry
was attempted. The coarse SQLite write boundary and many concurrent
preflights remain the bottlenecks. The raw measurements include COMMIT
wall time with configured sync and sampled journal size. They do not
isolate disk fsync from other COMMIT work. The earlier Phase 6.6 comparison
of 828/1,188 to 744/1,188 commits, 24 to 444 busy, 15.39 to 12.57
commits per second and 135.39 to 168.18 ms successful p95 is retained in
its original artifact. That run had 360 reconciliation-pending and 84
exhausted preflight outcomes and did not measure all-account concurrency.

Single-account accepted/v5 normal admitted 90 of 90 each, with
p95 65.40/68.68 ms. Both missed 20 ms on this host. For 10 shared
accounts with 20 positions, all requests were prospectively eligible.
The direct and cached connection candidates committed 59 and 57 of 90,
with whole-signal p95 1,312.10 and 1,240.64 ms and zero complete waves
each. The bounded writer and atomic batch each committed 90 of 90,
with signal p95 718.64 and 418.52 ms. These are small, separately
started experiments. Reuse retained similar contention, and the
comparable queue still incurred serial execution and per-order commit
cost. Two earlier Windows pool attempts produced measurements but
failed scratch cleanup. The reported pool run released its cached
connections and completed cleanup after the harness fix.

The PostgreSQL 10-client independent and shared READ COMMITTED cases
each committed 30 of 30. Shared SERIALIZABLE committed 15 of 30 and
reported 15 exhausted serialization retries. The independent
SERIALIZABLE case committed 30 of 30. Shared READ COMMITTED signal
completion ranged up to 599.23 ms, including psql startup, with just
three signals. The recorded WAL occupied 16,777,216 bytes in these
cells. Client startup and CPU/RSS separation were not instrumented
within the PostgreSQL prototype. This is contention and recovery
evidence for the storage prototype.

The existing checkpoint harness rebuilt 50,003 events through 49
transactions capped at 1,024 events and four reopens. It matched full
recomputation, retained the approval boundary and still required
explicit reset. The measured wall times were 308.901 seconds for
the durable replay and 8.639 seconds for the in-memory oracle while
other local checks ran.

The proposed targets remain pending. The direct 100-account commit
fraction is 9.42%, above the 1.00% accepted baseline but below the
required 99%. Avoidable contention remains well above 1%. The
single-account and direct signal latency targets also missed. Polled
application/watcher and data-factory safety gates remain separate from
these measurements.

The sampled 10-account shared normal profile showed cumulative
`reserve_policy` of 83.574 ms on the baseline and 69.710 ms on v5.
Canonical serialization used 26.269 and 20.872 ms. Contract decode
used 16.497 and 11.830 ms. The final reserve transaction was
25.554 and 25.518 ms in those two profiled calls. These values
are overlapping cumulative call-tree costs from the first sample.
In the v5 sample, read preflight took 1.180 ms and the evaluator
ran in the locked path. The burst metrics show sustained write
contention even with modest direct-request savings.

The exact 100-account batch committed 1,200 of 1,200 eligible
requests, with zero busy or unknown outcomes and all 12 signals
complete. The observed p50/p95/p99/max for all and committed
requests was 2,642.93/4,209.79/4,209.79/4,209.79 ms. Every request
in a wave finishes at the shared commit, so p99 contains only 12
distinct observations. Offered and committed throughput both measured
34.21 orders per admission-window second. CPU was 33.91 seconds.
Database, sampled journal and sampled RSS peaks were 11,051,008,
276,480 and 90,578,944 bytes. The raw batch sample includes an exact
ledger conservation check and verifies reservation, intent, outbox and
proof presence after each wave. Its timings do not separate the single
batch transaction into per-order stage times. This candidate met the
observed commit and contention fractions and missed the 500 ms
completion target. There is no performance gate closure or
production recommendation from this result.
