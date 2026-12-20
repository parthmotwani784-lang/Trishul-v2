# Controlled streaming comparison at 2a54f9c

The archive retains a preliminary report with an arithmetic error in aggregate totals. The per-cell records and summary support the corrected totals below, 809 admitted and 121 noncommitted of 930 eligible.

The owner confirmed an isolated window. Fifteen serial cells ran from 18:26:07
to 18:28:32 IST on 2026-12-20, a total of 145.05 seconds. Each cell used ten
fresh stores. Source and harness were 2a54f9c83787ad0e0e1d1aea0e50d5b06ab50927,
the fixture was e3514c79cfa668af520a775876745d43460fc594, CPython was
3.14.11 and SQLite was 3.55.0. The reference used DELETE/EXTRA. The paired
original offer identities, payload digests, eligibility and scheduled
maintenance and protection inputs matched across arms.

| Cohort | Arm | Eligible admitted | Complete waves | Successful offer-to-commit p50 / p95 / max ms | All-offer terminal p50 / p95 / max ms | Protective claim p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 independent | baseline | 10/10 | 10/10 | 25.87 / 35.52 / 35.52 | 34.94 / 46.46 / 46.46 | none |
| 1 independent | scoped | 10/10 | 10/10 | 25.28 / 35.55 / 35.55 | 34.13 / 46.44 / 46.44 | none |
| 1 independent | streaming | 10/10 | 10/10 | 34.95 / 42.31 / 42.31 | 35.00 / 42.37 / 42.37 | none |
| 5 independent | baseline | 40/50 | 0/10 | 123.91 / 213.46 / 268.71 | 153.61 / 250.23 / 349.24 | 49.50 |
| 5 independent | scoped | 40/50 | 0/10 | 129.97 / 209.96 / 232.98 | 166.96 / 241.10 / 274.52 | 54.36 |
| 5 independent | streaming | 50/50 | 10/10 | 247.36 / 305.08 / 345.01 | 247.41 / 305.13 / 345.04 | 79.65 |
| 5 shared | baseline | 30/50 | 0/10 | 159.77 / 286.27 / 315.98 | 183.76 / 323.82 / 344.64 | 62.30 |
| 5 shared | scoped | 30/50 | 0/10 | 151.44 / 229.87 / 232.00 | 159.69 / 256.72 / 272.87 | 50.52 |
| 5 shared | streaming | 50/50 | 10/10 | 300.41 / 374.61 / 405.25 | 300.45 / 374.65 / 405.31 | 82.18 |
| 10 independent | baseline | 90/100 | 0/10 | 221.75 / 343.06 / 396.57 | 246.89 / 373.84 / 426.14 | 45.99 |
| 10 independent | scoped | 90/100 | 0/10 | 214.87 / 343.99 / 381.20 | 245.39 / 380.45 / 416.65 | 49.37 |
| 10 independent | streaming | 100/100 | 10/10 | 411.67 / 502.26 / 578.53 | 411.78 / 502.30 / 578.59 | 119.44 |
| 10 shared | baseline | 80/100 | 0/10 | 267.30 / 418.36 / 460.52 | 275.59 / 421.23 / 470.13 | 47.20 |
| 10 shared | scoped | 80/100 | 0/10 | 257.00 / 411.18 / 444.24 | 266.16 / 417.62 / 453.17 | 51.82 |
| 10 shared | streaming | 99/100 | 9/10 | 523.74 / 819.47 / 1126.19 | 522.84 / 767.00 / 1126.26 | 114.75 |

Nearest-rank p95 of ten singleton offers equals the maximum. The original
eligible denominator includes all refusals. All 930 offered signals were
prospectively eligible. Streaming produced 299 of 300 concurrent admissions,
with one reconciliation-pending outcome in ten shared accounts. Baseline and
scoped each produced 240 of 300 concurrent admissions. Each baseline and
scoped concurrent cell had ten Guardian evidence-change denials; shared cells
had ten additional reconciliation-pending outcomes.

All 240 synthetic protective actions applied exactly once and reconciled. No
recorded writer, fixture or arrival deadline miss occurred. Claim p95 rose in
all concurrent streaming cells against baseline, notably 45.99 to 119.44 ms
for ten independent and 47.20 to 114.75 ms for ten shared accounts. These
limited samples do not prove sustained protective starvation bounds.

Across all cells exact account and portfolio liabilities and Guardian state
were verified after reopening. All 809 committed originals replayed and all
121 noncommitted originals were absent. No lost acknowledgement or process
crash was injected in this timing run.

Streaming consumed prepared plans in 50/50 five-independent, 49/50
five-shared, 100/100 ten-independent and 96/100 ten-shared offers. It refreshed
42 and 94 plans before submission in the five- and ten-shared cohorts. The
final preflight refresh overwrites the initial submission-delay record for
those offers, so the remaining delay statistics are incomplete. Across ten
independent accounts, readiness attempts totaled 607 and preparation p95 was
383.46 ms. The streaming ten-independent offer-to-commit p95 was 502.26 ms,
compared with 343.06 ms baseline. Writer hold p95 was 36.53 versus 12.41 ms.
These measured costs and increased protective latency are evidence for
focusing subsequent diagnosis on preparation churn, writer occupancy and
contention. The data do not isolate a single causal bottleneck.

Host samples recorded 10–37% CPU, 7469–7575 MiB available RAM, zero page-outs,
0–139 page-ins per second, up to 13.1 MB/s disk throughput and queue 0–1.
A resident Hermes process accumulated 5.67 CPU seconds during the 145-second
run despite the owner reporting heavy workloads paused. This residual activity
limits claims of a fully uncontended host. The exact workload identity and
contribution were not established. The raw process and host samples are retained.

The singleton 20 ms p95 target failed in every arm. The 99% target was met
in these streaming cohorts, but the 100-account complete-signal target,
sustained protection and physical durability were not tested. Phase 7.7 stays
open. Do not activate this benchmark arm on the basis of these results.
