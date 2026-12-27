# Dashboard Management Capability Audit

**Stage:** Design (read-only source inspection + derivation from existing contracts).  
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (PR #25 consolidated, on `main`).  
**PR #30 reference:** `add6756cf2b23f824034876c112c283a9d9a49e4` (on `feature/dashboard-backend`, child of `eb60f49`, NOT on `main`, NOT at baseline).  
**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management`  
**Branch:** `feature/dashboard-configuration-management`

This audit distinguishes four categories:

1. **Existing main functionality** — present at `eb60f49` on `main` (PR #25 consolidated).
2. **PR #30-only functionality** — present at `add6756` on `feature/dashboard-backend` (a child of `eb60f49`, NOT on `main`, NOT at the baseline).
3. **Professional dashboard branch functionality** — present at `feature/dashboard-v2-professional-terminal` (contains `eb60f49`, does NOT contain `add6756`).
4. **Newly proposed functionality** — not present anywhere in the baseline; part of this workstream's design.

Nothing in this audit modifies frozen workstreams.

---

## 1. Existing main functionality (at eb60f49, PR #25, on main)

### 1.1 Dashboard models — `src/trishul/dashboard/models.py`
Frozen Pydantic read models (schema v1, `extra=forbid`):
- `DashboardSnapshot` — top-level read snapshot with per-module views
- `AccountView`, `ModuleView`, `ExecutionView`, `PerformanceView`, `AuditView`
- `FirmRuleView`, `StrategyView`, `ResearchJobView`, `CoverageView`, `DrawdownView`
- Nullable unavailable values; provenance tracking; no write models

### 1.2 Dashboard service — `src/trishul/dashboard/service.py`
- `DashboardService.view(principal, at)` — read-only snapshot construction
- `Principal` — scope- and account-alias filtering (`scopes`, `account_keys`; `*` is exclusive)
- Field redaction: `guardian_mode`, `risk_state`, `exposure_risk` require scopes
- Execution ACK isolation for non-wildcard viewers
- Staleness marking on module views

### 1.3 Dashboard web server — `src/trishul/dashboard/web.py`
- `make_server()` — loopback-only (`127.0.0.1`), standard library `HTTPServer`
- `CredentialStore` — in-memory scoped credentials supplied outside source control
- Basic auth; `WWW-Authenticate: Basic realm="TRISHUL read-only"` on 401
- Routes: `GET /` and `GET /api/v1/snapshot` only
- `do_POST`, `do_PUT`, `do_PATCH`, `do_DELETE` all → `405 Read-only endpoint` (mutation rejection preserved)
- CSP: `default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-<hash>'; frame-ancestors 'none'`
- `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`
- No logging of authorization headers, aliases, or query strings

### 1.4 Dashboard terminal renderer — `src/trishul/dashboard/terminal.py`
- `render_dashboard(snapshot)` — 11 hash-view HTML pages (overview, accounts, risk, brahma, vishnu, night, shiva, rules, data, system, audit)
- Inline CSS + fixed JS admitted by CSP hash
- Exact `Decimal` display, HTML escaping
- SHIVA page: "monitoring placeholder; no execution controls"

### 1.5 Dashboard synthetic source — `src/trishul/dashboard/synthetic.py`
- `SyntheticSource` — two labelled USD fixture accounts
- Offline design-time fixture only; not production data

### 1.6 Dashboard adapters — `src/trishul/dashboard/adapters.py`
- `project_account()`, `project_firm_rule()` — pure projections from accepted contracts
- No ledger/store reads or writes; operator-supplied non-sensitive aliases only
- Cross-account / stale-session validation on projected evidence

### 1.7 Module contracts (referenced, not owned by dashboard)
| Contract | File | Role in dashboard |
|---|---|---|
| `AccountIdentity`, `SessionIdentity`, `AccountSnapshot` | `src/trishul/contracts/identity.py` | Account identity for onboarding; snapshot projection |
| `AccountProfile`, `AccountGrant`, `LeaseClaim`, `SessionLease` | `src/trishul/contracts/accounts.py` | Account registry; enabled/grants/limits |
| `FirmRule`, `FirmScope`, `FirmBinding` | `src/trishul/contracts/firm.py` | Firm-rule configuration |
| `GuardianPolicy`, `GuardianState`, `GuardianControl`, `GuardianProtection` | `src/trishul/contracts/guardian.py` | Protective obligation contracts (read-only in dashboard) |
| `Source`, `SourceHealth`, `Mode`, `CaptureResult` | `src/trishul/contracts/ruleswatcher.py` | Rule management mode source |
| `RiskRequest`, `BudgetConfig` | `src/trishul/contracts/risk.py` | Risk configuration source |
| `OrderIntent`, `ExecutionReport` | `src/trishul/contracts/execution.py` | Execution evidence — dashboard must NOT submit |
| `Environment` (`Literal["offline","demo","live"]`) | `src/trishul/contracts/types.py` | Environment distinction |
| `OfflineSettings` | `src/trishul/offline/settings.py` | Existing settings contract (dashboard_port, research_target, etc.) |
| `StartupLock`, `StartupMode` | `src/trishul/offline/startup.py` | OS-backed exclusive lock pattern |
| `ReadinessCheck`, `ReadinessReport` | `src/trishul/offline/readiness.py` | Readiness states |
| `NotificationCategory`, `NotificationPriority`, `DeliveryProvider` | `src/trishul/notification_system/contracts/types.py` | Notification configuration categories |

**Existing capability gaps at baseline:**
- No credential storage or opaque credential references
- No configuration versioning or lifecycle state machine
- No management HTTP service or management authorization
- No SQLite configuration database
- No account onboarding wizard or dynamic field registry
- No rollback engine or audit history for config changes

---

## 2. PR #30-only functionality (at add6756, feature/dashboard-backend; child of eb60f49; NOT at baseline)

`add6756cf2b23f824034876c112c283a9d9a49e4` ("feat(dashboard): add bounded snapshot cache with refresh coalescing") is a **descendant** of `eb60f49` on `feature/dashboard-backend` only. It is NOT merged into `main` and NOT at the baseline checkout. The following files exist at `add6756` but NOT at `eb60f49`:

### 2.1 Cached snapshot source — `src/trishul/dashboard/sources/cached_source.py`
- `CachedSnapshotSource` — max 100 entries, per-source refresh interval (default 30s)
- Refresh coalescing; last-known-good stale preservation on failure
- Thread-safe `RLock`

### 2.2 Composite snapshot source — `src/trishul/dashboard/sources/composite.py`
- `CompositeSnapshotSource` — deterministic field ownership matrix:
  - MAM: identity, financials
  - Risk Authority: drawdowns, exposure, risk_state, rules
  - Guardian: guardian_mode
  - SHIVA: execution
  - VISHNU: strategies
  - Night Backtester: research_jobs
  - Data Factory: coverage
  - Notifications: notifications

### 2.3 Per-module source adapters
`brahma_source.py`, `data_factory_source.py`, `guardian_source.py`, `mam_source.py`, `night_backtester_source.py`, `notifications_source.py`, `risk_source.py`, `shiva_source.py`, `vishnu_source.py`

**Relevance to this workstream:** The cached/composite source pattern is a reference for management config caching, but these files are **not at the baseline** and must not be treated as existing main functionality. They are available on `feature/dashboard-backend` for reference only; this workstream does not modify them.

---

## 3. Professional dashboard branch functionality (feature/dashboard-v2-professional-terminal)

Contains `eb60f49` as ancestor; does NOT contain `add6756` (PR #30 sources).

### 3.1 Terminal assets — `src/trishul/dashboard/terminal_assets.py`
- Additional frontend assets for the professional terminal
- Reuse assessment target for the unified management frontend

**Relevance:** The professional terminal branch is the reuse target for the unified dashboard frontend. It has the eb60f49 dashboard foundation but not PR #30's sources directory. The management workstream adds new management tabs/screens to this shell.

---

## 4. Newly proposed functionality (this workstream; not present in any baseline)

| Component | Description |
|---|---|
| Shared credential service | OS-backed (Windows Credential Manager, Linux Secret Service); opaque **versioned** `credref://` identifiers without embedded sensitive account information; no plaintext fallback |
| SQLite configuration database | Separate config DB, not the active risk or execution ledger |
| Configuration record lifecycle | Draft → Validated → [Awaiting Approval] → Approved → Applying → Applied, with version conflict handling |
| Management HTTP service | Loopback-only, **authenticated local HTTPS**, session-bound CSRF, strict origin validation, explicit management authorization |
| Account onboarding wizard | 9-step flow with dynamic fields, offline connection verification fixture |
| Account lifecycle | Add/edit/pause/resume/disable/archive; obligation preservation |
| Module configuration screens | Per-module editable fields derived from contracts |
| Module delegates | Calls to authoritative modules (MAM, Risk, Guardian, etc.); no parallel policy |
| Rollback engine | Idempotent rollback with validation and authorization |
| Audit history | Configuration change audit records |

---

## 5. Capability gaps vs. plan requirements

| Plan requirement | Baseline status | Source |
|---|---|---|
| Read-only monitoring API | Present (PR #25 at eb60f49) | `web.py`, `service.py` |
| Monitoring mutation rejection (405) | Present (PR #25 at eb60f49) | `web.py` do_POST/PUT/PATCH/DELETE |
| Loopback-only binding | Present (PR #25 at eb60f49) | `web.py` `HTTPServer(("127.0.0.1", port))` |
| Account identity contracts | Present | `identity.py` |
| Account profile/grants contracts | Present | `accounts.py` |
| Firm rule contracts | Present | `firm.py` |
| Guardian protective contracts | Present | `guardian.py` |
| RulesWatcher mode contracts | Present | `ruleswatcher.py` |
| Risk configuration contracts | Present | `risk.py` |
| OS-backed credential storage | **Absent** | — |
| Opaque credential references | **Absent** | — |
| Versioned opaque credential identifiers | **Absent** | — |
| SQLite configuration database | **Absent** | — |
| Configuration versioning | **Absent** | — |
| Management HTTP service | **Absent** | — |
| Independent management authorization | **Absent** | — |
| Authenticated local HTTPS for management | **Absent** | — |
| Session-bound CSRF tokens | **Absent** | — |
| Account onboarding wizard | **Absent** | — |
| Configuration lifecycle state machine | **Absent** | — |
| Rollback engine | **Absent** | — |
| Module delegates (no parallel policy) | **Absent** | — |
| Globally unique account aliases | **Absent** | — |
| Immutable internal account identities | **Absent** | — |

---

## 6. Frozen workstreams not modified

| Workstream | Commit/Branch | Status | Constraint |
|---|---|---|---|
| PR #25 dashboard foundation | `eb60f49` (main) | Frozen | Read-only reference; management is separate |
| PR #30 dashboard backend | `add6756` (`feature/dashboard-backend`) | Frozen | Not on main; reference only; not modified |
| Professional terminal branch | `feature/dashboard-v2-professional-terminal` | Frozen | Reuse target; not modified |
| Phase 7.7 | — | Frozen | Not modified; no performance claim without qualification |
| SHIVA Phase 1 | `feature/shiva-broker-integration` | Frozen | Not modified; bounded config access defined only |
| System Launcher (PR #31) | `feature/system-launcher-readiness` | Frozen | Not modified; supervision design documented only |

---

## 7. Source evidence vs. proposed design

All contract references above point to existing files in the baseline at `eb60f49`. PR #30 sources at `add6756` are cited only as reference, not as baseline functionality. The design documents that follow extend or add new files only within the dashboard-management worktree. Nothing in this audit modifies frozen workstreams.

---

**Unresolved decisions for design:**

1. Exact `credref` URI scheme — versioned opaque identifiers without embedded sensitive account information; format TBD in credential security design.
2. SQLite configuration database schema — file location, WAL mode, migration strategy TBD.
3. Local HTTPS certificate provisioning — self-signed with local trust store vs CA-signed; practical validation approach TBD.
