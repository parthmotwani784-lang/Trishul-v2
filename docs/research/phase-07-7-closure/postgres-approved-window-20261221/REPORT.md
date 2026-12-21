# SQLite and PostgreSQL matched comparison, 21 December 2026

This is a monitored **disturbed-host** comparison, not a strictly isolated
performance qualification or a backend-selection decision. The owner approved
the revised plan and window. SQLite remains authoritative and Phase 7.7 open.

The paired runner started at 22:47:30 IST and wrote its final summary at
23:04:42 IST, approximately 17 minutes 12 seconds. All 50 paired cells completed
serially, with ten repetitions of each cohort and alternating backend order.
The new directory retained fresh stores and every original offer and attempt.
Independent verification checked every file in all 50 integrity markers;
none failed. No incomplete attempt or stop was reported.

The [raw evidence archive](RAW_EVIDENCE.zip) contains all 457 selected files,
including original synthetic SQLite fixtures, per-cell results, database server
logs, both telemetry streams, integrity markers, classifications, summary,
source/fixture/environment manifest, host preflight and analysis script. Its
SHA-256 is `ef748d269b292c6c2991ba6eaad5337114cba440d722c498fbd3ab5b5294703b`;
the [file checksums](SHA256SUMS.txt) all verified against the archive. Full
disposable PostgreSQL cluster directories remain in the original ignored local
output; they are excluded from the archive because they may contain credentials.
The prior two attempts remain in the separate disturbance-evidence archive.

## Host and identities

Preflight at 22:46:27–22:47:14 IST sampled for 47 seconds. Available memory
was 7.785–8.002 GiB and free storage 128.291 GiB. CPU samples were mostly low,
with one 69% sample coincident with an erroneous process-inventory command;
the peak sampled paging was 30 page inputs/s and disk 3.778 MiB/s. Active VS
Code processes were recorded. The two persistent Python processes identified
were idle Headroom services. The owner reported heavy work paused; the sample
did not identify an active competing heavy worker. Windows Defender remained on.

All cluster setups, fixture setups, backend workload envelopes and offer
windows were classified disturbed. Of 100 backend audit intervals, 99 were
disturbed and one SQLite audit had no observed disturbance; none was
indeterminate. The conservative multi-second sample intervals overlapped short
workloads and included Defender and Windows Search activity. Classification is
observed activity, not proof of causation; lack of an observed disturbance
would not prove perfect isolation. Setup is not included in offer latency.

Across 407 host samples, CPU ranged 3–94%, available memory 7.60–8.27 GiB,
page inputs 0–51,835/s, physical disk 0–142.4 MiB/s and queue 0–7. The
documented unsafe-resource combination did not occur in consecutive samples.
These figures include benchmark I/O and ordinary background work.

The source was `e2ceee90237400b5c2731114b079626457ee0cf3`, fixture
`e3514c79cfa668af520a775876745d43460fc594`, Python 3.14.11, SQLite 3.55.0,
PostgreSQL 18.7 and Psycopg 3.3.10. `uv.lock` SHA-256 was
`474d78cc31ef24773d83d8ad8c53033919221a1624859a4f5d730e35e8154c47`.
The manifest records interpreter, driver and PostgreSQL binary hashes and
resource settings. PostgreSQL reported `fsync`, `synchronous_commit` and
`full_page_writes` on; trial transactions used SERIALIZABLE while the server
default was READ COMMITTED. SQLite used DELETE journal / EXTRA synchronous.
The server was localhost only. These settings and the experimental adapter do
not establish physical power-loss durability or equivalent behavior in all
possible schedules.

## Outcomes and latency

Each backend received all 310 eligible original offers: 240 committed (77.42%)
and 70 did not. The reasons, identical per original intent on both backends,
were ten `admission_predecessor_changed`, 40 `guardian_evidence_changed` and
20 `reconciliation_pending`. No wave admitted every offer: 0/50 per backend.
All matched-input checks passed, including captured original offers, eligibility,
maintenance and protective inputs. The 310 paired request status, reason,
recovery, proof and duplicate comparisons matched, as did all 50 account and
portfolio liability records. This run therefore had no differing backend
outcomes to investigate; the earlier differing diagnostic remains documented in
the revised plan and is not erased by this run.

All times below are milliseconds, nearest-rank p50/p95/max. Successful latency
is original offer to durable commit; terminal latency includes every offer,
including refusals. Singleton success latency is unavailable because no
singleton offer committed. Each row represents ten paired cells.

| Cohort | Backend | Admitted / eligible | Successful p50 / p95 / max | All-offer terminal p50 / p95 / max | Protection claim p95 |
|---|---|---:|---:|---:|---:|
| 1 independent | SQLite | 0/10 | — | 54.22 / 62.37 / 62.37 | 45.15 |
| 1 independent | PostgreSQL | 0/10 | — | 195.78 / 233.48 / 233.48 | 104.21 |
| 5 independent | SQLite | 40/50 | 175.74 / 262.57 / 356.64 | 218.78 / 302.04 / 408.54 | 69.70 |
| 5 independent | PostgreSQL | 40/50 | 328.09 / 482.25 / 513.06 | 382.91 / 555.28 / 589.15 | 118.77 |
| 5 shared | SQLite | 30/50 | 182.97 / 323.77 / 341.68 | 194.13 / 352.60 / 390.18 | 65.18 |
| 5 shared | PostgreSQL | 30/50 | 412.38 / 559.31 / 597.20 | 425.57 / 620.98 / 675.20 | 127.17 |
| 10 independent | SQLite | 90/100 | 286.86 / 513.62 / 559.87 | 321.76 / 551.29 / 617.22 | 62.13 |
| 10 independent | PostgreSQL | 90/100 | 475.19 / 746.86 / 825.46 | 522.40 / 794.02 / 884.78 | 121.47 |
| 10 shared | SQLite | 80/100 | 327.65 / 558.26 / 641.02 | 336.79 / 570.13 / 650.37 | 55.55 |
| 10 shared | PostgreSQL | 80/100 | 645.05 / 965.51 / 1080.63 | 659.40 / 974.72 / 1100.07 | 127.37 |

The observed PostgreSQL latency was higher in these disturbed, serialized
workloads. This does not identify the cause or establish universal backend
superiority. Individual offer records, p99, timings, maintenance schedules and
deadline outcomes remain in the archive.

## Protection, liability, recovery and resources

Each backend applied all 100 protective requests; no fixture, writer or arrival
deadline miss was reported. These finite probes do not establish sustained
protection or starvation safety. For each backend, 240 committed original
requests reconciled as `replayed` and 70 uncommitted requests as `absent`.
Account and portfolio reserved totals independently summed to 2,400 synthetic
units per backend, consistent with 240 reservations at ten units each; all
corresponding account and portfolio records matched. This is a synthetic
reconciliation, not physical crash or power-loss qualification.

Sampling across the full run observed client process CPU deltas of 206.08 seconds,
1,794.72 MiB read and 530.63 MiB written, with 93.76 MiB maximum working set
for one sampled client process. Server process deltas were 6.77 CPU seconds,
11.26 MiB read and 75.55 MiB written, with 48.78 MiB maximum working set for
one sampled server process. These are sums of observed deltas between samples,
not complete process lifetimes or backend-specific request costs; short-lived
processes and work between samples can be missed, and process I/O can be cached.
Memory peaks are per process, not simultaneous process-tree totals. Raw
per-process counters permit further review.

The uncontended singleton, complete 100-account signal, sustained-protection
and physical-durability gates remain unverified. The observed 77.42% aggregate
admission and 0/50 complete waves do not meet the original 99% admission goal.
The comparison is evidence for this specific matched concurrent workload only.
