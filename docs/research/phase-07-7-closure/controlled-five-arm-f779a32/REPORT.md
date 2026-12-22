# Five-arm matched comparison at f779a32

The owner confirmed an isolated window. The 25 cells ran serially from
00:00:45 to 00:04:50 IST on 2026-12-21, in 245.95 seconds. Each cell used
ten fresh stores. Source and harness were f779a32e338e988caa1fe55e8767fb962491d95d,
fixture e3514c79cfa668af520a775876745d43460fc594, CPython 3.14.11 and SQLite
3.55.0 with DELETE/EXTRA. The lockfile SHA-256 was
474d78cc31ef24773d83d8ad8c53033919221a1624859a4f5d730e35e8154c47.

The cell hashes, original offer identities, admission digests, eligibility
flags and scheduled maintenance and protection input digests matched across
arms. Actual release and commit order can vary. All 1,550 offers were
prospectively eligible. Nearest-rank p95 for a singleton cell is the largest
of ten samples. Full p50, p95 and maximum values and every original outcome
are retained in summary.json and raw-evidence.zip.

| Cohort | Arm | Admitted | Complete waves | Successful offer-to-commit p95 ms | All-offer terminal p95 ms | Protective claim p95 ms | Attempts | Writer hold p95 ms | CPU seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 independent | baseline | 10/10 | 10/10 | 33.39 | 44.88 | — | — | 9.92 | 0.66 |
| 1 independent | scoped | 10/10 | 10/10 | 32.18 | 43.15 | — | — | 10.84 | 0.55 |
| 1 independent | streaming | 10/10 | 10/10 | 48.08 | 48.14 | — | 10 | 12.51 | 0.72 |
| 1 independent | notified | 10/10 | 10/10 | 44.00 | 44.05 | — | 10 | 10.37 | 0.67 |
| 1 independent | incremental | 10/10 | 10/10 | 76.07 | 76.13 | — | 10 | 15.82 | 0.86 |
| 5 independent | baseline | 40/50 | 0/10 | 214.96 | 274.78 | 53.50 | — | 12.98 | 5.22 |
| 5 independent | scoped | 40/50 | 0/10 | 196.69 | 226.69 | 47.08 | — | 10.34 | 4.50 |
| 5 independent | streaming | 50/50 | 10/10 | 293.70 | 293.75 | 75.59 | 159 | 25.51 | 6.75 |
| 5 independent | notified | 50/50 | 10/10 | 313.70 | 313.75 | 84.56 | 79 | 27.49 | 6.59 |
| 5 independent | incremental | 50/50 | 10/10 | 306.91 | 306.97 | 66.24 | 82 | 24.08 | 6.73 |
| 5 shared | baseline | 30/50 | 0/10 | 235.21 | 269.01 | 55.09 | — | 10.82 | 4.84 |
| 5 shared | scoped | 30/50 | 0/10 | 269.24 | 306.62 | 70.55 | — | 11.85 | 4.97 |
| 5 shared | streaming | 50/50 | 10/10 | 433.81 | 433.86 | 98.04 | 290 | 27.90 | 7.84 |
| 5 shared | notified | 49/50 | 9/10 | 420.22 | 420.26 | 68.21 | 195 | 23.43 | 8.88 |
| 5 shared | incremental | 50/50 | 10/10 | 401.11 | 401.15 | 73.01 | 152 | 26.35 | 8.55 |
| 10 independent | baseline | 90/100 | 0/10 | 336.16 | 364.26 | 44.44 | — | 10.74 | 7.05 |
| 10 independent | scoped | 90/100 | 0/10 | 391.98 | 434.65 | 52.36 | — | 11.53 | 7.48 |
| 10 independent | streaming | 100/100 | 10/10 | 499.53 | 499.57 | 120.54 | 633 | 35.94 | 13.58 |
| 10 independent | notified | 100/100 | 10/10 | 473.34 | 473.39 | 83.83 | 141 | 34.34 | 12.34 |
| 10 independent | incremental | 100/100 | 10/10 | 469.48 | 469.53 | 84.67 | 143 | 28.25 | 12.38 |
| 10 shared | baseline | 80/100 | 0/10 | 414.16 | 421.10 | 47.63 | — | 10.63 | 7.42 |
| 10 shared | scoped | 80/100 | 0/10 | 404.20 | 412.14 | 46.05 | — | 10.79 | 7.77 |
| 10 shared | streaming | 98/100 | 8/10 | 819.05 | 817.47 | 120.39 | 1247 | 36.64 | 17.95 |
| 10 shared | notified | 99/100 | 9/10 | 752.08 | 744.25 | 96.51 | 352 | 37.50 | 17.72 |
| 10 shared | incremental | 98/100 | 8/10 | 656.50 | 651.24 | 88.67 | 248 | 30.19 | 16.56 |

Each concurrent reference cell recorded ten Guardian evidence-change denials.
Each shared reference cell also recorded ten reconciliation-pending results.
The three experimental arms retained one such result in five-shared notified,
two in ten-shared streaming, one in ten-shared notified and two in ten-shared
incremental. All 400 synthetic protective actions applied once and reconciled,
with zero recorded writer, fixture or arrival deadline misses. All 1,424
committed originals replayed after reopening and all 126 noncommitted originals
were absent. Every cell checked exact account and portfolio liability after
reopening. This run did not inject process crashes or lost acknowledgements.

The experimental arms improved the observed concurrent admission rates over
the reference arms at a cost of longer offer-to-commit and protective-claim
latencies. Incremental has the best observed successful-offer p95 in three of
four concurrent cohorts and lower ten-shared protective p95 than streaming and
notified, but it admitted 98/100 ten-shared offers against 99/100 for notified.
Notified has the highest observed ten-shared admission and complete-wave rate.
Neither is an unqualified overall winner across admission and protection. The
tradeoff requires further matched repetitions and review. No architecture is
qualified for production selection.

The host recorded 9–47% CPU, 7,485–7,746 MiB available RAM, no page-outs,
0–128 page-ins/s, disk throughput up to 13.9 MB/s and disk queue up to 3.
Hermes remained resident and accumulated 8.91 CPU seconds during the run.
Its contribution is unknown and limits claims of complete host isolation.

The 20 ms singleton p95 target failed in all arms. The full 100-account signal,
sustained protective starvation, physical durability and overall Phase 7.7
gates remain open.
