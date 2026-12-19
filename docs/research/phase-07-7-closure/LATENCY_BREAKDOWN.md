# Phase 7.7 diagnostic performance baseline

This is a non-isolated Windows run with CPython 3.14.11, locked dependencies and SQLite 3.55.0. The candidate is `6dfdb8c` and the accepted offline reference is `eb60f493`. The same current cell driver and consolidated fixtures `eb60f493` were used for both. The historical singleton used its original harness and fixture pins. Burst matrix runs used three stores and four waves per store, with segmented maintenance and two protective actions in the first wave. Maintenance work is time-driven, and counts can vary with the wave duration.

| Matched cohort | Eligible commits, reference → candidate | Terminal account p95, ms | Durable offer-to-commit p95, ms | Last terminal wave p95, ms |
| --- | ---: | ---: | ---: | ---: |
| 1 independent | 0/6 → 0/6 | 274.47 → 398.74 | — | 274.47 → 398.74 |
| 5 independent | 48/54 → 48/54 | 1687.32 → 1574.69 | 1314.82 → 1178.04 | 1937.87 → 1777.23 |
| 5 shared | 9/30 → 10/30 | 1636.79 → 1040.94 | 1596.01 → 1012.93 | 1976.14 → 1245.74 |
| 10 independent | 107/114 → 108/114 | 3565.91 → 1850.07 | 3306.35 → 1595.18 | 5203.01 → 2524.58 |
| 10 shared | 25/60 → 24/60 | 2384.72 → 2114.81 | 2904.67 → 2684.05 | 3026.07 → 2786.61 |

Nearest-rank p95. Terminal durations include every outcome. Durable timing uses committed rows. Both revisions recorded zero complete signals across the 60 waves each. Candidate eligible shared refusals were `exposure_unreconciled` (31), `reconciliation_pending` (13), and `guardian_evidence_changed` (12). The JSONL retains all other reasons and the eligible flags. These samples do not qualify a candidate improvement or any latency target.

Each revision's focused burst matrix recorded 30/30 synthetic protective actions with one fake adapter effect each, and 30/30 reconciled. The candidate's per-cell maximum protective queue residence ranged from 180.92 to 323.02 ms. Its per-cell maximum offer-to-claim ranged from 211.51 to 395.87 ms. The normal singleton records regular queue residence as well, with 0.16 ms p95 on the candidate. The coordinated burst telemetry retains account offer-to-terminal and durable commit timestamps, but does not expose the individual regular queue residence already available internally on each writer outcome. Wave time includes caller-side arrangement, earlier jobs and terminal refusals. The batch telemetry's empty SQL counters should not be interpreted as absence of writer work.

[Candidate singleton](diagnostic-1-independent.jsonl), [5 independent](diagnostic-5-independent.jsonl), [5 shared](diagnostic-5-shared.jsonl), [10 independent](diagnostic-10-independent.jsonl), [10 shared](diagnostic-10-shared.jsonl). [Reference singleton](diagnostic-reference-1-independent.jsonl), [5 independent](diagnostic-reference-5-independent.jsonl), [5 shared](diagnostic-reference-5-shared.jsonl), [10 independent](diagnostic-reference-10-independent.jsonl), [10 shared](diagnostic-reference-10-shared.jsonl).

## Successful singleton operation profile

Separate, instrumented stable-offer probe. Registration occurs before the timed operation. It recorded 154.36 ms end to end, 0.58 ms inside `BEGIN IMMEDIATE`, 45.35 ms from successful acquisition through commit and 7.24 ms in the SQLite COMMIT call. Five SQL BEGINs included one writer transaction. The trace also counted 91 SELECTs, 10 INSERTs, 15 UPDATEs and 18 changes as reported by SQLite. SQL trace callbacks count traced executions, which can include repeated statements due to triggers.

| Symbol | Calls | Inclusive wall time, ms | Self wall time, ms |
| --- | ---: | ---: | ---: |
| `_refresh` | 1 | 50.023 | 0.033 |
| `_prepare_account` | 1 | 41.022 | 0.404 |
| `_ready_current` | 2 | 17.625 | 0.244 |
| `_prepare_from_account` | 1 | 33.540 | 0.361 |
| `canonical_bytes` | 53 | 41.467 | 1.452 |
| `record_digest` | 27 | 33.850 | 0.498 |
| `integration_store.get` | 12 | 3.175 | 0.226 |
| `admission_guard` | 1 | 2.594 | 0.208 |
| `size_position` | 1 | 1.867 | 0.236 |
| `_reserve` | 1 | 57.160 | 0.087 |
| `_write` | 1 | 53.574 | 0.189 |
| `_commit` | 1 | 7.301 | 0.010 |

Inclusive time includes nested calls, for example `_prepare_account` within `_refresh` and serialization within digesting. Self time excludes profiled child calls. These times include profiling overhead and scheduler effects. They cannot be added across nested stages or read as recoverable savings. The process I/O delta for the profiled singleton was 208 read operations and 75 write operations, with 807,492 read bytes and 152,220 write bytes. The probes measured COMMIT and process I/O with DELETE/EXTRA. They did not isolate native flush count or duration. The local shell did not have the elevation for kernel File I/O tracing. Physical durability and native flush timing remain open.

## Transaction occupancy

| Five-account path | Writer transactions | Sum of writer hold, ms | Committed |
| --- | ---: | ---: | ---: |
| Independent portfolios, per account | 5 | 162.91 | 5/5 |
| Independent portfolios, prepared group | 1 | 177.16 | 5/5 |
| Shared portfolio, per account | 5 | 178.40 | 5/5 |
| Shared portfolio, prepared group | 1 | 248.20 | 5/5 |
| Shared portfolio, public API with requested max group size 2 | 1 | 252.29 | 5/5 |

Group occupancy is one uninterrupted SQLite write hold. The individual paths yield between the five writes. The probe durations start after group preparation except for the public API case, which includes preflight. Compare transaction structure and hold times here. An end-to-end scheduling comparison needs common front and back timing boundaries and protection under load.

[Raw profiles, SQL and storage counters](diagnostic-root-causes.json)
