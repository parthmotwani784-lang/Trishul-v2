# VISHNU Implementation and Qualification Plan — V11

> 2026-12-27 continuation: the owner explicitly authorized V1–V6 independent review,
> defect correction and independently achievable V7–V8 offline work from cfe0303.
> Historical design stop points below are retained as chronology. Current evidence:
> [independent review report](VISHNU_INDEPENDENT_REVIEW_REPORT.md), corrected acceptance
> matrix and remaining gates. No operational activation or phase promotion follows.

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — V1–V8 acceptance criteria, lifecycle, safety invariants, qualification matrix (V11)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V11: the V1–V8 implementation and qualification plan for VISHNU Stage V0 deliverables. Design document only — no product code. Defines acceptance criteria, lifecycle, data-leakage prevention, approval/artifact integrity, safety invariants, synthetic offline qualification matrix (25 cases), resource requirements, independent vs gated work, and unresolved decisions. All claims mapped to baseline file paths/classes/contracts/tests.

## 2. Scope V1–V8 (design documents already authored)

| Doc | Version | Content | Status |
|---|---|---|---|
| `VISHNU_EXISTING_CAPABILITY_AUDIT.md` | V0 | Stage V0 capability inventory (~38 capabilities) | Complete |
| `VISHNU_REUSE_MATRIX.md` | V1 | Dependency graph + existing vs missing capability inventory | Complete |
| `VISHNU_RESEARCH_ARCHITECTURE.md` | V2 | Current + proposed architecture, frozen-engine boundary | Complete |
| `VISHNU_DATASET_AND_FEATURE_QUALIFICATION_DESIGN.md` | V3 | Dataset/feature qualification design | Complete |
| `VISHNU_FROZEN_V11_INTEGRATION_DESIGN.md` | V4 | Feature/engine integration + adapters (design only) | Complete |
| `VISHNU_SCREENING_AND_VALIDATION_DESIGN.md` | V5 | Screening/validation design | Complete |
| `VISHNU_ROBUSTNESS_AND_PROP_FIRM_COMPATIBILITY.md` | V6 | Robustness/prop-firm compatibility design | Complete |
| `VISHNU_STRATEGY_ARTIFACT_AND_APPROVAL_DESIGN.md` | V7 | Artifact/approval lifecycle design | Complete |
| `VISHNU_NIGHT_BACKTESTER_AND_RUNTIME_INTEGRATION_PLAN.md` | V8 | Night Backtester/A24 integration plan | Complete |
| `VISHNU_CONFIGURATION_INTERFACE.md` | V9 | Configuration interface inventory | Complete |
| `VISHNU_IMPLEMENTATION_AND_QUALIFICATION_PLAN.md` | V10 | This document — plan, acceptance criteria, matrix | This document |

## 3. Acceptance criteria (Stage V0)

1. **No product code before owner design approval** — only the 11 design documents + ZIP + SHA256SUMS manifest exist for Stage V0.
2. **No frozen V11 modification** — V11 frozen at `d4a88159fd6e4e910d8ea33097a8aeb33a91640f`; adapters reference V11 only, never copy/port/alter.
3. **No TRISHUL/ROLEX modification** — baseline files read-only; ROLEX not imported.
4. **No historical archive access** — no scans, reads, writes, or repairs of the active historical archive; synthetic datasets only (max 10,000 rows bound).
5. **No broker connectivity** — no orders, credentials, demo/live orders, simulated production activation.
6. **No dependency changes** — `.python-version` 3.14.11, `pyproject.toml`, `uv.lock` unchanged vs baseline `eb60f493`.
7. **No push/merge/reset/force-push** — worktree remains local on branch `feature/vishnu-strategy-qualification`.
8. **No duplication of existing functionality** — VISHNU reuses research factory, scalable_screen, research_job, validation_registry, A24 registry/runtime, Night Backtester orchestrator unchanged.
9. **No automatic phase advancement** — owner approval required before V1–V6 implementation.
10. **Synthetic offline qualification matrix (25 cases)** — all cases run on disposable synthetic datasets before claiming Stage V0 complete.

## 4. Lifecycle (Stage V0 → V6)

```
Stage V0 (now):      audit + 11 design docs + ZIP + manifest → STOP → owner approval
Owner approval:      gate before any product code
Stage V1–V8 (gated): implement per approved designs, per-doc acceptance criteria
                     (no V1–V6 work before approval; V0 = design only)
```

V1–V6 map to docs V1–V6 above; V7–V10 are design-layer docs (architecture, artifact/approval, integration, configuration) with no separate implementation phase beyond their design content. Qualification matrix case coverage applies across V1–V6 implementation.

## 5. Data leakage prevention (implementation must enforce)

1. **Chronological separation only** — `partitions()` strict boundaries with purge/embargo; `walk_forward()` anchored/rolling; folds non-overlapping, max 8, `decision_start` boundary enforced.
2. **No future-bar access** — causal completed-bar aggregation (`CompletedBarAggregator`); `available_at <= cutoff` enforced; timestamp/timezone UTC.
3. **No full-dataset preprocessing leakage** — preprocessing fit per partition only; deterministic preprocessing (Decimal precision 80).
4. **No OOS retraining** — no repeated tuning of same candidate on OOS then reclassified as untouched evidence.
5. **No duplicate substitution** — `semantic_fingerprint` dedups; `duplicate_candidate` rejected; missing features deferred, never substituted.
6. **No silent indicator substitution** — strategy parameter identity via `configuration_digest`; exact higher-timeframe source union, fail-closed.
7. **Holdout integrity** — `ValidationRegistry` one-shot consume; immutable triggers forbid update/delete.
8. **Artifact digest integrity** — `BatchCheckpoint` resume fails on candidate order/identity/payload digest mismatch; `StrategyRegistry` rejects identity/configuration mismatch.
9. **Calendar truthfulness** — unknown closures = unqualified; never fabricate calendar evidence.
10. **No synthetic profitability claims** — synthetic datasets never imply real qualification or profitability.

## 6. Approval and artifact integrity

1. Artifact identity = SHA-256 of canonical artifact JSON; any field change → new artifact_id.
2. Approval requires digest match (`StrategyRegistry.approve` requires `row[0] == strategy.configuration_digest`).
3. Reviewer ≠ proposer; reviewer in trusted reviewer set.
4. Deployment ∈ {shadow, active}; `suspended` research-level only.
5. Stale approval rejected on digest mismatch.
6. `LiveRuntime` admits only `active` approvals; `entry_fence` serializes activation/revocation.
7. Revocation/supersession recorded; old artifacts retained for traceability.
8. Rejected/incomplete artifacts preserved (research memory), never deleted.
9. No automatic promotion from profitable backtest to runtime activation.
10. VISHNU grants no orders/broker/financial authority.

## 7. Safety invariants (Stage V0 design, enforced at V1–V6)

1. No promotion without approval (A06/A08).
2. No holdout leakage (purge/embargo, one-shot holdout).
3. Causal only (available_at <= cutoff, UTC timestamps).
4. No broker access (VISHNU never submits orders).
5. Cold-path research (offline mocks default; synthetic datasets).
6. Content-addressed identity (digest-bound artifacts).
7. Fail closed on unknown mandatory risk inputs.
8. Protective exits retain separately authorized path (Guardian/Risk/Shiva).
9. No automatic phase advancement.
10. No dependency changes.

## 8. Synthetic offline qualification matrix (25 cases)

| # | Case | Expected outcome | Baseline contract exercised |
|---|---|---|---|
| 1 | Missing/corrupted dataset evidence | Fail closed, unqualified | `validation_registry.py`, `Dataset` validation |
| 2 | Data leakage / overlapping split boundaries | Rejected, `deferred_reason` | `partitions()`, `walk_forward()` |
| 3 | Future-bar / future-feature access | Rejected | `CompletedBarAggregator`, `available_at <= cutoff` |
| 4 | Invalid chronological ordering | Fail closed | `partitions()` strict ordering |
| 5 | Incompatible dataset and strategy configuration | Rejected | `configuration_digest` mismatch |
| 6 | Reproducible deterministic research execution | Same digest across runs | `to_record/from_record`, `reproducible_report()` |
| 7 | Equivalent candidate deduplication | `semantic_fingerprint` dedup | `scalable_screen.py` |
| 8 | Correct train/validation/OOS separation | Non-overlapping folds | `walk_forward()`, max 8 folds |
| 9 | Walk-forward configuration validation | Anchored/rolling accepted | `walk_forward()` |
| 10 | Transaction-cost assumptions and sensitivities | `stress_spreads <= 8`, >= base | `screen_batch`, `screen_windows` |
| 11 | Truthful drawdown calculations | Decimal precision 80, net vs gross | `trade_analytics.py` |
| 12 | Unsupported prop-firm rules | `unknown_or_unsupported` state | rule evidence references |
| 13 | Different account-specific compatibility outcomes | Per-account evidence | `StrategyRegistry.approve(accounts)` |
| 14 | Insufficient statistical evidence | `deferred` verdict | eligibility enum |
| 15 | Artifact digest mismatch | New artifact_id, fail closed | `BatchCheckpoint`, `StrategyRegistry` |
| 16 | Stale/forged approval evidence | Rejected, PermissionError | trusted reviewers, digest match |
| 17 | Modified strategy after qualification | New digest, stale approval invalid | immutability invariants |
| 18 | Frozen V11 behavioral preservation | Adapter unchanged | `v11_adapter.py`, `test_v11_final.py`/`test_v11_freeze.py` |
| 19 | Interrupted/failed research jobs | Checkpoint/resume resume marker | `BatchCheckpoint`, `SQLiteCheckpointStore` |
| 20 | Bounded research resource consumption | Limits 1–128 candidates, 1–64 batch | `screen_batches`, `expected_candidates` |
| 21 | Compatible Night Backtester interface | Orchestrator stages unchanged | `orchestrator.py`, `contracts/research.py` |
| 22 | Compatible dashboard/notification evidence | Read-only display fields | configuration interface classes |
| 23 | No automatic trade authorization | `LiveRuntime` active-only | `runtime.py`, `entry_fence` |
| 24 | No change to original TRISHUL/ROLEX | Baseline files read-only | worktree discipline |
| 25 | No historical archive access | Synthetic datasets only, max 10k rows | `Dataset`, `max_rows` bound |

Each case: synthetic dataset only, offline mock compute, pass/fail recorded against baseline contracts; no real-market data.

## 9. Resource requirements

- CPython 3.14.11 (`.python-version` preserved).
- Locked dependencies only (pydantic 2.14.4, pytest 9.2.0, ruff 0.17.7, mypy 2.4.1, setuptools 84.2.1, uv 0.13.14).
- Synthetic datasets: max 10,000 rows, disposable, offline.
- Compute: `LocalProvider` default; `MockKaggleProvider` optional.
- No historical archive, no Kaggle credentials, no broker connectivity, no dependency installs.

## 10. Independent vs gated work

| Independent (Stage V0, done/designed) | Gated (owner approval before V1–V6) |
|---|---|
| Capability audit | Product code implementation |
| Reuse matrix | Frozen V11 adapter integration code |
| Architecture design | Night Backtester orchestration wiring |
| Dataset/feature qualification design | Screening/validation implementation |
| Robustness/prop-firm design | Artifact/approval wiring code |
| Integration plan | Dashboard configuration code |
| Configuration interface | Qualification matrix execution against real code |
| This plan (design only) | Any V1–V6 runtime change |

## 11. Unresolved decisions (require owner resolution)

1. Daily/trailing drawdown calculation — proposed in V4 design; owner-approved fixtures needed.
2. Trusted reviewer set contents — synthetic reviewers for offline qualification; owner defines.
3. Account scope limits beyond `StrategyRegistry.approve(accounts: tuple, 1..100)` — owner confirms permitted accounts.
4. Historical archive qualification remains blocked (Phase 3 paused) — owner decides when unblocked.
5. Kaggle optional compute — owner confirms whether to enable `MockKaggleProvider`.
6. Any threshold values (profitability, Sharpe, min trades) — not invented; owner-approved research policy configuration.

## 12. Stop point

Stage V0 deliverable scope complete: 11 design documents (V0–V10), acceptance criteria, lifecycle, leakage prevention, approval/artifact integrity, safety invariants, 25-case synthetic qualification matrix, resource requirements, independent vs gated split, unresolved decisions. No product code before owner design approval. Next: build `TRISHUL_V2_VISHNU_Design_Review.zip` with the 11 `.md` docs + `SHA256SUMS` manifest, verify manifest with `sha256sum -c`, verify `.python-version`/`pyproject.toml`/`uv.lock` unchanged vs `eb60f493`, then stop and report per assignment section 18.

## 13. Implementation record (V1–V6) — appended after owner-authorized V1–V6 offline implementation

Implementation was authorized by the owner (V1–V6 offline scope) and executed as two sequential checkpoint commits on branch `feature/vishnu-strategy-qualification` from verified baseline `eb60f493d304a03419e8dfd3364adc8162a50f59`:

- `0776fa3` — preserve VISHNU Stage V0 design evidence (11 design documents + SHA256SUMS + `TRISHUL_V2_VISHNU_Design_Review.zip`)
- `6320192` — implement VISHNU V1–V6 offline qualification capability (all of `src/vishnu/` + `tests/vishnu/` + `mypy.ini`)

Verification at implementation:
- pytest tests/vishnu: **68 passed**, 0 failed, 0 skipped (per-file: test_a24_adapter 4, test_artifact 15, test_config 5, test_dataset_qualification 6, test_feature_qualification 5, test_night_backtester_adapter 5, test_readiness 4, test_robustness 7, test_screening 7, test_v11_adapter 10)
- ruff check src/vishnu tests/vishnu: **all checks passed**
- mypy --strict src/vishnu (17 files): **no issues found** (baseline research modules under `research/backtesting` excluded from VISHNU's strict surface via per-module `ignore_errors`; they are reused read-only and unmodified)
- Frozen V11 provenance bound to commit `16150c3` ("research: finalize and freeze V11 job interface"); Stage V0 plan reference `d4a88159fd6e4e910d8ea33097a8aeb33a91640f` confirmed via `git merge-base --is-ancestor` as a pre-freeze ancestor of `16150c3`
- Zero baseline, frozen-V11, Night Backtester, TRISHUL, or ROLEX files modified; no new dependencies; no push/merge/force-push/rebase

Toolchain deviation (documented): `.python-version` requires CPython 3.14.11; only CPython 3.14.10 is installed locally; all verification ran on 3.14.10 with locked dependencies.

Deliverable reports authored: `VISHNU_IMPLEMENTATION_REPORT.md`, `VISHNU_DATASET_AND_FEATURE_QUALIFICATION_REPORT.md`, `VISHNU_VALIDATION_AND_ROBUSTNESS_REPORT.md`, `VISHNU_STRATEGY_ARTIFACT_QUALIFICATION_REPORT.md`, `VISHNU_FROZEN_ENGINE_VERIFICATION_REPORT.md`, `VISHNU_FINAL_ACCEPTANCE_MATRIX.md`, `VISHNU_REMAINING_INTEGRATION_GATES.md`. Review package: `TRISHUL_V2_VISHNU_Implementation_Review.zip` + `SHA256SUMS`.

Unresolved decisions carried forward from § 11 remain open (G1–G10 in `VISHNU_REMAINING_INTEGRATION_GATES.md`); owner approval required before any phase promotion or operational integration.
