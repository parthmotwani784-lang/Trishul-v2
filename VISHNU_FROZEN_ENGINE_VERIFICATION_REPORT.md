# VISHNU Frozen Engine Verification Report (V2)

> Follow-up from 40426da: [session-gap and resolved-plan identity correction](VISHNU_EXPERIMENT_IDENTITY_CORRECTION_REPORT.md).
> Twenty new behavioral cases pass with all prior tests; total 373 source / 143
> installed-wheel tests. Frozen V11 at 16150c3 and its checkpoint format are unchanged.

> Historical evidence; see [independent corrections and qualification](VISHNU_INDEPENDENT_REVIEW_REPORT.md).
> Startup self-hashing was insufficient. The corrected adapter checks 19 imported
> module hashes against Git-derived 16150c3 pins, including installed-wheel execution.

**Stage:** V2 — Frozen V11 integration
**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Verified baseline:** eb60f493d304a03419e8dfd3364adc8162a50f59
**Tests:** test_v11_adapter: 10 passed

## 1. Purpose

V2 integrates the frozen V11 engine read-only through a typed VISHNU adapter: frozen engine provenance verification, deterministic seeds, reproducible experiment identity, preserved frozen engine inputs/outputs/semantics/tests. No engine rewrite, no duplicate strategy generation, no VISHNU-lite, no frozen-V11 modification.

## 2. Checkpoint reconciliation (mandatory architectural correction 1)

The Stage V0 implementation plan referenced frozen V11 checkpoint `d4a88159fd6e4e910d8ea33097a8aeb33a91640f`. Git verification:

- `d4a88159fd6e4e910d8ea33097a8aeb33a91640f` — commit object exists in repository history.
- `16150c3` — commit object exists; subject "research: finalize and freeze V11 job interface" (the freeze commit).
- `git merge-base --is-ancestor d4a88159fd6e4e910d8ea33097a8aeb33a91640f 16150c3` — **true**: `d4a88159` is a pre-freeze ancestor of `16150c3`.
- Canonical references: HANDOFF.md ("canonical V11 at `16150c3`"), PR #24 note ("the four shared V11 sources match PR #19 at `16150c3`"), accepted PR #25 baseline.

**Reconciliation:** the V2 adapter is pinned to `16150c3` (`FROZEN_V11_COMMIT = "16150c3"`), the canonical frozen V11 checkpoint. `d4a88159` is recorded as the pre-freeze ancestor referenced by the Stage V0 plan. No algorithm was silently selected or substituted.

## 3. Components

### `src/vishnu/adapters/v11_adapter.py`

- `V11FrozenEngine` — read-only wrapper delegating to the existing Night Backtester V11 engine adapter (`V11ResearchEngine.run_research_job()` via baseline `research/backtesting` contracts: `ScreenWindow`, `ResearchJob`, `pipeline_v6`, `validation_v8`, `economic_simulator`, `trade_analytics`, `scalable_screen`). VISHNU preserves frozen engine inputs, outputs, and semantics; never copies, ports, or alters frozen V11 source.
- `compute_engine_provenance()` — reads the ten frozen V11 modules (`research_job`, `research_factory`, `shared_features`, `strategy_v5`, `strategy_v6`, `scalable_screen`, `validation_v8`, `pipeline_v6`, `economic_simulator`, `trade_analytics`), SHA-256 hashes each, binds them to commit `16150c3`, returns a 64-hex provenance hash.
- `verify_engine_provenance()` — recomputes provenance and raises on any drift (module hash change or commit change); drift detection verified in tests.
- `run_qualification_job()` — typed qualification job over the frozen engine; deterministic seeds; reproducible experiment identity (same inputs → same experiment identity; changed input → changed identity).
- Checkpoint directory is created under the caller-supplied path (no dependency on Night Backtester's `.night_backtester/checkpoints`); adapter works without Night Backtester.

## 4. Verification

- 10 V2 tests pass: provenance structure (10 module hashes + 64-hex hash), determinism across runs, `verify_engine_provenance` detects drift, experiment identity deterministic across runs and changes when inputs change, empty-strategies handling, smoke test via `run_qualification_job` with a caller-supplied checkpoint directory.
- Frozen V11 regression preservation (matrix case 18): adapter unchanged; `test_v11_final.py`/`test_v11_freeze.py` baseline tests are not modified by VISHNU.

## 5. Preservation statement

- No frozen V11 source, parameters, fixtures, behavior, or freeze manifest modified.
- No legacy TRISHUL or ROLEX strategy engine imported.
- No alternative engine or duplicate strategy generation implemented.
- A genuine incompatibility would have been documented here and the integration path stopped; none was found — the adapter delegates to the frozen engine without modification.
