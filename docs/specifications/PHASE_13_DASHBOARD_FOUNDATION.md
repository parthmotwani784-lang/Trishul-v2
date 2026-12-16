# Phase 13 dashboard and control-plane foundation — draft review

Base: accepted `main` at `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`.
Scope: isolated, read-only offline foundation. The official P7.7/P8–P12 gates remain open; this draft does not promote a phase or introduce operational controls.

## Boundary

```mermaid
flowchart LR
    C[Accepted immutable contracts] --> A[Pure projection adapters]
    F[Explicit synthetic fixtures] --> S[Replaceable SnapshotSource]
    A --> S
    S --> D[DashboardService: freshness and scope filter]
    D --> H[Loopback read-only HTTP / HTML]
    D -. no call .-> R[Risk / Guardian / trading hot path]
    H -. no write endpoint .-> R
```

`SnapshotSource.read_snapshot(at)` is the only dashboard data port. The current `SyntheticSource` supplies labeled fixture data. `project_account` accepts the existing `AccountSnapshot` plus optional matching-session `GuardianState`, `ExposureFeed` and `Checkpoint`; it refuses cross-account or stale-session evidence. Missing or stale mandatory values display as unknown. `project_firm_rule` reads the existing `FirmRule` and optional RulesWatcher `SourceHealth`, requiring a caller-supplied source binding that matches the Watcher record. Authenticating that binding remains the provider's responsibility. The adapters never call a ledger, worker, broker, source fetcher, or risk evaluator.

## Panels delivered

| View | Foundation behavior | Real integration dependency |
| --- | --- | --- |
| Overview and module health | Status, age and provenance of each module; overall snapshot freshness. | Bounded monitoring read source. |
| Multi-account, P&L, drawdown, exposure | Alias-scoped balance, equity, realized/net P&L, floating delta, free margin, policy drawdowns, account risk exposure and optional portfolio exposure. Missing values stay null. | Fresh accepted account/equity/exposure/checkpoint sources and authoritative P&L calculation. |
| Firm rules and RulesWatcher | Versioned rule limits, reset schedule, source verification and Watcher health. | Explicit verified source-to-rule binding and approved revisions. |
| Guardian and Risk Authority | Account-scoped modes and risk status; unknown if no fresh adapter. | Accepted Guardian and risk read models. No control path. |
| VISHNU strategy review | Read-only strategy revision, research status, evidence and approval queue. | Immutable reviewed strategy registry. No approval mutation. |
| Night Backtester | Job count/progress and morning-report digest placeholders. | External orchestrator's bounded report adapter; frozen V11 job contract remains on draft PR #19. |
| SHIVA | Clearly planned execution-monitoring placeholder with null timing/ACK. | Separate Phase 8 authorization and authenticated broker events. |
| Historical data and performance | Coverage/timeframe and CPU/RAM/disk/p95 fields with provenance. Unknown readings are null. | Verified coverage manifest and isolated metrics sampler; no historical scan here. |
| Audit and access | Read-only audit feed, account-filtered by principal; Basic credentials required for all HTTP reads. | Durable authenticated audit sink and production identity provider. |

## Access and deployment scope

`Principal` has explicit scopes and account-alias allowlist. The service filters accounts and account-scoped audit rows before serialization or rendering; shared portfolio exposure requires an explicit `portfolio` scope and all-account wildcard. Guardian and risk states require their own scopes. A synthetic viewer can be run from this worktree with `PYTHONPATH=src` and `TRISHUL_DASHBOARD_TOKEN` set externally, followed by `python -m trishul.dashboard --port 8765`. It binds only `127.0.0.1`, uses a single standard-library HTTP worker, requires HTTP Basic authentication, sends no-store/CSP/nosniff headers and exposes only `GET /` and `GET /api/v1/snapshot`. POST/PUT/PATCH/DELETE return 405. There are no write handlers, approval actions, broker connections, or platform controls. The token is never hardcoded or printed.

Loopback Basic authentication and in-memory credentials are a local offline review mechanism, not production authentication, TLS, session management or an OS isolation boundary. Before any network deployment, replace them with approved identity, TLS, credential lifecycle, rate limits and durable access audit. Display aliases must be assigned outside this module and must not reveal native account identifiers. The source itself must be isolated from trading hot-path CPU/I/O budgets; this draft makes no performance claim.

## Verification and limitations

The owner-review terminal presents eleven responsive sidebar views with scoped
snapshot cards, current equity-versus-balance comparisons, drawdown gauges,
research progress, row filters and an optional 15/30/60-second browser refresh.
The existing contracts and server-side access filtering are unchanged. Equity
and drawdown history remain explicitly unavailable because the read model has
no historical series; report references are displayed without inventing report
contents. BRAHMA remains an unavailable placeholder. The only browser script is
fixed and admitted by a SHA-256 Content Security Policy hash; it navigates,
filters already-authorized rows and reloads the read-only view.

On pinned CPython 3.14.11 with one worker, focused dashboard plus accepted contract, import-boundary and firm-rule tests: **138 passed in 9.24 seconds** after applying the repository's Ruff formatter. Ruff format/check passed for the new dashboard/test code; strict mypy passed for seven dashboard source files. Synthetic loopback HTTP checks covered authentication, account filtering, no-store and 405 mutation denial. No broker, live data, historical archive, sustained benchmark or full project regression suite was run.

Open: official phase ordering/acceptance, approved production authentication and audit, verified provider freshness, real P&L and portfolio aggregation, Night Backtester integration, Phase 8 SHIVA evidence, historical coverage, deployment and performance isolation. The next gate is owner review of this draft PR. Do not merge or advance phases automatically.
