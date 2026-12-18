# Phase 7.7 concurrent maintenance and admission progress

Accepted source: eb60f493. Prior optimization: 6e2e38d. Corrected runtime:
554bdff. The matched workload uses P7.6 fixtures at e3514c79 and the same
benchmark driver and cell runner hashes on all three revisions. The host
was shared, so timings are diagnostic. An initial pass overlapped other
local probes and is excluded from the matched results. The recorded
results used three copied stores per
configuration. Each admission cell contains four waves per store and
includes every prospectively eligible offer and every terminal outcome.

## Refusal classification

| Reason | Forced transition | Decision |
| --- | --- | --- |
| admission_predecessor_changed | A checkpoint advances after preparation while Guardian still references the old checkpoint | Refuse the old offer. The new checkpoint does not inherit its authorization. An obsolete offer alone creates no hold on the successor. |
| new_risk_hold | Material drawdown advances the checkpoint and writes a durable latch or hold | Preserve the hold. An earlier fallback could create an exposure hold and evaluate again, reporting the new hold as if it had predated the attempt. The candidate preserves the first reason and still writes the required hold. |
| guardian_evidence_changed | New Guardian head approves a different feed pair | Refuse the original offer even if the complete successor looks healthy. Its binding is different. |
| exposure_unreconciled | Peer publishes a verified pair at a different event time | Preserve the veto and existing hold behavior. Both sets may be healthy independently but violate the current same-event-time portfolio contract. |
| reconciliation_pending | First feed advances while the companion feed is missing | Preserve the transient refusal and do not make it executable. A later matching feed can restore the index. This is an intermediate-state conflict if the pair was already complete at publication time. |

A Guardian head refresh with the same checkpoint, feed pair, margin,
quote and session is different. The current guard must pass before a stale
prepared plan is discarded. The writer then evaluates the original
admission once in the same transaction, with current balances, policy,
watcher evidence, exposure and lease. It records the current Guardian
proof and checks expiry and room before commit. The original request
and intent IDs remain unchanged. A disconnect, changed evidence,
drawdown, or incomplete portfolio still blocks the offer. Seven forced
races exercise these boundaries. A failed revalidation preserves the
cause and hold from its first evaluation. There is no retry of a write
or effect after an unknown acknowledgement.

## Publication and writer scheduling assessment

Equity, the two exposure feeds, and Guardian each currently use their own
BEGIN IMMEDIATE. Writing the first feed marks verified exposure as
reconciling. An equal-sequence pair publishes exact exposure and its
portfolio contribution, then a separate Guardian transaction assesses the
new head. If peer timestamps differ, the portfolio read refuses even
after one account has completely advanced. Serializing admission after
an individual account's maintenance would leave that refusal intact.
Serializing all writes behind a large maintenance wave would also
increase the nonpreemptible work ahead of protection.

For owner review, the first option is an explicit complete evidence
publication operation using the existing scope, sequence and digest
validators inside one bounded write. It can eliminate the half-pair
observation when its evidence already arrived together. Where evidence
arrives separately, first material input must still invalidate admission.
A shared portfolio needs a verified common event-time cut under the
current contract. A failed publication must retain the proper durable
hold or invalidation. Independently arriving portfolios and protective
work must continue to make progress. Measure writer lock hold and
protection queue delay before selecting any grouping bound.

A separate option is a reviewed causal portfolio contract with per-account
watermarks and a freshness/skew bound. It would replace the current
same-event-time invariant and needs an ADR and a conservation/recovery
oracle before implementation. Neither option permits the ledger to
substitute new evidence into an old request. A new offer would need
upstream authorization with the updated evidence and its own eligibility
record. An unknown original request still has to be reconciled first.

## Recovery and protective latency

The intermediate Windows failure waited three seconds after a test gate
released a started writer and never saw the test's completion event in that
interval. The log identifies neither the stalled operation nor a duplicate
or lost effect. The first and final prior PR runs passed on Windows, and
three local reruns had passed at 6e2e38d. The timeout and safety assertions
are preserved. The paced probe records queue admission, writer start,
durable claim and fake effect independently.

With three copied stores and two bursts per store, all three revisions
applied and reconciled all 48 protective actions. Max claim latency was
215.1 / 366.1 / 229.7 ms in baseline, prior and candidate order. Max queue
wait was 203.3 / 325.2 / 215.1 ms, versus max writer-start-to-claim of
23.5 / 38.5 / 25.6 ms. Queueing is the larger observed component. These
independent maxima do not add, and this shared-host paced workload cannot
attribute the increase to the code or establish a sustained starvation
bound. The scheduler retains its existing eight-job preference bound
when both lanes have work. Each maintenance operation remains a separate
writer transaction.

## Reproduction

Use the locked CPython 3.14.11 environment. Run
scripts/benchmark_p77_cell.py --source-root SOURCE --revision FULL_SHA
--fixture-root PINNED_P76 --phase p77 --accounts N --positions 0
--portfolio independent --traffic normal --journal delete --waves 4
--repetitions 3 --label non-isolated for N=1. Use shared and burst for
N=5 and N=10. For the protective cells use --accounts 1 --positions 1
--portfolio independent --traffic burst --sustained --waves 2. Capture
stdout as UTF-8 JSONL. Each file has the complete configuration and three
completed repetitions, including process resource counters and the
reopen and liability checks. Percentiles below use nearest rank. Account
latency includes queueing and is diagnostic, distinct from simulated
broker time and the isolated internal admission target.

## Repeated shared-host results

| Accounts | Revision | Eligible commits / eligible / offers | All terminal p50 / p95 / p99 / max ms | Eligible commits p50 / p95 / p99 / max ms | Longest complete signal ms |
| --- | --- | --- | --- | --- | --- |
| 1 | eb60f493 | 0 / 6 / 12 | 149.2 / 233.4 / 233.4 / 233.4 | unavailable | 233.4 |
| 1 | 6e2e38d | 0 / 6 / 12 | 90.9 / 177.7 / 177.7 / 177.7 | unavailable | 177.7 |
| 1 | 554bdff | 0 / 6 / 12 | 185.3 / 271.3 / 271.3 / 271.3 | unavailable | 271.3 |
| 5 | eb60f493 | 9 / 30 / 60 | 436.1 / 963.0 / 1355.6 / 1355.6 | 501.5 / 847.6 / 847.6 / 847.6 | 1359.0 |
| 5 | 6e2e38d | 11 / 30 / 60 | 380.5 / 943.8 / 1055.1 / 1055.1 | 577.6 / 910.2 / 910.2 / 910.2 | 1056.3 |
| 5 | 554bdff | 11 / 30 / 60 | 515.0 / 1322.6 / 1572.4 / 1572.4 | 832.3 / 1322.6 / 1322.6 / 1322.6 | 1574.6 |
| 10 | eb60f493 | 22 / 60 / 120 | 857.7 / 1997.3 / 2630.1 / 2636.5 | 1325.5 / 2630.1 / 2636.5 / 2636.5 | 2637.6 |
| 10 | 6e2e38d | 25 / 60 / 120 | 894.4 / 1949.6 / 2152.3 / 2404.7 | 1081.7 / 2152.3 / 2404.7 / 2404.7 | 2405.9 |
| 10 | 554bdff | 27 / 60 / 120 | 993.5 / 2451.7 / 2802.9 / 3250.4 | 1473.5 / 2802.9 / 3250.4 / 3250.4 | 3254.9 |

Every measured cell passed the exact liability and reopen assertions.
The raw files retain all refusals, including those that were ineligible
at offer. The candidate's eligible shared-portfolio results include 33
exposure_unreconciled and seven reconciliation_pending outcomes across
the two account counts. It shows no reliable admission-rate improvement
and slower successful terminal p95 in both shared probes. Background
activity was present and the final paced protection cell may overlap the
end of the ten-account candidate cell. The benchmark does not establish
causality for timing differences. The larger matrix remains paused.

The initial broad fallback at 990349f failed the compiled checkpoint CAS
and collective exact-amount rebase regressions on both hosted platforms.
The 554bdff correction scopes the single-pass fallback to independent
prepared admission; both regressions and the forced maintenance cases
passed locally with the existing assertions (14 selected tests).