# Phase 7.5 integrated performance evaluation

Phase 7.5 extends the offline version 6 Guardian candidate. Accepted main
`0a329a5c102f4303591ce4a4f024f0ae4b351ab3` supplies the reference
implementation and 437-test baseline. The trial uses only authorized
synthetic fixtures, disposable files and loopback connections. The
phase adds no runtime dependency, deployment or production backend
selection.

## Admission, immutable evidence and collective allocation

The batch validates at most 100 distinct accounts. It prepares immutable
admission proofs in read-only snapshots using one to eight workers,
then sorts by portfolio and account before opening the single write
transaction. The proof binds the typed admission, exact scopes and
versions, watcher dependency, strategy and checkpoint digests, the
Guardian snapshot (including quote evidence), the active session/fence,
and its freshness limit. Volatile pointers and checks are reread. A
bounded cache reuses decoded verified immutable bytes by exact payload,
digest and model type. Payload changes cannot reuse a cached result
under the old digest. Large objects bypass the cache. Guardian and
checkpoint reads reuse these verified records without dropping events
or skipping sequence, review, freshness, policy or hold checks.

A later member of a batch may reuse its proof after an earlier member
adds an internal-only reservation to the same portfolio. Its initial
portfolio version and exact used cash must match the prepared
predecessor, its own versions must still match, and its entire selected
amount must still fit after the new use and independent external cash.
Only a policy that does not read portfolio membership can use this
path. A portfolio membership rule, incompatible predecessor or tighter
budget recomputes against current state or refuses. A new Guardian
latch, session fence or quote/snapshot mismatch still vetoes atomic
commit. Direct and batch writes use the same gates.

The transaction keeps the reservation, intent, normal outbox, original
proof, Guardian proof and liability deltas together. Final expiry
rolls back every staged effect. Every caller gets its own outcome in
input order. A stale prepared result may be recomputed before any
write by that account inside the same transaction. A returned
uncertain storage result is never retried automatically. A v6
original-request reconciliation reads the committed result without
returning a dispatchable intent. Historical v1–v5 read shapes are
retained.

## Protective scheduling and future emergency design

The opt-in local priority writer reserves capacity in a separate
protective queue. A queued protective call starts before any queued
regular call when the current operation ends. The active operation
keeps the writer. Rejected/expired work that has not started is a
known refusal. Timeout after start reports uncertainty, with no
implicit retry. The measured priority lane runs one admission or
monitor write per regular slot. Large atomic batches are kept outside
this candidate, since cutting them into smaller commits would change
atomicity. Bounds on queue capacity and wait do not promise a
preemption or wall-clock scheduling guarantee.

The approved Phase 7 subject-specific path is still mandatory.
The benchmark records time to durable claim, fake-effect result, and
fresh independently paired evidence plus reviewed resolution. The
post-effect benchmark advances synthetic time to obtain a causally
later pair and reports the wall time of that local pipeline. External
broker acknowledgement or real market data latency remains a later
verification requirement. The priority queue has no ambient live
monitoring.

Proposed emergency authority for later decision. A separate signed
and revocable approval would bind exactly one account, broker/server,
enrollment, active session fence, maximum size per action and policy
lifetime. It would permit only cancel of a verified accepted order or
a capped reduction of a verified position, with no side reversal and
no fallback on unknown position, side, size, independent evidence or
fence. The final writer would check the revocation epoch, pinned
evidence, target-specific cap and expiry inside the same claim
transaction. It would use a durable target-scoped idempotency key
and separate audit history for approval, claim, acknowledgement and
reconciliation. Emergency reduction could never bypass the original
cash liability path. Partial actions retain remaining uncertainty,
and ambiguous results require original-intent lookup before any new
review. Threats include replaced quotes, duplicate dispatch, stale
fencing/revocation, compromised approvals and queue starvation. Each
requires an explicit test and production evidence before activation.
This proposal grants no orders or autonomous liquidation.

## Isolated PostgreSQL comparison and rollback

The trial adapter keeps the same Guardian, approved policy evaluator,
incremental checkpoint, exposure, reservation, proof and protective
outbox classes. It copies a bounded SQLite v6 fixture into separate
PostgreSQL schemas, validates the row counts and preserves canonical
record bodies and scoped version/invalidation triggers. Amounts in
account, portfolio, reservation and verified-exposure tables map to
exact NUMERIC. The application uses pooled DB-API connections over
IPv4 loopback. Per-request processing has no psql process. The
administrative shell client is used for bootstrap and backup/restore.
Application statements run in coherent read snapshots and either
SERIALIZABLE transactions with eight pooled connections or an
explicit single-lease READ COMMITTED control. The latter serializes
application transactions and is only a control. The application
visits accounts in deterministic order in its collective path.
PostgreSQL serializable predicate protection can reject concurrent
writes and introduces additional failure modes measured separately.

PostgreSQL recognized transaction-abort states (serialization, lock
unavailable, deadlock) map to known no-commit failures before
COMMIT. Exceptions at or around COMMIT remain uncertain, with
durable lookup as the recovery route. Connection cleanup rolls back
or discards broken leases. The SQL translations are a narrow trial
adapter for the tested fixture, with no production migration
authority. Changing datatypes, auth, catalog behavior, policy-source
fetching and multi-host transactions requires a separate operating
and migration review.

Trial provenance. PostgreSQL 18.7 Windows x64, EDB official archive
size 389,515,503 bytes, SHA-256
`ead0bbc27fb678fa24dcf86b738981323042abd073c744103bf7f3aed23f9a33`.
Only bin/lib/share and notices were extracted. The trial uses
Psycopg 3.3.10 and the CPython 3.14 Windows binary adapter, which
reported bundled libpq 18.4. The
official PyPI hashes are
`a0c6910e905c0bf28ece8a5c6374ecacdb21c32938dc376090add4b59b433440`
and
`9440af15b23eda26c93a1f0021c8a4c0cb3f79e0163080ec2453bb4b9622958f`.
PostgreSQL's license and bundled notices and Psycopg's LGPL-3.0-only
metadata apply. PyPI did not publish an attestation for these files.
The pinned PostgreSQL security release and Psycopg release notes
were reviewed. No production dependency or bundled-library security
approval is implied.
[EDB download and checksum](https://www.enterprisedb.com/download-postgresql-binaries)
[PostgreSQL security release](https://www.postgresql.org/docs/release/18.7/)
[PostgreSQL license](https://www.postgresql.org/about/licence/)
[Psycopg release](https://pypi.org/project/psycopg/3.3.10/)
[Binary wheel metadata](https://pypi.org/project/psycopg-binary/3.3.10/)

Use HTTPS with byte and time caps, verify the hashes before extracting,
and install only the two verified wheels to a trial-only target via
`uv pip install --offline --no-index --no-deps --require-hashes
--only-binary :all: --target <driver>`. Reuse the accepted timezone
dependency in the pinned test environment. Run
`python -s -B scripts/trial_guardian_postgres.py --bin <verified-bin>
--scratch <new-private-dir> --driver <driver> --accounts 1 5 --repetitions 3`.
The script creates a loopback-only password-authenticated cluster
with randomly generated synthetic roles, fsync, synchronous commit
and full-page writes enabled. It uses the established 32 MiB shared
buffer, bounded lock/statement/connection waits and no persistent
service. Stop the cluster, verify its PID file has disappeared and
remove only the verified trial directory. PostgreSQL adds a service
lifecycle, account privileges, WAL backups and backup/PITR validation
and maintenance cost, even locally. Hardware-level durability and
multi-host recovery are outside the experiment.

The normal SQLite migration is additive in behavior and keeps v6
schema; deployment of this code only changes candidate evaluation
and writer behavior. Preserve the quiesced previous file and its
verified evidence. Code rollback can use accepted P7 on a verified v6
copy, with an audit of later pending results, exact balances, latches
and outbox proof. Archived state cannot replace newer authority.
Any backend rollback requires stop, exact replay and reconciliation
and reviewed transfer of proven records. Capture unknown outcomes
before advancing either copy and retain the older database read-only.

## Test and threat matrix

| Risk | Verification |
| --- | --- |
| Unrelated or stale prepared authority | Separate preflight read snapshot, scoped versions, Guardian veto and existing kill/fence/revision race tests |
| Shared headroom double consumption | Exact cash predecessor and tight-portfolio test; membership-based rule forces a current evaluation |
| Stale immutable cache | Changed stored payload with the old digest is rejected despite a prior verified lookup |
| Expiry and atomicity | Existing final boundary and batch rollback tests retained |
| Lost client acknowledgement | Commit-injection regression and original-request lookup carry no executable replay authority |
| Stalled or saturated work | Reserved priority lane, bounded close and explicit known-vs-uncertain result |
| Incorrect exposure or protective effect | Existing independent oracle and exact scope, size, partial, lost acknowledgement and cancel confirmation tests |
| Rebuild/restart | Reopen exact evidence and balance/proof checks; long checkpoint fixture with kill latch retained |
| Backend-specific races | Pooled PostgreSQL actual serializable outcomes and rollback/recovery probes; production and multi-host gates remain |



## Synthetic workloads and measured results

[Raw benchmark and recovery](../research/PHASE_07_5_PERFORMANCE.jsonl)
contains outcome, predecessor, percentile input, timing and recovery data.
Reproduce the main matched comparison with
`python -s -B scripts/benchmark_integrated_guardian.py --revision <id>
--accounts 100 --positions 0 --shared --writer batch --repetitions 4
--waves 3 --profile`. Activate the accepted P7 installed wheel or the
delivery source/wheel with the same locked environment. Both use the
same fixture and harness. The tested application source tree was
`3e2afe09a135129d75c24b5dea4b4d0e506d24f7`. A gate releases all callers before collective
allocation, with checkpoint, independent exposure and Guardian publication
running concurrently. Every attempt's prospectively eligible flag is
recorded before those mutations. A causally newer checkpoint or Guardian
observation remains a legitimate denial of the old proof. It is also
reported against the unchanged pre-offer denominator. Where protection
is scheduled it may complete first and legitimately veto queued risk.

CPython 3.14.11, uv 0.13.14 and SQLite 3.55.0 ran on Windows 11 build
26300, Intel Core i5-9300H with four physical and eight logical cores.
The accepted SQLite DELETE journal and EXTRA synchronization remained
in force. Other benchmarks, dependency verification, acceptance and
database recovery overlapped on this host. Reported samples are
directional and include caller and OS scheduling. The matrix includes
all eight account counts, all three position counts, shared/independent,
normal/burst, manual/automatic/hybrid/news and cells with protective
load. It is a representative subset. Large 20/100-position bursts,
the full cross-product, active external watcher inputs and Linux
performance remain unmeasured. A combined continuous workload must
exercise all future production inputs before any latency acceptance.

| Shared 100-account batch, zero positions | Accepted P7 | Delivery |
| --- | ---: | ---: |
| Eligible before offer / committed from 1,200 offered | 1,093 / 990 | 1,200 / 1,188 |
| All-outcome p50 / p95 / p99 / max (ms) | 10,415.911 / 15,061.242 / 15,904.859 / 16,216.796 | 10,105.893 / 13,846.209 / 14,774.532 / 15,072.014 |
| Successful p50 / p95 / p99 / max (ms) | 10,579.519 / 15,175.869 / 16,027.519 / 16,216.796 | 10,124.207 / 13,860.432 / 14,782.711 / 15,072.014 |
| All-terminal signal p50 / p95 (ms) | 12,681.084 / 16,216.796 | 11,884.465 / 15,072.014 |
| All prospectively eligible committed by signal | 6 / 12 | 0 / 12 |
| Offered / committed per measured second | 7.95 / 6.56 | 8.09 / 8.00 |
| SQLite lock wait / write hold / COMMIT p95 (ms) | 89.956 / 13,414.804 / 38.736 | 0.969 / 5,255.552 / 45.350 |
| Client CPU time (seconds) | 55.36 | 87.67 |
| Peak DB / sampled journal / sampled client RSS (bytes) | 9,588,736 / 354,304 / 69,963,776 | 9,609,216 / 354,304 / 97,947,648 |

Each large cell has four copied repetitions, 12 signals and 1,200
account outcomes. Concurrent admissions in a signal share its final
batch timestamp. The signal p95 is an observed maximum of 12 samples.
Neither code has an established 500 ms completion tail. The reference
had 198 reconciliation-pending outcomes, four changed admission
predecessors and eight Guardian evidence changes. The delivery
returned 12 legitimate Guardian evidence changes, one from concurrent
maintenance in each wave, and no busy or unknown results in this cell.
All 12 delivery checkpoint writes, 24 independent feed publications
and 12 Guardian updates committed. The reference recorded 12 checkpoint
writes, one successful and 23 busy feed publications, and no successful
Guardian publication in the window. More eligible offers and protective
evidence changes are reported directly, without redefining the
denominator or suppressing maintenance. The exact 99% delivery fraction
in this one cell does not close the gate.

The closest earlier evidence is different workload data. Phase 6.6B
batched 1,200/1,200 with p95 4,209.79 ms across 12 non-equivalent waves
and reported single-account p95 68.68 ms. Phase 7 had 126/544 direct
admissions, 386 busy and 32 protective denials. Its monitor
committed 393/544. Its 100-account cell used two separate update and
admission waves, with 128/200 monitor and 14/200 admission commits and
completion at 4,598.902 and 4,950.746 ms. Seven of eight fake effects
applied, with one uncertainty and no retry. None of those reference
workloads measures the concurrent maintenance batch above.

On the fully prepared quiet one-account workload, each revision
committed 48/48. Internal p95 was 659.347 ms (P7) and 196.013 ms
(delivery), so the 20 ms target remains missed. Paired 10-account
independent bursts with concurrent maintenance committed 81/90
using one preflight worker and 81/90 using four. Observed signal p95
was 1,228.236 ms and 2,305.837 ms, respectively. Threads shortened
the critical section in the 100-account comparison, but the machine
did not show a reliable speed benefit from more preparation workers.
Process-based and vectorized evaluation were not benchmarked. Neither
can be assumed to preserve changing snapshot locality or pay for its
transfer cost without measurement.

The first large profiled P7 wave spent 8.389 s cumulative in locked
policy authorization, 4.257 s in canonical serialization and 2.564 s
in decode. The comparable v6 candidate wave spent 1.075 s in locked
authorization and 4.347 s canonicalizing. Its concurrent evaluator
and exposure reads still consumed substantial time, while individual
periods overlapped across threads. Combined profiler times are
cumulative, include instrumentation and are not additive. Opening
transactions, storage wait and writes are captured in raw samples.
COMMIT includes configured sync. Standalone OS fsync and queue threads
under the priority writer were not timed at the syscall boundary.
SQLite snapshots, validation and canonical record work remain material.

The sampled saturated 1/10-account shared, 20-position hybrid/news
scenarios recorded one applied and reviewed fake reduction in six
offers on both the direct reference and direct delivery. The priority
candidate applied and reconciled six of six, with no unknown result.
It also committed zero of 33 concurrent admissions, as the completed
protective actions and evidence transition vetoed risk. Delivery
priority claim p50/p95/p99/max was
103.553 / 405.060 / 405.060 / 405.060 ms, end-to-effect
136.039 / 432.765 / 432.765 / 432.765 ms and local reconciliation
114.129 / 223.764 / 223.764 / 223.764 ms. The illustrative proposed
offline claim deadline is **500 ms**, pending owner approval and more
independent repetitions. Under that threshold, the direct reference
had two observed claims within the deadline, while priority had six.
An absent claim is counted as a miss. These six samples cannot
establish a production starvation or recovery bound.

The matched integrated PostgreSQL comparison covers accounts 1/5,
independent automatic/news and shared hybrid/news, with three
repetitions per cell. All three variants offered 36 prospectively
eligible admissions. SQLite committed 16, eight-lease PostgreSQL
SERIALIZABLE committed 11, and the single-lease READ COMMITTED
control committed 16. All-outcome p95 was 978.973 / 1,286.143 /
1,102.797 ms. Client CPU time was 5.36 / 5.73 / 5.42 s and sampled
client RSS was 97,464,320 / 96,141,312 / 94,121,984 bytes. These
measurements exclude server workers. A seven-process post-crash
snapshot measured 86,564,864 bytes of aggregate working set and
2.516 accumulated process CPU seconds. It is one point in recovery,
and the working set can double-count shared pages. After the larger
trial, database base files used 82,101,805 bytes across many fixture
schemas and WAL occupied 50,331,648 bytes. Those whole trial-cluster
sizes are not comparable to one SQLite case's database size.
PostgreSQL SERIALIZABLE recorded 18 known contention failures plus
one reconciliation-pending outcome in the sampled admissions.
The server logs recorded serialization aborts. The isolated driver
also mapped an injected discarded COMMIT acknowledgement to unknown,
then recovered the durable request with no executable replay.

The larger crash-restart experiments exceeded their bounded waits
under full fixture provisioning and host contention. A smaller
checkpoint-controlled experiment targeted durability of the admitted
transaction itself. It restarted in 1,792.295 ms, found the acknowledged
state after the discarded acknowledgement, and restored the exact
Guardian proof from a schema backup. The smaller database and WAL
measured 19,609,279 and 33,554,432 bytes. The distinction matters for operational recovery
and for choosing a production service. Keep SQLite as the offline
reference for review and keep PostgreSQL in the evaluation backlog.
Neither backend met the evidence required for production selection.

The preserved Guardian checkpoint harness processed 50,003 events
in 49 transactions of up to 1,024 events, with four reopens.
The restored lineage agreed with full replay and kept both the
Guardian kill latch and independent reset requirement. Measured
durable recovery took 623.358 s and the in-memory reference took
12.164 s while other workloads ran. These are host-specific recovery
samples, not an operational recovery objective.
