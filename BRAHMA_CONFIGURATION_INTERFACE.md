# BRAHMA Configuration Interface — B9

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

## 1. Scope

Proposes BRAHMA's configuration field inventory, distinguishing **editable configuration** (operator-set, validated at load) from **observed runtime state** (read-only, produced by BRAHMA). No credential store is created; credentials are references only, compatible with shared credentials/config management. No product code in Stage B0.

## 2. Editable configuration — `BRAHMACfg`

All fields are config-validated at load. No universal timing thresholds are invented; defaults shown are placeholders requiring owner approval.

### Provider selection
| Field | Type | Description |
|-------|------|-------------|
| `provider` | Identifier | Feed provider (e.g. `"dukascopy"`, `"mt5"`, `"synthetic"`). Validated against `Source` taxonomy (`dukascopy`/`histdata`/`mt5`/`synthetic` from `data_factory/ticks.py:11`). |
| `provider_options` | dict[str, str] | Opaque provider-specific options (no credentials; credential references only). |

### Feed names and identifiers
| Field | Type | Description |
|-------|------|-------------|
| `feed_id` | Identifier | Configured feed name (unique per provider). |
| `instrument` | Identifier | Canonical instrument (must resolve to an `InstrumentSpec`). |
| `source_symbol` | str | Provider-local symbol; must have exactly one `SymbolMapping` per (provider, source_symbol) via `resolve_symbol`. |
| `mode` | Literal["tick","bar"] | Subscription mode. |

### Account and session references
| Field | Type | Description |
|-------|------|-------------|
| `account_id` | Identifier | References `AccountIdentity.account_id` (read-only binding; BRAHMA never allocates or reserves). |
| `session_id` | Identifier | References `SessionIdentity.session_id` where applicable. |
| `environment` | Literal["offline","demo","live"] | Must be `"offline"` or `"demo"` for BRAHMA qualification; `"live"` is excluded by assignment (no live trading). |

### Connection target and terminal references
| Field | Type | Description |
|-------|------|-------------|
| `connection_target` | str | Provider connection endpoint/address (configuration reference only; no direct import of MT5 package or real terminal in offline qualification). |
| `terminal_reference` | str | Optional terminal/session reference for provider-affine connections (read-only). |

### Credential references only
| Field | Type | Description |
|-------|------|-------------|
| `credential_ref` | Identifier | Reference to a shared credential held by shared credentials management — NOT stored by BRAHMA. BRAHMA never creates a credential store and never holds plaintext credentials. |
| `credential_store` | Identifier | Reference to the shared credential store backend. |

### Symbol subscriptions
| Field | Type | Description |
|-------|------|-------------|
| `subscriptions` | tuple[Subscription, ...] | Bounded list (`max_subscription_count`) of `{feed_id, instrument, source_symbol, mode}`. |
| `max_subscription_count` | int | Upper bound on subscriptions per feed (config-validated, > 0). |

### Instrument mappings
| Field | Type | Description |
|-------|------|-------------|
| `symbol_mappings` | tuple[SymbolMapping, ...] | Provider-scoped symbol mappings (reuses `SymbolMapping` from `data_factory/ticks.py:26`). Each must resolve via `resolve_symbol`. |

### Tick/bar subscription mode
| Field | Type | Description |
|-------|------|-------------|
| `tick_mode` | Literal["tick","bar"] | Default subscription mode. |
| `bar_period` | Literal["M1","M5","M15","M30","H1","H4","D1"] | Period when mode == "bar" (reuses `PERIOD_MINUTES` from `calendar.py:17`). |
| `bar_basis` | Literal["bid","ask"] | Price basis for bars (reuses `PriceBasis`). |

### Freshness settings
| Field | Type | Description |
|-------|------|-------------|
| `freshness_seconds` | int | Per feed/instrument freshness TTL (config-validated; no universal default — placeholder pending owner approval). |
| `clock_tolerance_seconds` | int | Tolerance for future-timestamp rejection (config-validated). |

### Gap handling
| Field | Type | Description |
|-------|------|-------------|
| `gap_handling` | Literal["degrade","block","ignore"] | Action on source sequence discontinuity. |
| `dedup_window_seconds` | int | Duplicate-identity TTL window (bounded). |

### Reconnect limits
| Field | Type | Description |
|-------|------|-------------|
| `max_retries` | int | Max reconnect attempts (>= 0, bounded). |
| `max_backoff_seconds` | int | Max backoff duration (bounded). |
| `backoff_base_seconds` | int | Initial backoff duration. |

### Queue capacities
| Field | Type | Description |
|-------|------|-------------|
| `max_queue_size` | int | Per-feed queue bound (> 0). |
| `max_scopes` | int | Max concurrent feed scopes (bounded [1,1024], reuses `a24/brahma.py` pattern). |

### Overflow handling
| Field | Type | Description |
|-------|------|-------------|
| `overflow_policy` | Literal["drop_oldest","backpressure","block"] | Per-feed overflow behavior. |

### Notification routing
| Field | Type | Description |
|-------|------|-------------|
| `notification_category` | NotificationCategory | Category for BRAHMA feed-health events (reuses notification contracts). |
| `notification_priority` | NotificationPriority | Priority for readiness events. |
| `notification_enabled` | bool | Whether BRAHMA emits notification events. |

### Health and diagnostic settings
| Field | Type | Description |
|-------|------|-------------|
| `health_publish_interval_seconds` | int | Interval for publishing feed health (bounded). |
| `diagnostics_enabled` | bool | Whether diagnostic detail is included in `FeedHealth`. |

## 3. Observed runtime state — `RuntimeState`

Produced by BRAHMA at runtime; read-only; never operator-editable:

| Field | Type | Description |
|-------|------|-------------|
| `connection_epoch` | int | Current connection/session epoch per feed (from `EpochManager`). |
| `state` | Literal["healthy","degraded","failed","unknown","unsupported"] | Feed state machine state (from `ConnectionStateMachine`). |
| `freshness` | Freshness | fresh/stale/unknown (from `FreshnessTracker`). |
| `sequence_status` | Literal["continuous","gap","unsupported","unknown"] | Sequence status (from `SequenceGapDetector`). |
| `clock_anomaly` | bool | Whether a clock anomaly was detected. |
| `last_valid_at` | UtcTime | Last valid observation timestamp. |
| `fresh_until` | UtcTime | Freshness expiry. |
| `received_at` | UtcTime | Local receipt time of the evidence record. |
| `subscriptions_active` | tuple[str, ...] | Currently active subscription IDs. |
| `queue_depth` | int | Current per-feed queue depth (bounded by `max_queue_size`). |

`FeedHealth` (contract, frozen, `schema_version=1`) packages the runtime-state fields above plus `feed_id`, `provider`, `instrument` for publication through `NotificationIntakePort` and `DashboardService.SnapshotSource`.

## 4. Configuration vs state separation

| | Editable (`BRAHMACfg`) | Observed (`RuntimeState`/`FeedHealth`) |
|---|---|---|
| Set by | Operator / config management | BRAHMA at runtime |
| Validated at | Load time | Never (produced evidence) |
| Stored by | Shared config management (not BRAHMA) | BRAHMA memory only, bounded |
| Credential handling | `credential_ref` reference only | Never contains credentials |
| Example | `freshness_seconds = 60` | `freshness = "stale"`, `fresh_until = ...` |

## 5. No BRAHMA credential store

BRAHMA does not create, read, or store credentials. `credential_ref` is an opaque identifier resolved by shared credentials/config management outside BRAHMA. This preserves compatibility with shared credential management and satisfies the "no real credentials" restriction.

## 6. Dashboard compatibility

BRAHMA exposes a `SnapshotSource`-compatible feed-readiness module view (reuses `dashboard/models.py` `ModuleView`/`DashboardSnapshot` and `Health`/`Provenance` enums). The Dashboard workstream (`feature/dashboard-backend` at `add6756`) is not modified; BRAHMA only conforms to its read-only contract.

## 7. Existing vs proposed contracts

| Concern | Existing (baseline) | Proposed (BRAHMA) |
|---------|---------------------|-------------------|
| Symbol mapping | `SymbolMapping`/`resolve_symbol` (ticks.py) | Reused; configured via `symbol_mappings` |
| Period/basis | `PERIOD_MINUTES`/`PriceBasis` (calendar/ticks) | Reused via `bar_period`/`bar_basis` |
| Freshness | `Freshness`/`classify_window` (types.py) | Reused via `freshness_seconds` |
| Source taxonomy | `Source` Literal (ticks.py:11) | Reused via `provider` validation |
| Bounded scopes | `max_scopes` [1,1024] (a24/brahma.py:24) | Reused pattern via `max_scopes` |
| Bounded queues | `QUEUE_MAX=256` (ruleswatcher/store.py) | Reused pattern via `max_queue_size` |
| Notification category/priority | notification contracts | Reused via `notification_category`/`notification_priority` |
| Dashboard Health/Provenance | dashboard/models.py | Reused via `FeedHealth` publication |
| Config contract | none | New `BRAHMACfg` |
| Runtime state contract | none | New `RuntimeState` / `FeedHealth` |
| Credential store | none (shared mgmt outside BRAHMA) | Not created |

## 8. Safety invariants

1. No BRAHMA credential store — `credential_ref` is a reference only.
2. No universal timing thresholds — all `*_seconds`/`*_retries` fields are config-validated; defaults are proposals requiring owner approval.
3. `"live"` environment excluded for BRAHMA qualification — offline/demo only.
4. All collections bounded (`max_subscription_count`, `max_queue_size`, `max_scopes`).
5. Editable config and observed state are distinct types; state is never operator-editable.

## 9. Open decisions (owner input)

- Default values for all `*_seconds`, `max_retries`, `max_backoff`, `max_queue_size` (placeholders pending approval).
- `gap_handling` default.
- `overflow_policy` default per feed.
- Whether `credential_ref` must reference an existing shared credential at load time (validation vs deferred resolution).

## 10. File inventory (design only)

| File | Status |
|------|--------|
| BRAHMA_CONFIGURATION_INTERFACE.md | new |
| src/trishul/brahma/config.py | not created (post-approval) |

No existing files modified.