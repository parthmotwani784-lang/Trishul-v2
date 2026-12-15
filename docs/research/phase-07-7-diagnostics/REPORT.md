# Phase 7.7 focused authorization diagnostics

**Review decision requested.** Correct the synthetic event-time alignment and measure coherent single-account offers first. Then remove repeated preparation on the independent writer path. Keep the existing collective batch experimental. It completed sooner in the five-account diagnostic but admitted substantially fewer accounts when maintenance was active. The measured candidate, controlled archive and Stage E manifest remain intact. No acceptance gate changes.

The starting evidence is the [interim report at 3732f2b](../phase-07-7-interim-6581aa8/REPORT.md). The probes loaded candidate source `6581aa83aa3e36f9b396f3eecbf216e427fff76c` and fixture source `e3514c79cfa668af520a775876745d43460fc594` from clean detached or revision-pinned worktrees. They used temporary synthetic SQLite stores, the existing Windows standard Python 3.14.11 wheel environment and SQLite 3.55.0. These focused diagnostic timings include instrumentation or fixture overhead and do not extend the controlled matrix. Stage E stays at 824/1,516.

## P0 · All 576 prospectively eligible single-account offers

The archive contains 96 distinct candidate matrix cells × three stores × four waves. The first two waves in every store passed prospective compatibility and Guardian clearance. The following table accounts for every terminal outcome of those 576 offers. Waves 3 and 4 each had 288 ineligible offers and all returned `guardian_hold`.

| Terminal reason | Wave 1 | Wave 2 | What the writer observed |
| --- | ---: | ---: | --- |
| guardian_evidence_changed | 137 | 0 | Offered evidence no longer matched the Guardian observation |
| admission_predecessor_changed | 98 | 0 | Checkpoint or policy reference on the admission differed from its current predecessor |
| guardian_exposure_unavailable | 38 | 54 | Guardian could not validate exposure during maintenance |
| preflight_invalidated | 14 | 20 | Prepared dependencies failed the current check |
| write_contention | 1 | 0 | SQLite busy/locked before a known commit |
| checkpoint_not_current | 0 | 103 | The checkpoint/snapshot consistency check failed |
| guardian_hold | 0 | 111 | Final Guardian state had entered hold |
| **Total** | **288** | **288** | **Zero commits** |

**Authorization lifecycle.** In `benchmark_integrated_guardian.exercise`, the harness constructs a signal, intent ID and admission referencing the current checkpoint and feed pair. `offered_eligible` checks compatibility and reads Guardian clearance. Owner registration warms a projection. The writer accepts the offer, orders the accounts, calls `ContinuousRisk.reserve`, checks current versions and either uses prepared state, rebuilds, or goes through full policy evaluation. The ledger makes the last decision under its write transaction. A previously eligible offer confers no durable permission. Concurrent `maintain` targets the last primary account every iteration, so at one account every update competes with the offered account. Auxiliary protection uses separate accounts but shares the synthetic clock.

| Deterministic observation on one healthy manual account | Cached projection current | Compatibility on original offer | Guardian on original offer |
| --- | --- | --- | --- |
| At offer | Yes | Accept | Clear |
| After equity checkpoint | No | Unknown | Clear |
| After first exposure feed | No | Unknown | Exposure unavailable |
| After second exposure feed | No | Unknown | Clear |
| After successor Guardian observation | No | Unknown | Evidence changed |

The checkpoint, registry and reconciliation references all changed. On independent copies of that same maintained store, the old offer was denied and a freshly constructed offer committed. Neither an executable retry nor a hold override was used. The populated evidence is financially consistent but names different predecessors. A final veto on mixed evidence is required. There is no evidence here that a proven-equivalent offer was needlessly denied at the financial gate. Rebuilding and then abandoning the projection is a separate, measured avoidable-work candidate.

**The second failure has a fixture cause.** Wave 1 reconciliation advances the global clock one second per auxiliary receipt. The primary equity event uses that clock. Maintenance increments the exposure sequence and copies members but retains the old exposure `as_of`; the primary request retains its old snapshot time. Advancing the copied fixture by two seconds reproduced a 12:00:02 checkpoint against 12:00:00 exposure and snapshot. The Guardian assessment requires equal exposure and checkpoint event times. It committed a `checkpoint_or_policy_unverified` hold. The archived single-account maintenance stages recorded 1,868 committed checkpoints, 3,736 exposure records, 474 verified Guardian observations and 1,394 committed unverified assessments. This explains the persistent later hold and why the prospectively eligible second wave can still fail. Nothing in the terminal counts establishes an actual financial limit breach. One refusal was a write conflict and 34 were stale preflights. The archive records stage sequences and aggregate stage durations, not every predicate or database serialization point, so individual historical races cannot be reconstructed beyond their reported reason.

**Proposed change and test.** In the fixture's `exercise`, `maintain` and `reconcile_fixture`, generate the primary snapshot, equity, feeds, frame and quote from one coherent synthetic market event, with separate explicitly scheduled receipt events. Keep the original workload and denominator as a stress control. Add three schedules: stable current evidence, an offer straddling each of the four maintenance writes, and permanently mismatched timestamps. Assert current evidence commits when eligible, old evidence fails closed, the unknown produces its durable hold, and only reviewed recovery clears it. In the application, invalidate derived state on committed changes and construct a fresh authorization from a coherent generation before submission. Never silently substitute new dependencies into an outstanding authorization.

## P1 · Work per offer and per confirmed admission

This probe traced SQLite statements and profiled Python calls only during synchronous `ContinuousRisk.register` and `reserve` on a zero-position manual account. It excludes prospective eligibility, queueing, auxiliary jobs and the maintenance that made the second offer stale. Warm registration is shown separately. Both offers get their own intent ID.

| Operation | SELECT | INSERT / UPDATE | BEGIN / COMMIT | PRAGMA | Record digests | model_dump / JSON dumps | model_validate / model_validate_json |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Register | 31 | 0 / 0 | 2 / 0 | 16 | 12 | 20 / 20 | 21 / 4 |
| Successful offer | 68 | 8 / 11 | 6 / 1 | 52 | 20 | 46 / 46 | 50 / 10 |
| Stale offer | 88 | 0 / 0 | 8 / 1 | 66 | 25 | 49 / 49 | 52 / 15 |

Read transactions may end on connection close. A SQL COMMIT includes a refusal transaction and does not imply admission. Across **two offers and one confirmed admission**, excluding registration, the counts per offer are 78 SELECTs, 9.5 mutations, seven BEGINs, one COMMIT, 22.5 digests, 47.5 dumps and 63.5 validation entry points. Per confirmed admission including the cost of the refused offer, those become 156, 19, 14, two, 45, 95 and 127 respectively. Dump and JSON encoding counts cover overlapping steps, as do digest and serialization times. The individual successful row is the cost conditional on success. These two controlled paths do not estimate the production mix.

* `ContinuousRisk.register/_refresh/reserve` and `PreparedAccounts.current/refresh` rebuilt the projection once on registration, once after success, twice for the stale refusal. `_ready_current` ran once, twice and three times respectively. The successful post-offer refresh took 19.3 ms inclusive under profiling. The two stale-path refreshes took 34.1 ms together. The latter executed 88 reads while issuing no row mutation. Carry an already verified snapshot through a known nonmutating refusal only if durable versions and head still match. Guard against holds, out-of-band writers, missed notifications and uncertain commits. Skip a repeated registration rebuild on a verified generation. Test cache eviction, process restart, silent peer update and stale notification against full recomputation.
* `PolicyLedger._prepare_account/_projection` rereads enrollment, resolves policy, verifies approval and constructs exposure. The stale path made two projection lookups (7.0 ms inclusive) and two enrollment lookups. A successful offer made one of each. `record_digest` cost 7.4 ms on success and 8.5 ms on refusal. Cache verified immutable canonical bytes and decoded policy components by exact digest, schema and trust scope. At authorization, re-read active revision, revocation, effective/known time, expiry, fence, current Guardian head and shared liabilities. Keep signal-specific sizing and exact arithmetic. Test policy replacement, approval expiry, revocation, new evidence at the same timestamp, Decimal canonicalization and corrupt storage against the existing oracle. The measured inclusive costs bound where to look; removing them in full or adding the timings would overstate the benefit.
* `PriorityGuardianWriter.reserve_wave` looks up portfolio order, then delegates individual items to `ContinuousRisk.reserve`, which looks up membership/order again. The synchronous probe counts only the inner lookup. Pass a verified scheduling order through a private writer path and still check the durable portfolio identity in the write. Test concurrent reassignment, duplicate accounts and uncertain predecessor. A single item has no ordering choice.

## P2 · Isolating transaction and maintenance contention

Five shared accounts, manual policy, zero positions, DELETE/EXTRA. Each trial starts from a copy of one seed. Each active trial offers exactly two full maintenance updates to account five at offsets 0 and 100 ms on a dedicated producer, with one consumer retaining sequence. Actual offer offsets are in the raw data. One separate reviewed protective action enters the reserved writer lane upon the first regular write attempt. Both paths use the existing priority writer. Individual mode uses `reserve_wave`; grouped mode uses `PreparedAccounts.prepare` and `reserve_batch` with one bounded transaction of five. Candidate business logic is identical to the pinned source. The grouped path has different preparation and refresh semantics, so this comparison cannot isolate fsync savings alone.

| Workload | Individual | Group of five |
| --- | ---: | ---: |
| Active maintenance, confirmed admissions | 11/15 | 3/15 |
| Three regular-wave terminal times (ms, trial order) | 516.5, 444.6, 442.9 | 148.7, 181.2, 216.3 |
| Three protection queue waits (ms) | 83.5, 160.2, 41.5 | 28.5, 59.3, 83.1 |
| Quiet maintenance control, confirmed admissions | 5/5 | 5/5 |
| Quiet control regular-wave time / protection queue (ms) | 281.3 / 28.8 | 67.9 / 17.0 |

The grouped active trials returned nine `prepared_state_unavailable` results, three changed-evidence denials and three commits. The individual trials had one invalidated preflight and three changed-evidence denials. Results retain input order in the raw file. All eight protective actions applied and reconciled. Reopened ledgers passed exact account and portfolio liability totals and reservation/intent/outbox/proof linkage. Fixed offers severed the original feedback loop in which longer admissions cause extra maintenance iterations. The quiet control achieved the same admissions in 213.4 ms less elapsed time with the group. One control and three races cannot establish a group size or a starvation bound.

**Proposed experiment.** Prototype small independent allocations in one transaction using `_commit_policy_batch` as the comparison and the individual writer as oracle. Cap group size and elapsed work between groups, drain pending protection first according to the existing bounded scheduler, preserve deterministic allocation and return one explicit outcome per account only after durable commit. Recheck the final headroom, mandatory holds, Guardian state, fences and all expiries at commit. On uncertain commit reconcile every original ID before releasing further risk. Compare groups 1, 2 and 5 on the same offered schedule, with a late Guardian kill, a peer-budget change, an invalid middle account, a mid-group expiry and a lost commit acknowledgement. Require exact liability, outcome parity where authority is unchanged, no executable replay and measured protection wait. The observed faster refusal path does not justify enabling the existing group in production.

## P3 · Original-claim recovery at lease expiry

A copied-store boundary probe applied one authorized fake reduction, reopened separate copies and presented its original receipt and fresh reconciliation evidence at lease age 119, 120 and 121 seconds. At 119 seconds the durable status became reconciled. At 120 and 121 seconds it remained applied with `guardian_resolution_unverified`. `GuardianLedger.reconcile_protection` requires a current unrevoked lease with a half-open validity interval. This reproduces the Stage D cutoff of 119/160 per repetition. Stage D advanced receipt time serially and deferred reconciliation until after the burst. Its 492 refusals across revisions demonstrate the fixture's clock boundary and an operational recovery dependency. They do not establish that the expiry comparison is defective.

The three archived baseline claims without a receipt are a different case. `step_protection` first commits a claim and hold, then obtains a second write transaction, revalidates the target and invokes the fake adapter. A busy second write returns unknown. A later step on a claimed or unknown intent returns reconcile-original. No receipt records a terminal effect in these three cases. Zero observed fixture effects is evidence for this fixture only.

**Recovery design for review.** After restart, retrieve the durable intent, original account/session/fence, target and authorization digest. Query effect evidence by that exact intent using a read-only adapter lookup. With an authentic known receipt, obtain a current valid reviewed lease, verify current enrollment, subject, original receipt time, target, quantity or cancel state, and a strictly newer matching registry/reconciliation pair. Require explicit reviewed cross-fence lineage if the lease identity changed. Resolve only the original claim, idempotently, in one durable write. Keep the kill latch and block on unresolved claims. If receipt evidence is missing, contradictory or unknown, retain the hold. A future reviewed no-effect resolution would require affirmative authoritative proof of nonexecution tied to the original ID, reconciled liabilities and an audited decision contract. Absence of a receipt or an unchanged position alone cannot authorize closure. No adapter effect belongs in this recovery path.

**Regression gates.** Preserve the existing lost-ack partial-reduction/restart test and its stale-pair denial. Add expiry −1/at/+1, expired or revoked lease, approved and unapproved successor fence, mismatched target/quantity, duplicate resolution, concurrent reviewers, crash between claim and effect, crash after effect before status write, and missing receipt after restart. Assert at most one effect, exact remaining exposure, durable unresolved status on every ambiguous path, and no new executable intent from resolution. Test a paced fixture that completes reconciliation within the valid lease as well as the original expiry stressor.

## Reproduction and review boundary

The [diagnostic driver](diagnose.py) verifies both revisions, worktree cleanliness and the SHA-256 of the prior archive. Its [raw results](results.json) retain per-stage observations, all eight per-account outcome vectors, maintenance arrival and execution times, SQL counts, profiled function costs and recovery statuses. From the delivery checkout, use the pinned window interpreter:

```powershell
.foundation/window-ready-acceptance/Scripts/python.exe docs/research/phase-07-7-diagnostics/diagnose.py --candidate ../p77-diag-pin --fixture ../p76-delivery --archive docs/research/phase-07-7-interim-6581aa8/raw-evidence.tar.gz --out "$env:TEMP/p77-diagnostic-rerun.json"
```

An independent [rerun of the diagnostic driver](replication.json) again confirmed the one-account counterfactual and lease boundary. With scheduled maintenance, individual admission committed 10/15 and group-of-five admission committed 1/15. Both committed 5/5 in the quiet control. The eight additional protective actions applied and reconciled. The variation between runs reinforces the importance of counting terminal reasons alongside elapsed time. The existing installed-wheel regression suite passed all 504 tests on Windows.

The proposed changes and regression cases await review. The 692 pending Stage E cells, successful single-account p95, eligible-admission target, complete 100-account p95, avoidable-refusal target, sustained protection and broader recovery gates remain open.

