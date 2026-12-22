# Phase 7.7 implementation sequence for review

The independent follow-up on draft PR #28 delivered synthetic experiments, measurements and source corrections. The runtime authority remains at the reviewed candidate. Results are in the [cause report](ROOT_CAUSE_REPORT.md) and [latency breakdown](LATENCY_BREAKDOWN.md).

1. Keep the original benchmark plus a separate synchronized-fixture control. The historical exposure-time mismatch and current request-snapshot mismatch have independent counterfactuals. Review which synthetic request producer should issue a new coherent snapshot. Preserve every original offer and its outcome when comparing the fixture variants.
2. Investigate measured repeat preparation. Start with cache hit checks under stable revisions and audit each caller of `_refresh`, `_prepare_account` and `_ready_current`. Preserve the refresh before `PreparedAccounts.reserve_independent()`, and preserve the account, portfolio and baseline revision checks. Use the same committed evidence cut for any combined read.
3. Investigate the existing transaction paths. Compare single-account jobs and existing shared-transaction group jobs at matched preparation boundaries. The group-size parameter is ineffective at this revision. Present any proposal that changes group boundaries with its ordering, liability, uncertainty, recovery and protection implications. A savepoint inside an open transaction does not yield SQLite's writer lock.
4. Keep one Guardian implementation and measure actual account and shared dependencies before proposing changes to scheduling. Run read-only current-state comparisons through the canonical Guardian and record them alongside the original terminal outcome.
5. In an owner-coordinated window, rerun the focused cohorts and add bounded protection and restart checks. Expand to 25/50/100 only after reviewing the focused evidence. Measure the 100-account target directly.

## Decisions requiring owner approval

| Decision | Required evidence |
| --- | --- |
| Change authorization, evidence admission, rebind or retry semantics | Reviewed decision record, original offer identity, exact admissible changes, guarded fail-closed cases and recovery tests. Cached Guardian clearance is excluded from the implementation sequence. Transaction-time authority applies to every reservation. |
| Change batch boundaries or protection scheduling | Demonstrate deterministic eligibility and allocation, exact shared accounting, handling of uncertain commits, protection under sustained arrival and unchanged durable evidence requirements. |
| Change exposure maintenance, reconciliation scope or logical authority boundaries | Prove equivalence of risk budgets, holds, shared exposure, reconciliation and restart recovery. All accounts sharing a risk limit must remain under coordinated authority. |
| Introduce physical partitioning or change storage durability | Research and an approved architecture decision, including cross-domain invariants and physical durability evidence. |
| Start latency qualification or promote the phase | Owner-confirmed isolation and evidence against every Phase 7.7 target. |
