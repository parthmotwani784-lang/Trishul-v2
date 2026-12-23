# TRISHUL V2 offline integration handoff

## Phase 7.7 independent preparation correction

The existing experimental readiness arm now isolates `PreparedAccounts`
refresh lanes per account. A deterministic collision probe proves an unrelated
prepared account can commit while another colliding account is held, with
canonical authorization and recovery unchanged. This is benchmark-only and
does not establish a performance improvement or explain the latest baseline
refusals. The [research note](docs/research/phase-07-7-closure/scoped-revalidation/CACHE_LANE_COORDINATION.md)
records the regression and remaining gates.

## Phase 7.7 matched database comparison, 2026-12-21

The owner-approved serial comparison at source `e2ceee9` completed all 50
paired cells; every workload was classified disturbed. Both backends admitted
240/310 eligible offers, completed 0/50 waves and agreed on all per-request
outcomes, proofs and liabilities in this workload. The 200 protective operations
across both backends committed without recorded deadline misses. PostgreSQL
latencies were higher in this disturbed comparison. See the [report and raw
evidence](docs/research/phase-07-7-closure/postgres-approved-window-20261221/REPORT.md)
for all denominators, recovery, telemetry and limitations. SQLite remains
authoritative; Phase 7.7 and the uncontended singleton, 100-account, sustained
protection and physical-durability gates remain open.

## Current status - accepted synthetic offline baseline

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

The launcher reports a bitmask on normal completion. Bit 1 marks denied or
unresolved execution, bit 2 marks failed or pending auxiliary services, and
bit 4 marks monitor failure. Zero means the enabled checks completed. An
interrupt exits with 130 after cleanup. The flags are evidence for review,
and confer no execution or protective authority. Operational freshness and
notification lease time run independently of simulated trading time. See the
[PR #25 independent review](docs/PR25_INDEPENDENT_REVIEW.md) for findings,
evidence and the offline acceptance recommendation.

## Reviewed A24 milestone (historical)

[PR #24](https://github.com/parthmotwani784-lang/Trishul-v2/pull/24) is frozen at
`eabd61f7bcbd2d60b984b27ba1f9f8d462df913a` on
`phase-a24-runtime-offline`. The PR remains draft. It is stacked on SHIVA
PR #23 at `9cef4ff`, which uses P7.7 PR #18 at `d0e09a9`. The four shared
V11 sources match PR #19 at `16150c3`.

The completed synthetic path runs a frozen V11 signal through Guardian's
atomic protected reservation and SHIVA's durable fixture bracket. Exact fixture
witnesses must reconcile with the ledger before strategy position state changes.
Recovery replays feature, authorization, execution and reviewed exit evidence in
order. A lost acknowledgement is resolved against the original effect. Stop-loss,
take-profit and strategy-driven closes use Guardian's independently reviewed
reduction path. The original version retains position and exit ownership across
revocation and upgrade.

On pinned CPython 3.14.11, the hosted Windows 2025 and Ubuntu 24.04 jobs each
passed **574 installed-wheel tests**. The local Windows acceptance run also
passed all 574 tests. These runs covered reproducible wheels, strict typing,
import boundaries, schemas, partial and complete fills, cancellation, missing
or unknown evidence, lookup-only recovery, and original-version exits.
[Hosted acceptance run](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50150856219)

Recovery requires the original immutable strategy definition. The fixture
retains conservative ledger liability after a reviewed reduction. Existing
mixed-version store migration, real venue authentication, P7.7 performance,
physical durability and production resource-isolation gates remain open.
[Project status and prior evidence](docs/PROJECT_STATUS.md)

## Accepted consolidated offline baseline

The owner authorized implementation from `94d4f8c`. The integration branch was
`integration/consolidated-offline-18-24`. It inherits the reviewed risk,
SHIVA and A24 stack exactly once. It adds pinned V11 source and Night Backtester
from PRs #19/#22, durable notification corrections from #21 and the scoped
Dashboard from #20. The A24 engine and its financial authority paths are
inherited from the frozen stack. The consolidated integration adds an intake
shutdown switch to the A24 Decision Engine.

The wheel is still `trishul-v2`. It includes both package namespaces and
canonical frozen V11 modules. Night Backtester uses those installed modules
and has a standard-library CLI. The launcher runs optional V11 research in a
separate child with its own working directory, a bounded candidate count,
deadline and restricted environment. Dashboard and notification consumers
observe committed evidence on the cold path. They have no activation or
execution authority.

### Local startup

Run from the installed wheel using pinned CPython 3.14.11.

```text
python -m trishul.offline --help
python -m trishul.offline --root PATH --config SETTINGS.json --scenario STEPS.jsonl
python -m night_backtester.cli run --work-dir PATH --target 1
```

The offline launcher expects provisioned `risk.sqlite` and `registry.sqlite`
under the fixture root and reconstructs `features.sqlite` on first use.
`OfflineSettings` identifies offline accounts, trust, reviewers, frozen
fixture strategy bindings and the injected start time. Bindings require the
expected V11 configuration digest and approval in the existing registry.
`MarketStep` forwards an aligned completed bar and optional, manually supplied
`PolicyAdmission` per emitted signal. `FillStep` advances an already authorized
fixture order. The scenario has a bounded file size and step count. Reviewed
Guardian reductions retain their existing typed APIs and approval requirements.

Optional settings enable a local notification outbox, a separate research
process and the read-only Dashboard. Use `--watch` to keep the observers up.
The dashboard binds to loopback and reads an externally supplied
`TRISHUL_DASHBOARD_TOKEN`. The credential is scoped to configured display
aliases. The fixture's time advances from scenario steps. Stop intake first on
shutdown. Reconciliation and separately reviewed protection retain their
existing paths. Unknown effects need their original evidence.

### Operating scope and limitations

Notification retry state is fenced by an expiring SQLite claim. The worker
records a stable recipient attempt before calling the provider, persists results
per recipient, retries only due failures within the configured bounds and
explicitly dead-letters an unknown effect. P0 has finite reserved headroom.
The external provider idempotency and delivery reconciliation gate remains open.

The launcher supports the configured V11 fixture strategy family and
provisioned offline stores. It performs no live data discovery or automatic
strategy promotion. Research uses synthetic local datasets. The Dashboard
publishes bounded scoped execution and notification observations and local
research status. Production SLOs, host resource contention, legacy and
mixed-version migration, physical durability, venue/data authentication,
external notifications and production acceptance remain out of scope. P7.7
capacity and latency acceptance remain open.

Use the [integration plan](docs/INTEGRATION_PLAN_PRS_18_24.md) for source pins
and the [project status](docs/PROJECT_STATUS.md) for executed checks and remaining
gates. Roll back the baseline as a wheel plus a compatible fixture
store copy and reconcile outstanding original effects before resuming. The
frozen branches remain reproducible review anchors.

P7.7 performance branch starts at eb60f493. The first focused comparison removes
one redundant eligibility read in the same transaction and skips ordering a
single account. The benchmark now writes each maintenance feed once with the
checkpoint event time. See PROJECT_STATUS.md and docs/research/phase-07-7-closure.
The next gate is matched qualification including protective and restart workloads.

At c6ce238, matched one-account maintenance admitted 0/2 eligible offers on
each revision; five-account shared burst admitted 4/10 before and 3/10 after.
Keep qualification paused at the focused gate. Any proposal to rebind an
in-flight offer to successor Guardian evidence requires a reviewed authority
contract. Test scheduling alternatives against original offers and retain
maintenance arrival, completion and protective waits in any comparison.

The final runtime candidate b520d62 reduced successful focused admission to
91 SELECTs, with unchanged writes, and committed 4/10 eligible shared offers.
The raw cells, runnable cost probe and remaining gates are in PROJECT_STATUS.md.

Maintenance follow-up at runtime commit 554bdff. Harmless Guardian refreshes
now allow one locked reevaluation of the unchanged independent offer.
Material updates and incomplete exposure still veto. The 1/5/10-account
evidence did not qualify the admission gate. The next decision is how to
publish a complete portfolio evidence cut while bounding writer hold time.
See docs/research/phase-07-7-maintenance/REPORT.md and draft PR #28.

The opt-in complete portfolio publication experiment is on draft PR #28.
On the matched workload it traded intermediate-state refusals for more
original-offer Guardian vetoes and lengthened protective queue times.
The 1/5/10-account and paced results are in
docs/research/phase-07-7-publication/REPORT.md. Keep the full matrix paused.
The next review concerns offer timing relative to a durable complete cut.
---

## 2026-12-19 Phase 7.7 independent diagnostics

Draft PR #28 continues from the reviewed `6dfdb8c` handoff. The existing
CPython 3.14.11 environment ran the corrected offline root-cause driver,
the historical singleton replay and matched 1/5/10-account candidate and
reference cells. The historical and current singleton each returned 0/6
eligible admissions with different reasons. The candidate reached 108/114
with ten independent accounts and 24/60 with ten shared accounts. These
runs were diagnostic.

The existing grouped write works, and its public size parameter currently
has no effect. Shared reservations advance peer cache revisions while
preserving Guardian heads and ready exposure in the peer-only control.
Unrelated independent portfolios kept their cached state through maintenance.
The clock replay separates historical feed skew, residual request/frame skew
and conflicts with unchanged in-flight offers.

Review the [cause report](docs/research/phase-07-7-closure/ROOT_CAUSE_REPORT.md),
[raw measurements and profile](docs/research/phase-07-7-closure/LATENCY_BREAKDOWN.md)
and [implementation decisions](docs/research/phase-07-7-closure/IMPLEMENTATION_SEQUENCE.md).
The next gate is owner review of coherent fixture timing and measured cache
reuse, followed by a dedicated focused window. Phase 7.7 acceptance stays open.

## 2026-12-19 Phase 7.7 fixture and cache follow-up

Draft PR #28 continues from reviewed `3cc2389` on `feature/p77-performance-closure`.
Runtime commit `754a7b5` reuses immutable evidence identities already read in the
same SQLite snapshot. The synthetic coherent timing arm updates future offers
only and preserves the original fixture as a control. Harness commit `1eb9a20`
adds a regular admission feeder for the unpaced protective contention probe.

The 20 matched diagnostic cells retained all 1,488 original offers. The coherent
fixture removed all observed event-time skew, and the optimized arm committed
0/12 singleton, 108/120 ten-account independent, and 22/60 ten-account shared
eligible offers. There were zero complete waves. Five successful singleton
profiles per runtime consistently reduced SELECTs from 91 to 82 and canonical
serialization calls from 53 to 46. The focused stores passed exact liability and
reopen checks. The initial hosted runtime run passed 755 installed-wheel tests
and 187 frozen V11 tests per platform.

The [follow-up report](docs/research/phase-07-7-closure/follow-up/REPORT.md)
contains the raw evidence, unpaced contention results, the ineffective public
group-size finding and the logical risk-domain probe. The next gate is owner
coordination of an isolated focused window. Any activation of transaction
grouping, scoped authorization or a new evidence freshness contract requires
review. Phase 7.7 remains open.

## 2026-12-20 Phase 7.7 current-state Guardian shadow

Draft PR #28 continues from `baa6731`. A dedicated read-only comparison found
that the exact original effect still fit two synthetic complete successor
cuts, one independent and one shared. The strict original offers remained
vetoed. Mixed epochs, partial feed updates, excess liability, a revoked lease,
active protection and material Guardian history still caused shadow refusal.
No shadow comparison wrote a reservation, outbox, claim or other evidence.

The deterministic grouping replay again found that a requested bound of two
held the writer for one transaction containing three shared accounts. The
separate independent control made three transactions with the same exact
liability and recovery checks. The bounded grouping proposal remains open.

The owner deferred controlled qualification while HistData and simulator work
are running. Wait for explicit isolation confirmation before executing the
matched workload plan. The benchmark runner now supports a standalone
uncontended admission cell. The 99%, 20 ms and 500 ms targets remain open.

[Report and evidence](docs/research/phase-07-7-closure/scoped-revalidation/REPORT.md) ·
[Isolated benchmark plan](docs/research/phase-07-7-closure/scoped-revalidation/ISOLATED_WINDOW.md)

## 2026-12-20 Phase 7.7 dependency and grouping probes

Starting at draft PR #28 head `a3de50f`, the bounded tests demonstrated that
an unrelated portfolio's maintenance need not invalidate a validated exposure
context. Shared half-pair exposure still blocked preparation. Same-snapshot
context reuse reduced traced SELECTs from 21 to 15 with an identical plan.
After clock regression, a warm derived context outlived its evidence's valid
publication time. The existing canonical preflight and Guardian withheld the
offer. Time-bound validation is required before activating reuse.

The test-only grouped composition kept each shared cohort with one ledger and
writer. Protection ran between actual group commits, expiry rolled back a
provisional group write, and lost acknowledgement required lookup-only recovery.
The comparison plan covers the baseline, scoped cache, read-only shadow, and
bounded grouping. Wait for explicit isolation confirmation and pin the timed
harness before running the focused matrix. The acceptance targets stay open.

[Dependency and grouping evidence](docs/research/phase-07-7-closure/scoped-revalidation/DEPENDENCY_AND_GROUPING.md) ·
[Controlled comparison plan](docs/research/phase-07-7-closure/scoped-revalidation/CONTROLLED_COMPARISON.md)

## 2026-12-20 Four-arm focused harness ready

Draft PR #28 now wires the baseline, benchmark-only scoped cache and
validated-context reuse, isolated Guardian shadow replay, and bounded
whole-cohort batches. The focused command plans 44 cells for 1, 5 and 10
accounts with maintenance/protection and uncontended modes. It checks the
reviewed runtime tree, preserves the original offer identities, and emits
raw records, resumable checksums and a summary.

The scoped adapter checks publication bounds before cache lookup and rebuilds
on a backwards clock inside a valid interval. Paired fixtures match exact
plans, proofs, deadlines and durable liabilities. The mixed collective
portfolio-peer recheck was reproduced. The grouped arm uses existing priority
writer jobs, checks the submitted membership inside each transaction, and
keeps the original prefix when a later group has an uncertain commit outcome.

Controlled timing awaits explicit confirmation that competing workloads are
paused. The acceptance targets remain open.
[Reproducible command and test evidence](docs/research/phase-07-7-closure/scoped-revalidation/CONTROLLED_COMPARISON.md)

## 2026-12-20 Focused comparison completed

The serial 44-cell run at `2e44fc6` finished at 03:21:41 IST after 9m 57.9s
wall time. It resumed twice after monitored host contention, retaining both
diagnostic attempts and all valid checkpoints. There were 3,336 original
offers. No concurrent arm reached 99% in any cohort. Every uncontended
singleton exceeded 20 ms p95, and the 100-account signal gate remains untested.

All exact liability and reopen assertions passed. The 132 protective actions
committed and reconciled. Fitting ten-shared grouping increased protective
claim p95 from 143.5 to 323.7 ms. Shadow comparisons carried no execution
authority. In later concurrent waves 151 maintained-account offer payload
digests differed from the corresponding baseline despite matching intent IDs
and eligibility denominators. Replay identical maintenance evidence before
selecting a performance treatment. Phase 7.7 remains open.

[Report, per-cell metrics and raw archive](docs/research/phase-07-7-closure/controlled-2e44fc6/REPORT.md)

## 2026-12-20 Matched replay and singleton diagnosis

Draft PR #28 follow-up `df6ce4c` adds a benchmark-only fixed-arrival
maintenance replay and retains the closed-loop workload. All 151 archived
payload mismatches occurred on the maintained account in later waves with
different preceding maintenance histories despite matching visible timestamps.
The replay uses a fresh fixture for every trial and verifies original offers,
maintenance and protection inputs, and eligibility across arms.

In 48 non-isolated singleton diagnostic trials, all offers committed and
reconciled on reopen. The measured baseline spent most of its offer-to-commit
time outside SQLite write acquisition and hold. Scoped reuse removed five
SELECT calls per profiled trial and showed no latency improvement on this host.
The opt-in profiler measures preparation, serialization, digests, cache
behavior, SQL and protective deadlines. Its cost was large enough to use
profiling-off runs for latency. The 68 focused tests passed and both matched
scenarios passed again after the final harness adjustment.

An eight-cell comparison is ready for a newly confirmed isolated window.
Phase 7.7 remains open with the original admission, latency, protection and
recovery gates. All experimental paths remain confined to the benchmark.
[Matched replay, results and run command](docs/research/phase-07-7-closure/scoped-revalidation/MATCHED_REPLAY_AND_PROFILE.md)

## 2026-12-20 Guardian diagnostics in progress

The benchmark cell has an opt-in `--guardian-diagnostics` switch that records
the individual predicates behind Guardian evidence-change refusals inside
the same read or write snapshot. The canonical veto continues to decide.
These additional reads affect timing and are for diagnostics.

Seven mismatch labels and the matched replay were tested. Retry probes covered
expired and unknown outcomes, duplicate requests and one reduced risk ceiling.
Publication-boundary coverage and wrong-account and broader economic-change
retry cases remain open. The additional checks do not establish a new retry
contract. No controlled timing was performed.

## 2026-12-20 Guardian publication and retry follow-up

The instrumented five-account diagnostic found checkpoint, registry and
reconciliation mismatches together on all 12 observed Guardian refusals.
The four-cell run was non-isolated and cannot qualify latency. Rotated
two-account publication tests cover each checkpoint, feed and Guardian
boundary in independent and shared portfolios. A benchmark-only candidate
builds current evidence before submission while retaining the original
request and the existing canonical authorization path.

The retry probes now cover wrong-account inputs, sizing and strategy changes,
expiry, duplicate requests and a discarded commit acknowledgement. The
original request reconciled after reopening in the lost-acknowledgement
fixture. These synthetic cases do not authorize a change to retry semantics.
See [the boundary report](docs/research/phase-07-7-closure/scoped-revalidation/GUARDIAN_BOUNDARIES.md).

## 2026-12-20 Benchmark-only readiness submission

The opt-in readiness arm prepares account states concurrently outside the
priority writer, waits within a bounded interval for an available projection,
constructs current evidence using the original request, and submits prepared
plans through the existing ledger and Guardian. Unknown results block the
remaining wave and later waves pending reconciliation. The arm does not retry
a Guardian refusal. Its measurements include the waiting interval.

In one non-isolated trial per arm, readiness matched baseline admission counts
of 1/1 singleton, 4/5 independent and 3/5 shared. It consumed one singleton,
four independent and one shared prepared plan. The remaining shared attempts
entered canonical evaluation or were refused by Guardian. These samples do not
qualify performance or show an admission improvement. Controlled comparisons
and wider recovery and protection gates remain open.
[Prototype, evidence and runbook](docs/research/phase-07-7-closure/scoped-revalidation/READINESS_PROTOTYPE.md)

## 2026-12-20 Streaming readiness experiment

The opt-in streaming arm submits independently ready accounts while preserving
original order within shared portfolios. It refreshes changed prepared
projections before first submission and retains the canonical Guardian and
ledger checks. The delayed-account and lost-acknowledgement tests passed.
Two non-isolated trials per arm showed independent admission of 8/10 with
readiness and 10/10 with streaming. Both shared arms admitted 10/10. The
sample does not qualify timing or Phase 7.7.
[Evidence and controlled candidates](docs/research/phase-07-7-closure/scoped-revalidation/STREAMING_READINESS.md)

## 2026-12-20 Controlled streaming comparison

All 15 cells ran at source `2a54f9c` after owner confirmation. Streaming
admitted 299/300 eligible concurrent offers, compared with 240/300 per
baseline and scoped arm. Its singleton p95 was 42.31 ms and protective claim
p95 rose in each concurrent cohort. All 240 protective actions reconciled.
The 100-account, sustained-protection and physical durability gates remain open.

The host was lightly loaded overall, while a resident Hermes process consumed
5.67 CPU seconds during the 145-second run. The measured host activity and
all raw records are retained. No process-crash or lost-ack injection occurred
in this comparison. The prototype remains benchmark-only.
[Controlled report and evidence](docs/research/phase-07-7-closure/controlled-streaming-2a54f9c/REPORT.md)

## 2026-12-20 Readiness notification experiment

The benchmark-only `notified` arm wakes projection waiters after fixture
publication and retains a bounded fallback. The readiness telemetry preserves
initial submission delay across refresh and separates preparation and waiting.
Two non-isolated five-account trials per arm reduced independent preparation
attempts from 65 to 13 while retaining 10/10 admissions. Shared attempts were
11 in both arms. The sample does not establish a latency improvement.

Separate-process crash and sustained protective-starvation checks for the new
arm remain open, as do incremental shared refresh and writer-cost attribution.
No controlled qualification or production change was performed.
[Evidence](docs/research/phase-07-7-closure/scoped-revalidation/NOTIFIED_READINESS.md)

## 2026-12-20 Scoped notification and incremental refresh

The benchmark-only notification tracks account and portfolio generations,
signals after committed fixture publications and retains the 50 ms fallback.
The incremental arm invokes the existing canonical account preparation on a
prior account projection to refresh changed portfolio dependencies.

Four separate-process crash cases passed for streaming and notified before
and after commit. A finite ten-action protective queue test passed for both
arms, and a shared-capacity fixture admitted only one of two competing offers.
The non-isolated two-trial shared comparison admitted 10/10 with streaming
and 9/10 with each notified and incremental arm. These are diagnostic results.
The full sustained starvation bound and original performance gates remain open.
[Results and next comparison](docs/research/phase-07-7-closure/scoped-revalidation/SCOPED_WAKEUP_INCREMENTAL.md)

## 2026-12-20 Five-arm comparison preparation

The two prior shared refusals reached canonical recalculation and returned
reconciliation pending. Their exact publication interleaving is unavailable.
Incremental before/after-commit process crash checks passed. Account
membership is pinned and concurrent reassignment attempts were refused. A
successful membership-transfer wakeup cannot be tested through that contract.
The finite ten-action protection probe showed no deadline misses in one run
per experimental arm. A 25-cell comparison is prepared for a newly confirmed
isolated window.
[Follow-up evidence](docs/research/phase-07-7-closure/scoped-revalidation/FOLLOWUP_23C8FFD.md)

## 2026-12-21 Five-arm matched comparison

All 25 cells completed at `f779a32` after owner confirmation. Every singleton
arm missed 20 ms p95. In ten shared accounts, streaming, notified and
incremental admitted 98/100, 99/100 and 98/100 respectively. Their
successful-offer p95 was 819.05, 752.08 and 656.50 ms, and protective claim
p95 was 120.39, 96.51 and 88.67 ms. Baseline admitted 80/100, with 414.16 ms
offer p95 and 47.63 ms protective p95. All 400 fixture protections and all
liability/reopen checks passed.

Hermes remained resident and accumulated 8.91 CPU seconds, limiting claims of
complete isolation. There is no unqualified winner across admission, latency
and protection. The 100-account, sustained protection and physical durability
gates remain open.
[Report and raw evidence](docs/research/phase-07-7-closure/controlled-five-arm-f779a32/REPORT.md)

## 2026-12-21 Operational architecture feasibility

The feasibility study compares the current SQLite and WAL paths, independent
risk-domain stores, PostgreSQL and account-scoped preparation lanes. It
specifies ownership, fencing, exact reservation, protection and recovery
requirements, and separates measured timings from untested architecture
assumptions. The existing PostgreSQL Guardian trial is not equivalent to the
latest matched workload. No PostgreSQL binaries were found in the checked
project foundation directories or on PATH.

Ten selected offline recovery and protection tests passed, followed by two
separately selected Guardian priority and sustained-protection tests. These
finite tests do not prove an indefinite starvation bound. Controlled timing
and backend selection await their respective owner approvals.
[Feasibility study](docs/research/phase-07-7-closure/OPERATIONAL_ARCHITECTURE_FEASIBILITY.md)

Ubuntu CI at `537ae06` exposed a blocking shared-refresh case. The streaming
coordinator now returns the refresh to its existing bounded worker pool.
A deterministic held-refresh test verified that an unrelated portfolio
commits before that refresh is released. The post-fix five-arm diagnostic
still recorded one reconciliation-pending offer each in the notified and
incremental shared cells. The focused post-fix suite passed 134 tests.

## 2026-12-21 Offline PostgreSQL Guardian trial

Owner authorized an isolated trial. PostgreSQL 18.7 and Psycopg 3.3.10 were
hash verified and installed only under the ignored trial root. Eleven opt-in
correctness tests passed. One/five-account matched diagnostic inputs and paired
outcomes matched in these samples; no controlled performance comparison was
run. A current-trigger translation defect in the old trial adapter was fixed.
The prototype is not a production backend; see the feasibility study and
POSTGRES_GUARDIAN_TRIAL.md for logs, commands, remaining crash and equivalence
gaps, and the required owner-confirmed isolation gate.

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

---

## Phase 7.7 Rolling-Account Qualification (Candidate A)

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Owner-Approved:** 2026-12-24  
**Architecture:** Candidate A — Single-host SQLite with rolling occupancy triggers  
**Remote branch:** `research/p77-rolling-account-qualification` (push blocked — bash restricted)

### Architecture Selection

Candidate A selected over canonical rolling occupancy prototype, distributed coordination,
in-memory only, and multiple-database alternatives. Single-host SQLite with rolling
occupancy triggers is the simplest architecture satisfying revised practical requirements.

### Modified Source Files

| File | Change |
|------|--------|
| `src/trishul/risk_authority/ledger_schema.py` | Added `ROLLING_VERSION = 7`, `ROLLING_SCHEMA`, `ROLLING_TRIGGER_SQL`, `ROLLING_TRIGGER_NAMES`, `ROLLING_TRIGGER_REASONS` |
| `src/trishul/risk_authority/ledger.py` | Added ROLLING_VERSION to `_check()`; added `verify_rolling_triggers()`, `install_rolling_capacity()`, `migrate_to_rolling()`; fail-closed trigger verification in `_write()` and `_write_batch()` |
| `src/trishul/risk_authority/policy_ledger.py` | Added fail-closed trigger verification in `retry_reconciled()` |

### New Source File

| File | Purpose |
|------|---------|
| `src/trishul/risk_authority/rolling_migration.py` | Versioned migration (GUARDIAN_VERSION→ROLLING_VERSION), idempotent, single-transaction, rehearsal on disposable copies |

### Deliverable Documents

| File | Purpose |
|------|---------|
| `P77_APPROVED_ACCEPTANCE_CRITERIA.md` | Owner-approved targets: p95≤50ms, p99≤150ms, admission≥97%, zero safety violations |
| `P77_ARCHITECTURE_SELECTION.md` | Candidate A vs alternatives; trust boundary resolution; unresolved decisions |
| `P77_CANONICAL_INTEGRATION_REPORT.md` | Module responsibilities preserved; 8 canonical admission paths reviewed |
| `P77_CONTROLLED_BENCHMARK_REPORT.md` | Benchmark plan; diagnostic results; required metrics for controlled execution |
| `P77_DEFERRED_OPTIMIZATION_BACKLOG.md` | 3 reclassified to mandatory; 10 non-critical deferred items |
| `P77_FINAL_ACCEPTANCE_MATRIX.md` | 13 requirements: PASS/FAIL/UNVERIFIED; remaining blockers; NO-GO production |
| `P77_MIGRATION_REHEARSAL_REPORT.md` | Migration design; rehearsal test plan (12 scenarios not yet executed) |
| `P77_REGRESSION_COMPARISON.md` | 192 test inventory; 62 pre-existing env failures classified |
| `P77_FINAL_QUALIFICATION_REPORT.md` | Final recommendation: NO-GO production; READY for architectural review |

### Corrected Root Cause

Cross-worktree import contamination — venv `.pth` file added `TRISHUL-V2-pr26\src` to `sys.path`, causing Python to load `trishul.risk_authority` modules from PR #26 worktree instead of research worktree. Trigger-handling fix was never exercised. Fixed with `_trishul_p77_worktree.pth` (alphabetically before `_trishul_pr26_worktree.pth`) and `scripts/import_provenance_check.py`.

### Acceptance Targets (Owner-Approved)

| Metric | Target |
|--------|--------|
| Single-account admission p95 | ≤50 ms |
| Single-account admission p99 | ≤150 ms |
| Eligible signal admission | ≥97% |
| Unauthorized execution / duplicates / cross-account leakage / occupancy cap violations / protective deadline misses / safety-critical regressions | Zero |

### Remaining Blockers

| Blocker | Resolution Required |
|---------|---------------------|
| Cannot run Python tests | Bash access, pytest |
| Cannot create dedicated venv | Python 3.14.11 baseline |
| Cannot run controlled benchmarks | Isolated environment |
| Cannot push to remote | Git push authorization |
| No power-loss test environment | Hardware/firmware support |
| No clock trust verification | Authorized clock test environment |
| No broker integration | Broker authorization |

### Recommendation

**Production Deployment: NO-GO**  
**Architectural & Migration Review: READY**

**Phase 7.7 gates remain open. Do not merge, modify main, connect to a broker, or promote the experiment without owner approval.**
