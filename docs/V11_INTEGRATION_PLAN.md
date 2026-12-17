# V11 Frozen Engine Integration Plan

## Goal
Replace the V10 bridge and mock engines in the Night Backtester with the authoritative V11 frozen research engine from Codex (commit 16150c3), while preserving the orchestration layer, compute providers, persistence, and morning reports.

## Architecture
The Night Backtester remains the orchestration layer. It now calls `run_research_job()` from the V11 frozen engine for the core research pipeline (screening → economic replay → validation). The V11 engine contains VISHNU strategy generation, Shared Feature Factory, screening, economic backtesting, and validation.

Key integration points:
- `ResearchJob` dataclass → Night Backtester job queue
- `run_research_job()` iterator → orchestrator pipeline stages
- `to_record()` / `from_record()` → checkpoint/resume serialization
- V11's `ScreenWindow`, `FeatureTape`, `ComposedStrategy` → internal types

## Tech Stack
- Python 3.14.11 (pinned, matching V11)
- pydantic 2.14.4, pyarrow 26.0.1, duckdb 2.0.1, tzdata 2026.6 (pinned to V11 versions)
- pytest 9.2.0, ruff 0.17.7, mypy 2.4.1, hypothesis 6.100.0

## Spec References
- V11 frozen engine: `trishul_v2_v11/research/backtesting/research_job.py`
- V11 interface docs: `trishul_v2_v11/docs/research/backtesting/V11_FROZEN_INTEGRATION_INTERFACE.md`
- Night Backtester contracts: `src/night_backtester/contracts/research.py`, `checkpoint.py`

## Global Constraints
- Do NOT modify the frozen V11 engine (read-only)
- Do NOT duplicate research engines (reuse V11 directly)
- Do NOT access historical data (synthetic fixtures only)
- Do NOT interfere with Phase 7.7
- Maintain Python 3.14.11 compatibility
- Local/offline execution as default, Kaggle optional
- VISHNU must remain standalone

## Review Focus
1. **Job ID determinism**: ResearchJob.job_id must be deterministic SHA-256 of strategy+dataset+config
2. **Checkpoint resume**: from_record() must reject manifest/source mismatches
3. **Holdout isolation**: Validation must never expose sealed holdout results
4. **No automatic promotion**: eligible_for_review ≠ approved
5. **Resource bounds**: max_replays, candidate limits enforced by V11

---

### Task 1: Update pyproject.toml to pin V11-compatible dependencies

**Files:**
- Modify: `pyproject.toml`

**Interfaces:**
- Consumes: V11 frozen engine pinned versions
- Produces: Compatible lockfile

- [ ] Step 1: Update dependencies to match V11 exactly (pydantic==2.14.4, pyarrow==26.0.1, duckdb==2.0.1, tzdata==2026.6)
- [ ] Step 2: Add V11 research engine as editable dependency (path to trishul_v2_v11)
- [ ] Step 3: Run `uv lock` to regenerate lockfile
- [ ] Step 4: Verify install with `pip install -e .`

---

### Task 2: Create V11 engine adapter module

**Files:**
- Create: `src/night_backtester/engine/v11_adapter.py`
- Modify: `src/night_backtester/engine/__init__.py`

**Interfaces:**
- Consumes: V11 `ResearchJob`, `run_research_job`, `ScreenWindow`, `FeatureTape`, `ComposedStrategy`, `Instrument`, `AccountConfig`, `Bar`, `SessionGap`
- Produces: `V11ResearchEngine` class with `execute_job()`, `create_job_from_night_backtester()`, `translate_outcome()`

- [ ] Step 1: Write failing test for adapter creation and job execution
- [ ] Step 2: Implement `V11ResearchEngine` wrapper around `run_research_job()`
- [ ] Step 3: Implement translation from Night Backtester contracts → V11 types
- [ ] Step 4: Implement translation from V11 results → Night Backtester `ResearchOutcome`
- [ ] Step 5: Run test to verify adapter works

---

### Task 3: Replace mock engines with V11 adapter in orchestrator

**Files:**
- Modify: `src/night_backtester/orchestrator.py`
- Modify: `src/night_backtester/engine/__init__.py` (remove mock engines from default)

**Interfaces:**
- Consumes: `V11ResearchEngine` from Task 2
- Produces: Orchestrator stages 4-8 (screening, backtest, optimization, validation) now use V11

- [ ] Step 1: Update `OrchestratorConfig` to accept `use_v11_engine: bool = True`
- [ ] Step 2: Replace `_stage_screening`, `_stage_backtesting`, `_stage_validation` with V11 engine calls
- [ ] Step 3: Remove placeholder backtest results from LocalProvider.wait()
- [ ] Step 4: Update `_stage_optimization` to use V11 parameter search
- [ ] Step 5: Run existing tests to verify integration

---

### Task 4: Implement checkpoint/resume with V11 job records

**Files:**
- Modify: `src/night_backtester/ports/persistence_impl.py` (SQLiteCheckpointStore)
- Modify: `src/night_backtester/ports/persistence.py` (add V11 job record types)
- Modify: `src/night_backtester/ports/compute.py` (LocalProvider to use V11 job execution)

**Interfaces:**
- Consumes: V11 `ResearchJob.to_record()`, `ResearchJob.from_record()`
- Produces: Checkpoint store saves V11 job records; LocalProvider executes via `run_research_job()`

- [ ] Step 1: Add V11 job record serialization to checkpoint store
- [ ] Step 2: Implement `LocalProvider.execute_v11_job()` using `run_research_job()` iterator
- [ ] Step 3: Add retry logic with `max_retries` and timeout handling
- [ ] Step 4: Implement interrupted-session recovery (resume from checkpoint)
- [ ] Step 5: Write test for interruption/resume cycle

---

### Task 5: Implement dataset/config-aware deduplication

**Files:**
- Modify: `src/night_backtester/orchestrator.py` (`_stage_deduplication`)
- Modify: `src/night_backtester/ports/persistence_impl.py` (DuckDBResearchMemory)

**Interfaces:**
- Consumes: V11 `semantic_fingerprint()` and `configuration_digest`
- Produces: Deduplication uses V11 fingerprints, not Night Backtester SHA-256

- [ ] Step 1: Add V11 fingerprint computation to adapter
- [ ] Step 2: Update deduplication stage to use V11 semantic fingerprints
- [ ] Step 3: Store V11 configuration digests in memory for config-aware deduplication
- [ ] Step 4: Write test for deduplication across cycles

---

### Task 6: Implement deferred-job scheduling and job queue integration

**Files:**
- Modify: `src/night_backtester/ports/persistence_impl.py` (SQLiteJobQueue)
- Modify: `src/night_backtester/orchestrator.py` (job submission flow)

**Interfaces:**
- Consumes: V11 `ResearchJob` with `expected_candidates`, `max_replays`
- Produces: Job queue stores V11 jobs; orchestrator submits batches respecting replay budget

- [ ] Step 1: Add V11 job fields to job queue schema
- [ ] Step 2: Implement deferred job handling (re-queue with incremented retry)
- [ ] Step 3: Add time limits per job (V11 `max_replays` budget)
- [ ] Step 4: Write test for deferred job scheduling

---

### Task 7: Fix CLI and morning report for V11 integration

**Files:**
- Modify: `src/night_backtester/cli.py` (add V11 engine flag, fix synthetic dataset)
- Modify: `src/night_backtester/reporter.py` (handle V11 outcome fields)

**Interfaces:**
- Consumes: V11 `ResearchOutcome` with validation evidence
- Produces: Morning report shows V11 validation stages, eligibility labels

- [ ] Step 1: Update CLI to create V11-compatible synthetic dataset (ScreenWindow, Bar, SessionGap)
- [ ] Step 2: Add `--use-v11-engine` flag (default True)
- [ ] Step 3: Update reporter to render V11 validation evidence (folds, monte_carlo, sensitivity, stress)
- [ ] Step 4: Ensure zero-candidate report still generates correctly

---

### Task 8: End-to-end verification test

**Files:**
- Create: `tests/test_v11_integration.py`

**Interfaces:**
- Consumes: Full Night Backtester stack with V11 engine
- Produces: Test evidence for PR

- [ ] Step 1: Write test for full local synthetic cycle (10 candidates)
- [ ] Step 2: Write test for interruption/resume (kill mid-cycle, restart)
- [ ] Step 3: Write test for deduplication (run twice, second run avoids duplicates)
- [ ] Step 4: Write test for nonempty morning report generation
- [ ] Step 5: Run all tests and verify pass

---

### Task 9: Create HANDOFF.md and push branch

**Files:**
- Create: `HANDOFF.md`
- Git: Push night-backtester branch, create draft PR

**Interfaces:**
- Produces: Handoff document with test evidence, known limitations, integration notes

- [ ] Step 1: Write HANDOFF.md with integration summary, test results, open items
- [ ] Step 2: Commit all changes
- [ ] Step 3: Push branch to origin
- [ ] Step 4: Create draft PR with test evidence

---