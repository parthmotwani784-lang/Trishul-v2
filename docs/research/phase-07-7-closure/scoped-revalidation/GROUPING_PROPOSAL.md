# Bounded reservation grouping proposal for review

`reserve_policy_batch()` validates `max_group_size` and passes it into
`_commit_policy_batch()`. The receiving function runs the full offer loop in
one `_write_batch()`. Its `BEGIN IMMEDIATE` owns the SQLite writer until commit
or rollback. A savepoint has the same outer lock. `PreparedAccounts` reuses
this path. `ContinuousRisk` and `PriorityGuardianWriter.reserve_wave()` already
provide independently committed account jobs and opportunities for protection
between jobs.

The existing five-shared-account trace recorded five independent transactions
with 178.4 ms total lock occupancy, a single grouped transaction at 248.2 ms,
and a requested bound of two that still held one transaction for 252.3 ms.
All three cases committed five offers with exact liabilities. The independent
total is a sum and says nothing about the maximum uninterrupted hold. The
segmented versus complete-publication evidence also had worse protective waits
with larger nonpreemptible writes. These are instrumented historical
observations. A shorter group could reduce the nonpreemptible interval and can
add commit cost and queue jitter. The net effect needs a matched isolated test.
[Prior transaction evidence](../follow-up/REPORT.md)

The new deterministic replay requested two for three shared offers and again
recorded one transaction. The independent control used three transactions.
Both committed the three originals, conserved the exact liabilities, and
reconciled every original after reopening. No latency comparison was run.
[Deterministic replay](deterministic_results.json)

## Correction to consider

1. Define a positive bound as a hard maximum on the offers attempted in one
   transaction. The default of zero retains the collective operation. Group
   only complete shared-constraint cohorts represented in the submitted wave.
   Preserve deterministic relative allocation order within each cohort and
   assemble outcomes in original input order.
2. With the conservative option, refuse an oversized cohort before any group
   writes. Refusing an entire submitted call with an oversized cohort preserves
   a simple retry boundary. Allowing other domains to proceed independently in
   that call would require an explicit partial-result decision. Splitting one
   shared cohort into smaller committed slices also changes the visible prefix,
   Guardian/expiry timing and headroom available to interleaving workloads.
   Decide those semantics before allowing either behavior.
3. Use the existing batch primitive and priority writer per group. Maintain
   intergroup protection priority and perform each group's current membership,
   fence, policy, exposure, expiry and exact portfolio allocation checks under
   the same existing write transaction. Maintain the original account and
   portfolio revision identities. Rebuild affected preflight after earlier
   transactions or interleaving mutations instead of trusting a stale plan.
4. On a known rollback, report that group truthfully. On an uncertain write,
   stop later groups. Preserve known earlier outcomes and return the uncertain
   members and unattempted suffix individually. The current lower-level batch
   helper can emit a single refusal when failure precedes creation of its
   result list. Any bounded wrapper must map a group-level failure to every
   original offer and reconcile original keys before continuing. A durable
   prefix remains recorded through process restart and duplicate requests.

Before activation, force one oversized shared cohort and one disjoint cohort.
Force lower shared headroom between slices, token expiry after an earlier
commit, claims already queued before a group, writer timeout before and after
the write boundary, loss of commit acknowledgement, and interruption between
known groups. Assert stable cardinality and ordering, exact account and
portfolio sums, no retry of uncertain effects, and protection's opportunity
between real commits. Measure maximum uninterrupted hold, acquisition delay,
protection queue residence, deadline misses and admission success together.

## Independent domains and cache work

The tested independent portfolio retained its prepared snapshot and scoped
revisions while another portfolio received maintenance. A new preparation
issued one extra exposure read because the existing exposure cache also keys
on global generation. Shared reservations advanced peer versions while
preserving Guardian/exposure readiness. A domain can avoid unnecessary
preflight invalidation when its dependencies are proven disjoint. Even those
domains still share SQLite's writer and global policy or reconciliation
dependencies. Group by proven connected risk constraints and preserve one
Guardian, one exact liability authority and the existing scheduler.

An offline probe can compare scoped exposure invalidation with the current
global generation and verify parity for active baselines, enrollment changes,
portfolio membership moves, old and new exposures, holds, session fences,
restarts and unresolved reconciliation. There is also repeated construction
on the stale shared-peer preflight path. Pass an already validated context to
the canonical evaluator only after proving that its expiry, membership,
external amounts and exact revisions match that evaluator's read snapshot.
No grouping, cache-scope or scheduling change is activated here.
