# Phase 7.7 dependency and bounded grouping probes

These synthetic probes start from `a3de50f` and run through the existing
SQLite ledger, preparation, reserve and priority writer code. The cache-key
substitution and context injection are test-only. The grouping driver composes
existing `PreparedAccounts` batches and `PriorityGuardianWriter.reserve_batch`
jobs. It introduces no second queue or risk authority. The read-only Guardian
shadow stays outside all reservation and dispatch paths.

## Scoped exposure dependencies

An unrelated portfolio's half-published exposure pair advanced the global
generation without changing the target's account or portfolio witness.
The reference rebuilt one exposure context and the scoped probe reused it.
With both accounts in the same portfolio, the witness changed, both arms
re-read exposure, and both withheld the target's ready state. This is
evidence for scoping **exposure context**. It says nothing about removing a
current Guardian, lease, hold, reconciliation or policy check.

| Input | Required dependency for an exposure cache candidate |
| --- | --- |
| Own immutable scope and market cut | Preserve enrollment and checkpoint identity, lease/session fence, Guardian head, hold state, portfolio and currency. The existing cache is owned by one ledger and trust configuration. |
| External exposure and indexed totals | In one SQLite read snapshot bind own and portfolio revisions, verified pair identities, exact published totals, same-event-time membership, readiness and publication windows. Side-table writes for exposure groups and totals must be coupled to the verified-row changes. |
| Internal reservations | Bind local reservations for instrument totals. A policy that reads portfolio members also needs peer internal-exposure lineage. The test uses a conservative vector of existing member account revisions when that rule is active. A reservation insertion changes that vector even when the verified feed pair keeps its identity. |
| Policy and shared authority | Preserve the approved-baseline revision and current policy projection. Watcher, hold, lease and reconciliation predicates remain evaluated by their existing owners. Prove coverage for membership transfer, changes in both old and new scope, sanctioned rebuild and migration, and unsupported schema fallback before replacing the global key. |
| Time | Bind the lower bound of the actual validated read and every applicable publication/receipt and expiry bound. A matching version tuple cannot establish time validity. |

### Preflight context

The matched read-only preparation compared the entire resulting preflight
plan, including its proof, expiry and exact amounts. With the same validated
snapshot the probe passed the existing `ExposureContext` to
`authorize_integrated`. Both arms ran that evaluator once.

| Count in one traced preparation | Canonical read | Context supplied |
| --- | ---: | ---: |
| SELECT | 21 | 15 |
| Canonical serialization calls | 16 | 13 |
| Record digest calls | 11 | 8 |
| Portfolio exposure lookups | 1 | 0 |

The count includes the probe's version check. No latency measurement was made.
After a peer commit, the old context was outside the experiment's reuse
eligibility. Fresh canonical and context-supplied plans agreed. A separate
portfolio-member policy saw the new internal liability and withheld the offer
with both paths. Current Guardian authorization still uses its existing
authoritative transaction.

Two findings limit the next implementation:

- The stale-peer branch builds a context and calls the evaluator without
  passing it. Its proposed instrument data reads all group dimensions and
  omits local instrument additions. It also builds the source obligation set
  from combined members. The currently used canonical path filters instrument
  rows, adds internal amounts, and distinguishes source from local obligations.
  Passing the existing temporary object directly would change those inputs.
  Reuse the validated builder, and keep the old path as the oracle for
  disposition, proof digest and deadline when refactoring.
- After a feed publication and one second of clock regression, the warm cache
  could return a derived state while a reopened cold reader refused it. The
  source event was visible but the verified publication had not started at the
  regressed time. The current canonical preflight rejected it, and the write
  path denied `guardian_stale_evidence` with no durable reservation. Require
  trusted publication-time bounds and a current compatible clock before any
  reuse. A warm hit or version equality alone is insufficient.

## Bounded groups and risk domains

The test-only composition groups the actual durable portfolio constraints of
the submitted originals. It sends one whole represented cohort per existing
writer job, preserves each cohort's allocation order and puts outcomes back in
the original offer order. The fixture supplies a stable roster for the whole
probe. Prospective activation would require a membership predicate at the write
boundary and a reviewed policy for membership changes after a durable prefix.
Shared policy, watcher and protection dependencies stay coordinated by one
Guardian and ledger even when account/portfolio exposure caches can be scoped.

| Forced case | Observed result |
| --- | --- |
| Interleaved two-member shared cohort and one independent account | A cap of one refused the full submitted plan before writes. A cap of two committed one shared member and the independent account. The other shared member exceeded the exact shared ceiling. |
| Material Guardian kill between groups | The earlier committed prefix remained. The killed member was denied, and the other currently eligible offers used the canonical portfolio checks. |
| Deadlines advanced between groups | The earlier group remained durable. Later original offers failed the current lease/freshness gate. |
| Expiry inside a shared group | A provisional reservation was rolled back with its group. The lower-level batch returned a single known expiry refusal. The experiment preserved original outcome cardinality and verified the earlier prefix after reopening. |
| Lost acknowledgement after a shared-group commit | Both members were reported uncertain and the suffix stayed unattempted. Reopening found the earlier group and both uncertain originals, with exact shared liability and no new write on reconciliation. |
| Actual protective action queued during an active batch job | The observed order was two-account commit, durable synthetic protection, then the next group commit. Each regular original reconciled after reopening and the protective intent remained available. |

The current collective path still uses one transaction even when a positive
`max_group_size` is supplied. An existing portfolio-peer loop also derives
both comparison IDs from the later row. This can cause unnecessary peer-plan
handling, and removing it requires shared-amount and revision parity tests.
The experiments neither select a runtime cap nor establish latency or
starvation bounds.

## Reproduction

From the PR checkout use locked standard CPython 3.14.11 with this checkout's
`src` on the import path and run
`pytest -q -s tests/integration/test_p77_dependency_probes.py`. The
`P77_EVIDENCE` records can be compared with the archived JSONL. They contain
synthetic counts and dispositions with no performance timing.
[Probe evidence](dependency_probe_results.jsonl)

[Prior grouping proposal](GROUPING_PROPOSAL.md) ·
[Controlled comparison plan](CONTROLLED_COMPARISON.md)
