# P7.7 prioritized controlled benchmark plan

This plan schedules evidence gathering; it does not change acceptance targets
or authorize execution. Await the owner's confirmation before starting the
isolated benchmarks, and verify migration is paused for each window. Never
stop it ourselves.
Use the approved standard Python 3.14.11 and locked dependencies, the P7.6
revision `e3514c79cfa668af520a775876745d43460fc594`, and the clean P7.7
revision approved for the run. Match source, fixtures, harness, host, power,
storage, workload and instrumentation; record their identities and any changes.
Record actual start and end times and isolation conditions for each window.

## Initial allocation and estimates

The estimates are planning estimates, not measured stage durations. They
extrapolate four non-isolated single-wave calibration cells, including setup,
from `../research/PHASE_07_7_MATRIX_PRELIMINARY.jsonl`; the candidate and
harness were then dirty. Position count, storage, policy, contention, warmup
and protection load were not independently calibrated. Actual time may exceed
the ranges. Reserve 30 minutes for setup, inspection and interruptions; do not
silently extend a window. Stage E is outside the initial budget.

| Stage | Planned estimate | Planning allocation | Priority |
| --- | ---: | ---: | --- |
| A: 1, 5, 10 accounts | 25–40 min | 35 min | First |
| B: 10, 25 realistic | 40–60 min | 50 min | Second |
| C: 50, 100 stress | 70–120 min | 95 min | After profiling decision |
| D: sustained protection | 25–40 min | 30 min | After profiling decision |
| Setup and review reserve | 30 min | 30 min | Across windows |
| Initial total | 190–290 min | 240 min | Target 4–5 hours, not guaranteed |
| E: remaining matrix | Roughly 35–100+ hours | Re-estimate after A–D | Later windows |

Stage E's wide estimate is not an additional measured runtime: the previous
40–100 hour estimate covered the full matrix, and initial cells may overlap.
Recalculate from completed raw timings and the exact outstanding manifest. If
the initial budget expires, stop cleanly and report the remaining cells.

## Explicit initial configurations

Each row below is one workload configuration, run on **both** revisions with
three independent copied-store repetitions and four waves per repetition,
alternating revision order. Account counts exclude the two additional
protective fixture accounts. Positions are per primary account. All cells run
continuous equity, exposure and Guardian maintenance and record limit hits.
Modes and journal configurations are the workload settings for both versions.

| Stage | Accounts | Positions | Portfolio | Traffic | Policy | SQLite |
| --- | ---: | ---: | --- | --- | --- | --- |
| A | 1 | 0 | independent | normal | manual | DELETE/EXTRA |
| A | 1 | 20 | shared | burst | hybrid | WAL/FULL |
| A | 5 | 20 | independent | normal | automatic | WAL/FULL |
| A | 5 | 20 | shared | burst | manual | DELETE/EXTRA |
| A | 10 | 20 | independent | burst | news | DELETE/EXTRA |
| A | 10 | 20 | shared | normal | hybrid | WAL/FULL |
| B | 10 | 20 | shared | burst | hybrid | DELETE/EXTRA |
| B | 10 | 20 | independent | normal | automatic | WAL/FULL |
| B | 25 | 20 | shared | burst | hybrid | WAL/FULL |
| B | 25 | 20 | independent | normal | automatic | DELETE/EXTRA |
| C | 50 | 100 | shared | burst | hybrid | DELETE/EXTRA |
| C | 50 | 100 | independent | burst | news | WAL/FULL |
| C | 100 | 100 | shared | burst | hybrid | WAL/FULL |
| C | 100 | 100 | independent | burst | manual | DELETE/EXTRA |

The table has 14 paired configurations, 28 phase cells, 84 copied-store
repetitions and 336 waves. Each 100-account phase cell offers
1,200 primary account observations. Other cells offer 12 times their primary
account count. Only 12 waves per cell means wave p95 and p99 are descriptive,
not reliable tail estimates; the account observations within a wave are
correlated, as can waves sharing a copied store. Do not pool heterogeneous configurations to manufacture sample
size. Selected representative cells still need at least 1,000 observations and
enough independent waves to assess tails under the existing task requirements.
Additional repetitions belong in later windows and are not waived.

Stage D schedules at least three independent repetitions of sustained,
concurrent synthetic Guardian protective actions plus queued regular work;
record offer, queue, durable claim, fake effect, reconciliation, misses,
regular progress and consecutive protective completions. Run matched P7.6
and P7.7 workloads where their reviewed APIs allow a like-for-like comparison;
record behavioral differences and failed/unknown actions. The existing
10-action probe covers P7.7 only and is non-isolated. A matched sustained
driver and a sufficiently long load-duration protocol must be prepared and
functionally tested before this stage; until then D cannot be claimed ready or
complete. The number and duration of actions needed for statistical power and
a wall-clock starvation conclusion are not yet established.

Stage E includes every remaining factorial configuration and the existing
longer tail cases. In particular, the initial stage table does not cover
8 or 32 accounts, most 0- and 100-position cases, every cross-product of
portfolio, traffic, policy and journal, or the full tail and storage recovery
matrix. Report the exact missing and incomplete manifest after every window.

## Controls, profiling and resumption

Before execution, implement and test a stage selector or equivalent manifest
for `scripts/run_p77_matrix.py`: the current runner always selects the whole
matrix. It must preserve the existing cell-level clean-source and lock checks,
alternating revision order, immutable plan and harness hashes, successful
completion markers and content-hash verification. Do not simulate resumption
by renaming or deleting partial attempts. Completed paired cells may be reused
only when their full workload and provenance match; retain individual raw
output and stderr for failed and interrupted attempts. Store results outside
both Git worktrees. Validate a stop/resume cycle before the first window.

Pause after A and B to inspect both revisions' raw eligibility denominators,
all outcomes, latency, throughput, skew, maintenance, protection, memory,
CPU, I/O and recovery. If a safety invariant fails, stop immediately. If a
representative result misses an existing acceptance target or shows a large
unexplained regression, pause the next stage and profile its dominant path
before spending the remaining budget. Record the comparison and profiler
overhead; do not change the workload or omit refusals to improve a result.
No numerical regression threshold is assumed before matched data exist.

Keep all offers, prospective eligible offers, vetoes, avoidable refusals,
unknown acknowledgements and complete-wave denominators. Report targets as
pass, fail or insufficient evidence, including the existing 99% eligible
commit, 1% contention, 20 ms single-account p95 and 500 ms 100-account p95
targets. The 500 ms protection-claim target remains illustrative. A 100-account
offer count alone is not 1,000 independent observations or proof of wave p95.
Preserve the recovery and financial safety requirements and the accepted
rollback path. No production backend selection, phase promotion or merge is
implied by this schedule.
