# BRAHMA retry admission correction — 2026-12-27

Review checkpoint: `38e7ed6`. Preserved historical product anchor:
`f65ff6fe87a16eb4e02154f8ff7a758f33eb4572`. This is a focused follow-up;
neither checkpoint was reset, rewritten or replaced. The only product file
changed from the latest review checkpoint is `src/trishul/brahma/feed.py`.
All previous R01–R12 and B-D01–B-D12 corrections remain in place.

## Scope and acceptance

Owner-authorized offline correction: reject unadmitted reconnect requests
before retaining retry state, bound retained state and audit equivalent
rejected-request paths. No architecture, authority, dependency or phase change.
Source provenance is the existing BRAHMA implementation; no external source
was imported. Governing documents and handoff were read before edits.

Acceptance: scope/feed capacity refusal must leave every retained manager and
resource-tracker container unchanged; admitted subscriptions remain usable;
retry counters remain finite and do not reset through connect. Existing
lifecycle, gap, scope, freshness, mapping and fail-closed behavior must survive
the complete installed-wheel regression selection.

## Behavioral reproduction

The unchanged CPython 3.14.11 noneditable checkpoint wheel
`3016107239c0bee2582fdcc9a03287c0dc18b93c13d492213eb7868c23f972f0`
ran the first 12 new cases: **7 failed, 5 passed**. Evidence:
`qualification/brahma-independent/retry-admission-before.xml` and `.log`.

Six failures reproduced scope/feed exhaustion at retry limits 0, 1 and 3.
Each test issued 12 distinct refused reconnect requests with max_scopes=2:
scope-exhausted managers grew from 2 to 14 retry entries, and feed-exhausted
managers grew from 1 to 13 retry entries. No extra successful connection was
required. The zero-retry path leaked before reaching connect at all. The
seventh failure showed an exhausted counter increasing from 2 to 3 on the
next refusal. These are actual before observations, not inferred measurements.

## Correction and equivalent paths

`ResourceTracker.admit_connection` checks both scope and feed bounds before
retaining either identity. Both connect and reconnect use it while holding
the manager lock. Reconnect admission now precedes both retry assignment
branches, including exhaustion. The retry dictionary is therefore keyed only
by admitted identities and has at most max_scopes entries. Each retry counter
saturates at max_retries+1; repeated exhaustion cannot grow its integer size.
Capacity refusal leaves the connection state and retained containers untouched.

Connect rejects active subscriptions before admission. Its previous partial
scope reservation/rollback is replaced with the same atomic preflight. No
failed-capacity request can consume a scope or feed slot. Successfully admitted
identities remain registered after unsubscribe/reconnect, as before: configured
lifetime registration capacity is not an LRU or automatic eviction policy.

Equivalent rejected-request audit:

| Path | Evidence / result |
|---|---|
| Scope and feed capacity, max_retries 0/1/3 | Six new cases compare every retained dict/set after 12 refusals, then acknowledge an existing admitted subscription |
| Shutdown connect/subscribe/reconnect | Three cases verify repeated requests leave retained containers unchanged |
| Direct connect feed refusal | Repeated distinct rejected scope IDs leave state unchanged; remaining valid scope can still connect |
| Invalid subscription capabilities | Failed requests release worker/subscription reservations and do not retain capability, queue, callback or sequence state; valid retry succeeds |
| Worker/subscription/consumer capacity | Three additional cases repeatedly reject a second admitted subscription without changing retained state; release first and subscribe second successfully |
| Exhausted admitted retry | Saturated counter remains max_retries+1 across 12 refusals; connect does not reset it |

Retained containers inspected include epoch/retry tables, sequence keys/groups,
capabilities, invalid/loss evidence, workers/subscriptions/queues/callbacks,
latest observations, callback ownership and tracker sets. Source audit found
observation rejection paths reachable only through existing subscriptions;
their invalid/loss holds are attached to admitted identities and intentionally
remain fail-closed. Unknown/retired delivery exits allocate no request state.
Sequence detector and registry capacity checks precede insertion. No other
equivalent retained-key leak was reproduced in the audited paths. This is a
bounded targeted audit, not a claim of exhaustive operational qualification.

## Qualification and review gate

Final result: **740 passed, zero failures/errors/skips**, including all 725
prior checkpoint cases by JUnit identity comparison. Strict mypy, Ruff/format,
full import boundaries, pip check, offline lock check and locked-version
comparison passed. Both wheel builds were byte-identical; noneditable import
origin and source/wheel/installed bytes matched. Source/test hashes did not
change during qualification. Final wheel SHA-256:
`b01e20e07260a6113f4ec8f8744f4256642245ec120c46d1b25b683513718f58`.

The current qualification driver requires **740 passing cases**: all 725
checkpoint cases plus 15 new cases. It compares JUnit case identities against
the preserved checkpoint XML and checks unchanged source/test hashes during
the run. Previous accepted results/log/XML are retained as
`checkpoint-38e7ed6-*`; original before and intermediate evidence is preserved.

Final commands, outcome, wheel hash, runtime/lock/package provenance and
source snapshot are in `qualification/brahma-independent/results.json` and
adjacent logs. Builds are offline, reproducible and installed noneditable;
strict mypy, Ruff, full import boundaries and dependency checks use the existing
dedicated CPython 3.14.11 BRAHMA venv. No new dependencies are installed.

The regenerated implementation review ZIP must pass reopen/CRC/member-set,
member hash/size/disk equality, qualified-source snapshot and wheel identity
checks. Its external digest is `BRAHMA_IMPLEMENTATION_REVIEW_SHA256.txt`.

Remaining B7/B8 gates are unchanged from the independent review: authenticated
provider/mapping/recovery evidence, calibrated clocks/freshness/calendar,
terminable provider isolation, reviewed consumer/launcher contracts, Linux,
durable recovery and operational fault rehearsal. No real provider, credentials,
broker connection, archive access, activation, push, merge or other-worktree
change is authorized or performed. Stop at final independent offline review.
