# Dashboard Management Architecture

**Stage:** Design (read-only source inspection + derivation from existing contracts).  
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (PR #25 consolidated, on `main`).  
**PR #30 reference:** `add6756cf2b23f824034876c112c283a9d9a49e4` (on `feature/dashboard-backend`, child of `eb60f49`, NOT at baseline).  
**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management`  
**Branch:** `feature/dashboard-configuration-management`  
**Approved approach:** Approach B (separate management service) — confirmed by owner.

---

## 1. Intent

Extend the TRISHUL V2 dashboard from read-only monitoring into a unified monitoring, configuration and management control center, without modifying frozen workstreams (PR #30 dashboard backend, Phase 7.7, SHIVA Phase 1) and without any product implementation at this stage.

---

## 2. Baseline distinction (corrected)

| Category | Commit/Branch | Contents |
|---|---|---|
| Existing main functionality | `eb60f49` (main) | `models.py`, `service.py`, `web.py`, `terminal.py`, `synthetic.py`, `adapters.py`, `__init__.py`, `__main__.py` |
| PR #30-only (reference only) | `add6756` (`feature/dashboard-backend`) | `sources/cached_source.py`, `sources/composite.py`, per-module source adapters |
| Professional dashboard (reference only) | `feature/dashboard-v2-professional-terminal` | `terminal_assets.py` (contains eb60f49, NOT add6756) |
| Newly proposed | This workstream | All management service, credential service, SQLite config DB, onboarding wizard, module delegates |

The cached/composite snapshot sources from PR #30 are **not at the baseline** and are cited as reference patterns only.

---

## 3. Goals and non-goals

| Goals | Non-goals |
|---|---|
| One unified dashboard interface for monitoring + management | Two unrelated dashboard frontends |
| Separate, separately authorized management HTTP service (loopback only, authenticated local HTTPS) | Public exposure of management interface |
| Shared credential management across all modules (not dashboard-specific) | Dashboard-specific secret store |
| Versioned opaque credential identifiers without embedded sensitive account info | Credential identifiers that leak account/broker details |
| Separate SQLite configuration database (not active risk/execution ledger) | Storing config in the risk or execution ledger |
| Globally unique account aliases; immutable internal account identities | Mutable internal identities; non-unique aliases |
| Credential references stored in config; plaintext never persisted | Plaintext credentials in config, logs, browser storage, responses |
| Management delegates to authoritative modules; no parallel risk/execution | Dashboard order submission or independent risk decisions |
| Configuration versioning, validation, audit history, rollback | Frozen workstream modification (PR #30, Phase 7.7, SHIVA Phase 1) |

---

## 4. Constraints (from AGENTS.md and owner)

- Design-stage authorization only; no product implementation, dependency installation, broker connections, demo/live orders, database modifications, pushes or merges.
- Preserve CPython 3.14.11 baseline and existing dependency lockfile; no new dependency installs during design.
- Offline mocks / synthetic fixtures only; never expose secrets or real account identifiers.
- Fail closed on unknown mandatory risk inputs; protective exits retain separately authorized path.
- Do not weaken existing HTTP mutation rejection on monitoring endpoints (POST/PUT/PATCH/DELETE → 405).
- SHIVA and Phase 7.7 worktrees must not be modified; do not claim Phase 7.7 performance compliance without integrated qualification.
- Management operations delegate to existing authoritative modules; no parallel risk or execution engine.
- Investor-password connections remain read-only; new accounts default to execution disabled.
- Account disabling/removal preserves unresolved orders, positions, reservations, liabilities, protective obligations.

---

## 5. Topology

```
┌─────────────────────────────────────────────────────────────────┐
│                    Browser (owner only)                         │
│  Unified dashboard SPA (single HTML + JS, CSP hash-admitted)   │
│  ┌─────────────────┐  ┌─────────────────────────────────────┐   │
│  │ Monitoring tab  │  │ Management tab (separate auth)      │   │
│  │  GET /snapshot  │  │  GET/POST /api/v1/config/... (HTTPS)│   │
│  └─────────────────┘  └─────────────────────────────────────┘   │
└───────────────┬─────────────────────────────────────────────────┘
                │ loopback 127.0.0.1:PORT_MON (existing, PR #25 baseline)
                │ loopback 127.0.0.1:PORT_MGMT (new management, HTTPS)
                ▼
┌─────────────────────────────────────────────────────────────────┐
│  Host machine (owner desktop)                                   │
│                                                                 │
│  ┌─────────────────────┐    ┌─────────────────────────────┐    │
│  │  Monitoring service │    │  Management service         │    │
│  │  (PR #25 baseline)  │    │  (new, this workstream)     │    │
│  │  DashboardService   │    │  ConfigurationService       │    │
│  │  read-only snapshot │    │  CredentialService (shared) │    │
│  │  mutation→405       │    │  SQLite config DB           │    │
│  │  Basic auth         │    │  management auth (independent)│   │
│  └───────────┬─────────┘    └──────────────┬──────────────┘    │
│              │                              │                    │
│              ▼                              ▼                    │
│  ┌─────────────────────┐    ┌─────────────────────────────┐    │
│  │  MAM / Risk /       │    │  MAM / Risk / Guardian      │    │
│  │  Guardian / SHIVA   │    │  RulesWatcher / Notifications│   │
│  │  (read-only delegates)│  │  (delegated writers)        │    │
│  └─────────────────────┘    └─────────────────────────────┘    │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │  OS credential store (shared, not dashboard-specific)     │  │
│  │  Windows: Credential Manager  |  Linux: Secret Service   │  │
│  └───────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │  SQLite configuration database (separate from risk/exec)  │  │
│  │  Config records, version history, audit entries           │  │
│  └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### Process, OS identity, storage and authorization trust boundaries

| Boundary | What crosses it | Enforcement |
|---|---|---|
| Browser → monitoring service | HTTP GET snapshot only; Basic auth (monitoring creds) | Loopback only; mutation verbs → 405; CSP |
| Browser → management service | **Authenticated local HTTPS**; management auth; session-bound CSRF token; CORS restricted | Independent management authorization; monitoring creds do NOT grant management |
| Management service → modules | Delegated calls to MAM/Risk/Guardian/SHIVA/etc. | No parallel policy; fail closed if module lacks safe interface |
| Management service → OS credential store | Opaque **versioned** credential reads/writes by reference only | Service runs under owner OS identity; no plaintext returned to browser |
| Management service → SQLite config DB | Config records, versions, audit entries | Separate from active risk/execution ledger |
| Browser ↔ OS credential store | Nothing (browser never touches credential store) | Credential entry occurs via management API; secrets transient in process memory only |
| Browser ↔ SQLite config DB | Nothing (browser never touches config DB) | All config access via management API |

### Why separate processes (Approach B) rather than one server

- Monitoring mutations must remain rejected at the HTTP layer (405). A separate process cannot accidentally inherit a mutation route from the monitoring service.
- Management auth is independent; monitoring credentials never escalate to management privileges.
- Management service uses **authenticated local HTTPS** while monitoring uses Basic auth over loopback HTTP — separate TLS contexts, separate ports.
- Blast radius: a compromise of the monitoring frontend/service does not grant management access.
- Separate listening sockets, separate auth stores, separate audit logs, separate TLS certificates make the boundary auditable.

### OS identity (initial local operation)

- Both services run under the **same owner OS identity** for initial local desktop operation.
- Isolation is provided by: separate processes, separate ports, separate TLS certificates, separate auth stores, separate SQLite DB files.
- **Documented limitation:** Same-OS-user means a malicious local process under the same user could potentially access both services' loopback ports or the OS credential store. Stronger production isolation (distinct service accounts, OS sandboxing, separate credential store ACLs) is evaluated separately and not part of this design stage.

---

## 6. Unified frontend (single interface, two backends)

The owner sees **one** dashboard. Navigation tabs switch between monitoring (read-only, PR #25 baseline backend) and management (new service over authenticated local HTTPS). The frontend is a single-page application reusing the existing professional terminal frontend (PR #25 + dashboard-v2-professional-terminal) where practical.

### Screen inventory

| Screen | Tab | Backend | Purpose | Auth required |
|---|---|---|---|---|
| Overview | Monitoring | Monitoring (PR #25 baseline) | Read-only system snapshot | Monitoring |
| Accounts | Management | Management | Onboarding, edit, disable, archive | Management (HTTPS) |
| Account detail | Management | Management | Credential entry (write-only), permissions | Management (HTTPS) |
| Connection test | Management | Management | Authorized connection verification (offline fixture) | Management (HTTPS) |
| Module configuration | Management | Management | Per-module editable fields | Management (HTTPS) |
| Configuration history | Management | Management | Version history, rollback requests | Management (HTTPS) |
| Credential management | Management | Management | Rotate, replace, delete versioned references | Management (HTTPS) |
| Diagnostics | Management | Management | Connection diagnostics, readiness | Management (HTTPS) |
| Module controls | Management | Management | Startup/shutdown, research scheduling | Management (HTTPS) |
| Emergency protection | Management | Management | Kill/reset requests (delegated to Guardian) | Management (HTTPS) |
| Audit log | Management | Management | Configuration audit history | Management (HTTPS) |
| Settings | Management | Management | Dashboard port, management port, scopes | Management (HTTPS) |

### Unified experience design

- Single HTML shell reusing the existing terminal renderer pattern (CSP hash-admitted inline JS, no external framework).
- Management screens visually distinct (different accent color, "MANAGEMENT" banner) so the operator never confuses read-only monitoring with mutating management.
- Shared layout, account switcher, and environment indicator across both tabs.
- All management screen traffic over authenticated local HTTPS; monitoring tab over loopback HTTP (existing).

### System Launcher supervision (future, not implemented now)

The System Launcher (PR #31 / existing StartupLock / OfflineRuntime) will eventually supervise both services:
- Single launch entry point reads `OfflineSettings` plus new `management_port`.
- Acquires the OS-backed exclusive startup lock (`fcntl.flock` Linux / `msvcrt.locking` Windows) before starting either service.
- Starts monitoring service (loopback, existing port) and management service (loopback HTTPS, new port) as child processes under the launcher's OS identity.
- Readiness checks report both services; management readiness includes credential-store availability and TLS certificate validity.
- The dashboard frontend discovers both ports from launcher-provided configuration (not hardcoded).

This is **documented only** at design stage; the launcher is not modified in this workstream.

---

## 7. Management service components (design only)

| Component | Responsibility | Frozen? |
|---|---|---|
| ConfigurationService | Versioned config records, lifecycle state machine, validation, audit history | New |
| CredentialService (shared) | OS-backed credential reads/writes, opaque **versioned** credref issuance, rotation, deletion | New (shared across modules) |
| Management HTTP service | Loopback HTTPS, management auth, session-bound CSRF, strict origin validation, CORS, DNS rebinding protection, endpoint permissions | New |
| SQLite config DB | Persistence of configuration records, version history, audit log | New (separate from risk/execution ledger) |
| AccountOnboardingWizard | 9-step onboarding flow, dynamic fields, connection verification (offline fixture) | New |
| ModuleDelegates | Calls into MAM, Risk, Guardian, RulesWatcher, Notifications, SHIVA config | Delegates only |
| RollbackEngine | Idempotent rollback application, state transition validation | New |

The management service does **not** import or call into SHIVA's critical admission path. Bounded configuration access avoids remote calls, credential-store reads or configuration parsing in SHIVA's execution path.

---

## 8. Configuration lifecycle (state machine)

```
Draft → Validated → [Awaiting Approval, if required] → Approved → Applying → Applied
                                                        ↓
                                                ┌───────┴───────┐
                                                ▼               ▼
                                           Superseded   Application failed
                                                ↓               ↓
                                            (new draft)  → Application outcome unknown
```

Additional outcomes: validation failed, rejected, version conflict, restart required, reconciliation required, rollback pending, rolled back.

- Desired configuration version tracked separately from applied configuration version, both stored in SQLite config DB.
- Optimistic concurrency: every write carries `expected_version`; mismatch → version conflict.
- Idempotent application: re-applying the same version is a no-op if already applied.
- Rollback does not reverse broker executions, discard liabilities, restore obsolete risk permissions, or bypass Guardian protections. Rollback itself requires validation and authorization.
- A configuration being saved does **not** prove the authoritative module has applied it; status reporting is truthful about `applied_version` vs `desired_version`.

---

## 9. Credential management (shared, not dashboard-specific)

- Single shared `CredentialService` for all TRISHUL modules (SHIVA, BRAHMA, Notifications, MAM, etc.).
- **Versioned opaque credential identifiers** (`credref://<service>/<key>@v<version>`) without embedded sensitive account information.
- OS-backed providers: Windows Credential Manager (native `credui`/`CredRead`/`CredWrite` via ctypes) and Linux Secret Service (native D-Bus via `dbus` or socket protocol). No `keyring`, `secretstorage` or new pip dependencies installed during design.
- Credential references stored in configuration records; secrets never in config records.
- Credential entry write-only; never returned in API responses, logs, browser storage or audit records.
- No insecure plaintext fallback when OS provider is unavailable → operation fails closed.
- Replacement/rotation/deletion account for active connections and unresolved protective obligations.
- Investor-password connections marked read-only; trading credentials never mixed with investor credentials.

---

## 10. SHIVA coordination (bounded, no modification of SHIVA worktree)

Shared configuration interfaces cover:
- Account identity (`AccountIdentity` subset: broker, server, account, environment)
- Broker assignment, platform, server, terminal configuration
- **Versioned** credential references (opaque credrefs only)
- Execution permissions (`none` default; `new_risk`/`protective` only after qualification)
- Configuration version
- Symbol mappings, supported execution parameters

SHIVA reads configuration through its own existing interfaces at startup or on explicit reload — not via the dashboard frontend or management HTTP service for every execution. No remote calls, credential-store reads or configuration parsing in SHIVA's critical admission path.

Phase 7.7 acceptance (p95 ≤50 ms, p99 ≤150 ms, eligible signal admission ≥97%, zero mandatory safety violations) is preserved; no compliance claim without integrated qualification.

---

## 11. Authorization and request security

| Requirement | Mechanism |
|---|---|
| Loopback-only by default | Bind to 127.0.0.1 only; reject non-loopback |
| **Authenticated local HTTPS** for credential-bearing management operations | Local TLS certificate; practical provisioning and validation; no insecure certificate bypass |
| Independent management auth | Separate credential store/principal from monitoring; monitoring creds don't grant management |
| Explicit endpoint/operation permissions | Scope-based principal; each management endpoint requires specific scope |
| **Session-bound CSRF tokens** | CSRF token bound to management session; validated on all mutating endpoints |
| Strict origin validation | Origin/Referer checks on mutating endpoints; strict validation |
| Strict CORS | No wildcard; loopback origins only; preflight handling |
| DNS rebinding protection | Host header validation against 127.0.0.1 / localhost only |
| No secrets in URLs | Credentials only in request body; never in query strings |
| No secrets in browser storage/responses/audit | credref only; audit records reference credref IDs, not secrets |
| No direct broker order execution | Management endpoints delegate to modules; no OrderIntent submission from dashboard |
| No direct modification of authoritative risk/execution DB | Delegated writers only; dashboard never writes ExecutionReport/RiskReservation directly |

---

## 12. Diagrams (textual)

### Authorization boundaries

```
Browser
  │
  ├─ monitoring creds ───► Monitoring service (PR #25 baseline) ───► read-only modules
  │                         HTTP / 127.0.0.1:PORT_MON             (mutation → 405)
  │
  └─ management creds ───► Management service (new)
                             HTTPS / 127.0.0.1:PORT_MGMT
                               │
                               ├─► CredentialService ───► OS credential store
                               │   (versioned credrefs)
                               │
                               ├─► SQLite config DB ───► config records + audit log
                               │   (separate from risk/execution ledger)
                               │
                               └─► Module delegates ───► MAM/Risk/Guardian/...
                                        (no parallel policy)
```

### Configuration version flow

```
Owner edits → Draft record (desired_version N+1) [stored in SQLite config DB]
              │
              ▼
        Validation pass/fail
              │
              ▼
        [Approval gate, if required]
              │
              ▼
        Approved → Applying → Applied (applied_version N+1)
              │              │
              ▼              ▼
        Rollback request  Idempotent re-apply
              │
              ▼
        Rollback (validated + authorized)
```

---

## 13. Unresolved decisions

1. Exact `credref` URI scheme — versioned opaque identifiers without embedded sensitive account information (deferred to credential security design).
2. SQLite configuration database schema — file location, WAL mode, migration strategy.
3. Local HTTPS certificate provisioning — self-signed with local trust store vs CA-signed; practical validation approach; no insecure bypass.
4. Session-bound CSRF token transport mechanism (header vs cookie).
5. Same owner OS identity for initial operation — documented isolation limitations; stronger production isolation evaluated separately.
6. Exact CSP hash values for management screens — computed at implementation, not design.

---

**Next document:** `DASHBOARD_MANAGEMENT_SECURITY_AND_RECOVERY.md`.
