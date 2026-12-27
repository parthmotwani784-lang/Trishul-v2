# Dashboard Management Field Inventory

**Stage:** Design (read-only source inspection + derivation from existing contracts).  
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`.  
**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management`  
**Branch:** `feature/dashboard-configuration-management`

This inventory derives every configurable setting from actual source contracts, validators and supported operational interfaces. Every field is classified and traced to its source contract. No field is invented. Nothing in this document modifies existing modules.

---

## Classification taxonomy

| Class | Meaning | Editable by owner? |
|---|---|---|
| Owner-editable | Value the operator may set through the dashboard | Yes |
| Administrator-restricted | Sensitive or safety-affecting; requires elevated authorization | Yes, with management auth |
| Secret | Credential material; never returned in responses | Write-only via credential service |
| Immutable identity | Internal account identity set at onboarding; changed only via re-onboarding | No (replace account) |
| Derived value | Computed from other fields or runtime evidence | No |
| Runtime observation | Observed state from authoritative module | No (read-only) |
| Internal system state | Managed by the system; not operator-facing | No |
| Unsupported / deferred | Not supported by existing module contracts | No |

**Rule:** No Pydantic field is automatically exposed as editable. Calculated drawdown, reservations, liabilities, execution evidence, Guardian clearance and other authoritative runtime state are explicitly excluded from editing.

**Account identity rules:**
- Account aliases are **globally unique within one installation** and are the operator-facing handle.
- Internal account identities are immutable; changing broker/server/account requires creating a new account record, not editing in place.

---

## 1. Account configuration (onboarding and lifecycle)

Derived from `src/trishul/contracts/identity.py` (`AccountIdentity`, `SessionIdentity`), `src/trishul/contracts/accounts.py` (`AccountProfile`, `AccountGrant`), `src/trishul/contracts/firm.py` (`FirmBinding`, `FirmRule`), `src/trishul/contracts/types.py` (`Environment`).

| # | Setting | Source contract | Type | Required? | Conditional | Default | Sensitive | Class | Writer | Applies | Restart? | Safety restrictions |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | Account alias | Dashboard display convention (not a broker identifier) | string, non-empty | Yes | — | — | No | Owner-editable | Dashboard management | Config record | No | **Globally unique** within installation; never a native account identifier |
| A2 | Internal account identity | Dashboard management (immutable internal key) | UUID | Yes (system-assigned) | — | system-generated | No | Immutable identity | Management service | Config + MAM registry | No | Never exposed to broker; immutable after creation |
| A3 | Account number | `AccountIdentity.account_id` | Identifier pattern | Yes | — | — | No | Immutable identity | MAM / onboarding | Config + MAM registry | No | Must be unique per broker+server |
| A4 | Login ID | `AccountIdentity` (broker login) | string | Yes | — | — | No | Immutable identity | MAM / onboarding | Config + MAM registry | No | Must match broker records |
| A5 | Broker | `AccountIdentity.broker_id` | Identifier | Yes | — | — | No | Immutable identity | Onboarding | Config + MAM registry | No | From supported broker list |
| A6 | Platform | `AccountIdentity` / platform topology | Literal (mt5, nt8, simulated) | Yes | — | simulated | No | Owner-editable | Onboarding | Config | Yes | Platform must be installed/verified |
| A7 | Server | `AccountIdentity.server_id` | Identifier | Yes | — | — | No | Owner-editable | Onboarding | Config | No | Must be valid for broker |
| A8 | Trading password | Credential service (opaque versioned credref) | credref | Yes (unless investor-only) | Auth method = password | — | Yes | Secret | Credential service | Opaque ref in config | No | Write-only; never returned; versioned credref |
| A9 | Investor password | Credential service (opaque versioned credref) | credref | Optional | Read-only connection requested | — | Yes | Secret | Credential service | Opaque ref in config | No | Write-only; connection marked read-only |
| A10 | API key | Credential service (opaque versioned credref) | credref | Optional | Auth method = api_key | — | Yes | Secret | Credential service | Opaque ref in config | No | Write-only |
| A11 | API secret | Credential service (opaque versioned credref) | credref | Optional | Auth method = api_key | — | Yes | Secret | Credential service | Opaque ref in config | No | Write-only |
| A12 | Access token | Credential service (opaque versioned credref) | credref | Optional | Auth method = oauth/bearer | — | Yes | Secret | Credential service | Opaque ref in config | No | Write-only |
| A13 | Certificate | Credential service (opaque versioned credref) | credref | Optional | Auth method = certificate | — | Yes | Secret | Credential service | Opaque ref in config | No | Write-only |
| A14 | Authentication method | Dashboard field registry | Literal (password, api_key, oauth, certificate, investor_readonly) | Yes | — | password | No | Owner-editable | Onboarding | Config | No | Determines dynamic fields |
| A15 | Terminal executable path | Dashboard field registry | file path | Optional | Platform requires local terminal | — | No | Owner-editable | Onboarding | Config | No | Path must exist at validation |
| A16 | Environment | `types.Environment` | Literal (offline, demo, live) | Yes | — | offline | No | Owner-editable | Onboarding | Config | Yes | Demo/live explicitly distinguished; live not authorized |
| A17 | Account classification | Dashboard field registry | Literal (evaluation, funded, personal) | Yes | — | evaluation | No | Owner-editable | Onboarding | Config | No | Prop firm rules may restrict |
| A18 | Prop firm | `FirmScope.firm_id` | Identifier | Optional | Classification = evaluation/funded | — | No | Owner-editable | Onboarding | Config + FirmBinding | No | Must match verified firm scope |
| A19 | Firm program | `FirmScope.program_id` | Identifier | Optional | Prop firm set | — | No | Owner-editable | Onboarding | Config + FirmBinding | No | |
| A20 | Firm phase | `FirmScope.phase_id` | Identifier | Optional | Prop firm set | — | No | Owner-editable | Onboarding | Config + FirmBinding | No | |
| A21 | Account currency | `AccountProfile.currency` / `types.Currency` | ISO 4217 (3 uppercase) | Yes | — | USD | No | Owner-editable | Onboarding | Config + MAM registry | Yes | Must match broker account currency |
| A22 | Account group | Dashboard field registry | string | Optional | — | — | No | Owner-editable | Onboarding | Config | No | Operator grouping only |
| A23 | Execution permissions | Dashboard field registry | set of Literal (new_risk, protective, none) | Yes | — | none | No | Owner-editable | Onboarding | Config | No | New accounts default to execution disabled (none) |
| A24 | Firm-rule configuration | `FirmRule` | rule configuration | Optional | Prop firm account | — | No | Owner-editable | Firm Intelligence / config | Config | No | Must be a verified rule revision |
| A25 | Rule management mode | `ruleswatcher.Mode` | Literal (manual, automatic, hybrid) | Optional | Firm rules configured | manual | No | Owner-editable | RulesWatcher | Config | No | Automatic requires verified rule source |
| A26 | Symbol mappings | Dashboard field registry | map of string→string | Optional | — | {} | No | Owner-editable | SHIVA config | Config | No | Must not map to unsupported instruments |
| A27 | Supported order types | `OrderIntent.order_type` | set of Literal (market, limit) | Yes | — | {market} | No | Owner-editable | SHIVA config | Config | No | Limit orders require limit price validation |
| A28 | Execution parameters | `RiskRequest.sizing` + `FirmRule` limits | structured | Optional | — | module defaults | No | Owner-editable | SHIVA / Risk Authority | Config | No | Below-minimum rejection applies |

**Account lifecycle rule:** Disabling an account sets `enabled=false` (derived from `AccountProfile.enabled`) but preserves unresolved reservations, positions, liabilities and protective obligations. Removal is archival only — historical records retained; no deletion of execution evidence.

---

## 2. Module configuration inventory

### 2.1 Multi-Account Manager (MAM)

Derived from `src/trishul/contracts/accounts.py` (`AccountProfile`, `AccountGrant`, `SessionLease`).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Account enabled | `AccountProfile.enabled` | bool | Yes | false | No | Owner-editable | MAM | No | Disabling stops new admissions; protective actions still allowed |
| Account grants | `AccountProfile.grants` | tuple of (strategy, instrument) | Yes | () | No | Owner-editable | MAM | No | Must be unambiguous; empty not allowed when enabled |
| Account limits | `AccountProfile.account_limit` | PositiveDecimal | Yes | — | No | Owner-editable | MAM | No | Below-minimum rejection applies |
| Portfolio limits | `AccountProfile.portfolio_limit` | PositiveDecimal | Yes | — | No | Owner-editable | MAM | No | Shared budget; serialized writes |
| Risk ceiling | `AccountProfile.risk_ceiling` | PositiveDecimal | Yes | — | No | Owner-editable | Risk Authority | No | Per-account risk cap |

### 2.2 Risk Authority

Derived from `src/trishul/contracts/risk.py` (`RiskRequest`, `SizingInputs`, `BudgetConfig`), `src/trishul/contracts/firm.py` (`FirmRule`, `DrawdownLimit`, `ResetSchedule`).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Account risk ceiling | `RiskRequest.risk_ceiling` | PositiveDecimal | Yes | — | No | Owner-editable | Risk Authority | No | Fail-closed on unknown inputs |
| Daily drawdown limit | `FirmRule.daily` | DrawdownLimit | Optional | None | No | Owner-editable | Firm Intelligence | Yes | Basis/high_water/unit/threshold/equality |
| Overall drawdown limit | `FirmRule.overall` | DrawdownLimit | Optional | None | No | Owner-editable | Firm Intelligence | Yes | |
| Reset schedule | `FirmRule.reset` | ResetSchedule | Yes | UTC 00:00 | No | Owner-editable | Firm Intelligence | Yes | Timezone/DST versioned |
| Cash flows | `FirmRule.cash_flows` | Literal | Yes | neutralize | No | Owner-editable | Firm Intelligence | Yes | |
| Fees mode | `FirmRule.fees` | Literal | Yes | net | No | Owner-editable | Firm Intelligence | Yes | |

### 2.3 Account Guardian

Derived from `src/trishul/contracts/guardian.py` (`GuardianPolicy`, `GuardianState`).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Guardian policy | `GuardianPolicy` | structured | Yes | — | No | Administrator-restricted | Guardian | Yes | max_evidence_age_seconds 1–300 |
| Minimum free margin | `GuardianPolicy.minimum_free_margin` | NonnegativeDecimal | Yes | — | No | Administrator-restricted | Guardian | Yes | |
| Drawdown buffer | `GuardianPolicy.drawdown_buffer` | NonnegativeDecimal | Yes | — | No | Administrator-restricted | Guardian | Yes | |
| Protection actions | `GuardianPolicy.protection` | tuple of cancel/reduce | Yes | — | No | Administrator-restricted | Guardian | Yes | Distinct actions only |
| Guardian mode | `GuardianState.mode` | Literal | — | observed | No | Runtime observation | Guardian | No | Read-only: healthy/hold/breach/kill/recovery |
| Kill latch | `GuardianState.latch` | Digest | — | observed | No | Internal system state | Guardian | No | Persistent; not operator-editable |

### 2.4 SHIVA (execution)

Derived from `src/trishul/shiva/execution.py`, `src/trishul/contracts/execution.py` (`OrderIntent`, `ExecutionReport`).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Broker assignment | `AccountIdentity.broker_id` | Identifier | Yes | — | No | Owner-editable | SHIVA config | No | From supported broker list |
| Account-affine connection | `AccountIdentity` + `SessionIdentity` | structured | Yes | — | No | Owner-editable | SHIVA config | No | One session per account |
| Credential reference | Credential service (versioned credref) | credref | Yes | — | Yes | Secret | Credential service | No | Opaque; versioned; never returned |
| Execution permissions | Dashboard field registry | set | Yes | none | No | Owner-editable | SHIVA config | No | new_risk/protective/none |
| Symbol mappings | Dashboard field registry | map | Optional | {} | No | Owner-editable | SHIVA config | No | |
| Supported order types | `OrderIntent.order_type` | set | Yes | {market} | No | Owner-editable | SHIVA config | No | |
| Environment | `types.Environment` | Literal | Yes | offline | No | Owner-editable | SHIVA config | Yes | Demo/live explicit |

**SHIVA boundary:** SHIVA receives validated account configuration and opaque **versioned** credential references through approved interfaces. SHIVA does not depend on the dashboard frontend or management HTTP service for every execution operation. Bounded configuration access avoids remote calls, credential-store reads or configuration parsing in the critical admission path.

### 2.5 BRAHMA

Derived from `src/trishul/a24/brahma.py` (A24 workstream), `src/trishul/contracts/decision.py`.

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Calibration enabled | A24 runtime | bool | No | false | No | Administrator-restricted | BRAHMA | Yes | Disabled until calibrated (ADR A10) |
| Freshness threshold | A24 config | duration | No | module default | No | Administrator-restricted | BRAHMA | Yes | |

### 2.6 VISHNU / Research Factory

Derived from `src/trishul/contracts/decision.py` (`TradeSignal`), research factory contracts.

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Research scheduling | `OfflineSettings.research_target` | int | Optional | None | No | Owner-editable | Night Backtester | No | 1–64 jobs |
| Strategy approval gate | Strategy Registry | digest | — | observed | No | Internal | Strategy Registry | No | Read-only in dashboard |

### 2.7 RulesWatcher

Derived from `src/trishul/contracts/ruleswatcher.py` (`Source`, `SourceHealth`, `Mode`, `ChangeSet`, `WatchReview`).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Watch mode | `Mode` | Literal | Yes | manual | No | Owner-editable | RulesWatcher | No | manual/automatic/hybrid |
| Source enabled | `Source.enabled` | bool | Yes | true | No | Owner-editable | RulesWatcher | No | |
| Fresh seconds | `Source.fresh_seconds` | int (1–604800) | Yes | — | No | Owner-editable | RulesWatcher | No | |
| Budget | `Source.Budget` | structured | Yes | — | No | Owner-editable | RulesWatcher | No | attempts/extracts/tokens per day |
| Source health | `SourceHealth` | structured | — | observed | No | Runtime observation | RulesWatcher | No | hold_recommended, authorizes_new_risk=False |

### 2.8 Data Factory

Derived from `src/trishul/data_factory/` contracts.

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Storage path | OfflineSettings / filesystem | path | Yes | — | No | Owner-editable | Data Factory | Yes | Must be provisioned |
| Instrument coverage | Data Factory manifests | structured | — | observed | No | Runtime observation | Data Factory | No | Read-only coverage |

### 2.9 Night Backtester

Derived from `src/trishul/offline/research.py` (`ResearchWorker`) and `src/trishul/night_backtester/`.

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Research target | `OfflineSettings.research_target` | int (1–64) | Optional | None | No | Owner-editable | Night Backtester | No | Bounded subprocess |
| Job deadline | `OfflineSettings` / research config | duration | No | 300s | No | Owner-editable | Night Backtester | No | |

### 2.10 Prop Firm Simulator

Derived from `docs/` and frozen PR #26 reference (separate workstream, not in baseline source).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Simulator integration | Deferred | — | — | — | No | Unsupported/deferred | — | — | Separate workstream; navigation reserved only |

### 2.11 Notifications

Derived from `src/trishul/notification_system/contracts/types.py` (`NotificationCategory`, `NotificationPriority`, `DeliveryProvider`).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Notification destinations | Notification contracts | structured | Optional | — | Yes | Administrator-restricted | Notifications | No | Addresses/payloads omitted from dashboard |
| Priority thresholds | `NotificationPriority` | structured | — | module default | No | Administrator-restricted | Notifications | No | |
| Delivery providers | `DeliveryProvider` | structured | — | observed | No | Internal system state | Notifications | No | Read-only health |

### 2.12 Dashboard / Control Plane

Derived from `src/trishul/dashboard/service.py` (`DashboardService`, `Principal`), `src/trishul/offline/settings.py` (`OfflineSettings`).

| Setting | Source | Type | Required | Default | Sensitive | Class | Writer | Restart? | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Dashboard port | `OfflineSettings.dashboard_port` | int (0–65535) | Optional | None | No | Owner-editable | Dashboard | Yes | Loopback only |
| Management port | New config (SQLite config DB) | int (0–65535) | Optional | None | No | Owner-editable | Management | Yes | Loopback only, distinct from dashboard |
| Scopes | `Principal.scopes` | frozenset | Yes | — | No | Administrator-restricted | Management | No | Explicit scope grants |
| Account aliases | `Principal.account_keys` | frozenset | Yes | — | No | Administrator-restricted | Management | No | `*` is exclusive; globally unique aliases |

---

## 3. Fields explicitly excluded from editing (authoritative runtime state)

| Field | Source | Reason excluded |
|---|---|---|
| Calculated drawdown / loss | `GuardianPolicy`, `DrawdownState` | Calculated by Guardian; editing would bypass risk |
| Reservations | `RiskReservation` | Authoritative risk reservation; not operator-settable |
| Liabilities / exposure | `ExposureFeed`, `ExposureMember` | Observed runtime state |
| Execution reports | `ExecutionReport` | Observed broker execution evidence |
| Guardian mode | `GuardianState.mode` | Set by Guardian; operator may request kill/reset only via control |
| Kill latch | `GuardianState.latch` | Persistent protective state; not reversible by dashboard |
| Order intents | `OrderIntent` | Authoritative execution intent; dashboard does not submit orders |
| Account balance / equity | `AccountSnapshot` | Observed from MAM; not operator-editable |
| Strategy code hash | `StrategyIdentity.artifact_digest` | Immutable strategy identity |

---

## 4. Dynamic field rules

Fields are dynamic according to selected provider, platform and authentication method:

- **Auth method = password:** trading password field shown; investor password optional; API key/secret/token/certificate hidden
- **Auth method = api_key:** API key and secret shown; password fields hidden
- **Auth method = oauth/bearer:** access token shown; password/key fields hidden
- **Auth method = certificate:** certificate shown; password/key/token fields hidden
- **Auth method = investor_readonly:** investor password required; trading password hidden; connection marked read-only; execution permissions forced to none
- **Platform = mt5/nt8:** terminal executable path shown and required; simulated: path hidden
- **Environment = live:** not authorized in this workstream; configuration rejected
- **Classification = evaluation/funded:** prop firm/program/phase fields shown; personal: hidden

No unsupported provider capabilities are invented. Supported providers/platforms/auth methods are those present in existing contracts only.

---

## 5. Validation rules (derived from contracts)

| Rule | Source | Enforced at |
|---|---|---|
| Account ID pattern | `Identifier` (`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`) | Onboarding validation |
| Digest pattern | `Digest` (`^[a-f0-9]{64}$`) | Credential reference validation |
| Currency pattern | `Currency` (`^[A-Z]{3}$`) | Onboarding validation |
| Positive decimal | `PositiveDecimal` (>0) | Limits, quantities |
| Nonnegative decimal | `NonnegativeDecimal` (>=0) | Margins, buffers |
| Drawdown fraction ≤ 1 | `DrawdownLimit.fraction_range` | Firm rule validation |
| Effective interval positive | `FirmRule.supported_policy` | `effective_until > effective_from` |
| Daily end-of-day trailing unsupported | `FirmRule.supported_policy` | Reject unsupported high_water |
| At least one drawdown limit | `FirmRule.supported_policy` | daily or overall required |
| Guardian max evidence age 1–300s | `GuardianPolicy` | Policy validation |
| Research target 1–64 | `OfflineSettings.research_target` | Scheduling validation |
| Fresh seconds 1–604800 | `Source.fresh_seconds` | RulesWatcher validation |
| Environment offline only (this workstream) | `types.Environment` | Live/demo rejected |
| Alias global uniqueness | SQLite config DB constraint | Onboarding validation |

---

**Unresolved decisions:**

1. Exact `credref` URI scheme and reference format — versioned opaque identifiers without embedded sensitive account information; to be defined in the credential security design.
2. Whether account alias uniqueness is enforced globally or per-broker+server — this design specifies globally unique within one installation.
3. SQLite configuration database schema — file location, WAL mode, migration strategy.
