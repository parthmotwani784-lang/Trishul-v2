# Dashboard V2 implementation audit

Audit date: 2026-12-18. Scope: D2.1, the Dashboard-local synthetic offline upgrade authorized by the owner's Dashboard V2 brief. Source baseline: accepted main `eb60f493d304a03419e8dfd3364adc8162a50f59`, PR #25 reviewed integration head `39b5291fbb2cdb6403af311c8212004370708724`, merged at `f0458848003cc5e9404f9d78e1d18bd292673038`. This document records the implementation **before** the V2 redesign. Delivery claims belong in the implementation and test reports.

## Scope and acceptance boundary

The permitted change is presentation and narrowly scoped read-only observation. The affected contracts are Dashboard-owned immutable read models, scope filtering, rendering and local HTTP delivery. Core Guardian, Risk Authority, SHIVA, A24 and canonical V11 contracts remain authoritative and unchanged. Required verification includes existing Dashboard and safety regressions, account isolation, unknown and unit handling, bounded refresh and results, browser behavior, installed-wheel acceptance and frozen V11 regression. No production qualification follows from this audit.

Governance reviewed: `AGENTS.md`, `HANDOFF.md`, `docs/MASTER_BLUEPRINT.md`, `docs/ROADMAP.md`, `docs/PROJECT_STATUS.md`, `docs/ARCHITECTURE_DECISIONS.md`, `docs/MIGRATION_POLICY.md`, `docs/adr/A24-brahma-live-strategy-runtime.md`, `docs/adr/A24-protective-feedback-contract-proposal.md`, `docs/specifications/PHASE_13_DASHBOARD_FOUNDATION.md` and `docs/PR25_INDEPENDENT_REVIEW.md`. The present owner brief authorizes this independent Dashboard workstream; historical next-task statements do not expand its authority.

## Implementation inventory

| Area | Baseline evidence | Reuse / required work |
| --- | --- | --- |
| Frontend | `src/trishul/dashboard/terminal.py`: one server-rendered HTML document, inline CSS and fixed JavaScript admitted by its SHA-256 CSP hash. No frontend framework, chart dependency, CDN or separate frontend server. | Reuse standard-library rendering, escaping and CSP; build components and charts locally. |
| Navigation | Eleven hash views: overview, accounts, risk, brahma, vishnu, night, shiva, rules, data, system, audit. `show()` hides inactive sections and updates active links. | Add grouped accessible navigation, new authorized pages and account context. |
| Styling and components | Dark responsive shell; `value`, `financial`, `status`, `table`, `panel`, `metric`, account gauges and progress bars. | Reuse exact Decimal display and escaping; improve compact hierarchy, empty states and status semantics. |
| Data port | `service.py`: `SnapshotSource.read_snapshot(at)` and `DashboardService.view(principal, at=...)`. | Preserve cold-path snapshot port; no frontend-to-authority calls. |
| Schema | `models.py`: frozen Pydantic models, extra fields forbidden, schema version 1; nullable unavailable values, provenance, account aliases and optional timestamps. | Extend Dashboard-local projections only where source evidence exists. Baseline has no history, trade journal or notification-row model. |
| Scope | Explicit principal scopes and allowed account aliases; `*` is exclusive. Account rows and account audit rows filtered before rendering/serialization. Guardian/risk fields require their scopes. Portfolio exposure requires portfolio scope and `*`. | Preserve and extend server-side filtering for every added account-bound collection. Client filters can only narrow already authorized evidence. |
| Execution privacy | `service.py`: non-wildcard viewers receive ACK from their visible account execution audit; aggregate timing is removed. PR25 finding R25-B explains this security correction. | Preserve; never reuse an unscoped aggregate ACK for a selected account. |
| Pure adapters | `adapters.py`: `project_account` validates matching session identities and freshness; `project_firm_rule` verifies caller-supplied source binding. | Reuse accepted contracts, source binding and unknown handling. Neither adapter owns a store or evaluator. |
| Standalone fixture | `synthetic.py`: two USD accounts, one firm, one research strategy, two job records, one M1 coverage interval, one audit record, no process metrics. | Deterministic presentation fixtures are legitimate if visibly synthetic and separate from authoritative runtime stores. |
| Unified observer | `offline/observer.py`: cached verified A24 lifecycle history, Guardian state, ledger liability exposure, bounded last 100 audit rows, aggregate execution status, optional research view, notification service health. HTTP reads the last snapshot. | Reuse existing observer snapshots; add Dashboard-local read-only projection only for evidence actually present. |
| Research worker | `offline/research.py`: separate installed V11 worker, target 1–64, 300-second deadline, bounded sanitized diagnostics, report read capped at 2 MB, report ID/count checks and digest. | Job state is available in unified mode. Full research analysis is not part of the baseline Dashboard projection. |
| Refresh | Fixed page reload at off/15/30/60 seconds, selected interval stored in session storage. | Add manual refresh/pause, visible age and controlled recovery. Keep refresh bounded; avoid overlapping requests. |
| Local server | `web.py`: single standard-library HTTP server bound to `127.0.0.1`; only exact `/` and `/api/v1/snapshot`; externally supplied scoped Basic credentials; no-store, nosniff, CSP; mutation verbs denied. | Preserve localhost-only access and read-only enforcement. This is local review authentication, not production identity/TLS. |
| Historical evidence | `DashboardSnapshot` contains current account metrics and coverage intervals only. No account equity/drawdown series. Historical importer has published manifests/checkpoints, but no baseline Dashboard inventory adapter. | Do not infer financial history from current values, or scan data archives on refresh. |
| Resource isolation | Observer uses `asyncio.to_thread`, a read-only SQLite connection, `PRAGMA data_version` cache and lock. A changed ledger generation still invokes complete verified `a24.lifecycle.history`. | Avoid adding per-HTTP ledger reads. Existing changed-generation verification cost and production contention remain open. |

## Investigation of reported observations

These conclusions come from source inspection; screenshot appearance alone is not evidence that an underlying module is absent.

| Observation | Root cause at baseline | Required treatment |
| --- | --- | --- |
| SHIVA says planned / monitoring placeholder | Standalone `SyntheticSource` explicitly constructs `ExecutionView(status="planned")` and SHIVA `ModuleView(health="planned")`; `terminal.py` hardcodes the page subtitle. Accepted `src/trishul/shiva` and A24 reconciliation exist, and unified observer publishes `offline_fixture` execution status. | Correct outdated presentation and expose authorized offline execution evidence; never imply live venue connectivity. |
| BRAHMA refers to research orchestration | `terminal.py` hardcodes that description. It conflicts with the accepted A24 responsibility allocation in the blueprint and ADR, which puts data coordination/freshness and account-rule information in BRAHMA. The baseline snapshot has no BRAHMA feed projection. | Correct the label; present unavailable feed evidence honestly. Do not add a predictor or data engine. |
| Guardian process unavailable but account Guardian healthy | `SyntheticSource.modules` marks the process adapter unavailable while a fixture `AccountView.guardian_mode` is healthy. Those are independent evidence domains. Unified observer obtains account Guardian state but does not supply a Guardian process heartbeat. | Show process observation and per-account mode separately. A merged implementation or account state is not process health proof. |
| Night jobs running/completed but adapter unavailable | Standalone job records are handcrafted synthetic fixtures; the module card says the external job adapter is pending. Unified mode instead consumes `ResearchWorker.view()`. | Label fixture jobs separately from a supervised worker's runtime state; do not infer connectivity from job contents. |
| Equity history missing | No financial-series field exists in baseline snapshot; fixture and unified observer do not publish equity samples. | Explicit empty state until authorized historical samples exist; any demonstration series must be a Dashboard fixture. |
| Drawdown history missing | Current drawdown policy values exist in `AccountView.drawdowns`, but no historical series exists. Unified observer does not project the policy checkpoints into account drawdowns. | Separate current gauges from missing history; do not synthesize time points from one current value. |
| Data completeness displayed as `1` | `CoverageView.completeness` is an unconstrained optional Decimal. Fixture sets `Decimal("1")`; terminal passes it straight to `table`. The baseline model does not formally define a normalized fraction or reject out-of-range values. | Define and validate a Dashboard-local normalized contract before percentage formatting. Never extrapolate fixture coverage to archive coverage. |
| Portfolio exposure has no units | Baseline `portfolio_exposure_risk` carries a Decimal without currency/unit metadata; terminal acknowledges "currency unspecified". | Require compatible explicit units to aggregate or plot. Leave unspecified units explicit; do not infer USD from nearby accounts. |
| Raw report digests | `terminal.py` renders complete `morning_report_digest` and strategy evidence digests directly. | Shorten display and provide accessible full identifiers in expandable details. |
| Page freshness unknown | `DashboardSnapshot.read_freshness` defaults to unknown and standalone fixture never sets it. Several views have no `as_of` field. Unified observer sets fresh/stale/unknown using operational time and fixture idleness. | Show source-level freshness and distinguish render time from evidence time. A refresh must not make old evidence fresh. |
| Difficult timestamps | `value(datetime)` displays the raw Python timestamp string; no local/UTC toggle or relative-age component. | Human-readable timestamp plus timezone and exact UTC details; do not alter event ordering. |
| Large unused areas | Several pages consist of one small table; missing histories render fixed 220px placeholders. | Compact page composition and useful evidence/contract explanations; do not fill space with invented measurements. |

## Existing verification assets

`tests/unit/test_dashboard.py` covers exact numeric display, accepted account projection, scope isolation, source binding, stale snapshots, HTML escaping, read-only page inventory, portfolio withholding and authenticated localhost HTTP. `tests/unit/test_offline_review.py` covers source unknown preservation, idle staleness, cached verified-history invalidation, supervised failures and hidden-account execution ACK isolation. Installed integration and A24 lifecycle tests cover broader recovery and frozen-source provenance. `tests/contract/test_import_boundary.py` and `scripts/check_boundaries.py` enforce module restrictions.

The accepted baseline's 739 installed-wheel and 187 frozen V11 results are historical evidence recorded in `HANDOFF.md` and the exact-head CI links there; they are not newly executed V2 results. This audit agent ran source inspection only. Before/after browser captures, controlled measurements and final test execution are recorded by the implementation workstream.

## Missing contracts and limits

1. No complete account equity/balance/P&L history, financial performance baseline or authoritative completed-trade dataset is exported to the baseline Dashboard.
2. No per-process heartbeat/resource sampler is provided. CPU, RAM, disk, uptime and queue histories remain unknown without a bounded owned sampler.
3. No accepted market-feed monitoring snapshot supplies BRAHMA tick age, spread, session completeness or source latency to the baseline viewer.
4. No Dashboard rule-to-account mapping, firm stage, restriction inventory, reset transition history or trading-day progress is exported. Existing rule modules are implemented; their absence from this projection does not mean they are absent from TRISHUL.
5. Durable notification evidence exists, but the baseline observer exports only producer delivery health, not recipient-safe notification/delivery rows. A read-only adapter must omit addresses and account-private payloads.
6. Baseline execution projection has one summary ACK and audit events, not orders, positions, bracket ownership or statistically qualified latency distributions. Raw authoritative lifecycle evidence needs narrow projection, not a new execution engine.
7. Coverage sources exist in Data Factory manifests/checkpoints but require an explicitly provisioned bounded inventory source. The historical archive is outside this task and must remain untouched.
8. The Prop Firm Simulator is an independent workstream. Reserve navigation and a future presentation contract only; no result or code integration is authorized.

No changes to core financial semantics, dependencies, frozen research, external connectivity or production security are implied. If a desired view requires changing a core contract, that portion stops for separate approval while independent presentation work continues.
