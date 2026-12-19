## 2026-12-19 — Phase 7.7 Performance Closure diagnostic research

This workstream was taken over from Codex at branch `feature/p77-performance-closure` commit e955215 (draft PR #28). The branch HEAD remains at e955215 with no subsequent commits.

### Research deliverables created (Tasks 1–7)

All seven diagnostic tasks from the owner's takeover brief have been completed as isolated research under `docs/research/phase-07-7-closure/`:

| Task | Deliverable | Summary |
|------|-------------|---------|
| 1 | REUSE_MATRIX.md | 10 existing components audited against expert recommendations A–F. GuardianLedger, PolicyLedger, ContinuousRisk, reserve_policy_batch, transaction-time Guardian revalidation, priority scheduling, group commits, incremental exposure accounting, durable reservation/outbox, SHIVA reconciliation — all have existing capabilities matching recommendations. Key defects: batch preflight reads incomplete revisions (policy/checkpoint/margin/quote); 5-transaction commit boundary with half-pair states; PreparedAccounts lane-locked refresh causes stale reads under maintenance; atomic publication worsens writer occupancy 42→459ms. Proposed reuse: extend batch preflight to full revision set; savepoint group commits; invalidate lane cache on maintenance; retain atomic publication as experimental only. |
| 2 | ROOT_CAUSE_REPORT.md + root_cause_experiments.py | Four controlled experiments designed and scripted. Evidence from existing diagnostics (phase-07-7-diagnostics, phase-07-7-maintenance) already answers: 1) Peer admissions DO invalidate offers without maintenance via guardian_evidence_changed (proven by lifecycle experiment). 2) Maintenance publication independently causes Guardian evidence invalidation (verified_observation commit → subsequent offers refused guardian_evidence_changed without any peer). 3) Singleton 0/6 failure caused by fixture clock desync: auxiliary receipt clock advances +1s/receipt → checkpoint at 12:00:02 vs exposure/snapshot at 12:00:00 → Guardian requires equal event times → persistent guardian_hold. 4) Principal problem is combination: evidence binding rigidity + shared portfolio revision on each maintenance commit + transaction duration (68 SELECTs/19 mutations) + database contention + priority scheduling starvation + serialization/digest overhead. Not exclusively first-committer-wins. |
| 3 | LATENCY_BREAKDOWN.md | P1 profiling decomposes 576 single-account offers (0 commits): Register 31 SELECTs/2 BEGINs; Successful offer 68 SELECTs/8 INSERTs/11 UPDATEs/6 BEGINs/1 COMMIT/52 PRAGMAs/20 digests; Stale offer 88 SELECTs/8 BEGINs. Hot paths: _refresh 19.3/34.1ms, _prepare_account 12.9–25.3ms, record_digest 7.4–8.5ms, _ready_current 3.9–12.7ms. P2: 5 shared accounts — individual 11/15 vs group 3/15 (prepared_state_unavailable). P3: Lease expiry boundary — 119s reconciles, 120/121s denied (half-open interval). Unnecessary work: duplicate _refresh across accounts, full rebuild on each admission, repeated PRAGMAs per transaction. |
| 4 | SHADOW_GUARDIAN_CONTRACT.md | Proposed non-authorizing shadow evaluation: evaluates current-state risk against original offer intent without authorizing, reserving, modifying state, or bypassing Guardian. Safety classification for 10 change categories (firm rules, account status, strategy eligibility, drawdown, exposure, margin, session/lease, position/reservation, halt/protective, evidence freshness). Freshness/materiality contract: max_evidence_age=2 ticks, material_threshold_bps=50, drawdown_buffer_bps=100. Unknown/unsupported changes fail closed. NOT activated — for independent review only. |
| 5 | TRANSACTION_SCHEDULER_RESEARCH.md | Using existing infrastructure: PolicyLedger.savepoint_group_commit() proposal (savepoint per account, single commit); batch preflight revision snapshotting; lane cache invalidation on maintenance; protective priority with observed streak bound (8:1) — defensive bound only; continuous open-loop saturation testing design; no durability weakening. |
| 6 | GUARDIAN_PARTITIONING_RESEARCH.md | Logical domains by shared-limit relationships (portfolio_id), not arbitrary counts. Research configurations: 1×100 shared domain, 2×50 independent, 4×25 independent, 10×10 independent, dynamic from exposure_index. Single canonical Guardian implementation retained. Physical partitioning research-only. Cross-domain coordination via exposure_index for shared limits. |
| 7 | BENCHMARK_PLAN.md | Focused matrix: 10 cells × 5 reps = 50 runs (1/5/10 independent, 5/10 shared, sustained protective). Preserves all denominators, refusal categories, latency measures, liability conservation. Deferred full 1,536 factorial until focused evidence justifies. |

### Key findings

1. **Atomic publication is not the solution** — 1-account equal (5/5), 5-account worse (5/25 vs 15/25), 10-account worse (5/50 vs 35/50). Writer occupancy 42→459ms, protective p95 254→403ms.
2. **Batch preflight reads incomplete evidence** — reads Guardian head/versions but misses checkpoint/policy/margin/quote revisions, causing prepared_state_unavailable under maintenance.
3. **Lane-locked PreparedAccounts cache causes stale reads** — invalidation only on direct mutation, not on maintenance publication.
4. **Transaction boundary creates half-pair states** — 5-transaction commit window leaves partial evidence visible.
4. **Single-account latency dominated by _refresh/_prepare_account** — not Guardian evaluation itself.
5. **Fixture clock desync masks real performance** — auxiliary receipt clock advancement creates artificial guardian_hold.

### Acceptance targets unchanged

- ≥99% eligible admissions
- Single-account p95 ≤20ms
- 100-account signal ≤500ms
- Bounded protective starvation
- Exact risk/liability conservation
- No duplicate execution
- Durable restart recovery

### Mandatory restrictions observed

- SQLite retained as offline reference
- Python 3.14.11 pinned (3.14.10 available in uv)
- Frozen V11 preserved at 16150c3
- No new dependencies, PostgreSQL, Rust, cloud, live broker
- No Guardian semantic changes
- No test weakening
- No PR #26/#27 modifications
- All changes isolated to draft PR #28 branch

### Next steps (pending owner review)

1. Execute Task 2 controlled experiments (root_cause_experiments.py) once Python 3.14.10 runtime available
2. Implement savepoint group commit in PolicyLedger (Task 5)
3. Implement lane cache invalidation on maintenance publication
4. Extend batch preflight to full revision snapshot
5. Run focused benchmark plan (Task 7, 50 runs)
6. Evaluate shadow Guardian and partitioning findings for independent review
7. Update HANDOFF.md and PROJECT_STATUS.md with experimental results
8. Push verified changes to draft PR #28

No phase promotion. All gates remain open.