# Scoped wakeups and incremental preparation

The benchmark notification now records separate account and portfolio
generations. Waiters compare both dependencies, and a publication wakes
the matching account and portfolio only after a committed result. Unrelated
notifications and spurious condition wakeups do not change the generation.
The 50 ms fallback remains for mutations outside the fixture notification
path, unknown acknowledgements and missed notifications. Wakeups are hints
and every attempt still reads current ledger evidence.
The publisher reads the account's portfolio after the fixture commit. A
concurrent membership move can leave the prior portfolio without a wakeup,
so the fallback remains required. Membership transitions have not been
qualified by this notification experiment.

The experimental incremental arm retains the previously prepared account
state and asks the existing canonical `_prepare_from_account` method to
recheck account, session, Guardian, expiry and portfolio versions. Its
existing peer-change path rebuilds current shared exposure and reruns risk
preparation. If this fails, the arm performs the full scoped refresh. The
priority writer still performs its canonical locked Guardian and risk checks.
This is a benchmark-only experiment with no production activation.

Ubuntu hosted acceptance at `537ae06` exposed a scheduler defect in the
mixed-portfolio capacity test. A shared account's unavailable refresh ran
synchronously in the coordinator and could consume the unrelated account's
deadline. The streaming scheduler now puts that refresh back on the existing
bounded preparation pool. A deterministic test blocks the shared refresh and
checks that the unrelated account commits before the refresh is released.
The affected result remains in the failed hosted run.

After the scheduler correction, a further [non-isolated five-arm diagnostic](async-refresh-diagnostic.jsonl)
ran two trials per arm and portfolio while local regression tests were active.
The independent admission counts were 8/10 for baseline and scoped, and
10/10 for streaming, notified and incremental. Shared counts were 6/10,
6/10, 10/10, 9/10 and 9/10 respectively. Independent streaming/notified/
incremental used 49/19/21 attempts and shared used 134/26/17. The shared
incremental arm recorded six incremental refreshes. Notified and incremental
each retained one shared busy result, so the refresh scheduling correction
does not explain or remove every admission difference. The raw records retain
all latency, CPU, writer, protection and recovery observations.

## Non-isolated diagnostic

The [five-arm diagnostic](scoped-wakeup-diagnostic.jsonl) contains two
five-account trials per arm and portfolio. It ran with a dirty worktree while
other regression work was active. It is not controlled timing evidence.
Original inputs and eligibility were retained. P95 equals the maximum with
these sample sizes.

| Cohort | Arm | Eligible commits | Complete waves | Preparation attempts | Incremental refreshes | Total wait ms | Offer terminal max ms | Protective claim max ms | Writer hold max ms | Process CPU ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Independent | baseline | 8/10 | 0/2 | — | — | — | 215.7 | 41.4 | 12.3 | 875 |
| Independent | scoped | 8/10 | 0/2 | — | — | — | 362.8 | 78.1 | 18.1 | 1703 |
| Independent | streaming | 10/10 | 2/2 | 66 | — | 105.9 | 682.0 | 179.4 | 76.9 | 3063 |
| Independent | notified | 10/10 | 2/2 | 14 | — | 113.8 | 518.1 | 185.5 | 75.5 | 2172 |
| Independent | incremental | 10/10 | 2/2 | 15 | 0 | 158.2 | 508.1 | 152.1 | 62.5 | 2609 |
| Shared | baseline | 6/10 | 0/2 | — | — | — | 455.9 | 87.6 | 23.8 | 2078 |
| Shared | scoped | 6/10 | 0/2 | — | — | — | 671.6 | 125.9 | 28.3 | 2609 |
| Shared | streaming | 10/10 | 2/2 | 132 | — | 203.4 | 741.7 | 131.3 | 61.2 | 3156 |
| Shared | notified | 9/10 | 1/2 | 27 | — | 154.5 | 843.7 | 135.1 | 104.8 | 2969 |
| Shared | incremental | 9/10 | 1/2 | 17 | 6 | 185.3 | 708.1 | 151.7 | 56.4 | 2781 |

The notified and incremental shared cells each retained one
reconciliation-pending result. The incremental path reduced recorded full
preparation attempts in this sample but did not preserve streaming admission
yield. Seven relevant notification wakeups were observed in the shared
notified cell and two in incremental. The maximum notification-to-thread
wakeup delays were 71.37 ms and 31.54 ms. No relevant wakeups were observed
in the independent notified or incremental trials, where the fallback
contributed to waiting. Wakeup is measured before the subsequent readiness
check and is not notification-to-admission latency.

The later [readiness-delay diagnostic](final-wakeup-diagnostic.jsonl) added
notification-to-ready measurement. It recorded one such sample, 104.12 ms
in the shared incremental arm. The remaining preparations saw no recorded
notification before readiness, so no other notification-to-ready values can
be inferred. This non-isolated run overlapped regression tests and does not
qualify timing.

The earlier [five-arm attempt](incremental-notification-diagnostic.jsonl),
[scoped notification attempt](scoped-notification-diagnostic.jsonl), and
[writer profile](incremental-writer-profile.jsonl) remain preserved. In the
single profiled shared trials, baseline, streaming and incremental recorded
1,273, 1,322 and 1,278 SELECT calls across sampled and outside-sampled
regions. They recorded 851, 918 and 878 canonical serialization calls.
Inclusive serialization times were 499.6, 514.1 and 445.0 ms summed across
threads. The profile overlaps nested calls and adds substantial observer
overhead. The three cells had different outcomes and were run during other
work, so these totals cannot isolate redundant work or justify moving any
canonical transaction check. Queue, acquisition, hold and commit measurements
are retained in the raw records. No protected transaction optimization is
proposed from these measurements.

Separate processes were terminated immediately before and immediately after
the SQLite commit for both streaming and notified arms. Fresh ledger reopen
found the original request absent before commit and replayed after commit,
with exact liabilities. A ten-action synthetic protective queue test ran
alongside an admission for both arms, reconciled all ten actions and checked
liabilities. This finite test is not a sustained starvation bound.

The experimental arm and fallback remain benchmark-only. The 99% admission,
20 ms singleton, 500 ms complete 100-account, sustained protection and
durability gates remain open. Compare original offer identities, all outcomes,
protective latencies and liabilities in a fresh isolated window only after
owner confirmation. The diagnostic regression in shared admission must
remain visible in any selection decision.

For a future serial 1/5/10-account comparison, use the command in
[READINESS_PROTOTYPE.md](READINESS_PROTOTYPE.md) with its arm list replaced by
`@('baseline','scoped','streaming','notified','incremental')`. Keep the
same ten repetitions, input identities and eligibility denominators, and
retain all attempts, telemetry, errors and checksums. Verify the paired
digests and maintenance release lag before reporting timing. Ten singleton
observations do not establish a robust tail. If any cell loses isolation,
preserve it and pause at a boundary. The controlled run requires the owner's
new isolated-window confirmation.
