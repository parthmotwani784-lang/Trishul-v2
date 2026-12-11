# Project status

Baseline 2026-12-11. Phase 2 delivered for review.

| Item | Status |
|---|---|
| Initial architecture | Proposed baseline; core owner decisions recorded |
| Phase 0 Codex static audit | Reported complete; 12 reports accessible on GitHub |
| Phase 0.5 source review | Second static inspection complete for D01–D16. Documentation accepted; runtime verification pending. |
| ADR A01–A10 | Directions approved; detailed gates pending. |
| Phase 1 | Accepted and merged |
| Phase 2 | Delivered on review branch. Independent acceptance and exit approval pending. |
| Phase 3–16 | Not authorized |
| Runtime tests / latency | Not measured in Phase 0 |
| Demo/live execution | Not authorized |

Current gate is independent Phase 2 review and owner exit approval. The repository was public at last access.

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


## Phase 2.5 — Runtime modernization
Owner authorized candidate CPython 3.14.11 evaluation. P3 paused pending regression and owner review. Preliminary audit in specifications/PHASE_02_5_RUNTIME.md. Draft PR runs unchanged baseline CI; no runtime edits or tests completed yet. Main preserved.

## 2026-12-12 — Phase 2.5 runtime modernization delivery

Migrated the codebase from CPython 3.12.16 to standard CPython 3.14.11 (bugfix branch, EOL Oct 2030). No free-threaded or JIT enablement. Preserved all security controls, offline acceptance requirements, and contract semantics.

### Changes
- `.python-version`: 3.12.16 → 3.14.11
- `pyproject.toml`: `requires-python` ≥3.14,<3.15; `target-version` py314; `python_version` 3.14; added direct dependencies `duckdb==2.0.1`, `pyarrow==26.0.1`, `tzdata==2026.6`; added mypy override for pyarrow
- `scripts/wheel_bundle.py`: updated wheel tag filters to `py314`/`cp314` and abi3 range `cp3(?:[6-9]|1[0-4])`; updated approved direct dependency list
- `scripts/check_boundaries.py`: added `data_factory` layer with `duckdb`/`pyarrow` allowed in `store` module
- `scripts/stage_runtime_candidate.py`: formatting fix
- `tests/integration/test_installed.py`: updated expected dependency list
- `src/trishul/data_factory/dukascopy.py`: added `__all__` export, fixed mypy `Any` return type
- `uv.lock`: regenerated with pinned `uv==0.13.7` for CPython 3.14.11 (22 packages resolved, verified on Windows x86-64 and Linux x86-64 markers)

### Acceptance evidence (Windows local)
- **Lock resolution**: `uv lock --check --python <3.14.11>` passes
- **Format**: `ruff format --check src scripts tests` passes
- **Lint**: `ruff check src scripts tests` passes
- **Types**: `mypy src scripts` passes (strict mode, 27 files)
- **Import boundaries**: `scripts/check_boundaries.py src/trishul` passes
- **Schema reproducibility**: `scripts/generate_contract_schemas.py --check` passes (15 synthetic examples round-tripped)
- **Wheel builds**: Two builds with `SOURCE_DATE_EPOCH=1767225600` are byte-identical (SHA-256 `34EE6D3401335C516BD1BB4601AD8EA1FE65ADEF0AFE4AD636D65758D53BE771`)
- **Wheel install**: `uv pip install --no-index --no-deps <wheel>` succeeds; `pip check` reports no broken requirements
- **Tests**: All 98 tests pass (0 skipped, 0 failed) including integration tests verifying installed wheel import isolation and capability denial

### Dependency compatibility (verified wheels for 3.14.11)
| Package | Version | Windows cp314 | Linux cp314 | Notes |
|---|---|---|---|---|
| duckdb | 2.0.1 | abi3 (cp312) | abi3 (cp312) | abi3 compatible |
| pyarrow | 26.0.1 | cp314 ✓ | cp314 ✓ | Explicit 3.14 wheels |
| pydantic | 2.14.4 | py3 ✓ | py3 ✓ | Pure Python |
| pydantic-core | 2.50.5 | cp314 ✓ | cp314 ✓ | Explicit 3.14 wheels |
| mypy | 2.4.1 | cp314 ✓ | cp314 ✓ | Explicit 3.14 wheels |
| ruff | 0.17.7 | py3 ✓ | py3 ✓ | Pure Python |
| pytest | 9.2.0 | py3 ✓ | py3 ✓ | Pure Python |
| tzdata | 2026.6 | py2.py3 ✓ | py2.py3 ✓ | Pure Python |

### Limitations and open risks
- **Linux acceptance not locally verified**: CI workflow `runtime-candidate.yml` will run on ubuntu-24.04 and windows-2025; local Windows run only.
- **Python 3.14.11 Windows standalone build** sourced from `astral-sh/python-build-standalone` release 20261211; not yet in uv 0.13.7 managed manifest (CI uses pre-installed runner toolcache).
- **No free-threaded build tested**: Explicitly excluded per authorization.
- **Phase 3 remains paused**: Data Factory implementation awaits owner review of Phase 2.5 regression results.
- **Rollback baseline**: `main` at d879676bd9b669ea4b809def1bf67cf9284ccb01 (CPython 3.12.16) is unchanged.

### Gate status
Phase 2.5 candidate delivered for independent review. PR #3 updated with commit 9e31891. Main branch preserved. Awaiting owner approval before any merge or Phase 3 resumption.
