# Dashboard Management Security and Recovery

**Stage:** Design (read-only source inspection + derivation from existing contracts).  
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`.  
**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management`  
**Branch:** `feature/dashboard-configuration-management`

---

## 1. Threat model

**Actors:**
- **Owner** — authorized operator of the dashboard, present at the desktop.
- **Malicious local process** — any other process running under the same OS user on the desktop.
- **Network adversary** — attacker on the local network attempting to reach loopback services.
- **Compromised browser tab** — XSS or malicious extension in the dashboard's own origin.

**Assets:**
- Credential material (trading passwords, investor passwords, API keys/secrets, tokens, certificates).
- **Versioned opaque credential identifiers** (`credref://v1/<random-uuid>@v<credential-version>`) — no embedded sensitive account information.
- Configuration records (account config, module config, firm rules, execution permissions) in SQLite config DB.
- Audit history and rollback records.
- Monitoring snapshot data (read-only, non-secret but operationally sensitive).

**Trust assumptions:**
- The owner's desktop is the trust boundary. Both services bind to loopback only.
- The OS credential store is trusted as the credential root of trust; the management service mediates all access.
- The management service process and the OS credential store run under the owner's OS identity (single-owner desktop assumption).
- **Isolation limitation:** Same-OS-user operation means a malicious local process under the same user could potentially reach both loopback services. Stronger production isolation (distinct service accounts, OS sandboxing, separate credential store ACLs) is evaluated separately.

---

## 2. Threats and mitigations

| # | Threat | Asset | Mitigation |
|---|---|---|---|
| T1 | Credential stolen from config file or browser storage | Credentials | Opaque **versioned** `credref://` references only; secrets live only in OS credential store; never in config records, browser localStorage, logs, responses or audit records |
| T2 | Credential intercepted in transit to/from OS store | Credentials | Local IPC / OS API only (Credential Manager via `credui`, Secret Service via local D-Bus); no network exposure |
| T3 | Monitoring credentials used to access management | Config / credentials | Independent management authorization; monitoring principal has no management scopes |
| T4 | Cross-site request forgery on mutating endpoints | Config | **Session-bound CSRF tokens** on all state-changing management endpoints |
| T5 | DNS rebinding rebinds dashboard hostname to management port | Config | Host header validation against `127.0.0.1` / `localhost` only; loopback-only sockets |
| T6 | Non-loopback access to management service | Config | Socket bound to `127.0.0.1` only; non-loopback connections rejected |
| T7 | Secrets leaked in URLs, logs, responses, audit | Credentials | Credentials only in request bodies over HTTPS; redaction middleware; audit records store credref IDs not secrets |
| T8 | Direct broker order submission from dashboard | Execution | Management endpoints delegate to authoritative modules; dashboard never constructs or submits `OrderIntent` |
| T9 | Direct modification of risk/execution DB records | Risk / execution | Dashboard never writes `RiskReservation`, `ExecutionReport`, or similar authoritative records directly; config stored in separate SQLite DB |
| T10 | Unsafe config change while positions/reservations unresolved | Execution safety | Reject changes when accounts have unresolved execution outcomes or active protective obligations |
| T11 | Rollback restores obsolete risk permissions or credentials | Risk / credentials | Rollback undergoes validation and authorization; never restores obsolete risk permissions or **versioned** credentials |
| T12 | Interrupted update leaves config in unknown state | Config integrity | `Applying → Application outcome unknown` state; idempotent re-apply; truthful status reporting |
| T13 | Credential store locked or unavailable | Availability | Fail closed — no plaintext fallback; operation returns error; credential-dependent config cannot be applied |
| T14 | Account disabled with unresolved obligations | Safety | Disabling stops new admissions; protective actions (cancel/reduce) remain available via Guardian delegation |
| T15 | Investor-password account used for trading | Safety | Investor-password connections marked read-only; execution permissions forced to `none` |
| T16 | Credential identifier leaks account/broker details | Credentials | **Versioned opaque credref** without embedded sensitive account information |
| T17 | Insecure certificate bypass on management HTTPS | Confidentiality/integrity | Authenticated local HTTPS with practical certificate provisioning and validation; **no insecure certificate bypass** |
| T18 | Same-OS-user local process bypasses service boundaries | All services | Documented isolation limitation; stronger production isolation evaluated separately |

---

## 3. Credential protection

### Storage providers (evaluated, not installed during design)

| Platform | Provider | Mechanism | Locked/unavailable behavior |
|---|---|---|---|
| Windows | Credential Manager | `CredWrite`/`CredRead`/`CredDelete` via `credui`/`ctypes` (native) | Operation fails closed; no plaintext fallback |
| Linux desktop | Secret Service | Local D-Bus `org.freedesktop.secrets` | Operation fails closed; no plaintext fallback |
| Linux headless | Secret Service (headless-compatible impl) or fail closed | Local D-Bus or native socket | Operation fails closed; no plaintext fallback |

### Credential lifecycle boundaries

- **Entry:** Write-only input on management screens; secret travels in request body over **authenticated local HTTPS** to management service; held transiently in process memory during the request; written to OS store; never returned.
- **Retrieval:** Management service reads secret from OS store by **versioned** credref only when a module delegate needs it (e.g., connection verification); secret never leaves the management service process.
- **Rotation/replacement:** New secret written to OS store; old credref versioned (incremented); active connections using old credref version continue until handover confirmed. Rotation is **rejected** when unresolved protective obligations exist; credential retention required; no administrator override.
- **Deletion:** Credref marked revoked; config records referencing it cannot be applied until re-keyed; deletion is **rejected** if account has unresolved execution outcomes or active protective obligations; no administrator override.
- **Connection verification:** Uses secret transiently; result (success/failure, masked identity) returned; secret not returned.

### No plaintext fallback

If the OS credential provider is locked, missing, or unavailable, all credential-dependent operations fail closed. No `.env`, `credentials.json`, plaintext file, or environment-variable fallback is ever introduced.

---

## 4. Request security

### Network boundary
- Management service binds to `127.0.0.1` only. `0.0.0.0` / public interfaces never used.
- Management service uses **authenticated local HTTPS** for all credential-bearing operations.
- Monitoring service (PR #25 baseline) remains loopback-only with existing mutation rejection (405).

### Certificate provisioning and validation
- Practical local certificate provisioning: self-signed certificate trusted via local trust store, or CA-signed certificate.
- Certificate validity checked at service startup and on each management connection.
- **No insecure certificate bypass** — connections to the management service fail if the certificate is invalid, expired, or untrusted.
- Certificate fingerprints are pinned or validated against the local trust store.

### Authentication
- Separate management authentication from monitoring authentication.
- Monitoring credentials do not automatically grant management privileges.
- Management principal carries explicit scopes; each endpoint requires specific scope(s).

### Cross-origin and request integrity
- **CSRF:** Session-bound CSRF tokens required on POST/PUT/PATCH/DELETE management endpoints. Token bound to the authenticated management session.
- **CORS:** No wildcard origin; only loopback origins; strict `Allow-Origin` reflection; preflight handled.
- **DNS rebinding:** `Host` header validated against `127.0.0.1` and `localhost`; requests with other hosts rejected.
- **No secrets in URLs:** Credentials only in JSON request bodies over HTTPS; never query parameters.

### Redaction
- All management API responses redact credential fields; credref placeholders only.
- Logs never contain secrets or credref-resolved values.
- Audit records store credref IDs (without sensitive embedded info), action, principal, timestamp, version — never secret material.

---

## 5. Account isolation

- Each configuration record is keyed by internal account identity (immutable UUID) plus operator-facing globally unique alias.
- Management endpoints accept `account` scope; an operation on account A requires a principal authorized for account A (or wildcard `*` with administrator-restricted scope).
- Cross-account reads/writes rejected at the management service layer before reaching module delegates.
- Account disabling sets `enabled=false`; unresolved reservations, positions, liabilities and protective obligations are preserved (read-only access to historical state remains).
- Account archival is soft-delete: historical records retained; no deletion of execution evidence.

---

## 6. Version conflicts and concurrency

- Every configuration record carries `desired_version` (monotonically increasing per account/module), stored in SQLite config DB.
- Writes carry `expected_version`; mismatch → `version conflict` outcome, HTTP 409.
- Optimistic concurrency: concurrent edits to the same record serialize via version check; the loser must re-base on the latest version.
- `applied_version` tracked separately from `desired_version`; a save does not imply application.

---

## 7. Interrupted updates and recovery

| State | Meaning | Recovery |
|---|---|---|
| Draft | Edit in progress, not validated | Discard or resume edit |
| Validated | Passed validation | Submit for approval/apply |
| Approved | Authorized for application | Apply or schedule |
| Applying | Application in progress | Crash recovery: on restart, reconcile `applying` records → `Application outcome unknown` |
| Applied | Authoritative module confirmed | Normal |
| Application failed | Module rejected application | Record error; operator re-edits |
| Application outcome unknown | Crash during apply | Idempotent re-apply or manual reconciliation; never silently mark applied |
| Rollback pending | Rollback approved, not yet executed | Complete rollback or cancel |
| Rolled back | Previous version restored | Audit recorded |

- Idempotent application: re-applying version N when version N is already applied is a no-op.
- Recovery never silently restores unsafe policies or obsolete credentials.
- Truthful status: dashboards report `desired_version` vs `applied_version`; unknown outcomes are surfaced, not hidden.

---

## 8. Rollback safety rules

Rollback:
- Must not reverse actual broker executions (`ExecutionReport` records are immutable).
- Must not discard liabilities or reservations.
- Must not restore obsolete risk permissions (drawdown limits, risk ceilings older than current Guardian policy).
- Must not bypass current Guardian protections (`GuardianState.mode`, kill latch).
- Must not restore obsolete or revoked credential versions.
- Requires validation and authorization equivalent to the original change.
- Is itself versioned and audited.

---

## 9. Preservation of unresolved execution and protection

- Account disable: `enabled=false`; stops new admissions (`new_risk` permissions inactive); protective actions (`cancel`/`reduce`) remain available through Guardian delegation.
- Account removal/archive: soft-delete only; historical records, reservations, liabilities, protective obligations retained indefinitely.
- Credential deletion/rotation: blocked while unresolved protective obligations exist, unless authorized override recorded in audit.
- Emergency protection requests (kill/reset) delegate to Guardian; dashboard never implements protective logic directly.

---

## 10. Security requirements summary (traceable)

| ID | Requirement |
|---|---|
| S-1 | Management service loopback-only (`127.0.0.1`) |
| S-2 | Independent management authorization; monitoring creds ≠ management |
| S-3 | **Session-bound CSRF tokens** on all mutating management endpoints |
| S-4 | Strict CORS; no wildcard origins |
| S-5 | DNS rebinding protection via Host header validation |
| S-6 | No secrets in URLs, browser storage, logs, responses or audit records |
| S-7 | Opaque **versioned** `credref://` references in config records; secrets only in OS store; no embedded sensitive account info |
| S-8 | Credential entry write-only; never returned |
| S-9 | No plaintext fallback when OS credential provider unavailable |
| S-10 | Management delegates to authoritative modules; no parallel risk/execution engine |
| S-11 | No dashboard-to-broker order submission |
| S-12 | No direct modification of authoritative risk/execution DB records; config in separate SQLite DB |
| S-13 | Reject unsafe changes with unresolved execution outcomes or active protective obligations |
| S-14 | Rollback requires validation and authorization; never restores obsolete risk/credentials |
| S-15 | Investor-password connections read-only; new accounts execution disabled |
| S-16 | Idempotent application; truthful `desired_version`/`applied_version` reporting |
| S-17 | Account isolation by account-scoped principal |
| S-18 | Monitoring mutation rejection preserved (405); monitoring service unmodified |
| S-19 | **Authenticated local HTTPS** for credential-bearing management operations |
| S-20 | **No insecure certificate bypass** — invalid/expired/untrusted certificates fail the connection |
| S-21 | **Versioned** opaque credential identifiers without embedded sensitive account information |
| S-22 | **Separate SQLite configuration database**, not the active risk or execution ledger |
| S-23 | **Globally unique** account aliases within one installation; immutable internal account identities |
| S-24 | Same owner OS identity for initial local operation; documented isolation limitations; stronger production isolation evaluated separately |

---

**Unresolved decisions:**
1. Exact CSRF token transport (header vs cookie) — implementation detail.
2. OS identity for management service process (same owner user vs distinct service account) — desktop deployment assumption; stronger isolation evaluated separately.
3. Local HTTPS certificate provisioning approach — self-signed with local trust store vs CA-signed; no insecure bypass.
