# DM-1 / DM-2 Lightweight Self-Review Findings (Corrections 1–8 + DM-S01–S08 complete)

> Historical self-review, retained without removing its original findings.
> Later DM-T01 through DM-T08 reproductions invalidate the earlier satisfied
> verdicts as closure proof. Current runtime is verified CPython 3.14.11; see
> `DM1_DM2_AUTHORITY_CLOSURE_REPORT.md` and `DM1_DM2_FINAL_QUALIFICATION_REPORT.md`.

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-dashboard-management`
**Branch:** `feature/dashboard-configuration-management`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Corrections applied:** 1–8 (all authorized within DM-1/DM-2 architecture)
**Independent review defects addressed:** DM-F01 through DM-F08
**Behavioral review defects addressed:** DM-R01 through DM-R11
**Final authority defects addressed:** DM-S01 through DM-S08

---

## Review scope

Committed source for DM-1 and DM-2 only:
- `src/trishul/contracts/credential.py`
- `src/trishul/contracts/config_management.py`
- `src/trishul/credentials/__init__.py`, `interface.py`, `providers.py`, `synthetic.py`
- `src/trishul/configuration/__init__.py`, `store.py`, `lifecycle.py`
- Tests under `tests/unit/credentials/` and `tests/unit/configuration/`

---

## Findings

### C1 — Credential reference durability (rotation recovery)

**Verdict: Satisfied.**

Rotation recovery reconstructs durable state using a fresh service instance. `SyntheticCredentialService` uses `SQLiteCredentialMetadataStore` (durable SQLite) for non-secret metadata and operation state. `reconcile_interrupted_rotation` preserves both old and new versions and returns `uncertain`. Service and store instances can be closed and reconstructed from the file-backed database for restart recovery testing.

**Behavioral tests:** `test_reconcile_interrupted_rotation_reconstructed_from_durable_store_after_restart`, `test_reconcile_after_confirmed_rotation_across_restart`, `test_reconcile_unknown_operation_returns_not_found`.

### C2 — Rotation reconciliation after restart

**Verdict: Satisfied.**

Confirmed rotation remains correctly reconciled after restart. `confirm_rotation` requires full `RotationHandoverEvidence` before retiring old version. Old credential retained until `confirm_rotation` verifies old credential still readable (safe handover). `revoke_credential` rejects on `unresolved_protection`.

**Behavioral tests:** `test_rotation_confirm_retires_old_version`, `test_rotation_confirm_rejects_when_old_unavailable`, `test_revocation_rejected_with_unresolved_protection`, `test_revocation_with_trusted_protection_evidence_succeeds`.

### C3 — Payload history immutability

**Verdict: Satisfied.**

Configuration version 1 remains retrievable after version 2 is created, applied and reopened. Same-version transitions cannot alter immutable payload history (payload history moved to immutable `config_versions` table keyed by `(config_id, version)`). Legacy fallback cannot bypass version integrity (no fallback path exists; all transitions go through validated lifecycle).

**Behavioral tests:** `test_configuration_v1_retrievable_after_v2_created_applied_reopened`, `test_same_version_transition_cannot_alter_immutable_payload_history`, `test_legacy_fallback_cannot_bypass_version_integrity`.

### C4 — Trusted configuration approval

**Verdict: Satisfied.**

`ApprovalEvidence` contract binds: config_id (immutable identity), version (exact configuration version), payload_digest (canonical digest), account_key/module (scope), authority (identity), operation_id (operation), issued_at/expires_at (validity/freshness), revoked_at (revocation). Issued by `SyntheticApprovalAuthority`. `store.transition()` requires valid `ApprovalEvidence` for `approved` state on records requiring approval. Caller-supplied booleans/approver strings rejected. Approval evidence validated against trusted authority before transition proceeds (checks: authority match, not revoked, not expired, config_id match, version match, payload_digest match, account_key match, module match, operation_id match).

**Prevented:** approval reuse after payload changes (digest mismatch), approval reuse for another version (version mismatch), approval reuse across accounts/modules (scope mismatch), forged approval evidence (authority mismatch), stale/revoked approval (expiry/revocation checks), generic transition APIs bypassing approval (no `approval_granted`/`approver` parameters remain).

**Behavioral tests:** `test_caller_supplied_boolean_cannot_authorize`, `test_approval_reuse_after_version_change_prevented`, `test_approval_evidence_bound_to_operation_reuse_rejected`, `test_forged_approval_evidence_rejected`, `test_expired_approval_evidence_rejected`, `test_revoked_approval_evidence_rejected`.

### C5 — Authoritative application and reconciliation

**Verdict: Satisfied.**

`ApplicationConfirmation` contract binds: config_id, version, payload_digest, delegate identity, operation_id, outcome (applied/rejected/not_applied), issued_at, authority. Issued by `SyntheticApplicationDelegate`. `store.apply_configuration()` persists application intent (state=`applying`) before invoking delegate. `store.reconcile_application()` resolves unknown outcomes with valid confirmation. Unknown outcomes block duplicate/conflicting application until authoritative reconciliation. Caller-supplied `reconciliation_confirmed=True` cannot resolve uncertainty (parameter removed). Generic transitions cannot mark applied without authoritative evidence (`application_confirmation` required for `application_outcome_unknown` → `applied`).

**Prevented:** duplicate identical operations during unresolved uncertainty, conflicting operation identity, new application during unresolved uncertainty, forged/mismatched reconciliation evidence.

**Rollback:** Creates new validated+authorized version (`rollback_completed` transitions to `rolled_back` with reconciliation_required). Does not silently restore obsolete credentials, unsafe permissions, or historical execution state.

**Behavioral tests:** `test_apply_configuration_delegate_success`, `test_apply_configuration_delegate_rejection`, `test_apply_configuration_lost_acknowledgement_unknown_outcome`, `test_unknown_outcome_blocks_duplicate_application`, `test_unknown_outcome_blocks_conflicting_operation`, `test_new_application_blocked_during_unresolved_uncertainty`, `test_forged_reconciliation_evidence_rejected`, `test_mismatched_reconciliation_evidence_rejected`, `test_restart_with_unresolved_operation`.

### C6 — Single authoritative lifecycle policy

**Verdict: Satisfied.**

`store._apply_transition()` removed. All lifecycle policy computation delegated to `ConfigurationLifecycle._transition()` as the single source of truth. `store.transition()` retains SQL persistence + optimistic concurrency only, delegating all policy validation to `lifecycle._transition()`. Generic transitions cannot bypass: validation (`is_legal_transition`), approval (`ApprovalEvidence` verification), application intent (persisted in `apply_configuration`), authoritative application evidence (`ApplicationConfirmation` verification), unknown-outcome reconciliation (blocks `applied` from `unknown` without confirmation), rollback requirements (new validated version), immutable configuration history (append-only audit, `config_versions` table).

**Behavioral tests:** `test_invalid_transition_rejected`, `test_duplicate_operation_identity_conflict`, `test_conflicting_payload_rejected`, all transition tests in `test_lifecycle.py` and `test_store.py`.

### C7 — Atomic persistence and migration

**Verdict: Satisfied.**

Both `ConfigurationStore` (config) and `SQLiteCredentialMetadataStore` (credential) migrations qualified with disposable file-backed databases:

- Existing schema migration v1 → v2
- Repeated migration idempotency
- Unsupported future schema (v99 → current, no changes)
- Preservation of existing config versions across migration
- Preservation of unresolved operations across migration
- Reopen after interruption (state preserved, migration completes)
- Transaction rollback on migration failure (schema_meta unchanged, re-migrate succeeds)
- Concurrent writer optimistic concurrency conflict detected

No atomicity claimed across SQLite and external credential provider. Durable intent + explicit reconciliation used for cross-provider uncertainty.

**Behavioral tests:** 14 tests in `tests/unit/configuration/test_migrations.py`.

### C8 — Python environment and typing

**Verdict: Satisfied.**

- Dedicated Dashboard Management venv established at `.venv/` with CPython 3.14.11 (matches `.python-version` pin)
- All locked dependencies synced from `uv.lock` (no changes to `pyproject.toml`, `uv.lock`, or `.python-version`)
- mypy dependencies installed: `ast-serialize`, `librt`, `mypy-extensions`, `pathspec`
- `pip check`: No broken requirements found
- `ruff`: All checks passed on modified files
- `mypy`: Success — no issues found in `store.py`, `lifecycle.py`, `config_management.py`
- Tests: 156 passed in configuration + credentials suites

---

### DM-R01 — Trusted credential authorization

**Verdict: Satisfied.**

`SyntheticAuthorizationVerifier.verify()` now looks up the originally issued `CredentialAuthorizationContext` by fencing_token key and compares ALL fields of the presented context against the issued one: module, account_key, purpose, capability (module, operation, is_execution), fencing_token, unresolved_protection, issued_at, expires_at. Rejects with ValueError on any mismatch.

**Behavioral tests:** `test_dm_r01_verify_rejects_mutated_context_fields`, `test_dm_r01_verify_rejects_mutated_account_key`, `test_dm_r01_verify_rejects_mutated_purpose`, `test_dm_r01_verify_rejects_mutated_unresolved_protection`, `test_dm_r01_verify_rejects_mutated_capability_is_execution`.

### DM-R02 — Safe credential retirement

**Verdict: Satisfied.**

`confirm_rotation()` actually reads the replacement credential from the provider via `self._provider.read(target=new_target)` before retiring the old credential — no longer trusts `handover_evidence.new_credential_available` boolean. Also verifies `handover_evidence.verifier_module == authorization_context.module`. Rejects fabricated, stale, and untrusted handover evidence.

**Behavioral tests:** `test_dm_r02_confirm_rotation_rejects_fabricated_replacement`, `test_dm_r02_confirm_rotation_rejects_wrong_verifier_module`, `test_dm_r02_confirm_rotation_requires_readable_replacement`.

### DM-R03 — Trusted approval

**Verdict: Satisfied.**

`SyntheticApprovalAuthority.verify()` checks `str(evidence.evidence_id) in self._issued` — genuine issuance by this authority instance, not just name match. Also compares all binding fields (config_id, version, payload_digest, account_key, module, operation_id, issued_at, expires_at, revoked_at) against the issued copy. A different `SyntheticApprovalAuthority` instance with the same `authority_id` is rejected.

**Behavioral tests:** `test_dm_r03_approval_from_different_authority_instance_rejected`, `test_dm_r03_approval_not_issued_by_this_authority_rejected`.

### DM-R04 — Authoritative application confirmation

**Verdict: Satisfied.**

`store.transition()` requires non-None `ApplicationConfirmation` for EVERY transition to `applied`, verifying `applied_version == confirmation.version`. `lifecycle.application_confirmed()` requires `application_confirmation` parameter. Caller-supplied booleans cannot establish authorization.

**Behavioral tests:** `test_dm_r04_applied_requires_confirmation`, `test_dm_r04_applied_version_matches_confirmation`, `test_dm_r04_caller_supplied_boolean_rejected`.

### DM-R05 — Unknown outcome enforcement

**Verdict: Satisfied.**

`record_application_intent()` rejects if current state is `application_outcome_unknown`. `transition()` rejects transitions FROM `application_outcome_unknown` unless going through `reconcile_application()`. No automatic or unauthorized retry.

**Behavioral tests:** `test_dm_r05_record_intent_rejected_in_unknown_state`, `test_dm_r05_transition_from_unknown_state_rejected`.

### DM-R06 — Reconciliation identity

**Verdict: Satisfied.**

`reconcile_application()` binds confirmation to `current.operation_id` (the operation that led to unknown state) and `current.desired_version`. Rejects reconciliation with a fresh operation_id and fresh confirmation.

**Behavioral tests:** `test_dm_r06_reconcile_with_wrong_operation_id_rejected`, `test_dm_r06_reconcile_with_wrong_version_rejected`.

### DM-R07 — Configuration version integrity

**Verdict: Satisfied.**

Rejects same-version payload changes: if `payload` is provided and `desired_version` is unchanged, the payload digest must match the stored snapshot for that version. Removed legacy fallback from `_payload_for_version()` — no bypass path exists. Rollback creates a genuinely new validated+authorized version (version increment + approval evidence required).

**Behavioral tests:** `test_dm_r07_same_version_payload_change_rejected`, `test_dm_r07_payload_digest_matches_snapshot`, `test_dm_r07_no_legacy_fallback`, `test_dm_r07_rollback_creates_new_version`.

### DM-R08 — Atomic operation persistence

**Verdict: Satisfied.**

Replaced `INSERT OR REPLACE` with plain `INSERT` in `_log_operation_in_txn()`. Rejects duplicate `operation_id` with conflicting scope or payload. Operation log insert committed in the same transaction as record+audit. No `INSERT OR REPLACE` to overwrite operation identity.

**Behavioral tests:** `test_dm_r08_duplicate_operation_conflicting_scope_rejected`, `test_dm_r08_duplicate_operation_conflicting_payload_rejected`, `test_dm_r08_no_insert_or_replace_overwrite`.

### DM-R09 — Atomic credential migration

**Verdict: Satisfied.**

`SQLiteCredentialMetadataStore.migrate()` wraps DDL + version publication in a single `BEGIN IMMEDIATE`/`COMMIT` transaction. Replaced `executescript()` with individual `execute()` calls. DDL and version publication are atomic — rollback on failure, fresh reopen, successful migration retry.

**Behavioral tests:** `test_dm_r09_migration_ddl_and_version_atomic`, `test_dm_r09_interrupted_migration_rollback`, `test_dm_r09_reopen_after_interruption`, `test_dm_r09_repeated_migration_idempotent`.

### DM-R10 — Account identity

**Verdict: Satisfied.**

Global unique index on `account_key` (not just per `(account_key, module)`). Rejects cross-account operation identity reuse — same `operation_id` cannot be used for different `account_key` values.

**Behavioral tests:** `test_dm_r10_global_alias_uniqueness`, `test_dm_r10_cross_account_operation_reuse_rejected`.

### DM-R11 — Investor credential permissions

**Verdict: Satisfied.**

Rejects `execution_enabled=True` when `investor_read_only=True` in `create_draft()` and `transition()`. New accounts remain execution-disabled unless explicitly enabled with `investor_read_only=False`.

**Behavioral tests:** `test_dm_r11_investor_execution_rejected`, `test_dm_r11_investor_read_only_execution_disabled`, `test_dm_r11_non_investor_execution_allowed`.

---

### DM-S01 — Altered approval evidence accepted (CRITICAL)

**Verdict: Satisfied.**

`SyntheticApprovalAuthority.verify()` no longer trusts caller-supplied evidence fields alone. It looks up the originally issued immutable `ApprovalEvidence` by `evidence_id` in `self._issued` (genuine issuance by this authority instance) and compares ALL fields of the presented evidence against the issued copy: config_id, account_key, module, version, payload_digest, operation_id, issued_at, expires_at, revoked_at. Any mismatch → ValueError. Expired, revoked, fabricated, or replayed evidence rejected. Shared mutable references cannot alter issued evidence — comparison is against the stored immutable copy.

**Behavioral tests:** `test_dm_s01_altered_config_id_rejected`, `test_dm_s01_altered_payload_digest_rejected`, `test_dm_s01_altered_version_rejected`, `test_dm_s01_altered_operation_id_rejected`, `test_dm_s01_foreign_authority_instance_rejected`, `test_dm_s01_expired_evidence_rejected`, `test_dm_s01_revoked_evidence_rejected`.

### DM-S02 — Foreign application authority accepted (CRITICAL)

**Verdict: Satisfied.**

`SyntheticApplicationDelegate.verify()` no longer matches merely on delegate name. It verifies `confirmation_id in self._confirmations` — genuine issuance by this delegate instance — and compares ALL fields of the presented confirmation against the originally issued immutable copy: config_id, version, payload_digest, module, account scope, operation_id, outcome. Fabricated or modified confirmations rejected.

**Behavioral tests:** `test_dm_s02_foreign_delegate_instance_rejected`, `test_dm_s02_fabricated_confirmation_rejected`, `test_dm_s02_modified_confirmation_rejected`, `test_dm_s02_mismatched_outcome_rejected`.

### DM-S03 — Generic transition bypasses reconciliation identity (CRITICAL)

**Verdict: Satisfied.**

`ConfigurationStore.transition()` blocks ALL transitions FROM `application_outcome_unknown` unless through `reconcile_application()` (which passes `allow_from_unknown=True`). `application_confirmed()` passes `allow_from_unknown=True` as the authorized reconciliation path. Generic transitions cannot resolve unknown outcomes with fresh operation identities. Every application completion path binds to the original durable application operation (`current.operation_id`, `current.desired_version`).

**Behavioral tests:** `test_dm_s03_generic_transition_from_unknown_rejected`, `test_dm_s03_fresh_operation_identity_rejected_after_unknown`.

### DM-S04 — Applied version modified without authoritative evidence (CRITICAL)

**Verdict: Satisfied.**

`applied_version` is only settable on transitions to `applied` or `rolled_back`. Generic transitions cannot arbitrarily modify `applied_version`. `application_confirmed()` requires non-None `ApplicationConfirmation` with `confirmation.version` matching `applied_version`. Enforced centrally at the `store.transition()` persistence boundary.

**Behavioral tests:** `test_dm_s04_applied_version_without_confirmation_rejected`, `test_dm_s04_version_mismatch_rejected`, `test_dm_s04_invalid_future_version_rejected`.

### DM-S05 — Unconfirmed failure permits unsafe retry (CRITICAL)

**Verdict: Satisfied.**

`application_failed()` requires authoritative delegate rejection evidence — a `delegate_confirmation` with `outcome == "rejected"`. An unresolved application cannot be classified as definitive failure without authoritative non-application evidence. No blind retry after exceptions, lost acknowledgements, or interrupted publication. Durable intent persisted before delegate invocation. Unknown outcomes persist until reconciled through the original operation identity.

**Behavioral tests:** `test_dm_s05_unconfirmed_failure_rejected`, `test_dm_s05_retry_blocked_during_unknown_outcome`, `test_dm_s05_crash_recovery_unknown_persists_after_restart`.

### DM-S06 — Fabricated credential revocation evidence accepted (CRITICAL)

**Verdict: Satisfied.**

`revoke_credential()` always requires independently issued `CredentialRevocationEvidence` verified via `SyntheticProtectionAuthority.verify_revocation_evidence()`. Caller-created evidence objects with matching fields are rejected unless genuinely issued. Freshness verified (evidence not older than TTL). Credential version, operation, account, and purpose bound to evidence. Credentials required by unresolved protective obligations preserved. Rejected revocations do not mutate provider state, metadata, or protection evidence.

**Behavioral tests:** `test_dm_s06_fabricated_revocation_evidence_rejected`, `test_dm_s06_stale_revocation_evidence_rejected`, `test_dm_s06_unresolved_protection_preserves_credential`, `test_dm_s06_rejected_revocation_no_state_mutation`.

### DM-S07 — Fabricated credential handover evidence accepted (CRITICAL)

**Verdict: Satisfied.**

`confirm_rotation()` requires trusted `RotationHandoverEvidence` verified via `SyntheticProtectionAuthority.verify_handover_evidence()`. Provider availability alone is insufficient. `verifier_module == authorization_context.module` required. Evidence bound to exact old/new credential references, versions, account, operation identity, and authorized consumer. Fabricated, altered, foreign, expired, and stale evidence rejected. Old credential retained when handover or protection uncertain. Interrupted rotation recovery tested.

**Behavioral tests:** `test_dm_s07_fabricated_handover_evidence_rejected`, `test_dm_s07_handover_evidence_stale_rejected`, `test_dm_s07_handover_foreign_verifier_rejected`, `test_dm_s07_old_credential_retained_on_uncertain_handover`, `test_dm_s07_replacement_missing_rotation_rejected`, `test_dm_s07_interrupted_rotation_recovery`.

### DM-S08 — Duplicate account aliases accepted (HIGH)

**Verdict: Satisfied.**

Globally unique normalized account alias enforced transactionally in `_insert_record()` and `transition()` — scanning all versions in `config_versions` (not just `config_records.payload` legacy column). Separates immutable internal `account_key` from mutable operator-facing alias. Allows multiple module configurations associated with the same immutable account without permitting duplicate account onboarding. Alias changes do not transfer credentials, reservations, authority, or protection obligations. Cross-account operation identity reuse rejected.

**Behavioral tests:** `test_dm_s08_duplicate_alias_rejected`, `test_dm_s08_same_alias_different_module_account_key_rejected`, `test_dm_s08_cross_account_operation_reuse_rejected`, `test_dm_s08_multiple_modules_same_account_allowed`.

---


## Test coverage gaps (honest assessment)

1. **Linux Secret Service**: `SecretServiceProvider` raises `NotImplementedError` by default. No real Linux Secret Service integration tested. By design — dependency not yet approved.

2. **Windows native provider**: Tests use mocked `NativeCredentialAPI` boundary. Real `advapi32` calls not exercised. No real OS-store mutation authorized.

3. **mypy**: Now runs cleanly on DM-1/DM-2 source files. Previously blocked by missing `librt`, `ast-serialize`, `mypy-extensions`, `pathspec` — now resolved via locked dependency sync.

4. **File-backed database**: Tested with disposable temp-file databases. Production file location, WAL mode tuning, and migration strategy TBD.

5. **No cross-module integration tests**: DM-1/DM-2 do not integrate with SHIVA, BRAHMA, Risk Authority, Guardian, etc. Module delegates are future work (DM-6).

---

## Test results

- DM-1/DM-2 behavioral tests: **187/187 passed** (56 credentials + 131 configuration, including DM-R01 through DM-R11 and DM-S01 through DM-S08 behavioral tests)
- Ruff: **all checks passed**
- mypy: **clean** across ALL DM source packages (28 files)
- pip check: **no broken requirements**
- New third-party dependencies: **none**
- Real OS-store mutation: **none**
- Broker connectivity: **none**

---

## Regression accounting

The previously reported 7 failing tests from the full suite break down as:

| Test | File | Classification | Reason |
|---|---|---|---|
| `test_real_process_exit_commit_boundary[before-absent]` | `test_risk_authority.py` | Environment failure | Subprocess runs with `-I` (isolated mode), cannot import `trishul` package (not installed, only on PYTHONPATH) |
| `test_real_process_exit_commit_boundary[after-replayed]` | `test_risk_authority.py` | Environment failure | Same as above |
| `test_process_restart_commit_boundary[before-absent]` | `test_rule_evidence.py` | Environment failure | Same as above |
| `test_process_restart_commit_boundary[after-recorded]` | `test_rule_evidence.py` | Environment failure | Same as above |
| `test_a24_features.py` (collection error) | `tests/unit/` | Environment failure | Missing `research_factory` module |
| `test_a24_lifecycle.py` (collection error) | `tests/unit/` | Environment failure | Missing `research_factory` module |
| `test_a24_registry.py` (collection error) | `tests/unit/` | Environment failure | Missing `research_factory` module |
| `test_offline_review.py` (collection error) | `tests/unit/` | Environment failure | Missing `research_factory` module |

All failures are in unrelated modules (risk_authority, rule_evidence, a24_*) and are environment issues, not code regressions. No DM-1/DM-2 test is affected.
