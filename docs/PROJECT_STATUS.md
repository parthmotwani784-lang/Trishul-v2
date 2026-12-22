# Project status

## Phase 7.7 bounded orphan-capacity recovery

Local research branch `research/p77-rolling-routing`, based on `c38a8af`, now
has a bounded explicit pending-claim recovery API. Original request identity is
validated and canonical durable reconciliation precedes an atomic write-lock
absence recheck and fence. Unknown outcomes retain occupancy; committed
reservations retain canonical closure and protective-reconciliation requirements.
No age-based release, canonical authorization change or background scheduler.

Changed files: experimental benchmark arms, dependency probes, this status,
durable-rolling report notice, ORPHAN_RECOVERY.md, checksummed regression output
and evidence attributes. Reused final-slot, duplicate, partial-fill, crash,
reconciliation and protection coverage; extended the existing process-crash test
to recovery and added only recovery-specific concurrent, repeat, delayed-insert,
lost-acknowledgement, stale-evidence and authoritative-state race scenarios.
The selected regression run passed 60 tests (111 deselected) on Python 3.14.11.
Ruff, formatting and Linux-targeted mypy passed. Early assertion failures exposed
test assumptions about pending claims and fixture-clock views; corrected tests
preserve conservative occupancy. Shared-host per-request recovery observations
were 19.89-45.55 ms, not a controlled performance bound. A fresh original used
capacity after fencing; repeated recovery was empty.

See [recovery evidence and limitations](research/phase-07-7-closure/durable-rolling/ORPHAN_RECOVERY.md).
Unknown/conflicting state, stale evidence and storage failures still need retry
or investigation. Progress under indefinite lock contention is unverified.
The original review remains unchanged and untracked. No controlled benchmark,
push, main change, broker connection or production promotion. Phase 7.7 stays
open; next gate is review of explicit recovery and unresolved authority,
monitoring, fairness and physical-durability qualification. The local commit
containing this entry records the verified change; no production enforcement.


## Phase 7.7 rolling review comparison and protective release correction

Claude's `ROLLING_ACCOUNT_REVIEW.md` identifies `d1e581a` as its reviewed
commit; this follow-up started from `58b2447` on the local research branch.
The [comparison](research/phase-07-7-closure/durable-rolling/CLAUDE_REVIEW_COMPARISON.md)
classifies its entry-path, durable rotation, recovery, monitoring and timing
claims. The Python-only bypass reproduces without SQLite guard installation;
single, batch, prepared and reconciliation-retry paths did not bypass the
installed synthetic guard in full-capacity probes. The experiment remains
limited to cooperative clients of that guarded SQLite file.

The existing cancellation test was strengthened to cover flat exposure
publication before protective reconciliation: it exposed premature fixture
slot release. The Python and SQLite occupied sets now include unresolved
protective actions until reconciled or expired. An orphan pending claim remains
occupied despite elapsed time and an uncertain recovery; successful serialized
absence reconciliation fences late inserts. The focused durable selection
passed 53 tests and the broader related suite passed 293. Ruff, formatting and
Linux-targeted mypy passed. Changed files: the experimental benchmark arms,
dependency probes, this status and the research comparison and report notice.
The original review file remains untracked and unchanged. No benchmark, live
connectivity, main change, merge or promotion occurred; Phase 7.7 remains open.
The next gate is independent review and production-wide authority, monitoring,
fairness and durability qualification, not TTL-based release.

## Phase 7.7 durable rolling rotation follow-up

On local research branch `research/p77-rolling-routing`, based on `d1e581a`,
experimental SQLite rotation stores each signal's order and advances a durable
cursor once. Concurrent assignments, lost acknowledgement and process crashes
were tested; independent roster migration and long-run fairness remain open.
The previous 14 cap refusals reconstruct to ten occupied accounts, but their
raw records lacked transaction-time snapshots. The new unisolated 48-cell
diagnostic recorded ten occupied accounts for all 28 new cap refusals; 172/200
selected offers committed and replayed, and 96/96 protective actions reconciled.
One mixed four-account wave took 665.61 ms. The [report](research/phase-07-7-closure/durable-rolling/ROTATION_FOLLOWUP.md)
retains outcomes, tests reused and added, raw evidence and limitations. A related
282-test suite passed; four subsequent claim/release crash cases and the all-ten
paused and uncertain-tenth cases passed separately. Ruff and Linux-targeted
mypy passed. No controlled performance qualification, broker connectivity,
production enforcement, main change, merge or promotion. Changes are limited
to benchmark arms and runner, dependency probes, report, audit and checksummed
diagnostic evidence, and this status. Next gate: independent review and wider
monitoring, durability and fairness qualification; Phase 7.7 remains open.

## Phase 7.7 durable rolling-capacity experiment

On research branch `research/p77-rolling-routing`, fixture-only SQLite claims
and triggers require a durable capacity claim for reservation inserts through
the same guarded store. Separate-process and thread races, entry points,
original identity, acknowledgement loss, crash/restart, partial fills and
protective cancellation were tested. A stale-clock counterexample was found and
fixed by requiring empty evidence across the original request window. A
related suite passed 272 tests, plus one changed-identity test separately;
Ruff and Linux-targeted mypy passed. The [report](research/phase-07-7-closure/durable-rolling/REPORT.md)
and five raw diagnostics retain evidence and limitations. The latest
unisolated 24-cell comparison selected 100 offers: 86 committed and 14 cap
refusals, with all 48 auxiliary protections reconciled. No 100-account signal,
production authority, independent review, sustained protection, physical
durability or Phase 7.7 acceptance is claimed. The guard is only for
cooperative clients sharing the disposable SQLite store; a process able to
change its schema or claim records can bypass it. The rotation cursor remains
caller-supplied and non-durable. SQLite remains authoritative. Changed files:
benchmark arms, diagnostic runner, dependency probes, research report,
checksummed diagnostic evidence, previous report link and this status. No
main change, merge or promotion. Next gate: independent design review and
completion of fairness, integration and durability qualification.

## Phase 7.7 offline rolling-account research

Separate branch `research/p77-rolling-routing`, based on PR #28 at `3f520c6`,
contains a synthetic guarded routing experiment and tests in
`scripts/benchmark_p77_arms.py` and `tests/integration/test_p77_dependency_probes.py`.
The owner-provided standalone archive and its prior unpinned results are
retained alongside the [research report](research/phase-07-7-closure/scoped-revalidation/ROLLING_ROUTING.md).
Original `limits.py` and `cap.py` correctness checks passed under Python 3.14.11;
their output is retained. A related 238-test run passed, and the final
rolling-specific tests passed separately; Ruff and Linux-targeted mypy passed.
An explicit synthetic test proves another canonical admission entry point can
exceed the fixture's ten-account guard. The writer's unknown fence is also
process-local. The requested system-wide cap, durable coordination and complete
protective/fairness qualification remain unproven. No performance matrix was
run. The next gate is a reviewed design for global enforcement and remaining
correctness cases; SQLite remains authoritative and Phase 7.7 remains open.
Changed files are the two experiment/test files, this status, the report,
source archive and two pinned reproduction outputs. No main or production
behavior was changed; no merge or promotion was performed.

## Phase 7.7 diagnostic writer reuse after 76765f3

The optional --reuse-writer in scripts/benchmark_p77_cell.py selects a
thread-owned connection in benchmark_p77_arms.py via benchmark_integrated_guardian.py.
The tests in test_p77_benchmark.py and test_p77_dependency_probes.py cover
input parity, invalid settings, rollback, discarded connections and safety
interleavings. 29 direct checks passed using a compatibility harness.
See docs/research/phase-07-7-closure/scoped-revalidation/WRITER_REUSE.md.
All 1,600 reservations replayed. All 16 waves missed 500 ms. No promotion.
Pinned isolated timing, sustained protection and physical recovery remain open.

## Phase 7.7 encoded diagnostic after 356da7e

scripts/benchmark_p77_arms.py prepares exact immutable records before the
writer and rejects superseded authority. test_p77_dependency_probes.py covers
reader corruption and rollback. 19 local direct cases passed. See
docs/research/phase-07-7-closure/scoped-revalidation/FUSED.md and
fused-observations.csv. In the unpinned encoded trial 1,000/1,000 singleton
offers committed and replayed at 19.01 ms offer p95. Concurrent waves replayed
310/310 with 100 protections. Independent and shared 100-account waves each
replayed 100/100 but needed 2.76 s and 4.69 s. The 500 ms gate is missed.
Next gates include pinned repeatability, sustained protection, recovery and
durability. This remains a benchmark-only draft.

## Phase 7.7 offline eligibility reuse after 5115c8a

The fused benchmark in scripts/benchmark_p77_arms.py, benchmark_p77_cell.py and
benchmark_integrated_guardian.py can consume one exact eligibility plan at the
same simulated instant. Optional spawned readers are restricted to a single
uninstrumented diagnostic wave. The existing locked writer remains authoritative.
Tests in test_p77_benchmark.py and test_p77_dependency_probes.py exercise
matched inputs, proof and liability parity, invalidation, recovery and reader scope.
18 focused direct cases passed in a Python 3.12 compatibility harness. Portable
eight-reader smoke waves each committed and replayed 100/100, taking 4.72 s
independent and 5.39 s shared. These are unpinned diagnostics. The 500 ms
signal and 20 ms singleton targets, sustained protection, pinned acceptance
and physical durability remain open. No production change or promotion.

## Phase 7.7 guarded diagnostic after 46c974c

Fixed the warm-owner closure lint error in scripts/benchmark_integrated_guardian.py.
scripts/benchmark_p77_cell.py now records restart reason and checks guarded
fresh-intent outcomes after writer close. Unknown can resolve to absent or
replayed, never to conflict or continued uncertainty. Nine direct outcome
checks passed. Regression added in tests/integration/test_p77_benchmark.py.

[Non-isolated diagnostic rows](research/phase-07-7-closure/scoped-revalidation/guarded-diagnostic.jsonl)
are from direct exercise() calls on the same guarded implementation with
the closure binding moved outside the loop. Python 3.12.16, Pydantic 2.13.4,
syntax adaptation for deferred annotations and exception groups of types,
repository SQLite trace connector, fresh file copy per trial, same injected
clock for ledger and fixture, zero positions, manual policy, coherent burst,
one wave per copy. First 20 rows are uncontended singleton controls (offset
-1 means disabled); subsequent rows use offset zero, ten repeats per shape,
auxiliary protection and segmented maintenance. Times in ns. All 310 eligible
requests committed and replayed across 50 complete waves, all 100 protections
applied once and reconciled with zero observed deadline misses. Exact
liability checks passed after reopening. Singleton nearest-rank p95 was
32.016437 ms. These are local observations, not a matched baseline comparison
or controlled qualification. An earlier discarded harness attempt used
separate clocks and failed protective reconciliation. No production change.
Original gates remain open. See PR 28 for this commit and pinned CI.

## Phase 7.7 guarded admission experiment (draft PR 28, base 38dc01d)

Only the offline benchmark changes. In scripts/benchmark_p77_cell.py select
--arm guarded with the existing coherent P7.7 burst, DELETE/EXTRA, one wave,
zero positions and --matched-offset-ms 0. Use --uncontended without an offset
for the singleton control. Account counts 1, 5, 10 and 100 are supported.
scripts/benchmark_integrated_guardian.py records account registration before
signal generation in preparation.before_signal_ns. Eligibility, signal-specific
preparation, waiting and refresh remain timed. scripts/benchmark_p77_arms.py
uses up to two preparation workers, or inline preparation for one portfolio. Inside
BEGIN IMMEDIATE, portfolio membership and prepared versions are checked before
the original reservation operation. Only a confirmed superseded projection
before authorization returns to preparation under the original deadline.
A Guardian veto is terminal. An unknown commit still fences further intake.
No ledger, protection, retry policy or production backend change.

Local non-isolated diagnostics used Python 3.12 with syntax adaptation and
direct invocation of 69 dependency probe cases, including guarded child exits,
duplicate, expiry, veto, publication during queueing, lost acknowledgement,
capacity and bounded protection. All passed across runs. This is not locked
wheel acceptance. tests/integration/test_p77_dependency_probes.py contains
the new probes. tests/integration/test_p77_benchmark.py compares the guarded
cell's matched inputs with baseline and scoped on the pinned CI runtime.

A first cold trial returned one unknown protective result with ten shared
accounts. An early 100 independent trial expired 32 offers. After revisions,
one zero-offset wave per 1/5/10 cohort shape reserved 31/31 with ten single
protective effects. A 100 independent wave reserved 100/100 in 5596.81 ms,
including 1941.85 ms for offer construction and eligibility. Uncontended
singleton offer-to-commit was 64.33 ms in one sample. These results are
diagnostic only. A 100 shared trial expired 15 of 100. The follow-up
schedules one head per portfolio and refreshes peer data on demand. Fourteen
guarded probe invocations passed after the change. A subsequent shared
100-account diagnostic failed a local assertion that assumed every non-success
was absent, including uncertain outcomes. Its exact status pair was not
captured. Keep this unresolved until independently reproduced with explicit
reconciliation by outcome. A subsequent direct rerun with reopened ledgers
reserved and replayed 100/100 shared (6451.16 ms) and 100/100 independent
(4308.61 ms), each with two single protective effects. No unknown was
observed in that rerun. Next gates are repeated pinned safety and admission,
20 ms singleton p95, 500 ms complete 100-account signal, sustained protection
and physical durability. Phase stays open. Commit and CI status on PR 28.

## Phase 7.7: benchmark-only preparation lane correction

The existing readiness experiment now isolates cache refresh lanes by account,
preventing unrelated hashed-lane collisions from blocking preparation while
retaining canonical authorization and shared portfolio coordination. The forced
collision failed on the prior source and passed after this correction; the 59
dependency probes and 129 benchmark, Guardian shadow and unit regressions
passed against the current worktree. Ruff and Linux-targeted mypy passed. The
[research note](research/phase-07-7-closure/scoped-revalidation/CACHE_LANE_COORDINATION.md)
records scope and limitations. Changed files: `scripts/benchmark_p77_arms.py`,
`tests/integration/test_p77_dependency_probes.py`, the research note,
`HANDOFF.md` and this status. This experimental fix is not activated in the
canonical ledger. It has no controlled performance evidence and does not
explain the baseline's observed refusals. SQLite and all risk and protection
checks remain authoritative. Phase 7.7 and all original acceptance gates
remain open; controlled timing requires owner confirmation of a new window.

## Phase 7.7: monitored matched database comparison, 2026-12-21

Owner-approved source `e2ceee9` completed 50 balanced paired cells; all
workload envelopes were classified disturbed. Both backends admitted 240/310
eligible offers and completed 0/50 waves. Original intent decisions, proof,
duplicate and liability comparisons matched; 100 protective requests per
backend committed without recorded fixture deadline misses. PostgreSQL had
higher measured latencies in this particular disturbed workload. Independent
checks verified all cell integrity markers and all 457 archived file hashes.
The [evidence report](research/phase-07-7-closure/postgres-approved-window-20261221/REPORT.md)
records preflight, results, recovery, resource-sampling limitations and prior
attempts. Changed files are this status, `HANDOFF.md` and the new report,
checksums and evidence archive. No execution code, production authority or
dependencies changed. Windows and Ubuntu hosted checks passed on the measured
source. SQLite remains authoritative; Phase 7.7 and the uncontended singleton,
100-account, sustained-protection and physical-durability gates remain open.

## Current status - accepted consolidated offline baseline

The owner accepted [PR #25](https://github.com/parthmotwani784-lang/Trishul-v2/pull/25)
strictly for synthetic offline use on 2026-12-18. Main incorporated reviewed
head `39b5291fbb2cdb6403af311c8212004370708724` through merge commit
`f0458848003cc5e9404f9d78e1d18bd292673038`. Its first parent is the reviewed
base `5f1c456` and its tree matches the reviewed head. The frozen PR #18-#24
source references, canonical V11 at `16150c3`, Python 3.14.11 and dependency
pins were preserved. The Prop Firm Simulator remains an independent
workstream. Its worktree was untouched.

Windows 2025 and Ubuntu 24.04 each passed 739 installed-wheel tests and 187
frozen V11 tests on the reviewed PR head and again on the merge commit.
The matrix used pinned CPython 3.14.11 and also checked reproducible wheel
builds, installed schemas, Ruff, strict mypy and import boundaries.
[Reviewed head CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50166476154)
and [merge commit CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50168372015)
record the hosted evidence.

The baseline includes the P7.7 risk ledger and Guardian controls, SHIVA
simulated execution, the A24 signal-to-execution lifecycle and its protective
and reconciliation paths, frozen V11 research and Night Backtester, local
notification delivery and the scoped read-only Dashboard. A unified offline
launcher manages fixture startup, recovery, observability and shutdown. A24
keeps protective authority in Guardian and exit ownership with the original
strategy version.

Open acceptance gates cover P7.7 capacity and latency, historical data
provenance and validation, legacy and mixed-version migration and rollback,
authenticated market data, venue evidence and production Dashboard access,
physical durability, external notification idempotency and uncertain-effect
reconciliation, and production resource and process isolation. The fixture
checks qualify synthetic behavior. Live trading, real broker connectivity,
production deployment and strategy promotion remain outside the approval.

The next gate is owner selection and authorization of a bounded workstream.
The recommended order is P7.7 safety and performance evidence, then
historical-data validation and migration rehearsals, then durability,
external notification reconciliation and production isolation. Review
authentication and any later rollout separately.

This acceptance record changes only `HANDOFF.md` and
`docs/PROJECT_STATUS.md`. For fixture rollback, restore a compatible wheel
and copied store, then reconcile outstanding original effects before resuming.

## Historical record

Dates and next-gate statements below describe the delivery at that point.

## 2026-12-18 - PR #25 independent review

The consolidated offline candidate was the active review scope. The review
started at `9514636`. Required gates are the installed-wheel and frozen V11
suites on pinned Python 3.14.11, scope and recovery evidence, and independent
offline review. Production, migration, authentication, deployment, physical
durability and P7.7 performance approvals remain open.

Remediation is recorded in commit `39b5291`. Updated the offline
launcher, observer and research supervisor, Dashboard models/scope,
notification dispatch, manager and SQLite store, and the corresponding
failure-injection tests. The six R25 findings and review extensions for
notification expiry/cancellation and Dashboard scope are recorded with
source references in [the independent review](PR25_INDEPENDENT_REVIEW.md).
The Guardian, risk ledger, SHIVA, A24 and frozen V11 sources are unchanged
by this review. PR ancestry and source pins were checked against GitHub.

The focused Windows CPython 3.14.11 selection passed 51 tests. Full local
acceptance passed 739 installed-wheel tests and 187 frozen V11 tests. Ruff,
strict mypy, import boundaries, installed schemas and two identical wheel
builds passed. This local run used the standalone acceptance script. The initial
hypothesis tests reproduced the reviewed behavior before the fixes. The
decision gate was owner acceptance of the remediated synthetic candidate.
The draft PR tracked exact-head hosted acceptance. Rollback requires the
reviewed wheel and a compatible copied fixture store plus reconciliation of
outstanding effects. The Prop Firm Simulator worktree remains independent.

## 2026-12-18 - Consolidated offline integration candidate

Owner authorized the integration of PRs #18-#24 from `94d4f8c`. This delivery
commit on `integration/consolidated-offline-18-24` inherits #18 `d0e09a9`,
#23 `9cef4ff` and #24 `eabd61f` exactly once. It reuses the canonical V11
source at #19 `16150c3`, Dashboard #20 `c59dcc6`, Notifications #21
`05ef3ea` and Night Backtester #22 `7031ee7`. Frozen inputs were checked
against their Git trees and remote refs. All V11 Python files match the
frozen source manifest. The Prop Firm Simulator workstream remains separate.

Changed the packaging manifest, lock and acceptance scripts, integrated
`src/night_backtester` and its tests, ported `src/trishul/dashboard` and
`src/trishul/notification_system` with scoped corrections, and added
`src/trishul/offline` for fixture startup/shutdown, research supervision,
notification delivery and Dashboard snapshots. Changed A24 Decision Engine
only to stop new entries during shutdown and expanded the synthetic
regressions, import checker and handoff.

The candidate fixtures exercise market signal, protected dispatch, lost
acknowledgement lookup, reconciled fill, restart, scoped Dashboard visibility
and independent durable notification delivery. Claims, recipient retries,
recorded successes and uncertain effects are verified separately under
competing workers and restarts. The installed research process consumes the
same pinned V11 source, using a distinct process, store and bounded job.
The existing protective and version-ownership tests remain in the regression
matrix. These are fixture results, including the bounded worker separation.

Local Windows CPython 3.14.11 verified the locked wheel bundle (25 wheel
hashes), reproducible builds, installed schemas, Ruff, strict mypy and import
boundaries. The installed consolidated suite passed 728 tests. The frozen
V11 suite passed 187 against that same installed wheel after staging the
risk-sizing oracle fixture required by the unchanged V11 test. Hosted
Windows/Linux acceptance is tracked on the consolidated draft PR.

Next gate is independent offline review of the draft PR. Retain the open
P7.7 capacity and latency targets, historical data validation, real
market and venue authentication, legacy and mixed-version migrations,
physical durability, production resource isolation and external notification
idempotency. Review deployment scope, production authentication and any
phase promotion separately. Roll back with a prior compatible fixture
store copy and wheel, then reconcile outstanding original effects. No live
connectivity, deployment, promotion or merge was performed.

## 2026-12-18 - A24 freeze and consolidated integration planning

The owner froze the reviewed synthetic A24 lifecycle at
`eabd61f7bcbd2d60b984b27ba1f9f8d462df913a` on PR #24. Hosted Windows 2025
and Ubuntu 24.04 each passed 574 installed-wheel tests on Python 3.14.11.
The PR description now records the completed lifecycle and the exact check
run. [Hosted CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50150856219)

This documentation commit on `docs/pr18-24-integration-plan` updates
`HANDOFF.md`, adds `docs/INTEGRATION_PLAN_PRS_18_24.md` and records this
status. The freeze task checked Git ancestry, branch pins, four shared V11
source files, current PR check records, Markdown links and whitespace. It
ran no new runtime tests. The plan documents package and lockfile conflicts,
notification retry/claim gaps, and a proposed offline startup order. Those
corrections and the unified launcher await authorization. The outstanding
P7.7 performance, migration, operational isolation and venue evidence gates
remain open. The next gate is owner review of the integration plan.

## 2026-12-18 � A24 synthetic lifecycle milestone

PR #24 resumed at `2bfc2bf`. The commit containing this entry integrates
the frozen V11 evaluator and fixture feature journal with Decision Engine,
Guardian's protected reservation transaction and SHIVA's synthetic venue.
The reservation binds exact signal acceptance and authorization. SHIVA records
the stop and take with its durable acknowledgement before accepting fills.
The managed ledger requires the exact fixture witness for integrated A24
reports. The runtime applies fills and closes from verified receipts in order
and recovers them with the corresponding feature events after restart.
Lost acknowledgements resolve by lookup of the original effect.

The bracket and original strategy version own the synthetic position across
revocation and upgrade. Stop, take and strategy close use Guardian's existing
reviewed reduction path with a separately verified and reviewed exposure pair.
Recovered protective receipts require reviewed reconciliation before restoring
strategy position state. The fixture version retains conservative ledger
liability accounting after reduction and needs the original immutable strategy
definition for replay.

Changed `src/trishul/a24/{decision,features,lifecycle,protected_reservation,protective_exit,registry,runtime}.py`,
`src/trishul/shiva/{execution,protected_fixture,simulator}.py`,
`src/trishul/risk_authority/{guardian,ledger}.py`, `src/strategy_v6.pyi`,
`scripts/check_boundaries.py`, `tests/unit/test_a24_{lifecycle,protected_reservation}.py`,
`tasks/CURRENT_TASK.md` and this status. Source provenance is frozen V11
`16150c3`, frozen SHIVA `9cef4ff` and the A24 contract commits on PR #24.

Focused Windows Python 3.14.11 verification covered V11 signal parity,
partial and complete fills, cancellations, lost acknowledgements, unwitnessed
fixture report rejection, modified coverage, restart, both price triggers and
original-version strategy exits. A blocked subprocess holding a separate
research store did not prevent the synthetic lifecycle from completing.
The Windows acceptance script on pinned Python 3.14.11 and uv 0.13.14
verified 22 wheel hashes, checked Ruff format/lint, strict mypy, import
boundaries and schema reproducibility, built identical wheels twice and
passed all 574 installed-wheel tests. The standalone local acceptance run
used the script without the hosted Windows firewall wrapper. PR #24 records
the separate hosted acceptance results for this commit.

The research fixture gives evidence of workflow independence. OS resource isolation and
production performance remain unverified. Mixed-version migration and real
venue authentication remain gated. Keep all P7.7 gates. The next gate is
independent offline review on PR #24. Use the pre-milestone checkout and a
separate pre-milestone fixture store for rollback.

## 2026-12-18 — A24 lifecycle evidence (partial)

On PR #24 at `0182e7a`, protected reservations now atomically persist the
exact intent, protection and Guardian-clock authorization time in
`a24_authorization_evidence`. Replay refuses missing or changed evidence.
Changed files: `src/trishul/a24/protected_reservation.py`,
`tests/unit/test_a24_protected_reservation.py`, and this status. The commit is
the commit containing this entry. On Windows with locally available Python
3.15, `PYTHONPATH=src;research/backtesting python -m pytest -q
tests/unit/test_a24_protected_reservation.py` passed 4 tests; Ruff check on the
two Python files passed. The first test attempt exposed two fixture/replay
issues which were corrected before the passing run. The project-pinned Python
3.14 and hosted CI were not tested in this task.

This is only ledger evidence, not the requested lifecycle integration: signal
acceptance, proven submission, V11 feedback application, ordered replay and
restart validation remain unimplemented. Existing reservations without this
new evidence fail closed on protected reservation replay. Protected dispatch
and runtime restart remain disabled. The next gate is completing and testing
the lifecycle integration, followed by independent review; no phase promotion.

## 2026-12-18 — A24 verified feedback reading (incomplete)

Added bounded recovery reading of the existing synthetic feedback journal.
Each decoded record is rechecked against its account, strategy, sequence,
protection binding, intent, reconciled receipt and digest; over-limit histories
and inconsistent records fail closed. An empty journal does not establish a
flat position. Focused Windows A24, SHIVA, Guardian and import-boundary
regressions passed 141 tests; Ruff, strict mypy and import boundaries passed.

Runtime recovery is not enabled: V11 requires ordered signal acceptance,
authorization and submission transitions before fills, but the current
feedback journal contains only reconciled execution receipts. Safe recovery
requires durable lifecycle evidence and ordering, not inferred events. SL/TP
simulation, version-fenced exit ownership, end-to-end coverage and research
resource isolation also remain unfinished. Preserve the existing dispatch and
restart holds and all Phase 7.7 production gates. PR #22 is deferred until A24
is complete as ordered by the owner. Roll back by reverting this task commit;
hosted CI status is recorded on PR #24.

## 2026-12-18 — A24 atomic protection and synthetic feedback, in progress

The offline Guardian ledger now supports an atomic protection binding together
with its existing reservation, intent and outbox transaction. It validates
account, signal, exact risk entry and stop, and proposed quantity, rejects
divergent replay, and checks Guardian expiry after binding. SHIVA refuses
dispatch for these bindings pending protective simulation. An additive journal
records sequenced fixture feedback only when the exact protection, intent and
report are already present in the ledger. It rejects gaps, event reuse and
divergent replays; fixture restart and partial-fill evidence are tested.
Windows local regression: 566 tests passed, including 87 focused SHIVA,
Guardian and binding/journal tests; Ruff, strict mypy and import boundaries
passed. Hosted results for this commit are tracked in PR #24.

Changed: `a24/protected_reservation.py`, `a24/feedback_journal.py`, SHIVA's
claim guard, import-boundary rules and tests, status and handoff. These changes
do not complete simulated SL/TP execution, runtime recovery, original-version
exit ownership, end-to-end signal processing or research/live isolation. Entry
and restart remain held. Synthetic database checks do not authenticate a real
broker. Phase 7.7 performance and all production gates remain open. Revert the
task commit to roll back; preserve the frozen base and existing safety gates.

## 2026-12-17 — A24 contract approval and partial implementation

The owner approved additive versioned protection and feedback contracts and
offline migration. `contracts/strategy_protection.py` carries the account,
unchanged signal/strategy identity, event sequence and time, feature digest,
exact reference/stop/take prices, and rational proposed quantity; the runtime
can produce evidence for an outstanding exact signal. `strategy_feedback.py`
validates a scoped intent and synthetic execution report. These records grant
no authorization and the evidence digest does not authenticate a broker.
Local Windows regression: 562 tests passed; the updated focused contract test
passed separately after its final assertions. Ruff, mypy and import boundaries
passed. Hosted Windows/Linux CI is recorded in PR #24. Contract round-trip,
mismatch and partial-fill fixtures were exercised locally.

Not complete: atomic binding with Risk Authority reservation/intent/outbox,
SHIVA protective coverage, durable witnessed feedback and reconciliation,
restart recovery, original-version exit ownership, full end-to-end processing,
and measured research/live resource isolation. The fail-closed entry and
restart holds remain active. No broker or production gate is satisfied. Prior
P7.7 performance, migration, authenticated evidence and Guardian requirements
remain mandatory. Roll back this incremental change by reverting its commit;
preserve PR #24's prior fail-closed baseline and frozen upstream branches.

## 2026-12-17 — A24 offline integration (draft, not accepted)

The owner authorized synthetic A24 integration in an isolated worktree based on
SHIVA PR #23 at `9cef4ff`; V11 PR #19 and Dashboard PR #20 remain frozen. The
working branch incorporates exact V11 feature and strategy sources and adds
bounded market coordination, a feature journal/cache, a synthetic strategy
registry, runtime and decision adapter. Feature history is replayed; runtime
restart is deliberately refused until durable strategy feedback is available.
Entries containing V11 protective proposals are refused before risk or broker
effects because current execution contracts cannot carry them. Exit ownership,
reconciled strategy feedback and end-to-end execution are not demonstrated.
See `adr/A24-protective-feedback-contract-proposal.md` for the proposed decision.

Nonblocking cached reads do not prove operating-system resource isolation;
SQLite and CPU contention, authenticated approvals, real feed sequencing,
durable protective coverage, all P7.7 safety/performance gates, and hosted CI
remain open. No production deployment, broker connection, real order, merge or
phase promotion is authorized. Local Windows checks: 556 tests passed, followed
by 39 import-boundary tests after adding six boundary cases; Ruff lint and
formatting, strict mypy and import boundaries passed; a wheel build succeeded.
Hosted results are recorded in the draft PR when available.
Initial Linux CI ran 561 tests successfully and failed the V11 provenance hash
check due to checkout line endings. The corrected check hashes canonical LF
content, verified against the frozen Git blobs; its 11 local tests passed.
Rollback is to the unchanged SHIVA base; do not remove its risk or Guardian gates.

Updated 2026-12-12. Phases 0–5 accepted (Phase 5 offline prototype); Phase 6 authorized. Historical data acquisition remains separately gated.

| Item | Status |
|---|---|
| Initial architecture | Proposed baseline; core owner decisions recorded |
| Phase 0 Codex static audit | Reported complete; 12 reports accessible on GitHub |
| Phase 0.5 source review | Second static inspection complete for D01–D16. Documentation accepted; runtime verification pending. |
| ADR A01–A10 | Directions approved; detailed gates pending. |
| Phase 1 | Accepted and merged |
| Phase 2 | Accepted and merged through PR #2 |
| Phase 2.5 | Accepted and merged through PR #3 |
| Phase 3 | Software accepted and merged; P3-D historical acquisition remains open |
| Phase 4 | Accepted and merged |
| Phase 5 | Accepted offline prototype and merged |
| Phase 6 | Authorized offline |
| Phases 7–16 | Blocked by preceding gates |
| Runtime tests / latency | Offline contract workload measured in Phase 2.5 |
| Demo/live execution | Not authorized |

Current gate is Phase 6 offline development and review; P3-D continues independently.

## 2026-12-11 — Governance review

The owner authorized review and publication of the six governance documents. This task's commit contains `AGENTS.md`, `docs/MASTER_BLUEPRINT.md`, `docs/ROADMAP.md`, `docs/ARCHITECTURE_DECISIONS.md`, `docs/MIGRATION_POLICY.md` and this status entry. The commit hash and GitHub verification are recorded in the completion report. All 12 Phase 0 reports were preserved.

Checks completed before staging included reviewing all six documents, comparing both source pins, all seven migration classifications and A01–A10 against the audit, and checking the audit reports against the prior Git commit. GitHub confirmed `main` as the default branch and the repository is public. The source findings were not independently reproduced. This documentation task ran no application tests, platform tests or latency benchmarks.

### Differences and ambiguities for owner review

- **XAUUSD units.** The blueprint proposes a $0.10 display pip. D03 describes a legacy path whose own convention was $0.01. The audit establishes the need for broker-specific metadata. The proposed display unit and its separation from broker tick size, stop distance, costs and P&L need an approved contract and fixtures. [Blueprint](MASTER_BLUEPRINT.md) · [Defect D03](migration/05_verified_defect_register.md#verified-defect-register)
- **Reservation and intent durability.** The execution sequence places a reservation before the durable intent. It leaves open whether the reservation, intent and outbox write share a transaction, and how recovery handles a crash between writes. Resolve this under A01 before relying on the execution flow. [Blueprint](MASTER_BLUEPRINT.md#execution-flow) · [Audit decisions](migration/10_open_architecture_decisions.md)
- **Gate taxonomy and promotion.** The proposed ten gates replace the legacy sequence described in the audit. Approve the mapping for statistical significance, Monte Carlo and portfolio-fit evidence, locked holdout access, thresholds and forward paper duration under A06. The roadmap groups demo, paper and canary in Phase 15. Define each environment and its permissions under A05/A07, including whether canary is restricted to demo. Phase 16 remains a readiness review. [Roadmap](ROADMAP.md) · [Component comparison](migration/03_component_comparison.md)
- **Benchmarks and storage.** The roadmap proposes 1/5/10/25/50/100 simulated accounts. Audit benchmark P1 proposed 1/8/32 accounts across position counts. Decide which workloads remain mandatory and define the review criteria for the SQLite candidate, including durable recovery and shared-budget contention. Performance objectives remain pending measurements. [Roadmap](ROADMAP.md#benchmark-protocol) · [Performance review](migration/07_performance_review.md) · [Decision register](ARCHITECTURE_DECISIONS.md)
- **Migration evidence.** The policy requires a license and behavior-change record for each port. The historical matrix has no dedicated fields for either. Capture that evidence in future port records while preserving the audit matrix. Verify source and data licensing before reuse. [Migration policy](MIGRATION_POLICY.md) · [Audit matrix](migration/06_file_level_migration_matrix.csv)

The blueprint and roadmap remain proposed. The next gate is independent Phase 0 source review and explicit owner ratification of the applicable ADRs and acceptance fixtures. Phase 1 remains unauthorized.

## 2026-12-11 — Phase 0.5 verification and closure package

Owner authorized the second static pass, proposed architecture resolutions, Phase 1 specification and documentation publication. This task adds ten individual A01–A10 ADRs under `docs/adr/`, two closure reports, the foundation specification and the benchmark protocol. It updates this status entry and records delivery in the repository task log. The commit hash and GitHub verification are in the completion report. The blueprint, roadmap, architecture register, migration policy, agent instructions and original 12 audit reports were preserved.

- **Source checks run.** Read-only `git status`, `git rev-parse`, `git ls-tree`, `git cat-file --batch`, `git show` and scoped `git grep` verified both clean pinned reference checkouts, exact source ranges and selected licensing notices. Before/after SHA-256 fingerprints over relative paths and file contents matched. Neither source repository was changed.
- **Documentation and synthetic checks run.** Standalone Python assertions verified 14 new documents, internal links, ten PROPOSED markers and 16 defect entries. Arithmetic/data examples for D01, D02, D03, D04, D07, D08, D09, D13 and D15 passed as written. No reference code, application suite, platform, broker connection or benchmark ran. The second source review produced 14 verified and two partially verified findings. [Verification](migration/12_phase_zero_verification.md)
- **Blockers and next gate.** Owner approval and applicable ADR/fixture ratification are pending. Confirm component-specific rights before copying Trishul or ROLEX code or data. Broker semantics, platform identity, authorized runtime recovery, contention and latency still require evidence. The XAUUSD display rule, atomic dispatch transaction, workload grid and deployment/validation resolutions are proposals. Phase 1 remains unauthorized. [Closure](migration/13_phase_zero_closure.md) · [Foundation specification](specifications/PHASE_01_FOUNDATION.md) · [Benchmark protocol](benchmarks/BENCHMARK_PROTOCOL.md)

## 2026-12-11 — Phase 1 foundation delivery

Implemented the authorized offline package, locked toolchain, deterministic fixtures, handoff guide and Windows/Linux CI. The local Windows run verified dependency hashes, denied an empty wheelhouse, built the same wheel twice, and passed Ruff, mypy, import boundaries and all 19 installed-wheel tests with zero skips. The local environment did not apply OS-level network denial. Hosted runner isolation and build evidence are tracked by the PR checks. The detached rollback rehearsal verified the unchanged baseline. Original Trishul and ROLEX and the Phase 0 reports were preserved. The delivery record contains changed paths, commands, versions, hashes and outstanding acceptance evidence. [Delivery record](../tasks/completed/P1.md) · [Development guide](specifications/PHASE_01_DEVELOPMENT.md)

Phase 1 exit approval and Phase 2 authorization remain pending.

## 2026-12-12 — Phase 2 core contracts delivery

Delivered the owner-authorized offline contracts, clock and persistence ports, versioned schema catalog and 15 synthetic examples. Locked Pydantic and its transitives, preserved the Phase 1 checks and added an installed schema reproducibility check. Local Windows acceptance passed Ruff, mypy, import boundaries, two identical builds, and all 98 installed-wheel tests with no skips. The empty bundle was rejected and the detached rollback baseline passed all 19 Phase 1 tests. The local run did not enable OS-level egress controls. Hosted Windows/Linux isolation and CI evidence are tracked in the PR checks. The delivery record includes commands, dependency provenance, digests and limits. [Contract specification](specifications/PHASE_02_CONTRACTS.md) · [Delivery record](../tasks/completed/P2.md)

No runtime storage, risk rules, broker integrations or Phase 3 work were implemented. Phase 2 exit approval and Phase 3 authorization remain pending.

## Task log template
- Phase/task ID and authorization:
- Date / owner / agent:
- Source pins and ADRs:
- Changed files / commit:
- Tests run (commands, results):
- Evidence / metrics:
- Blockers / risks / deviations:
- Gate status and owner approval:
- Next proposed task:


## Owner authorization — 2026-12-11

A01–A10 architecture directions approved. Phase 0 documentation gate accepted for limited Phase 1 offline foundation. Owner authorizes Python 3.12, src layout, uv, setuptools, pytest, Ruff, mypy, Windows/Linux CI and required foundation dependency installation. Exact compatible versions to be pinned and documented. No source ports until rights verified; synthetic fixtures only. Detailed risk policies, runtime evidence, storage selection, platform topology and deployment remain gated. No broker connections or orders. Phase 2 requires separate approval.


## Owner acceptance — Phase 1
Owner accepted Phase 1 and authorized Phase 2 core contracts/events with Pydantic and required offline tests. Reviewed head c53d06e75d3ea49dfadd3eae6209997f3e07bfb0; CI run 48844863938 successful on Windows/Linux; PR #1 merged at 55930f597bb5c93128f6cf5ebc8883c88dcde4df. Windows egress rules are executable-scoped, not a production sandbox. Cross-platform wheel byte identity not established. No broker connections, legacy ports or later phases authorized.


## Owner acceptance — Phase 2 / Phase 3 authorization
Owner accepted Phase 2 reviewed head 08a126148ab4ff1f95fabca5ec90d96ff56fab53, CI run 48851063867 passed both hosts, PR #2 merged at 8050b033e391ed712fd0de5631f7232be18f68ca. Owner authorized revised Phase 3 with DuckDB, PyArrow, Parquet, required dependencies, bounded Dukascopy pilot and offline MT5 collector testing. No actual MT5 connection, bulk download, trading, legacy ports or Phase 4 authorized. Hosted CI evidence pertains to reviewed head; merged tree not independently retested. Historical status statements superseded by this record.


## 2026-12-12 — Phase 2.5 runtime modernization delivery

The owner authorized corrections on PR #3 and paused Phase 3. The correction pins standard CPython 3.14.11 and uv 0.13.14 with platform-specific archive hashes. It removes the obsolete workflow and staging script, restores the approved Pydantic-only runtime and import policy, and regenerates the lock for Python 3.14. The reviewed lock retains the Phase 2 package versions. The contract sources, schemas, fixtures and acceptance controls match the accepted scope.

**Local Windows evidence.** The pinned archive passed SHA-256 verification, and the standard interpreter reported SQLite 3.55.0. The fresh acceptance environment verified 19 candidate wheel hashes, rejected an empty wheelhouse, installed only hashed binaries offline, and passed Ruff formatting/lint, strict mypy on 17 files, import boundaries, reproducible wheel builds and installed schema generation. The installed suite collected and passed all 98 tests with zero skips. The local command used uv offline flags. The hosted Windows egress and Linux namespace results belong to the exact PR head and are linked from the PR's delivery evidence.

**Deterministic benchmark.** On one Windows 11 x86-64 host (Intel Core i5-9300H), run `<venv-python> -I -B scripts/generate_contract_schemas.py --benchmark` against the installed Phase 2 and Phase 2.5 wheels with Pydantic 2.14.4 and pydantic-core 2.50.5. Seven alternating pairs used fresh processes, 100 warmup passes and 1,000 timed passes over the same 15 fixtures. Each timed sample validated, serialized and hashed 15,000 contracts. Startup, fixture reads and warmup were outside the timer. Every run produced SHA-256 `bc13e1ba47b25017310d67b46f9e6244bfcff7ee22d3be17e9133cd343a98486`.

| Runtime | Median | Range | Elapsed seconds in sample order | Bundled SQLite |
|---|---:|---:|---|---|
| 3.12.16 | 3.642 s | 3.331–3.820 s | 3.642, 3.331, 3.820, 3.648, 3.640, 3.654, 3.481 | 3.53.1 |
| 3.14.11 | 3.831 s | 3.703–4.902 s | 3.703, 4.902, 3.710, 3.831, 4.013, 3.805, 4.292 | 3.55.0 |

The 3.14.11 median was 5.2% higher on this workload. The ranges overlap. CPU frequency and background load were uncontrolled, and each interpreter uses its own native Pydantic core build. This measures local synthetic contract handling and does not establish production or end-to-end latency.

**Review and rollback.** Main's accepted 3.12.16 baseline is `d879676bd9b669ea4b809def1bf67cf9284ccb01`. Use an isolated checkout at that commit and its own lock and toolchain to rehearse rollback. Further stack evaluation, distribution-specific security updates and Linux benchmark measurements remain outside the executed local evidence. The PR remains in independent review, and Phase 3 stays paused. [Compatibility audit and rollback](specifications/PHASE_02_5_RUNTIME.md) · [PR #3 and hosted checks](https://github.com/parthmotwani784-lang/Trishul-v2/pull/3/checks)


## Owner acceptance — Phase 2.5 / Phase 3 resumption
Owner explicitly accepted reviewed head bb1a2bb3a41a77bae28afa9fcf46e81b4d26b288; CI run 48882019375 passed Windows and Linux (98 tests each, zero skips, offline isolation). PR #3 merged at 1e38d65dcc686c2640f7b4d06bf546af5b7dc606. Standard CPython 3.14.11 and uv 0.13.14 are the accepted baseline; 3.12.16 rollback d879676bd9b669ea4b809def1bf67cf9284ccb01. R01 provisioning, R02 obsolete workflow, R03 premature dependency scope resolved. Review limitations: no independent local rerun or exhaustive lock/upstream audit; merged tree acceptance required before P3. Benchmark median 3.831s vs 3.642s (+5.2%, overlapping ranges, uncontrolled load); no production latency conclusion. SQLite Windows 3.55.0 vs Linux 3.45.1 requires review before ledger; LEAN engine runtime compatibility pending; platform-specific interpreter builds and executable-scoped Windows egress are not production sandbox guarantees. Owner resumes P3 under previously approved real-data scope only. No live MT5, bulk download, trading, legacy ports without rights or Phase 4. This record supersedes earlier paused/review status.

## 2026-12-12 — Phase 3 Data Factory implementation

Phase 3 adds a bounded Dukascopy archive coordinator and private operator command, a mock-only MT5 history port, exact quote normalization and source mapping, a content-addressed Parquet store with offline DuckDB queries, causal session bars, feed comparisons and incremental recovery. The new test suite covers acquisition limits, quote and session quality, deterministic publication and storage recovery with synthetic fixtures. The Phase 2 contracts and original migration reports are preserved. The unfinished Phase 3 files were inventoried and integrated by copy from the original checkout.

**Baseline and local acceptance.** Before implementation, the merged-main tree at `1b2ddc5a807d7ec880fb564e61dcce160f3197a6` passed all 98 installed-wheel tests with the accepted CPython 3.14.11 and uv 0.13.14. The candidate passed all 132 installed-wheel tests with zero skips in a fresh Windows environment. It verified 22 wheel hashes, rejected the empty wheelhouse, synchronized hashed binary-only dependencies offline, and passed Ruff, strict mypy, import boundaries and schema verification. The two Windows builds produced SHA-256 `a5aafce80676213536e4396734a8dee030e4f71938b6d23f57d25e33c475c6c4`. The local run used uv offline options. Hosted Windows executable egress and Ubuntu network namespace evidence will be recorded on the PR for its exact head.

**Real-data gate.** The provider guide establishes a Requester Pays route. Project-use and storage rights, attribution, billing authorization, actual date coverage and the gold encoding scale remain open. The task performed zero market-data requests and no terminal connections. Real coverage, gaps, throughput and disk estimates await a permitted pilot. Offline implementation delivery does not constitute Phase 3 exit approval. Phase 4 remains blocked. [Implementation, pilot limits and rollback](specifications/PHASE_03_DATA_FACTORY.md)

## 2026-12-12 — Phase 3 HTTPS correction

Integrated GitHub main's owner instruction and acquisition audit into the existing PR #4 branch. Inspected Trishul at `ffa5c16afaa405b4d8b0b82f664d92a33c4bacea`, including `bridges/mt5/data_pipeline/dukascopy_downloader.py`, `backfill_historical.py` and `daily_update.py`. Inspected ROLEX at `afd70cbd031de741c72e7cb04969a99904ffc0ca`, including the Stage 9 CSV exporter and the Stage 10 and Engine 6 history fetchers. Both reference checkouts were clean. The external `Downloads/DUKASCOPY_ALL_MARKETS_M1` path was absent. Searches of the local profile and relevant locations found neither the external directory nor `download_all_dukascopy.py`, so its version and behavior remain unknown. No source code was copied. [Pinned acquisition audit](migration/12_legacy_data_acquisition_audit.md)

The refactor defaults to the historical hourly HTTPS route and keeps daily Requester Pays explicitly selectable and inactive. The audit identifies incorrect decompression and time decoding in the old Trishul downloader and incomplete gap and identity checks in the ROLEX readers. The V2 path uses bounded hourly LZMA decoding, exact sourced price scales, stable hour-specific quote IDs, explicit coverage and a shared durable attempt budget. Synthetic tests exercise interior and end gaps, corrupted offsets, conflicting identities, causal closed bars, Parquet handoff and rejected access.

The Windows installed-wheel acceptance passed all 147 tests with zero skips, including the previous 132, plus Ruff, strict mypy, boundary checks, schema reproducibility, 22 verified wheel hashes, hashed binary-only offline sync, empty wheelhouse rejection and repeated identical wheel builds. Hosted run evidence is recorded at the PR's exact head. The dependency lock and existing OS-level egress controls were preserved.

Public provider material documents historical export and legacy hourly format. It does not verify continued supported unattended access to the legacy endpoint or grant the planned storage and normalization rights. The upstream dukascopy-node tool has moved to JSON API retrieval. No toolchain was installed for it. This correction made zero market-data requests and no MT5 connection. Coverage, gaps, throughput, sizing and attribution for the real dataset remain unmeasured. Independent review is pending, and the pilot and Phase 4 remain gated. [Source access evidence, delivery and rollback](specifications/PHASE_03_DATA_FACTORY.md) · [PR #4](https://github.com/parthmotwani784-lang/Trishul-v2/pull/4)

## 2026-12-12 — Five-year tick acquisition readiness

Integrated the owner's 2021–2025 acquisition direction. Verified 60 listed HistData months for each of XAUUSD, EURUSD, GBPUSD and USDJPY. HistData's separate XAUUSD December 2025 gap report was accessible, but full tick files are monthly and exceed the authorized pilot's one-day source window. Exness returned HTTP 403 from this workspace, and its public day selection applies to the current month rather than the requested history. The local sample candidates identified were labelled bars. No market-data bytes were fetched. Exact volume, normalization footprint and throughput await a permitted pilot, and no bulk budget has been authorized.

The [acquisition and validation plan](specifications/PHASE_03_HISTORICAL_ACQUISITION.md) records provider findings, UTC boundary handling, resume checkpoints, measurement and approval criteria. Local pytest on the installed candidate passed all 147 tests with zero skips. This step changed documentation only. Phase 3 remains open and Phase 4 is gated.

## 2026-12-12 — Bounded XAUUSD pilot

With the owner's one-archive exception, the free HistData form delivered one XAUUSD December 2025 archive of 57,230,364 bytes in 46.93 seconds. The total acquisition took 48.68 seconds. The private validator selected 2025-12-10 UTC and found 342,432 uncrossed quotes, one internal gap over 60 seconds, and no observations in UTC hour 22. Exact-price Parquet round-trip, Data Factory schema match and a causal DuckDB query passed. The archive, report and Parquet remain in ignored local storage. All 147 existing tests passed locally with zero skips.

Projected XAUUSD transfer and retained disk are 3.25 GiB and 9.46 GiB. Requested operational ceilings are 6 GiB transfer, 16 GiB peak disk and 8 hours for XAUUSD only, conditional on verification of the supported bulk method and limits. Other symbols remain unmeasured. No bulk transfer started. [Measured evidence, assumptions and ceilings](specifications/PHASE_03_HISTORICAL_ACQUISITION.md)

## 2026-12-12 — HistData production importer and bulk gate

The owner approved the five-year XAUUSD scope with 6 GiB transfer, 16 GiB peak disk, eight hours and zero provider fees. HistData documents free per-file web downloads and a paid FTP/SFTP bulk option. No supported zero-fee batch procedure or applicable quantitative limits were found in the provider material. No additional market-data request or paid action was taken.

The offline importer verifies archive hashes and CRC, streams exact bid/ask into immutable UTC day partitions, records absent source months and unpublished observations, and supports checkpoint replay and verified prior-version recovery. Candle and integrity-checked DuckDB query validation use the existing Data Factory. The 12 new tests cover source timezone, split-month UTC boundaries, repeated timestamps, corrupted rows and ZIP files, revision continuity and recovery. All 159 local installed-wheel tests passed with zero skips, including all previous 147. Offline wheel hash checks, binary-only sync, empty wheelhouse rejection, Ruff, strict mypy, import boundaries, schema verification and build reproducibility passed. [Acquisition gate, importer commands and validation](specifications/PHASE_03_HISTORICAL_ACQUISITION.md)

The cached December 2025 archive produced 7,471,965 quotes in 26 Parquet partitions. Four days with available source inputs had no observations, and 1,796 of the requested UTC days still lack required input archives. A controlled stop and restart preserved seven checkpoint hashes. A subsequent replay verified all outputs without creating new partitions. The live-data check generated both candle sides at all seven requested periods and timed checksum-verified DuckDB queries. Both hosted platforms passed on the implementation commit. [Implementation CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/48974531068)

## 2026-12-12 — Manual XAUUSD workflow and query benchmark

The [manual checklist](specifications/XAUUSD_HISTDATA_CHECKLIST.md) lists all 60 missing official monthly download pages. One verified source archive and the existing 26 daily Parquet partitions were copied to the permanent local data root outside Git. The offline command scans completed inbox ZIPs, pins digests, updates the coverage inventory and reuses checked checkpoints. No historical downloader or network activity was added.

The real December 10 full-row query reproduced the earlier latency at a median 11.454 seconds. Digest verification and Parquet/schema checks took about 0.12 seconds combined, while producing Python results accounted for most of the time. The experimental Arrow result path returned identical ticks but took 13.077 seconds end-to-end, so the existing query was kept. [Workflow, benchmark and operator commands](specifications/PHASE_03_HISTORICAL_ACQUISITION.md)

The configured-root and default-root invocations agreed on the coverage path. The migrated store retained the same 26 Parquet hashes across replay and matched all 60 missing month keys to the checklist. Local offline installed-wheel acceptance passed all 161 tests, including the original 159. The two new tests cover archive discovery, partial downloads, checkpoint skipping, duplicate copies and changed archive rejection.


## Owner-approved parallel development
Owner acceptance 2026-12-12: Phase 3 software accepted separately at reviewed head 224f5ce5411c0eb598f784abbbb415918a6e5b34, CI 48976459531 (161 tests each Windows/Linux), merged PR #4 b8f0f53d513b8b05a595534dcbdf68fce010ac2a. Phase 3-D historical acquisition remains mandatory before real-data strategy research/backtesting validation and release readiness; not a prerequisite for offline Phases 4–8. No data rights, quality or safety gate waived. XAUUSD 60 archives missing at last report; 7,471,965 quotes/26 partitions reported, private files not independently inspected. Other FX symbols pending separate budgets. Query Python materialization 11.454s median for 342432 ticks, session gap classification and cross-source validation pending. No independent local rerun or merged-tree CI yet. Owner authorizes Phase 4 offline Firm Intelligence only; later phases require explicit approval.
See tasks/P3_HISTORICAL_DATA.md and tasks/CURRENT_TASK.md. This supersedes prior conflicting gate status.

## 2026-12-12 Phase 4 Firm Intelligence delivery

The offline implementation on `phase-04-firm-intelligence` adds immutable
firm rule and observation contracts and deterministic replay for synthetic
policies. It pins account identity, program, revision, currency and timezone
release, and evaluates static and trailing drawdowns with exact thresholds.
The shared calendar and import checks permit only the required reset helpers.
The specification describes accounting, replay, rollback and the next gate.
[Phase 4 specification](specifications/PHASE_04_FIRM_INTELLIGENCE.md)

The merged baseline `aa9e16a8ff49a0baebbc8679ff7d1f1b16ef72a3` passed all
161 Windows installed-wheel tests before editing. The delivery commit passed
196 Windows installed-wheel tests with zero skips, including 35 new replay
and import-boundary cases. Ruff formatting and lint, strict mypy, import
boundaries, the locked hash-verified binary wheel install, empty wheelhouse
rejection, repeated wheel builds and installed contract schema verification
passed locally. Hosted platform evidence is recorded on the pull request.

The reviewed scope uses synthetic fixtures only. Real firm schedules and source
verification, continuous evidence, revision transitions and protective authority
remain open. Phase 3 historical acquisition retains its separate gate for
real-data research, validation and release. Phase 4 awaits independent review
and owner acceptance before any subsequent phase.


## Owner acceptance — Phase 4 / Phase 5 authorization
Owner acceptance 2026-12-12: Phase 4 offline Firm Intelligence accepted at reviewed head 798122124aa3024569995bdca7f6001f103ca613; CI 49000177639 passed 196 tests on each Windows/Linux; PR #5 merged at 6469c841343522801752889a02274b9d36fa14f0. No independent local rerun or merged-tree CI yet. Synthetic rules only; exact reset snapshots, continuous evidence, incremental durable state, revision transitions and verified firm policies remain gated. Owner authorizes Phase 5 Risk Authority and ledger offline only. P3-D remains separate; no historical downloads or local dataset modifications, broker connections, trading, legacy copying without rights, or Phase 6.

## 2026-12-12 Phase 5 Risk Authority delivery

Branch `phase-05-risk-authority` adds synthetic position sizing and risk
approval, exact account and portfolio exposure, and a local SQLite candidate.
The contract additions are in `contracts/risk.py`, with sizing, authorization
and storage in `risk_authority/`. The import checker permits SQLite only in
the ledger. Regression and import tests cover rule pinning, sizing and fees,
transaction failures, contention, process restart, idempotency, partial fills,
unknown acknowledgements and cancellation. The dependency lock and offline
workflow were preserved. [Specification, benchmark and rollback](specifications/PHASE_05_RISK_AUTHORITY.md)

Merged-main `30e3d9f89d491f69af8dcf0af92a3c222c43679e` passed 196 installed-wheel
tests before editing. The local delivery candidate passed 235 with zero skips.
Ruff, strict mypy, import boundaries, lock and wheel hash verification, binary-only
offline install, empty wheelhouse rejection, repeated builds and Phase 2 schema
checks passed. Hosted verification is recorded on the delivery pull request.

The synthetic Windows trial committed 500/500 calls with one worker
(p50 16.428 ms, p99 24.467 ms). Four workers committed 486/500 with
14 busy outcomes (p50 17.230 ms, p99 673.154 ms). Storage selection,
production resilience, live reconciliation and protective authority still need
separate acceptance. Phase 5 awaits independent review and explicit owner
approval before Phase 6. Phase 3-D retains its separate gate.


## Owner acceptance — Phase 5 / Phase 6 authorization
Owner acceptance 2026-12-12: Phase 5 accepted as offline prototype at 9a580762d96866a2faaadc344700192e34b996e8; CI 49002449887 passed 235 tests each Windows/Linux; PR #6 merged ddcb9b50b0f0b8b0a66cd28ce6f3965e12cffbab. No independent local rerun or merged-tree regression yet. SQLite remains candidate, not production selection. Single worker 500/500 p50/p95/p99/max 16.428/20.924/24.467/27.156 ms; four workers 486/500, 14 busy (2.8%), 17.230/297.651/673.154/766.070 ms, synthetic Windows benchmark, 500ms busy timeout. Require bounded serialized-writer comparison and multi-account workload evidence before integrated execution acceptance; no durability weakening or production SLO claim. Outstanding safety gates: reconcile financial values of snapshot and firm evidence (not timestamp alone); calculate proposed margin; reprice actual fill risk; release committed exposure only on verified position closure; persistent guardian and protective authority; verified firm policies, reset snapshots and continuous evidence; session evolution/fencing; power-loss/disk-fault/backup restoration. Also ensure unknown ACK cannot be cleared by stale or ambiguous reports, replayed intent is not dispatch authority, and conflicting broker evidence blocks new risk until reconciled. Owner authorizes Phase 6 offline only; P3-D remains independent. No downloads, dataset modifications, broker connections, trading, unauthorized dependencies or legacy copying, Phase 7 or automatic promotion.

## 2026-12-12 Phase 6 Multi-Account Manager delivery

Branch `phase-06-multi-account-manager` adds the immutable synthetic registry,
account-specific allocation and durable session leases. Managed reservations
check the current fence and budget in one transaction. Previous-session
intents stay available for reconciliation with their original identity.
Snapshot financial values must reconcile to firm evidence, and stale ACKs or
contradictory execution reports hold or quarantine exposure. The migration
adds schema-2 records without changing Phase 2 wire contracts or the lockfile.

Merged baseline `7b1a622fdb9a304c88ec6af32f9027fbbed0a0c8` passed 235 installed-wheel
tests before editing. The delivery candidate passed 255 locally with zero
skips. Ruff, strict mypy, import checks, hashed binary-only offline install,
empty-wheelhouse rejection, reproducible wheels and installed schemas passed.
Hosted evidence is recorded on the delivery pull request.

The 64-scenario benchmark covered 1 to 100 accounts and 3,696 calls.
At 100 accounts sharing one portfolio, the concurrent burst committed 151 of 200 requests with 49 busy returns and a committed-call p99 of 3032.307 ms. The bounded writer committed 9 with 191 busy returns and a committed-call p99 of 200.456 ms. At normal pacing the same writers committed 160 and 149, respectively. The serialized burst shed most offered work, which materially affects its latency percentiles.
[Specification, migration, rollback and full results](specifications/PHASE_06_MULTI_ACCOUNT_MANAGER.md)

SQLite remains a candidate. Production margin, fill repricing, position
closure, Guardian, protective authority and storage resilience remain gated.
Phase 6 awaits independent review and explicit owner acceptance. Phase 3-D
remains a separate historical data gate.


## Phase 6 acceptance and Phase 6.5 extension (supersedes earlier gates)
Owner acceptance: Phase 6 offline accepted at 1a84f44383eb6f5011261e80b85e8bf3730c920c, CI 49009793644 passed 255 tests on each OS, PR7 merged 7d9620f9c97502ff61baa463bcae3197551a0059. No independent local rerun or merged-tree CI yet. Mandatory storage performance gate before Phase 8 acceptance: 100-account shared burst concurrent 151/200 committed, 49 busy, successful p99 3032.307ms; serialized 9/200, 191 busy, p99 200.456ms; no production storage selection. Preserve all prior safety gates. Owner authorizes Phase 6.5A research only before B schema, C evaluation, D integration and Phase7 Guardian. P3-D remains separate.
Phase 6.5A official research; B universal typed rule schema; C deterministic evaluation; D integration with P4–6, Guardian and backtesting interfaces. Each separately reviewed. Strategy-to-account compatibility is a logical Decision Engine/Risk Authority component, with validated account-specific risk profiles, accept/resize/reject/unknown, no unvalidated scaling; full validation P9/P12. See tasks/CURRENT_TASK.md for research scope.

## 2026-12-13 Phase 6.5A public prop firm research delivery

Branch `phase-065a-prop-firm-research` records 103 source-backed
observations for 20 firms and 30 scoped
variants, across 20 rule families. The source register records
53 reviewed official pages or documents. The comparison and
coverage files expose unknowns by program and preserve conflicting or
historical evidence. Calculation, enforcement, edge-case and data notes
separate observations from proposed controls and include 41 planned tests.
[Research coverage and artifacts](research/RULE_COVERAGE_AND_UNKNOWNS.md)

The merged baseline `77387842b45812d24885a810587c8e9bf4fd8cf4` passed all
255 Windows installed-wheel tests with zero skips before editing. The
delivery changes documentation only. Structural CSV, source-reference,
coverage and worked-example checks run against the research artifacts.
Hosted acceptance evidence belongs to the delivery pull request.

Public sources do not establish private contract authority or actual firm
operation. Unresolved denominators, threshold equality, provider time
zones, effective dates and program entitlements block policy publication.
Phase 6.5A awaits independent review and explicit owner acceptance. Phase
6.5B, evaluation, integration and Guardian remain separately gated.

## RulesWatcher V2 — owner-approved revised gates
Owner authorizes P6.5A-R research and design only. P6.5A PR #8 remains unaccepted/unmerged pending expansion. Revised gates: A initial research; A-R legacy RulesWatcher audit and targeted expansion; B universal typed schema/versioned store; C deterministic evaluator; D RulesWatcher V2 background implementation; E integration/compatibility/validation; P7 Guardian thereafter. Each implementation gate requires explicit owner approval. No automatic policy activation or risk increases; preserve P3-D and pre-P8 storage performance and all prior safety gates.
RulesWatcher is a cold-path background module: official-source discovery, scheduled fetch, content/version diff, untrusted AI extraction into proposals, evidence validation, account impact assessment, manual approval and immutable publication. Trading reads local approved revisions only. Material uncertainty blocks new risk without removing protective authority. Configurable proposed schedules: active accounts 6h, other firms daily, discovery weekly, audit monthly; no monitoring started by this authorization.

## 2026-12-13 Phase 6.5A-R RulesWatcher research delivery

PR #8 preserves the Phase 6.5A evidence and the subsequent owner-approved
revised gates. This release adds a static audit of pinned TRISHUL, a
cold-path RulesWatcher design and a targeted expansion to 146 rule
observations, 78 source entries and 67 planned
acceptance cases. All 20 firms have added evidence. The audit verifies
source paths and defects only. No legacy operations, rule activation or
monitoring were performed.
[Research and coverage delta](research/RULE_COVERAGE_AND_UNKNOWNS.md)

The merged authorization baseline passed 255 local offline installed-wheel
tests with zero skips. Structural checks cover traceability, coverage
recomputation, planned test references, preserved Phase A rows and local
links. Hosted evidence belongs to PR #8. Private account terms, applicability
and identified policy conflicts require review. Phase B and each later gate
require separate owner approval. The historical data and pre-P8 storage
gates remain applicable.


## P6.5 research acceptance and B authorization
Owner accepted P6.5A and A-R research/design only. PR8 reviewed head eda679a78da106715acbe2be406086b020cb6fff, CI 49021707040 255 tests each OS, merged 9362dd00db30ca76e679c5088585582b7582f8bb. 146 observations, 78 source entries, 67 planned cases, 140/600 program-family cells; incomplete coverage, no live policy verification. Authorize P6.5B only. C evaluator, D watcher, E integration, P7 Guardian separately gated. Preserve P3-D and mandatory pre-P8 storage performance gate (P6 100-account shared burst concurrent 151/200, p99 3032.307ms; serialized 9/200, p99 200.456ms), no production storage selection.
B includes unsupported-rule registry, typed evidence and immutable policy store, synthetic approval tests, monitoring capacity analysis and no live activation. See CURRENT_TASK for exact scope.


## Owner-approved initial firm scope and Scrapling candidate
Initial RulesWatcher support is limited to Apex Trader Funding, FTMO, FundedNext, FundingPips, Alpha Capital Group, FXIFY, The5ers, E8 Markets, Goat Funded Trader, Blue Guardian, Maven Trading (43 of 78 registered source entries). Retain other nine firms and 35 entries as inactive research; no scheduled monitoring or account activation for them initially. Generic schema remains extensible; adding firms requires verified sources, coverage and authorized configuration, not core code changes. Discover official root directories, help centers, terms and new program pages for selected firms in D, respecting access restrictions. Scrapling (D4Vinci/Scrapling) preferred candidate behind replaceable adapter, pinned external dependency rather than fork; evaluate exact Python 3.14.11, Windows/Linux, licenses/transitive dependencies, SSRF/redirect controls, resource budgets, offline fixtures and performance in D before adoption. No bypass of access controls. PDF extraction separate. B remains offline, no Scrapling install or network/scheduler implementation; capacity analysis uses 43 selected entries with deduplication, retries, discovery and active cadence, plus 78-entry expansion scenario. Preserve all existing safety, manual approval, historical and storage performance gates.


## 2026-12-13 Phase 6.5B rule evidence delivery

Branch `phase-065b-rule-schema` adds the typed rule and evidence contracts,
isolated SQLite candidate, pinned-corpus reader, schema generator and
canonical fixtures, acceptance and import checks, and offline tests. The
[specification](specifications/PHASE_06_5B_RULE_EVIDENCE.md) records all 20
research families, unsupported examples, migration and rollback, and the
43-source launch and 78-source expansion capacity scenarios. No dependency
or lockfile change was required. Research remains unapproved evidence.

The merged baseline `bf19aef352aef50182b9d2cdf42d79f1bb67cce2` passed 255
offline Windows installed-wheel tests with zero skips. The delivery passed
283 offline Windows installed-wheel tests with zero skips on Python
3.14.11 and uv 0.13.14. Ruff, strict mypy, import boundaries, verified
binary-only installation, empty-wheelhouse rejection, reproducible wheels
and installed schema checks passed. Structural checks verified 13 canonical
examples, the 20-family mapping, eight capacity rows and specification
links. Hosted offline acceptance evidence and the delivery commit ID are
recorded on the draft pull request.

The modeled launch exceeds the proposed 100-attempt and 20-extraction
budgets at 15 six-hour sources under the documented retry and change
assumptions. Real change rates, source eligibility, retention and
production identity, signing, backup recovery and storage performance
remain open. Phase 6.5B awaits independent review and explicit owner
acceptance. The C, D, E and Guardian gates, independent protective
authority, Phase 3-D and the mandatory pre-Phase-8 storage performance
gate still apply.

The first hosted Windows run (49026516259) caught CRLF conversion
of the generated JSON at checkout. A targeted .gitattributes update
pins LF for both new artifacts. A fresh checkout with core.autocrlf
enabled preserved both canonical byte streams, and the installed
generator check verified the schema and 13 examples.


## P6.5B acceptance and C authorization
Owner accepted P6.5B offline foundation only; PR9 head e8db622da73b59966690d331f8e18b5fd41c95d6, CI 49026783294 283 tests each OS, merge 41cf6f18900b93a29dbb8c9ff6ab715d5246dd12. Authorize P6.5C deterministic evaluator and manual/automatic/hybrid account rule configuration backend only. Mandatory completeness, evidence binding, source authority, revision transitions, fractional lots, compatibility units/account identity and rejected approval audit corrections required. Production authentication/signing and storage resilience remain gates before operational activation. Preserve 11-firm scope, Scrapling candidate in D, 146 unapproved observations, P3-D, pre-P8 storage performance, independent protective authority, manual approval and all prior gates. D/E/P7 separately authorized; dashboard P13.
Manual account policies support explicit enabled/disabled/unknown, account-specific verified terms and stricter internal constraints; automatic/manual/hybrid modes share deterministic evaluator. No silent loosening or omission. See CURRENT_TASK for exact scope.


## 2026-12-13 Phase 6.5C evaluator and account policy delivery

Branch `phase-065c-rule-evaluator` adds the versioned rule-policy contracts,
offline evaluator, synthetic policy store and manual, automatic and hybrid
configuration API. The draft, source, capture, coverage, approval and
revision paths bind exact account scope. Phase 6.5B archived evidence
remains readable. Phase 4–6 runtime contracts, risk authority and the
dependency lock were preserved.

The [specification](specifications/PHASE_06_5C_RULE_POLICY.md) describes
verification, parity, schema versioning and rollback. The research matrix
covers all 146 observations and 20 families. Of the 83 observations for the
11 selected firms, 40 contain supported primitives, 33 require unsupported
semantics, and 10 remain unknown. The 63 remaining observations stay
inactive. All observations remain unapproved.

Merged authorization baseline `ca25653637a4fa4d39128ed2f00eba3beaf2df15`
passed 283 local offline installed-wheel tests with zero skips. Delivery
passed 331 with zero skips, including 48 new cases. Ruff, strict mypy,
import boundaries, hashed binary-only installation, empty-wheelhouse
rejection, reproducible wheel builds, installed schemas and canonical
examples passed. Fresh Windows checkout checks preserved the generated
JSON bytes. The exact commit and hosted Windows and Linux acceptance
evidence are recorded on the draft pull request.

SQLite remains an offline candidate. Private account terms, production
identity, signatures, key custody, tamper resistance, backup recovery and
storage performance require separate proof. Advance only after independent
review and owner acceptance. Phase 6.5D, E, Guardian, the dashboard, Phase
3-D and pre-Phase-8 storage performance remain separate gates.


## P6.5C acceptance and D authorization
Owner accepted P6.5C offline only; PR10 head 2094bd0c678f082af89e7fd6d990091f00d585c4, CI 49030462079 331 tests each OS, merged c784c83ada33c5dd7fe54611c1fbb43aec097346. Authorize P6.5D RulesWatcher V2 offline implementation and Scrapling compatibility evaluation only. Preserve manual/automatic/hybrid policies, 11 selected firms/43 seed URLs, 9 inactive firms/35 sources, all 146 unapproved observations, independent protective authority, P3-D audit pending (owner reports download complete), pre-P8 storage performance gate, production identity/signing/recovery gates. No live firm fetch, paid AI, broker access, historical data modification, automatic policy activation or phase advance.
Review corrections and explicit dependency approval gate are specified in CURRENT_TASK; incremental drawdown and exposure verification mandatory before Guardian integration.


## 2026-12-13 Phase 6.5D offline RulesWatcher delivery

Branch `phase-065d-ruleswatcher` adds the offline source registry, UTC
scheduler, durable leases and budgets, controlled fake transport, inert
fixture extraction, capture and outbox transactions, and scoped review
history. The 43 launch references and 35 inactive references remain inert
and all 146 observations remain unapproved. The Phase 6.5C corrections
reject unexpected provider rules, report pending qualification separately
and support explicit bitemporal baseline supersession. No account policy
was automatically activated.

The merged baseline `c3d80496636d8aca74450058655970710df354a6` passed 331
local offline installed-wheel tests with zero skips. Delivery passed 380
with zero skips. Ruff, strict mypy, import boundaries, verified binary-only
dependency installation, empty-wheelhouse rejection, reproducible wheels,
installed schemas and canonical examples passed. The 43- and 78-source
fixture workloads each stopped at 100 attempts and 20 extractions. See
the [specification and benchmark](specifications/PHASE_06_5D_RULESWATCHER.md)
for scope, limits, threat model, rollback and follow-up owners. The
delivery commit and hosted acceptance are recorded on the draft PR.

The [Scrapling evaluation](research/SCRAPLING_CANDIDATE.md) records a
candidate artifact, hashes, license and platform metadata. Required
orjson advisories and the installation approval gate leave compatibility
and performance unmeasured. No dependency or lock change was made.
Production rights, authentication, signing, tamper resistance, audit
retention, independently verified exposure, incremental drawdown
checkpoint parity and benchmarks remain gated before integration or
Guardian. Phase 3-D historical verification and pre-Phase-8 storage
performance remain separate. Await independent review and explicit owner
approval before another phase.


## P6.5D acceptance and E authorization
Owner accepted P6.5D offline foundation only. PR11 reviewed head 704865142b07ef357fe462a6f9f33e9f5b67ef5a, CI 49033434313 380 tests each OS, merged d471926bd6bf813e0f72bef01b968bd0e579b7b8. Authorize P6.5E offline policy integration only. Scrapling deferred pending advisory/license resolution and separately approved isolated trial; no dependency changes. Preserve 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, P3-D corrected audit/canonical conversion pending, pre-P8 storage gate, independent protective authority, production security and durability gates. No live fetching, AI calls, broker access, historical data modification or automatic promotion.
All D review corrections, incremental checkpoint implementation and benchmarks, verified exposure, compatibility and policy integration are mandatory in CURRENT_TASK before Guardian integration.


## 2026-12-13 Phase 6.5E offline policy integration delivery

Branch `phase-065e-policy-integration` adds version 3 of the candidate
ledger, co-located policy checks and reservation proofs, scoped holds,
paired exposure verification, incremental checkpoints, distinct
protective review, discrete strategy compatibility and redacted audit
archival. It strengthens RulesWatcher receipt, capture and validator
lineage and binds impact to the authoritative account registry. The P4–6
runtime gates, P6.5C modes, all 78 inert source references, all 146
unapproved observations and the dependency lock were preserved.

The merged baseline `5931f3fec44b90d7abebc82225a510611e16e679` passed 380
local offline installed-wheel tests. Delivery passed 403 with zero skips.
Ruff, strict mypy, import boundaries, verified binary-only installation,
empty-wheelhouse rejection, reproducible wheels, installed schema and
canonical example checks passed. The draft pull request records the
delivery commit and hosted Windows and Linux evidence.

The [specification](specifications/PHASE_06_5E_POLICY_INTEGRATION.md)
records migration, rollback, threat model, test matrix and gates.
The [raw benchmark](research/PHASE_06_5E_BENCHMARK.json) contains 88
configurations and 240 admissions, of which 201 committed, 26 returned
busy and 13 denied unreconciled exposure. All 240 incremental projections
matched their Phase 4 fixture oracle. At 100 shared accounts with 20
positions each, normal-paced p99 was 2,725.292 ms with three commits.
The burst committed one of three and returned two busy. This remains a
storage optimization and operational readiness limitation.

Production verification and source rights, authentication, signing,
operational recovery and exposure attribution remain gated. Phase 3-D
corrected audit and canonical conversion and pre-Phase-8 storage
optimization remain separate. Guardian and dispatch require explicit
owner authorization after independent review. No deployment, activation
or next phase occurred.


## P6.5E acceptance and P6.6 authorization
Owner accepted P6.5E offline only; PR12 head 51c3c0d8d02bf18ae64f14745518a675e85f68ba, CI 49080016504 403 tests each OS, merged d7f1b7680f0ea046f3882d0aca423b3679945130. Owner approved roadmap insertion P6.6 Risk and Storage Performance Optimization before P7. P7 and P8 remain separately authorized; mandatory pre-P8 performance gate remains open until explicit evidence-based acceptance. Preserve 11 firms/43 seed sources, 35 inactive, 146 unapproved observations, deferred Scrapling, P3-D canonical pilot/conversion, manual/automatic/hybrid policies, independent protective authority and production security/recovery gates.
P6.6 precedes Guardian and supersedes the previous next-phase ordering. All review corrections and performance work in CURRENT_TASK are mandatory; no production readiness implied.


## 2026-12-13 Phase 6.6 offline risk and storage delivery

Branch `phase-066-risk-storage-optimization` is based on accepted main
`5835ebb36a97d216713716898d4931945b61551d`. Candidate schema v4 adds
verified exposure indexes and exact portfolio contributions, guarded
read preflight and bounded retry, resumable checkpoint replay and an
opt-in deadline-bound writer. The admission checks, recovery contract
and stored evidence paths changed. Tests cover index parity and
invalidation, concurrent preflight, drawdown compatibility, replay,
schema migration and uncertain queue outcomes. Independent protective
authority and all original fixtures remain in place. No dependencies,
governance decisions or live scope changed.

Local offline installed-wheel acceptance passed 403 baseline tests and
410 delivery tests with zero skips. Ruff, strict mypy, import boundaries,
hash-verified binary installs, empty-wheelhouse rejection, reproducible
wheels and installed schema checks passed. The standalone 50,003-event
rebuild matched the full oracle across four reopens and preserved the
explicit reset gate. The draft pull request carries the commit and
hosted evidence.

The [specification](specifications/PHASE_06_6_RISK_STORAGE.md) records
changed controls, migration, rollback, replay, profiling and the
design-only PostgreSQL comparison. The
[raw outputs](research/PHASE_06_6_BENCHMARK.jsonl) and scripts support
reproduction. In the matched 100-account shared normal cell with 20
positions, all-outcome p95 fell from 335.571 ms to 40.970 ms across 27
attempts on each revision, with nine commits each. Pooled committed
throughput fell from 15.39 to 12.57 per second and 84 optimized
attempts exhausted the preflight retry. The sample sizes and contention
remain open performance risks.

Next gate is independent owner review of Phase 6.6. The pre-Phase-8
performance and production security/recovery gates remain open. The
Phase 3-D corrected audit and canonical pilot, Scrapling, Guardian,
Phase 8, emergency dispatch and any backend trial require separate
authorization. The 11 firms, 43 seed sources, 35 inactive sources and
146 unapproved observations are preserved.

The first hosted attempt passed all 410 Windows tests. Linux stopped
at static typing because the benchmark used a Windows-only ctypes
interface under a guard mypy could not narrow. The follow-up changes
only that platform guard and retains the benchmark measurements.


## P6.6 acceptance and P6.6B authorization
Owner accepted P6.6 offline optimization foundation only; PR13 head 14dad6d7e04d94e11758655a4ce2d06b7a7f3238, CI 49096350501 verified 410 tests each OS, merged 793826eb6f97cbb3e78250778a65c7d09efdad2d. Owner authorized P6.6B Performance Closure and Database Selection before P7. Performance gate remains open; no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies, independent protective authority and P3-D historical workstream.
P6.6B precedes Guardian and supersedes previous next-phase ordering. Scoped versioning, incremental reconciliation, isolated PostgreSQL comparison and full concurrency benchmarks in CURRENT_TASK are mandatory.


## 2026-12-13 Phase 6.6B offline performance closure delivery

Branch `phase-066b-performance-closure` extends the accepted 410-test
baseline at `5caac1cb4f3671bec8fe863d898fc9d32fb5dc6c`. The candidate
ledger migration adds account/portfolio/policy admission versions and a
separate exact record for internal-only reservations. Review now covers
automatic/hybrid and time-dependent preflight, an opt-in atomic batch,
scope and news-boundary races, migration, rollback and durable replay.
The dependency lock, original research, and independent protective and
production gates were preserved.

Local binary-only offline acceptance passed 410 baseline and 414
delivery tests. The final installed-wheel run passed all 415 tests
with zero skips after adding v4 upgrade coverage. Final Ruff, strict
mypy (Linux and Windows typing paths) and dependency, import-boundary,
wheel and schema acceptance evidence accompany the draft. A 50,003-event
rebuild matched the full oracle across four reopens and retained the
independent reset.

The [specification](specifications/PHASE_06_6B_PERFORMANCE_CLOSURE.md)
and [raw results](research/PHASE_06_6B_PERFORMANCE.jsonl) record measured
throughput, latency, contention, unknowns, migration, rollback and the
threat model. In the full 100-worker shared direct burst, commit
fraction rose from 12 to 113 of 1,200 eligible requests. Direct v5
missed the contention and completion targets. Atomic batching committed
1,200 of 1,200 and finished all 12 signals, with p95 4,209.79 ms against
the 500 ms target. The disposable loopback-only PostgreSQL prototype used synthetic,
password-authenticated roles. PostgreSQL 18.7
verified exact NUMERIC, row locks, deadlock rollback, restart, durable
idempotency and data restore. Trial binaries and cluster were removed.
Measurements do not support a production backend selection. The
draft PR carries the delivered commit and hosted workflow evidence.

Next gate is independent owner review of Phase 6.6B. The pre-Phase-8
performance gate, Phase 3-D, Scrapling, Guardian, Phase 8 and production
authorization, signing and resilience remain separate. No merge or
phase promotion occurred.


## P6.6B acceptance and P7 authorization
Owner accepted P6.6B offline foundation only; PR14 head 68f85d0835dd7731d4a12c49bdc605472b72a3c2, CI 49121717876 verified 415 tests each OS, merged f7f475069f15694a0b18108fe408a59c71bd81ff. Owner authorized P7 Account Guardian and mandatory P7.5 Integrated Performance Closure before Shiva P8. No production backend selected or performance gate closed. Preserve 11 firms/43 seed sources, 35 inactive, 146 unapproved observations, deferred Scrapling, P3-D historical data workstream, manual/automatic/hybrid policies and all prior safety gates.
P7.5 is mandatory before P8 and supersedes prior next-phase ordering. Parallel preflight, optimized atomic batching, equivalent PostgreSQL evaluation and owner-reviewed backend selection remain mandatory in P7.5. P7 scope is defined in CURRENT_TASK.


## 2026-12-13 Phase 7 offline Account Guardian delivery

Branch `phase-07-account-guardian` starts from accepted main
`3fe047e36bc10c95e1c7ac9870200b3124e912f7`. The version 6 candidate
adds an account-affine Guardian state machine, durable scoped latches
and reviewed reset, and a common transaction veto and proof for
direct and batch admissions. The separate protective outbox, bounded
scheduler and fake adapter preserve exact target identity, quantity,
reconciliation and uncertainty. The dependency lock and all
preexisting safety gates were preserved.

Local pinned offline installed-wheel acceptance passed all 415
baseline tests and 437 delivery tests with zero skips. Ruff, strict
typing, import boundaries, verified binary-only wheels, empty
wheelhouse refusal, reproducible wheels and installed schemas and
examples passed. The 50,003-event checkpoint replay matched the full
oracle across four reopens and preserved the Guardian kill latch and
checkpoint reset requirement. The draft PR records the commit and
hosted Windows and Linux acceptance.

The [specification](specifications/PHASE_07_ACCOUNT_GUARDIAN.md)
records changes, migration, rollback, threat model and test matrix.
The [raw fixture results](research/PHASE_07_GUARDIAN_BENCHMARK.jsonl)
cover the full 100-account shared burst and selected smaller variants.
In the 100-account cell, 128 of 200 monitor updates and 14 of 200
admissions committed. The two admission waves completed all outcomes
in 4,598.902 and 4,950.746 ms, with neither wave fully committed.
One simulated protective outcome was uncertain and was not retried.

Stop for independent review. No merge or later phase was initiated.
Phase 7.5 implementation and performance acceptance require separate
authorization before Phase 8. The pre-Phase-8 performance gate,
backend selection, production authentication/signing, operational
resilience, verified live-source evidence, P3-D and Scrapling remain
open and separate.

The first hosted Windows run stopped at byte-for-byte Guardian schema
verification because Git converted the new JSON artifacts to CRLF. The
follow-up applies the same mandatory LF checkout attributes as the
existing schema families. Installed schema checks and hosted acceptance
were repeated for the follow-up commit.


## P7 acceptance and P7.5 authorization
Owner accepted P7 offline Account Guardian only; PR15 head c843754a19bedadf85a006ed5e247989ab9dcd06, CI 49125286941 verified 437 tests each OS, merged 5bec5036decd36db28455dab0abd24dcc0063dda. Owner authorized P7.5 Integrated Performance Closure before P8 Shiva. Performance gate open; no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies and independent P3-D historical data workstream.
P7.5 is current authorized task; P8 remains blocked. Preserve parallel preflight, short atomic batching, equivalent pooled PostgreSQL evaluation, protective starvation and preauthorized emergency policy design findings, integrated Guardian benchmarks and owner-reviewed backend selection.


## 2026-12-14 Phase 7.5 integrated performance delivery

Branch `phase-075-integrated-performance-closure` starts from
`0a329a5c102f4303591ce4a4f024f0ae4b351ab3`. The v6 candidate adds
read-only batch preflight, deterministic exact collective allocation,
bounded immutable record caching and an opt-in reserved protective
writer. The separate pooled PostgreSQL fixture adapter exercises the
same Guardian and ledger path. The runtime dependency lock and offline
CI restrictions were preserved.

Local pinned offline acceptance passed 437 baseline and 443 delivery
tests. Final installed-wheel testing passed all 445 tests with zero
skips after adding two broker update races. Ruff, strict typing, import
boundaries, verified binary-only wheels, empty wheelhouse rejection,
reproducible builds and contracts passed. The 50,003-event replay
matched full recomputation across four reopens and retained the
Guardian kill and reset gates. The draft PR records the commit and
actual hosted Windows and Linux evidence.

The [specification](specifications/PHASE_07_5_INTEGRATED_PERFORMANCE.md)
and [raw results](research/PHASE_07_5_PERFORMANCE.jsonl) record the
matched workload, independent protective pipeline, recovery, threat
model and test limits. In the shared 100-account cell the candidate
committed 1,188 of 1,200 prospectively eligible admissions with all
concurrent maintenance writes committed. Signal p95 was 15.072 s
against 500 ms. The quiet one-account p95 was 196.013 ms against
20 ms. The priority lane reached six of six durable protection claims
within the proposed 500 ms fixture deadline. The small samples limit
latency inference.

PostgreSQL 18.7 was tested against copied synthetic v6 fixtures.
The integrated comparison, known serialization refusals, discarded
acknowledgement and checkpoint-controlled restart/restore were
measured. A larger uncheckpointed restart exceeded bounded waits.
Trial files were removed. Production backend selection, resilience
and performance acceptance remain open. Stop for independent review.
No merge, P8, production activation or change to the historical data
workstream occurred.


## P7.5 acceptance and P7.6 authorization
Owner accepted P7.5 offline foundation only; PR16 head c7fa66ec51f9e80a4fb82382f8fd4947737b2404, CI 49151973055 verified 445 tests each OS, merged ff757ace9a75d9432666ef5b3f2c35802b5411a8. Owner authorized P7.6 Hot-Path Architecture Redesign before P8 Shiva. Performance gate remains open; SQLite offline reference only, PostgreSQL evaluation open, no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies and independent P3-D historical data workstream.
P7.6 supersedes prior next-phase ordering. Continuous prepared risk state, minimal durable authorization, isolated profiling, integrated protective scheduling, process/vectorized/free-threaded experiments and equivalent backend evaluation are required. P8 remains blocked pending explicit performance acceptance.

## 2026-12-14 Phase 7.6 offline candidate delivery

The `phase-076-hot-path-redesign` branch starts from the owner-approved
authorization at `4cd6d857312717b0883cf88e9f8fc61715d57c42`. The measured
code and test tree is `d1abc5e0b207c4e3ff5a8c0197772a382ffc9c5e`.
The draft PR identifies the delivery commit and records hosted acceptance
at its exact head.

Changes cover prepared account state, the strict policy ledger path,
canonical artifact encoding, reserved protective scheduling, integrated
benchmark and exact arithmetic experiments, and Guardian parity and race
tests. [Proposed ADR A11](adr/A11-prepared-risk-authorization.md) and the
[specification](specifications/PHASE_07_6_HOT_PATH.md) record the design,
threat model and rollback. The [measurement report](research/PHASE_07_6_HOT_PATH_RESULTS.md)
and [raw observations](research/PHASE_07_6_HOT_PATH.jsonl) retain the
workload, scope and missing proof.

The original pinned offline run passed 445 tests. Local installed-wheel
acceptance passed 456 tests with zero skips. It verified Ruff, strict
typing, import boundaries, 22 wheel hashes and license declarations,
empty wheelhouse rejection, hashed offline installation, repeatable
wheel builds, contracts and installed package dependencies. Exact
50,003-event replay across four reopens matched the oracle and preserved
the Guardian kill latch and reviewed reset requirement.

The shared 100-account prepared run recorded 4,411.347 ms signal p95,
1,142/1,200 eligible commits and zero complete signals. Quiet direct
prepared p95 was 36.110 ms. All three protective claims queued behind
the 100-account, 20-position batch missed the illustrative 500 ms
deadline despite one confirmed fake effect per request and successful
reconciliation. The timing includes independent host activity.
The loopback PostgreSQL repeat verified held uncertainty, durable
lookup and checkpointed restart/restore. SQLite remains the offline
reference and backend selection remains open.

Stop for independent review. The performance, sustained protection,
prepared-path policy-hold parity, production authentication and
signing, live evidence, operational resilience, and historical-data
gates remain open. P8 requires explicit authorization, and no production
or backend promotion has occurred.


## P7.6 acceptance and P7.7 authorization — 2026-12-14
Owner accepted P7.6 experimental offline foundation only; PR17 head e3514c79cfa668af520a775876745d43460fc594, CI 49157911506 verified 456 tests on each OS, merged 428520c612e3a73bede49d528fcfdc05b27ba525. Main had advanced only by docs/SYSTEM_REQUIREMENTS.md; no code divergence. A11 remains proposed; accepted P7.5 authorization remains available. P7.6 performance and policy-hold parity gates remain open (single p95 36.110ms, shared 100 p95 4411.347ms, 1142/1200 prospective eligible commits, 46 preparation refusals, 12 legitimate Guardian vetoes, 0/12 complete waves; protective claims 606.919–837.453ms). Owner approves A12–A23 directions and P7.7 offline redesign milestones A–E as one phase. Independent account execution default with exact shared portfolio conservation and explicit partial-wave outcomes; no automatic Shiva authorization. Existing pre-P8 performance gate remains until separately revised by owner. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies, P3-D independent historical data workstream and no production backend selection. See tasks/CURRENT_TASK.md and docs/SYSTEM_REQUIREMENTS.md.

## P7.7 interim offline work

This branch starts from 5f1c456. A warmed prepared candidate that
cannot produce a proof now invokes the accepted evaluator in its
existing transaction, retaining its policy hold and diagnostic.
Cold-cache refusals and invalidated prepared proofs retain their
existing behavior. This addresses one parity case, with the remaining
cold-cache and policy-revision cases still open.

An opt-in independent wave sorts accounts by a read snapshot of
portfolio and account identity, then records a separate durable
outcome per account. The collective batch remains available. This
prototype has no dedicated writer or cross-wave scheduling guarantees.

The baseline installed-wheel suite passed 456 tests. The current
installed-wheel acceptance passed 460 tests with zero skips, including
prepared checkpoint hold, Guardian kill, partial wave and shared
portfolio conservation. Ruff, strict typing, import boundaries,
offline wheel verification, reproducible builds and installed schemas
passed. Preliminary five-account profiling is non-isolated while
historical processing runs, with only 2/45 offers committed. The raw
synthetic observations are in research/PHASE_07_7_PRELIMINARY.jsonl.

P7.7 remains incomplete. Continuous account owners, full policy-hold
parity, bounded writer and protective starvation, WAL FULL recovery,
50,000-event replay, measured capacity, controlled comparative
benchmarks and hosted CI remain open. No performance or phase gate has
passed. This is an interim branch for continued development.

### P7.7 cold-cache diagnostics in progress

The candidate evaluates missing prepared state through the existing
transactional policy evaluator to persist mandatory policy holds.
When evaluation would authorize risk, a cold cache continues to
return a known busy result without a reservation. The Guardian veto
still precedes policy evaluation. Warm and cold direct and batch
checkpoint-hold regressions passed. The focused Guardian suite passed
39 tests. Clean installed-wheel acceptance passed 462 tests with zero
skips, including Ruff, strict mypy, import boundaries and verified
offline wheel and schema checks.
The remaining P7.7 milestones and full acceptance are still open.

### P7.7 continuous account state and portfolio coordination

The offline `ContinuousRisk` entry point now applies equity,
exposure, Guardian and execution events through the authoritative
ledger and refreshes bounded, immutable account projections. It checks
durable scope versions and Guardian/checkpoint/exposure lineage before
returning snapshots. It serializes a single instance's shared-account
offers in deterministic portfolio/account order, committing each
account through the existing atomic risk and Guardian checks.

An uncertain admission stops later offers until the original request is
reconciled. Unknown input mutations block further admissions for that
instance. A new coordinator rebuilds from committed evidence after a
restart. Recovery of an unrecorded acknowledgement still requires the
caller to retain and reconcile the original request. Cross-instance
arbitration remains the ledger's responsibility.

The focused Guardian suite passed 49 tests. Clean installed-wheel
acceptance passed 472 tests with zero skips, including Ruff, strict
typing, import boundaries, offline wheel verification, reproducible
builds and schema checks. Policy-mode and news outcomes match the
accepted evaluator in the added tests. Sequence gaps, stale snapshots,
restart, shared exposure, unknown acknowledgement and capacity are
covered by synthetic fixtures.

See specifications/PHASE_07_7_CONTINUOUS_STATE.md for the implemented
boundary and limitations. The dedicated bounded writer, WAL FULL
evaluation, long-history recovery and controlled benchmarks are not
complete. P7.7 and all production and phase-promotion gates remain open.

### P7.7 independent writer and storage evaluation

The bounded priority writer now supports deterministic waves of
individual account transactions. Reserved protective work can run
between account commits. Started operations that time out block later
waves until the worker has finished and the original admission is
reconciled. Tests cover actual protection between two account commits,
known busy and unknown outcomes, replay without an executable intent,
and shared portfolio liability conservation. The original collective
batch is retained. Protection is not preemptive, and regular-work
starvation under sustained protective load remains unmeasured.

A non-isolated profile measured 15 repeated Guardian observations
with and without projection rebuilding. Median elapsed time was
8.474 ms with version-checked reuse and 15.582 ms with forced
rebuilding. This small sequential sample includes profiling overhead
and is not a controlled performance result. The projection is reused
only for a replay whose durable versions and Guardian lineage still
match. New events continue to refresh from committed evidence.

The disposable copied-store trial compared SQLite DELETE/EXTRA with
WAL/FULL using shared synthetic Guardian fixtures. Lost commit
acknowledgements reconciled without executable replay, auxiliary
uncommitted writes rolled back across abrupt subprocess exit, committed
probe writes survived, and backups and liabilities checked correctly.
The test does not prove physical power-loss resilience or select a
production backend. See specifications/PHASE_07_7_WRITER_AND_STORAGE.md
and research/PHASE_07_7_STORAGE_PRELIMINARY.jsonl for measurements,
pragmas and limitations.

The current source replayed 50,003 events in 49 batches across four
reopens. The checkpoint matched the full evaluator, retained the
Guardian kill latch and required reviewed reset. Local installed-wheel
acceptance passed 475 tests with zero skips. Ruff, strict mypy and
import boundaries also passed after the final script changes.
The PR records the pushed commit and hosted Windows/Linux checks.
Controlled benchmarks, sustained-load starvation bounds, power-loss
evidence and final P7.7 acceptance remain open.

### 2026-12-15 P7.7 controlled benchmark preparation

The priority writer now serves one waiting regular job after at most
eight consecutive protective jobs. The bound is in completed jobs and
assumes the active operation finishes. It is not a wall-clock guarantee.
The non-isolated synthetic 10-action probe ran three repetitions with
30 confirmed protective effects and reconciliations. Each waiting
admission ran after eight protective jobs. Thirteen claim times exceeded
the illustrative 500 ms target while historical work and acceptance
tests were active.

Prepared-path parity tests cover reviewed policy revocation, missing
operational evidence, prohibited news, unavailable mandatory watcher
evidence and watcher health changing after Guardian observation.
Existing durable holds are returned when a prepared proof is invalidated,
after the Guardian veto check. Account-to-portfolio lookup now uses a
single parameterized read with equivalent ordered results. Non-isolated
lookup and saturation observations are preserved in
research/PHASE_07_7_MATRIX_PRELIMINARY.jsonl.

The controlled benchmark plan covers both P7.6 and P7.7, all requested
account and position counts, portfolio and traffic modes, policy modes
and DELETE/EXTRA or WAL/FULL. It has 1,536 factorial cells plus eight
longer tail cells. Each repetition adds two independent synthetic
protective accounts, including zero-position primary workloads.
The runner checks pinned source, lockfile and harness hashes and can
resume from verified completed cells. See
specifications/PHASE_07_7_CONTROLLED_BENCHMARK.md.

Non-isolated calibration suggests a provisional 40–100 hours on the
reference host, potentially split into coordinated windows. This is
an estimate rather than a measured full-matrix duration. Clean local
installed-wheel acceptance passed 501 tests with zero skips, including
Ruff, strict typing, import boundaries, verified offline wheels,
reproducible builds and installed contract schemas. The PR records
hosted checks for the pushed commit.

The isolated comparison has not run. Performance, wall-clock
starvation bounds, physical power-loss resilience, production backend
selection and Phase 8 remain gated. Await the owner's benchmark window.

### 2026-12-15 P7.7 staged benchmark planning

`specifications/PHASE_07_7_STAGED_BENCHMARK.md` defines prioritized,
resumable stages A–E and a 4–5 hour initial planning target. Stage
estimates are extrapolations from non-isolated calibration, not measured
durations. The plan preserves the full acceptance targets and explicitly
records missing combinations and insufficient independent wave counts.
The complete matrix remains required.

The current matrix runner cannot select these stages, and the sustained
protective-load probe has no matched P7.6 driver. Stage selection and a
matched sustained protocol must be implemented and tested before those
isolated runs. No controlled benchmarks were started. Documentation was
reviewed against the existing task, benchmark specification and raw
calibration; no runtime tests were required for this planning-only change.
Await owner confirmation before isolated execution; continue P7.7 review,
with no production selection or Phase 8 promotion.

### 2026-12-15 P7.7 benchmark preparation delivery

Authorized by the Phase 7.7 handover under `tasks/CURRENT_TASK.md` and
A12–A23. This delivery commit in draft PR #18 extends `scripts/run_p77_matrix.py`,
`scripts/benchmark_p77_cell.py`, and `scripts/summarize_p77_matrix.py` with
stage-specific plans, pause between cells, verified resume and explicit missing
workloads. It adds `scripts/benchmark_p77_protection.py` for matched sustained
offers, extends `tests/integration/test_p77_benchmark.py`, and updates
`specifications/PHASE_07_7_STAGED_BENCHMARK.md` with the commands and review
procedure. Sources are the previous P7.7 head `f40754d4277ee1fb462ffe2f8549adfb58bb8ee4`
and the P7.6 fixture and runtime baseline `e3514c79cfa668af520a775876745d43460fc594`.
The PR commit history and checks identify the delivery SHA and hosted evidence.

Local Windows `python -m pytest -q` passed 504 tests. The final focused benchmark
suite passed seven tests and the added corruption and provenance assertions passed
in a targeted checkpoint rerun. Ruff lint and format, mypy on `src scripts`, and
`git diff --check` passed. The pause/failure/resume test exercises the real
runner and filesystem with a simulated worker. Non-isolated real-worker smoke
testing used the pinned P7.6 source for two WAL/FULL bursts (two regular
commits, 16 protective commits and 16 reconciliations) and the P7.7 integration
fixture for one burst. These runs establish functional behavior. Hosted
Windows/Linux acceptance is tracked by PR #18.

The next gate is review and owner confirmation of an isolated Stage A window.
Controlled latency, eligibility, recovery and starvation evidence remain open.
The paced D workload measures achieved overlap. How much sustained load and how
many independent runs are needed for a wall-clock bound remain open questions.
The full matrix, storage decision and Phase 8 gates remain open.

### 2026-12-15 P7.7 controlled benchmark interim checkpoint

The owner requested an interim stop after the controlled evening run on clean
P7.7 `6581aa83aa3e36f9b396f3eecbf216e427fff76c` and P7.6
`e3514c79cfa668af520a775876745d43460fc594`. A–D completed all 32 phase cells.
Stage E paused before cell 825 at 23:30 IST with 824/1,516 verified phase cells
and 692 pending. The original output directory, pause marker and all raw
attempts remain available for resume. The evidence commit in draft PR #18
contains this entry, the [interim report](research/phase-07-7-interim-6581aa8/REPORT.md),
the [raw evidence archive](research/phase-07-7-interim-6581aa8/raw-evidence.tar.gz)
and its [integrity manifest](research/phase-07-7-interim-6581aa8/evidence-manifest.json).
The benchmark sources, risk controls and lockfile are unchanged.

Across 426 matched admission workload pairs, P7.7 committed 31,926/40,092
prospectively eligible offers versus 23,908/40,092 on P7.6. P7.7 median paired
all-terminal p95 was 2.73× the baseline and 4.26× in shared bursts. No P7.7
cell reached 99% eligible admissions, the single-account observed p95 missed
20 ms, and there was no complete 100-account P7.7 signal for evaluating the
500 ms target. The exact avoidability of busy refusals remains to be reviewed.
Profiles point to repeated evidence and SQLite work, separate durable
authorization, writer waits and maintenance feedback.

Verification reran the stage summary and hash checks on all 856 completed
phase cells, inspected the three protective unknowns in the raw evidence,
audited recorded claim/effect ordering and checked all archive members
against the source bytes. The benchmark's per-repetition liability and
reopen assertions passed. Stage D reconciled 714/960 claimed reductions per
revision and refused the rest at or after the common fixture lease expiry. Three
Stage E P7.6 original claims had no observed fake effect or receipt and
remain recovery evidence gaps. Physical durability and sustained starvation
bounds remain open. This evidence-only publication ran no new application
regression suite.

The interim checkpoint made the bottlenecks clear enough to defer additional
two-hour sampling until review. Remaining matrix and targeted recovery cases
are recorded in the evidence. Await owner review before resumption,
optimization or phase promotion. Production storage selection and Phase 8
remain gated.

### Phase 7.7 focused diagnostics after the interim checkpoint

The [root-cause report](research/phase-07-7-diagnostics/REPORT.md),
its offline driver and the two raw JSON runs are the changes in this
evidence-only commit on draft PR #18, following interim commit `3732f2b`.
Both runs checked the original archive SHA-256, candidate `6581aa8` and
fixture `e3514c7`. All 576 eligible one-account refusals are accounted for.
A fresh offer on a copy of the same maintained store committed. An original
offer with old evidence failed closed. The auxiliary receipt clock also
desynchronized the primary exposure and checkpoint, reproducing the later hold.

The synchronous successful offer used 68 SELECTs and 19 row-mutation statements.
In two five-account diagnostics with fixed offered maintenance, individual
writes committed 11/15 and 10/15, and groups of five committed 3/15 and 1/15.
Both modes committed all five accounts in each quiet control. Protection and
exact liability checks passed in these probes. At lease expiry the original
effect remained applied and unresolved on disk. Missing receipts and
cross-fence recovery still require an approved resolution design.

Windows installed-wheel regression suite on pinned candidate tests: 504 passed.
The focused driver passed Ruff and completed twice on temporary synthetic
stores. Only the diagnostic publication and this status entry changed.
Stage E remains paused at 824/1,516. Review the proposed fixture, projection,
transaction and recovery changes before implementation. Performance acceptance,
production backend choice and Phase 8 remain open.

### 2026-12-17 P7.7 offline execution-safety correction

On a separate checkout of reviewed PR #18 head `3c016c3`, the previously
reviewed offline F1/F2 design from safety branch `4d71841` was reconciled with
the current P7.7 implementation. Late conflicting reports are retained and
original exposure is restored conservatively. Reviewed resolution binds the
full conflict set and assertion to scoped proposer/reviewer authorization;
account-scoped broker ticket ownership and ambiguous legacy bindings fail
closed. Pre-existing experimental terminal-review rows are preserved and keep
their portfolio blocked pending separately reviewed migration with authoritative
evidence. The replaced experimental review payload is not wire-compatible with
the corrected reviewed-evidence contract; mixed-version writers are prohibited.

Transaction fallback now re-evaluates on the active database transaction,
Guardian prepared state requires an exact current lineage digest, and unsafe
debug prints were removed. The synthetic protective test uses a committed
post-receipt equity event before publishing fresh exposure. Changed files:
execution contracts, ledger, policy ledger, continuous state, the integrated
Guardian test harness, execution-safety and storage-race tests, `HANDOFF.md`,
and this status. No broker connection or controlled benchmark was run.

Local source-based full regression passed 527 tests before the last legacy
review guard and its additional test; the final focused execution-safety and
storage selection passed 36 tests. Ruff, strict mypy and import boundaries
passed. The PR records the commit and hosted Windows/Linux results. Evidence
digests are references to independently reviewed evidence, not authenticated
broker origin. The pre-P8 performance gate remains open: the earlier 6581aa8
interim report recorded no 99% eligible-admission cells, missed the 20 ms
single-account p95 target and had no complete 100-account P7.7 signal for the
500 ms target. This correction makes no new performance claim. Next gate:
independent review of safety, migration and hosted acceptance; no merge,
production promotion or Phase 8.

## 2026-12-17 — Phase 8 SHIVA offline foundation

The owner authorized simulated SHIVA development in a separate worktree from
P7.7 offline safety baseline `d0e09a9`; PR #18 remains unchanged. The A24
direction is copied verbatim from frozen V11 research commit `16150c3`, without
merging the research branch or changing the master blueprint. Dashboard PR #20
and research PR #19 remain frozen. P7.7 performance, legacy review migration,
broker authentication and recovery remain mandatory production acceptance gates.

The offline-only `src/trishul/shiva` fixture implements durable claim and
uncertainty hold, multi-account independent outcomes, a bounded simulated order
lifecycle, report reconciliation, replay prevention and monotonic latency
instrumentation using existing Guardian and Risk Authority records. An effect
is attempted only after a committed claim and current Guardian checks. Missing
fixture evidence after restart leaves the original claim and shared portfolio
hold unresolved; it is never resubmitted automatically. No external adapter,
broker connection or real order was introduced. The fixture's second Guardian
check and subsequent effect are not atomic with a real venue; authentication,
fencing, exactly-once behavior and physical durability remain unproven.

Changed files: `src/trishul/shiva`, its focused tests, import-boundary checker
and tests, A24, `tasks/CURRENT_TASK.md`, this status and the Phase 8 offline
specification. The expanded focused SHIVA, execution safety, Guardian, policy,
multi-account, risk and import-boundary regression passed 216 tests; Ruff,
strict mypy and import boundaries passed. The draft PR records
the commit and subsequent checks. The next gate is independent offline review;
there is no merge, production backend choice, live connectivity or phase
promotion.

The existing foundation workflow's pull-request branch filter also includes
the frozen P7.7 branch so the stacked Phase 8 draft receives the same offline
Windows/Linux checks. The acceptance commands and isolation controls are
unchanged.

## P7.7 performance closure, focused experiment

Based on eb60f493. The archived diagnostic costs probe on the consolidated manual
one-account fixture committed the offer and refused its stale successor with
guardian_evidence_changed before and after the runtime change. The liability
check passed. Instrumented successful reserve fell from 104 to 93 SELECTs and
six to five BEGINs, with ten INSERTs, fifteen UPDATEs and one COMMIT both times.
See docs/research/phase-07-7-closure for the raw profiles. The runner subsequently
passed the same cost probe with the pinned P7.6 fixture after repairing the
checkpoint keyword incompatibility and duplicate maintenance feed writes.
These are shared-host operation counts. Latency, eligible admission, protection,
storage selection and the complete qualification matrix remain open.

## Matched non-isolated cells, candidate c6ce238

Six raw JSONL files under docs/research/phase-07-7-closure retain every outcome.
Both source revisions ran sequentially with the c6ce238 harness, clean P7.6
fixtures, CPython 3.14.11, manual policy and DELETE/EXTRA. Each file records
its environment, hashes, resource counters, queue times and reopen checks.
Use scripts/benchmark_p77_cell.py with the source and fixture pins in the header,
--phase p77 --repetitions 1 --label non-isolated and its recorded cell settings
(--sustained for the protect files). Each run used one fresh copied store.

| Workload | eb60f493 | c6ce238 |
| --- | --- | --- |
| 1 account, 4 normal waves, eligible commits | 0/2 | 0/2 |
| 5 accounts, 2 shared bursts, eligible commits | 4/10 | 3/10 |
| Complete five-account wave times, ms | 1170, 1095 | 1140, 647 |
| 2 paced bursts, protective claims applied and reconciled | 16/16 | 16/16 |
| Longest protective claim, ms | 210.3 | 362.3 |
| Regular commits during paced bursts | 2/2 | 2/2 |

All six runs passed their liability and reopen assertions. The 85 focused
Guardian, A24 and benchmark tests passed locally with the source tree on the
import path. The older profiling environment lacks the repository asyncio
pytest configuration, so the focused run used -c NUL (four marker warnings).
In the one-account candidate cell sampled peak RSS was 89,112,576 bytes.
These samples cannot size the 100-account service or establish sustained
starvation bounds. Historical PostgreSQL trials are summarized in
docs/specifications/PHASE_07_5_INTEGRATED_PERFORMANCE.md. Retain SQLite as
the offline reference. A backend change cannot resolve the measured stale
Guardian predecessor. Full matrix remains gated on a representative admission
improvement. No eligible successful single-account latency sample was obtained.

Follow-up to c6ce238: policy_ledger reuses the versions, Guardian head and
watcher revisions read within one preflight read transaction and the digest
of its immutable checkpoint. The matched manual cost probe now uses 91 SELECTs
and five BEGINs; writes and both terminal reasons match the baseline.
Profile: docs/research/phase-07-7-closure/after-snapshot-reuse.json. The paired
wave and protective JSONL files above identify the earlier candidate explicitly.
Hosted Windows and Linux passed the first implementation commit in run 50327464223.

Final focused measurements on b520d62 are in the three JSONL files bearing
that revision. One-account maintenance admitted 0/2 eligible; shared five
admitted 4/10 versus baseline 4/10. Two paced protective bursts reconciled
16/16, committed 2/2 regular offers and reached 414.898 ms maximum claim.
Reopen assertions passed. Candidate peak RSS for the one-account cell
was 88,416,256 bytes. Refused offers retain their original predecessor.
The 99% gate failed in the focused workload; successful single-account p95,
100-account completion, sustained bounds and isolated capacity remain open.
Keep SQLite for offline use. Hardware sizing is unqualified.

Reproduce the SQL comparison with the pinned interpreter, using the extended
docs/research/phase-07-7-diagnostics/diagnose.py --cost-revision <full-commit>
--candidate <clean-source-at-commit> --fixture <clean-eb60f493-worktree>
--archive docs/research/phase-07-7-interim-6581aa8/raw-evidence.tar.gz
--out <external-json>. This mode uses the original costs() probe and verifies
both source pins and the historical archive. Baseline is eb60f493, final
runtime is b520d62. Focused timings include profiler and trace overhead.

### P7.7 concurrent maintenance focused follow-up

Runtime correction 554bdff on draft PR #28. Revalidate once under the write
lock for independent prepared admissions, with the original offer and
current Guardian clearance. Preserve committed evidence and distinguish
obsolete offers from current risk holds. Added seven forced-race cases.
Local targeted validation passed 14 selected tests on the corrected head.
The initial broad fallback failed two hosted regressions and was narrowed.
The matched synthetic cells and protective probes passed exact liability
and reopen assertions. Eligible commits at 1/5/10 accounts were 0/6, 11/30,
and 27/60 on the candidate. Current contract rejects mixed portfolio event
times. No capacity gate passed. See docs/research/phase-07-7-maintenance
for raw outcomes, timings, and the decision required for coherent
portfolio publication. Final hosted results are linked in PR #28.

### P7.7 complete portfolio publication experiment

Runtime and benchmark commits 0e5a5d0 and 66cde41 on draft PR #28.
Reused equity, exposure and Guardian validation in one bounded SQLite
write for a complete same-time portfolio. The opt-in path preserves
immediate individual ingestion, original admission evidence and
protection. Seven deterministic publication cases cover cohort visibility,
material drawdown, missing/mismatched inputs, invalid feed, interruption,
lost acknowledgement and duplicate handling. Focused comparison against
d31626e admitted 5/5, 5/25 and 5/50 on the candidate versus 5/5, 15/25 and
35/50 segmented. The paced ten-account writer held the lock up to 459.3 ms
versus 42.2 ms segmented, with 144/144 protective reconciliations each.
The larger matrix remains paused. No batching bound is qualified.
Raw evidence, reproduction, and the next upstream ordering question:
docs/research/phase-07-7-publication/REPORT.md. Hosted CI is linked in PR #28.

## 2026-12-19 — Phase 7.7 independent verification on draft PR #28

Scope and provenance. This report supersedes the unexecuted research
handoff at `6dfdb8c`. It changes the existing experiment driver and the
research and evidence files in `docs/research/phase-07-7-closure/`, plus
`HANDOFF.md` and this status entry. The commit introducing these results
descends directly from `6dfdb8c`. No runtime, schema, dependency, frozen V11
or other workstream changes are included.

Executed evidence. On standard CPython 3.14.11 and SQLite 3.55.0 the corrected
driver ran six domain controls, twelve maintenance/clock arms with isolated
offer counterfactuals, ten stable cache comparisons and eight transaction
profiles. Exact liabilities and reconciliation were checked after reopen in
the transaction probes. Five reference and five candidate diagnostic cells
ran three stores of four waves each. The replay of the archived singleton on
`6581aa8` with `e3514c7` fixtures reproduced 0/6. The current normal singleton
also recorded 0/6 with different refusals. Both focused burst matrices
recorded 30/30 fake protective effects and 30/30 reconciliations each. No
focused cell reached 99% or produced a complete signal.

The current fixture synchronizes checkpoint and exposure, yet the request
snapshot and operational frame can still lag. The current singleton
measurement also contains genuine original-offer evidence conflicts.
Shared INSERTs preserve verified exposure state and advance preparation
revisions. Ordinary per-account writes and existing grouped writes both
preserved exact liabilities. The grouped public API ignored the requested
bound of two and committed five offers in one transaction.

Verification. The existing offline wheel bundle verified 25 wheel hashes
and licenses. Ruff format and lint passed for the corrected driver. The local checkout regression passed 753 tests, and the frozen V11 suite passed 187 tests with pytest-asyncio loaded. Evidence validation checked 12 raw benchmark cells, their terminal and durable timestamps, and the experiment driver hash.
Hosted installed-wheel acceptance is tracked for the exact head of
[draft PR #28](https://github.com/parthmotwani784-lang/Trishul-v2/pull/28).

Limits and next gate. No dedicated benchmark window was established for
these diagnostics. Records preserve prospective eligibility, terminal and
durable timing, refusals, and retained adverse maintenance and protection.
Regular queue residence is available in the normal singleton and protection
rows. Native flush timing, physical durability, sustained protective
starvation and hundred-account performance remain open. Keep every gate
open. Review the fixture and cache controls with the owner before setting
a dedicated focused window and advancing scope.

[Source audit](research/phase-07-7-closure/REUSE_MATRIX.md) ·
[Executed controls](research/phase-07-7-closure/ROOT_CAUSE_REPORT.md) ·
[Raw performance](research/phase-07-7-closure/LATENCY_BREAKDOWN.md) ·
[Owner decisions](research/phase-07-7-closure/IMPLEMENTATION_SEQUENCE.md)

## 2026-12-19 Phase 7.7 fixture timing and preparation follow-up

**Scope and source.** Draft PR #28 was recovered with clean local and remote
head `3cc2389`. Runtime commit `754a7b5` changes
`src/trishul/risk_authority/policy_ledger.py`, the synthetic benchmark drivers
`scripts/benchmark_integrated_guardian.py`, `scripts/benchmark_p77_cell.py`,
`scripts/benchmark_p77_protection.py`, `scripts/benchmark_risk_storage.py`,
and `tests/integration/test_p77_benchmark.py`. Commit `1eb9a20` tightens the
unpaced probe's harness only. This entry, `HANDOFF.md`, and the follow-up
research directory record the evidence. The accepted source comparator is
`eb60f493` and the canonical V11 source at `16150c3` is preserved.

**Verification.** On locked CPython 3.14.11 the local focused Guardian,
policy integration and benchmark suite passed 117 tests. After the unpaced
feeder change, the local harness suite passed 9 tests. Ruff formatting
and lint, strict mypy and import-boundary checks passed. An initial attempt
with an older local virtual environment lacked required locked packages and
was rerun with the consolidated pinned environment. The
[hosted runtime run](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50487106660)
passed 755 installed-wheel tests and 187 frozen V11 tests per platform, with
two identical builds on each OS. The draft PR tracks the exact final evidence
head's separate CI run.

**Evidence and limits.** All 20 cells ran on the shared host under the same
focused harness and preserved all 1,488 original offers. The optimized arm
committed 0/12 singleton, 108/120 ten-account independent and 22/60 ten-account
shared eligible offers. Zero complete waves and no 99% cohort qualified.
Focused restart reconciliation found all 762 reported commits and observed
no additional durable reservation for definitively denied requests. All 120
protective effects applied and reconciled. Five successful profile trials per
runtime retained writes and commit count. SELECTs fell from 91 to 82 and
canonical serialization calls from 53 to 46. A separate probe demonstrated
one repeated exposure read on a fresh preparation after unrelated maintenance,
while the ready snapshot stayed current. These are diagnostic and logical
reopen results. Physical durability and a continuous protective starvation
bound remain open.

**Next gate.** Agree an isolated focused window with the owner. Review the
existing collective batch's ineffective `max_group_size` and the bounded
grouping proposal before any activation. Keep the 1/5/10-account scope until
the focused gate supports expansion. Maintain the current freshness, portfolio,
protection and authoritative transaction checks. Phase acceptance and promotion
remain open.

[Report and reproducible raw evidence](research/phase-07-7-closure/follow-up/REPORT.md)

## 2026-12-20 Phase 7.7 current-state Guardian research

**Scope and source.** This draft PR #28 follow-up starts from `baa6731`. It adds
`scripts/p77_guardian_shadow.py`, the independent uncontended mode in
`scripts/benchmark_p77_cell.py`, and deterministic integration cases in
`tests/integration/test_p77_guardian_shadow.py` and
`tests/integration/test_p77_benchmark.py`. This commit also updates
`HANDOFF.md`, this status and the scoped-revalidation research directory with
the emitted evidence, replay driver, safety contract, grouping proposal and
isolated runbook. Production source and frozen V11 at `16150c3` are preserved.

**Executed verification.** On locked CPython 3.14.11, 44 local focused tests
passed across the shadow, benchmark, collective allocation/recovery and
simulated dispatch suites. Ruff format and lint, strict mypy and import
boundaries passed. The deterministic runner recorded 15 scenarios, including
two positive same-effect comparisons and 13 withheld comparisons. All tests
of read-only shadow evaluation preserved the original durable state. The
current strict path still refused both complete-cut originals. The existing
public group bound of two committed three shared offers in one transaction.
The independent control used three transactions, with exact liabilities and
reopening verified for both. Earlier shared-host occupancy remains
diagnostic. Exact-head hosted Windows and Ubuntu acceptance is tracked on
draft PR #28.

**Limits and next gate.** The owner confirmed that HistData and simulator work
prevented an isolated window. Controlled benchmarking remains deferred until
explicit confirmation that competing workloads have stopped. This iteration
ran deterministic tests and a one-offer harness check and did not run a heavy
matrix. The new uncontended mode and the concurrent maintenance arm preserve
their own original-offer denominators. The 99%, 20 ms and 500 ms targets stay
open. The comparison confers no authority and does not establish a full
material-history witness, performance qualification or physical durability.
Grouping, domain-scoped cache invalidation and scoped authority remain
research proposals for review. Phase 7.7 remains open.

[Shadow report, deterministic evidence and proposed contracts](research/phase-07-7-closure/scoped-revalidation/REPORT.md)

## 2026-12-20 Phase 7.7 scoped-cache and bounded-group probes

**Scope and source.** Draft PR #28 research starts at `a3de50f`. This commit
adds `tests/integration/test_p77_dependency_probes.py` and the scoped-revalidation
dependency report, four-arm controlled comparison protocol and raw JSONL.
It also updates `HANDOFF.md` and this entry. The probes compose the existing
risk authority, SQLite transactions and priority writer. The Guardian shadow
continues to carry no authorization. The source tree and frozen V11 remain
at their accepted implementations.

**Executed evidence.** The locked CPython 3.14.11 focused suite passed 45 tests
covering dependency probes, shadow cases, collective recovery, and simulated
execution. Eleven probe records were archived. A scoped witness skipped the
single exposure reload after unrelated maintenance and preserved refusal
after a shared peer published a half pair. Same-snapshot context reuse
matched the canonical prepared plan while reducing SELECTs from 21 to 15,
canonical serialization calls from 16 to 13, and record digest calls from 11
to eight. Both paths ran the canonical evaluator once. After a shared member
reserved, the exact member-policy limit still blocked new risk. The warm
context/cold reader disagreed following a clock regression, and both canonical
preflight and transactional Guardian still withheld the effect.

The bounded composition kept whole represented shared cohorts, preserved
original outcome order, and exercised protective priority, group expiry with
rollback, a material kill, post-commit acknowledgement loss, and exact
liabilities after reopening. The group with an uncertain outcome stopped the
later group. Ruff format and lint, strict mypy, import boundaries, and frozen
source diff checks passed. Hosted Windows and Ubuntu acceptance is tracked on
the exact draft PR head.

**Limits and next gate.** The counts cover deterministic work and outcomes,
without qualifying latency or capacity. The existing runtime scheduling and
collective APIs are the reference. Cache activation requires dependency,
publication-time and storage provenance coverage. Timing the proposed
treatments requires a pinned benchmark-only integration and explicit owner
confirmation of isolation. No heavy performance matrix was run. The 99%,
20 ms and 500 ms acceptance targets and Phase 7.7 remain open.

[Dependency evidence and controlled comparison protocol](research/phase-07-7-closure/scoped-revalidation/DEPENDENCY_AND_GROUPING.md)

## 2026-12-20 Phase 7.7 four-arm harness ready

**Scope and source.** Draft PR #28 continues from `dd23844`. The benchmark
adapter in `scripts/benchmark_p77_arms.py` is wired through
`benchmark_integrated_guardian.py`, `benchmark_p77_cell.py`,
`run_p77_matrix.py`, and `summarize_p77_matrix.py`. Deterministic coverage is
in `tests/integration/test_p77_benchmark.py` and
`tests/integration/test_p77_dependency_probes.py`. This entry, `HANDOFF.md`
and the controlled comparison plan record the command and evidence. Production
source, the existing read-only shadow implementation, and frozen V11 at
`16150c3` retain their pinned source.

**Correctness evidence.** The scoped adapter uses the canonical exposure
builder and validates the common cut and half-open publication windows. It
rejects cached exposure before publication and rebuilds on a backwards clock
read inside a valid window. Prepared-context reuse requires a valid time
floor and matching scoped inputs. The tests compare exact plans, proofs,
expiry, liability and original-request reopen outcomes. An unrelated-domain
rebase was reproduced in the existing mixed collective batch. The opt-in
grouped arm checks original membership under the existing SQLite write lock,
keeps shared cohorts intact, and reuses the current priority writer. Protective
priority was observed across real commits, and expiry and a lost acknowledgement
were tested with original-key recovery. The shadow evaluates saved database
cuts outside offer windows and contributes no admission result.

The harness plans 44 focused cells, including the oversized cap controls, and
writes a resumable manifest, raw per-offer records and a summary. The local
focused suite passed 65 correctness tests on locked CPython 3.14.11, including
one-cell functional checks and a stubbed full manifest and resume check. Ruff,
strict mypy and import boundaries passed. Hosted Windows and Ubuntu checks are
tracked on the final draft head.

**Next gate.** The harness is ready. Controlled measurements were deferred
pending explicit owner confirmation that competing workloads are paused.
The harness-only treatments do not change collective semantics, Guardian
authority or scheduling in production. The 99%, 20 ms and 500 ms acceptance
targets and Phase 7.7 remain open.

[Controlled command and harness evidence](research/phase-07-7-closure/scoped-revalidation/CONTROLLED_COMPARISON.md)

The exact historical fixture worktree produced the 44-cell dry plan. All four
arms passed one-offer functional and reopen checks against that fixture. Five
matrix tests passed again after separating the fixture's lockfile provenance
from the common P7.7 runtime lock.

## 2026-12-20 Phase 7.7 focused benchmark evidence at `2e44fc6`

**Scope and files.** The existing draft PR #28 harness ran all 44 focused
cells on pinned CPython 3.14.11 and SQLite 3.55.0. This evidence commit adds
`docs/research/phase-07-7-closure/controlled-2e44fc6/` with the report,
per-cell metrics, hash manifest and raw archive. It updates this status and
`HANDOFF.md`.

**Execution.** The serial benchmark ran 03:11:43–03:21:41 IST. Elapsed wall
time was 9m 57.9s, including two monitored pauses. The same manifest resumed
twice. The contended attempts for cells 9 and 33 were preserved and rerun.
There were 3,336 original offers, 2,886 eligible offers, 2,241 commits and
241 complete durable waves. No concurrent cell met the 99% eligible target.
Uncontended singleton p95 ranged from 31.5 to 50.6 ms. The fitting ten-shared
grouped arm increased protective claim p95 from 143.5 to 323.7 ms. The
read-only shadow recorded 46 same-effect comparisons without adding any
authorized outcomes.

**Checks and limitations.** All 44 cells passed exact liability and reopen
checks. All 132 synthetic protective actions committed and reconciled. The
65 focused regression tests passed after measurement, including injected
lost acknowledgement, cache publication and clock checks, group controls,
the shadow and simulated dispatch. Source, dependency and V11 paths were
verified against the reviewed head. Original intent IDs and eligibility
counts matched across paired cells. Later concurrent maintenance produced
151 differing offer payload digests. The pinned harness traces writer-path
SQL and omits matrix-wide serialization, digest and protective-deadline
counters. These limitations and the adverse samples remain in the report.

**Next gate.** Review a focused replay with matched maintenance evidence
and exact offer payloads before selecting an optimization. The 99%, 20 ms,
500 ms complete 100-account, protective starvation and promotion gates
remain open.

[Controlled comparison evidence](research/phase-07-7-closure/controlled-2e44fc6/REPORT.md)

## 2026-12-20 Phase 7.7 matched replay and singleton diagnosis

**Scope and files.** Draft PR #28 follow-up df6ce4c updates the integrated
Guardian driver, focused cell, benchmark arms and SQLite probe. The two
integration test files cover fixed replay and scoped preflight parity. The
scoped-revalidation report and diagnostic archive record the results.
Production source, the dependency lock and frozen V11 remain unchanged.

**Evidence.** The 44 completed-cell hashes verified. Across 2,592 original
offer pairs, all 151 payload differences appeared on the maintained account
in later concurrent waves with differing preceding maintenance histories.
The fixed replay uses one frozen maintenance arrival per fresh fixture
copy. Closed-loop offers continue to follow actual durable outcomes.

**Measurements and limitations.** All 48 non-isolated singleton diagnostic
offers committed with exact liability and restart reconciliation. Baseline
unprofiled offer-to-commit p95 was 47.10 ms. The p95 remainder after removing
write acquisition and hold was 35.09 ms. Scoped reuse reduced SELECTs from
164 to 159 per profiled repetition. Scoped timing showed no improvement on
this host. The opt-in profiler materially increased latency. Its attribution
and the original controlled results are available in the report.

**Checks.** 68 focused tests passed. The two matched replay scenario tests
passed again after the final benchmark-only adjustment. Ruff lint and format,
mypy, import boundaries, diagnostic archive integrity and PowerShell runbook
parsing passed.

**Next gate.** Run the eight-cell matched comparison in a newly confirmed
isolated window. Preserve all original denominators and 99%, 20 ms and
500 ms targets, protective safety and starvation, exact liability and durable
recovery. The full 100-account gate and Phase 7.7 promotion remain open.

[Matched replay and diagnostic evidence](research/phase-07-7-closure/scoped-revalidation/MATCHED_REPLAY_AND_PROFILE.md)

## 2026-12-20 Guardian diagnostic instrumentation in progress

The benchmark-only Guardian diagnostic reports session, enrollment, checkpoint,
registry, reconciliation, margin and connectivity mismatches in the snapshot
where the existing guard returned guardian_evidence_changed. Protective test
failures now include the observed status, reason, maintenance, call and writer
records. Source authorization and dependencies remain unchanged.

The benchmark integration suite passed 24 tests. The diagnostic matched replay
and mismatch subset passed nine tests. Two reconciliation retry boundary tests,
the duplicate retry probe, the changed-risk-ceiling probe and the two existing
maintenance successor cases passed. Ruff, mypy and import-boundary checks passed.

Full publication-boundary cases, wrong-account evidence, broader economic
changes and fault-injected retry recovery remain open. Phase 7.7 acceptance
gates and the authorization review remain open. No controlled benchmark ran.

## 2026-12-20 Guardian boundary and retry follow-up

An instrumented, non-isolated matched diagnostic used three repetitions in
each five-account independent/shared baseline/scoped cell. All 12 Guardian
evidence-change refusals reported checkpoint, registry and reconciliation
mismatches in the guard snapshot. All 60 original offers remain represented.
The raw JSONL and boundary report are under scoped-revalidation.

Four rotated two-account cases exercise checkpoint, registry, reconciliation
and Guardian publication with independent and shared portfolios. They test a
benchmark-only pre-submission coherent candidate using the unchanged original
request, canonical fixture construction and existing Guardian and ledger.
They reopen the store and check exact liabilities and original identity.

The retry cases cover actual incomplete-pair reconciliation, expiry, unknown
outcome, duplicate requests, wrong account, risk ceiling, quantity, entry,
stop, strategy and synthetic discarded commit acknowledgement. Revalidation
of an already refused stale offer remains an unapproved semantic change.
Original Phase 7.7 targets and all broader recovery and performance gates
remain open. No controlled timing was performed.

Focused regression run passed 100 tests across the P7.7 benchmark, dependency
probes, Guardian shadow, risk storage, integrated performance and SHIVA tests.
The strengthened lost-acknowledgement replay passed separately. Ruff lint and
format, mypy and import-boundary checks passed.

## 2026-12-20 Benchmark-only readiness prototype

The opt-in readiness arm uses existing scoped projections, prepares outside the
priority writer and submits prepared authorization through the canonical
Guardian and ledger. It preserves the original request and tracks attempts,
locked plan consumption and canonical recalculation. Unknown results fence
the remaining benchmark wave and later waves. No operational path changed.

One non-isolated trial per arm found the same admission yield across baseline,
scoped and readiness, with readiness consuming 1/1 singleton, 4/5 independent
and 1/5 shared prepared plans. Diagnostic samples are not timing qualification.
The raw attempts and controlled 1/5/10 plan are in READINESS_PROTOTYPE.md.
Original Phase 7.7 gates, sustained protection, wider crash and contention
coverage and owner review remain open.

The focused benchmark, dependency, Guardian shadow, risk storage, integrated
performance and SHIVA regression suite passed 112 tests. Later readiness
boundary and duplicate tests passed separately. Ruff, mypy and import-boundary
checks passed. The runbook parsed successfully. The evidence remains
synthetic and non-isolated.

## 2026-12-20 Streaming readiness experiment

The benchmark-only streaming arm removes the all-account preparation barrier,
retains input order within each portfolio and refreshes changed projections
before first submission. It uses the existing priority writer, Guardian and
ledger. Unknown outcomes fence subsequent submissions. The delayed independent
account, shared order and injected lost acknowledgement cases passed.

Two non-isolated five-account trials per arm recorded 8/10 versus 10/10
independent admissions for readiness and streaming, and 10/10 for both shared
arms. The raw records and limitations are in STREAMING_READINESS.md. Baseline,
scoped and streaming are the proposed controlled comparison candidates.
Original Phase 7.7 gates remain open.

The focused benchmark, dependency, Guardian shadow, risk storage, integrated
performance and SHIVA suite passed 116 tests. Seven additional streaming,
Guardian veto and protective-priority cases passed after the parameter update.
Ruff, mypy and import-boundary checks passed. The diagnostic run predates the
final test-only changes. No controlled timing was performed.

## 2026-12-20 Controlled streaming comparison at 2a54f9c

The owner confirmed an isolated window. The 15 serial cells compared baseline,
scoped and streaming across singleton and five/ten account independent/shared
cohorts. Streaming admitted 299/300 concurrent eligible offers, versus 240/300
for each reference arm. Streaming singleton p95 was 42.31 ms and protective
claim p95 increased in each concurrent cohort. All 240 protective actions
committed and reconciled. All 809 committed originals replayed after reopen
and all 121 noncommitted originals were absent.

A resident Hermes process accumulated 5.67 CPU seconds over the 145-second run.
Host activity, matching inputs, raw cell outputs and checksums are retained in
the controlled report. The 20 ms singleton, 100-account, sustained protection,
physical durability and Phase 7.7 acceptance gates remain open. The benchmark
did not inject a process crash or lost acknowledgement.

Post-comparison Guardian, dependency and risk-storage regression checks passed
147 tests. Ruff lint and format, mypy, import-boundary checks and evidence
archive integrity passed. The retained raw archive includes a preliminary
report with incorrect aggregate arithmetic; the checked summary and current
report contain the corrected totals. Further streaming-specific process-crash
and sustained-starvation qualification remain open.

## 2026-12-20 Readiness notification experiment

The benchmark-only notified arm adds publication wakeups with a bounded fallback
to the existing streaming path. Readiness telemetry retains original submission
delay and separates preparation from waiting, including refreshed attempts.
Two non-isolated five-account trials per arm admitted every offer. Independent
attempts fell from 65 to 13, while shared attempts remained 11. The diagnostic
does not qualify latency. Raw records and caveats are in NOTIFIED_READINESS.md.

Streaming-specific separate-process crash and sustained protective-starvation
qualification, incremental shared refresh, detailed writer-cost attribution
and the original Phase 7.7 performance gates remain open.

The focused benchmark, dependency, Guardian shadow, risk storage, integrated
performance and SHIVA regression suite passed 119 tests. Three subsequent
notification and refresh-telemetry cases passed. Ruff, mypy and import
boundaries passed. The notification diagnostics predate the final counter
accumulation correction, as recorded in the research report.

## 2026-12-20 Scoped wakeups and incremental preparation

The benchmark-only notification uses account and portfolio generations and
committed fixture publication signals. The incremental arm reuses prior account
state only through canonical account preparation and final locked checks.
The two-trial non-isolated shared diagnostic admitted 10/10 streaming and 9/10
each notified and incremental. Raw adverse results and earlier attempts are
retained in SCOPED_WAKEUP_INCREMENTAL.md.

Separate-process pre-commit and post-commit crashes passed for streaming and
notified arms. A ten-action protective queue test passed for both. A shared
capacity test admitted one of two competitors and verified exact liabilities.
The finite protection test does not prove a sustained starvation bound. No
canonical writer optimization was justified by the overlapping diagnostic
profile. Controlled qualification and original Phase 7.7 gates remain open.

The focused regression suite passed 132 tests during implementation. The
latest dependency-probe file passed 52 tests, and the subsequently added
mixed-portfolio capacity case passed separately. These include four actual
child-process crashes and finite ten-action protective queues in streaming
and notified modes. Ruff, mypy and import-boundary checks passed. The final
diagnostics were non-isolated and overlapped regression tests.

Ubuntu hosted acceptance at 537ae06 failed the mixed-portfolio independence
test when a shared refresh blocked the coordinator. The refresh now runs on
the existing bounded preparation pool. A held-refresh regression verifies the
unrelated portfolio commits before release. The post-fix focused suite passed
134 tests, and the additional held-refresh case passed separately. The
post-fix non-isolated diagnostic retained 9/10 shared admissions for notified
and incremental versus 10/10 streaming. The original failed CI evidence and
all diagnostic attempts remain available.

## 2026-12-20 Five-arm comparison preparation

The two retained shared refusals reached canonical recalculation and returned
reconciliation pending. Exact publication interleaving was not recorded.
Incremental separate-process crashes before and after commit recovered the
original request with exact liabilities. Existing account membership is pinned,
so successful portfolio-transfer wakeups remain untestable through that path.
A finite ten-action protective fixture had no observed deadline misses in one
run per experimental arm. The non-isolated profiled singleton sample does not
establish a latency cause. FOLLOWUP_23C8FFD.md prepares the 25-cell run for a
new owner-confirmed isolated window. All Phase 7.7 gates remain open.

The focused benchmark, dependency, Guardian shadow, risk-storage, integrated
performance and SHIVA suite passed 138 tests. Ruff, mypy, formatting and
import-boundary checks passed. The finite protective-queue results and the
profiled singleton evidence are diagnostic. Membership transfer and a
continuous protective starvation bound remain open.

## 2026-12-21 Five-arm matched comparison at f779a32

The owner-confirmed window produced 25 serial cells with ten fresh stores each.
All original offer and fixture input digests matched across arms. All singleton
p95 values exceeded 20 ms. Ten-shared streaming, notified and incremental
admitted 98/100, 99/100 and 98/100, with offer-to-commit p95 819.05, 752.08
and 656.50 ms and protective claim p95 120.39, 96.51 and 88.67 ms. Baseline
admitted 80/100, with p95 414.16 and 47.63 ms respectively.

All 400 protections applied once and reconciled. All 1,424 committed original
requests replayed and 126 others were absent on reopen, with exact liability
checks. Hermes accumulated 8.91 CPU seconds during the window. The host and
raw evidence are retained. No lost acknowledgement or process crash was
injected. The 100-account, sustained protection, physical durability and
Phase 7.7 acceptance gates remain open.

## 2026-12-21 Operational architecture feasibility

The study compares existing incremental SQLite, WAL/FULL, independent
constraint-domain stores, scoped PostgreSQL transactions and account lanes.
It records transaction and recovery contracts, earlier P6.6B/P7.5/P7.6/P7.7
evidence, migration and rollback requirements and operational costs. No
equivalent current PostgreSQL environment was verified in PATH or the checked
foundation directories. The existing disposable full-Guardian trial is a
prototype, but not a matched implementation of the latest workload.

Ten selected offline protective, capacity and crash cases passed. Two Guardian
priority and sustained-protection tests separately passed; their finite scope
does not establish an indefinite starvation bound. No timing qualification,
production backend choice, membership migration or phase promotion is established.

Local validation: 10 selected recovery, contention and protection cases and
two additional Guardian priority tests passed. Ruff format and lint, mypy,
import boundaries and git diff whitespace checks passed. No canonical runtime
files or dependency locks changed. Commit and hosted acceptance: see PR #28.

## 2026-12-21 Offline PostgreSQL Guardian prototype

Changed files: scripts/trial_guardian_postgres.py,
tests/integration/test_p77_postgres_trial.py, the feasibility report, the
PostgreSQL trial runbook, two raw JSONL files, HANDOFF.md and this file.
Eleven opt-in PostgreSQL synthetic tests passed, including exact liability parity,
shared contention, priority, lost acknowledgement and server crash recovery.
The matched one/five-account wave used identical recorded inputs; sample
outcomes matched but do not qualify performance or complete safety. The
PostgreSQL trial adapter trigger translation was corrected. SQLite authority,
locked dependencies and frozen V11 remain unchanged. Actual Guardian client
crashes around COMMIT, complete evidence parity and controlled 10-account
comparisons remain open. No backend selection or phase promotion. Next gate:
complete correctness gaps and obtain explicit isolated-window confirmation.
Commit and hosted acceptance: see PR #28.

Validation: 11 opt-in PostgreSQL tests and 171 Guardian/dependency/benchmark
regression tests passed. Ruff format/lint, mypy, import boundaries and diff
whitespace checks passed. Hosted acceptance runs on the pushed PR commit.

## 2026-12-21 PostgreSQL ten-account correctness

Ten-account independent and shared matched diagnostic inputs and sampled
per-request outcomes matched across SQLite and PostgreSQL, including proof
digests, duplicate replay and exact liabilities. Both protections per wave
applied and reconciled. Client processes crashed immediately before and after
Guardian COMMIT; original identity reconciliation passed. Thirteen opt-in
PostgreSQL tests and nine focused recovery/priority tests passed. One-second
client/server CPU, memory and I/O samples and all diagnostic attempts are
retained in docs/research/phase-07-7-closure/postgres-ten-account/. This is not
controlled performance evidence; a complete repeatable controlled runner,
sustained protection and 100-account qualification remain open. No authority
or dependency change. Next gate: controlled runner readiness and a newly
owner-confirmed isolated window. Commit and hosted checks: see PR #28.

## 2026-12-21 Serial PostgreSQL comparison runner

Prepared a serial five-cohort SQLite/PostgreSQL baseline runner with alternating
backend order, fresh synthetic stores, input and recovery checks, separate
client/server telemetry, hashes, retained attempts and resumable checkpoints.
Controlled execution requires a new owner-confirmed isolation window and
retained host evidence; no controlled timing was run. The runner report at
docs/research/phase-07-7-closure/postgres-runner-validation/REPORT.md records
commands, bounded diagnostics and limitations. SQLite remains authoritative;
100-account, sustained-protection and Phase 7.7 gates remain open.
Changed files include the trial and comparison scripts, runner tests, this
status/handoff and research reports and diagnostic evidence. Commit and hosted
acceptance: see PR #28.

Validation: 16 PostgreSQL and runner tests, and 25 existing P7.7 benchmark
regressions passed. Both backend orders completed real one-account diagnostic
cells with original admissions, maintenance/protection inputs, telemetry and
verified checkpoints. No controlled window was used. Hosted acceptance: PR #28.

Hosted Linux acceptance at 533fd30 failed its type check because the runner
referenced a Windows-only subprocess constant. The reference was corrected;
local Linux-targeted mypy and runner regression tests passed. Hosted acceptance
on the correction remains the next check.

Hosted Windows acceptance at 02d8dbb recorded 856 passed, 12 skipped and
two failures: a notification test raced its fallback poll, and a bounded
protective scheduling test timed out waiting for its first protection. The
notification test now gates publication at the captured wait boundary while
retaining the same readiness and safety assertions. Both notification cases
passed locally; the unchanged protective test passed three isolated reruns.
The original Windows result is retained and the protective timeout remains
a finding until the new hosted acceptance completes.

The completed comparison runner also passed bounded non-isolated checks for
five independent/shared and ten independent/shared accounts; raw paired input,
proof, recovery and telemetry evidence is retained in the runner report.
These diagnostic cells are not performance qualification.

## 2026-12-21 Revised disturbance handling

The two interrupted comparison attempts and their checksums are preserved in
docs/research/phase-07-7-closure/postgres-disturbance-evidence/. Their affected
cells are non-qualifying for a strictly isolated timing claim. Defender activity
coincided with broad cluster startup in both; sampled diagnostics also overlapped
fixture and workload phases, without identifying file access or proving cause.
The revised runner classifies setup, workloads and offer windows separately,
continues through screened disturbances, retains all results and distinguishes
integrity-only markers from host classification. Unsafe resources, sampler
failure, integrity failures and malfunction retain safe-boundary stops. A
300-second watchdog requests a boundary stop without killing an uncertain
transaction. The proposed revised plan and a new window require owner approval;
no new controlled timing was run. SQLite remains authoritative and Phase 7.7
and all original acceptance targets remain open.

Changed files: benchmark trial, comparison runner and Windows sampler scripts;
runner regression tests; this status and handoff; the prior runner report; and
the disturbance plan, retained synthetic evidence and checksums. Tests: 23
focused PostgreSQL/runner tests and 25 benchmark regression tests passed;
final runner-specific tests and static checks rerun after minor follow-ups.
Hosted acceptance and commit: see draft PR #28.
