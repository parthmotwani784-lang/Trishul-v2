# Phase 7.6 offline performance evidence

## Host, provenance, and workload

The matched baseline uses Git commit
`4cd6d857312717b0883cf88e9f8fc61715d57c42`. The candidate uses
the code and test tree `d1abc5e0b207c4e3ff5a8c0197772a382ffc9c5e`
before adding this delivery documentation. Python 3.14.11 with the
standard GIL, uv 0.13.14 and SQLite 3.55.0 ran on Windows 11 build
26300 with an Intel Core i5-9300H (4 physical, 8 logical cores).
Windows reported an SSD through the RAID storage interface and the
active Acer power plan. The plan and the host's other jobs remained
under owner control.

The baseline acceptance and the matched baseline benchmark ran in
sequence before the candidate benchmark. This worktree did not run
parallel builds, checkpoint recovery or other measurement jobs
during the original matched sample. Independent reconciliation
processes were active elsewhere on the machine. The measurements
include background host contention, so ratios compare the observed
runs and do not establish isolated-host or production service limits.

The benchmark copies each seeded SQLite store before a repetition.
It uses deterministic synthetic UTC evidence and the fixture clock
for authority, `perf_counter_ns` for intervals and
`process_time_ns` for process CPU. The signal window includes the
actual arrival barrier, candidate checks and writer wait. A cold
store setup, independent eligibility oracle and candidate refresh
done before offers are outside that window. Reported refresh
includes reading and constructing the complete account projection
from a warm store. Maintenance operations and their refresh compete
with the timed offers. The first wave of the first repetition per
cell is profiled. Profiling and the sampling thread add overhead.
Nearest-rank p95/p99 are descriptive. Parallel offers in the same
batch share a transaction and terminal timestamp.

The data include every outcome. Prospective eligibility means
the full compatibility oracle and current Guardian both cleared
before the offer. A legitimate Guardian veto after that check
is counted separately in the reasons. Prepared-state refusals
are charged conservatively against eligible completion. A complete
signal needs a durable success for every prospectively eligible
account. Measured throughput uses eligible commits over the logged
signal window and excludes separately reported preceding refresh.

## Admission and protection

| Matched cell | Path | Eligible commits | Complete signals | Signal p50 / p95 / p99 / max (ms) |
| --- | --- | ---: | ---: | ---: |
| Quiet single, normal manual | P7.5 direct | 48/48 | 48/48 | 38.934 / 48.901 / 60.222 / 60.222 |
| Quiet single, normal manual | Prepared direct | 48/48 | 48/48 | 25.023 / 36.110 / 62.340 / 62.340 |
| Shared 100, zero positions, manual burst with maintenance | P7.5 batch | 1188/1200 | 0/12 | 3667.584 / 5958.776 / 5958.776 / 5958.776 |
| Shared 100, zero positions, manual burst with maintenance | Prepared priority batch | 1142/1200 | 0/12 | 2544.476 / 4411.347 / 4411.347 / 4411.347 |

The shared candidate committed 95.17% of the prospective eligible
offers, with 12 Guardian evidence-change denials, 46 prepared-state
refusals (3.83% of offers), and zero uncertain outcomes. The refusal
window occurred while the shared portfolio was changing. The existing
baseline committed 99% with 12 Guardian denials. Candidate all-terminal
per-account p95 was 4,385.629 ms and successful p95 was 4,385.248 ms.
Baseline values were 5,914.069 and 5,914.562 ms. The raw data retain
individual offers, end times, nested profiler output and maintenance
outcomes for independent aggregation. Signal-only eligible throughput
was 24.887 commits/s for the shared baseline and 31.806 commits/s
for the prepared candidate. The 20-position independent cell
recorded 31.419 eligible commits/s within the signal windows.

Shared write-hold p95 fell from 2,037.853 to 731.978 ms. Writer queue
p95 was 5.452 ms, SQLite lock wait p95 was 0.390 ms, and commit p95
was 22.492 ms on the candidate. Separate 100-account refresh cost
p95 was 2,581.773 ms. Timed signal checks p95 were 3,611.309 ms.
Quiet single-account refresh p95 was 16.643 ms. The quiet single
p95 of 36.110 ms exceeded 20 ms before adding refresh.

In the first profiled shared wave, cumulative canonicalization
was 1.992 s in the baseline and 1.219 s on the candidate caller.
Candidate signal preparation took 2.411 s cumulative and included
0.834 s in the exact integrated checker. Profiled integrated
authorization on the baseline caller took 0.461 s. The candidate
writer uses a separate thread, which has its own SQL and operation
timing. Its cumulative authorization calls are not represented by
the caller's Python profile. Aggregate candidate maintenance p95
was 380.697 ms including refresh. Checkpoint, exposure evidence,
Guardian/quote evidence, and post-observation refresh p95 were
190.538, 52.062, 74.370, and 72.659 ms respectively. These phases
sample different denominators. Peak sampled shared candidate
resident memory was 117,878,784 bytes and the SQLite file peaked
at 9,424,896 bytes.

The independent automatic/news zero-position sweep used three
repetitions of three simultaneous waves per size.

| Accounts | Eligible commits/offers | Signal p95 (ms) |
| ---: | ---: | ---: |
| 5 | 36/45 | 255.099 |
| 8 | 63/72 | 364.029 |
| 10 | 81/90 | 457.999 |
| 25 | 216/225 | 901.998 |
| 32 | 279/288 | 1254.535 |
| 50 | 441/450 | 1452.323 |

In this sweep the last account was offered while new evidence
was being published. There were 51 Guardian evidence-change
denials and three preparation refusals. Every wave completed
with an explicit outcome for every account.

The independent hybrid/news cell ran 100 simultaneous offers and
20 positions per account for 12 waves, with a real prepared atomic
batch and a fake protective action in the first wave of each
repetition. There were 1,200 offers and 1,185 prospectively eligible
offers. The candidate committed 1,179, completed six signals,
and reported zero uncertain admissions. Signal p95 was 4,786.231 ms.
Protective offers were released when the regular batch entered its
writer operation. All three claims applied one fake effect and all
three reconciled.

| Repetition | Protective queue (ms) | Offer to durable claim (ms) | Offer to fake effect (ms) | Reconciliation operation (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 808.387 | 837.453 | 851.404 | 79.985 |
| 2 | 649.930 | 680.823 | 696.115 | 75.544 |
| 3 | 578.458 | 606.919 | 619.568 | 86.486 |

All three claims missed the illustrative 500 ms limit. Claims wait
behind the current batch even with spare protective queue capacity.
The probe used one protective request per repetition. It does not
measure sustained protective saturation or a starvation bound.
A continuous backlog of protective work can cause regular requests
to expire in the queue. During the large-batch trial, checkpoint,
exposure and Guardian updates committed as reported. Nine of 12
post-maintenance ready-state refreshes refused preparation in this
cell. The fixture clock advances after protection, while the
maintenance feed reuses its prior as-of timestamp. The subsequent
timing and availability include that evidence mismatch.

The shared five-account, 100-position stress probe offered 45
admissions over nine waves. Fifteen cleared the prospective
eligibility oracle. All 45 offers returned explicit refusals
during the shared evidence and protection race, so its 343.453 ms
all-terminal signal p95 represents denial latency. There were
14 preparation refusals, one changed-evidence denial, nine
account holds and 21 uncertain-portfolio denials. Its three
protected claims were durable within 160 ms and reconciled.
This cell establishes no successful admission latency for large books.

## Compute and runtime experiments

The kernel experiment passed exact Decimal parity for all 8,192
rows on each iteration. Each row clamps remaining cash to a
second budget, a ceiling, and zero. Arrow uses checked decimal128
subtraction and scale-preserving conversions. Both parallel paths
use four workers and four finite chunks.

| Path | First sample (ms) | Median subsequent sample (ms) |
| --- | ---: | ---: |
| Serial Decimal | 14.062 | 10.786 |
| Threads | 36.347 | 19.616 |
| Spawned processes | 1315.168 | 134.805 |
| PyArrow decimal128 | 533.997 | 126.103 |

The four input chunks total 585,172 serialized bytes and the
output list serializes to 111,285 bytes. The decimal128 input
payload uses 524,288 bytes before allocator and Python overhead.
The first process sample includes worker startup, transport,
computation and return. Later process samples still include
transport. Worker failure propagates to the caller and every
completed result must equal the serial oracle. The recorded CPU
times describe the parent process. This run did not collect child
RSS or separate IPC wall time. For this workload, serial execution
was fastest. The result does not establish a speed ranking for
the full risk evaluator.

The existing approved wheel bundle carries GIL-enabled binary
artifacts. PyPI's release metadata for `duckdb==2.0.1` had no
non-yanked `cp314t` Windows AMD64 or manylinux x86_64 wheel.
PyArrow 26.0.1, pydantic-core 2.50.5, mypy 2.4.1 and librt 0.17.0
had matching release files. An integrated free-threaded trial
requires compatible extensions throughout the pinned environment,
so the experimental interpreter and dependencies were not installed.
The compute experiment recorded the interpreter's actual GIL status. [Python free-threading support](https://docs.python.org/3.14/howto/free-threading-python.html) [Python extension ABI requirements](https://docs.python.org/3.14/howto/free-threading-extensions.html) [DuckDB release files](https://pypi.org/project/duckdb/2.0.1/#files) [Arrow compute functions](https://arrow.apache.org/docs/python/api/compute.html)

Native candidates should be evaluated only after a narrower profile
separates exact structural validation and storage I/O from arithmetic.
A vectorized cash subtraction cannot replace strategy or news
evaluation, session checks, or durable writes.

## Reproducing the workloads

Use the authorized revision and its locked environment. Run profile
and unprofiled samples separately, and record whether the host
has independent concurrent work. The argument combinations used here
are below. Use the appropriate revision or prepared tree as `--revision`.

```text
python -I -B scripts/benchmark_integrated_guardian.py --revision <reference> --accounts 100 --positions 0 --shared --writer batch --repetitions 4 --waves 3 --profile
python -I -B scripts/benchmark_integrated_guardian.py --revision <reference> --accounts 1 --positions 0 --writer direct --traffic normal --repetitions 3 --waves 16 --quiet-evidence --profile
python -I -B scripts/benchmark_integrated_guardian.py --revision <prepared> --accounts 100 --positions 0 --shared --writer prepared-priority --repetitions 4 --waves 3 --profile
python -I -B scripts/benchmark_integrated_guardian.py --revision <prepared> --accounts 1 --positions 0 --writer prepared --traffic normal --repetitions 3 --waves 16 --quiet-evidence --profile
python -I -B scripts/benchmark_integrated_guardian.py --revision <prepared> --accounts 5 8 10 25 32 50 --positions 0 --writer prepared-priority --repetitions 3 --waves 3 --mode automatic --news --profile
python -I -B scripts/benchmark_integrated_guardian.py --revision <prepared> --accounts 100 --positions 20 --writer prepared-priority --repetitions 3 --waves 4 --mode hybrid --news --profile
python -I -B scripts/benchmark_integrated_guardian.py --revision <prepared> --accounts 5 --positions 100 --shared --writer prepared-priority --repetitions 3 --waves 3 --mode hybrid --news --profile
python -I -B scripts/benchmark_prepared_arithmetic.py --rows 8192
```

## Persistence, recovery, and coverage gaps

The current candidate replayed 50,003 synthetic equity events
through 49 batches at the 1,024-event limit, with four ledger
reopens. The rebuild took 324.995 s and the separate full oracle
took 6.389 s. The elapsed rebuild excludes initial fixture creation.
The exact outcomes matched and the reviewed rebuild preserved the
Guardian kill latch and required a reset.

The disposable loopback-only PostgreSQL 18.7 comparison repeated
the 1- and 5-account direct v6 fixture workloads with three
repetitions per shared/independent cell, maintenance and, where
applicable, protection. It used PostgreSQL's fsync, synchronous
commit, full-page writes and exact NUMERIC, with finite connection
and statement waits. The original SQLite and PostgreSQL fixture
adapters shared the same accepted transaction and risk APIs.
This experiment compares the existing direct protocol. It does
not port the strict prepared scheduler to PostgreSQL.

| Store/configuration | Eligible commits/offers | Known busy | Signal p95 (ms) |
| --- | ---: | ---: | ---: |
| SQLite v6 reference | 13/36 | 0 | 706.705 |
| PostgreSQL SERIALIZABLE, 8 leases | 5/36 | 16 | 512.144 |
| PostgreSQL READ COMMITTED, one serialized lease | 21/36 | 0 | 788.146 |

The shorter SERIALIZABLE latency includes quick known busy refusals.
The deliberately discarded commit acknowledgement returned unknown.
Lookup found the durable reservation and replay could not dispatch.
After a checkpoint the restart took 5,789.082 ms, and backup restore
retained the Guardian proof. The database and WAL directory were
65,590,975 and 50,331,648 bytes at inspection. This is a synthetic
restart with a pre-crash checkpoint.

The official EDB Windows archive (389,515,503 bytes) and two
Psycopg 3.3.10 wheels matched the SHA-256 pins in the
[P7.5 provenance record](../specifications/PHASE_07_5_INTEGRATED_PERFORMANCE.md).
The binary driver reported libpq 18.4. The official archive,
license notices, vendor security release and wheel license metadata
bound this temporary exercise. The standard 3.14.11 acceptance
interpreter ran the Python adapter. The trial cluster stopped and
the test database, driver target and downloaded artifact copies were
removed. The open backend decision still requires larger integrated
prepared workloads and recovery evidence beyond a checkpointed
local restart. [EDB artifact and checksum](https://www.enterprisedb.com/download-postgresql-binaries) [PostgreSQL release notes](https://www.postgresql.org/docs/release/18.7/) [Psycopg binary metadata](https://pypi.org/project/psycopg-binary/3.3.10/)

Only the quiet single and shared 100-account cells have a fresh
matched installed P7.5 run. The additional cells are candidate
coverage or the direct-protocol storage trial. The full factorial
matrix, sustained saturation and refresh rate, per-size 1,000-offer
samples, independently isolated host timing, and free-threaded
extension runs remain open. In the reported workloads no conservation
assertion failed and no executable replay was emitted. This evidence
does not cover authenticated real evidence, live operations or
physical power loss.

The measurements leave the P7.6 performance gate open. The delivery
remains an offline candidate for independent review. Review the
[raw observations](PHASE_07_6_HOT_PATH.jsonl) and
[implementation and rollback specification](../specifications/PHASE_07_6_HOT_PATH.md).
