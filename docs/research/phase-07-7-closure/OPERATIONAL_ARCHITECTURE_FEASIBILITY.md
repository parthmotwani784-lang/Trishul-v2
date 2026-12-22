# Phase 7.7 operational architecture feasibility

This study starts at draft PR #28 `ac1182f`. The accepted offline authority is
SQLite. The existing five-arm implementations and raw evidence remain the
reference for research. The 99% admission, 20 ms singleton, 500 ms complete
100-account, protective, exact-liability and recovery gates remain open.

## Measured path and bottlenecks

The existing path starts with an original signal and account offer. The
coordinator obtains an account and portfolio projection and constructs
evidence. The priority writer admits regular work or protective work. The
ledger acquires the SQLite write transaction, checks current Guardian state,
session fencing, policy and evidence, evaluates exact account and portfolio
risk, and atomically persists reservation, intent, proofs and outbox. A
protective action uses its own authorized claim, adapter receipt and
reconciliation path. A commit acknowledgement of unknown outcome is resolved
by lookup using the original request identity.

```mermaid
flowchart LR
  S[Original signal and identity] --> P[Account and portfolio preparation]
  P --> W[Priority Guardian writer]
  W --> G[Locked Guardian and risk checks]
  G --> D[SQLite reservation, proof and outbox commit]
  D --> R[Original identity reconciliation]
  X[Protective request] --> W
  W --> C[Protective claim and receipt]
  C --> R
```

The [matched five-arm run](controlled-five-arm-f779a32/REPORT.md) measured ten
shared accounts at 80/100 baseline, 99/100 notified and 98/100 incremental
admissions. Successful offer-to-commit p95 was 414.16, 752.08 and 656.50 ms,
and protective claim p95 was 47.63, 96.51 and 88.67 ms respectively. Writer
hold p95 was 10.63, 37.50 and 30.19 ms. These are different successful-offer
populations. The run had ten waves per cell, and a resident Hermes process
accumulated 8.91 CPU seconds. Results do not isolate a storage-engine cause.

The earlier [singleton profile](scoped-revalidation/MATCHED_REPLAY_AND_PROFILE.md)
was non-isolated and instrumented. Baseline mean per repetition across profiled
threads was 48.93 ms inclusive in native validation, 45.48 ms inclusive in
canonical serialization, 39.55 ms inclusive in record digest, 31.48 ms
inclusive in account preparation, 4.14 ms inclusive in rule evaluation and
4.41 ms inclusive in Guardian admission guard. Parent and child times overlap,
thread totals overlap, and profiling increased baseline median offer-to-commit
from 28.46 to 81.37 ms. These values identify work to investigate. They cannot
be summed into wall time or projected as savings.

In the same unprofiled diagnostic, baseline median writer queue, SQLite write
acquisition, hold and COMMIT were 0.06, 0.12, 8.79 and 2.62 ms. Offer-to-commit
median was 28.46 ms. These samples indicate material work before the locked
write as well as work inside it. COMMIT includes SQLite and filesystem behavior
and is not a direct physical flush measurement. CPU scheduling, Python
validation, serialization, reads and concurrent maintenance can all overlap.
The ten-shared result shows a larger end-to-end and protective cost under
the experimental coordinator, but the evidence does not quantify the part
caused solely by SQLite's one-writer constraint.

P6.6B's [storage-only trial](../../specifications/PHASE_06_6B_PERFORMANCE_CLOSURE.md)
proved bounded transaction mechanics and recovery under a disposable PostgreSQL
18.7 cluster. It did not exercise the complete Guardian path. P7.5's
[integrated trial](../../specifications/PHASE_07_5_INTEGRATED_PERFORMANCE.md)
used the existing Guardian and policy evaluator with copied SQLite fixtures and
a narrow pooled PostgreSQL adapter. In 36 prospectively eligible offers,
SQLite committed 16, PostgreSQL SERIALIZABLE 11 and the single-lease control
16. The trial had three repetitions, different workloads from P7.7, and
unmeasured server CPU/RSS during the comparison. It cannot select a backend.
P7.6's [prepared path](../../specifications/PHASE_07_6_HOT_PATH.md) retained
one durable store, versioned preparation and a final Guardian veto. P7.7's
[WAL trial](../../specifications/PHASE_07_7_WRITER_AND_STORAGE.md) used three
non-isolated five-shared repetitions. DELETE and WAL had differing outcomes,
so their elapsed times cannot establish a backend or journal ranking.

## Candidates and transaction contracts

| Candidate | Ownership and transaction boundary | Coordination, recovery and open evidence |
| --- | --- | --- |
| A. Current incremental SQLite | One database owns every account, portfolio, reservation, Guardian state, proof and outbox. Each reservation is one durable write transaction. | Existing portfolio and account checks run under the same write lock. Priority applies to work entering the writer. Original identity lookup handles uncertain commit. Cache rebuild follows durable evidence. The incremental arm is benchmark-only and has not met latency gates. |
| B. SQLite WAL/FULL | The same logical ownership and reservation transaction, with WAL/FULL in a disposable ledger subclass. DELETE/EXTRA remains the accepted reference. | Same Guardian and exact-accounting contract. Readers and the single writer may interact differently, and checkpoints, backup and WAL recovery need explicit tests. Prior 3/4/4 versus 4/4/4 commit counts preclude a direct timing ranking. |
| C. Independent domain stores | A proposed store per connected component of the risk-constraint graph. An account belongs to every domain whose limits it can consume. Each domain transaction owns all its accounts, applicable shared caps, Guardian records, reservations, proofs and outbox. | Two overlapping limits join their accounts into one component. A global emergency control needs a durable fenced mechanism visible to every domain before new risk can commit. Cross-domain atomicity, migration and domain reconfiguration are unsolved and require an approved authority protocol. Per-file throughput alone would not prove correctness. |
| D. PostgreSQL | A proposed single authoritative database owns the same records. A transaction validates current evidence and fences, locks all applicable risk-domain rows and the account in deterministic order, then atomically writes exact liabilities, intent, proofs and outbox. | The trial adapter uses PostgreSQL transaction isolation and exact NUMERIC with limited SQL translation. Serialization or deadlock aborts are known failures only when commit is known not to have occurred. An uncertain COMMIT requires original identity lookup. Global controls, backup, privileges, schema migration and multi-host fencing remain unqualified. |
| E. Account-scoped lanes | A bounded set of logical account lanes coalesces evidence and prepares immutable projections. The authoritative store owns reservations and each applicable shared domain. The lane sends a prepared request to the existing priority writer for final checks and durable commit. | Account lanes are scheduling units, not authorities. Overlapping portfolios still serialize at the shared durable boundary. Global controls and protection preempt regular work at existing queue boundaries. A lane crash discards only rebuildable state; original identity reconciliation handles uncertain commits. The streaming/notified/incremental harnesses are bounded prototypes, not complete lane implementations. |

For any multi-domain design, build the connected constraint component before
choosing ownership. A deterministic global order for domain IDs followed by
account IDs must be specified and tested. Membership changes require a fenced
epoch, old and new domain coordination, and a recovery decision for an
interrupted transfer. The current registration contract pins membership. No
cross-store atomicity, emergency broadcast or transfer mechanism is established
by the current experiments.

```mermaid
flowchart LR
  A[Account lanes and immutable evidence] --> C[Constraint graph and domain mapping]
  C --> V[Canonical Guardian and risk validation]
  V --> T[Atomic domain reservation and outbox]
  K[Global and local protective controls] --> V
  T --> L[Original identity recovery]
```

## PostgreSQL prototype and operating requirements

The existing `scripts/trial_guardian_postgres.py` is the bounded disposable
prototype for the full synthetic Guardian path. It translates the tested SQL
surface, copies a SQLite fixture into separate schemas and checks recovery.
It is not an equivalent implementation of the current matched 25-cell harness.
An equivalent trial must adapt the current cell driver to the existing trial
adapter, preserve original signal and maintenance/protection schedules and
all eligibility flags, and capture each offer, proof, exact liability,
protective claim, unknown result and original-key recovery. It must distinguish
pre-COMMIT serialization/deadlock failures from ambiguous COMMIT outcomes.
No new adapter or dependency is installed by this study.

The earlier trial's explicitly recorded requirements were PostgreSQL 18.7
Windows x64, a 389,515,503-byte vendor archive, 151,017,063 extracted bytes,
Psycopg 3.3.10 with the Python 3.14 binary adapter, and a disposable local
cluster configured with 32 MiB shared buffers, 32 connections, bounded waits,
`fsync`, synchronous commit and full-page writes. The previous full trial's
single recovery snapshot measured about 82.6 MiB across seven server processes
with possible shared-page double counting. This is not a sizing estimate.
The 16 GB host also needs measured headroom for the Python process, database
cache, WAL, maintenance and historical workloads.

At inspection, `postgres`, `pg_ctl` and `psql` were absent from PATH and
no server binaries were found under the checked project foundation directories.
The old report identifies a historical extracted location but the present
session has not verified a usable complete binary and driver environment.
Installing or downloading a server or driver requires owner approval. Before
any comparison, identify the approved binary and driver by hash, use the
existing isolated trial environment and disposable copied synthetic stores,
verify clean shutdown, and preserve cluster settings, logs and backups.

Operational cost for PostgreSQL includes a managed server lifecycle, access
roles, security updates, process and storage monitoring, WAL retention,
backup/restore and point-in-time recovery rehearsals. SQLite requires file,
journal/WAL, backup and disk monitoring in the existing process. Domain stores
add per-store lifecycle, migration and consistency operations. Account lanes
add bounded memory, coordination and recovery complexity. No credible
cost or memory difference has been measured on an equivalent workload.

## Migration, rollback and qualification

Any store migration needs a versioned decision and separate approval. Quiesce
new admissions, drain or reconcile unknown originals, capture a consistent
source snapshot and append-only event position, copy to an isolated target,
compare all records, proofs, exact liabilities, holds and fences, then replay
the event suffix. Rehearse crash points and backup restore before considering
cutover. Rollback must quiesce the target, reconcile every uncertain request
and external effect by original identity, and reconcile divergent durable
state before re-enabling the previous store. Restoring an old snapshot alone
can duplicate an already committed effect.

For each candidate run correctness first at 1, 5 and 10 accounts, including
independent, shared and overlapping domain constraints, protective priority,
stale and incomplete evidence, lost acknowledgement and crashes. Expand to
25, 50 and 100 only after the smaller cases preserve safety and demonstrate
capacity. Pin source, fixture, store settings, hardware and repetitions.
Use matched offers, timing, eligibility and all original denominators. Capture
admission, complete signal latency, protection, CPU/RAM/I/O, exact liabilities,
duplicate prevention and recovery. Controlled timing requires a new
owner-confirmed isolated window. Ten singleton samples are insufficient for
a robust tail estimate.

The current evidence supports continuing incremental and notified SQLite
research and a semantically equivalent WAL and PostgreSQL comparison. It does
not identify a winning architecture or establish that separate stores or
PostgreSQL remove the observed application and protection costs. No backend,
domain split or production authority change is approved by this report.

## 2026-12-21 disposable PostgreSQL Guardian correctness trial

The owner authorized an isolated installation and offline tests. Python
3.14.11 runs the unchanged project environment; Psycopg is loaded from a
separate trial target. PostgreSQL 18.7 reports loopback-only binding, fsync,
synchronous commit and full-page writes enabled. The archive and both wheels
matched the previously recorded SHA-256 values. The cluster is stopped after
each attempt. Source, paths, hashes, commands, resource observations and
cleanup instructions are in [the trial runbook](POSTGRES_GUARDIAN_TRIAL.md).

The existing trial adapter incorrectly replaced `value=value+1` in all
translated triggers, including the unrelated risk-generation update introduced
since P7.5. The first current-fixture admission therefore failed closed with
`unknown/reconcile_storage`; the server log identified a missing FROM-clause
entry. The trial adapter now restricts qualification to the admission-version
UPSERT. No canonical execution code changed.

Eleven opt-in synthetic tests passed, including a trigger translation regression: singleton and independent/shared account
admission, duplicate replay and SQLite exact-account/portfolio liability and sequential proof parity;
concurrent shared submission with per-original reconciliation; discarded
commit acknowledgement; immediate PostgreSQL server shutdown before and after
a commit; matched current-wave inputs; and protective work ahead of queued
regular work. The before-commit shutdown interrupts a synthetic SQL update,
not an in-flight Guardian admission. The after-commit test stops after a known
commit; the discarded-ack test independently injects acknowledgement loss.
These are bounded correctness cases, not physical power-loss proof or a
sustained starvation bound.

The current `benchmark_integrated_guardian.exercise` matched workload is now
connected to copied SQLite fixtures and migrated PostgreSQL schemas. One
non-isolated run exercised one independent, five independent and five shared
accounts, one wave each. Original offer, maintenance and protective digests and
eligibility flags matched between paired stores. Both backends produced the
same outcomes in each of these particular waves: respectively 0/1, 4/5 and 3/5
commits; both protections applied in each wave. Those low denominators and
uncontrolled schedules do not establish deterministic outcome parity or
latency performance. Original-key reconciliation and each backend's internal
liability checks passed. A separate pair of two-account tests produced matching
inputs and outcomes. Raw diagnostic outputs are
[standalone](postgres-matched-correctness-ef4fc6e.jsonl) and
[pytest](postgres-pytest-matched-ef4fc6e.jsonl).

The adapter remains a narrow research translation, not a PostgreSQL authority.
The diagnostic uses the same coordinated baseline writer on both backends,
not the five-arm incremental implementation; global SQLite writer semantics,
PostgreSQL SERIALIZABLE aborts, NUMERIC types and pool behavior differ. It does
not yet provide matched ten-account repetitions, actual Guardian-process
crashes around COMMIT, protection deadline qualification, complete data/proof
parity or server CPU/I/O time series. The present correctness runner must not
be labeled a controlled comparison. A reproducible controlled comparison still
requires those gaps closed, pinned clean source and fixture, calibrated server
telemetry, serial paired fresh stores and a separately confirmed isolated
window. No controlled timing was run. SQLite remains authoritative and all
Phase 7.7 gates remain open.

## Ten-account follow-up

Independent and shared ten-account matched synthetic probes, exact per-request
proof and liability audits, process-crash recovery and sampled client/server
resource counters are recorded in [the follow-up report](postgres-ten-account/REPORT.md).
These non-isolated observations do not establish performance qualification or
select a backend. The controlled runner still requires repeatability, telemetry
and checkpoint integration before an owner-confirmed timing window.

## Controlled runner follow-up

The later [serial comparison runner](postgres-runner-validation/REPORT.md) adds
matched 1/5/10 cohorts, alternating backend order, telemetry and resumable
attempts. Its tests and bounded non-isolated cells do not qualify performance.
A new owner-confirmed isolated window remains necessary.
