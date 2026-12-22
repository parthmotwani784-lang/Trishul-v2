# Phase 7.7 writer connection experiment

Draft only. The default still opens a fresh handle. In the non-isolated
single-wave fused benchmark, --reuse-writer opens one SQLite connection
on the priority writer thread. Only guarded admission work can borrow it.
Nested operations and protection retain their existing paths. The worker
checks the journal, synchronous mode, foreign keys, trusted schema and
transaction state before reuse. An exception or unfinished transaction
discards the handle. No batching or change to ordering, deadlines, transaction
boundaries, locked checks, durability settings or recovery semantics.

## Evidence

A direct Linux compatibility harness used the same setup as FUSED.md with
eight spawned readers, matched offset zero and four alternating pairs per
100-account shape. Each side used a fresh copy of the same seed. The local
driver selected the writer class directly. The optional CLI switch reproduces
that selection on a pinned checkout. The process environment was unisolated.

| Median in ms | Fresh independent | Reuse independent | Fresh shared | Reuse shared |
| --- | ---: | ---: | ---: | ---: |
| Complete signal | 1515.45 | 1260.91 | 3015.02 | 2749.58 |
| After offer preparation | 950.51 | 583.00 | 2308.88 | 2177.86 |
| Sum of recorded write holds | 509.14 | 318.10 | 678.70 | 598.64 |

Reuse finished sooner in three of four independent pairs and two of four
shared pairs. All 1,600 offers committed and replayed after reopen. All
32 protective requests applied once and reconciled without recorded misses.
Liability checks passed. No 500 ms result or general performance claim.
writer-reuse.jsonl retains all rows. Times are ns. elapsed includes build.
setup and warm precede the signal. prep sums readiness work across offers
and may overlap. writes sums measured write holds including protection
when sampled. These measurements are not additive.

A separate 1,000-wave singleton repeat of 76765f3 without reuse measured
13.305 ms offer p95 and 41.413 ms complete-signal p95 with 1,000 replays.
Both singleton samples are unpinned.

## Additional local trials outside the branch implementation

Query-only reader reuse did not resolve the build cost. An exploratory
shared projection using expected preceding liabilities lost most plans
when maintenance advanced the portfolio. A single refresh after invalidation
reused 89, 92 and 98 plans in three trials. Elapsed time was 2617, 1818
and 1889 ms. This remains unsuitable for adoption. It assumes a specific
liability pattern and requires a separate review of portfolio transitions.

The first two proof sets matched a reference with maintenance after two
reservations. The third matched a reconstruction with three earlier
reservations. The reconstruction combined the corresponding prefix of
pre-publication rows with the post-publication suffix and compared the
entire sorted proof table digest. Three additional shadow checks compared
authorization objects and canonical proof bytes against a fresh evaluation
in the same locked transaction. All 300 matched. These bounded diagnostics
do not establish safety across schedules. No prospective liability or
version rebinding is used by the committed writer experiment.
