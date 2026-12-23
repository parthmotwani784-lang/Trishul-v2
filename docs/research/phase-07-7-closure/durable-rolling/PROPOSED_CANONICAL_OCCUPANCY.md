# Proposed canonical occupancy and recovery contract

Status: proposed for review. This document does not approve production use,
change existing Phase 7.7 gates or select a production database. The source
baseline is research commit aaffaeb3bb97a0195f7137ffde17c0b0440a815f.

## Objective and scope

The experimental workload assumes 100 registered accounts, at most four
admissions per signal and ten occupied accounts. These are candidate inputs,
not firm rules or a replacement for existing acceptance gates. The existing
fixture installs triggers in one disposable SQLite file. It is not currently
an installed canonical policy, migration or service.

## Required invariants

* All supported cooperating admission and retry paths for an enabled occupancy
  policy must use the same authoritative database and transaction domain.
  A path that cannot verify the policy and store must fail closed for new risk.
* The guard must compare the unchanged account, request and signal identity,
  and prove both account and fleet capacity at the commit boundary. Retries
  cannot create a second reservation or spend an extra signal opportunity.
* Occupancy includes unsettled pending claims, nonterminal reservations,
  open exposure, unresolved protective actions and uncertain or missing evidence.
  A definitive, reviewed specification must map each canonical state before
  migration. Flatness cannot be inferred solely from a timeout.
* Release requires the applicable authoritative closure and reconciliation.
  Recovery of an absent claim must atomically fence delayed insertion. A
  committed or uncertain result retains its capacity until the correct
  canonical evidence permits release. Exceptions around commit are unknown
  unless a durable outcome is actually established.
* A supervisor cannot infer abandonment from claim age alone. It needs a
  separately reviewed owner/worker liveness and fencing contract. Without
  such evidence, a pending claim remains unresolved and new risk is blocked
  where the policy requires it. Protection remains separately authorized.
* Durable rotation assignments bind signal identity and roster revision. Any
  roster-change, retention and pruning rules require their own evidence.
* The trust boundary is cooperative clients with access to one verified store.
  A process able to change schema or write a different store is outside that
  boundary. Process privileges and storage security are separate obligations.

## Installation, restart and rollback

1. Prepare a versioned, reversible migration for a copied supported store.
   Check source schema, current liabilities, positions, pending actions,
   unknown outcomes, identity, policy revision and available storage. Refuse
   unsupported or inconsistent inputs without changing the original store.
2. Fence new-risk intake and coordinate participating writers. Preserve
   protective authority and pending reconciliation. Back up and verify the
   source and record the source schema and evidence before changes.
3. Atomically publish the migrated schema, policy and required guard within
   the authoritative transaction domain. Resume only after all cooperating
   writers validate the installed version and rehydrate current exposure.
4. On restart, reconcile claims, requests and external effects before resuming
   admissions. Do not blindly replay unknown orders. Verify every occupied
   account is monitored and require a fresh authority check at submission.
5. Rollback must fence intake, preserve all new-format claims and reservations,
   reconcile effects, and restore a compatible store or apply a reviewed
   reverse migration. A backup captured before new external effects cannot
   simply be restored and treated as current. Crash at each boundary must be
   tested on copies. Live execution and schema access are separate decisions.

## Experimental supervisor

The standalone `scripts/rolling_supervisor_prototype.py` is a test harness.
It calls supplied snapshot, monitor, abandonment and reconciliation callbacks
once per cycle. It attempts every listed account even after a monitoring error.
It refuses to report a clear cycle for uncertain claims, missing monitoring,
an invalid snapshot, a newly appearing account or an overlapping local cycle.
It neither establishes process ownership nor supplies an authoritative
transactional admission fence. Its readiness value is advisory and becomes
stale immediately. It must not be used as trading authorization.

The separate `scripts/rolling_migration_rehearsal.py` uses SQLite backup to
make a new disposable copy and installs the existing fixture guard there. It
refuses to overwrite a destination and leaves a failed copy for inspection.
It does not upgrade an existing authoritative store, validate quiescence,
coordinate writers, exercise interrupted migration, or implement rollback.

## Required validation and benchmark protocol

Use installed wheels, pinned CPython 3.14.11, recorded host resources and
matching source, workload and fixture digests. Verify safety before timing.
Test migration forward, restart and rollback including interruptions, unknown
outcomes and concurrent clients on copied stores. Assert identity, original
request reconciliation, exact liability totals, protective outcomes and every
account's monitoring. Cover all supported canonical paths, duplicate payloads,
scope mismatch, stale evidence, batch transaction semantics and last-slot races.

Measure the original offer-to-durable-commit singleton p95 target of 20 ms,
99% eligible admission and the existing complete 100-account 500 ms signal
gate with the approved workload definitions. Measure selection, eligibility,
queueing, commit, protective claim, recovery, full monitoring gaps and host
load separately. A four-account signal is a separate candidate workload and
does not satisfy the 100-account gate. A revision to a gate needs explicit
owner decision. Interleaved or disturbed runs are diagnostics, not controlled
qualification. Preserve failures, identities, hashes and raw measurements.

## Current decision and gaps

No migration, cross-process canonical guard, production supervisor, always-on
monitor or controlled benchmark is implemented by this proposal. Physical
durability, real broker behavior and production security are unverified.
The branch's raw diagnostic 05 and 06 references include files outside the
repository. Retrieve and verify their hashes before using them as evidence.
