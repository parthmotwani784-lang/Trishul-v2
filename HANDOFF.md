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

## Dashboard backend branch — `feature/dashboard-backend`

**Base:** verified stable origin/main at `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Worktree:** `TRISHUL-V2-dashboard-backend`
**Branch:** `feature/dashboard-backend`

### Scope

Read-only dashboard backend only. The dashboard is an observer of TRISHUL — never a trading authority. It never generates signals, authorizes reservations, overrides risk rules, controls Guardian, submits or modifies orders, changes account allocations, writes to authoritative trading databases, or blocks the trading runtime.

### What was implemented

- 9 module read sources under `src/trishul/dashboard/sources/`: BRAHMA, VISHNU, SHIVA, Multi-Account Manager, Risk Authority, Guardian, Data Factory, Night Backtester, Notifications.
- `CompositeSnapshotSource` with deterministic field ownership enforcement (MAM = account identity/financials; Risk Authority = drawdown/risk/eligibility; Guardian = protection state/obligations; SHIVA = execution/reconciliation).
- Extended `DashboardService.view()` for module fragment composition and account identity/session validation.
- Extended `web.py` with bounded pagination (default 50, max 500), stable ordering, invalid parameter handling (400), freshness metadata, and explicit error responses (401/404/405/503).
- All existing dashboard components retained unchanged: `DashboardService`, `DashboardSnapshot`, `Principal`, `SnapshotSource`, `project_account`, `project_firm_rule`, `SyntheticSource`, `terminal.py`, notification system.
- No new web framework, no new database, no new message broker, no frontend redesign.

### Test results (diagnostic, Python 3.14.10)

- `tests/unit/test_dashboard.py`: 24 passed
- `tests/unit/test_dashboard_isolation.py`: 12 passed
- Ruff: clean (0 issues)
- mypy strict: clean (0 issues in 19 files)

### Python environment

- `.python-version` preserved at `3.14.11`.
- Diagnostic testing performed under Python 3.14.10 in isolated worktree venv.
- Python 3.14.11 exact-baseline qualification: **pending** (interpreter not available locally).

### Deliverables

- `DASHBOARD_BACKEND_DESIGN.md` — approved design with 16 targeted corrections
- `DASHBOARD_BACKEND_QUALIFICATION.md` — qualification report (diagnostic results distinguished from baseline qualification)
- `DASHBOARD_BACKEND_INTEGRATION_PLAN.md` — integration contract and per-module integration points
- `HANDOFF.md` — this document, updated

### Files modified

All under `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-backend/`:
- `DASHBOARD_BACKEND_DESIGN.md` (updated)
- `DASHBOARD_BACKEND_QUALIFICATION.md` (new)
- `DASHBOARD_BACKEND_INTEGRATION_PLAN.md` (new)
- `HANDOFF.md` (this update)
- `src/trishul/dashboard/models.py` — extended module read-model fields
- `src/trishul/dashboard/sources/__init__.py` (new package)
- `src/trishul/dashboard/sources/brahma_source.py` (new)
- `src/trishul/dashboard/sources/vishnu_source.py` (new)
- `src/trishul/dashboard/sources/shiva_source.py` (new)
- `src/trishul/dashboard/sources/mam_source.py` (new)
- `src/trishul/dashboard/sources/risk_source.py` (new)
- `src/trishul/dashboard/sources/guardian_source.py` (new)
- `src/trishul/dashboard/sources/data_factory_source.py` (new)
- `src/trishul/dashboard/sources/night_backtester_source.py` (new)
- `src/trishul/dashboard/sources/notifications_source.py` (new)
- `src/trishul/dashboard/sources/composite.py` (new — field ownership)
- `src/trishul/dashboard/service.py` — field ownership composition
- `src/trishul/dashboard/web.py` — pagination/filter/sort
- `tests/unit/test_dashboard.py` — extended
- `tests/unit/test_dashboard_isolation.py` (new)

### Not modified

`terminal.py` (frontend), `synthetic.py` (retained), any trading-core module (BRAHMA, VISHNU, SHIVA, Risk Authority, Guardian, MAM, A24 runtime), shared financial contracts, Frozen V11, other worktrees.

### Next gate

Owner approval to commit locally (no push/merge without separate authorization). Python 3.14.11 exact-baseline qualification remains pending.

