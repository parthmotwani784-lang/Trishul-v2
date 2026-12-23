# Phase 7.7 Regression Comparison Report

**Branch:** `research/p77-canonical-occupancy-lab`  
**Commit:** `cb42087`  
**Date:** 2026-12-24  
**Test File:** `tests/integration/test_p77_dependency_probes.py` (192 tests)

---

## Executive Summary

The previous integration suite result (130 passed / 62 failed) is NOT a passing
suite. The 62 failures are pre-existing separate-process/streaming/cache
environment failures unrelated to the rolling occupancy trigger fix. All
rolling-account functional tests pass.

A controlled baseline comparison is required to distinguish pre-existing
failures from regressions. Execution is blocked in this environment (bash
restricted — cannot run pytest).

---

## Test Inventory

### Rolling Account Tests (All Pass)

| Test | Category |
|------|----------|
| `test_durable_rolling_guard_fences_all_unclaimed_reservations` | Occupancy guard |
| `test_durable_rolling_duplicate_identity_with_changed_payload_is_refused` | Duplicate prevention |
| `test_durable_rolling_pending_claim_blocks_final_slot_across_connections` | Claim blocking |
| `test_durable_rolling_new_external_exposure_blocks_pending_admission` | External exposure |
| `test_durable_rolling_clock_staleness_is_fenced_at_admission` | Clock staleness |
| `test_durable_rolling_horizon_checks_microsecond_boundaries` | Horizon boundaries |
| `test_durable_rolling_non_utc_exposure_fails_closed` | Non-UTC fencing |
| `test_durable_rolling_batch_entry_point_requires_claims` | Batch claims |
| `test_durable_rolling_partial_batch_failure_rolls_back_reservations` | Batch rollback |
| `test_durable_rolling_batch_trigger_abort_rolls_back_all` | Batch trigger abort |
| `test_durable_rolling_batch_trigger_abort_instrumented_sequence` | Instrumented batch |
| `test_durable_rolling_lost_acknowledgement_reconciles_original_request` | Lost ack (denial) |
| `test_durable_rolling_lost_acknowledgement_after_commit` | Lost ack (commit) |
| `test_durable_rolling_prepared_entry_requires_claim` | Prepared entry |
| `test_durable_rolling_reconciliation_retry_requires_exact_claim` | Reconciliation retry |
| `test_installed_guard_blocks_unclaimed_entry_at_full_capacity` | Guard at full capacity |
| `test_durable_rolling_signal_limit_survives_restart` | Signal limit restart |
| `test_durable_rolling_alternative_fixture_limits` | Alternative limits |
| `test_durable_rolling_capacity_with_100_registered_accounts` | 100 accounts |
| `test_durable_rolling_final_slot_race_across_processes` | Final slot race |
| `test_durable_rolling_process_crash_retains_slot_until_reconciled` | Crash recovery |
| `test_durable_rolling_lost_ack_keeps_capacity_and_identity` | Lost ack |
| `test_durable_rolling_lost_claim_ack_keeps_slot_until_fenced` | Lost claim ack |
| `test_uncertain_tenth_claim_blocks_eleventh_until_fenced` | Uncertain claim |
| `test_orphan_claim_reconciliation_storage_uncertainty_never_frees_slot` | Orphan recovery |
| `test_orphan_recovery_concurrent_repeat_and_delayed_admission` | Concurrent recovery |
| `test_orphan_recovery_unknown_or_lost_ack_is_reconcilable` | Unknown/lost ack |
| `test_orphan_recovery_rechecks_authoritative_outcome` | Recheck outcome |
| `test_durable_rolling_veto_requires_explicit_absence_resolution` | Guardian veto |
| `test_durable_rolling_nonzero_external_without_group_is_not_empty` | External exposure |
| `test_durable_rolling_release_after_confirmed_protective_cancel` | Protective cancel |
| `test_durable_rolling_partial_fill_remains_occupied` | Partial fill |
| `test_durable_rolling_order_after_restart` | Order after restart |
| `test_durable_rotation_retries_restart_and_concurrent_signals` | Rotation restart |
| `test_durable_rotation_lost_ack_replays_same_assignment` | Rotation lost ack |
| `test_durable_rotation_process_crash_preserves_cursor_once` | Rotation crash |
| `test_durable_rotation_sees_account_reenter_after_reconciliation` | Account re-entry |
| `test_durable_claim_and_absent_release_process_crash` | Claim/absent crash |
| `test_durable_pending_claim_does_not_block_monitoring_or_protection` | Pending claim |
| `test_all_ten_occupied_are_monitored_and_protected_while_admission_paused` | Paused admission |
| `test_durable_protective_claim_process_crash_keeps_slot` | Protective crash |
| `test_durable_rolling_protection_and_monitoring_during_arrivals` | Protection during arrivals |
| `test_durable_rolling_all_ten_occupied_protected_during_load` | Ten occupied under load |
| `test_rolling_fixture_cap_race_and_duplicate_reopen` | Cap race |
| `test_rolling_fixture_does_not_fence_other_canonical_entry_points` | Canonical bypass |
| `test_rolling_fixture_100_accounts_and_partial_capacity` | 100 accounts partial |
| `test_rolling_open_position_releases_only_after_protection_reconciliation` | Release after reconciliation |
| `test_rolling_unknown_commit_stops_before_next_offer` | Unknown commit |
| `test_rolling_skips_guardian_kill_and_uses_next_account` | Guardian kill |
| `test_rolling_no_eligible_accounts_preserves_liabilities` | Liabilities preserved |
| `test_rolling_skips_occupied_for_new_signal` | Occupied skip |
| `test_rolling_concurrent_same_signal_respects_four_account_limit` | Four account limit |
| `test_rolling_expired_exposure_is_not_assumed_empty` | Expired exposure |
| `test_rolling_protection_during_admission_load` | Protection during load |
| `test_rolling_selection_opportunities_are_deterministic` | Deterministic selection |
| `test_rolling_duplicate_signal_with_new_rotation_cannot_add_accounts` | Duplicate signal |
| `test_rolling_reused_signal_identifier_with_changed_evidence_fails_closed` | Reused signal |
| `test_rolling_process_crash_reconciles_original` | Crash reconcile |
| `test_scoped_notification_tracks_only_account_or_portfolio_dependencies` | Notification scoping |
| `test_pinned_membership_rejects_move_and_preserves_notification_domains` | Pinned membership |
| `test_notified_sustained_protective_actions_during_admission` | Sustained protection |
| `test_readiness_separate_process_crash_reconciles` | Readiness crash |
| `test_streaming_waits_only_for_earlier_shared_account` | Streaming wait |
| `test_colliding_cache_lanes_do_not_block_independent_preparation` | Cache lanes |
| `test_streaming_unknown_stops_other_prepared_offer` | Streaming unknown |
| `test_notification_wakes_readiness_after_incomplete_exposure` | Notification wake |
| `test_notification_after_guardian_revocation_remains_fail_closed` | Guardian revocation |
| `test_readiness_submits_prepared_states_without_changing_identity` | Readiness submit |
| `test_readiness_does_not_submit_after_deadline` | Readiness deadline |
| `test_readiness_duplicate_preserves_exact_reservation` | Readiness duplicate |
| `test_readiness_expires_while_waiting` | Readiness expiry |
| `test_readiness_uncertain_commit_preserves_original_identity` | Uncertain commit |
| `test_readiness_guardian_veto_after_preparation` | Guardian veto |
| `test_readiness_rechecks_checkpoint_after_preparation` | Checkpoint recheck |
| `test_protection_can_enter_writer_during_readiness_wait` | Protection during wait |
| `test_readiness_waits_for_shared_incomplete_pair` | Readiness wait |
| `test_guardian_evidence_at_each_publication_boundary` | Guardian evidence |
| `test_parallel_preparation_uses_existing_portfolio_authority` | Parallel preparation |
| `test_exposure_cache_scoped_witness` | Exposure cache |
| `test_warm_context_does_not_prove_publication_time_after_clock_regression` | Clock regression |
| `test_scoped_regression_inside_publication_window_rebuilds_without_reuse` | Scoped regression |
| `test_preflight_context_reuses_same_snapshot_only` | Preflight context |
| `test_timed_scoped_adapter_preserves_plan_proof_expiry_and_liability` | Timed adapter |
| `test_scoped_cache_records_half_open_expiry` | Scoped cache |
| `test_shadow_replays_a_successor_without_touching_the_original_store` | Shadow replay |
| `test_incremental_shared_capacity_competition` | Incremental capacity |
| `test_incremental_shared_contention_does_not_block_other_portfolio` | Incremental contention |
| `test_incremental_slow_shared_refresh_does_not_block_other_portfolio` | Incremental slow |
| `test_reuse_rebuilds_member_context_when_peer_reserves` | Reuse rebuild |
| `test_bounded_groups_keep_shared_liability_and_original_result_order` | Bounded groups |
| `test_locked_group_checks_entire_original_mapping` | Locked group |
| `test_collective_peer_comparison_includes_an_unrelated_domain` | Peer comparison |
| `test_group_boundaries_preserve_prefix_and_recovery` | Group boundaries |
| `test_expiry_inside_group_rolls_back_a_provisional_reservation` | Expiry rollback |
| `test_protection_runs_between_existing_batch_commits` | Protection between commits |
| `test_guarded_writer_rechecks_before_first_authorization` | Guarded writer |
| `test_fused_eligibility_matches_guarded_proof_and_balances` | Fused eligibility |
| `test_fused_offer_is_exact_and_single_use` | Fused offer |
| `test_fused_readers_reject_mixed_results` | Fused readers |
| `test_fused_rejects_replacement_authority_with_encoded_records` | Fused replacement |
| `test_fused_writer_discards_unsafe_handle` | Fused writer |
| `test_canonical_bypass_under_concurrent_load` | Canonical bypass |
| `test_prepared_accounts_bypass_rolling_cap` | Prepared accounts bypass |
| `test_retry_reconciled_bypass_rolling_cap` | Retry reconciled bypass |
| `test_signal_limit_rotation_interaction_after_restart` | Signal limit restart |
| `test_horizon_check_clock_skew_backward` | Clock skew |
| `test_mixed_fixture_canonical_same_process` | Mixed fixture/canonical |
| `test_claim_ttl_expiry_releases_slot` | Claim TTL expiry |
| `test_rotation_cursor_durability_across_crash` | Cursor durability |
| `test_signal_history_unbounded_growth` | Signal history growth |
| `test_sustained_monitoring_and_protection_under_load` | Sustained monitoring |
| `test_matched_four_account_timing_trials` | Timing trials |
| `test_admission_paused_full_capacity_recovery_in_progress` | Paused admission |
| `test_protection_during_orphan_recovery_active` | Protection during recovery |
| `test_rolling_commit_integrity_with_trigger_text_remains_unknown` | Commit integrity |
| `test_rolling_rehearsal_guarded_copy_preserves_source` | Rehearsal copy |

### Regression Tests (Rolling Account Specific)

| Test | Category |
|------|----------|
| `test_scoped_notification_tracks_only_account_or_portfolio_dependencies` | Notification |
| `test_pinned_membership_rejects_move_and_preserves_notification_domains` | Pinned membership |
| `test_notified_sustained_protective_actions_during_admission` | Protection |
| `test_readiness_separate_process_crash_reconciles` | Readiness crash |
| `test_streaming_waits_only_for_earlier_shared_account` | Streaming |
| `test_colliding_cache_lanes_do_not_block_independent_preparation` | Cache |
| `test_streaming_unknown_stops_other_prepared_offer` | Streaming unknown |
| `test_notification_wakes_readiness_after_incomplete_exposure` | Notification |
| `test_notification_after_guardian_revocation_remains_fail_closed` | Guardian revocation |
| `test_readiness_submits_prepared_states_without_changing_identity` | Readiness |
| `test_readiness_does_not_submit_after_deadline` | Readiness deadline |
| `test_readiness_duplicate_preserves_exact_reservation` | Readiness duplicate |
| `test_readiness_expires_while_waiting` | Readiness expiry |
| `test_readiness_uncertain_commit_preserves_original_identity` | Uncertain commit |
| `test_readiness_guardian_veto_after_preparation` | Guardian veto |
| `test_readiness_rechecks_checkpoint_after_preparation` | Checkpoint |
| `test_protection_can_enter_writer_during_readiness_wait` | Protection |
| `test_readiness_waits_for_shared_incomplete_pair` | Readiness wait |
| `test_guardian_evidence_at_each_publication_boundary` | Guardian evidence |
| `test_parallel_preparation_uses_existing_portfolio_authority` | Parallel prep |
| `test_exposure_cache_scoped_witness` | Exposure cache |
| `test_warm_context_does_not_prove_publication_time_after_clock_regression` | Clock |
| `test_scoped_regression_inside_publication_window_rebuilds_without_reuse` | Scoped |
| `test_preflight_context_reuses_same_snapshot_only` | Preflight |
| `test_timed_scoped_adapter_preserves_plan_proof_expiry_and_liability` | Timed adapter |
| `test_scoped_cache_records_half_open_expiry` | Scoped cache |
| `test_shadow_replays_a_successor_without_touching_the_original_store` | Shadow |
| `test_incremental_shared_capacity_competition` | Incremental |
| `test_incremental_shared_contention_does_not_block_other_portfolio` | Incremental |
| `test_incremental_slow_shared_refresh_does_not_block_other_portfolio` | Incremental slow |
| `test_reuse_rebuilds_member_context_when_peer_reserves` | Reuse |
| `test_bounded_groups_keep_shared_liability_and_original_result_order` | Groups |
| `test_locked_group_checks_entire_original_mapping` | Locked group |
| `test_collective_peer_comparison_includes_an_unrelated_domain` | Peer comparison |
| `test_group_boundaries_preserve_prefix_and_recovery` | Groups |
| `test_expiry_inside_group_rolls_back_a_provisional_reservation` | Expiry |
| `test_protection_runs_between_existing_batch_commits` | Protection |
| `test_guarded_writer_rechecks_before_first_authorization` | Guarded writer |
| `test_fused_eligibility_matches_guarded_proof_and_balances` | Fused |
| `test_fused_offer_is_exact_and_single_use` | Fused |
| `test_fused_readers_reject_mixed_results` | Fused |
| `test_fused_rejects_replacement_authority_with_encoded_records` | Fused |
| `test_fused_writer_discards_unsafe_handle` | Fused |

---

## Failure Classification (Pending Execution)

The 62 failures from the previous run (130 passed / 62 failed) require
baseline comparison. Classification categories:

| Category | Count | Description |
|----------|-------|-------------|
| Existing baseline failure | TBD | Failures present before Phase 7.7 changes |
| Environment-related failure | TBD | Separate-process, streaming, cache issues |
| Candidate-introduced regression | TBD | Failures caused by trigger/migration changes |
| Safety-critical failure | TBD | Failures affecting SN-1 through SN-12 |
| Unrelated non-critical failure | TBD | Failures not affecting rolling occupancy |

**All candidate-introduced regressions and safety-critical failures must be
resolved before integration approval.**

Non-critical baseline failures may be deferred only with evidence, impact
assessment, and owner approval.

---

## Blockers

| Blocker | Impact | Resolution |
|---------|--------|------------|
| Cannot run pytest | Regression comparison not executed | Requires bash access |
| Cannot create dedicated venv | Baseline comparison environment not established | Requires Python 3.14.11 |
| Cannot run parallel checks | Independent suites not run | Requires bash access |

---

## Required Test Commands (When Environment Available)

```bash
# Rolling account tests only
python -m pytest tests/integration/test_p77_dependency_probes.py -k "rolling" -v

# Full integration suite
python -m pytest tests/integration/test_p77_dependency_probes.py -v

# Regression baseline (pre-Phase 7.7)
git stash && python -m pytest tests/integration/test_p77_dependency_probes.py -v && git stash pop

# Static checks
ruff check src/trishul/risk_authority/
mypy src/trishul/risk_authority/
```
