# TRISHUL V2 offline integration handoff

## Owner acceptance — BRAHMA B1–B8 scoped offline freeze (2026-12-27)

The owner accepted and froze BRAHMA B1–B8 **scoped offline implementation** at
`09f0540ecd6e65b81d8c556f8602b10135e13435` on
`feature/brahma-market-data-readiness`. This supersedes earlier pending final
offline review statements. Historical anchor `f65ff6f` and the R01–R12 and
B-D01–B-D12 corrections, including the retry-admission follow-up, are preserved.
The development session is closed. No further implementation is authorized.

Acceptance covers B1–B6 implementation/review and the independently achievable
B7–B8 synthetic contract and offline qualification work. Prior executed evidence
records 740 installed-wheel tests passed, zero failures/errors/skips, on CPython
3.14.11, with strict mypy, Ruff, boundaries, locked dependencies, reproducible
builds and noneditable wheel provenance passing. This documentation-only freeze
changes HANDOFF.md and docs/PROJECT_STATUS.md; no tests were rerun, and product
code, contracts, dependencies, reports and qualified artifacts remain unchanged.

Accepted wheel SHA-256:
`b01e20e07260a6113f4ec8f8744f4256642245ec120c46d1b25b683513718f58`.
Accepted review ZIP SHA-256:
`77f078d45adcedede9e7a5cc7c9ec1555fc5b8e9bb6ff286162dc5f6d3e67f1e`.
The ZIP remains the reviewed 09f0540 snapshot; these later acceptance records
are outside that preserved package. Evidence and gates are in
BRAHMA_RETRY_ADMISSION_CORRECTION.md, BRAHMA_QUALIFICATION_MATRIX.md and
qualification/brahma-independent/results.json.

Remaining operational integration gates require separately scoped owner
authorization and evidence:

- Provider rights/entitlements and authenticated provider/account/session
  identity, actual subscription acknowledgements, sequence/reset semantics,
  verified symbol/configuration mappings and recovery origin.
- Calibrated clocks, skew/freshness limits and approved calendar/session policy.
- Reviewed Launcher/Dashboard/Notification/RulesWatcher contracts, credential
  and configuration ownership, supervised startup/readiness/restart/shutdown,
  and integrated fault rehearsal.
- Terminable native/provider isolation, Linux qualification, measured resource
  budgets, durable evidence/recovery, migration and rollback qualification.
- Existing P7.7 performance, historical-data, security, durability and production
  acceptance gates remain in force. BRAHMA readiness grants no financial or
  execution authority and does not alter independent protective exits.

No real-provider connectivity, operational activation, push, merge or automatic
phase promotion is authorized. Further development or integration requires a
new explicit owner instruction. Earlier entries below are historical.

## BRAHMA retry-admission follow-up — 2026-12-27

Resumed clean checkpoint `38e7ed6`; historical product anchor `f65ff6f`
preserved. The only product follow-up is feed.py: atomic scope/feed admission
now precedes reconnect retry-state retention, including the zero/exhausted
retry path; exhausted counters saturate at max_retries+1. All R01–R12 and
B-D01–B-D12 corrections remain. No other product module or worktree changed.

Before evidence: 7 failures and 5 passes against the unchanged checkpoint wheel.
Twelve refused requests grew retry tables to 14 entries with max_scopes=2.
After: **740 installed-wheel tests passed**, zero failures/errors/skips, with
all 725 prior case identities retained plus 15 new regressions. Strict mypy,
Ruff/format, boundaries, locked dependency checks, reproducible wheel builds,
noneditable provenance and unchanged qualification snapshot all passed on the
existing dedicated CPython 3.14.11 venv. Wheel SHA-256:
`b01e20e07260a6113f4ec8f8744f4256642245ec120c46d1b25b683513718f58`.

Current report: `BRAHMA_RETRY_ADMISSION_CORRECTION.md`; current qualification
matrix: `BRAHMA_QUALIFICATION_MATRIX.md`; evidence: results.json, final-tests.xml,
tests.log and retry-admission-before.xml/log under qualification/brahma-independent.
Prior accepted evidence is retained as checkpoint-38e7ed6-*.
The regenerated review ZIP and external SHA-256 manifest verify all archived
payloads against disk, current source snapshot and wheel identity.

Stop at final offline review. All real-provider and B7/B8 operational gates
remain open; no credentials, archive access, activation, push, merge or
other-worktree changes occurred. Earlier sections describe prior checkpoints.

## BRAHMA independent offline review — 2026-12-27

Dedicated worktree/branch preserved; resumed from `a052423`, the existing
successor of requested `97fa2da`. B1–B6 independent review reproduced 22
baseline failures and corrected lifecycle, scope/epoch, input/configuration,
sequence, loss, readiness and notification defects. Final qualification passed
725 tests (162 original BRAHMA + 48 new + 515 unchanged-module regressions),
zero failures/errors/skips, against a noneditable CPython 3.14.11 wheel.
Ruff, format, strict mypy, import boundaries, offline lock/dependency checks,
reproducible builds and installed-wheel provenance checks passed.

Product source commit: `f65ff6fe87a16eb4e02154f8ff7a758f33eb4572`. The
qualification freeze additionally fixes two existing test fixtures: the
CPU-spinning hung-worker leak and intake-entry/completion synchronization.
Final wheel SHA-256:
`3016107239c0bee2582fdcc9a03287c0dc18b93c13d492213eb7868c23f972f0`.
Evidence: `qualification/brahma-independent/results.json`, final-tests.xml and
tool logs. Review package: `TRISHUL_V2_BRAHMA_Implementation_Review.zip` with
`BRAHMA_IMPLEMENTATION_REVIEW_SHA256.txt`; every archived payload is verified
against disk, including source snapshot and wheel identity.

Read `BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md` and
`BRAHMA_QUALIFICATION_MATRIX.md` for the current disposition. The earlier B6
blanket PASS reports are historical. B7/B8 synthetic contract checks cover
existing Data Factory Tick, Dashboard ModuleView and notification intake/outbox.
Real provider authentication, calibrated clocks/freshness, terminable provider
isolation, cross-workstream supervision and Linux/operational qualification
remain open. No activation, push, merge or phase promotion is authorized.

## Final owner acceptance and freeze - 2026-12-27

The owner accepted and froze the **VISHNU V1-V8 scoped offline implementation**
at `7e688eb4511978be6eac5b3ee399818f99e7d0bf` on
`feature/vishnu-strategy-qualification`. This acceptance supersedes the pending
offline-review stop statements below and the offline-review portion of G1 in
`VISHNU_REMAINING_INTEGRATION_GATES.md`. Operational integration and later phase
promotion remain separately gated. The development session is closed; further
implementation requires new owner authorization.

Frozen V11 remains `16150c3154144ebf5f742bc2393002f19b0be392` (`16150c3`).
The accepted candidate includes canonical session-gap/resolved-job experiment
identity and the independently achievable synthetic V7-V8 workflow. Acceptance
is of this bounded offline implementation, not an individual strategy approval,
historical certification, production readiness or activation authority.

Retained qualification at the accepted revision: CPython 3.14.11, **373 source
tests and 143 installed-wheel tests passed**, strict mypy (19 VISHNU files),
Ruff, locked dependency/lock/boundary checks, byte-identical offline wheels and
installed CLI/checkpoint reopen. These are prior executed results, not reruns
for this documentation-only freeze. Source comparison confirms frozen research,
Night Backtester, TRISHUL runtime and dependency pins remain unchanged.

The accepted review package and sidecars remain unchanged at the frozen revision:
`TRISHUL_V2_VISHNU_Independent_Review.zip`, 103 verified members, SHA-256
`7f09f8ebfb63bff0e1bc22539b79a701c74d5cc3487e1131b890c8093a17910d`.
This later documentation-only acceptance record is outside that preserved ZIP.

Remaining operational gates:

- Authoritative data/calendar provenance, real-cost calibration, separately
  authorized historical/locked-holdout/forward evidence and acceptance thresholds.
- Frozen V11 real bar-open timing parity; no engine change is authorized.
- Complete daily/trailing/reset drawdown semantics and account-specific rule
  fixtures, permitted deployment accounts and trusted production reviewers.
- Authenticated/signed approvals, durable registry/revocation evidence, schema
  and mixed-version migration/recovery; old experiment IDs remain historical.
- Separately reviewed A24 handover/activation, Night Backtester orchestration,
  Dashboard/Launcher/Notification wiring; Kaggle stays optional and disabled.
- Linux qualification, physical durability, resource/process isolation,
  authenticated feed/venue integration and existing P7.7 production gates.

Research approval remains distinct from activation and risk admission;
VISHNU grants no broker dispatch authority. Protective authority remains in
the unchanged Guardian/SHIVA paths. No further implementation, push, merge,
historical execution or strategy activation is authorized by this freeze.
Changed files for close-out: HANDOFF.md and docs/PROJECT_STATUS.md only. The
local documentation commit carrying this acceptance follows the frozen head
in Git history; it does not replace the accepted implementation revision.

## Current VISHNU follow-up from 40426da

Local correction/evidence commit: `af062a1`. The following documentation/package
close-out is recorded in Git history and the ZIP sidecars. The package records
both the original review baseline and this follow-up's `40426da` resume baseline.

Corrected the remaining session-gap omission in `v11_adapter.py`. Canonical,
validated gap evidence now binds both experiment identity and the actual frozen
job. The identity also binds the resolved frozen `ResearchJob.to_record()` plan,
including economic defaults, validation windows, replay budget and source/scope
digests. Job/window IDs and checkpoint locations are storage routing only.

Behavioral reproduction before correction: 6 failures / 14 passes. After: all
20 new regressions pass. Full CPython 3.14.11 qualification reran every prior
353 source and 123 installed-wheel test: **373 source / 143 installed-wheel
tests passed**. Strict mypy, Ruff, dependency/lock/boundary checks, identical
offline wheels, installed CLI and checkpoint reopen passed. Changed-gap attempts
cannot reuse the original checkpoint; original plan/outcome rows are retained.
Canonical reordered evidence resumes correctly; separately named changed-gap
jobs have independent checkpoints and identities.

Experiment schema is now `vishnu.experiment.v2`; old identities/artifacts must not
be relabeled. Existing differently ordered gap checkpoints can fail closed;
no migration or reset was attempted. Frozen V11 at `16150c3`, its checkpoint
format and all earlier production/owner gates remain unchanged. Read
`VISHNU_EXPERIMENT_IDENTITY_CORRECTION_REPORT.md` and the updated qualification
matrix. The review ZIP and integrity sidecars have been regenerated with the
new source, evidence and qualified wheel. Stop: final independent offline review;
no archive access, engine changes, activation, push, merge or other-worktree changes.

## Prior VISHNU independent review — 2026-12-27

Resumed the dedicated VISHNU worktree at `cfe0303` on
`feature/vishnu-strategy-qualification` under owner authorization for V1–V6
review/corrections and independently achievable V7–V8 offline qualification.
This current section supersedes the historical VISHNU stop and Python deviation
below. No acceptance or operational activation is implied.

Corrected payload/provenance/partition identity, exact feature semantics and
availability, frozen-source verification, screening/validation evidence,
partial rule compatibility, artifact snapshot integrity and research-approval
scope/time boundaries. Raw starting reproduction had 23 failures while all
68 original tests passed; additional equivalent bypasses and partial-evidence
promotion failures were reproduced and corrected. Existing tests were retained
and strengthened for corrected contracts.

Final dedicated CPython 3.14.11 qualification: **353 source tests passed**, including
**123 VISHNU tests**, all research/backtesting regressions, A24 registry and
import-boundary tests. **123 installed-wheel VISHNU tests passed**. Strict mypy
(19 VISHNU files), Ruff, exact locked dependency versions, hash-required offline
dependency installation, pip check, frozen lock check and existing boundaries
passed. Two offline wheels were byte-identical. Installed CLI and same-checkpoint
reopen passed. Logs: `evidence/independent-review/`.

The synthetic command is `python -I -m vishnu.offline --root <disposable-root>`
from the installed wheel. It uses one SYNTH candidate and 60 bars; Kaggle remains
optional/disabled, Night Backtester orchestration separate, approval unrequested,
activation unavailable. Local JSON evidence is content-addressed and create-only.
The fixture's abstract event timestamps are not real market bar-open timestamps.
Frozen V11 refuses contiguous open-timestamp data available exactly at close;
the engine is unchanged and that timing-parity gate remains open.

Daily/trailing rule semantics, trusted production reviewers, permitted account
scope, acceptance thresholds, real-data/holdout/forward evidence, production
identity/signing, durable approval storage, old-store migration and actual
A24/Night Backtester/dashboard/notification wiring remain owner/integration gates.
Partial drawdown evidence remains unverified for full compatibility. No strategy
was approved or activated by this task; synthetic approval tests confer no
dispatch authority. Existing protective authority paths are unchanged.

Read `VISHNU_INDEPENDENT_REVIEW_REPORT.md`, `VISHNU_FINAL_ACCEPTANCE_MATRIX.md`
and `VISHNU_REMAINING_INTEGRATION_GATES.md`. Review package:
`TRISHUL_V2_VISHNU_Independent_Review.zip` with SHA-256 sidecar and per-member
manifest. Earlier ZIPs and reports are historical evidence. Next gate: final
independent owner review; no automatic phase promotion, push or merge.

Local implementation/evidence commit: `9a0029f`. The following documentation
and package close-out commit is identifiable in `git log`. The new ZIP records
the implementation commit, exact member hashes, final review documents and
the qualified wheel; its `.sha256` and `.verification.json` sidecars record
package integrity. The root design `SHA256SUMS` was refreshed for the current
plan notice; embedded manifests in the preserved older ZIPs are unchanged.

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

## VISHNU V1–V6 offline implementation (stopped at review gate)

The independent VISHNU workstream implemented strategy qualification stages
V1–V6 offline in sibling worktree `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-vishnu`,
branch `feature/vishnu-strategy-qualification`, from verified baseline
`eb60f493d304a03419e8dfd3364adc8162a50f59` (baseline unchanged; no frozen
V11, Night Backtester, TRISHUL, or ROLEX file modified).

Commits:
- `0776fa3` — preserve VISHNU Stage V0 design evidence (11 design documents +
  SHA256SUMS + `TRISHUL_V2_VISHNU_Design_Review.zip`)
- `6320192` — implement VISHNU V1–V6 offline qualification capability
  (`src/vishnu/` V1 dataset/feature qualification, V2 frozen-V11 adapter bound
  to freeze commit `16150c3`, V3 screening/validation, V4 robustness and
  prop-firm compatibility with the governing 4% drawdown-risk envelope,
  V5 artifact/approval lifecycle with trusted reviewer ≠ proposer and approval
  never authorizing broker dispatch, V6 integration-readiness typed interfaces
  with Night Backtester/Kaggle/A24 explicitly unavailable by default) plus
  `tests/vishnu/` and `mypy.ini`

Verification: pytest tests/vishnu **68 passed, 0 failed**; ruff **all checks
passed**; mypy --strict **no issues in 17 src/vishnu files** (verification ran
against installed CPython 3.14.10 with locked dependencies; `.python-version`
requires 3.14.11 — deviation documented).

Scope honored: V1–V6 offline only; synthetic datasets only (max 10,000 rows);
no historical archive access; no Kaggle; no broker connections/credentials/
orders; no strategy activation; no new dependencies; no push/merge/rebase.
Universal profitability thresholds were not invented; unknown prop-firm rule
compatibility is unverified (None); account-specific limits may be stricter.

Stopped at the independent VISHNU V1–V6 offline implementation review gate per
assignment section 18. Deliverable reports and
`TRISHUL_V2_VISHNU_Implementation_Review.zip` + `SHA256SUMS` are in the
VISHNU worktree root. No automatic phase promotion; owner approval required
before V7–V8 or operational integration.

