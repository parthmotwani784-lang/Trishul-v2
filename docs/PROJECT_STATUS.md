# Project status

Updated 2026-12-12. Phases 0–5 accepted (Phase 5 offline prototype); Phase 6 authorized. Historical data acquisition remains separately gated.

| Item | Status |
|---|---|
| Initial architecture | Proposed baseline; core owner decisions recorded |
| Phase 0 Codex static audit | Reported complete; 12 reports accessible on GitHub |
| Phase 0.5 source review | Second static inspection complete for D01–D16. Documentation accepted; runtime verification pending. |
| ADR A01–A10 | Directions approved; detailed gates pending. |
| Phase 1 | Accepted and merged |
| Phase 2 | Accepted and merged through PR #2 |
| Phase 2.5 | Accepted and merged through PR #3 |
| Phase 3 | Software accepted and merged; P3-D historical acquisition remains open |
| Phase 4 | Accepted and merged |
| Phase 5 | Accepted offline prototype and merged |
| Phase 6 | Authorized offline |
| Phases 7–16 | Blocked by preceding gates |
| Runtime tests / latency | Offline contract workload measured in Phase 2.5 |
| Demo/live execution | Not authorized |

Current gate is Phase 6 offline development and review; P3-D continues independently.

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


## Owner acceptance — Phase 2.5 / Phase 3 resumption
Owner explicitly accepted reviewed head bb1a2bb3a41a77bae28afa9fcf46e81b4d26b288; CI run 48882019375 passed Windows and Linux (98 tests each, zero skips, offline isolation). PR #3 merged at 1e38d65dcc686c2640f7b4d06bf546af5b7dc606. Standard CPython 3.14.11 and uv 0.13.14 are the accepted baseline; 3.12.16 rollback d879676bd9b669ea4b809def1bf67cf9284ccb01. R01 provisioning, R02 obsolete workflow, R03 premature dependency scope resolved. Review limitations: no independent local rerun or exhaustive lock/upstream audit; merged tree acceptance required before P3. Benchmark median 3.831s vs 3.642s (+5.2%, overlapping ranges, uncontrolled load); no production latency conclusion. SQLite Windows 3.55.0 vs Linux 3.45.1 requires review before ledger; LEAN engine runtime compatibility pending; platform-specific interpreter builds and executable-scoped Windows egress are not production sandbox guarantees. Owner resumes P3 under previously approved real-data scope only. No live MT5, bulk download, trading, legacy ports without rights or Phase 4. This record supersedes earlier paused/review status.

## 2026-12-12 — Phase 3 Data Factory implementation

Phase 3 adds a bounded Dukascopy archive coordinator and private operator command, a mock-only MT5 history port, exact quote normalization and source mapping, a content-addressed Parquet store with offline DuckDB queries, causal session bars, feed comparisons and incremental recovery. The new test suite covers acquisition limits, quote and session quality, deterministic publication and storage recovery with synthetic fixtures. The Phase 2 contracts and original migration reports are preserved. The unfinished Phase 3 files were inventoried and integrated by copy from the original checkout.

**Baseline and local acceptance.** Before implementation, the merged-main tree at `1b2ddc5a807d7ec880fb564e61dcce160f3197a6` passed all 98 installed-wheel tests with the accepted CPython 3.14.11 and uv 0.13.14. The candidate passed all 132 installed-wheel tests with zero skips in a fresh Windows environment. It verified 22 wheel hashes, rejected the empty wheelhouse, synchronized hashed binary-only dependencies offline, and passed Ruff, strict mypy, import boundaries and schema verification. The two Windows builds produced SHA-256 `a5aafce80676213536e4396734a8dee030e4f71938b6d23f57d25e33c475c6c4`. The local run used uv offline options. Hosted Windows executable egress and Ubuntu network namespace evidence will be recorded on the PR for its exact head.

**Real-data gate.** The provider guide establishes a Requester Pays route. Project-use and storage rights, attribution, billing authorization, actual date coverage and the gold encoding scale remain open. The task performed zero market-data requests and no terminal connections. Real coverage, gaps, throughput and disk estimates await a permitted pilot. Offline implementation delivery does not constitute Phase 3 exit approval. Phase 4 remains blocked. [Implementation, pilot limits and rollback](specifications/PHASE_03_DATA_FACTORY.md)

## 2026-12-12 — Phase 3 HTTPS correction

Integrated GitHub main's owner instruction and acquisition audit into the existing PR #4 branch. Inspected Trishul at `ffa5c16afaa405b4d8b0b82f664d92a33c4bacea`, including `bridges/mt5/data_pipeline/dukascopy_downloader.py`, `backfill_historical.py` and `daily_update.py`. Inspected ROLEX at `afd70cbd031de741c72e7cb04969a99904ffc0ca`, including the Stage 9 CSV exporter and the Stage 10 and Engine 6 history fetchers. Both reference checkouts were clean. The external `Downloads/DUKASCOPY_ALL_MARKETS_M1` path was absent. Searches of the local profile and relevant locations found neither the external directory nor `download_all_dukascopy.py`, so its version and behavior remain unknown. No source code was copied. [Pinned acquisition audit](migration/12_legacy_data_acquisition_audit.md)

The refactor defaults to the historical hourly HTTPS route and keeps daily Requester Pays explicitly selectable and inactive. The audit identifies incorrect decompression and time decoding in the old Trishul downloader and incomplete gap and identity checks in the ROLEX readers. The V2 path uses bounded hourly LZMA decoding, exact sourced price scales, stable hour-specific quote IDs, explicit coverage and a shared durable attempt budget. Synthetic tests exercise interior and end gaps, corrupted offsets, conflicting identities, causal closed bars, Parquet handoff and rejected access.

The Windows installed-wheel acceptance passed all 147 tests with zero skips, including the previous 132, plus Ruff, strict mypy, boundary checks, schema reproducibility, 22 verified wheel hashes, hashed binary-only offline sync, empty wheelhouse rejection and repeated identical wheel builds. Hosted run evidence is recorded at the PR's exact head. The dependency lock and existing OS-level egress controls were preserved.

Public provider material documents historical export and legacy hourly format. It does not verify continued supported unattended access to the legacy endpoint or grant the planned storage and normalization rights. The upstream dukascopy-node tool has moved to JSON API retrieval. No toolchain was installed for it. This correction made zero market-data requests and no MT5 connection. Coverage, gaps, throughput, sizing and attribution for the real dataset remain unmeasured. Independent review is pending, and the pilot and Phase 4 remain gated. [Source access evidence, delivery and rollback](specifications/PHASE_03_DATA_FACTORY.md) · [PR #4](https://github.com/parthmotwani784-lang/Trishul-v2/pull/4)

## 2026-12-12 — Five-year tick acquisition readiness

Integrated the owner's 2021–2025 acquisition direction. Verified 60 listed HistData months for each of XAUUSD, EURUSD, GBPUSD and USDJPY. HistData's separate XAUUSD December 2025 gap report was accessible, but full tick files are monthly and exceed the authorized pilot's one-day source window. Exness returned HTTP 403 from this workspace, and its public day selection applies to the current month rather than the requested history. The local sample candidates identified were labelled bars. No market-data bytes were fetched. Exact volume, normalization footprint and throughput await a permitted pilot, and no bulk budget has been authorized.

The [acquisition and validation plan](specifications/PHASE_03_HISTORICAL_ACQUISITION.md) records provider findings, UTC boundary handling, resume checkpoints, measurement and approval criteria. Local pytest on the installed candidate passed all 147 tests with zero skips. This step changed documentation only. Phase 3 remains open and Phase 4 is gated.

## 2026-12-12 — Bounded XAUUSD pilot

With the owner's one-archive exception, the free HistData form delivered one XAUUSD December 2025 archive of 57,230,364 bytes in 46.93 seconds. The total acquisition took 48.68 seconds. The private validator selected 2025-12-10 UTC and found 342,432 uncrossed quotes, one internal gap over 60 seconds, and no observations in UTC hour 22. Exact-price Parquet round-trip, Data Factory schema match and a causal DuckDB query passed. The archive, report and Parquet remain in ignored local storage. All 147 existing tests passed locally with zero skips.

Projected XAUUSD transfer and retained disk are 3.25 GiB and 9.46 GiB. Requested operational ceilings are 6 GiB transfer, 16 GiB peak disk and 8 hours for XAUUSD only, conditional on verification of the supported bulk method and limits. Other symbols remain unmeasured. No bulk transfer started. [Measured evidence, assumptions and ceilings](specifications/PHASE_03_HISTORICAL_ACQUISITION.md)

## 2026-12-12 — HistData production importer and bulk gate

The owner approved the five-year XAUUSD scope with 6 GiB transfer, 16 GiB peak disk, eight hours and zero provider fees. HistData documents free per-file web downloads and a paid FTP/SFTP bulk option. No supported zero-fee batch procedure or applicable quantitative limits were found in the provider material. No additional market-data request or paid action was taken.

The offline importer verifies archive hashes and CRC, streams exact bid/ask into immutable UTC day partitions, records absent source months and unpublished observations, and supports checkpoint replay and verified prior-version recovery. Candle and integrity-checked DuckDB query validation use the existing Data Factory. The 12 new tests cover source timezone, split-month UTC boundaries, repeated timestamps, corrupted rows and ZIP files, revision continuity and recovery. All 159 local installed-wheel tests passed with zero skips, including all previous 147. Offline wheel hash checks, binary-only sync, empty wheelhouse rejection, Ruff, strict mypy, import boundaries, schema verification and build reproducibility passed. [Acquisition gate, importer commands and validation](specifications/PHASE_03_HISTORICAL_ACQUISITION.md)

The cached December 2025 archive produced 7,471,965 quotes in 26 Parquet partitions. Four days with available source inputs had no observations, and 1,796 of the requested UTC days still lack required input archives. A controlled stop and restart preserved seven checkpoint hashes. A subsequent replay verified all outputs without creating new partitions. The live-data check generated both candle sides at all seven requested periods and timed checksum-verified DuckDB queries. Both hosted platforms passed on the implementation commit. [Implementation CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/48974531068)

## 2026-12-12 — Manual XAUUSD workflow and query benchmark

The [manual checklist](specifications/XAUUSD_HISTDATA_CHECKLIST.md) lists all 60 missing official monthly download pages. One verified source archive and the existing 26 daily Parquet partitions were copied to the permanent local data root outside Git. The offline command scans completed inbox ZIPs, pins digests, updates the coverage inventory and reuses checked checkpoints. No historical downloader or network activity was added.

The real December 10 full-row query reproduced the earlier latency at a median 11.454 seconds. Digest verification and Parquet/schema checks took about 0.12 seconds combined, while producing Python results accounted for most of the time. The experimental Arrow result path returned identical ticks but took 13.077 seconds end-to-end, so the existing query was kept. [Workflow, benchmark and operator commands](specifications/PHASE_03_HISTORICAL_ACQUISITION.md)

The configured-root and default-root invocations agreed on the coverage path. The migrated store retained the same 26 Parquet hashes across replay and matched all 60 missing month keys to the checklist. Local offline installed-wheel acceptance passed all 161 tests, including the original 159. The two new tests cover archive discovery, partial downloads, checkpoint skipping, duplicate copies and changed archive rejection.


## Owner-approved parallel development
Owner acceptance 2026-12-12: Phase 3 software accepted separately at reviewed head 224f5ce5411c0eb598f784abbbb415918a6e5b34, CI 48976459531 (161 tests each Windows/Linux), merged PR #4 b8f0f53d513b8b05a595534dcbdf68fce010ac2a. Phase 3-D historical acquisition remains mandatory before real-data strategy research/backtesting validation and release readiness; not a prerequisite for offline Phases 4–8. No data rights, quality or safety gate waived. XAUUSD 60 archives missing at last report; 7,471,965 quotes/26 partitions reported, private files not independently inspected. Other FX symbols pending separate budgets. Query Python materialization 11.454s median for 342432 ticks, session gap classification and cross-source validation pending. No independent local rerun or merged-tree CI yet. Owner authorizes Phase 4 offline Firm Intelligence only; later phases require explicit approval.
See tasks/P3_HISTORICAL_DATA.md and tasks/CURRENT_TASK.md. This supersedes prior conflicting gate status.

## 2026-12-12 Phase 4 Firm Intelligence delivery

The offline implementation on `phase-04-firm-intelligence` adds immutable
firm rule and observation contracts and deterministic replay for synthetic
policies. It pins account identity, program, revision, currency and timezone
release, and evaluates static and trailing drawdowns with exact thresholds.
The shared calendar and import checks permit only the required reset helpers.
The specification describes accounting, replay, rollback and the next gate.
[Phase 4 specification](specifications/PHASE_04_FIRM_INTELLIGENCE.md)

The merged baseline `aa9e16a8ff49a0baebbc8679ff7d1f1b16ef72a3` passed all
161 Windows installed-wheel tests before editing. The delivery commit passed
196 Windows installed-wheel tests with zero skips, including 35 new replay
and import-boundary cases. Ruff formatting and lint, strict mypy, import
boundaries, the locked hash-verified binary wheel install, empty wheelhouse
rejection, repeated wheel builds and installed contract schema verification
passed locally. Hosted platform evidence is recorded on the pull request.

The reviewed scope uses synthetic fixtures only. Real firm schedules and source
verification, continuous evidence, revision transitions and protective authority
remain open. Phase 3 historical acquisition retains its separate gate for
real-data research, validation and release. Phase 4 awaits independent review
and owner acceptance before any subsequent phase.


## Owner acceptance — Phase 4 / Phase 5 authorization
Owner acceptance 2026-12-12: Phase 4 offline Firm Intelligence accepted at reviewed head 798122124aa3024569995bdca7f6001f103ca613; CI 49000177639 passed 196 tests on each Windows/Linux; PR #5 merged at 6469c841343522801752889a02274b9d36fa14f0. No independent local rerun or merged-tree CI yet. Synthetic rules only; exact reset snapshots, continuous evidence, incremental durable state, revision transitions and verified firm policies remain gated. Owner authorizes Phase 5 Risk Authority and ledger offline only. P3-D remains separate; no historical downloads or local dataset modifications, broker connections, trading, legacy copying without rights, or Phase 6.

## 2026-12-12 Phase 5 Risk Authority delivery

Branch `phase-05-risk-authority` adds synthetic position sizing and risk
approval, exact account and portfolio exposure, and a local SQLite candidate.
The contract additions are in `contracts/risk.py`, with sizing, authorization
and storage in `risk_authority/`. The import checker permits SQLite only in
the ledger. Regression and import tests cover rule pinning, sizing and fees,
transaction failures, contention, process restart, idempotency, partial fills,
unknown acknowledgements and cancellation. The dependency lock and offline
workflow were preserved. [Specification, benchmark and rollback](specifications/PHASE_05_RISK_AUTHORITY.md)

Merged-main `30e3d9f89d491f69af8dcf0af92a3c222c43679e` passed 196 installed-wheel
tests before editing. The local delivery candidate passed 235 with zero skips.
Ruff, strict mypy, import boundaries, lock and wheel hash verification, binary-only
offline install, empty wheelhouse rejection, repeated builds and Phase 2 schema
checks passed. Hosted verification is recorded on the delivery pull request.

The synthetic Windows trial committed 500/500 calls with one worker
(p50 16.428 ms, p99 24.467 ms). Four workers committed 486/500 with
14 busy outcomes (p50 17.230 ms, p99 673.154 ms). Storage selection,
production resilience, live reconciliation and protective authority still need
separate acceptance. Phase 5 awaits independent review and explicit owner
approval before Phase 6. Phase 3-D retains its separate gate.


## Owner acceptance — Phase 5 / Phase 6 authorization
Owner acceptance 2026-12-12: Phase 5 accepted as offline prototype at 9a580762d96866a2faaadc344700192e34b996e8; CI 49002449887 passed 235 tests each Windows/Linux; PR #6 merged ddcb9b50b0f0b8b0a66cd28ce6f3965e12cffbab. No independent local rerun or merged-tree regression yet. SQLite remains candidate, not production selection. Single worker 500/500 p50/p95/p99/max 16.428/20.924/24.467/27.156 ms; four workers 486/500, 14 busy (2.8%), 17.230/297.651/673.154/766.070 ms, synthetic Windows benchmark, 500ms busy timeout. Require bounded serialized-writer comparison and multi-account workload evidence before integrated execution acceptance; no durability weakening or production SLO claim. Outstanding safety gates: reconcile financial values of snapshot and firm evidence (not timestamp alone); calculate proposed margin; reprice actual fill risk; release committed exposure only on verified position closure; persistent guardian and protective authority; verified firm policies, reset snapshots and continuous evidence; session evolution/fencing; power-loss/disk-fault/backup restoration. Also ensure unknown ACK cannot be cleared by stale or ambiguous reports, replayed intent is not dispatch authority, and conflicting broker evidence blocks new risk until reconciled. Owner authorizes Phase 6 offline only; P3-D remains independent. No downloads, dataset modifications, broker connections, trading, unauthorized dependencies or legacy copying, Phase 7 or automatic promotion.

## 2026-12-12 Phase 6 Multi-Account Manager delivery

Branch `phase-06-multi-account-manager` adds the immutable synthetic registry,
account-specific allocation and durable session leases. Managed reservations
check the current fence and budget in one transaction. Previous-session
intents stay available for reconciliation with their original identity.
Snapshot financial values must reconcile to firm evidence, and stale ACKs or
contradictory execution reports hold or quarantine exposure. The migration
adds schema-2 records without changing Phase 2 wire contracts or the lockfile.

Merged baseline `7b1a622fdb9a304c88ec6af32f9027fbbed0a0c8` passed 235 installed-wheel
tests before editing. The delivery candidate passed 255 locally with zero
skips. Ruff, strict mypy, import checks, hashed binary-only offline install,
empty-wheelhouse rejection, reproducible wheels and installed schemas passed.
Hosted evidence is recorded on the delivery pull request.

The 64-scenario benchmark covered 1 to 100 accounts and 3,696 calls.
At 100 accounts sharing one portfolio, the concurrent burst committed 151 of 200 requests with 49 busy returns and a committed-call p99 of 3032.307 ms. The bounded writer committed 9 with 191 busy returns and a committed-call p99 of 200.456 ms. At normal pacing the same writers committed 160 and 149, respectively. The serialized burst shed most offered work, which materially affects its latency percentiles.
[Specification, migration, rollback and full results](specifications/PHASE_06_MULTI_ACCOUNT_MANAGER.md)

SQLite remains a candidate. Production margin, fill repricing, position
closure, Guardian, protective authority and storage resilience remain gated.
Phase 6 awaits independent review and explicit owner acceptance. Phase 3-D
remains a separate historical data gate.


## Phase 6 acceptance and Phase 6.5 extension (supersedes earlier gates)
Owner acceptance: Phase 6 offline accepted at 1a84f44383eb6f5011261e80b85e8bf3730c920c, CI 49009793644 passed 255 tests on each OS, PR7 merged 7d9620f9c97502ff61baa463bcae3197551a0059. No independent local rerun or merged-tree CI yet. Mandatory storage performance gate before Phase 8 acceptance: 100-account shared burst concurrent 151/200 committed, 49 busy, successful p99 3032.307ms; serialized 9/200, 191 busy, p99 200.456ms; no production storage selection. Preserve all prior safety gates. Owner authorizes Phase 6.5A research only before B schema, C evaluation, D integration and Phase7 Guardian. P3-D remains separate.
Phase 6.5A official research; B universal typed rule schema; C deterministic evaluation; D integration with P4–6, Guardian and backtesting interfaces. Each separately reviewed. Strategy-to-account compatibility is a logical Decision Engine/Risk Authority component, with validated account-specific risk profiles, accept/resize/reject/unknown, no unvalidated scaling; full validation P9/P12. See tasks/CURRENT_TASK.md for research scope.

## 2026-12-13 Phase 6.5A public prop firm research delivery

Branch `phase-065a-prop-firm-research` records 103 source-backed
observations for 20 firms and 30 scoped
variants, across 20 rule families. The source register records
53 reviewed official pages or documents. The comparison and
coverage files expose unknowns by program and preserve conflicting or
historical evidence. Calculation, enforcement, edge-case and data notes
separate observations from proposed controls and include 41 planned tests.
[Research coverage and artifacts](research/RULE_COVERAGE_AND_UNKNOWNS.md)

The merged baseline `77387842b45812d24885a810587c8e9bf4fd8cf4` passed all
255 Windows installed-wheel tests with zero skips before editing. The
delivery changes documentation only. Structural CSV, source-reference,
coverage and worked-example checks run against the research artifacts.
Hosted acceptance evidence belongs to the delivery pull request.

Public sources do not establish private contract authority or actual firm
operation. Unresolved denominators, threshold equality, provider time
zones, effective dates and program entitlements block policy publication.
Phase 6.5A awaits independent review and explicit owner acceptance. Phase
6.5B, evaluation, integration and Guardian remain separately gated.

## RulesWatcher V2 — owner-approved revised gates
Owner authorizes P6.5A-R research and design only. P6.5A PR #8 remains unaccepted/unmerged pending expansion. Revised gates: A initial research; A-R legacy RulesWatcher audit and targeted expansion; B universal typed schema/versioned store; C deterministic evaluator; D RulesWatcher V2 background implementation; E integration/compatibility/validation; P7 Guardian thereafter. Each implementation gate requires explicit owner approval. No automatic policy activation or risk increases; preserve P3-D and pre-P8 storage performance and all prior safety gates.
RulesWatcher is a cold-path background module: official-source discovery, scheduled fetch, content/version diff, untrusted AI extraction into proposals, evidence validation, account impact assessment, manual approval and immutable publication. Trading reads local approved revisions only. Material uncertainty blocks new risk without removing protective authority. Configurable proposed schedules: active accounts 6h, other firms daily, discovery weekly, audit monthly; no monitoring started by this authorization.

## 2026-12-13 Phase 6.5A-R RulesWatcher research delivery

PR #8 preserves the Phase 6.5A evidence and the subsequent owner-approved
revised gates. This release adds a static audit of pinned TRISHUL, a
cold-path RulesWatcher design and a targeted expansion to 146 rule
observations, 78 source entries and 67 planned
acceptance cases. All 20 firms have added evidence. The audit verifies
source paths and defects only. No legacy operations, rule activation or
monitoring were performed.
[Research and coverage delta](research/RULE_COVERAGE_AND_UNKNOWNS.md)

The merged authorization baseline passed 255 local offline installed-wheel
tests with zero skips. Structural checks cover traceability, coverage
recomputation, planned test references, preserved Phase A rows and local
links. Hosted evidence belongs to PR #8. Private account terms, applicability
and identified policy conflicts require review. Phase B and each later gate
require separate owner approval. The historical data and pre-P8 storage
gates remain applicable.


## P6.5 research acceptance and B authorization
Owner accepted P6.5A and A-R research/design only. PR8 reviewed head eda679a78da106715acbe2be406086b020cb6fff, CI 49021707040 255 tests each OS, merged 9362dd00db30ca76e679c5088585582b7582f8bb. 146 observations, 78 source entries, 67 planned cases, 140/600 program-family cells; incomplete coverage, no live policy verification. Authorize P6.5B only. C evaluator, D watcher, E integration, P7 Guardian separately gated. Preserve P3-D and mandatory pre-P8 storage performance gate (P6 100-account shared burst concurrent 151/200, p99 3032.307ms; serialized 9/200, p99 200.456ms), no production storage selection.
B includes unsupported-rule registry, typed evidence and immutable policy store, synthetic approval tests, monitoring capacity analysis and no live activation. See CURRENT_TASK for exact scope.


## Owner-approved initial firm scope and Scrapling candidate
Initial RulesWatcher support is limited to Apex Trader Funding, FTMO, FundedNext, FundingPips, Alpha Capital Group, FXIFY, The5ers, E8 Markets, Goat Funded Trader, Blue Guardian, Maven Trading (43 of 78 registered source entries). Retain other nine firms and 35 entries as inactive research; no scheduled monitoring or account activation for them initially. Generic schema remains extensible; adding firms requires verified sources, coverage and authorized configuration, not core code changes. Discover official root directories, help centers, terms and new program pages for selected firms in D, respecting access restrictions. Scrapling (D4Vinci/Scrapling) preferred candidate behind replaceable adapter, pinned external dependency rather than fork; evaluate exact Python 3.14.11, Windows/Linux, licenses/transitive dependencies, SSRF/redirect controls, resource budgets, offline fixtures and performance in D before adoption. No bypass of access controls. PDF extraction separate. B remains offline, no Scrapling install or network/scheduler implementation; capacity analysis uses 43 selected entries with deduplication, retries, discovery and active cadence, plus 78-entry expansion scenario. Preserve all existing safety, manual approval, historical and storage performance gates.


## 2026-12-13 Phase 6.5B rule evidence delivery

Branch `phase-065b-rule-schema` adds the typed rule and evidence contracts,
isolated SQLite candidate, pinned-corpus reader, schema generator and
canonical fixtures, acceptance and import checks, and offline tests. The
[specification](specifications/PHASE_06_5B_RULE_EVIDENCE.md) records all 20
research families, unsupported examples, migration and rollback, and the
43-source launch and 78-source expansion capacity scenarios. No dependency
or lockfile change was required. Research remains unapproved evidence.

The merged baseline `bf19aef352aef50182b9d2cdf42d79f1bb67cce2` passed 255
offline Windows installed-wheel tests with zero skips. The delivery passed
283 offline Windows installed-wheel tests with zero skips on Python
3.14.11 and uv 0.13.14. Ruff, strict mypy, import boundaries, verified
binary-only installation, empty-wheelhouse rejection, reproducible wheels
and installed schema checks passed. Structural checks verified 13 canonical
examples, the 20-family mapping, eight capacity rows and specification
links. Hosted offline acceptance evidence and the delivery commit ID are
recorded on the draft pull request.

The modeled launch exceeds the proposed 100-attempt and 20-extraction
budgets at 15 six-hour sources under the documented retry and change
assumptions. Real change rates, source eligibility, retention and
production identity, signing, backup recovery and storage performance
remain open. Phase 6.5B awaits independent review and explicit owner
acceptance. The C, D, E and Guardian gates, independent protective
authority, Phase 3-D and the mandatory pre-Phase-8 storage performance
gate still apply.

The first hosted Windows run (49026516259) caught CRLF conversion
of the generated JSON at checkout. A targeted .gitattributes update
pins LF for both new artifacts. A fresh checkout with core.autocrlf
enabled preserved both canonical byte streams, and the installed
generator check verified the schema and 13 examples.


## P6.5B acceptance and C authorization
Owner accepted P6.5B offline foundation only; PR9 head e8db622da73b59966690d331f8e18b5fd41c95d6, CI 49026783294 283 tests each OS, merge 41cf6f18900b93a29dbb8c9ff6ab715d5246dd12. Authorize P6.5C deterministic evaluator and manual/automatic/hybrid account rule configuration backend only. Mandatory completeness, evidence binding, source authority, revision transitions, fractional lots, compatibility units/account identity and rejected approval audit corrections required. Production authentication/signing and storage resilience remain gates before operational activation. Preserve 11-firm scope, Scrapling candidate in D, 146 unapproved observations, P3-D, pre-P8 storage performance, independent protective authority, manual approval and all prior gates. D/E/P7 separately authorized; dashboard P13.
Manual account policies support explicit enabled/disabled/unknown, account-specific verified terms and stricter internal constraints; automatic/manual/hybrid modes share deterministic evaluator. No silent loosening or omission. See CURRENT_TASK for exact scope.


## 2026-12-13 Phase 6.5C evaluator and account policy delivery

Branch `phase-065c-rule-evaluator` adds the versioned rule-policy contracts,
offline evaluator, synthetic policy store and manual, automatic and hybrid
configuration API. The draft, source, capture, coverage, approval and
revision paths bind exact account scope. Phase 6.5B archived evidence
remains readable. Phase 4–6 runtime contracts, risk authority and the
dependency lock were preserved.

The [specification](specifications/PHASE_06_5C_RULE_POLICY.md) describes
verification, parity, schema versioning and rollback. The research matrix
covers all 146 observations and 20 families. Of the 83 observations for the
11 selected firms, 40 contain supported primitives, 33 require unsupported
semantics, and 10 remain unknown. The 63 remaining observations stay
inactive. All observations remain unapproved.

Merged authorization baseline `ca25653637a4fa4d39128ed2f00eba3beaf2df15`
passed 283 local offline installed-wheel tests with zero skips. Delivery
passed 331 with zero skips, including 48 new cases. Ruff, strict mypy,
import boundaries, hashed binary-only installation, empty-wheelhouse
rejection, reproducible wheel builds, installed schemas and canonical
examples passed. Fresh Windows checkout checks preserved the generated
JSON bytes. The exact commit and hosted Windows and Linux acceptance
evidence are recorded on the draft pull request.

SQLite remains an offline candidate. Private account terms, production
identity, signatures, key custody, tamper resistance, backup recovery and
storage performance require separate proof. Advance only after independent
review and owner acceptance. Phase 6.5D, E, Guardian, the dashboard, Phase
3-D and pre-Phase-8 storage performance remain separate gates.


## P6.5C acceptance and D authorization
Owner accepted P6.5C offline only; PR10 head 2094bd0c678f082af89e7fd6d990091f00d585c4, CI 49030462079 331 tests each OS, merged c784c83ada33c5dd7fe54611c1fbb43aec097346. Authorize P6.5D RulesWatcher V2 offline implementation and Scrapling compatibility evaluation only. Preserve manual/automatic/hybrid policies, 11 selected firms/43 seed URLs, 9 inactive firms/35 sources, all 146 unapproved observations, independent protective authority, P3-D audit pending (owner reports download complete), pre-P8 storage performance gate, production identity/signing/recovery gates. No live firm fetch, paid AI, broker access, historical data modification, automatic policy activation or phase advance.
Review corrections and explicit dependency approval gate are specified in CURRENT_TASK; incremental drawdown and exposure verification mandatory before Guardian integration.


## 2026-12-13 Phase 6.5D offline RulesWatcher delivery

Branch `phase-065d-ruleswatcher` adds the offline source registry, UTC
scheduler, durable leases and budgets, controlled fake transport, inert
fixture extraction, capture and outbox transactions, and scoped review
history. The 43 launch references and 35 inactive references remain inert
and all 146 observations remain unapproved. The Phase 6.5C corrections
reject unexpected provider rules, report pending qualification separately
and support explicit bitemporal baseline supersession. No account policy
was automatically activated.

The merged baseline `c3d80496636d8aca74450058655970710df354a6` passed 331
local offline installed-wheel tests with zero skips. Delivery passed 380
with zero skips. Ruff, strict mypy, import boundaries, verified binary-only
dependency installation, empty-wheelhouse rejection, reproducible wheels,
installed schemas and canonical examples passed. The 43- and 78-source
fixture workloads each stopped at 100 attempts and 20 extractions. See
the [specification and benchmark](specifications/PHASE_06_5D_RULESWATCHER.md)
for scope, limits, threat model, rollback and follow-up owners. The
delivery commit and hosted acceptance are recorded on the draft PR.

The [Scrapling evaluation](research/SCRAPLING_CANDIDATE.md) records a
candidate artifact, hashes, license and platform metadata. Required
orjson advisories and the installation approval gate leave compatibility
and performance unmeasured. No dependency or lock change was made.
Production rights, authentication, signing, tamper resistance, audit
retention, independently verified exposure, incremental drawdown
checkpoint parity and benchmarks remain gated before integration or
Guardian. Phase 3-D historical verification and pre-Phase-8 storage
performance remain separate. Await independent review and explicit owner
approval before another phase.


## P6.5D acceptance and E authorization
Owner accepted P6.5D offline foundation only. PR11 reviewed head 704865142b07ef357fe462a6f9f33e9f5b67ef5a, CI 49033434313 380 tests each OS, merged d471926bd6bf813e0f72bef01b968bd0e579b7b8. Authorize P6.5E offline policy integration only. Scrapling deferred pending advisory/license resolution and separately approved isolated trial; no dependency changes. Preserve 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, P3-D corrected audit/canonical conversion pending, pre-P8 storage gate, independent protective authority, production security and durability gates. No live fetching, AI calls, broker access, historical data modification or automatic promotion.
All D review corrections, incremental checkpoint implementation and benchmarks, verified exposure, compatibility and policy integration are mandatory in CURRENT_TASK before Guardian integration.


## 2026-12-13 Phase 6.5E offline policy integration delivery

Branch `phase-065e-policy-integration` adds version 3 of the candidate
ledger, co-located policy checks and reservation proofs, scoped holds,
paired exposure verification, incremental checkpoints, distinct
protective review, discrete strategy compatibility and redacted audit
archival. It strengthens RulesWatcher receipt, capture and validator
lineage and binds impact to the authoritative account registry. The P4–6
runtime gates, P6.5C modes, all 78 inert source references, all 146
unapproved observations and the dependency lock were preserved.

The merged baseline `5931f3fec44b90d7abebc82225a510611e16e679` passed 380
local offline installed-wheel tests. Delivery passed 403 with zero skips.
Ruff, strict mypy, import boundaries, verified binary-only installation,
empty-wheelhouse rejection, reproducible wheels, installed schema and
canonical example checks passed. The draft pull request records the
delivery commit and hosted Windows and Linux evidence.

The [specification](specifications/PHASE_06_5E_POLICY_INTEGRATION.md)
records migration, rollback, threat model, test matrix and gates.
The [raw benchmark](research/PHASE_06_5E_BENCHMARK.json) contains 88
configurations and 240 admissions, of which 201 committed, 26 returned
busy and 13 denied unreconciled exposure. All 240 incremental projections
matched their Phase 4 fixture oracle. At 100 shared accounts with 20
positions each, normal-paced p99 was 2,725.292 ms with three commits.
The burst committed one of three and returned two busy. This remains a
storage optimization and operational readiness limitation.

Production verification and source rights, authentication, signing,
operational recovery and exposure attribution remain gated. Phase 3-D
corrected audit and canonical conversion and pre-Phase-8 storage
optimization remain separate. Guardian and dispatch require explicit
owner authorization after independent review. No deployment, activation
or next phase occurred.


## P6.5E acceptance and P6.6 authorization
Owner accepted P6.5E offline only; PR12 head 51c3c0d8d02bf18ae64f14745518a675e85f68ba, CI 49080016504 403 tests each OS, merged d7f1b7680f0ea046f3882d0aca423b3679945130. Owner approved roadmap insertion P6.6 Risk and Storage Performance Optimization before P7. P7 and P8 remain separately authorized; mandatory pre-P8 performance gate remains open until explicit evidence-based acceptance. Preserve 11 firms/43 seed sources, 35 inactive, 146 unapproved observations, deferred Scrapling, P3-D canonical pilot/conversion, manual/automatic/hybrid policies, independent protective authority and production security/recovery gates.
P6.6 precedes Guardian and supersedes the previous next-phase ordering. All review corrections and performance work in CURRENT_TASK are mandatory; no production readiness implied.


## 2026-12-13 Phase 6.6 offline risk and storage delivery

Branch `phase-066-risk-storage-optimization` is based on accepted main
`5835ebb36a97d216713716898d4931945b61551d`. Candidate schema v4 adds
verified exposure indexes and exact portfolio contributions, guarded
read preflight and bounded retry, resumable checkpoint replay and an
opt-in deadline-bound writer. The admission checks, recovery contract
and stored evidence paths changed. Tests cover index parity and
invalidation, concurrent preflight, drawdown compatibility, replay,
schema migration and uncertain queue outcomes. Independent protective
authority and all original fixtures remain in place. No dependencies,
governance decisions or live scope changed.

Local offline installed-wheel acceptance passed 403 baseline tests and
410 delivery tests with zero skips. Ruff, strict mypy, import boundaries,
hash-verified binary installs, empty-wheelhouse rejection, reproducible
wheels and installed schema checks passed. The standalone 50,003-event
rebuild matched the full oracle across four reopens and preserved the
explicit reset gate. The draft pull request carries the commit and
hosted evidence.

The [specification](specifications/PHASE_06_6_RISK_STORAGE.md) records
changed controls, migration, rollback, replay, profiling and the
design-only PostgreSQL comparison. The
[raw outputs](research/PHASE_06_6_BENCHMARK.jsonl) and scripts support
reproduction. In the matched 100-account shared normal cell with 20
positions, all-outcome p95 fell from 335.571 ms to 40.970 ms across 27
attempts on each revision, with nine commits each. Pooled committed
throughput fell from 15.39 to 12.57 per second and 84 optimized
attempts exhausted the preflight retry. The sample sizes and contention
remain open performance risks.

Next gate is independent owner review of Phase 6.6. The pre-Phase-8
performance and production security/recovery gates remain open. The
Phase 3-D corrected audit and canonical pilot, Scrapling, Guardian,
Phase 8, emergency dispatch and any backend trial require separate
authorization. The 11 firms, 43 seed sources, 35 inactive sources and
146 unapproved observations are preserved.

The first hosted attempt passed all 410 Windows tests. Linux stopped
at static typing because the benchmark used a Windows-only ctypes
interface under a guard mypy could not narrow. The follow-up changes
only that platform guard and retains the benchmark measurements.


## P6.6 acceptance and P6.6B authorization
Owner accepted P6.6 offline optimization foundation only; PR13 head 14dad6d7e04d94e11758655a4ce2d06b7a7f3238, CI 49096350501 verified 410 tests each OS, merged 793826eb6f97cbb3e78250778a65c7d09efdad2d. Owner authorized P6.6B Performance Closure and Database Selection before P7. Performance gate remains open; no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies, independent protective authority and P3-D historical workstream.
P6.6B precedes Guardian and supersedes previous next-phase ordering. Scoped versioning, incremental reconciliation, isolated PostgreSQL comparison and full concurrency benchmarks in CURRENT_TASK are mandatory.


## 2026-12-13 Phase 6.6B offline performance closure delivery

Branch `phase-066b-performance-closure` extends the accepted 410-test
baseline at `5caac1cb4f3671bec8fe863d898fc9d32fb5dc6c`. The candidate
ledger migration adds account/portfolio/policy admission versions and a
separate exact record for internal-only reservations. Review now covers
automatic/hybrid and time-dependent preflight, an opt-in atomic batch,
scope and news-boundary races, migration, rollback and durable replay.
The dependency lock, original research, and independent protective and
production gates were preserved.

Local binary-only offline acceptance passed 410 baseline and 414
delivery tests. The final installed-wheel run passed all 415 tests
with zero skips after adding v4 upgrade coverage. Final Ruff, strict
mypy (Linux and Windows typing paths) and dependency, import-boundary,
wheel and schema acceptance evidence accompany the draft. A 50,003-event
rebuild matched the full oracle across four reopens and retained the
independent reset.

The [specification](specifications/PHASE_06_6B_PERFORMANCE_CLOSURE.md)
and [raw results](research/PHASE_06_6B_PERFORMANCE.jsonl) record measured
throughput, latency, contention, unknowns, migration, rollback and the
threat model. In the full 100-worker shared direct burst, commit
fraction rose from 12 to 113 of 1,200 eligible requests. Direct v5
missed the contention and completion targets. Atomic batching committed
1,200 of 1,200 and finished all 12 signals, with p95 4,209.79 ms against
the 500 ms target. The disposable loopback-only PostgreSQL prototype used synthetic,
password-authenticated roles. PostgreSQL 18.7
verified exact NUMERIC, row locks, deadlock rollback, restart, durable
idempotency and data restore. Trial binaries and cluster were removed.
Measurements do not support a production backend selection. The
draft PR carries the delivered commit and hosted workflow evidence.

Next gate is independent owner review of Phase 6.6B. The pre-Phase-8
performance gate, Phase 3-D, Scrapling, Guardian, Phase 8 and production
authorization, signing and resilience remain separate. No merge or
phase promotion occurred.


## P6.6B acceptance and P7 authorization
Owner accepted P6.6B offline foundation only; PR14 head 68f85d0835dd7731d4a12c49bdc605472b72a3c2, CI 49121717876 verified 415 tests each OS, merged f7f475069f15694a0b18108fe408a59c71bd81ff. Owner authorized P7 Account Guardian and mandatory P7.5 Integrated Performance Closure before Shiva P8. No production backend selected or performance gate closed. Preserve 11 firms/43 seed sources, 35 inactive, 146 unapproved observations, deferred Scrapling, P3-D historical data workstream, manual/automatic/hybrid policies and all prior safety gates.
P7.5 is mandatory before P8 and supersedes prior next-phase ordering. Parallel preflight, optimized atomic batching, equivalent PostgreSQL evaluation and owner-reviewed backend selection remain mandatory in P7.5. P7 scope is defined in CURRENT_TASK.


## 2026-12-13 Phase 7 offline Account Guardian delivery

Branch `phase-07-account-guardian` starts from accepted main
`3fe047e36bc10c95e1c7ac9870200b3124e912f7`. The version 6 candidate
adds an account-affine Guardian state machine, durable scoped latches
and reviewed reset, and a common transaction veto and proof for
direct and batch admissions. The separate protective outbox, bounded
scheduler and fake adapter preserve exact target identity, quantity,
reconciliation and uncertainty. The dependency lock and all
preexisting safety gates were preserved.

Local pinned offline installed-wheel acceptance passed all 415
baseline tests and 437 delivery tests with zero skips. Ruff, strict
typing, import boundaries, verified binary-only wheels, empty
wheelhouse refusal, reproducible wheels and installed schemas and
examples passed. The 50,003-event checkpoint replay matched the full
oracle across four reopens and preserved the Guardian kill latch and
checkpoint reset requirement. The draft PR records the commit and
hosted Windows and Linux acceptance.

The [specification](specifications/PHASE_07_ACCOUNT_GUARDIAN.md)
records changes, migration, rollback, threat model and test matrix.
The [raw fixture results](research/PHASE_07_GUARDIAN_BENCHMARK.jsonl)
cover the full 100-account shared burst and selected smaller variants.
In the 100-account cell, 128 of 200 monitor updates and 14 of 200
admissions committed. The two admission waves completed all outcomes
in 4,598.902 and 4,950.746 ms, with neither wave fully committed.
One simulated protective outcome was uncertain and was not retried.

Stop for independent review. No merge or later phase was initiated.
Phase 7.5 implementation and performance acceptance require separate
authorization before Phase 8. The pre-Phase-8 performance gate,
backend selection, production authentication/signing, operational
resilience, verified live-source evidence, P3-D and Scrapling remain
open and separate.

The first hosted Windows run stopped at byte-for-byte Guardian schema
verification because Git converted the new JSON artifacts to CRLF. The
follow-up applies the same mandatory LF checkout attributes as the
existing schema families. Installed schema checks and hosted acceptance
were repeated for the follow-up commit.


## P7 acceptance and P7.5 authorization
Owner accepted P7 offline Account Guardian only; PR15 head c843754a19bedadf85a006ed5e247989ab9dcd06, CI 49125286941 verified 437 tests each OS, merged 5bec5036decd36db28455dab0abd24dcc0063dda. Owner authorized P7.5 Integrated Performance Closure before P8 Shiva. Performance gate open; no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies and independent P3-D historical data workstream.
P7.5 is current authorized task; P8 remains blocked. Preserve parallel preflight, short atomic batching, equivalent pooled PostgreSQL evaluation, protective starvation and preauthorized emergency policy design findings, integrated Guardian benchmarks and owner-reviewed backend selection.


## 2026-12-14 Phase 7.5 integrated performance delivery

Branch `phase-075-integrated-performance-closure` starts from
`0a329a5c102f4303591ce4a4f024f0ae4b351ab3`. The v6 candidate adds
read-only batch preflight, deterministic exact collective allocation,
bounded immutable record caching and an opt-in reserved protective
writer. The separate pooled PostgreSQL fixture adapter exercises the
same Guardian and ledger path. The runtime dependency lock and offline
CI restrictions were preserved.

Local pinned offline acceptance passed 437 baseline and 443 delivery
tests. Final installed-wheel testing passed all 445 tests with zero
skips after adding two broker update races. Ruff, strict typing, import
boundaries, verified binary-only wheels, empty wheelhouse rejection,
reproducible builds and contracts passed. The 50,003-event replay
matched full recomputation across four reopens and retained the
Guardian kill and reset gates. The draft PR records the commit and
actual hosted Windows and Linux evidence.

The [specification](specifications/PHASE_07_5_INTEGRATED_PERFORMANCE.md)
and [raw results](research/PHASE_07_5_PERFORMANCE.jsonl) record the
matched workload, independent protective pipeline, recovery, threat
model and test limits. In the shared 100-account cell the candidate
committed 1,188 of 1,200 prospectively eligible admissions with all
concurrent maintenance writes committed. Signal p95 was 15.072 s
against 500 ms. The quiet one-account p95 was 196.013 ms against
20 ms. The priority lane reached six of six durable protection claims
within the proposed 500 ms fixture deadline. The small samples limit
latency inference.

PostgreSQL 18.7 was tested against copied synthetic v6 fixtures.
The integrated comparison, known serialization refusals, discarded
acknowledgement and checkpoint-controlled restart/restore were
measured. A larger uncheckpointed restart exceeded bounded waits.
Trial files were removed. Production backend selection, resilience
and performance acceptance remain open. Stop for independent review.
No merge, P8, production activation or change to the historical data
workstream occurred.


## P7.5 acceptance and P7.6 authorization
Owner accepted P7.5 offline foundation only; PR16 head c7fa66ec51f9e80a4fb82382f8fd4947737b2404, CI 49151973055 verified 445 tests each OS, merged ff757ace9a75d9432666ef5b3f2c35802b5411a8. Owner authorized P7.6 Hot-Path Architecture Redesign before P8 Shiva. Performance gate remains open; SQLite offline reference only, PostgreSQL evaluation open, no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies and independent P3-D historical data workstream.
P7.6 supersedes prior next-phase ordering. Continuous prepared risk state, minimal durable authorization, isolated profiling, integrated protective scheduling, process/vectorized/free-threaded experiments and equivalent backend evaluation are required. P8 remains blocked pending explicit performance acceptance.

## 2026-12-14 Phase 7.6 offline candidate delivery

The `phase-076-hot-path-redesign` branch starts from the owner-approved
authorization at `4cd6d857312717b0883cf88e9f8fc61715d57c42`. The measured
code and test tree is `d1abc5e0b207c4e3ff5a8c0197772a382ffc9c5e`.
The draft PR identifies the delivery commit and records hosted acceptance
at its exact head.

Changes cover prepared account state, the strict policy ledger path,
canonical artifact encoding, reserved protective scheduling, integrated
benchmark and exact arithmetic experiments, and Guardian parity and race
tests. [Proposed ADR A11](adr/A11-prepared-risk-authorization.md) and the
[specification](specifications/PHASE_07_6_HOT_PATH.md) record the design,
threat model and rollback. The [measurement report](research/PHASE_07_6_HOT_PATH_RESULTS.md)
and [raw observations](research/PHASE_07_6_HOT_PATH.jsonl) retain the
workload, scope and missing proof.

The original pinned offline run passed 445 tests. Local installed-wheel
acceptance passed 456 tests with zero skips. It verified Ruff, strict
typing, import boundaries, 22 wheel hashes and license declarations,
empty wheelhouse rejection, hashed offline installation, repeatable
wheel builds, contracts and installed package dependencies. Exact
50,003-event replay across four reopens matched the oracle and preserved
the Guardian kill latch and reviewed reset requirement.

The shared 100-account prepared run recorded 4,411.347 ms signal p95,
1,142/1,200 eligible commits and zero complete signals. Quiet direct
prepared p95 was 36.110 ms. All three protective claims queued behind
the 100-account, 20-position batch missed the illustrative 500 ms
deadline despite one confirmed fake effect per request and successful
reconciliation. The timing includes independent host activity.
The loopback PostgreSQL repeat verified held uncertainty, durable
lookup and checkpointed restart/restore. SQLite remains the offline
reference and backend selection remains open.

Stop for independent review. The performance, sustained protection,
prepared-path policy-hold parity, production authentication and
signing, live evidence, operational resilience, and historical-data
gates remain open. P8 requires explicit authorization, and no production
or backend promotion has occurred.


## P7.6 acceptance and P7.7 authorization — 2026-12-14
Owner accepted P7.6 experimental offline foundation only; PR17 head e3514c79cfa668af520a775876745d43460fc594, CI 49157911506 verified 456 tests on each OS, merged 428520c612e3a73bede49d528fcfdc05b27ba525. Main had advanced only by docs/SYSTEM_REQUIREMENTS.md; no code divergence. A11 remains proposed; accepted P7.5 authorization remains available. P7.6 performance and policy-hold parity gates remain open (single p95 36.110ms, shared 100 p95 4411.347ms, 1142/1200 prospective eligible commits, 46 preparation refusals, 12 legitimate Guardian vetoes, 0/12 complete waves; protective claims 606.919–837.453ms). Owner approves A12–A23 directions and P7.7 offline redesign milestones A–E as one phase. Independent account execution default with exact shared portfolio conservation and explicit partial-wave outcomes; no automatic Shiva authorization. Existing pre-P8 performance gate remains until separately revised by owner. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies, P3-D independent historical data workstream and no production backend selection. See tasks/CURRENT_TASK.md and docs/SYSTEM_REQUIREMENTS.md.

### 2026-12-16 ? Local backtesting research

The independent branch research/backtesting-validation-factory starts at accepted main
5f1c456. It adds a bounded synthetic event prototype, mock risk hook, four
small fixtures and a comparison, architecture, validation and contracts review
under docs/research/backtesting. The synthetic fixture selection passed four tests
on the pinned Windows environment. Ruff passed after fixes. No benchmark, real
data access or engine installation was performed.

The prototype has single-account unit-notional arithmetic and explicitly
synthetic fills. Locked holdouts, walk-forward orchestration, trade-level
metrics, Monte Carlo and actual policy adapters remain future work. Next gate
is review of the local research branch and patch. Phase 7.7, safety review and
the pre-Phase-8 gates remain open.

### 2026-12-16 — V5 independent backtesting research continuation

Local branch `research/backtesting-validation-factory` continues V4 `e17ea3b` from accepted main `5f1c456`. Changed research-only files: `strategy_v5.py`, `pipeline_v5.py`, `workflow_v5.py`, `test_v5.py`, `economic_simulator.py`, `validation_registry.py`, and V5 research documentation/status. The V5 increment adds two executable completed-bar strategy modes, shared incremental features, actual candidate-specific screening, strategy-driven synthetic order replay, train/validation reporting, an offline preloaded signal runtime and additional V4 journal/source-identity safeguards. No accepted application contract or risk authority was changed.

Tests actually run: focused V5 selection 6 passed after correcting the synthetic order expiry fixture; final complete research selection 30 passed in 2.02 seconds on Python 3.14.11 with one worker. Ruff and `git diff --check` passed. Synthetic workflow produced distinct strategy signals and account-specific ledger histories, one structured screen rejection, holdout denial and renamed-source repeat denial. These are fixture results, not operational or performance proof. Commit: the local research commit containing this status entry; identify by `git log -1` in the research worktree.

Open risks: no durable crash recovery, authenticated approvals, OS-level holdout security, tick/multi-timeframe strategy execution, comprehensive analytics or production live process. Accepted Brahma ownership conflicts with the requested target; the proposal is documented in a draft research ADR pending owner decision. Phase 7.7, F1/F2, production backend, broker connectivity and Phase 8 gates remain untouched. Local review of the research commit/patch is the next gate; no push or merge is authorized.

### 2026-12-16 — V6 independent strategy-runtime research continuation

Starting point: local V5 commit `a3a144d84b947475d00656a313932a8191b22427`, accepted main baseline `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. The owner approved the A24 direction assigning Brahma live-data/freshness/account-rule coordination and introducing a dedicated Live Strategy Runtime; A10's predictor ownership is superseded for future architecture. The research branch records A24 and an official blueprint amendment proposal; accepted main and production modules remain unchanged.

Changed files are confined to the research worktree: A24 and local decision register, `strategy_v6.py`, `pipeline_v6.py`, `workflow_v6.py`, `test_v6.py`, stricter `validation_registry.py`, updated synthetic V4/V5 callers/tests, V6 reports, implementation status and this project status. Source provenance is original bounded synthetic research code and accepted contracts read only; no legacy source port, dependency change or historical archive access. V6 replaces the V5 position-assuming runtime with account-scoped execution feedback, composed completed-bar strategies, bounded queue/retention, stale/gap protection and simulator-based validation. V5 remains historical evidence and is not an operational runtime.

Tests actually run during development: focused V6 selection 4, then 6, then 7 passed; V4–V6 focused selection 19 passed before the final additional tests; final complete research selection **39 passed in 2.14 seconds** on Python 3.14.11 with one worker. Ruff and `git diff --check` passed. The synthetic workflow produced distinct candidate actions, closed net and open liabilities; this is source plus fixture runtime evidence, not live or broker proof.

Open risks: memory-only state and unauthenticated feedback/approval, no durable crash recovery, no F1/F2 ledger integration, source-to-file/overlap holdout enforcement, broad strategy component coverage, true broker event semantics, full trade analytics, operational process isolation or live latency evidence. Official A24 incorporation into accepted governance and contracts is the next architectural gate. Phase 7.7, production storage, Shiva, broker connectivity and formal phase promotion remain separately gated. Commit: the local V6 research commit containing this status entry; identify with `git log -1` in the research worktree. No push or merge.

### 2026-12-16 — V7 focused independent research remediation

Starting point: V6 local commit `35ddc8f5895c0883be33b2f500c92611df80f45e` on `research/backtesting-validation-factory`; accepted main baseline remains `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. This task affects only experimental `strategy_v6.py`, `economic_simulator.py`, `pipeline_v6.py`, `trade_analytics.py`, focused V6/V7 tests, research reports and this local project status. The source is original synthetic research code; accepted financial and governance contracts were read for boundaries but not modified. A24 remains preserved. Planned tests were pending/protective liability, distinct signal/order expiry, account-specific authorization, overflow/recovery, explicit lifecycle rollback, complete-trade grouping, causal multi-timeframe alignment and historical/offline-live parity.

Implemented corrections: protective closures retain unresolved pending quantity; quarantine accepts matching protective/fill/terminal evidence while blocking new risk; order authorization consumes explicit account-specific Fraction quantity and independent order expiry; queue overflow blocks the affected market scope; explicit simulator lifecycle events replace snapshot-inferred feedback in the current bridge; screening groups complete entry-order lifecycles and reports marked equity/drawdown/open liability. Bounded completed-bar trend, momentum, volatility, UTC session and higher-timeframe mean components were added. Unsupported scopes and combinations are rejected.

Verification actually run: focused V7 selection 10 passed; final complete serial research selection **49 passed in 2.19 seconds** on Python 3.14.11 with one worker; Ruff and `git diff --check` passed; the bounded synthetic workflow completed. Patch/ZIP integrity is recorded in the review delivery. No accepted project suite, benchmark, real data or broker test was run. These are synthetic runtime checks, not production proof.

Open risks include memory-only terminal evidence, no crash recovery or authenticated feedback, only a last-terminal tombstone, unauthenticated synthetic reviewed reconciliation, incomplete hedged/multi-instrument semantics, source-file/holdout access gaps and unmeasured production resource capacity. Next gate is independent review of the local V7 commit and cumulative patch. No push, merge, production backend decision, Phase 8 or official phase advance is authorized. Commit: the local V7 research commit containing this entry, available from `git log -1` in the research worktree.

### 2026-12-16 — V8 independent shared feature research continuation

Authorized research scope only, continuing V7 local commit `26249eced37934897579e4033bec8177ebf6ff52` on `research/backtesting-validation-factory`; cumulative accepted-main base remains `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. A24 is preserved. Changed files: experimental `research_factory.py`, `strategy_v6.py`, `pipeline_v6.py`, new `shared_features.py`, `validation_v8.py`, `test_v8.py`, V8 research reports, implementation status and this status entry. Source provenance is original synthetic research code and read-only accepted contracts. No application authority, shared dependency, historical migration, main or PR #18 file changed.

V8 adds a centralized causal completed-bar feature factory, volume provenance and tick aggregation, bounded feature-based VISHNU proposals, historical/offline-live shared feature semantics, explicit higher-timeframe replay, actual simulator-connected validation, source-age fencing, retained terminal-intent conflicts, quarantined protective observations and screening risk thresholds. Acceptance is limited to synthetic research behavior. Planned focused checks cover each implemented feature's warm-up, sharing, stale source, older intent, liability hold, multi-timeframe replay, historical/live decision parity, screening thresholds and actual validation; all 93 research tests passed serially in 4.62 seconds on pinned Python 3.14.11 after the final corrections. The V6 bounded workflow replay reproduced distinct candidate actions and exact modeled open liabilities `203/2` and `263/2`. These are synthetic runtime observations, not live or market-performance proof. Ruff and `git diff --check` passed as recorded in the V8 test report.

Open risks: memory-only unauthenticated feedback/review/terminal history, no durable crash recovery, no accepted F1/F2 or Guardian integration, insufficient numerical reference vectors, incomplete venue calendar and real-volume semantics, uncalibrated latency/slippage, and application-level rather than OS-level holdout control. Next gate is independent review of the local V8 commit, cumulative patch and ZIP; no push, merge, production backend selection or phase advancement. Commit: the local V8 research commit containing this entry, available from `git log -1` in the research worktree.

### 2026-12-16 — V9 independent feature correctness and discovery continuation

Authorized scope is local research from V8 commit `580952f2cef79f2102bf64a17faec3d721f2661e`, still based cumulatively on accepted main `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. A24 and existing financial safeguards remain in place. Affected research contracts/functions are `FeatureSpec`, `FeatureStream`, `SharedFeatureFactory`, `Component`, `Runtime._conditions`, `parameter_search`, `validate_actual` and `walk_forward_select`; `strategy_v5.FeatureStream` period cap was extended for compatibility. Source provenance is original synthetic research code, hand-derived numerical vectors and published formula descriptions linked in the V9 reference report. Changed files are those research modules, `test_v9_references.py`, `test_v9_runtime.py`, V9 reports, research implementation status and this status. No production authority module, Claude worktree, PR #18, main, historical migration file or shared dependency changed.

Acceptance criteria addressed: configurable bounded 100/200-period moving averages; ROC/MFI and flat-market corrections; explicit Wilder RSI/ATR/ADX, MACD signal/histogram and stochastic %D; incremental reuse; bounded causal VISHNU search and conditions; higher-timeframe validation; training-only walk-forward selection with untouched test and selection-bias evidence. Focused serial baseline before edits: **93 passed**. Final serial research suite: **158 passed in 4.55 seconds** on pinned Python 3.14.11, one worker. Ruff and `git diff --check` passed. The bounded synthetic V6 workflow replay retained closed net `58` and `-62`, marked net `47` and `-53`, and open modeled liabilities `203/2` and `263/2`; experimental strategy IDs changed due added configuration fields. These are synthetic runtime observations, not live, broker, profitability or production performance proof.

Open risks and limitations: only synthetic numerical reference vectors; legacy rolling ADX and platform-specific EMA/MACD warm-up conventions; two-point rather than pivot-confirmed divergence; partition-reset simulator state; application-level holdout controls; unauthenticated, memory-only feedback and terminal history; no accepted Guardian/F1/F2 integration, broker parity or durable recovery. Future accepted strategy registry integration needs explicit versioned identity migration and reapproval. Next gate is independent review of local V9 commit, cumulative patch, test evidence and ZIP. No push, merge, broker connection, production backend selection or phase advancement. Commit: local V9 research commit containing this entry, obtained from `git log -1` in the research worktree.

### 2026-12-16 — V10 independent research scalability continuation

Starting point is local V9 commit `f3041bcb4845acd82cf60082219fbb7a4e6c7184` on `research/backtesting-validation-factory`, cumulative accepted-main base `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. A24 and the separation of research from accepted financial authority remain intact. Source provenance is original synthetic research code, five before-correction failing reproductions, pinned PyArrow/DuckDB package metadata and public library documentation cited in the acceleration assessment. Affected research functions/contracts: `Bar`, `ParquetResearchView.bars`, `FeatureStream.update`, `SharedFeatureFactory.update`, `Runtime.prewarm_market`, `simulate_composed`, `validate_completed_batch`, `validate_actual`, `walk_forward_select`, `parameter_search` and new `scalable_screen.py`. Changed files are those research modules, focused V10 tests, V10 research reports, implementation status and this project status. No accepted production module, Claude worktree, PR #18, main, historical migration file or shared dependency was changed.

Acceptance criteria addressed: strict validation chronology, nonoverlapping test windows, explicit mixed-timeframe rejection, 200-period causal test warm-up, stable volume provenance, shared exact feature columns and Arrow predicate masks, bounded batches, local SQLite checkpoint/resume, semantic candidate deduplication, structured preliminary rejection/defer feedback and a bounded window interface for future overnight research. The five targeted defect tests failed against V9 before edits and passed after fixes. V9 baseline research suite: **158 passed**. Final serial research suite: **176 passed in 6.55 seconds** on pinned Python 3.14.11 with one worker; Ruff and `git diff --check` passed. The bounded synthetic workflow retained closed net `58` and `-62`, marked net `47` and `-53`, and modeled open liabilities `203/2` and `263/2`, still awaiting review. These are synthetic runtime observations, not historical/live or 1,000-candidate capacity measurements.

Open risks: vector screening is preliminary and never substitutes for event-driven financial replay; economic account state does not carry across validation windows; strict synthetic cadence needs a calendar/gap policy; volume mode does not authenticate source quality; checkpoints are single-writer local research evidence without physical power-loss proof; no full 1,000+ candidate run or Kaggle overnight operation was performed. Secure holdout, authenticated feedback, accepted Guardian/F1/F2 integration and production backend selection remain gated. Next gate is independent review of the local V10 commit, cumulative patch, evidence and ZIP. No push, merge, broker connectivity or formal phase advance. Commit: local V10 research commit containing this entry, obtained from `git log -1` in this worktree.

### 2026-12-17 — Final targeted research remediation, local review pending

Starting point: V10 research commit `929a7471fa68c0e62311419d49088d8e7ab33427`; cumulative accepted-main base remains `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. Explicit authorization covers only synthetic final research-engine fixes and review packaging. Source provenance is the original local research implementation and new synthetic fixtures; no historical archive or external strategy code was used. A24 remains intact.

Changed files: research `pipeline_v6.py`, `research_factory.py`, `scalable_screen.py`, `validation_v8.py`, new `research_job.py` and `test_v11_final.py`; research review and implementation-status documents; this local project status. Affected contracts/functions: `SessionGap`, `ParquetResearchView.bars`, `validate_completed_batch`, `simulate_composed`, `screen_composed`, `FeatureTape`, `BatchCheckpoint`, `screen_batches`, `validate_actual`, `walk_forward_select` and `run_research_job`. Tests planned and run: mixed single/M5 candidate screening, checkpoint resume/config/version/payload corruption and incompatible schema, declared/undeclared session gaps through Parquet/replay/validation, and the bounded job path through economic replay and actual validation.

Final serial synthetic research suite: **183 passed in 6.46 seconds** on pinned Python 3.14.11, one worker; Ruff and `git diff --check` passed. The tests establish fixture behavior only. No full accepted project suite, historical data scan, 1,000-candidate benchmark, Kaggle execution or broker connection was run. The complete review and limits are in `docs/research/backtesting/V11_FINAL_REMEDIATION_REVIEW.md`.

Open risks: declared closures lack authenticated venue-calendar verification; checkpoint digest is not adversarial authentication or physical durability; economic state does not persist across validation folds; the job adapter does not own external scheduler authorization/retries/final persistence. Accepted Guardian/F1/F2 integration, production backend and live evidence remain gated. Commit: local research commit containing this status entry. Next gate: independent review of the cumulative patch and ZIP, then freeze the research engine upon successful review. No push, merge, PR change or official phase advancement.

### 2026-12-17 — V11 final targeted correction and local research freeze

Continued from local research commit `d4a88159fd6e4e910d8ea33097a8aeb33a91640f`. This explicit owner request finalizes V11 without a new major research version. Source provenance is existing original synthetic research code and new bounded synthetic tests. Changed files: `research/backtesting/validation_v8.py`, `research/backtesting/research_job.py`, updated `research/backtesting/test_v11_final.py`, new `research/backtesting/test_v11_freeze.py`, the V11 frozen interface and test-result reports, implementation status and this local project status. Affected contracts/functions: `validate_actual`, `walk_forward_select`, candidate higher-stream selection, `ResearchJob.to_record/from_record`, `run_research_job` and exact JSON result encoding. No accepted production authority, Claude worktree, main, PR #18, dependency or historical migration file changed.

Focused serial selection: **27 passed in 1.70 seconds**; final complete serial synthetic research selection: **187 passed in 7.56 seconds** on pinned Python 3.14.11, one worker; Ruff and `git diff --check` passed. Tests cover mixed higher-timeframe selection/sensitivity, decision-boundary scoring, source/manifest mismatch, exact JSON results and explicit deferred candidates. These are synthetic runtime observations, not historical, live, broker or capacity evidence. The interface contract and limitations are recorded in `docs/research/backtesting/V11_FROZEN_INTEGRATION_INTERFACE.md`.

The local research engine is frozen after these corrections; independent review is the next gate. Open risks: real venue calendar verification, authenticated feedback and candidate source, durable economic continuity and recovery, OS-level holdout isolation, accepted Guardian/F1/F2 integration and 1,000-candidate capacity evidence. No push, merge, official phase advance, backend selection or broker connection. Commit: local final V11 research commit containing this entry.
