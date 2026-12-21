# Phase 7.7 eligibility and record preparation

Offline experiment only. The production writer, safety checks, published targets
and fixture schedule are unchanged. SQLite remains authoritative.

The manual synthetic eligibility pass already obtains an integrated authorization.
Reuse only at the same simulated instant, for the exact admission and matching
state. The first pending member per portfolio may consume the plan once.
Automatic policy, changed inputs and missing plans use normal preparation.
The writer still checks membership and versions under lock, applies Guardian,
checks exact exposure and expiry and commits each reservation separately.
No retry after an ambiguous commit. The encoded variant uses PreparedRecords
from the validated admission. A replacement authority with active encoded
records aborts the transaction. The reader pool is trusted local test code.
The parent checks account, admission and encoded bytes, and owns all writes.
Child resource use is excluded from process totals.

## What was observed

These were unisolated Linux development runs using CPython 3.12.16, Pydantic
2.13.4, postponed annotations and an exception-syntax compatibility loader.
The direct harness called seed and exercise on fresh file copies, with manual
policy, zero initial positions, burst traffic, DELETE/EXTRA and one wave.
It checked liabilities on reopen and reconciled the original requests.
The pinned CLI retains its separate environment checks. Host load varied.
No comparison below establishes controlled performance or physical durability.

Nearest-rank milliseconds from fused-observations.csv, one row per wave.
Offer time starts after candidate construction and eligibility. Complete signal
includes both. Warm state and reader startup are separately recorded.

| Singleton run | Count | Offer p50 | Offer p95 | Complete signal p95 |
| --- | ---: | ---: | ---: | ---: |
| Alternating guarded | 1000 | 27.77 | 67.62 | 108.62 |
| Alternating reuse | 1000 | 14.70 | 40.51 | 84.30 |
| Encoded standalone | 1000 | 7.86 | 19.01 | 55.43 |

The paired run alternated order every pair. Reuse is the preparation design
at 356da7e. The encoded trial also replaced per-offer mock wrappers with
context-local counters. It ran separately. Do not infer a paired speedup.
The encoded write hold p95 was 10.01 ms including commit, with COMMIT alone
at 0.29 ms. One diagnostic crossed 20 ms. Repeatability is unverified.

The pilot measured reuse alone. In the gc series, collecting generation zero
before the wave gave 24.17 ms versus 26.71 ms p95 for ordinary collection
(250 trials each). No GC change adopted. Separate exploratory variants using
writer connection reuse, WAL, encoding with connection reuse or lighter
instrumentation alone missed 20 ms. Those probes are outside the CSV.

For concurrent runs, matched offset zero scheduled maintenance and protection.
Ten waves each for 1 independent, 5 and 10 independent and shared yielded
310/310 committed and replayed, with 100/100 protections applied once and
reconciled without observed deadline misses per version. This is finite coverage.

| 100 accounts | Readers | Build and eligibility ms | Complete signal ms |
| --- | ---: | ---: | ---: |
| Independent reuse | 8 | 2026.55 | 4717.56 |
| Shared reuse | 8 | 913.62 | 5388.22 |
| Independent encoded | 8 | 1032.25 | 2755.71 |
| Shared encoded | 8 | 934.07 | 4689.54 |

One spawned wave per row. All committed and replayed. The fork rows are
earlier Linux-only pilots with three alternating pairs per layout, serial
versus eight readers. They bypassed portable process startup. No 100-account
wave met 500 ms. Only the first shared plan was reused because each commit
advances shared liability. Even after subtracting the entire build interval,
the encoded runs took 1723 and 3755 ms. Both stages need further work.

## Reproduction on the pinned checkout

Use scripts/benchmark_p77_cell.py with the existing source and fixture roots
and their exact revisions. Set --phase p77 --arm fused --journal delete
--portfolio independent --traffic burst --positions 0 --waves 1
--fixture-timing coherent. For singleton add --accounts 1 --uncontended
--repetitions 1000. For a diagnostic large wave use --accounts 100
--matched-offset-ms 0 --eligibility-workers 8 --repetitions 1 and repeat
with --portfolio shared. Compare one reader on identical fixtures.
Parallel readers are restricted to non-isolated diagnostics.
The CSV index is local to each series. Blank timing fields were not retained.
Do not promote before pinned isolation, sustained protection, recovery and
durability qualification.
