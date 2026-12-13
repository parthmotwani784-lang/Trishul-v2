# Phase 7.6 — Hot-path redesign

P7.6 authorizes offline work under the accepted P7.5 policy and Guardian
contracts. [ADR A11](../adr/A11-prepared-risk-authorization.md) proposes
the design for independent review. CPython 3.14.11, uv 0.13.14, the
runtime lock, SQLite v6 schema and contract schemas are the baseline.

## Projection and signal path

1. `PreparedAccounts.refresh` maps account identity to one of up to eight
   nonblocking lanes. A refresh reads the enrollment, approved projection,
   current checkpoint, lease, exact budgets, hold, verified exposure,
   and Guardian head in a single SQLite read transaction. Individual
   snapshots derive drawdown from the checkpoint. The source checkpoint
   advances incrementally in the existing equity stream.
2. The oldest refreshed account is evicted when capacity is reached.
   There are at most 100 retained account snapshots and one active
   refresh per lane. Concurrent callers on a busy lane receive an
   explicit refresh refusal. An offline caller drives refresh after
   durable changes and measures it separately. If the caller misses a
   notification or restarts, the read cache may be cold. The current
   durable versions and time bounds still control admission.
3. An incoming signal checks the identity, lease and scoped versions again.
   If only the shared portfolio version changed, reread its exposure
   members, lineage and exact liabilities in the same read transaction.
   Reuse the account snapshot only if its account and approved-policy
   versions still match. Session evidence, approved strategy profiles,
   sizing, news windows and health remain part of each signal evaluation.
   Current Guardian state and quote compatibility are checked at commit.
4. Build exact candidate writes before the transaction. Reuse the same
   canonical encoding of validated immutable artifacts. The commit validates
   the exact account and portfolio versions, watcher source health,
   time, liquidation room, Guardian state, portfolio peers and session
   fence. Its last expiry checks can roll back the entire group.
5. Feed one batch at a time to the reserved writer as an indivisible regular
   job. Sort by portfolio and account. When an earlier allocation in the
   same batch changes the portfolio balance, rebase a proof only if the
   approval does not depend on peer membership and the exact remaining
   cash still covers the commitment. There is no full evaluation under
   the write lock on the strict prepared path. The outcome for each
   offered account is returned in offer order.
6. Persist the risk decision, reservation, intent, outbox, policy and
   Guardian proofs, internal exposure and totals in the existing single
   durability domain. If commit is uncertain, discard executable results
   and use the original request with the accepted reconciliation method.
   A consumed in-process batch handle cannot be executed again.

The offline prototype exposes a known refusal when preparation is
unavailable. It does not reproduce all the legacy evaluator's diagnostics
or its evaluation-time policy-hold writes on that path. Guardian observation,
kill, and recovery latches still apply and the accepted entry points continue
to write existing policy holds. An owner-approved replacement must close
that semantic gap and establish sustainable refresh under a real feed
before it can become the only entry point.

## Threat model and failure behavior

| Failure | Control and residual risk |
| --- | --- |
| Cold start, dropped refresh, competing lane or eviction | Warm from committed observations and compare scope and deadlines in the next read and atomic write. A missed refresh can refuse eligible work. |
| Scope confusion or a changed reviewed policy | Bind enrollment, checkpoint, session, frame and scoped versions. Separately validate the current authorization and the allocation identity. |
| Coordinated input changes while preparing | Work from one read snapshot and redo shared inputs only when the account and approved policy remain current. Final checks veto a stale proof. Upstream shared churn increases refusal and read cost. |
| Clock rollback, reset boundary, stale quote or calendar | Bound validity by the preparation clock, equity and checkpoint boundary, lease, enrollment, watcher, frame and evidence deadlines. Re-evaluate news per signal and Guardian quote at the write. |
| Shared risk double consumption | Rebase within one transaction only on a matching opening version, increased cash use, matching membership policy, and sufficient exact headroom. Revalidate protection and shared-peer state. |
| Program crash, unidentified commit receipt or a queued timeout | A cancelled queued operation reports known no work. A started operation can be uncertain. Reconcile durable records and never dispatch a replay. |
| Protective starvation or unavailable authority | Reserve a protective lane, preserve the reviewed subject and separate claim, receipt and reconciliation. An active batch keeps the writer. Deadline evidence remains experimental and fake effects use fixture state. |
| Process compromise or physical database damage | The offline prototype trusts the process and underlying SQLite file. Production authentication, signing, live evidence, failover and physical power-loss proof are separate gates. |

The writer queue limits admission to at most 128 waiting regular jobs and
32 waiting protective jobs. Shutdown cancels waiting jobs and reports
whether the active worker finished within the caller's bounded wait.
Queue priorities apply only through this fixture writer. External SQLite
writers still compete for the single database write transaction.

## Verification and rollback

Use the existing offline acceptance workflow with a pinned wheel bundle.
The focused tests compare the prepared and full evaluator with manual,
automatic, hybrid and news policy. They exercise cold cache, changed
peer evidence, stale proof after a kill or changed account exposure,
clock rollback, expiry, uncertain commit and no-dispatch replay.
The accepted suite continues to cover cancellation, fills, fences,
checkpoints, resets, protection and risk conservation. The benchmark
keeps prospective eligibility and all offered outcomes, allowing a
vetoed signal to stay visible in fan-out measurements.

Replay the recovery check with
`python -I -B scripts/verify_checkpoint_history.py --guardian --events 50003`
from the accepted installed environment. Review the
[measurement methodology and results](../research/PHASE_07_6_HOT_PATH_RESULTS.md)
for measured cases and remaining work.

For rollback, stop new offers, let the writer complete or reconcile each
uncertain request, and resume using the accepted P7.5 entry points against
the same verified v6 store. Discard only the in-memory projection. Keep
durable reservations, latches, outbox, proofs and audit history. In a
storage failure, use the accepted recovery procedure with a quiesced
verified backup and reconcile liabilities and unresolved outcomes before
clearing any hold. This proposal leaves production and Phase 8 gated.
