# Dashboard Management Implementation Plan

**Stage:** Design (read-only source inspection + derivation from existing contracts).  
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (PR #25 consolidated, on `main`).  
**PR #30 reference:** `add6756cf2b23f824034876c112c283a9d9a49e4` (on `feature/dashboard-backend`, child of `eb60f49`, NOT at baseline).  
**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management`  
**Branch:** `feature/dashboard-configuration-management`

This plan is for design review only. No product implementation is authorized at this stage.

Implementation is divided into independently reviewable phases DM-1 through DM-8.

---

## 1. Implementation phases (DM-1 through DM-8)

| Phase | Focus | Independently reviewable? | Key gate |
|---|---|---|---|
| **DM-1** | Shared credential contracts and providers | Yes | Credential service design approved |
| **DM-2** | Configuration persistence, versioning and lifecycle | Yes | Config lifecycle and rollback safety rules approved |
| **DM-3** | Management API and authorization | Yes | Management API/auth design approved |
| **DM-4** | Account onboarding and management screens | Yes | Onboarding wizard design approved |
| **DM-5** | Remaining module configuration screens | Yes | Module field inventory approved |
| **DM-6** | Authoritative module delegates | Yes | Module delegate interfaces confirmed safe |
| **DM-7** | Professional frontend and launcher integration | Yes | Frontend/launcher integration design approved |
| **DM-8** | Full operational qualification | Yes | Phase 7.7 integrated qualification |

---

## 2. Phase DM-1: Shared credential contracts and providers

**Goal:** Establish the shared credential service used by all TRISHUL modules, not dashboard-specific.

**Scope:**
- Define `credref://` versioned opaque identifier format (no embedded sensitive account information).
- Credential service contract: `CredentialService` interface (write, read-by-reference, rotate, replace, delete, verify).
- Windows Credential Manager provider (native `CredWrite`/`CredRead`/`CredDelete` via `ctypes`).
- Linux Secret Service provider (native D-Bus or socket protocol).
- No plaintext fallback — operation fails closed when OS provider unavailable.
- No `keyring`, `secretstorage`, `dbus` or new pip dependencies installed during design.
- Tests with mocked OS providers; synthetic fixtures only.

**Deliverables:**
- `src/trishul/contracts/credential.py` — credref type, credential metadata, authorization context, resolution result
- `src/trishul/credentials/interface.py` — `CredentialService` protocol, outcomes
- `src/trishul/credentials/providers.py` — `NativeCredentialAPI` protocol, Windows Credential Manager provider, Linux Secret Service provider contract, SyntheticCredentialProvider
- `src/trishul/credentials/synthetic.py` — `SyntheticCredentialService` implementing full lifecycle (write, replace, rotate, confirm_rotation, revoke, verify, reconcile_interrupted_rotation)
- `tests/unit/credentials/test_credential_ref.py` — credref format, opacity, equality, version distinction
- `tests/unit/credentials/test_providers.py` — synthetic provider, Windows/Linux provider contracts
- `tests/unit/credentials/test_redaction.py` — secret redaction in repr/serialization/exceptions/logs
- `tests/unit/credentials/test_rotation.py` — rotation staging, handover, revocation, interruption recovery

**Exit criteria:** Credentials can be written to and read from OS store by versioned credref; secrets never returned; fail-closed behavior verified with mocked locked provider.

---

## 3. Phase DM-2: Configuration persistence, versioning and lifecycle

**Goal:** Establish the versioned configuration record store in a separate SQLite database (not the active risk or execution ledger).

**Scope:**
- SQLite configuration database schema (config records, version history, audit entries).
- Configuration record lifecycle: Draft → Validated → [Awaiting Approval] → Approved → Applying → Applied.
- `desired_version` vs `applied_version` tracking.
- Optimistic concurrency with `expected_version`; version conflict → HTTP 409.
- Idempotent application; interrupted update recovery (`Application outcome unknown`).
- Rollback engine with safety rules (never restores obsolete risk/credentials, never reverses broker executions).
- Audit history of all configuration changes.
- Tests with synthetic fixtures only.

**Deliverables:**
- `src/trishul/contracts/config_management.py` — config record schema, 15 lifecycle states, legal transition matrix, audit entry
- `src/trishul/configuration/store.py` — `ConfigurationStore` (SQLite persistence, migrations, optimistic concurrency, application intent, rollback)
- `src/trishul/configuration/lifecycle.py` — `ConfigurationLifecycle` state machine, all transitions
- `tests/unit/configuration/test_store.py` — SQLite persistence, concurrency, recovery
- `tests/unit/configuration/test_lifecycle.py` — state transitions, approval, rollback

**Exit criteria:** Config records versioned in SQLite; lifecycle transitions enforced; rollback never restores unsafe policies or obsolete credentials.

---

## 4. Phase DM-3: Management API and authorization

**Goal:** Establish the separately authorized management HTTP service over authenticated local HTTPS.

**Scope:**
- Management HTTP service bound to `127.0.0.1` only, using authenticated local HTTPS.
- Practical certificate provisioning and validation; no insecure certificate bypass.
- Independent management authorization; monitoring credentials do not grant management.
- Session-bound CSRF tokens on all mutating endpoints.
- Strict origin validation, strict CORS (loopback only), DNS rebinding protection.
- Endpoint/operation permissions with explicit scope grants.
- No secrets in URLs, browser storage, logs, responses or audit records.
- Tests with synthetic fixtures only.

**Deliverables:**
- `src/trishul/contracts/management_auth.py` — management principal, scope definitions, endpoint permissions
- `src/trishul/dashboard_management/web.py` — management HTTP service (HTTPS, auth, CSRF, CORS, DNS rebinding)
- `src/trishul/dashboard_management/auth.py` — management principal, scope grants
- `tests/dashboard_management/test_management_auth.py` — independent auth, scope enforcement
- `tests/dashboard_management/test_unauthorized_mutations.py` — monitoring creds cannot access management
- `tests/dashboard_management/test_csrf_protection.py` — session-bound CSRF tokens
- `tests/dashboard_management/test_https_certificate.py` — certificate validation, no bypass

**Exit criteria:** Management service accessible only over local HTTPS with independent auth; monitoring creds rejected; CSRF enforced; certificate validation works.

---

## 5. Phase DM-4: Account onboarding and management screens

**Goal:** Build the 9-step account onboarding wizard and core account management screens.

**Scope:**
- Globally unique account aliases within one installation; immutable internal account identities.
- Dynamic fields based on selected platform, broker, authentication method.
- 9-step onboarding: platform/broker/account type → account identity → credentials → validation → connection verification (offline fixture) → prop firm rules → strategy compatibility → execution permissions → save (execution disabled).
- Connection testing ≠ trading authorization.
- Account lifecycle: add/edit/pause/resume/disable/archive; obligation preservation.
- New accounts default to execution disabled; investor-password connections read-only.
- Credential entry write-only; never returned.
- Tests with synthetic fixtures only.

**Deliverables:**
- `src/trishul/dashboard_management/onboarding.py` — `AccountOnboardingWizard`
- `src/trishul/dashboard_management/accounts.py` — account lifecycle
- `src/trishul/dashboard/management_fields.py` — dynamic field registry
- `src/trishul/dashboard/management_screens.py` — account onboarding and management screens
- `tests/dashboard_management/test_onboarding_wizard.py` — 9-step flow
- `tests/dashboard_management/test_account_isolation.py` — cross-account rejection
- `tests/dashboard_management/test_dynamic_config_validation.py` — field visibility by provider/platform/auth
- `tests/dashboard_management/test_failed_connection_handling.py` — offline fixture failure
- `tests/dashboard_management/test_protective_obligation_preservation.py` — disable/removal preserves obligations

**Exit criteria:** Onboarding wizard completes all 9 steps with synthetic fixtures; new accounts execution-disabled; disabling preserves obligations.

---

## 6. Phase DM-5: Remaining module configuration screens

**Goal:** Build per-module configuration screens derived from actual source contracts.

**Scope:**
- Configuration screens for all modules in the field inventory (MAM, Risk Authority, Guardian, SHIVA, RulesWatcher, Data Factory, Night Backtester, Notifications).
- Each field classified (owner-editable, administrator-restricted, secret, immutable identity, derived value, runtime observation, internal system state, unsupported/deferred).
- No Pydantic field automatically exposed as editable; calculated drawdown/reservations/liabilities/excluded.
- Configuration history, audit, rollback UI.
- Import/export of non-secret configuration.
- Tests with synthetic fixtures only.

**Deliverables:**
- `src/trishul/dashboard/management_screens.py` — extended with module configuration screens
- `src/trishul/dashboard/management_fields.py` — extended field registry
- `tests/dashboard_management/test_module_config_screens.py` — per-module field rendering
- `tests/dashboard_management/test_config_history.py` — version history, audit
- `tests/dashboard_management/test_config_export_import.py` — non-secret import/export

**Exit criteria:** All module fields traceable to source contracts; no invented configuration options.

---

## 7. Phase DM-6: Authoritative module delegates

**Goal:** Connect management operations to authoritative modules without implementing parallel policy.

**Scope:**
- Module delegates for MAM, Risk Authority, Guardian, RulesWatcher, Notifications, SHIVA config.
- Each delegate calls existing module interfaces only; no parallel risk engine, execution engine, or Guardian.
- SHIVA receives validated account configuration and versioned opaque credential references through approved interfaces.
- Bounded configuration access: no remote calls, credential-store reads or configuration parsing in SHIVA's critical admission path.
- If a module does not expose a safe management interface, classify as future integration requirement.
- Tests with synthetic fixtures only.

**Deliverables:**
- `src/trishul/dashboard_management/delegates.py` — module delegates
- `tests/dashboard_management/test_module_delegates.py` — delegation behavior
- `tests/dashboard_management/test_shiva_boundary.py` — SHIVA bounded access, no critical path impact

**Exit criteria:** All management actions delegate to authoritative modules; no parallel policy implemented.

---

## 8. Phase DM-7: Professional frontend and launcher integration

**Goal:** Integrate management screens into the unified professional terminal frontend; document launcher supervision.

**Scope:**
- Unified dashboard frontend reusing `terminal.py` rendering and `terminal_assets.py` from professional terminal branch.
- Management screens as new tabs/views in the single HTML shell.
- "MANAGEMENT" banner visually distinguishes management from monitoring tabs.
- System Launcher supervision design: single entry point, StartupLock, readiness reporting for both services.
- Launcher not modified in this workstream; supervision documented only.
- CSP hash updated for new management inline JS.

**Deliverables:**
- `src/trishul/dashboard/management_screens.py` — integrated into unified shell
- `src/trishul/dashboard/static/management.js` — management screen JS (CSP hash updated)
- `docs/` — launcher supervision design (documentation only)
- `tests/dashboard_management/test_monitoring_readonly.py` — monitoring mutations → 405 unchanged

**Exit criteria:** Single unified dashboard with monitoring and management tabs; monitoring endpoint unchanged.

---

## 9. Phase DM-8: Full operational qualification

**Goal:** Qualify the complete management workstream end-to-end.

**Scope:**
- Full behavioral test suite execution with synthetic fixtures.
- Integration test: credential service → config DB → management API → module delegates.
- Verification that monitoring APIs remain read-only.
- Verification that configuration operations do not interfere with Phase 7.7 execution latency or safety (no performance claim without integrated qualification).
- Rollback recovery under simulated crash conditions.
- Credential rotation under active connection conditions.
- Documentation of unresolved design limitations.

**Deliverables:**
- Full test suite results
- Integration test report
- Design limitations document

**Exit criteria:** All behavioral tests pass; no regression in monitoring read-only behavior; Phase 7.7 latency/safety not affected (measured, not claimed).

---

## 3. Reuse matrix (corrected baseline)

| Existing component | Location | Baseline status | Reuse decision |
|---|---|---|---|
| Dashboard models | `src/trishul/dashboard/models.py` | eb60f49 (main) | Reuse as reference; management adds separate write/config models |
| DashboardService | `src/trishul/dashboard/service.py` | eb60f49 (main) | Reuse (read-only, unchanged); monitoring untouched |
| Dashboard web server | `src/trishul/dashboard/web.py` | eb60f49 (main) | Reuse as pattern; management is separate HTTPS service |
| Dashboard terminal renderer | `src/trishul/dashboard/terminal.py` | eb60f49 (main) | Reuse + extend; management screens added |
| Dashboard adapters | `src/trishul/dashboard/adapters.py` | eb60f49 (main) | Reuse as pattern for projections |
| Dashboard synthetic source | `src/trishul/dashboard/synthetic.py` | eb60f49 (main) | Reuse as offline fixture |
| Dashboard entry point | `src/trishul/dashboard/__main__.py` | eb60f49 (main) | Management gets its own entry point |
| Terminal assets | `src/trishul/dashboard/terminal_assets.py` | feature/dashboard-v2-professional-terminal | Reuse for unified frontend |
| CachedSnapshotSource | `src/trishul/dashboard/sources/cached_source.py` | add6756 (PR #30, NOT at baseline) | Reference pattern only; not at baseline |
| CompositeSnapshotSource | `src/trishul/dashboard/sources/composite.py` | add6756 (PR #30, NOT at baseline) | Reference pattern only; not at baseline |
| Per-module source adapters | `src/trishul/dashboard/sources/*.py` | add6756 (PR #30, NOT at baseline) | Reference pattern only; not at baseline |
| AccountProfile / AccountGrant | `src/trishul/contracts/accounts.py` | eb60f49 (main) | Reuse + extend |
| AccountIdentity / SessionIdentity | `src/trishul/contracts/identity.py` | eb60f49 (main) | Reuse |
| FirmRule / FirmScope / FirmBinding | `src/trishul/contracts/firm.py` | eb60f49 (main) | Reuse |
| GuardianPolicy / GuardianState | `src/trishul/contracts/guardian.py` | eb60f49 (main) | Reuse (delegation only) |
| Source / SourceHealth / Mode | `src/trishul/contracts/ruleswatcher.py` | eb60f49 (main) | Reuse |
| RiskRequest / BudgetConfig | `src/trishul/contracts/risk.py` | eb60f49 (main) | Reuse |
| OrderIntent / ExecutionReport | `src/trishul/contracts/execution.py` | eb60f49 (main) | Reference only; never submitted from dashboard |
| OfflineSettings | `src/trishul/offline/settings.py` | eb60f49 (main) | Reuse as pattern |
| StartupLock / StartupMode | `src/trishul/offline/startup.py` | eb60f49 (main) | Reuse as pattern for launcher supervision |
| ReadinessCheck / ReadinessReport | `src/trishul/offline/readiness.py` | eb60f49 (main) | Reuse as pattern |
| Notification types | `src/trishul/notification_system/contracts/types.py` | eb60f49 (main) | Reuse |
| SHIVA execution | `src/trishul/shiva/execution.py` | feature/shiva-broker-integration | Reference only; not modified |

**Not reused (no equivalent exists):** shared credential service, versioned credref identifiers, SQLite configuration database, config version store, management HTTP service, config lifecycle state machine, rollback engine, onboarding wizard.

---

## 4. Proposed file inventory (new worktree only)

### Credential service (DM-1)

| File | Purpose |
|---|---|
| `src/trishul/contracts/credential.py` | Credential ref type (versioned credref), credential service interface |
| `src/trishul/dashboard_management/credential_service.py` | `CredentialService`: OS-backed reads/writes, versioned credref issuance, rotation, deletion |
| `src/trishul/dashboard_management/credential_providers.py` | Windows Credential Manager (ctypes) + Linux Secret Service providers |

### Configuration persistence and lifecycle (DM-2)

| File | Purpose |
|---|---|
| `src/trishul/contracts/config_management.py` | Config record schema, lifecycle states, versioned credref type, audit entry |
| `src/trishul/dashboard_management/store.py` | `ConfigStore`: SQLite persistence (separate from risk/execution ledger) |
| `src/trishul/dashboard_management/lifecycle.py` | State machine: Draft → Validated → Approved → Applying → Applied |
| `src/trishul/dashboard_management/validation.py` | Config validation derived from module contracts; fail-closed rules |
| `src/trishul/dashboard_management/rollback.py` | `RollbackEngine`: idempotent rollback, safety rules |

### Management API and authorization (DM-3)

| File | Purpose |
|---|---|
| `src/trishul/contracts/management_auth.py` | Management principal, scope definitions, endpoint permissions |
| `src/trishul/dashboard_management/web.py` | Management HTTPS service: auth, session-bound CSRF, CORS, DNS rebinding |
| `src/trishul/dashboard_management/auth.py` | Management principal, scope grants, independent from monitoring auth |

### Account onboarding and management screens (DM-4)

| File | Purpose |
|---|---|
| `src/trishul/dashboard_management/onboarding.py` | `AccountOnboardingWizard`: 9-step flow |
| `src/trishul/dashboard_management/accounts.py` | Account lifecycle: add/edit/pause/resume/disable/archive |
| `src/trishul/dashboard/management_fields.py` | Dynamic field registry: fields shown/hidden by provider/platform/auth |
| `src/trishul/dashboard/management_screens.py` | Account onboarding and management screens |

### Remaining module configuration screens (DM-5)

| File | Purpose |
|---|---|
| `src/trishul/dashboard/management_screens.py` | Extended with module configuration screens |
| `src/trishul/dashboard/management_fields.py` | Extended field registry |

### Authoritative module delegates (DM-6)

| File | Purpose |
|---|---|
| `src/trishul/dashboard_management/delegates.py` | Module delegates: MAM/Risk/Guardian/SHIVA/RulesWatcher/Notifications |

### Professional frontend and launcher integration (DM-7)

| File | Purpose |
|---|---|
| `src/trishul/dashboard/management_screens.py` | Integrated into unified shell |
| `src/trishul/dashboard/static/management.js` | Management screen JS (CSP hash updated) |

### Tests (synthetic fixtures only, all phases)

| File | Purpose |
|---|---|
| `tests/dashboard_management/test_credential_contracts.py` | Credref format, opacity |
| `tests/dashboard_management/test_credential_providers.py` | Mocked provider behavior |
| `tests/dashboard_management/test_credential_redaction.py` | Credentials never in responses/logs/audit |
| `tests/dashboard_management/test_secure_persistence.py` | OS-backed store behavior (mocked provider) |
| `tests/dashboard_management/test_config_store.py` | SQLite persistence |
| `tests/dashboard_management/test_config_lifecycle.py` | State transitions |
| `tests/dashboard_management/test_version_conflicts.py` | Optimistic concurrency, 409 |
| `tests/dashboard_management/test_interrupted_updates.py` | Crash recovery |
| `tests/dashboard_management/test_restart_recovery.py` | Reconciliation of applying records |
| `tests/dashboard_management/test_rollback_safety.py` | Rollback safety rules |
| `tests/dashboard_management/test_management_auth.py` | Independent auth, scope enforcement |
| `tests/dashboard_management/test_unauthorized_mutations.py` | Monitoring creds cannot access management |
| `tests/dashboard_management/test_csrf_protection.py` | Session-bound CSRF tokens |
| `tests/dashboard_management/test_https_certificate.py` | Certificate validation, no bypass |
| `tests/dashboard_management/test_onboarding_wizard.py` | 9-step flow |
| `tests/dashboard_management/test_account_isolation.py` | Cross-account operations rejected |
| `tests/dashboard_management/test_dynamic_config_validation.py` | Field visibility by provider/platform/auth |
| `tests/dashboard_management/test_failed_connection_handling.py` | Offline fixture: connection failure |
| `tests/dashboard_management/test_protective_obligation_preservation.py` | Disable/removal preserves obligations |
| `tests/dashboard_management/test_module_config_screens.py` | Per-module field rendering |
| `tests/dashboard_management/test_config_history.py` | Version history, audit |
| `tests/dashboard_management/test_config_export_import.py` | Non-secret import/export |
| `tests/dashboard_management/test_module_delegates.py` | Delegation behavior |
| `tests/dashboard_management/test_shiva_boundary.py` | SHIVA bounded access |
| `tests/dashboard_management/test_monitoring_readonly.py` | Monitoring mutation verbs → 405 unchanged |

---

## 5. Dependency gates

| Gate | Condition | Blocks |
|---|---|---|
| G1 | Design review approval (all 5 documents) | All implementation (DM-1 through DM-8) |
| G2 | DM-1 credential service design approved (no plaintext fallback, OS-backed, versioned credref) | DM-4 credential-dependent screens |
| G3 | DM-2 config lifecycle and rollback safety rules approved | DM-2 apply/rollback paths, DM-5 config history |
| G4 | DM-3 management API/auth design approved (HTTPS, session-bound CSRF, independent auth) | DM-4 onward (all management API calls) |
| G5 | DM-4 onboarding wizard design approved | DM-5 module screens |
| G6 | DM-6 module delegate interfaces confirmed safe (no parallel policy) | DM-6 management control endpoints |
| G7 | DM-7 frontend/launcher integration design approved | DM-7 implementation |
| G8 | Phase 7.7 integrated qualification (p95 ≤50 ms, p99 ≤150 ms, ≥97% admission, zero safety violations) | Any claim of performance compliance |

No dependency installation during design. `keyring`, `secretstorage`, `dbus` are not installed; native OS APIs evaluated via ctypes/socket patterns only.

---

## 6. Behavioral test matrix (by phase)

| Phase | Test | Scenario | Expected outcome |
|---|---|---|---|
| DM-1 | Credential redaction | Management API response after credential write | Secret absent; versioned credref present |
| DM-1 | Credential redaction | Log output after credential rotation | No secret material |
| DM-1 | Secure persistence | OS provider locked | Operation fails closed; no plaintext fallback |
| DM-2 | Config versioning | Write with stale expected_version | 409 version conflict |
| DM-2 | Interrupted update | Crash during Applying state | Application outcome unknown; idempotent re-apply |
| DM-2 | Rollback safety | Rollback of obsolete risk permission | Blocked; validation required |
| DM-3 | Unauthorized mutation | Monitoring creds call management endpoint | Rejected; independent auth |
| DM-3 | CSRF protection | Mutating endpoint without session-bound token | Rejected |
| DM-3 | HTTPS certificate | Invalid/expired certificate | Connection fails; no bypass |
| DM-4 | Onboarding wizard | 9-step flow with synthetic fixtures | Account saved, execution disabled |
| DM-4 | Account isolation | Principal for account A writes account B config | Rejected; 403 |
| DM-4 | Failed connection | Offline fixture: broker unreachable | Failure reported; trading not enabled |
| DM-4 | Protective obligation | Account disable with unresolved reservation | Disable succeeds; reservation preserved |
| DM-5 | Dynamic config | Auth method = investor_readonly | Investor password required; execution = none |
| DM-6 | Module delegate | MAM enable/disable call | Delegates to MAM; no parallel policy |
| DM-7 | Monitoring read-only | POST/PUT/PATCH/DELETE on monitoring endpoint | 405 unchanged |
| DM-8 | Full suite | All behavioral tests with synthetic fixtures | All pass; no monitoring regression |

---

## 7. Existing vs independently implementable vs gated

| Item | Status |
|---|---|
| Monitoring dashboard (PR #25 baseline at eb60f49) | Existing — unchanged, read-only |
| PR #30 sources (add6756, feature/dashboard-backend) | Reference only — NOT at baseline, not modified |
| Professional terminal branch | Reference only — terminal_assets.py reused for unified frontend |
| Account/contract types | Existing — reused as reference |
| Shared credential service (DM-1) | Independently implementable (new) |
| Config store + lifecycle + rollback (DM-2) | Independently implementable (new) |
| Management API + authorization (DM-3) | Independently implementable (new) |
| Account onboarding + management screens (DM-4) | Independently implementable (new) |
| Module configuration screens (DM-5) | Independently implementable (new) |
| Module delegates (DM-6) | Independently implementable (new) |
| Professional frontend + launcher integration (DM-7) | Independently implementable (new UI; launcher documented only) |
| Full operational qualification (DM-8) | Gated — requires integrated test execution |
| SHIVA critical admission integration | Gated — SHIVA not modified; bounded access defined only |
| System Launcher supervision | Gated — launcher not modified; design documented only |
| Live/demo broker connectivity | Not authorized |
| Prop Firm Simulator config | Gated — separate workstream |
| Phase 7.7 performance claim | Gated — integrated qualification required |

---

## 8. Unresolved decisions

1. Exact `credref` URI scheme — versioned opaque identifiers without embedded sensitive account information.
2. SQLite configuration database schema — file location, WAL mode, migration strategy.
3. Local HTTPS certificate provisioning — self-signed with local trust store vs CA-signed; no insecure bypass.
4. Session-bound CSRF token transport (header vs cookie).
5. Same owner OS identity for initial local operation — documented isolation limitations; stronger production isolation evaluated separately.
6. Exact CSP hash values for management screens — computed at implementation, not design.

---

**Deliverables complete:**

1. `DASHBOARD_MANAGEMENT_CAPABILITY_AUDIT.md` — corrected baseline distinction (existing main / PR #30-only / professional branch / newly proposed)
2. `DASHBOARD_MANAGEMENT_FIELD_INVENTORY.md` — module-by-module field inventory with versioned credref, globally unique aliases, SQLite config DB
3. `DASHBOARD_MANAGEMENT_ARCHITECTURE.md` — unified frontend, separate services, authenticated local HTTPS, session-bound CSRF, same OS identity with documented limitations
4. `DASHBOARD_MANAGEMENT_SECURITY_AND_RECOVERY.md` — threat model, versioned credential protection, HTTPS with no bypass, rollback safety
5. `DASHBOARD_MANAGEMENT_IMPLEMENTATION_PLAN.md` — DM-1 through DM-8 phases, reuse matrix, file inventory, test matrix, dependency gates

All five documents are in `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management/` on branch `feature/dashboard-configuration-management`, baselined at `eb60f493d304a03419e8dfd3364adc8162a50f59`. No product code was written; no frozen workstreams were modified; no dependencies were installed.

Stop at the design review gate for owner review.
