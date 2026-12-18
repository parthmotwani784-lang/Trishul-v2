# Dashboard V2 implementation

The current presentation follows the owner's 2026-12-19
[frontend simplification](DASHBOARD_V2_FRONTEND_SIMPLIFICATION.md). Its backend
integration and read contracts are unchanged. Original grouped-navigation
descriptions below record the first D2 delivery, not the revised layout.

The implementation upgrades the accepted synthetic offline Dashboard in its independent `feature/dashboard-v2-professional-terminal` worktree from `eb60f493d304a03419e8dfd3364adc8162a50f59`. It adds a grouped 15-page terminal, bounded charts and scoped execution/notification observations while preserving the existing cold-path read-only architecture. Final commit, draft PR, launched process information and exact startup/shutdown commands are recorded in the handoff. Actual executed checks and measurements belong in [the test report](DASHBOARD_V2_TEST_REPORT.md).

## Structure and contracts

```text
Standalone SyntheticSource ──────────────────┐
                                            ├─ SnapshotSource
Accepted offline runtime → FixtureObserver ──┘       ↓
                                         DashboardService.view
                                      principal scopes/account aliases
                                                     ↓
                                localhost authenticated HTML / JSON
                                                     ↓
                                   terminal.py + terminal_assets.py
```

| File | Responsibility |
| --- | --- |
| `src/trishul/dashboard/models.py` | Immutable Dashboard-local read models and bounded history/execution/notification collections. |
| `src/trishul/dashboard/adapters.py` | Pure accepted-contract projection with account/session/source bindings; explicit exposure currency and position/reservation counts when source evidence supports them. |
| `src/trishul/dashboard/service.py` | Freshness, scope checks and filtering before HTML/JSON serialization. |
| `src/trishul/dashboard/synthetic.py` | Clearly labelled standalone presentation fixtures; independent of authoritative runtime stores. |
| `src/trishul/dashboard/terminal.py` | Escaped components, page inventory, exact financial display, SVG histories, tables and unavailable states. |
| `src/trishul/dashboard/terminal_assets.py` | Local shared styling and fixed navigation/filter/sort/pagination/refresh script. |
| `src/trishul/dashboard/web.py` | Existing authenticated loopback GET endpoints with CSP, no-store, nosniff and mutation denial. |
| `src/trishul/offline/observer.py` | Existing cold-path observer extended to project already verified execution and durable notification evidence safely. |

`DashboardSnapshot` retains schema version 1 and adds defaulted Dashboard-local fields `source_mode`, `evidence_as_of`, `account_history`, `executions` and `notifications`. This does not change a core trading contract. The history is limited to 480 points; execution and notification collections to 100 each. History rejects future points, duplicate/out-of-order timestamps and currency changes within an account. Finite Decimal validation preserves null unknowns. `CoverageView.completeness` now explicitly means a normalized fraction in [0,1], displayed as a percentage only under that contract.

## Runtime integration

Other snapshot ceilings are 64 module rows, 1,000 accounts, 500 rule rows,
500 strategies, 100 research jobs, 500 coverage rows and 1,000 audit events.
The source is rejected if it exceeds a ceiling; it is not silently truncated.
The snapshot revalidates typed source objects so these limits also apply to
in-memory read-model instances. Existing observer windows are narrower where
specified (100 audit/execution/notification records). Unknown notification
availability does not display a zero alert count, and undefined utilization
does not display a fabricated zero percentage.

The HTTP handler reads the observer's last immutable snapshot, never the risk ledger itself. Existing `FixtureObserver._read_if_changed` caches verified lifecycle history by a read-only SQLite change token; changed generations still require the accepted full-history verification. The Dashboard upgrade does not redesign that core history contract or claim to eliminate its cost.

Execution rows come from existing verified A24 receipts/protective resolutions and contain safe display aliases, evidence event identities, timestamps, state, instrument, strategy revision, side, reported fill quantity/price and protective classification. Original account identifiers, arbitrary payloads and authority controls are not exposed. Protective events without corresponding fill values retain unknown quantity/price rather than inferred numbers.

Notification rows come only from the latest 100 known observer-owned lifecycle event identities. The adapter validates producer, source event, source module and configured account alias before exposing category, priority, durable state, attempt count and retry time. It deliberately omits recipients, addresses, provider payloads and free text. Failed projection reads produce an empty collection accompanied by degraded Notifications evidence and an explicit projection-unavailable detail. Existing notification durability, delivery/retry behavior and uncertain-effect reconciliation remain unchanged.

The unified source marks its source mode as synthetic runtime-generated evidence and distinguishes operational snapshot time from fixture evidence time. It does not invent account balance/equity/currency, financial histories, complete trades, process resources or market-feed metrics. Runtime liability exposure lacks a currency contract in the existing balances API, so that unit stays unknown.

The standalone source supplies two labelled USD fixture accounts with 24 financial history points each, one safe synthetic notification, job/report examples and one normalized coverage example. These records are presentation fixtures and are never inserted into authoritative stores. Their process-unavailable cards explicitly differ from account Guardian state and illustrative jobs.

## Authorization and transport

The server still binds only `127.0.0.1` and permits exact GET `/` and `/api/v1/snapshot`. Credentials remain externally provided and principal-scoped. `DashboardService` filters every account-bound history/execution/notification collection before serialization. History requires account scope; drawdown history also requires risk scope. Execution and notification collections require their respective scopes. Existing portfolio aggregation remains gated by explicit portfolio permission plus all-account authorization.

The fixed script's SHA-256 hash is included in CSP. `connect-src 'self'` is added solely for the authenticated same-origin GET refresh; the rest remains default-deny. There are no remote fonts/assets, external requests, trackers, broker adapters or mutation endpoints. CSP also denies framing, base URL changes and form submission. Source text and attribute values are escaped, and status CSS classes use a fixed allowlist.

Refresh intervals remain off/15/30/60 seconds, with a manual button, pause/resume, hidden-tab suspension, a 5-second request abort deadline and an overlap guard. A successful fetch replaces the current authorized document. Failure retains the previous snapshot and a persistent last-known-evidence warning. Account/refresh/pause/timezone preferences are stored locally in session storage; no authorization token or sensitive payload is stored there.

This local Basic-credential server remains a review mechanism, not production identity, TLS, deployment isolation or durable access auditing. No expanded security boundary or production access is approved by this work.

## Pages and unsupported capabilities

The terminal provides Overview, System Workflow, Notifications, Accounts, Risk / Guardian, SHIVA, Trade Journal, BRAHMA, VISHNU, Night Backtester, Prop Firm Simulator, Firm Rules, Data Factory, System Health and Audit Logs. Each major capability is classified in [the delivered evidence matrix](DASHBOARD_V2_EVIDENCE_MATRIX.md).

Important limits remain visible: no complete trade analytics from isolated fill receipts; no runtime equity/drawdown history without financial samples; no authoritative portfolio exposure unit without currency metadata; no process CPU/uptime/queues without a sampler; no historical archive coverage without verified bounded manifests; no VISHNU candidate analytics without reviewed report contents; and no simulator results before separate owner approval. These are unavailable presentations rather than fabricated monitoring proof.

No core authority, risk semantics, dependency pins, frozen V11 source, external notification delivery, strategy promotion, broker connectivity, historical archive or independent simulator implementation is changed. The Dashboard remains outside financial authorization, execution and protective-action paths.

## Validation and review status

Root's focused Dashboard/projection/offline selection passed 28 tests during implementation. That milestone is not the final acceptance result. Final installed-wheel regression, frozen V11 tests, Ruff, strict mypy, import boundaries, reproducible wheel/schema checks, browser evidence, controlled performance results and limitations are recorded separately in the test report. Independent owner review remains the next acceptance gate; no merge or phase promotion is implied.
