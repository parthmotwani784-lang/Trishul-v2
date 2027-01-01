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

## BRAHMA B1–B6 offline implementation (in progress, worktree `TRISHUL-V2-brahma`)

Branch: `feature/brahma-market-data-readiness` from baseline `eb60f493d304a03419e8dfd3364adc8162a50f59`.
All work is offline, synthetic-provider only; no real market-data, MT5, broker,
demo/live orders, or historical archive access. No existing files modified.

Completed checkpoint commits (local only, no push/merge):
- `987215a` feat(brahma): B1 contracts, configuration, and provider ports
- `e9ea1cc` feat(brahma): B2 ingestion, normalization, and validation
- `cf2965a` feat(brahma): B3 freshness, clock integrity, and gap detection
- `dca7ad2` feat(brahma): B4 feed lifecycle, reconnection, and resource controls
- `b3d6974` feat(brahma): B5 readiness reporting, notification and integration interfaces

Test results: 162 BRAHMA tests passed, 515 affected-regression tests passed
(677 total, 0 failures, 0 skips) under CPython 3.14.11 against the noneditable
installed wheel (wheel SHA-256:
ac2f49be17cc53c68d49a2004940e30e7ac9592b06f3ddcacad2cf577c03ee0a).
ruff check, ruff format, and mypy --strict all clean. pip check: no broken
requirements. Interpreter: CPython 3.14.11 (dedicated `.venv`; source
interpreter from another workstream read only, unmodified). Original CPython
3.14.10 evidence preserved separately in
BRAHMA_OFFLINE_IMPLEMENTATION_REPORT.md sections 3–5 and in
BRAHMA_CPYTHON_3.14.11_QUALIFICATION_EVIDENCE.md.

Deliverables: 8 B0 design docs preserved untouched; 6 B6 report docs
(BD01–BD12 corrections, offline implementation report, safety & recovery
qualification, configuration field inventory, integration readiness matrix,
final acceptance matrix); regenerated `TRISHUL_V2_BRAHMA_Implementation_Review.zip`
with SHA-256 manifest.

Stop point: independent BRAHMA offline implementation review gate. No
operational integration or production promotion authorized. B7 (actual provider
read-only qualification) and B8 (integrated operational qualification) remain
separately gated.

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

---

## System launcher readiness workstream (2026-12-25)

**Branch:** `feature/system-launcher-readiness` (worktree `TRISHUL-V2-launcher`, baseline `eb60f493d304a03419e8dfd3364adc8162a50f59`)

Implemented startup readiness diagnostics, mode selection, OS-backed exclusive startup ownership, preflight and operational readiness gates, and safe shutdown for the existing synthetic offline launcher (PR #25 baseline). No core modules were modified. No new services, databases, dependencies, or abstractions were introduced.

### Changed files

- `src/trishul/offline/__main__.py` — added `--mode` (diagnostic\|offline), preflight gate before lock acquisition, lock-held runtime execution, shutdown obligations, diagnostic mode (`_run_diagnostic`), mode dispatch. Preflight BLOCKED/UNAVAILABLE fails closed (no OfflineRuntime). Revalidation under lock before runtime construction. Existing `--root/--config/--scenario/--watch` flags and bitmask exit codes (bit1 execution, bit2 auxiliary, bit4 monitor) preserved.
- `src/trishul/offline/readiness.py` (new) — `ReadinessState` StrEnum (READY, DEGRADED, BLOCKED, RECOVERING, UNAVAILABLE, NOT_INTEGRATED, NOT_CHECKED), `ReadinessCheck`/`ReadinessReport` typed dataclasses, `run_preflight()` nonmutating checker, `evaluate_operational_readiness()` post-recovery mapper. Never constructs `OfflineRuntime`, never opens any database writable.
- `src/trishul/offline/startup.py` (new) — `StartupMode` StrEnum, `StartupLock` OS-backed exclusive ownership (`fcntl.flock` on Linux, `msvcrt.locking` on Windows), fd held for entire ownership lifetime, PID metadata informational only, `parse_mode()` with explicit rejection of unsupported modes.
- `src/trishul/offline/shutdown.py` (new) — `shutdown_sequence()` coordinated safe shutdown: stop intake → stop research (bounded terminate/kill) → drain notifications → stop observer → stop dashboard; bitmask exit codes. No position close, no unrelated process termination, no new financial policies.
- `tests/unit/test_offline_review.py` — added 14 behavioral tests (diagnostic report/no-lock/no-mutation, credential redaction, mode parsing, missing config exit code, invalid mode exit 1, lock held during runtime/released after, preflight fail-closed, root-not-directory blocked, runtime construction failure → exit 1, diagnostic via main() no lock/no runtime, concurrent subprocess refusal, child crash releases lock, SQLite WAL/SHM preservation, equivalent storage paths). All 18 pre-existing assertions preserved.
- `SYSTEM_LAUNCHER_DESIGN.md` (new) — full design document with all 17 mandatory corrections incorporated, plus requirement-by-requirement acceptance matrix (§24).
- `SYSTEM_LAUNCHER_QUALIFICATION.md` (new) — qualification record with acceptance matrix.
- `SYSTEM_LAUNCHER_INTEGRATION_PLAN.md` (new) — integration boundaries and deferred items.
- `HANDOFF.md` (modified) — this entry.

### Test results

`tests/unit/test_offline_review.py`: **32 passed, 1 skipped** (18 pre-existing regression + 14 new behavioral). 1 skipped on Windows (`test_equivalent_storage_paths_canonical_identity` — symlink creation requires `SeCreateSymbolicLinkPrivilege`).

Ruff linting: zero findings on all changed files.

### Interpreter

Qualified on CPython 3.14.10 (authorized for isolated dev/diagnostic). Official baseline CPython 3.14.11 preserved in `.python-version`, `pyproject.toml`, `uv.lock`. Import provenance verified: `trishul.offline.*` resolves to worktree `src/`.

### Scope protection

No modifications to `a24/*`, `risk_authority/*`, `shiva/*`, `dashboard/*`, `notification_system/*`, `contracts/*`, `data_factory/*`, `night_backtester/*`, frozen V11, or any other workstream worktree. No push or merge. Local commit SHA: `dbb6e37` (plus uncommitted corrections pending commit).

### Outstanding items

Exact-baseline qualification on CPython 3.14.11; Phase 7.7 capacity/latency evidence; external notification idempotency/reconciliation; historical data provenance/validation; dashboard backend integration.
