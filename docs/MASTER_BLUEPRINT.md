# TRISHUL V2 — Master blueprint v0.1

Status: proposed baseline for owner ratification; implementation not authorized by this document. Date: 2026-12-11.

## Mission and non-goals
Build a modular autonomous quantitative research and controlled multi-account trading platform. Preserve original Trishul and ROLEX repositories; selectively port verified functionality into a clean V2. Start as a modular monolith with explicit interfaces and future independently deployable services. No profitability guarantee, unrestricted autonomous live execution, or premature distributed infrastructure.

## System boundaries
| Module | Responsibility |
|---|---|
| Control Plane | Configuration, approvals, dashboard, orchestration, emergency controls; never bypass risk |
| Data Factory | Versioned ticks/bars, instrument metadata, sessions, calendars, costs, quality and provenance |
| Vishnu / Research Factory | Typed hypotheses, strategy generation, screening and candidate signals |
| Brahma | Market-data coordination, sequencing, normalization, freshness and account-rule information; no independent prediction or execution authority (A24) |
| Live Strategy Runtime | Evaluate independently approved immutable strategies against causal shared features; emit typed signals, with positions updated only from reconciled execution evidence (A24) |
| Shared Feature Factory | Shared causal features for offline historical research and the Live Strategy Runtime, with bounded state and explicit warm-up |
| Validation Factory | Chronological validation, engine parity, realistic costs, rule simulation and forward evidence |
| Strategy Registry | Immutable strategy revisions, artifacts, evidence, approvals, revocation |
| Decision Engine | Approved strategy-specific signal/prediction policy; reject stale or unsupported inputs |
| Firm Intelligence | Canonical versioned rules and effective dates; propose changes, authorized humans publish |
| Multi-Account Manager | Account registry, eligibility, allocation, verified session routing and leases |
| Risk Authority / Portfolio Risk | Per-order sizing, account and shared budget checks, atomic reservations |
| Account Guardian | Independent logical guardian per account; continuous equity, drawdown, exposure, margin, health and persistent kill latch |
| Shiva | Concurrent account-affine execution, idempotent intents, bounded retries and protective operations |
| Reconciliation / Monitoring | Broker event replay, drift detection, audit trail, metrics, alerts and recovery |

## Execution flow
Approved strategy signal -> Decision Engine -> eligible accounts -> account-specific risk and guardian checks -> atomic account/portfolio reservation -> durable order intent -> concurrent Shiva workers -> authenticated account-affine adapter -> broker -> reconciliation -> ledger and guardian updates. Recheck freshness, quote, session identity and authorization immediately before submission. Unknown ACK is an ambiguous state, not permission to retry blindly. Use idempotency and broker reconciliation; do not promise exactly-once external execution. Partial fills and cancellations update reservations transactionally. Independent guardian can block new risk even when research or dashboard fails. Protective exits/cancel have separate authority; flatten/retry policy requires approval.

## Risk invariants
Account identity is explicit in every intent, snapshot, reservation and broker event. No cross-account state leakage. Use broker-verified tick size/value, currency conversion, stop distance, fees, volume step and minimum; round down, reject below minimum or unknown inputs. XAUUSD display pip convention $0.10 is distinct from broker tick size. Evaluate daily/overall/trailing/floating loss, exposure, margin, strategy/instrument/firm/portfolio/global budgets; firm-specific timezone/DST and reset semantics are versioned, not guessed. Persist kill latches and reconcile before reactivation. No blindly copied lot sizes across accounts. Serialize conflicting account/shared-budget writes; fence stale workers. Keep native terminal safety enforcement as defense in depth.

## Hot and cold paths
Hot: cached approved rules, incremental state, bounded queues, in-process checks, durable reservations, concurrent persistent sessions and reconciliation. Cold: ingestion, research, model training, backtests, reports and dashboard; isolate CPU/I/O resources. Never skip safety for latency. Benchmark p50/p95/p99/max internal and broker spans, submission/fill skew, slippage, rejection, queue depth and cold-path contention at 1/5/10/25/50/100 simulated accounts. No measured SLO yet; set targets after baseline. Use quote freshness, spread, expiry, slippage and effective RR policy.

## Research integrity
Lifecycle: IDEA -> GENERATED -> SCREENING -> VALIDATING -> APPROVED -> PAPER_TRADING -> CANARY -> LIVE -> MONITORING; rejection, pause, revalidation and retirement supported. APPROVED means research approval only, not permission for broker execution. Bind strategy ID/revision, parameters, code hash, data manifest, engine version, costs, rule version and gate evidence. Proposed ten gates: schema/identity; data quality; causal/no leakage; fast screen; event replay; robustness; locked holdout; prop compliance; forward paper evidence; independent approval. Exact thresholds and paper duration pending. Legacy profitability is historical evidence only. Vectorized screening; benchmark NautilusTrader and LEAN before assigning final roles; native MT5/NT8 parity when authorized. MT5-first demo proposed, NT8 deferred until proven.

## Contracts and persistence
Typed versioned contracts: InstrumentSpec, MarketDataManifest, FirmRuleVersion, StrategyRevision, Signal, Prediction, AccountSnapshot, RiskDecision, Reservation, OrderIntent, ExecutionEvent, GuardianState, Approval, AuditEvent. Include schema version, correlation/causation IDs, UTC timestamps, identity and provenance as applicable. Proposed Python/Pydantic, FastAPI authenticated control plane, Parquet/DuckDB for research, SQLite transactional ledger initially subject to concurrency/durability tests; PostgreSQL when justified. Durable outbox and append-only audit events; no mandatory Kafka/Redis/gRPC internal hop. Secrets outside source, scoped credentials, authenticated adapters, least privilege, structured redacted logs.

## Proposed repository layout
```
apps/{control_plane,api,dashboard,cli}/
trishul/{core,contracts,events,vishnu,brahma,shiva,decision_engine,account_management,account_guardian,risk_authority,portfolio_management,data_factory,research_factory,validation_factory,strategy_registry,firm_intelligence,monitoring,reconciliation,security}/
adapters/{mt5,nt8,nautilus,lean,market_data,economic_calendar}/
workers/{execution,research,validation,prediction,data}/
config/{firms,instruments,strategies,accounts,risk,environments}/
infrastructure/{persistence,deployment,observability,migrations}/
benchmarks/{execution_latency,multi_account,backtesting,stress_tests}/
tests/{unit,integration,regression,contract,security,performance,end_to_end}/
docs/{migration,adr,specifications,runbooks}/
scripts/
```
Create only directories needed by the authorized phase. Dependencies point toward contracts/domain; adapters implement ports, research cannot invoke broker execution directly. No circular imports or shared mutable global account state.

The owner-approved A24 direction adds a shared feature factory and dedicated
live strategy runtime. This working-branch amendment is pending review and does
not grant broker connectivity, production deployment or relief from P7.7 gates.

## Evidence baseline
Codex static audit: 677 Trishul and 693 ROLEX tracked files; 14 verified and two partially verified findings reported, not independently reproduced. Source: docs/migration/00_audit_summary.md, 10_open_architecture_decisions.md, 11_phase_zero_recommendations.md. No runtime latency or broker safety proof yet. Audit reports remain intact.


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
