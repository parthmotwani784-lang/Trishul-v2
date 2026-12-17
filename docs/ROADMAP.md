# TRISHUL V2 — Gated roadmap v0.1

Every phase requires owner authorization, reviewed diff, relevant passing tests, documented limitations and explicit gate approval. Offline by default. A later phase may not bypass an earlier dependency. Phases 0–2.5 and Phase 3 software are accepted. Phases 4 and 5 are accepted offline; Phase 6 is authorized. Historical data remains a separate mandatory gate.

| Phase | Deliverable | Exit gate |
|---|---|---|
| 0 | Independent audit review, source pins, migration matrix, decisions and benchmark design | Review all reports, verify critical source findings, approve applicable ADRs and fixtures; runtime gaps recorded |
| 1 | Repository foundation, package boundaries, CI, secret hygiene, test harness | Clean reproducible offline build; dependency boundaries and CI verified |
| 2 | Typed contracts, event identity, clock, persistence interfaces | Schema roundtrip/version tests, invalid inputs rejected, deterministic fixtures |
| 2.5 | Standard CPython 3.14.11 runtime modernization | Hosted offline regression on Windows and Linux, deterministic comparison against Python 3.12.16, and independent review |
| 3 | Data Factory software and instrument registry | Accepted: causal data, immutable manifests, offline tests and real sample |
| 3-D | Historical acquisition and full real-data validation (parallel) | Mandatory before real-data strategy research/backtesting validation and release readiness; does not block offline Phases 4–8 |
| 4 | Firm Intelligence | Versioned rule schema, reset/DST/trailing/floating boundary tests; synthetic rules until verified |
| 5 | Risk Authority and ledger | Golden sizing, below-minimum rejection, atomic account/portfolio reservation, crash/replay and concurrency tests |
| 6 | Multi-Account Manager | Account eligibility, allocation, session lease/fencing, no cross-account leakage, independent budgets |
| 7 | Account Guardian | Continuous account-wide state, stale/disconnect denial, persistent kill, protective path, restart and floating breach tests |
| 8 | Shiva offline execution and reconciliation | Fake broker wrong-account denial, partial fill, duplicate, ambiguous ACK, cancel, restart, authentication and load tests |
| 9 | Validation/backtesting adapters | Common immutable fixtures, causal parity, cost/rule realism, benchmark evidence and engine ADR |
| 10 | Vishnu | Typed hypotheses, exact strategy mapping, deterministic signal generation, no direct broker access |
| 11 | Brahma and Live Strategy Runtime | A24 data coordination and freshness; approved immutable strategies consume shared causal features and emit signals, with reconciled execution feedback |
| 12 | Research lifecycle and approval | Ten gates specified, locked holdout, immutable artifacts, revocation, no automatic promotion |
| 13 | Control Plane/dashboard | Scoped authorization, audit, emergency controls, read-only monitoring cannot block hot path |
| 14 | Integrated offline validation and release readiness | End-to-end fault injection, cold-path stress, recovery, security review, runbooks and owner signoff |
| 15 | Separately authorized demo / paper / canary | Verified demo identity, bounded permissions, kill/cancel rehearsal, forward evidence; each promotion separately approved |
| 16 | Live readiness review only | Independent risk/security/operations approval, documented limits and rollback; no automatic live enablement |

## First functional milestone: Minimal Safe Execution Prototype
Phases 2–8 produce synthetic signal -> account allocation -> guardians -> risk reservations -> concurrent fake broker -> reconciliation -> latency report. No Vishnu/Brahma or live broker required. Data and rules can use explicitly labeled synthetic fixtures. Real demo is a later separately authorized gate.

The owner has authorized isolated synthetic A24 development alongside the
frozen offline SHIVA baseline. Production integration still requires feature
and signal parity, authenticated data and broker evidence, recovery, resource
isolation and the outstanding P7.7 performance and migration gates. This
authorization does not automatically promote any phase.

## Benchmark protocol
Freeze hardware/software versions, data, seeds, account counts and workload; measure monotonic timestamps for decision, risk, queue, submission, ACK and fill separately. Test 1/5/10/25/50/100 simulated accounts, normal/burst load, research contention, stale quotes, disconnect, wrong identity, partial fills and crash recovery. Report p50/p95/p99/max, first-last skew, slippage distribution, rejects, resource usage and failures. Do not confuse simulation with broker latency. No performance target is accepted until baseline reviewed.

## Definition of done
Tests actually executed with commands/results; source provenance; no unresolved critical safety defects in scope; limitations and rollback documented; status updated; owner gate approval recorded. No phase automatically advances.


## Owner acceptance — Phase 2 / Phase 3 authorization
Owner accepted Phase 2 reviewed head 08a126148ab4ff1f95fabca5ec90d96ff56fab53, CI run 48851063867 passed both hosts, PR #2 merged at 8050b033e391ed712fd0de5631f7232be18f68ca. Owner authorized revised Phase 3 with DuckDB, PyArrow, Parquet, required dependencies, bounded Dukascopy pilot and offline MT5 collector testing. No actual MT5 connection, bulk download, trading, legacy ports or Phase 4 authorized. Hosted CI evidence pertains to reviewed head; merged tree not independently retested. Historical status statements superseded by this record.


## Owner acceptance — Phase 2.5 / Phase 3 resumption
Owner explicitly accepted reviewed head bb1a2bb3a41a77bae28afa9fcf46e81b4d26b288; CI run 48882019375 passed Windows and Linux (98 tests each, zero skips, offline isolation). PR #3 merged at 1e38d65dcc686c2640f7b4d06bf546af5b7dc606. Standard CPython 3.14.11 and uv 0.13.14 are the accepted baseline; 3.12.16 rollback d879676bd9b669ea4b809def1bf67cf9284ccb01. R01 provisioning, R02 obsolete workflow, R03 premature dependency scope resolved. Review limitations: no independent local rerun or exhaustive lock/upstream audit; merged tree acceptance required before P3. Benchmark median 3.831s vs 3.642s (+5.2%, overlapping ranges, uncontrolled load); no production latency conclusion. SQLite Windows 3.55.0 vs Linux 3.45.1 requires review before ledger; LEAN engine runtime compatibility pending; platform-specific interpreter builds and executable-scoped Windows egress are not production sandbox guarantees. Owner resumes P3 under previously approved real-data scope only. No live MT5, bulk download, trading, legacy ports without rights or Phase 4. This record supersedes earlier paused/review status.


## Owner-approved parallel development
Owner acceptance 2026-12-12: Phase 3 software accepted separately at reviewed head 224f5ce5411c0eb598f784abbbb415918a6e5b34, CI 48976459531 (161 tests each Windows/Linux), merged PR #4 b8f0f53d513b8b05a595534dcbdf68fce010ac2a. Phase 3-D historical acquisition remains mandatory before real-data strategy research/backtesting validation and release readiness; not a prerequisite for offline Phases 4–8. No data rights, quality or safety gate waived. XAUUSD 60 archives missing at last report; 7,471,965 quotes/26 partitions reported, private files not independently inspected. Other FX symbols pending separate budgets. Query Python materialization 11.454s median for 342432 ticks, session gap classification and cross-source validation pending. No independent local rerun or merged-tree CI yet. Owner authorizes Phase 4 offline Firm Intelligence only; later phases require explicit approval.
See tasks/P3_HISTORICAL_DATA.md and tasks/CURRENT_TASK.md. This supersedes prior conflicting gate status.


## Owner acceptance — Phase 4 / Phase 5 authorization
Owner acceptance 2026-12-12: Phase 4 offline Firm Intelligence accepted at reviewed head 798122124aa3024569995bdca7f6001f103ca613; CI 49000177639 passed 196 tests on each Windows/Linux; PR #5 merged at 6469c841343522801752889a02274b9d36fa14f0. No independent local rerun or merged-tree CI yet. Synthetic rules only; exact reset snapshots, continuous evidence, incremental durable state, revision transitions and verified firm policies remain gated. Owner authorizes Phase 5 Risk Authority and ledger offline only. P3-D remains separate; no historical downloads or local dataset modifications, broker connections, trading, legacy copying without rights, or Phase 6.


## Owner acceptance — Phase 5 / Phase 6 authorization
Owner acceptance 2026-12-12: Phase 5 accepted as offline prototype at 9a580762d96866a2faaadc344700192e34b996e8; CI 49002449887 passed 235 tests each Windows/Linux; PR #6 merged ddcb9b50b0f0b8b0a66cd28ce6f3965e12cffbab. No independent local rerun or merged-tree regression yet. SQLite remains candidate, not production selection. Single worker 500/500 p50/p95/p99/max 16.428/20.924/24.467/27.156 ms; four workers 486/500, 14 busy (2.8%), 17.230/297.651/673.154/766.070 ms, synthetic Windows benchmark, 500ms busy timeout. Require bounded serialized-writer comparison and multi-account workload evidence before integrated execution acceptance; no durability weakening or production SLO claim. Outstanding safety gates: reconcile financial values of snapshot and firm evidence (not timestamp alone); calculate proposed margin; reprice actual fill risk; release committed exposure only on verified position closure; persistent guardian and protective authority; verified firm policies, reset snapshots and continuous evidence; session evolution/fencing; power-loss/disk-fault/backup restoration. Also ensure unknown ACK cannot be cleared by stale or ambiguous reports, replayed intent is not dispatch authority, and conflicting broker evidence blocks new risk until reconciled. Owner authorizes Phase 6 offline only; P3-D remains independent. No downloads, dataset modifications, broker connections, trading, unauthorized dependencies or legacy copying, Phase 7 or automatic promotion.


## Phase 6 acceptance and Phase 6.5 extension (supersedes earlier gates)
Owner acceptance: Phase 6 offline accepted at 1a84f44383eb6f5011261e80b85e8bf3730c920c, CI 49009793644 passed 255 tests on each OS, PR7 merged 7d9620f9c97502ff61baa463bcae3197551a0059. No independent local rerun or merged-tree CI yet. Mandatory storage performance gate before Phase 8 acceptance: 100-account shared burst concurrent 151/200 committed, 49 busy, successful p99 3032.307ms; serialized 9/200, 191 busy, p99 200.456ms; no production storage selection. Preserve all prior safety gates. Owner authorizes Phase 6.5A research only before B schema, C evaluation, D integration and Phase7 Guardian. P3-D remains separate.
Phase 6.5A official research; B universal typed rule schema; C deterministic evaluation; D integration with P4–6, Guardian and backtesting interfaces. Each separately reviewed. Strategy-to-account compatibility is a logical Decision Engine/Risk Authority component, with validated account-specific risk profiles, accept/resize/reject/unknown, no unvalidated scaling; full validation P9/P12. See tasks/CURRENT_TASK.md for research scope.


## RulesWatcher V2 — owner-approved revised gates
Owner authorizes P6.5A-R research and design only. P6.5A PR #8 remains unaccepted/unmerged pending expansion. Revised gates: A initial research; A-R legacy RulesWatcher audit and targeted expansion; B universal typed schema/versioned store; C deterministic evaluator; D RulesWatcher V2 background implementation; E integration/compatibility/validation; P7 Guardian thereafter. Each implementation gate requires explicit owner approval. No automatic policy activation or risk increases; preserve P3-D and pre-P8 storage performance and all prior safety gates.
RulesWatcher is a cold-path background module: official-source discovery, scheduled fetch, content/version diff, untrusted AI extraction into proposals, evidence validation, account impact assessment, manual approval and immutable publication. Trading reads local approved revisions only. Material uncertainty blocks new risk without removing protective authority. Configurable proposed schedules: active accounts 6h, other firms daily, discovery weekly, audit monthly; no monitoring started by this authorization.


## P6.5 research acceptance and B authorization
Owner accepted P6.5A and A-R research/design only. PR8 reviewed head eda679a78da106715acbe2be406086b020cb6fff, CI 49021707040 255 tests each OS, merged 9362dd00db30ca76e679c5088585582b7582f8bb. 146 observations, 78 source entries, 67 planned cases, 140/600 program-family cells; incomplete coverage, no live policy verification. Authorize P6.5B only. C evaluator, D watcher, E integration, P7 Guardian separately gated. Preserve P3-D and mandatory pre-P8 storage performance gate (P6 100-account shared burst concurrent 151/200, p99 3032.307ms; serialized 9/200, p99 200.456ms), no production storage selection.
B includes unsupported-rule registry, typed evidence and immutable policy store, synthetic approval tests, monitoring capacity analysis and no live activation. See CURRENT_TASK for exact scope.


## Owner-approved initial firm scope and Scrapling candidate
Initial RulesWatcher support is limited to Apex Trader Funding, FTMO, FundedNext, FundingPips, Alpha Capital Group, FXIFY, The5ers, E8 Markets, Goat Funded Trader, Blue Guardian, Maven Trading (43 of 78 registered source entries). Retain other nine firms and 35 entries as inactive research; no scheduled monitoring or account activation for them initially. Generic schema remains extensible; adding firms requires verified sources, coverage and authorized configuration, not core code changes. Discover official root directories, help centers, terms and new program pages for selected firms in D, respecting access restrictions. Scrapling (D4Vinci/Scrapling) preferred candidate behind replaceable adapter, pinned external dependency rather than fork; evaluate exact Python 3.14.11, Windows/Linux, licenses/transitive dependencies, SSRF/redirect controls, resource budgets, offline fixtures and performance in D before adoption. No bypass of access controls. PDF extraction separate. B remains offline, no Scrapling install or network/scheduler implementation; capacity analysis uses 43 selected entries with deduplication, retries, discovery and active cadence, plus 78-entry expansion scenario. Preserve all existing safety, manual approval, historical and storage performance gates.


## P6.5B acceptance and C authorization
Owner accepted P6.5B offline foundation only; PR9 head e8db622da73b59966690d331f8e18b5fd41c95d6, CI 49026783294 283 tests each OS, merge 41cf6f18900b93a29dbb8c9ff6ab715d5246dd12. Authorize P6.5C deterministic evaluator and manual/automatic/hybrid account rule configuration backend only. Mandatory completeness, evidence binding, source authority, revision transitions, fractional lots, compatibility units/account identity and rejected approval audit corrections required. Production authentication/signing and storage resilience remain gates before operational activation. Preserve 11-firm scope, Scrapling candidate in D, 146 unapproved observations, P3-D, pre-P8 storage performance, independent protective authority, manual approval and all prior gates. D/E/P7 separately authorized; dashboard P13.
Manual account policies support explicit enabled/disabled/unknown, account-specific verified terms and stricter internal constraints; automatic/manual/hybrid modes share deterministic evaluator. No silent loosening or omission. See CURRENT_TASK for exact scope.


## P6.5C acceptance and D authorization
Owner accepted P6.5C offline only; PR10 head 2094bd0c678f082af89e7fd6d990091f00d585c4, CI 49030462079 331 tests each OS, merged c784c83ada33c5dd7fe54611c1fbb43aec097346. Authorize P6.5D RulesWatcher V2 offline implementation and Scrapling compatibility evaluation only. Preserve manual/automatic/hybrid policies, 11 selected firms/43 seed URLs, 9 inactive firms/35 sources, all 146 unapproved observations, independent protective authority, P3-D audit pending (owner reports download complete), pre-P8 storage performance gate, production identity/signing/recovery gates. No live firm fetch, paid AI, broker access, historical data modification, automatic policy activation or phase advance.
Review corrections and explicit dependency approval gate are specified in CURRENT_TASK; incremental drawdown and exposure verification mandatory before Guardian integration.


## P6.5D acceptance and E authorization
Owner accepted P6.5D offline foundation only. PR11 reviewed head 704865142b07ef357fe462a6f9f33e9f5b67ef5a, CI 49033434313 380 tests each OS, merged d471926bd6bf813e0f72bef01b968bd0e579b7b8. Authorize P6.5E offline policy integration only. Scrapling deferred pending advisory/license resolution and separately approved isolated trial; no dependency changes. Preserve 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, P3-D corrected audit/canonical conversion pending, pre-P8 storage gate, independent protective authority, production security and durability gates. No live fetching, AI calls, broker access, historical data modification or automatic promotion.
All D review corrections, incremental checkpoint implementation and benchmarks, verified exposure, compatibility and policy integration are mandatory in CURRENT_TASK before Guardian integration.


## P6.5E acceptance and P6.6 authorization
Owner accepted P6.5E offline only; PR12 head 51c3c0d8d02bf18ae64f14745518a675e85f68ba, CI 49080016504 403 tests each OS, merged d7f1b7680f0ea046f3882d0aca423b3679945130. Owner approved roadmap insertion P6.6 Risk and Storage Performance Optimization before P7. P7 and P8 remain separately authorized; mandatory pre-P8 performance gate remains open until explicit evidence-based acceptance. Preserve 11 firms/43 seed sources, 35 inactive, 146 unapproved observations, deferred Scrapling, P3-D canonical pilot/conversion, manual/automatic/hybrid policies, independent protective authority and production security/recovery gates.
P6.6 precedes Guardian and supersedes the previous next-phase ordering. All review corrections and performance work in CURRENT_TASK are mandatory; no production readiness implied.


## P6.6 acceptance and P6.6B authorization
Owner accepted P6.6 offline optimization foundation only; PR13 head 14dad6d7e04d94e11758655a4ce2d06b7a7f3238, CI 49096350501 verified 410 tests each OS, merged 793826eb6f97cbb3e78250778a65c7d09efdad2d. Owner authorized P6.6B Performance Closure and Database Selection before P7. Performance gate remains open; no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies, independent protective authority and P3-D historical workstream.
P6.6B precedes Guardian and supersedes previous next-phase ordering. Scoped versioning, incremental reconciliation, isolated PostgreSQL comparison and full concurrency benchmarks in CURRENT_TASK are mandatory.


## P6.6B acceptance and P7 authorization
Owner accepted P6.6B offline foundation only; PR14 head 68f85d0835dd7731d4a12c49bdc605472b72a3c2, CI 49121717876 verified 415 tests each OS, merged f7f475069f15694a0b18108fe408a59c71bd81ff. Owner authorized P7 Account Guardian and mandatory P7.5 Integrated Performance Closure before Shiva P8. No production backend selected or performance gate closed. Preserve 11 firms/43 seed sources, 35 inactive, 146 unapproved observations, deferred Scrapling, P3-D historical data workstream, manual/automatic/hybrid policies and all prior safety gates.
P7.5 is mandatory before P8 and supersedes prior next-phase ordering. Parallel preflight, optimized atomic batching, equivalent PostgreSQL evaluation and owner-reviewed backend selection remain mandatory in P7.5. P7 scope is defined in CURRENT_TASK.


## P7 acceptance and P7.5 authorization
Owner accepted P7 offline Account Guardian only; PR15 head c843754a19bedadf85a006ed5e247989ab9dcd06, CI 49125286941 verified 437 tests each OS, merged 5bec5036decd36db28455dab0abd24dcc0063dda. Owner authorized P7.5 Integrated Performance Closure before P8 Shiva. Performance gate open; no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies and independent P3-D historical data workstream.
P7.5 is current authorized task; P8 remains blocked. Preserve parallel preflight, short atomic batching, equivalent pooled PostgreSQL evaluation, protective starvation and preauthorized emergency policy design findings, integrated Guardian benchmarks and owner-reviewed backend selection.


## P7.5 acceptance and P7.6 authorization
Owner accepted P7.5 offline foundation only; PR16 head c7fa66ec51f9e80a4fb82382f8fd4947737b2404, CI 49151973055 verified 445 tests each OS, merged ff757ace9a75d9432666ef5b3f2c35802b5411a8. Owner authorized P7.6 Hot-Path Architecture Redesign before P8 Shiva. Performance gate remains open; SQLite offline reference only, PostgreSQL evaluation open, no production backend selected. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies and independent P3-D historical data workstream.
P7.6 supersedes prior next-phase ordering. Continuous prepared risk state, minimal durable authorization, isolated profiling, integrated protective scheduling, process/vectorized/free-threaded experiments and equivalent backend evaluation are required. P8 remains blocked pending explicit performance acceptance.


## P7.6 acceptance and P7.7 authorization — 2026-12-14
Owner accepted P7.6 experimental offline foundation only; PR17 head e3514c79cfa668af520a775876745d43460fc594, CI 49157911506 verified 456 tests on each OS, merged 428520c612e3a73bede49d528fcfdc05b27ba525. Main had advanced only by docs/SYSTEM_REQUIREMENTS.md; no code divergence. A11 remains proposed; accepted P7.5 authorization remains available. P7.6 performance and policy-hold parity gates remain open (single p95 36.110ms, shared 100 p95 4411.347ms, 1142/1200 prospective eligible commits, 46 preparation refusals, 12 legitimate Guardian vetoes, 0/12 complete waves; protective claims 606.919–837.453ms). Owner approves A12–A23 directions and P7.7 offline redesign milestones A–E as one phase. Independent account execution default with exact shared portfolio conservation and explicit partial-wave outcomes; no automatic Shiva authorization. Existing pre-P8 performance gate remains until separately revised by owner. Preserve all prior safety gates, 11 firms/43 seed sources, 35 inactive sources, 146 unapproved observations, deferred Scrapling, manual/automatic/hybrid policies, P3-D independent historical data workstream and no production backend selection. See tasks/CURRENT_TASK.md and docs/SYSTEM_REQUIREMENTS.md.
