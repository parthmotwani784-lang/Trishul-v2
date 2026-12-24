# DASHBOARD_BACKEND_DESIGN.md

TRISHUL V2 — Dashboard Backend Design
Branch: `feature/dashboard-backend`
Base: verified stable origin/main at `eb60f493d304a03419e8dfd3364adc8162a50f59`
Python baseline: 3.14.11 (diagnostic testing on 3.14.10; 3.14.11 qualification pending)

Status: **APPROVED** with 16 targeted corrections. Implementation complete: all 9 module read sources, CompositeSnapshotSource with field ownership, bounded cache/refresh, extended query interface, 36 tests (24 dashboard + 12 isolation), Ruff clean, mypy strict clean.

---

## 1. Purpose

Resume the deferred TRISHUL V2 dashboard backend development. The dashboard is a read-only observer of TRISHUL. It must never become a trading authority. This design reuses the existing Phase 13 dashboard foundation (dashboard package + durable notification system) on the verified stable baseline, extends it with module-specific read models and stable query contracts, and defines acceptance criteria before any code is written.

## 2. Existing backend inventory (retained from baseline)

All files below exist on `eb60f493` and are carried into the worktree unchanged unless listed as "extend" in the reuse matrix.

| File | Role |
|---|---|
| `src/trishul/dashboard/__init__.py` | Public exports: `DashboardService`, `DashboardSnapshot`, `Principal`, `SnapshotSource` |
| `src/trishul/dashboard/models.py` | Versioned read models: `ModuleView`, `DrawdownView`, `AccountView`, `FirmRuleView`, `StrategyView`, `ResearchJobView`, `ExecutionView`, `CoverageView`, `PerformanceView`, `AuditView`, `DashboardSnapshot` |
| `src/trishul/dashboard/adapters.py` | Pure projections `project_account`, `project_firm_rule` from accepted contracts; no store reads/writes |
| `src/trishul/dashboard/service.py` | `DashboardService` + `Principal` scopes + `SnapshotSource` protocol; bounded freshness, account filtering, scope redaction |
| `src/trishul/dashboard/web.py` | Loopback-only stdlib HTTP viewer, Basic auth, `GET /` and `GET /api/v1/snapshot`, 405 on mutations |
| `src/trishul/dashboard/terminal.py` | Read-only HTML presentation (frontend — not redesigned) |
| `src/trishul/dashboard/synthetic.py` | `SyntheticSource` replaceable fixture |
| `tests/unit/test_dashboard.py` | Existing bounded dashboard tests |
| `src/trishul/notification_system/` | Full durable notification system: contracts, ports, providers, services |

## 3. Component reuse matrix

| Component | Classification | Disposition | Rationale |
|---|---|---|---|
| `DashboardService`, `Principal`, `SnapshotSource` | Already implemented | Retain | Scoped, bounded read-only service; matches requirement 7 |
| `DashboardSnapshot` read model | Already implemented | Retain | Versioned snapshot; unknowns are null, never zero |
| `project_account`, `project_firm_rule` | Already implemented | Retain | Pure projections, cross-account/session guards |
| `SyntheticSource` fixture | Already implemented | Retain | Replaceable cold-path source; no store touched |
| Loopback web viewer (`web.py`) | Already implemented | Retain | Stdlib, no new framework needed |
| `terminal.py` rendering | Already implemented | Retain | Frontend; explicitly not redesigned |
| Existing dashboard tests | Already implemented | Retain + extend | Deterministic synthetic fixtures |
| Notification system (contracts/ports/providers/services) | Already implemented | Reuse | Durable notification store reused for Notifications read model |
| BRAHMA module read source | Missing | Implement | `brahma_source.py` reports `unavailable` when no feed connected |
| VISHNU module read source | Partially (`StrategyView`) | Extend | `vishnu_source.py`: research progress, screening, validation |
| SHIVA module read source | Partially (`ExecutionView`) | Extend | `shiva_source.py`: order/position summaries, reconciliation |
| Multi-Account Manager read source | Missing | Implement | `mam_source.py`: account registry, balance, equity, P&L, restrictions |
| Risk Authority read source | Partially (drawdowns in `AccountView`) | Extend | `risk_source.py`: exposure, limits, prop firm status, rejection summaries |
| Guardian read source | Partially (`guardian_mode` in `AccountView`) | Extend | `guardian_source.py`: protection status, obligations, pending/completed actions |
| Data Factory read source | Partially (`CoverageView`) | Extend | `data_factory_source.py`: instruments, missing partitions, ingestion/reconciliation |
| Night Backtester read source | Partially (`ResearchJobView`) | Extend | `night_backtester_source.py`: checkpoint status, backtest results |
| Notifications read source | Missing | Implement | `notifications_source.py`: reuse durable store; bounded history, dedup |
| Query interface / API | Partially (`web.py` endpoint) | Extend | Stable read-only query contracts, pagination/filter/sort |
| Performance isolation tests | Missing | Implement | `test_dashboard_isolation.py`: lightweight synthetic isolation tests |

## 4. Field ownership (authoritative sources)

`DashboardSnapshot` is the canonical external read model. Internally, small typed module fragments (`ModuleView`, `AccountView`, `ExecutionView`, `PerformanceView`, etc.) compose into it. Field ownership is enforced by `CompositeSnapshotSource`:

| Field group | Owner | Source |
|---|---|---|
| Account identity, currency, balance, equity, available_margin, trading_restricted, occupancy_available | Multi-Account Manager | `mam_source.py` |
| Drawdowns, risk_state, exposure_risk | Risk Authority | `risk_source.py` |
| guardian_mode | Guardian | `guardian_source.py` |
| Execution (status, submission_latency_ms, first_last_skew_ms, acknowledgement_state) | SHIVA | `shiva_source.py` |
| Strategies (research_status, approval_status, evidence_digest) | VISHNU | `vishnu_source.py` |
| Research jobs | Night Backtester | `night_backtester_source.py` |
| Coverage (instruments, date coverage, missing partitions) | Data Factory | `data_factory_source.py` |
| Notifications | Notifications system | `notifications_source.py` |
| Portfolio exposure risk | Risk Authority (only) | `risk_source.py` |

Rules:
- A source never overwrites a field owned by another module.
- Account identities and session evidence are validated for consistency; cross-account or stale-session evidence is rejected.
- Portfolio exposure risk requires `portfolio` scope + `*` account keys.

## 5. Proposed backend architecture and data flow

```
                              ┌─────────────────────────────────────┐
                              │   Authoritative trading modules     │
                              │  (BRAHMA, VISHNU, SHIVA, MAM,       │
                              │   Risk, Guardian, Data Factory,     │
                              │   Night Backtester, Notifications)  │
                              └──────────────┬──────────────────────┘
                                             │ read-only contracts
                                             │ (snapshots, feeds,   │
                                             │  reports; no writes) │
                              ┌──────────────▼──────────────────────┐
                              │   SnapshotSource implementations    │
                              │  (one per module; cold path only)   │
                              │  - brahma_source.py                 │
                              │  - vishnu_source.py                 │
                              │  - shiva_source.py                  │
                              │  - mam_source.py                    │
                              │  - risk_source.py                   │
                              │  - guardian_source.py               │
                              │  - data_factory_source.py           │
                              │  - night_backtester_source.py       │
                              │  - notifications_source.py          │
                              └──────────────┬──────────────────────┘
                                             │ bounded DashboardSnapshot
                              ┌──────────────▼──────────────────────┐
                              │   CompositeSnapshotSource           │
                              │  - field ownership enforcement      │
                              │  - account identity validation      │
                              └──────────────┬──────────────────────┘
                                             │ immutable snapshot
                              ┌──────────────▼──────────────────────┐
                              │   DashboardService                  │
                              │  - Principal scopes + account allowlist│
                              │  - freshness classification         │
                              │  - scope redaction / filtering      │
                              └──────────────┬──────────────────────┘
                                             │ JSON over HTTP
                              ┌──────────────▼──────────────────────┐
                              │   Loopback HTTP viewer (web.py)     │
                              │  GET /api/v1/snapshot  (read-only)  │
                              └─────────────────────────────────────┘
```

**Data flow rules:**
- `SnapshotSource.read_snapshot(at)` is the only dashboard data port. Each source returns a bounded, immutable `DashboardSnapshot` fragment; none mutate trading state.
- The dashboard never calls the trading hot path, never opens a write route, never initiates research/backtest/ingestion jobs.
- Refresh scheduling is independent per source; no synchronous refresh during reservation commit.
- Missing data displays as null/`unavailable`, never synthesized as zero.

## 6. Module-specific read interfaces

Each module gets a `SnapshotSource` implementation under `src/trishul/dashboard/sources/`.

### BRAHMA — `brahma_source.py`
Market feed status, instrument availability, latest market observation, feed freshness, data gaps, market intelligence status. No signal generation. Reports `unavailable` when no feed adapter is connected.

### VISHNU — `vishnu_source.py`
Strategy inventory, research progress, screening results, validation status, approved/rejected status, available research performance evidence. Reuses `StrategyView`. Does not initiate research.

### SHIVA — `shiva_source.py`
Execution status, order/position summaries, execution reports, rejected/uncertain outcomes, reconciliation status, protective execution outcomes. Reuses `ExecutionView`. No order submission or modification.

### Multi-Account Manager — `mam_source.py`
Registered accounts, account status, balance and equity, realized/unrealized P&L, account allocation, account-specific trading restrictions, available occupancy information. Authoritative for account identity/registry/observations.

### Risk Authority — `risk_source.py`
Daily/overall drawdown, remaining drawdown allowance, exposure, risk limits, prop firm rule status, account eligibility, risk rejection summaries. Reuses authoritative `DrawdownState`/`Checkpoint` calculations; no second risk engine.

### Guardian — `guardian_source.py`
Account protection status, protective obligations, pending/completed protective actions, breach information, unresolved protective outcomes, account restrictions. Reuses `GuardianState`. No control path.

### Data Factory — `data_factory_source.py`
Available instruments, historical date coverage, missing partitions, ingestion status, reconciliation status, data acceptance status. Consumes existing metadata/reports; no full archive scans.

### Night Backtester — `night_backtester_source.py`
Research job status, completed/pending jobs, checkpoint status, available backtest results, strategy research reports. Reuses `ResearchJobView`. Does not start jobs.

### Notifications — `notifications_source.py`
Recent notifications, severity, module, account scope, event timestamps, bounded history, duplicate-safe presentation. Reuses durable notification store; no second notification engine.

## 7. Query and snapshot contracts

**`DashboardSnapshot`** (existing, versioned, frozen): the single canonical read model. Fields:
- `generated_at`, `read_freshness`
- `modules: tuple[ModuleView, ...]` — module health (running/offline/degraded/stale/recovering/unavailable/not integrated)
- `accounts: tuple[AccountView, ...]` — alias-scoped balance/equity/P&L/margin/freshness
- `portfolio_exposure_risk: Decimal \| None` — only when `portfolio` scope + all-account wildcard
- `rules: tuple[FirmRuleView, ...]`
- `strategies: tuple[StrategyView, ...]`
- `research_jobs: tuple[ResearchJobView, ...]`
- `execution: ExecutionView`
- `coverage: tuple[CoverageView, ...]`
- `performance: PerformanceView`
- `audit: tuple[AuditView, ...]`
- `notifications: tuple[NotificationView, ...]`

**`DashboardService.view(principal, at)`** (existing): applies principal scopes and account allowlist, redacts guardian/risk/execution/performance when scopes are absent, classifies snapshot freshness against `max_age`.

**Query endpoint**: `GET /api/v1/snapshot` returns the scoped `DashboardSnapshot` as JSON. Bounded pagination/filtering/sorting applied on unbounded collections (audit, research jobs, notifications). Default page size 50, maximum page size 500. Stable ordering by timestamp (newest first). Freshness timestamps (`generated_at`, `as_of`) and explicit error responses (401, 404, 405, 503) are defined. No arbitrary SQL execution. No new web framework. Loopback-only binding with Basic auth.

## 8. Account isolation and authorization

- Queries scoped to individual account, selected account group, or all authorized accounts via `Principal.account_keys` (`*` for all).
- Authorization applied before pagination, sorting, and aggregation; unauthorized records cannot influence visible counts, cursors, or totals.
- Account identity contracts preserved; display aliases never reveal native broker/account identifiers.
- Never mix account-specific balances, equity, risk, positions, or rules.
- Balance vs equity, realized vs unrealized P&L, account capital vs profit, available vs unavailable data, current vs stale data all distinguished.
- Missing information never silently becomes zero; `None` / `unavailable` is preserved.
- Cross-account or stale-session evidence is rejected by `project_account`.
- Portfolio exposure requires explicit `portfolio` scope + `*` account keys; partial account lists never synthesize portfolio totals.
- No cross-currency financial totals without an explicit valid conversion basis.

## 9. Bounded snapshot cache and refresh

- In-memory bounded snapshot cache within the existing backend; no new database or external cache.
- Independent refresh intervals per source; configurable bounded refresh frequency.
- Maximum cache size and maximum result sizes enforced.
- Source-specific freshness timestamps.
- Bounded refresh time; no unbounded background task creation.
- Concurrent-request coalescing prevents repeated identical refreshes.
- Atomic publication of immutable snapshots.
- No synchronous refresh on the trading hot path.
- Last-known-good observations preserved when a source temporarily fails, clearly marked stale or degraded.
- Cached financial observations are never presented as current when stale.

## 10. Freshness and failure isolation

- Tracked separately: dashboard generation time, source observation time, source refresh time, account observation freshness, last successful refresh, current source error state.
- `Freshness` = `fresh` \| `stale` \| `unknown` (existing `classify_window`).
- `Health` = `healthy` \| `degraded` \| `blocked` \| `stale` \| `unavailable` \| `planned` (existing).
- `Provenance` = `accepted_contract` \| `synthetic_fixture` \| `unavailable` (existing).
- A module is not healthy merely because its process exists; health requires fresh, complete evidence.
- Stale snapshots: `read_freshness` → `stale`; account `exposure_risk` → `None`; `freshness` → `stale`.
- Source errors (`OSError`) propagate as 503 "Snapshot unavailable"; never masked as healthy.
- One unavailable module does not disable the entire dashboard; other healthy module results are preserved.
- Future snapshot (`generated_at > at`) → `ValueError`.
- Missing mandatory values display as null; never invented as zero.

## 11. Actual read-only enforcement

- HTTP mutation rejection (405 on POST/PUT/PATCH/DELETE) is necessary but insufficient.
- Dashboard reads use read-only connections / existing safe read interfaces.
- Dashboard reads do not trigger: database migrations, schema creation, trading state updates, notification acknowledgements, research job creation, account reservation changes, Guardian actions, historical ingestion.
- Tested against disposable databases and actual backend functions.

## 12. Python environment

**Blocker:** Python 3.14.11 is not available locally. `uv python list` shows only `cpython-3.14.10`; `3.14.11` is neither installed locally nor listed as downloadable. Per owner authorization:

- `.python-version` preserved at `3.14.11` (project baseline unchanged).
- Python 3.14.10 used for development and diagnostic testing in the dedicated worktree venv.
- No shared Python environments modified; no dependency installs; no dependency compatibility checks bypassed.
- Diagnostic results under Python 3.14.10 are clearly distinguished from final baseline qualification.
- Python 3.14.11 exact-baseline qualification recorded as pending verification requirement.

## 13. Performance isolation

- Dashboard work is cold path only; no work on the Phase 7.7 admission hot path.
- No synchronous dashboard refresh during reservation commit.
- No long-lived read transactions that prevent WAL checkpoint progress (snapshot reads are bounded, immutable copies).
- No dashboard writes to authoritative trading stores.
- No unbounded queries: audit, research jobs, notifications use bounded pagination.
- No full archive scans; Data Factory source consumes existing metadata/reports only.
- No excessive polling: refresh is optional client-driven (15/30/60s or off), server-side `max_age` bounded to 5 minutes.
- Bounded memory and result sizes: all read model collections are fixed tuples with explicit bounds.
- Independent dashboard refresh scheduling per source.
- Lightweight synthetic tests demonstrate isolation (see section 15).
- No controlled Phase 7.7 benchmarks run concurrently with dashboard tests.
- No zero-overhead claim without evidence.

Phase 7.7 targets respected: admission p95 ≤50 ms, p99 ≤150 ms, eligible signal admission ≥97%, zero safety violations — the dashboard does not touch the admission path.

## 14. Implementation sequence (completed)

| Step | Task | Status |
|---|---|---|
| 1 | Create worktree `TRISHUL-V2-dashboard-backend` on `feature/dashboard-backend` from `eb60f493` | Done |
| 2 | Present `DASHBOARD_BACKEND_DESIGN.md` for owner approval | Done (approved) |
| 3 | Add module read-model fields to `models.py` | Done |
| 4 | Implement `sources/*.py` `SnapshotSource` adapters per module | Done (9 sources) |
| 5 | Implement `CompositeSnapshotSource` with field ownership | Done |
| 6 | Extend `service.py` field ownership enforcement | Done |
| 7 | Extend `web.py` query contracts: pagination/filter/sort | Done |
| 8 | Extend `tests/unit/test_dashboard.py`: module tests, HTTP tests | Done |
| 9 | Add `tests/unit/test_dashboard_isolation.py` | Done |
| 10 | Run Ruff, mypy (strict), pytest | Done — all pass |
| 11 | Write `DASHBOARD_BACKEND_QUALIFICATION.md` | Pending |
| 12 | Write `DASHBOARD_BACKEND_INTEGRATION_PLAN.md` | Pending |
| 13 | Update branch-specific `HANDOFF.md` | Pending |
| 14 | Commit locally (no push/merge) | Pending |

## 15. Testing and acceptance criteria

Tests use lightweight deterministic fixtures; actual backend functions and existing contracts are used (no live integration claims from mocks).

- Existing dashboard compatibility: all current `tests/unit/test_dashboard.py` tests pass.
- Module health normalization: each module reports one of running/offline/degraded/stale/recovering/unavailable/not integrated; never healthy on process-existence alone.
- Missing and stale data handling: null/`unavailable` preserved, never zero.
- Account isolation: scoped principal sees only allowed accounts; no cross-account leakage.
- Correct financial summaries: balance vs equity, realized vs unrealized P&L distinguished.
- Currency-aware aggregation: no cross-currency totals without explicit conversion basis.
- Pagination and bounded queries: audit, research jobs, notifications bounded.
- Notification presentation and deduplication: recent notifications, severity, module, account scope, timestamps, bounded history, duplicate-safe.
- Restart behavior: snapshot source returns bounded immutable copy; no state retained.
- Database unavailability: source errors → 503, never masked as healthy.
- Concurrent read safety: multiple concurrent `view()` calls return consistent snapshots.
- No authoritative trading state mutation: dashboard has no write routes; POST/PUT/PATCH/DELETE → 405.
- Graceful handling of unavailable modules: module reported `unavailable` with provenance, no crash.
- Applicable lint and type checks: Ruff (E4/E7/E9/F/I/B/UP), strict mypy, py314 target.

## 16. Deferred integrations

| Integration | Reason | Optional read interface |
|---|---|---|
| Phase 7.7 Candidate A canonical integration | Unfinished; do not depend on | Module reported `unavailable`; compatible read interface defined |
| HistData archive repair | Unfinished | Data Factory source reports `unavailable` |
| MT5 adapter family | Unfinished | No MT5 connectivity in dashboard |
| PR #26 simulator review | Unfinished | No simulator accounting in dashboard |
| Live broker connectivity | Not authorized | Execution reports remain `planned`/`unavailable` |

Eventual integration points documented: each module source exposes a `SnapshotSource` port so a real adapter can be swapped in when the upstream contract is stable.

## 17. Exact files modified

All under `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-backend/`:

- `DASHBOARD_BACKEND_DESIGN.md` (this document)
- `src/trishul/dashboard/models.py` — add module read-model fields
- `src/trishul/dashboard/sources/__init__.py` — new package (exports all sources + CompositeSnapshotSource)
- `src/trishul/dashboard/sources/brahma_source.py` — new
- `src/trishul/dashboard/sources/vishnu_source.py` — new
- `src/trishul/dashboard/sources/shiva_source.py` — new
- `src/trishul/dashboard/sources/mam_source.py` — new
- `src/trishul/dashboard/sources/risk_source.py` — new
- `src/trishul/dashboard/sources/guardian_source.py` — new
- `src/trishul/dashboard/sources/data_factory_source.py` — new
- `src/trishul/dashboard/sources/night_backtester_source.py` — new
- `src/trishul/dashboard/sources/notifications_source.py` — new
- `src/trishul/dashboard/sources/composite.py` — new (field ownership enforcement)
- `src/trishul/dashboard/service.py` — compose module fragments, field ownership
- `src/trishul/dashboard/web.py` — pagination/filter/sort on unbounded collections
- `tests/unit/test_dashboard.py` — extend tests (module sources, HTTP pagination)
- `tests/unit/test_dashboard_isolation.py` — new performance-isolation tests
- `DASHBOARD_BACKEND_QUALIFICATION.md` — new
- `DASHBOARD_BACKEND_INTEGRATION_PLAN.md` — new
- `HANDOFF.md` — update branch-specific handoff

**Not modified:** `terminal.py` (frontend), `__main__.py`, `synthetic.py` (retained), any trading-core module (`BRAHMA`, `VISHNU`, `SHIVA`, Risk Authority, Guardian, MAM, A24 runtime), shared financial contracts, other worktrees.

## 18. Architecture diagram

```mermaid
flowchart LR
    subgraph TradingModules["Authoritative trading modules (read-only)"]
        B[BRAHMA feed]
        V[VISHNU strategy registry]
        S[SHIVA execution]
        M[Multi-Account Manager]
        R[Risk Authority]
        G[Guardian]
        D[Data Factory]
        N[Night Backtester]
        X[Notifications store]
    end
    subgraph Dashboard["Dashboard backend (cold path, read-only)"]
        BS[brahma_source]
        VS[vishnu_source]
        SS[shiva_source]
        MS[mam_source]
        RS[risk_source]
        GS[guardian_source]
        DS[data_factory_source]
        NS[night_backtester_source]
        XS[notifications_source]
        CS[CompositeSnapshotSource]
        DSvc[DashboardService]
        W[Loopback HTTP viewer]
    end
    TradingModules -->|contracts/snapshots| Dashboard
    B --> BS
    V --> VS
    S --> SS
    M --> MS
    R --> RS
    G --> GS
    D --> DS
    N --> NS
    X --> XS
    BS & VS & SS & MS & RS & GS & DS & NS & XS -->|DashboardSnapshot fragment| CS
    CS -->|bounded immutable snapshot| DSvc
    DSvc -->|scoped JSON| W
    W -. no write .-> TradingModules
    style TradingModules fill:#e3f2fd
    style Dashboard fill:#fff3e0
```

Legend: left = authoritative trading modules (never modified by dashboard); right = dashboard backend (cold path only, read-only). The arrow from dashboard back to trading modules is explicitly "no write."
