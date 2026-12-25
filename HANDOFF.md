# TRISHUL V2 offline integration handoff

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
