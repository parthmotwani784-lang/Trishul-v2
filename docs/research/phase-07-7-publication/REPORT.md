# Phase 7.7 complete portfolio publication experiment

The complete evidence path removed mixed publication windows in the matched
workload, but it reduced admission progress in both shared cohorts. Keep it
opt-in for offline investigation. The 100-account matrix and production
promotion remain gated.

## Implementation and safety

GuardianLedger.publish_complete_portfolio accepts evidence that is already
available for every account in one portfolio, at one common event time. The
experimental ceiling is ten accounts and four input records per account.
Membership is checked inside the write lock. The transaction uses the same
equity, exposure, and Guardian apply functions as individual ingestion.
Existing validators still enforce trusted sources, checkpoints, feed pairing,
enrollment, session fences, leases, expiry and Guardian lineage. The writer
does not rewrite an offer or run an execution effect.

Incomplete submissions have no staging path. Independently arriving facts
still use the existing ingestion paths immediately. If accepted material
evidence advances before an expected validation failure, existing holds are
committed with those facts. If an advanced checkpoint lacks both verified
feeds, the affected account's index is marked for reconciliation. A verified
pair stays available for the existing protective path even when Guardian
detects drawdown or places a hold. A recorded portfolio result describes
evidence, not permission to reserve. Replaying a current publication does
not republish a pending exposure index or make a new reservation.

The tests read from a separate connection while the batch runs, reject a
partial cohort or mixed timestamps, apply a material drawdown, inject a bad
companion feed and an interruption before commit, and reopen after both a
rollback and a lost commit acknowledgement. They also check that original
offers remain bound to their evidence and that a newly authorized request
replays without adding another liability. The crash probes inject storage
faults and reopen SQLite. They do not simulate physical power loss.

## Method

Baseline d31626e and experiment 66cde41 use one common harness and identical
Phase 7.6 fixture source e3514c79. CPython 3.14.11, DELETE/EXTRA, manual
policy, zero primary positions and the same existing priority scheduler.
One synthetic publisher assembles a complete cohort per wave in both
variants. The baseline queues each existing write separately. The candidate
queues the complete transaction on the same regular lane. The scheduler
retains its protective preference and independent admission outcomes.
Each cell uses five independent stores and one wave per store, with two
auxiliary protective actions. Every original offer is counted. This is a
new matched publication workload, distinct from the earlier matrix's
repeated single-account upkeep. Raw JSONL includes all timing and refusal
records and the source, fixture and harness identifiers.

Successful latency is offer to durable commit. Complete signal latency
includes all terminal offers. Times below are nearest-rank p50/p95/max.
These shared-host samples include scheduling and fixture contention and
do not qualify isolated admission p95. Terminal counts and timings are
retained even for refused offers.

| Accounts | Mode | Commits / eligible | Commit latency, ms | Complete signal, ms | Max one write lock, ms | Max input records / SQLite row changes per write |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Segmented | 5/5 | 48.7 / 69.8 / 69.8 | 65.5 / 95.9 / 95.9 | 19.3 | 1 / 19 |
| 1 | Atomic | 5/5 | 33.1 / 70.0 / 70.0 | 45.9 / 88.3 / 88.3 | 31.5 | 4 / 44 |
| 5 | Segmented | 15/25 | 328.9 / 516.9 / 516.9 | 431.4 / 535.7 / 535.7 | 26.9 | 1 / 19 |
| 5 | Atomic | 5/25 | 61.5 / 74.9 / 74.9 | 384.4 / 514.7 / 514.7 | 92.6 | 20 / 220 |
| 10 | Segmented | 35/50 | 461.6 / 703.5 / 711.0 | 710.7 / 723.1 / 723.1 | 20.7 | 1 / 19 |
| 10 | Atomic | 5/50 | 124.8 / 169.9 / 169.9 | 872.0 / 1244.6 / 1244.6 | 247.0 | 40 / 440 |

The five-account baseline refused five as admission_predecessor_changed and
five as reconciliation_pending. The ten-account baseline refused ten as
reconciliation_pending and five as guardian_evidence_changed. Atomic
publication refused twenty and forty-five respectively as
guardian_evidence_changed. Its lower successful-only latency mostly
describes the one account that committed before the cohort write. The
rest of each wave still carried old evidence, correctly refused by
Guardian after publication. The apparent successful latency gain does not
apply to the cohort.

The segmented measurements committed 20/100/200 maintenance
transactions versus five for each atomic cell. A single nonpreemptible
atomic transaction can occupy the writer substantially longer. Ten is an
experiment limit and has no production scheduling justification. The
common-time portfolio rule prevents splitting a larger cohort into visible
subgroups to lower lock occupancy.

## Reproduction

Run scripts/benchmark_p77_cell.py with verified Python 3.14.11, the common
harness at 66cde41, --source-root and --revision for each matching source,
--fixture-root for e3514c79, --phase p77 --journal delete and
--portfolio-publication segmented or atomic. The admission cells use
--repetitions 5 --waves 1 --positions 0. Use one independent account
with normal traffic, and five or ten shared accounts with burst traffic.
For the paced comparison use --sustained --accounts 1 --positions 1
--portfolio independent --traffic burst --publication-accounts 10
--repetitions 3 --waves 6. Retain the header and every outcome.

## Protective contention and outcome

The paced cells run six bursts per copied store, two seconds apart, with
eight protective jobs, one regular admission and a separate ten-account
maintenance portfolio. All 18 regular admissions committed per variant.
All 144 protective actions per variant applied and reconciled. No recorded
deadline was missed. There were 126 protection starts with regular work
waiting and a longest observed streak of eight protective completions
between regular commits in both variants. The workload has gaps between
bursts and establishes no bound under uninterrupted saturation.

| Paced metric | Segmented | Atomic |
| --- | ---: | ---: |
| Publication transactions | 720 | 18 |
| Max input records / SQLite row changes per write | 1 / 25 | 40 / 500 |
| Max maintenance writer occupancy, ms | 42.2 | 459.3 |
| Maintenance queue p50 / p95 / max, ms | 0.1 / 0.1 / 255.8 | 307.9 / 431.7 / 431.7 |
| Protective queue p50 / p95 / max, ms | 147.3 / 238.3 / 307.0 | 211.1 / 379.8 / 440.7 |
| Durable protective claim p50 / p95 / max, ms | 160.9 / 254.2 / 319.7 | 229.3 / 403.4 / 469.0 |

The host was shared and background load was not controlled. All measured
cells passed the harness liability assertions and Guardian state reopen
checks. The deterministic test separately checks exact post-restart
portfolio conservation after duplicate admission. The experiment failed the
focused admission progress gate and imposed longer nonpreemptible writes.
It supplies no basis for a larger cohort, a selected batching bound, or a
change to the same-event-time rule.

The next question is upstream ordering. A separately approved experiment
could compare offers first built from a fully published cut against offers
already in flight when material evidence arrived. It must preserve the
original denominators, invalidate material evidence immediately and never
rewrite old offers or queue them past their expiry. The present data do not
authorize such a contract change.
