# Phase 7.7 Cache Invalidation Dependencies and Exposure Generation Triggers

This document records the cache invalidation dependencies and exposure generation triggers introduced in Phase 7.7 corrections (P0-P3) for later integration with Codex's separate F1/F2 safety remediation.

## P1: Optimization Caches

### 1. `_projection_cache` (PolicyLedger)
- **Location**: `src/trishul/risk_authority/policy_ledger.py` (lines ~95-101)
- **Type**: LRU cache with max 128 entries
- **Key**: Policy revision digest (`str`)
- **Value**: `PreparedAdmission` projection
- **Invalidation Triggers**:
  - Policy revision change (new digest)
  - Cache eviction (LRU, max 128 entries)
- **Dependencies**: Policy checkpoints, rule evaluation results, enrollment state

### 2. `_exposure_context_cache` (PolicyLedger)
- **Location**: `src/trishul/risk_authority/policy_ledger.py` (lines ~95-101)
- **Type**: LRU cache with max 256 entries
- **Key**: Tuple of `(checkpoint_digest, enrollment_digest, budget_session, budget_portfolio, exposure_generation)`
- **Value**: `ExposureContext` (exposure state for an account at a checkpoint)
- **Invalidation Triggers**:
  - Checkpoint advancement (new checkpoint digest)
  - Enrollment change (new enrollment digest)
  - Budget session/portfolio change
  - **Exposure generation increment** (see below)
  - Cache eviction (LRU, max 256 entries)

### 3. PreparedAccounts internal cache
- **Location**: `src/trishul/risk_authority/prepared_accounts.py`
- **Invalidation**: `discard(account)` called on mutation, `refresh(account)` rebuilds

## Exposure Generation Triggers

### 1. SQLite Triggers in `exposure_index.py`
- **Location**: `src/trishul/risk_authority/exposure_index.py` (lines ~65-82, 285-331)

#### `install()` function triggers:
- **AFTER INSERT ON reservations**: Sets `verified_exposure.state = 'verified'` for the account
- **AFTER INSERT ON equity_events**: Increments `exposure_generation` counter for the account's portfolio
- **AFTER UPDATE ON equity_events**: Same as INSERT
- **AFTER INSERT ON guardian_protective**: Updates exposure state based on protection outcome

#### `install_scoped()` function:
- **DOES NOT DROP** `risk_gen_%` triggers (fixed in P0)
- Creates portfolio-scoped triggers for exposure feed observations
- Manages `verified_exposure` state transitions: `unverified` → `verified` → `reconcile`

### 2. Exposure Generation Counter
- **Table**: `exposure_generation` (per portfolio)
- **Incremented by**: `AFTER INSERT/UPDATE ON equity_events` trigger
- **Used as cache key component**: `_exposure_context_cache` key includes `exposure_generation`
- **Invalidation**: Any equity event in the portfolio invalidates all cached exposure contexts for that portfolio

### 3. Verified Exposure State Machine
- **Table**: `verified_exposure` (per account)
- **States**: `unverified`, `verified`, `reconcile`
- **Transitions**:
  - `unverified` → `verified`: On reservation INSERT (policy admission committed)
  - `verified` → `reconcile`: On exposure feed INSERT (new market data)
  - `reconcile` → `verified`: On successful reconciliation

## P2: Transaction Grouping

### Bounded Transaction Groups (`max_group_size` parameter)
- **Location**: `src/trishul/risk_authority/policy_ledger.py` (`_commit_policy_batch_grouped`)
- **Group sizes**: 1, 2, 5 accounts (configurable via `max_group_size` in `reserve_policy_batch`)
- **Portfolio boundary respect**: Accounts in same portfolio always in same group
- **Cache interaction**: Each group commits in separate transaction; exposure generation may increment between groups

## P3: Guardian Recovery Across Lease Expiry

### Lease-Aware Reconciliation
- **Location**: `src/trishul/risk_authority/guardian.py` (`reconcile_protection`, `_lease_at`)
- **Original lease lookup**: `_lease_at(db, key, intent.authorized_at)` finds lease active at authorization time
- **Fence comparison**: Current lease `fencing_token` vs original lease `fencing_token`
- **Reconciliation allowed after expiry if**:
  1. Original action was during valid lease period
  2. Receipt matches and is verified (authenticated original-effect evidence)
  3. If fence changed: explicit reviewed lineage via `ReviewApproval`

### Cache Invalidation for Guardian Recovery
- Guardian state cached in `GuardianLedger._guardian_schema` initialization
- No persistent cache across process restart (rebuilt from durable storage)
- Reconciliation uses fresh exposure pair (registry + reconciliation digests)

## Integration Points for Codex F1/F2 Safety Remediation

### 1. Cache Invalidation Coordination
When Codex F1/F2 modifies:
- Policy checkpoints → invalidates `_projection_cache` and `_exposure_context_cache`
- Enrollment state → invalidates `_exposure_context_cache`
- Equity events → increments exposure generation → invalidates `_exposure_context_cache`
- Guardian state changes → may require PreparedAccounts refresh

### 2. Exposure Generation Monitoring
Codex F1/F2 should monitor:
- `exposure_generation` counter changes per portfolio
- `verified_exposure` state transitions per account
- Checkpoint advancement (new observation event times)

### 3. Lease Fence Tracking
Codex F1/F2 should track:
- `session_leases.fencing_token` changes per account
- Lease expiry vs. protective action authorization times
- Review approval lineage for cross-fence reconciliation

## Testing Considerations

### Cache Behavior Tests
- Verify LRU eviction at 128/256 entry limits
- Verify cache hit/miss on policy revision change
- Verify exposure context invalidation on equity event

### Exposure Generation Tests
- Verify trigger firing on equity event INSERT/UPDATE
- Verify generation counter increments per portfolio
- Verify cache key includes generation component

### Guardian Recovery Tests
- Verify reconciliation allowed after lease expiry with valid original lease
- Verify fence change requires explicit reviewed lineage
- Verify receipt authentication (original-effect evidence)

## Files Modified

| File | Changes |
|------|---------|
| `src/trishul/risk_authority/exposure_index.py` | Fixed trigger management (P0) |
| `src/trishul/risk_authority/policy_ledger.py` | Added P1 caches, P2 transaction grouping |
| `src/trishul/risk_authority/prepared_accounts.py` | Fixed validation, added refresh (P1) |
| `src/trishul/risk_authority/guardian.py` | Added lease-aware reconciliation (P3) |
| `tests/unit/test_policy_integration.py` | Fixed observations() priority logic (P0) |
| `tests/unit/test_guardian.py` | Fixed exposure feed regeneration (P0) |
| `scripts/benchmark_integrated_guardian.py` | Pass checkpoint_time (P0) |

## Version
Phase 7.7 corrections (P0-P3) — commit `ddc6f04` on `phase-077-risk-state-redesign`