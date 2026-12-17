# Project status

Updated 2026-12-12. Phase 2.5 awaits independent review.

| Item | Status |
|---|---|
| Initial architecture | Proposed baseline; core owner decisions recorded |
| Phase 0 Codex static audit | Reported complete; 12 reports accessible on GitHub |
| Phase 0.5 source review | Second static inspection complete for D01–D16. Documentation accepted; runtime verification pending. |
| ADR A01–A10 | Directions approved; detailed gates pending. |
| Phase 1 | Accepted and merged |
| Phase 2 | Accepted and merged through PR #2 |
| Phase 2.5 | Runtime modernization corrections in PR #3 |
| Phase 3 | Paused by owner |
| Phases 4–16 | Blocked by preceding gates |
| Runtime tests / latency | Offline contract workload measured in Phase 2.5 |
| Demo/live execution | Not authorized |

Current gate is independent review of Phase 2.5 and explicit owner exit approval. The repository was public at last access.

## 2026-12-11 — Governance review

The owner authorized review and publication of the six governance documents. This task's commit contains `AGENTS.md`, `docs/MASTER_BLUEPRINT.md`, `docs/ROADMAP.md`, `docs/ARCHITECTURE_DECISIONS.md`, `docs/MIGRATION_POLICY.md` and this status entry. The commit hash and GitHub verification are recorded in the completion report. All 12 Phase 0 reports were preserved.

Checks completed before staging included reviewing all six documents, comparing both source pins, all seven migration classifications and A01–A10 against the audit, and checking the audit reports against the prior Git commit. GitHub confirmed `main` as the default branch and the repository is public. The source findings were not independently reproduced. This documentation task ran no application tests, platform tests or latency benchmarks.

### Differences and ambiguities for owner review

- **XAUUSD units.** The blueprint proposes a $0.10 display pip. D03 describes a legacy path whose own convention was $0.01. The audit establishes the need for broker-specific metadata. The proposed display unit and its separation from broker tick size, stop distance, costs and P&L need an approved contract and fixtures. [Blueprint](MASTER_BLUEPRINT.md) · [Defect D03](migration/05_verified_defect_register.md#verified-defect-register)
- **Reservation and intent durability.** The execution sequence places a reservation before the durable intent. It leaves open whether the reservation, intent and outbox write share a transaction, and how recovery handles a crash between writes. Resolve this under A01 before relying on the execution flow. [Blueprint](MASTER_BLUEPRINT.md#execution-flow) · [Audit decisions](migration/10_open_architecture_decisions.md)
- **Gate taxonomy and promotion.** The proposed ten gates replace the legacy sequence described in the audit. Approve the mapping for statistical significance, Monte Carlo and portfolio-fit evidence, locked holdout access, thresholds and forward paper duration under A06. The roadmap groups demo, paper and canary in Phase 15. Define each environment and its permissions under A05/A07, including whether canary is restricted to demo. Phase 16 remains a readiness review. [Roadmap](ROADMAP.md) · [Component comparison](migration/03_component_comparison.md)
- **Benchmarks and storage.** The roadmap proposes 1/5/10/25/50/100 simulated accounts. Audit benchmark P1 proposed 1/8/32 accounts across position counts. Decide which workloads remain mandatory and define the review criteria for the SQLite candidate, including durable recovery and shared-budget contention. Performance objectives remain pending measurements. [Roadmap](ROADMAP.md#benchmark-protocol) · [Performance review](migration/07_performance_review.md) · [Decision register](ARCHITECTURE_DECISIONS.md)
- **Migration evidence.** The policy requires a license and behavior-change record for each port. The historical matrix has no dedicated fields for either. Capture that evidence in future port records while preserving the audit matrix. Verify source and data licensing before reuse. [Migration policy](MIGRATION_POLICY.md) · [Audit matrix](migration/06_file_level_migration_matrix.csv)

The blueprint and roadmap remain proposed. The next gate is independent Phase 0 source review and explicit owner ratification of the applicable ADRs and acceptance fixtures. Phase 1 remains unauthorized.

## 2026-12-11 — Phase 0.5 verification and closure package

Owner authorized the second static pass, proposed architecture resolutions, Phase 1 specification and documentation publication. This task adds ten individual A01–A10 ADRs under `docs/adr/`, two closure reports, the foundation specification and the benchmark protocol. It updates this status entry and records delivery in the repository task log. The commit hash and GitHub verification are in the completion report. The blueprint, roadmap, architecture register, migration policy, agent instructions and original 12 audit reports were preserved.

- **Source checks run.** Read-only `git status`, `git rev-parse`, `git ls-tree`, `git cat-file --batch`, `git show` and scoped `git grep` verified both clean pinned reference checkouts, exact source ranges and selected licensing notices. Before/after SHA-256 fingerprints over relative paths and file contents matched. Neither source repository was changed.
- **Documentation and synthetic checks run.** Standalone Python assertions verified 14 new documents, internal links, ten PROPOSED markers and 16 defect entries. Arithmetic/data examples for D01, D02, D03, D04, D07, D08, D09, D13 and D15 passed as written. No reference code, application suite, platform, broker connection or benchmark ran. The second source review produced 14 verified and two partially verified findings. [Verification](migration/12_phase_zero_verification.md)
- **Blockers and next gate.** Owner approval and applicable ADR/fixture ratification are pending. Confirm component-specific rights before copying Trishul or ROLEX code or data. Broker semantics, platform identity, authorized runtime recovery, contention and latency still require evidence. The XAUUSD display rule, atomic dispatch transaction, workload grid and deployment/validation resolutions are proposals. Phase 1 remains unauthorized. [Closure](migration/13_phase_zero_closure.md) · [Foundation specification](specifications/PHASE_01_FOUNDATION.md) · [Benchmark protocol](benchmarks/BENCHMARK_PROTOCOL.md)

## 2026-12-11 — Phase 1 foundation delivery

Implemented the authorized offline package, locked toolchain, deterministic fixtures, handoff guide and Windows/Linux CI. The local Windows run verified dependency hashes, denied an empty wheelhouse, built the same wheel twice, and passed Ruff, mypy, import boundaries and all 19 installed-wheel tests with zero skips. The local environment did not apply OS-level network denial. Hosted runner isolation and build evidence are tracked by the PR checks. The detached rollback rehearsal verified the unchanged baseline. Original Trishul and ROLEX and the Phase 0 reports were preserved. The delivery record contains changed paths, commands, versions, hashes and outstanding acceptance evidence. [Delivery record](../tasks/completed/P1.md) · [Development guide](specifications/PHASE_01_DEVELOPMENT.md)

Phase 1 exit approval and Phase 2 authorization remain pending.

## 2026-12-12 — Phase 2 core contracts delivery

Delivered the owner-authorized offline contracts, clock and persistence ports, versioned schema catalog and 15 synthetic examples. Locked Pydantic and its transitives, preserved the Phase 1 checks and added an installed schema reproducibility check. Local Windows acceptance passed Ruff, mypy, import boundaries, two identical builds, and all 98 installed-wheel tests with no skips. The empty bundle was rejected and the detached rollback baseline passed all 19 Phase 1 tests. The local run did not enable OS-level egress controls. Hosted Windows/Linux isolation and CI evidence are tracked in the PR checks. The delivery record includes commands, dependency provenance, digests and limits. [Contract specification](specifications/PHASE_02_CONTRACTS.md) · [Delivery record](../tasks/completed/P2.md)

No runtime storage, risk rules, broker integrations or Phase 3 work were implemented. Phase 2 exit approval and Phase 3 authorization remain pending.

## 2026-12-18 — Night Backtester PR #22 correction

- **Authorization and phase:** Owner requested finalization of the existing Night Backtester draft PR #22 at `cb21e40`, with no merge or next-phase promotion. PR #24 is independent.
- **Source and contracts:** Frozen V11 research engine and Shared Feature Factory at `16150c3154144ebf5f742bc2393002f19b0be392` were read and reused without edits. The affected contracts are local compute results, durable SQLite jobs, complete DuckDB outcomes, semantic deduplication and morning reports. Synthetic data only.
- **Changed files:** `src/night_backtester/ports/compute.py`, `engine/v11_adapter.py`, `orchestrator.py`, `ports/persistence_impl.py`, `cli.py`, `tests/test_orchestrator.py`, `.gitignore`, `.github/workflows/night-backtester.yml`, `HANDOFF.md` and this status entry. Generated DuckDB databases and WAL files were removed from Git tracking while local copies were retained.
- **Local evidence:** The 21 Night Backtester tests passed on Windows with `.venv/Scripts/python.exe -m pytest tests/test_orchestrator.py -q --basetemp .test_run`. The new integration test executes frozen V11 locally, recovers a claimed job after simulated interruption, round trips its complete outcome through DuckDB, verifies the report and tests completed-only deduplication across two dataset manifests. The full repository run passed 117 tests and failed two legacy installed-wheel tests because they seek distribution `trishul-v2` while this branch's pre-existing `pyproject.toml` names `night-backtester`. This is synthetic runtime proof, not historical or production validation.
- **Limits and open risks:** One synchronous local worker is exercised. Concurrent workers, physical power loss, historical scale and production data are unproven. The branch's Ruff check reports 229 findings across touched files; no lint gate was claimed. The frozen V11 checkout remains a runtime prerequisite. No broker connection, cloud execution, strategy approval or trading was run.
- **Commit and next gate:** Implementation commits `8f12142` and `69205d8`. GitHub reports PR #22 conflicting with `main`, so its pull-request checks were not scheduled. The Night Backtester workflow ran on a `night-backtester` branch push without merging. First hosted run `50145614985` failed: Linux uv 0.13.14 had no Python 3.14.11 download, and Windows HTML writing used cp1252. The follow-up selected an available 3.14 patch release and wrote reports explicitly as UTF-8. [Hosted run `50146587919`](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50146587919) passed its V11 integration and regression job on Ubuntu 24.04 and Windows 2025 at `69205d8`. The targeted local report and recovery rerun passed 2 tests after those changes. PR #22 remains draft for independent review; the merge conflict with `main` is an open review gate. No merge or phase promotion.

## Task log template
- Phase/task ID and authorization:
- Date / owner / agent:
- Source pins and ADRs:
- Changed files / commit:
- Tests run (commands, results):
- Evidence / metrics:
- Blockers / risks / deviations:
- Gate status and owner approval:
- Next proposed task:


## Owner authorization — 2026-12-11

A01–A10 architecture directions approved. Phase 0 documentation gate accepted for limited Phase 1 offline foundation. Owner authorizes Python 3.12, src layout, uv, setuptools, pytest, Ruff, mypy, Windows/Linux CI and required foundation dependency installation. Exact compatible versions to be pinned and documented. No source ports until rights verified; synthetic fixtures only. Detailed risk policies, runtime evidence, storage selection, platform topology and deployment remain gated. No broker connections or orders. Phase 2 requires separate approval.


## Owner acceptance — Phase 1
Owner accepted Phase 1 and authorized Phase 2 core contracts/events with Pydantic and required offline tests. Reviewed head c53d06e75d3ea49dfadd3eae6209997f3e07bfb0; CI run 48844863938 successful on Windows/Linux; PR #1 merged at 55930f597bb5c93128f6cf5ebc8883c88dcde4df. Windows egress rules are executable-scoped, not a production sandbox. Cross-platform wheel byte identity not established. No broker connections, legacy ports or later phases authorized.


## Owner acceptance — Phase 2 / Phase 3 authorization
Owner accepted Phase 2 reviewed head 08a126148ab4ff1f95fabca5ec90d96ff56fab53, CI run 48851063867 passed both hosts, PR #2 merged at 8050b033e391ed712fd0de5631f7232be18f68ca. Owner authorized revised Phase 3 with DuckDB, PyArrow, Parquet, required dependencies, bounded Dukascopy pilot and offline MT5 collector testing. No actual MT5 connection, bulk download, trading, legacy ports or Phase 4 authorized. Hosted CI evidence pertains to reviewed head; merged tree not independently retested. Historical status statements superseded by this record.


## 2026-12-12 — Phase 2.5 runtime modernization delivery

The owner authorized corrections on PR #3 and paused Phase 3. The correction pins standard CPython 3.14.11 and uv 0.13.14 with platform-specific archive hashes. It removes the obsolete workflow and staging script, restores the approved Pydantic-only runtime and import policy, and regenerates the lock for Python 3.14. The reviewed lock retains the Phase 2 package versions. The contract sources, schemas, fixtures and acceptance controls match the accepted scope.

**Local Windows evidence.** The pinned archive passed SHA-256 verification, and the standard interpreter reported SQLite 3.55.0. The fresh acceptance environment verified 19 candidate wheel hashes, rejected an empty wheelhouse, installed only hashed binaries offline, and passed Ruff formatting/lint, strict mypy on 17 files, import boundaries, reproducible wheel builds and installed schema generation. The installed suite collected and passed all 98 tests with zero skips. The local command used uv offline flags. The hosted Windows egress and Linux namespace results belong to the exact PR head and are linked from the PR's delivery evidence.

**Deterministic benchmark.** On one Windows 11 x86-64 host (Intel Core i5-9300H), run `<venv-python> -I -B scripts/generate_contract_schemas.py --benchmark` against the installed Phase 2 and Phase 2.5 wheels with Pydantic 2.14.4 and pydantic-core 2.50.5. Seven alternating pairs used fresh processes, 100 warmup passes and 1,000 timed passes over the same 15 fixtures. Each timed sample validated, serialized and hashed 15,000 contracts. Startup, fixture reads and warmup were outside the timer. Every run produced SHA-256 `bc13e1ba47b25017310d67b46f9e6244bfcff7ee22d3be17e9133cd343a98486`.

| Runtime | Median | Range | Elapsed seconds in sample order | Bundled SQLite |
|---|---:|---:|---|---|
| 3.12.16 | 3.642 s | 3.331–3.820 s | 3.642, 3.331, 3.820, 3.648, 3.640, 3.654, 3.481 | 3.53.1 |
| 3.14.11 | 3.831 s | 3.703–4.902 s | 3.703, 4.902, 3.710, 3.831, 4.013, 3.805, 4.292 | 3.55.0 |

The 3.14.11 median was 5.2% higher on this workload. The ranges overlap. CPU frequency and background load were uncontrolled, and each interpreter uses its own native Pydantic core build. This measures local synthetic contract handling and does not establish production or end-to-end latency.

**Review and rollback.** Main's accepted 3.12.16 baseline is `d879676bd9b669ea4b809def1bf67cf9284ccb01`. Use an isolated checkout at that commit and its own lock and toolchain to rehearse rollback. Further stack evaluation, distribution-specific security updates and Linux benchmark measurements remain outside the executed local evidence. The PR remains in independent review, and Phase 3 stays paused. [Compatibility audit and rollback](specifications/PHASE_02_5_RUNTIME.md) · [PR #3 and hosted checks](https://github.com/parthmotwani784-lang/Trishul-v2/pull/3/checks)
