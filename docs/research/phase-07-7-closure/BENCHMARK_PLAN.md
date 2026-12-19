# Phase 7.7 focused benchmark

Run on standard CPython 3.14.11 with the accepted locked dependency environment. The independent follow-up ran five matched cohorts against the accepted offline reference and the current candidate using `scripts/benchmark_p77_cell.py`.

| Accounts | Portfolio | Traffic | Fixture |
| --- | --- | --- | --- |
| 1 | Independent | Burst | Manual policy, zero primary positions, DELETE/EXTRA |
| 5 | Independent | Burst | Same |
| 5 | Shared | Burst | Same |
| 10 | Independent | Burst | Same |
| 10 | Shared | Burst | Same |

Each cell has three independent stores and four waves per store. The existing driver runs maintenance and retains both auxiliary protections on the first wave, receipt reconciliation, all submitted offers and terminal timing. The historical normal-traffic singleton was replayed separately using its original revisions and repeated on the current candidate. The explicit no-maintenance controls are in [the corrected root-cause driver](root_cause_experiments.py).

Use `--source-root`, `--fixture-root`, `--revision`, `--fixture-revision`, `--phase p77 --positions 0 --traffic burst --journal delete --waves 4 --repetitions 3`, plus `--accounts` and `--portfolio` from the table. Use the default non-isolated label unless the owner confirms an isolated window. Run cells serially. Keep HistData scans, Night Backtester, VISHNU and simulator activity outside the qualification window.

The prospective eligibility check precedes offer submission. Keep every eligible and ineligible terminal, including refusal, timeout and expired requests. Count complete signals only when the whole cohort commits with durable timestamps. Retain terminal wave timings for incomplete signals, protective queue and claim times, maintenance results, liability assertions and reopen evidence.

The targets remain at least 99% eligible admissions, single-account admission p95 at most 20 ms, a directly measured complete 100-account signal at most 500 ms, bounded protective starvation under continuous load, exact liability conservation, restart recovery, and zero duplicate or unauthorized executions. Proceed beyond the focused sizes only when the evidence and owner review justify it.

[Recorded measurements](LATENCY_BREAKDOWN.md)
