# Night Backtester PR #22 handoff

## Scope and provenance

This correction starts from `cb21e40baf21cfae995d9cca2cb4b265cfd33766` on
`night-backtester`. It uses the frozen V11 research engine and Shared Feature
Factory from `16150c3154144ebf5f742bc2393002f19b0be392`. Neither frozen
source nor PR #24 was edited. All execution in this branch is synthetic and
offline; it has no broker or promotion authority.

## Execution contract

- `create_orchestrator()` and the CLI select local V11 execution by default.
  Mock engines and mock Kaggle remain explicit test API options; the CLI does
  not expose them. There is no Kaggle connection.
- Each generated V11 candidate becomes a deterministic `ResearchJob`. The
  SQLite queue commits it before `LocalProvider` invokes `V11JobExecutor`.
  `V11JobExecutor` resumes the V11 manifest with the original executable
  strategy and runs the frozen `run_research_job()` once.
- V11 screening, economic replay, validation, eligibility and original
  strategy identity flow through a typed `ResearchOutcome`. Exact nested V11
  fractions and decimals have tagged JSON representations. DuckDB stores the
  complete outcome and morning report, including the dataset manifest.
- The job is marked complete only after the outcome is durable. A running job
  is reset to pending on process restart. Completed outcomes alone drive
  deduplication. Each dataset/config/engine semantic fingerprint can therefore
  retain a separate outcome for the same strategy.
- The morning report counts actual V11 outcomes and duplicate completed jobs,
  and uses measured V11 execution time. It does not infer validation from
  trade count or fill missing evidence with placeholder results.

## Verification

The synthetic integration test in `tests/test_orchestrator.py` interrupts a
queued local job, recreates the orchestrator, executes frozen V11, compares the
full outcome after a DuckDB round trip, checks the JSON report, verifies
completed-job deduplication, and preserves a distinct history for a changed
dataset manifest. The full Night Backtester suite is run on Windows locally
and by `.github/workflows/night-backtester.yml` on Windows and Linux for PR #22.
All 21 Night Backtester tests passed locally on Windows. Hosted run
[`50146587919`](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50146587919)
passed on Windows 2025 and Ubuntu 24.04 at implementation head `69205d8`.
The full local repository suite had 117 passing tests and two legacy installed
wheel checks failing because the branch distribution is named `night-backtester`
while those checks seek `trishul-v2`.

## Limits and next gate

These are synthetic research results. The local queue supports one synchronous
worker; concurrent process arbitration, physical power-loss durability,
historical benchmark performance and production data integration are unproven.
The frozen engine is an external source checkout pinned in CI; local execution
requires the same sibling checkout. PR #22 remains a draft for independent
review. No merge, phase promotion, cloud compute or trading is authorized by
this handoff.
