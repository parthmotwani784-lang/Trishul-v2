# Phase 7.7 focused benchmark at 2e44fc6

**Result.** All 44 planned cells completed. Phase 7.7 remains open. The
uncontended singleton exceeded 20 ms p95 in every arm. No concurrent
arm reached 99% eligible admissions in any cohort. This run used at most ten
accounts. The complete 100-account signal target of 500 ms remains untested.

## Host and evidence

The benchmark started at 03:11:43 IST on 2026-12-20 and finished at
03:21:41 IST. Elapsed wall time was 9m 57.9s, including two pauses.
The three runner windows took 8m 15.7s combined. The 46 cell attempts took
8m 12.0s in aggregate. Execution was serial using the existing focused
runbook command and `--resume`, with the same manifest, source and fixture.

| Identity | Recorded value |
| --- | --- |
| Source and harness | Draft PR #28 at `2e44fc6895c65cc0887f7b86fbe9b74fe9bb19c5`. Runtime tree pinned to `dd23844cbd771d2708f196fd2c12f061f3ac1940` |
| Fixture | `e3514c79cfa668af520a775876745d43460fc594` |
| Runtime | Standard AMD64 CPython 3.14.11, GIL enabled, SQLite 3.55.0, DELETE/EXTRA |
| Runtime lock SHA-256 | `474d78cc31ef24773d83d8ad8c53033919221a1624859a4f5d730e35e8154c47` |
| Matrix runner SHA-256 | `84fdf1bbcc9ca69137a53c6ec0d1f6a0c40703da66106dc75680bdf9a3aeceae` |
| Host | Windows build 26300, Intel Core i5-9300H, 4 cores, 8 logical processors, 15.84 GiB visible RAM |
| Power | Acer scheme `0199527b-1010-421c-bdb8-3f8c82a87bc0` |
| Storage | 156.4 GiB available before and 156.2 GiB afterward on the benchmark volume |

After the initial probe, five idle samples showed 0–7% CPU, 7,811–7,822 MiB
available RAM, no paging and an empty physical disk queue. Process scans
found no active named HistData, simulator, Night Backtester, VISHNU or Hermes
worker. The 33 monitoring samples, including paused episodes, spanned
10–80% CPU, 7,760–8,704 MiB available RAM, 0–421 page inputs/s, zero page
outputs, 0–16.85 MB/s physical disk throughput and queue length 0–1.
Postflight recorded 15% CPU, 8,794 MiB available RAM, no paging, 0.39 MB/s
disk throughput and zero queue. Monitoring samples are point observations
and include benchmark CPU and I/O.

Cell 9 overlapped a VS Code/Defender spike. Cell 33 overlapped a Windows
Update spike. The runner paused at the next cell boundary each time. Quiet
samples preceded each resume. The raw archive keeps both contended attempts
and their original successful runner markers under diagnostic names. The
reported cells use their isolated replacements. No unrelated processes were
terminated. The archive also preserves the per-attempt outputs, original
plan, runner summary, host observations, and analysis scripts.

## Results and interpretation

Each entry shows **eligible commits / eligible offers**, then eligible
offer-to-durable-commit p95 in ms. Each cell had three repetitions, four waves
per repetition, and the original offer count in the detailed metrics.
Shadow rows show the authoritative baseline stream captured in that arm.

| Cohort and workload | Baseline | Scoped reuse | Shadow stream | Grouped, fitting cap | Strongest observed candidate |
| --- | --- | --- | --- | --- | --- |
| 1 independent, concurrent | 0/12, unavailable | 0/12, unavailable | 0/12, unavailable | 1/12, 92.3 | Grouped had the sole success. One sample is insufficient for a latency comparison. |
| 1 independent, uncontended | 12/12, 35.7 | 12/12, 34.5 | 12/12, 31.5 | 12/12, 50.6 | Scoped was the fastest experimental reservation path. Shadow used baseline authority. |
| 5 independent, concurrent | 48/60, 543.3 | 48/60, 424.5 | 48/60, 540.9 | 48/60, 532.8 | Scoped had the lowest admission p95. Grouped had the better protective tail. |
| 5 independent, uncontended | 60/60, 361.5 | 60/60, 151.6 | 60/60, 155.4 | 60/60, 179.0 | Scoped. |
| 5 shared, concurrent | 11/30, 701.7 | 11/30, 577.5 | 11/30, 763.7 | 4/30, 318.0 | Scoped preserved admission yield and reduced admission and protective p95. |
| 5 shared, uncontended | 60/60, 179.4 | 60/60, 288.9 | 60/60, 214.8 | 60/60, 135.9 | Grouped with cap five. |
| 10 independent, concurrent | 108/120, 1048.8 | 108/120, 914.0 | 108/120, 1144.7 | 108/120, 837.4 | Grouped with cap two had the lowest admission and protective p95. |
| 10 independent, uncontended | 120/120, 311.3 | 120/120, 290.6 | 120/120, 313.4 | 120/120, 326.5 | Scoped. |
| 10 shared, concurrent | 22/60, 1282.7 | 26/60, 1309.6 | 25/60, 1469.6 | 18/60, 776.4 | Scoped had the highest yield, with slower admission and protection than baseline. |
| 10 shared, uncontended | 120/120, 364.1 | 120/120, 377.4 | 120/120, 365.0 | 120/120, 485.8 | Baseline. |

The four shared cap-two controls retained 360 original offers and refused the
whole wave in every case. They are included in the metrics, with 270 eligible
offers and zero admissions. Their shorter protective delays were measured
while the shared cohort was unavailable for admission.

Across all cells, 2,241 of 3,336 offers committed, 1,042 were denied and 53
were busy. With the original eligibility predicate, 2,886 were eligible.
There were 241 complete durable waves out of 528. The only complete concurrent
wave was the grouped singleton's one success. Every other complete wave came
from an uncontended cell. Per-cell successful admission, all-offer terminal,
signal-to-commit and complete-wave latency are in [metrics.json](metrics.json).

### Protection and correctness

All 132 protective actions committed and reconciled in the fixture, with a
single fake effect per action and no observed claim over 500 ms. The largest
regression was the fitting ten-shared grouped arm. Protective claim p95/max
rose from 143.5 ms to 323.7 ms, protective queue p95 rose from 134.6 ms to
195.4 ms, and maximum measured writer hold rose from 42.9 ms to 148.0 ms.
Scoped claim p95 also increased in five independent accounts (173.7 to
215.6 ms) and ten shared accounts (143.5 to 167.0 ms). Grouping reduced the
protective tail in both independent multi-account concurrent cells. Each
concurrent cell offered six protective actions, so its nearest-rank p95 is
also the maximum. The focused cells do not establish a starvation bound.
The pinned focused harness has no explicit protective deadline-miss field.
Terminal protective outcomes and the separate 500 ms claim count are recorded.

All 44 cells passed exact account and portfolio liability checks after
reopen. Each repetition had unique original intent IDs. Reopen checks resolved
2,241 originals as replayed and 1,095 as absent, with no uncertain outcomes
in the matrix. The run exercises synthetic protective effects and reservation
reconciliation. New-risk dispatch and forced lost acknowledgement are covered
by deterministic fixture tests. The scoped arm recorded 545 reuse events and
two canonical fallbacks. The deterministic stale-cache and clock tests cover
publication regression and proof, expiry and liability parity.

The shadow replay recorded 46 same-effect comparisons and withheld the other
698 cases. Of those 46 original outcomes, 42 were denied and four were busy.
All shadow outputs remained observational and added no admissions.

### Pairing and measurement limits

Original intent identities, ordering and eligible counts matched within
each cohort and workload. All uncontended offer payload digests and all
first-wave payload digests matched baseline. In later concurrent waves,
151 payload digests from maintained accounts differed from the corresponding
baseline offers. The harness constructs those offers from the evidence
available after each preceding race. The observed differences therefore
combine the arm treatment and maintenance interleaving. The per-cell
metrics retain digest match counts, and the raw records retain the original
payload digests. These later offers cannot support a byte-identical paired
latency or causality claim.

Writer samples provide the traced writer-path SELECT and DML counts,
acquisition latency and commit occupancy. They exclude untraced reads and
writes, including preparation work outside the sampled writer path.
Serialization and digest counts are absent from the pinned matrix. The
earlier deterministic preparation probe measured 21→15 SELECTs, 16→13
canonical serializations and 11→8 record digests for one prepared context.
Those are separate deterministic counts. The matrix collected per-cell
process CPU, RAM, page faults and I/O, with physical disk and paging sampled
at the host. Shadow repetition resource totals include snapshot capture,
while shadow replay has its own timer.

## Next decision

Retain baseline semantics. Prioritize a focused concurrent fixture that
replays identical maintenance arrivals and verifies the exact offer payload
digest across arms, with instrumentation for any missing counters. Validate
scoped reuse first in the independent workload where yields matched and in
the shared workload where protection regressed. Keep fitting whole-cohort
grouping experimental while its shared protective tail and admission losses
remain unresolved. The 99% admission, 20 ms singleton p95, 500 ms
100-account signal and existing protection and recovery gates still apply.

[Per-cell metrics](metrics.json) · [Archive checksums](manifest.json) ·
[Raw evidence and reproduction files](raw-evidence.tar.gz)
