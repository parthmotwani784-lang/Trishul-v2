# BRAHMA Configuration Field Inventory — B6

> Historical B6 record. The current independent review, corrections and remaining gates are in [BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md](BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md). Earlier blanket PASS/completion claims are superseded by that review and its final qualification evidence.


**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

This document inventories BRAHMA's configuration fields, distinguishing **editable
configuration** (operator-set, validated at load) from **observed runtime state**
(read-only, produced by BRAHMA). No credential store is created; credentials are
references only, compatible with shared credentials/configuration management.
No real credential resolution or native credential-store mutation during B1–B6.

All fields are typed, validated, and bounded. No unrestricted
`provider_options` dictionary (B-D09). No universal timing thresholds are
invented; defaults shown are placeholders requiring owner approval.

---

## 1. Editable configuration — `BRAHMACfg`

`src/trishul/brahma/config.py` — frozen dataclass, validated in `__post_init__`.

### Provider selection

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `provider` | `str` | validated against `Source` taxonomy (`dukascopy`/`histdata`/`mt5`/`synthetic`) at conversion time | Feed provider |
| `feed_id` | `str` | identifier regex `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$` | Unique feed name per provider |

### Connection target and credential references

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `connection_target` | `str` | configuration reference only; no real terminal in offline | Provider connection endpoint/address |
| `credential_ref` | `Identifier` | opaque reference; never stored, resolved, or mutated by BRAHMA | Reference to shared credential store; NOT a credential |

B-D09: no provider passwords, API keys, or secrets in configuration, source,
logs, URLs, fixtures, or evidence. `credential_ref` is a reference only,
resolved by shared credential management outside BRAHMA.

### Account and session references

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `account_id` | `str` | references `AccountIdentity.account_id` (read-only binding) | Account binding; BRAHMA never allocates or reserves |
| `session_id` | `str | None` | references `SessionIdentity.session_id` where applicable | Session binding |
| `environment` | `str` | restricted to `"offline"` or `"demo"`; `"live"` raises `ValueError` (B-D09) | Deployment environment |

### Symbol subscriptions and mappings

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `subscriptions` | `tuple[SymbolMappingConfig, ...]` | bounded by `max_subscription_count`; each source symbol must map to exactly one canonical instrument | Configured subscriptions |
| `max_subscription_count` | `int` | `> 0`, bounded | Upper bound on subscriptions per feed |

### Instrument mappings

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `symbol_mappings` | `tuple[SymbolMappingConfig, ...]` | each must resolve via `resolve_symbol` (exactly one match) | Provider-scoped symbol mappings |

`SymbolMappingConfig`:
| Field | Type | Description |
|-------|------|-------------|
| `provider` | `str` | Provider name |
| `source_symbol` | `str` | Provider-local symbol |
| `canonical_instrument` | `str` | Canonical instrument (must resolve to an `InstrumentSpec`) |
| `config_version` | `Identifier` | Configuration/mapping version |

### Tick/bar subscription mode

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `tick_mode` | `Literal["tick","bar"]` | — | Default subscription mode |
| `bar_period` | `Literal["M1","M5","M15","M30","H1","H4","D1"]` | must be in `PERIOD_MINUTES` from `calendar.py` | Bar period when mode == "bar" |
| `bar_basis` | `Literal["bid","ask"]` | — | Price basis for bars |

### Freshness settings

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `freshness_seconds` | `int` | `> 0`, per feed/instrument; no universal default | Freshness TTL (placeholder pending owner approval) |
| `clock_tolerance_seconds` | `int` | `>= 0` | Tolerance for future-timestamp rejection |

B-D10: no universal freshness defaults. Per-feed/per-instrument configured
policies only. Missing policy → `"unknown"` freshness, never fabricated.

### Gap handling

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `gap_handling` | `Literal["degrade","block"]` | `"ignore"` excluded (B-D08) | Action on source sequence discontinuity |
| `dedup_window_seconds` | `int` | `> 0`, bounded | Duplicate-identity TTL window |

### Reconnect limits

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `max_retries` | `int` | `>= 0`, bounded | Max reconnect attempts |
| `max_backoff_seconds` | `int` | `> 0`, bounded | Max backoff duration |
| `backoff_base_seconds` | `int` | `> 0`, bounded | Initial backoff duration |

### Queue capacities

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `max_queue_size` | `int` | `> 0` | Per-feed queue bound |
| `max_scopes` | `int` | `> 0`, bounded [1,1024] | Max concurrent feed scopes |

### Overflow handling

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `overflow_policy` | `Literal["drop_oldest","backpressure","block"]` | — | Per-feed overflow behavior |

### Notification routing

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `notification_category` | `NotificationCategory` | read-only reuse of existing taxonomy | Category for BRAHMA feed-health events |
| `notification_priority` | `NotificationPriority` | read-only reuse of existing taxonomy | Priority for readiness events |
| `notification_enabled` | `bool` | — | Whether BRAHMA emits notification events |

### Health and diagnostic settings

| Field | Type | Constraint | Description |
|-------|------|------------|-------------|
| `health_publish_interval_seconds` | `int` | `> 0`, bounded | Interval for publishing feed health |
| `diagnostics_enabled` | `bool` | — | Whether diagnostic detail is included in `FeedHealth` |

### Configuration version

| Field | Type | Description |
|-------|------|-------------|
| `config_version` | `Identifier \| None` | Applicable configuration/mapping version bound to each scope |

---

## 2. Observed runtime state — `RuntimeState` / `FeedHealth`

Produced by BRAHMA at runtime; read-only; never operator-editable.

`src/trishul/brahma/state.py` `FeedHealth` (frozen dataclass):

| Field | Type | Description |
|-------|------|-------------|
| `scope_key` | `ScopeKey` | Full scope binding (12 dimensions) |
| `state` | `Literal["healthy","degraded","failed","unknown","unsupported"]` | Feed state machine state |
| `freshness` | `Freshness` (`"fresh"\|"stale"\|"unknown"`) | Evidence freshness |
| `sequence_status` | `Literal["continuous","gap","unsupported","unknown"]` | Sequence integrity |
| `clock_status` | `Literal["healthy","skewed","backward","future","untrusted"]` | Source-clock health |
| `connection_epoch` | `int` | Current connection/session epoch |
| `last_valid_at` | `UtcTime \| None` | Last valid observation timestamp |
| `fresh_until` | `UtcTime \| None` | Freshness expiry |
| `received_at` | `UtcTime` | Local receipt time of evidence record |
| `gap_evidence` | `str \| None` | Unresolved gap evidence (persists until resync) |
| `clock_anomaly` | `bool` | Whether a clock anomaly was detected |
| `unsupported_reason` | `str \| None` | Reason when sequence unsupported |

`ScopeKey` (12 binding dimensions):
`provider`, `feed_id`, `account_id`, `session_id`, `runtime_instance`,
`connection_epoch`, `subscription_id`, `canonical_instrument`, `source_symbol`,
`data_type`, `timeframe`, `price_basis`, `config_version`.

`AggregateHealth` (derived, cannot conceal unhealthy scopes):
`overall`, `scope_count`, `healthy_count`, `degraded_count`, `failed_count`,
`unknown_count`, `unsupported_count`, `unhealthy_scopes`.

---

## 3. Configuration vs state separation

| | Editable (`BRAHMACfg`) | Observed (`FeedHealth`/`AggregateHealth`) |
|---|---|---|
| Set by | Operator / config management | BRAHMA at runtime |
| Validated at | Load time (`__post_init__`, `ResourceTracker`) | Never (produced evidence) |
| Stored by | Shared config management (not BRAHMA) | BRAHMA memory only, bounded |
| Credential handling | `credential_ref` reference only | Never contains credentials |
| Example | `freshness_seconds = 60` | `freshness = "stale"`, `fresh_until = ...` |
| Mutable after load? | No (frozen dataclass) | No (frozen dataclass) |

---

## 4. No BRAHMA credential store

BRAHMA does not create, read, or store credentials. `credential_ref` is an
opaque identifier resolved by shared credentials/config management outside
BRAHMA. This preserves compatibility with shared credential management and
satisfies the "no real credentials" restriction (B-D09).

`connection_target` and `terminal_reference` are configuration references only;
no `MetaTrader5` import, no real terminal in offline qualification.

---

## 5. Dashboard compatibility

BRAHMA exposes a `SnapshotSource`-compatible feed-readiness module view via
`src/trishul/brahma/integration.py` `feed_health_module_view()` (dict-shaped,
not a full `DashboardSnapshot`). The Dashboard workstream
(`feature/dashboard-backend` at `add6756`) is not modified. BRAHMA only
conforms to its read-only contract.

---

## 6. Safety invariants (configuration)

1. No BRAHMA credential store — `credential_ref` is a reference only.
2. No universal timing thresholds — all `*_seconds`/`*_retries` fields are
   config-validated; defaults are proposals requiring owner approval.
3. `"live"` environment excluded for BRAHMA qualification — offline/demo only
   (`__post_init__` raises `ValueError`).
4. All collections bounded (`max_subscription_count`, `max_queue_size`,
   `max_scopes`, `max_dedup_entries`, `max_queue_entries`).
5. Editable config and observed state are distinct types; state is never
   operator-editable.

---

## 7. Open decisions (owner input)

| Decision | Status |
|----------|--------|
| Default values for all `*_seconds`, `max_retries`, `max_backoff`, `max_queue_size`, `max_scopes` | Placeholders pending owner approval |
| `gap_handling` default | `"degrade"` (fail-closed); `"ignore"` excluded |
| `overflow_policy` default per feed | `"drop_oldest"` (truthful overflow evidence) |
| Whether `credential_ref` must reference an existing shared credential at load time | Deferred (validation vs deferred resolution) |
| `max_observation_size` default | Placeholder pending owner approval |

No existing files modified. `docs/PROJECT_STATUS.md` not modified by this document.
