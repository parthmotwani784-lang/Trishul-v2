# BRAHMA independent implementation review — 2026-12-27

> Current follow-up: [BRAHMA_RETRY_ADMISSION_CORRECTION.md](BRAHMA_RETRY_ADMISSION_CORRECTION.md)
> records the rejected-reconnect retention defect and its correction after
> checkpoint `38e7ed6`. The original product anchor `f65ff6f` and all R01–R12
> and B-D01–B-D12 corrections are preserved. Current qualification results are
> in `BRAHMA_QUALIFICATION_MATRIX.md`; the 725-case results below are the prior
> accepted checkpoint, retained as historical evidence.

Scope: owner-authorized B1–B6 review/remediation and independently achievable
B7–B8 offline work. Resume anchor `97fa2da`; actual clean starting head
`a052423` is its existing CPython 3.14.11 requalification successor. That
successor was preserved. No reset, push, merge, provider connection, credential
resolution, archive access, other-worktree modification, or activation occurred.

This report supersedes the earlier blanket PASS and completion statements in
the B6 reports. Those reports remain historical evidence. Passing static checks
or a typed dataclass did not establish the claimed runtime invariants.

## Provenance and acceptance

The governing blueprint, roadmap, project status, ADR register, migration
policy, RTK instructions and BRAHMA design/handoff were reviewed before edits.
The package is new V2 code, with the existing Data Factory Tick, contract UTC
types and Notification System intake/contracts reused. No Trishul/ROLEX source
port, dependency change, new provider adapter or second authority was added.
Changes stay in BRAHMA, its tests, boundary/qualification scripts and evidence.
The B0 design documents and original design ZIP are preserved.

Acceptance requires current evidence, complete scope binding, truthful loss,
bounded retained state and work, owned termination, and no financial authority.
Synthetic evidence qualifies these behaviors only. It cannot establish real
provider identity, venue clocks, recovery authenticity, physical durability,
Linux compatibility or operational suitability.

## Reproductions and corrections

`qualification/brahma-independent/before.xml` and `before.log` record **22
failures** against the unchanged noneditable baseline wheel, SHA-256
`ac2f49be17cc53c68d49a2004940e30e7ac9592b06f3ddcacad2cf577c03ee0a`.
These are actual behavioral probes, not inferred failures from source review.
The final regressions retain all 22 cases and add equivalent bypass and
integration cases. `final-tests.xml`, `tests.log` and `results.json` hold the
final results. Intermediate logs include failures and are not acceptance runs.

| Family | Reproduced behavior / source finding | Correction and bypass coverage |
|---|---|---|
| R01 lifecycle | Second join after timeout falsely succeeded; duplicate subscription could replace an owned worker | Retain thread and subscription ownership, prevent double start/replacement; retry shutdown, unsubscribe and reconnect without releasing blocked workers; cancel every worker before joins |
| R02 reconnect | Real repeated reconnect calls never exhausted retries because connect reset the counter | Stable connection identity excludes epoch, retry count persists, actual scope epoch must match; old callback and acknowledgement handles cannot affect replacements |
| R03 isolation | Source-symbol/config-version omitted from key; timeframe and basis could collide; wrong instrument entered queue | Complete positional JSON scope identity, bounded components, delivery checks provider/feed/instrument/source symbol/type/timeframe/basis/config/account/session; immutable public subscription properties; readiness additionally requires matching configured provider/source/canonical mapping and configuration version |
| R04 validation | Negative retry bounds, unknown environment/policies and zero queue limits accepted | Runtime configuration validation, strict integer bounds, policy ordering, mapping/provider consistency and duplicate policy rejection |
| R05 readiness | Silent registry stayed healthy; rollback revived expired evidence; empty aggregate was healthy | Read-time expiry through health/aggregate/projection and downstream projections; rollback high-water tracking; mandatory evidence coherence; empty/unsupported/inconsistent scopes cannot be fully healthy |
| R06 integrity | Future receipt, missing tick prices, boolean sequence, invalid sizes and mismatched source accepted; converter ignored mapping result | Reject malformed provenance/data, incomplete bars and account/session mismatch; converter validates full observation, provider and canonical mapping before existing Tick construction |
| R07 sequence | Missing sequence returned unknown once, but status still reported continuous; availability alone was trusted | Persistent unknown until evidenced recovery; require ordered contiguous declared semantics; feed-wide continuity and conflicting sequence identities shared across instruments; instrument scopes remain separate |
| R08 recovery | Integer-only resynchronize could clear any gap | Require bounded, complete source sequence bridge through the recorded gap, retain immutable recovery copies and bounded history; manager never automatically clears gap, invalid-input or loss holds |
| R09 loss/resources | Drop-oldest loss invisible through manager; dedup record could overwrite conflicts; sequence histories unbounded | Count every policy's loss; bound queues, sizes, dedup, scopes, consumers, callbacks, retries and recovery history; replay compares source content independently of local receipt/order counters |
| R10 notification | Shutdown retry returned success after blocked shutdown; tiny dedup cap could exceed limit; intake rejection counted as delivery; restart IDs collided | Retry termination acknowledgement, serialize publish/sentinel scheduling, exact dedup cap, bounded copied event payloads, truthful intake result and per-instance event identities |
| R11 composition | Manager status was always None; subscription callback unused | Compose existing validator/dedup/sequence/clock components into the existing manager status API; bounded drain invokes consumers outside the feed lock, retains callback ownership on blocked teardown |
| R12 qualification isolation | Existing hung-worker fixture left an infinite CPU-spinning daemon, visible in a later regression's stack diagnostic; notification test mistook intake-entry signalling for completed publisher delivery | Replace busy spin with a releasable Event barrier; retain blocked ownership/error assertions, release in finally, require successful cleanup and no owned workers; wait for the actual publisher completion counter before asserting it; rerun the combined suite from a clean process |

Some additional findings were identified by source review and then covered by
new behavior tests; the 22-case baseline reproduction is not claimed to cover
every additional finding. Earlier tests with expiry equal to observation time,
missing healthy evidence, or unbound account fixtures were corrected to valid
fixtures. Empty/unsupported expectations were strengthened to fail closed.
No baseline test was removed or skipped.

## B-D01–B-D12 matrix

| Requirement | Independent offline conclusion | Remaining gate |
|---|---|---|
| B-D01 existing A24 Brahma | Preserved; no A24 source changed; original lifecycle/feature/registry/protection regression selection retained | Approved runtime integration |
| B-D02 provider independence | Observation remains provider-neutral; only complete compatible ticks convert to existing Tick; no fabricated receipt/sequence/valuation | Real provider field provenance and symbol mapping |
| B-D03 sequence semantics | Available/unknown/unsupported distinguished; ordered/contiguous required; feed-wide vs instrument synthetic routing verified | Actual provider sequence definitions, resets and authenticated stream |
| B-D04 scope/epoch | All declared ScopeKey dimensions encoded without collisions; actual epoch and live handle enforced | Authenticated account/session/runtime bindings; no mixed-version interchange of old scope strings |
| B-D05 recovery | Gaps/uncertainty persist; offline bridge completeness verified; no automatic readiness restoration | Authenticate replay/snapshot evidence and review any reset procedure |
| B-D06 resources | Configured entry/work/size bounds enforced and targeted saturation cases run; no throughput claim | Production budgets, hostile-input process isolation and measured resource SLOs |
| B-D07 worker lifecycle | Timed-out workers/callbacks remain owned and fail teardown; successful shutdown confirms tracked worker termination | A blocking native/provider call requires separately qualified terminable isolation; no hard kill guarantee for Python threads |
| B-D08 loss/gaps | Loss visible for drop-oldest and refusal policies; readiness blocked/degraded; gap cannot disappear on reconnect | Calibrated operational gap/loss policy and consumer recovery |
| B-D09 configuration | Typed config now validates at runtime; no credential payload or store resolution; locks unchanged | Shared credential/configuration service authentication and review |
| B-D10 time | Source/receipt distinct; silent expiry and rollback tested on exposed read paths; calendar remains unknown | Calibrated per-provider skew/freshness, clock trust, approved session/calendar evidence |
| B-D11 acknowledgement | Current handle acknowledgement separate from data; neither alone establishes health; missing policy/data/sequence/time evidence fails closed | Authenticated provider acknowledgements and integrated readiness consumption |
| B-D12 authority | Existing contract consumers only; no signals, reservation, Guardian writes, dispatch or protective-path changes | Review downstream wiring without granting authority to readiness |

## B7 and B8 independently achievable work

`tests/unit/brahma/test_offline_integration.py` denies socket connections after
the Windows asyncio fixture creates its internal event-loop wakeup pair. No
provider egress is permitted inside the tests. Synthetic observations traverse
manager validation, sequence integrity, acknowledgement and freshness, then the
existing Data Factory Tick and Dashboard ModuleView schemas. A real existing
NotificationIntakeService with in-memory persistence/routing accepts a BRAHMA
event into its outbox; no dispatch worker or delivery provider is activated.
Refusing intake results are tested. This is schema/fixture integration, not an
installed multi-workstream service or operational launcher rehearsal.

The current manager is an offline, caller-driven facade: connect/reconnect do
not contact a provider or sleep/schedule retries. `backoff_deadline` reports a
bounded delay; automatic reconnect scheduling is not qualified. Observation
callbacks run only during explicit drain, outside the ingestion lock, so callers
must isolate slow drain consumers. Arbitrarily blocking callbacks cannot be
terminated by these threads and keep teardown blocked. Feed-wide subscriptions
must deliver the declared shared stream; authenticated fan-out and reconnect
topology remain B7/B8 gates.

Default internal dedup retention is 300 seconds; eviction loses old identity
conflict detection, while retained sequence/loss holds remain conservative.
Manager clock comparison currently uses zero permitted event/receipt skew, so
ordinary delayed real observations cannot establish healthy readiness. This is
a conservative offline restriction, not a calibrated production threshold.
No verified recovery adapter or automatic hold reset is provided. An offline
sequence bridge establishes consistency only; it does not authenticate origin.

| Gate | Evidence prepared here | Still required before integration/activation |
|---|---|---|
| B7 provider read-only | Deterministic tick fixtures, provenance rejection, mapping/conversion, missing/unsupported sequence, feed-wide continuity, gaps/reconnect fencing | Owner-selected provider/adapter pin, rights/entitlements, bounded read-only permission, authenticated source/session, mapping/config versions, actual acknowledgement and sequence/reset semantics |
| B7 time/recovery | Silence, heartbeat, rollback, future/invalid timestamps, gap bridge completeness, bounded history | Clock/skew/freshness calibration, approved calendar/session evidence, authenticated replay/snapshot and recovery review |
| B8 consumer integration | Existing Dashboard schema, notification intake/outbox, Data Factory Tick and original affected regressions | Agreed Launcher/Dashboard/Notification/RulesWatcher contracts and pins; isolated startup/readiness/restart/shutdown wiring and approved config/credential ownership |
| B8 operational qualification | Bounded synthetic saturation/lifecycle/failure probes; installed Windows wheel | Linux qualification, process isolation/termination, host/resource budgets, supervised lifecycle, durable evidence/recovery/rollback and integrated fault rehearsal |
| Promotion | This local review package | Independent review and explicit owner gate approval; all existing P7.7, migration, authentication, durability and historical-data gates remain |

No consumer should retain an unexpiring aggregate or use a historical
`is_healthy` property as current evidence. Use the registry/manager or the
as-of projections at the current trusted clock, and retain expiry with any
snapshot. BRAHMA health never authorizes new risk or suppresses protection.

## Qualification

Final result: **725 passed, zero failures/errors/skips** on CPython 3.14.11
Windows against the noneditable installed wheel: original 162 BRAHMA cases,
48 new regression cases, and the exact original 515 affected regressions.
Product source is pinned at `f65ff6fe87a16eb4e02154f8ff7a758f33eb4572`.
Final qualification additionally corrects the two existing test fixtures in
`test_feed.py` and `test_notifications.py`; no product source changed after
that pin. Final wheel SHA-256:
`3016107239c0bee2582fdcc9a03287c0dc18b93c13d492213eb7868c23f972f0`.
Ruff, format, strict mypy, full import boundaries, offline lock/version checks,
pip check, reproducible builds and installed source provenance all passed.
No source/test bytes changed during the accepted qualification run.

The exact commands, interpreter provenance, lock hashes, installed versions,
wheel hash/import origin, per-step exit codes and test totals are recorded in
`qualification/brahma-independent/results.json` and adjacent UTF-8 tool logs.
The reusable entry point is:

```text
rtk proxy .venv/Scripts/python.exe scripts/qualify_brahma_offline.py
```

It uses the existing dedicated BRAHMA CPython 3.14.11 venv, builds twice offline
with SOURCE_DATE_EPOCH fixed, requires byte-identical wheels, installs
noneditable with no dependency resolution, checks source/wheel/installed BRAHMA
bytes, validates every installed locked package version, and runs the original
515 affected regressions plus all original 162 BRAHMA tests and new tests.
No benchmark or provider request is part of this command.

Final disposition: stop at independent offline review. Operational deployment,
real provider qualification, cross-workstream promotion, push and merge are not
authorized or claimed by this report.
