# Phase 7.7 isolated benchmark handoff

The owner reported that HistData and the Prop Firm Simulator are active and
declined an isolated window for this session. Controlled runs remain deferred
until the owner explicitly confirms competing workloads have stopped and
provides the start time in IST. No background process should be interrupted
without authorization.

Use the existing locked standard CPython 3.14.11 environment and clean detached
read-only source and fixture checkouts. Pin the accepted comparator at
`eb60f493d304a03419e8dfd3364adc8162a50f59`, the reviewed runtime at `baa6731`,
the common harness that includes `--uncontended`, and the fixture at
`e3514c79cfa668af520a775876745d43460fc594`. Record exact SHAs, harness and fixture
hashes, dependency lock hash, Python, SQLite, Windows build, power plan, CPU,
RAM and storage. Stop the measurement if isolation is lost and retain affected
runs with a diagnostic label.

Sample CPU, available RAM, paging in/out and physical disk throughput and
queue before workload, between arms and afterward. On Windows use the existing
`Win32_PerfFormattedData_PerfOS_Processor`, `Win32_PerfFormattedData_PerfOS_Memory`
and `Win32_PerfFormattedData_PerfDisk_PhysicalDisk` counters. Record samples
and timestamps together with the confirmations that HistData, the simulator,
Night Backtester and VISHNU or other heavy research are idle. The previous
33–38% CPU, roughly 5.8 GiB available RAM, substantial paging and 112–178 MB/s
disk activity show why an isolated run is still needed.

For each source/fixture pair run these cohorts in alternating source order
with one cell at a time. Each cell uses four waves in three fresh stores,
manual policy, primary positions zero, and DELETE/EXTRA as the reference
storage mode.

| Accounts | Portfolio | Traffic |
| ---: | --- | --- |
| 1 | independent | normal |
| 5 | independent | burst |
| 5 | shared | burst |
| 10 | independent | burst |
| 10 | shared | burst |

```powershell
rtk proxy $python -I -B scripts/benchmark_p77_cell.py `
  --source-root $source --fixture-root $fixture --revision $revision `
  --phase p77 --accounts $n --positions 0 --portfolio $portfolio --traffic $traffic `
  --journal delete --waves 4 --repetitions 3 --label controlled --fixture-timing coherent
```

Run a separate cell with `--uncontended` for each matched configuration. This
removes fixture maintenance and protective activity. The singleton uses one
regular admission and can measure actual uncontended admission when the host
is idle. Larger bursts still contain intentional offered work inside the
cohort. The normal maintenance arm retains original in-flight races and
concurrent protection. Retain the original timing control as a distinct arm
where needed for historical comparison.

Record original offer and signal times, offer eligibility, durable commit and
terminal status for every offer. Preserve the eligibility predicate and all
original denominators, including delayed, refused and expired offers. Report
successful offer-to-commit latency and all-offer terminal latency separately.
A complete signal requires all original offers to commit. Track actual
writer occupancy, acquisition, queue residence, protection and restart
outcomes. Keep all raw cells even when a gate fails. Interpret the singleton
p95 with the sample count and keep it unavailable when there are zero eligible
commits.

The thresholds remain 99% eligible admissions, 20 ms single-account p95 and
500 ms complete 100-account signal. The focused matrix cannot establish the
100-account target or an uninterrupted protective starvation bound. The owner
must review the focused evidence before expanding account counts or permitting
any change to the authority contract.
