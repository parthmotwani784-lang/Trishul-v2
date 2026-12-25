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

## SHIVA Phase 1 offline broker-integration design (independent, authorized)

Branch `feature/shiva-broker-integration` was created from stable baseline
`eb60f493d304a03419e8dfd3364adc8162a50f59` in the dedicated sibling
worktree `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-shiva-integration`.
The official CPython 3.14.11 baseline (`.python-version`) was preserved; the
existing venv (CPython 3.14.10) was used only for isolated offline development
and diagnostic testing. No `.python-version`, `pyproject.toml`, or
`uv.lock` change was made.

Phase 1 is read-only with respect to existing implementation: no SHIVA, Risk
Authority, Guardian, MAM, A24, Phase 7.7, MT5 adapter, frozen V11, `main`, or
other-worktree source was modified. No broker was connected, no demo or live
order was submitted, no active database or historical archive was modified, and
no dependencies were installed.

Corrected design documents were produced per the owner's mandatory review:
`SHIVA_EXISTING_CAPABILITY_AUDIT.md`, `SHIVA_REUSE_MATRIX.md`,
`SHIVA_BROKER_INTEGRATION_DESIGN.md`, and `SHIVA_IMPLEMENTATION_PLAN.md`.
Key corrections applied:
- Phase 7.7 Candidate A referenced as branch
  `research/p77-rolling-account-qualification` (commit `302be965`), frozen and
  unmodified.
- Broker order ownership derives exclusively from the existing authoritative
  ledger tables (`broker_order_ownership` + `broker_events`); no second
  ownership ledger and no new `shiva_simulated_claims` columns.
- `AdmissionProof.authorizes_dispatch` remains `False`; admission evidence is
  not reinterpreted as broker dispatch authority.

Authorized Phase 1 implementation (offline, synthetic substitutes only; no
production MT5 transport imported or initialized):
- `src/trishul/shiva/ports/broker.py` — typed `BrokerPort` protocol,
  `BrokerResult`, validated `SubmitParams`/`ModifyParams`/`CancelParams`/
  `CloseParams`, `require_offline` guard.
- `src/trishul/shiva/adapters/mt5_shim.py` — `MT5BrokerShim` adapter
  translation shim against an offline `MT5AdapterLike` substitute; `None`
  broker result maps to unknown/lost acknowledgement.
- `src/trishul/shiva/broker_evidence.py` — read-only `OperationIdentity` and
  evidence-correlation helpers (`same_intent_scope`, `broker_event_key`,
  `classify_evidence`, `proven_no_dispatch`, `uncertain_dispatch`); no
  dispatch or retry behavior.
- Package scaffolding: `src/trishul/shiva/ports/__init__.py`,
  `src/trishul/shiva/adapters/__init__.py`.

Behavioral tests (all offline, deterministic; 38 Phase 1 tests plus 10
existing SHIVA regression tests pass, 0 failed):
- `tests/unit/_phase1_common.py` — shared fixtures.
- `tests/unit/test_shiva_broker_port.py` — BrokerPort contract validation.
- `tests/unit/test_shiva_mt5_shim.py` — shim behavior: accepted/lost-ack/demo
  rejection/modify/cancel/close operation identity/scope mismatch.
- `tests/unit/test_shiva_broker_evidence.py` — operation identity digest,
  scoped correlation, evidence classification, ambiguous-match handling,
  proven-no-dispatch vs uncertain-dispatch.
- `tests/unit/test_shiva_import_boundary.py` — no MT5 transport import or
  `sys.modules` loading.
- `tests/unit/test_shiva_phase1_regression.py` — existing SHIVA regression
  preserved (offline-only submission, lost-ack hold, no resubmit without
  receipt).
- `tests/unit/test_shiva_observability.py` — notification deduplication key
  stability; read-only ModuleView/AccountView with no invented zeroes.

Exact test run:
`PYTHONPATH="src;tests/unit" python -m pytest tests/unit/test_shiva_*.py`
→ 48 passed, 0 failed, 0 skipped, 0 deferred.

Deliverables added: `SHIVA_PHASE1_QUALIFICATION.md` (acceptance matrix, test
commands and results, changed-file inventory, Python/import provenance,
commit recording) and `SHIVA_CONFIGURATION_INTERFACE.md` (shared dashboard
configuration interface: account identity/alias, broker/platform assignment,
server/terminal configuration, account environment, connection permissions,
execution enablement, symbol mappings, validated execution settings, opaque
credential references, config version/freshness; no SHIVA credential store, no
password/API-key exposure, investor-password read-only, new accounts default
execution disabled, dashboard does not authorize or submit orders).

The work remains at the design gate. Phase 1 is complete and committed locally;
no push or merge. Phase 2 canonical broker integration, Phase 3 demo
qualification, and Phase 4 production remain separately gated on Phase 7.7 and
MT5 adapter family qualification.

## Final freeze (Phase 1 publication)

Local commit `3efff4e7a6183fc402597478b5f60ca242313d3d` on branch
`feature/shiva-broker-integration`, created from stable baseline
`eb60f493d304a03419e8dfd3364adc8162a50f59`. Working tree clean at freeze.

Verified at freeze:
- 48 passed, 0 failed, 0 skipped, 0 deferred across `tests/unit/test_shiva_*.py`
  using the worktree `src/` source and interpreter
  `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2\.venv\Scripts\python.exe`
  (CPython 3.14.10 isolated dev environment; `.python-version` baseline
  `3.14.11` unmodified).
- No `metatrader5`/`mt5` production transport imported or present in
  `sys.modules`; all `trishul.shiva.*` Phase 1 modules resolve to the worktree.
- No broker dispatch authority granted (`AdmissionProof.authorizes_dispatch`
  stays `False`; `BrokerPort` is a read-only protocol). No second ownership
  ledger (reuses `broker_order_ownership` + `broker_events`). Unknown
  acknowledgement maps to `status="unknown"`/`lost_acknowledgement`, never to
  rejection. Broker-echoed quantities are not treated as verified fills. No
  reservation, liability, or exposure is released. No investor-password
  execution. Offline-only restrictions preserved via `require_offline`.
- Diff contains no credentials, private account details, databases, historical
  data, or unrelated changes (20 files, 2920 insertions, 0 deletions).

Published as a non-force push of `feature/shiva-broker-integration` and a draft
pull request against `main`. Merge is not authorized. Phase 2 is not begun.
Phase 7.7, MT5 adapter family, Dashboard Management, and other worktrees are
not modified.

Remaining gates (unchanged, not started):
- Phase 7.7 Candidate A frozen at `302be965`: Guardian safety failure
  resolved, canonical guard and migration qualification complete, p95 ≤50 ms,
  p99 ≤150 ms, eligible signal admission ≥97%, zero mandatory safety
  violations.
- MT5 adapter family frozen at `abb5834`: hosted CI, successful modification,
  partial close, multi-account terminal isolation, integrated durable recovery
  evidence outstanding.
- Canonical broker dispatch, durable operation persistence, actual MT5
  integration, integrated demo qualification, and production operation remain
  gated pending the above and separate owner approval.

