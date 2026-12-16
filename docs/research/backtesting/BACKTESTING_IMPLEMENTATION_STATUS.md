# Experimental V2 implementation status

Research-only work based on local commit 05890e3 and accepted main 5f1c456. The implementation is isolated under research/backtesting. No official governance, historical data, PR #18 or safety remediation branch was changed. All tests used one pytest worker and temporary synthetic data.

| Capability | Status and evidence |
| --- | --- |
| Shared data, quote/bar contracts | Existing MarketEvent and a bounded synthetic Parquet bar reader. Dataset metadata and DataProvider protocol are typed. Tick, session, events, coverage and authenticated catalog views remain interfaces. The current reader scans one small file and cannot prove its supplied path/lineage. |
| Strategy candidates | Frozen strategy records, stable content digest, lazy finite rule combinations, callback compatibility and in-memory deduplication. Component semantics and real data-driven discovery are design-only; a bounded observation-only mock exists. |
| Feature factory | Rolling mean, close return and mean absolute price change, with complete descriptive cache key. Remaining requested features and actual cache are design-only. |
| Screening | Bounded Python batch, deterministic rank, explicit buy-and-hold proxy, approximate cost, return, drawdown, one assumed trade and rejection reasons. Tick/unsupported strategies deferred. Actual vectorization and strategy-signal evaluation remain open. |
| Event replay | Existing one-account and one-instrument synthetic quote/close-only bar replay with market, limit, stop, pending cancellation, bid/ask, per-fill cap, rejection, latency, adverse slippage, commission, event swap and basic stop/take. Multi-account/multi-instrument, venue tick value, FX conversion, sessions, margin, liabilities and verified order lifecycle are typed design only. Stop gap fills at the next available synthetic quote. Bar high/low ambiguity is not simulated. Never treat its output as broker-realistic. |
| Financial rules | Typed policy interface and unknown-returning mock. Existing financial evaluators are not yet connected. |
| Validation | Interval purge/embargo, index-based anchored and rolling windows, bounded sensitivity and seeded block bootstrap. Holdout lock, authenticated separation, leakage-proof feature transformations, durable optimization history and stress/regime/cross-instrument orchestration remain design-only. |
| Metrics | Prototype cash/equity return and drawdown/costs; separate closed-trade gross gains/losses, win rate, factor, expectancy and averages; periodic Sharpe/Sortino. Trade matching, duration, grouped results and all other metrics remain design-only. |

The policy engine, market sessions, availability of feature source data and evidence authenticity are unverified. Pydantic partition names are caller-controlled, not enforcement. The prior simulator's position accounting is a cash-style toy, does not model FX/CFD contract economics, and partial brackets plus discretionary orders can interact unrealistically. Its event list and output grow in memory. The Arrow reader is bounded for synthetic files but does not yet offer catalog-backed filtering, tick views or a secure holdout boundary.

## Resource and verification record

On the existing pinned Python 3.14.11 environment, the serial synthetic suite ran 11 tests in 0.54 seconds with no benchmark and no real-data access. Ruff passed on the research directory. No RSS, throughput, GPU, large sweep or engine parity measurements were taken. The development laptop may be busy, so scalability and performance remain hypotheses. Run the fixture selection from the worktree with `src` and `research/backtesting` on PYTHONPATH and `python -B -m pytest -q -p no:cacheprovider research/backtesting`.

For review, prioritize trustworthy dataset catalog and holdout enforcement, deterministic per-account ledger parity, instrument and currency economics, complete causal feature lineage and finite simulation resource bounds. Integrate only under a separately approved plan after preceding safety gates and reconcile the proposed Brahma role with the existing blueprint through an approved decision record.



## V3 continuation

| Area | Implemented in synthetic V3 | Still required |
| --- | --- | --- |
| Instrument economics | Linear tick/contract relationship, min/max/step, pip/point, quote currency, causal conversion evidence, bid/ask, commissions, synthetic swap, margin and leverage. | Broker-specific pricing, tick rounding, quote-side conversion, holidays, nonlinear contracts and realistic fill calibration. |
| Multiple accounts/instruments | Separate balance, positions, latency, costs, risk limits and a shared declared-risk cap, with exact Fraction liability transfer. | Authoritative PolicyLedger/Guardian integration, atomic event rollback, actual worst-case exposure conservation and quote freshness across instruments. |
| Lifecycle | Next-quote market/limit/stop, cap-limited partial fills and closes, cancel, expiry, FIFO positions and gap stop/take. | Bar ambiguity remains unsupported, as do broker order IDs, simultaneous shared liquidity, partial fills across venue tiers and replay/restart. |
| Validation | Bounded walk-forward/purge, one-shot process-local holdout gate, seeded permutations/bootstrap/cost stress, leakage checks, sensitivity and deterministic report hash. | Secure durable holdout, complete data-flow leakage detection, event-level spread/latency stress, multiple testing correction and durable trial ledger. |
| Analytics | Synthetic realized P&L, marked equity/margin, entry-to-close fragments, lot MAE/MFE, Sharpe/Sortino, streaks, ratios, caller-provided exposure and duration. | Closed-trade lifecycle grouping, cost attribution and aggregation by instrument/session/regime; independently validated metrics. |

See [financial evidence](V3_FINANCIAL_EVIDENCE.md) and [validation and
architecture](V3_VALIDATION_AND_ARCHITECTURE.md). The serial research selection
passed 17 synthetic tests in 0.74 seconds on the existing Python environment.
No performance benchmark or historical scan was run.

## V4 review

The independent continuation adds atomic mutation journaling, modeled stop-risk, a local SQLite validation registry and partial close-fragment attribution. The V3 limitations are superseded only where specifically stated in [V4 review](V4_REVIEW.md). The serial synthetic suite passed 23 tests. Secure holdout controls and comprehensive lifecycle analytics remain open.

## V5 independent continuation

| Capability | Implemented synthetic increment | Remaining gate |
| --- | --- | --- |
| Executable strategy | Frozen versioned content-bound completed-bar momentum and mean-reversion rules; bounded rule combinations and research-partition calibration; rejection feedback. | Indicator library, tick/multi-timeframe/session/regime rules, cooldowns, trailing exits and accepted contract review. |
| Shared features and parity | One incremental rolling mean shared by instrument/timeframe/period; same evaluator for historical and offline live events; deterministic signal and feature-state IDs. | Accepted Data Factory event/sequence provenance, feed gaps, forming candles and process-level scheduling. |
| Screening and backtest | Candidate-specific signal screening with costs, deterministic rank, and account-specific simulated order replay through V4 economics. | Screen execution realism, accepted policy adapter, durable authorization, broker parity, full risk/Guardian integration. |
| Validation | Candidate-specific chronological train/validation report; optional source-byte hash binds renamed synthetic holdout manifests. | Connected walk-forward/Monte Carlo/stress acceptance, real holdout security, overlap proofs and independent review. |
| Live runtime | Preloaded offline evaluator, fixture approval check, shadow suppression, stale/duplicate bar and signal handling. | Durable authenticated approved registry, production deployment, queue/backpressure, multi-version position ownership and live feed. |
| Financial analytics | V4 partial close fragments and exact simulator liability retained; differing candidate outcomes demonstrated. | Complete lifecycle and portfolio analytics, cost decomposition and synchronized cross-currency valuation. |

See [V5 review](V5_REVIEW.md), [financial evidence](V5_FINANCIAL_EVIDENCE.md), [runtime architecture](LIVE_STRATEGY_RUNTIME_ARCHITECTURE.md), [strategy contract](STRATEGY_CONTRACT_AND_SIGNAL_SCHEMA.md), [isolation](RESEARCH_LIVE_ISOLATION.md) and the [proposed ADR](V5_PROPOSED_ADR.md). The V5 suite result is recorded in the local research status entry. No official phase advancement is authorized.

## V6 independent continuation

| Capability | Implemented synthetic V6 | Remaining review gate |
| --- | --- | --- |
| Architecture | Owner-approved A24 direction and blueprint/contract amendment proposal in isolated research branch. | Official accepted blueprint, roadmap and contract migration review; no accepted module changed. |
| Account exposure | Signal, desired, authorized, pending, actual and reconciled state separated per strategy/account; typed synthetic feedback, sequence fence, quarantine and explicit synthetic review. | Authenticated durable broker feedback, F1/F2 contradiction handling, process-crash recovery, real multi-account authority. |
| Composition | AND/OR/NOT and six functional completed-bar operations, deterministic digests and bounded generation. | Tick, multi-timeframe, session, volatility, regime, market structure, trailing exits and broad indicator library. |
| Runtime resource/freshness | Bounded market queue, signal retention, feedback-ID cache and rolling features; duplicate, stale, incomplete, missing and out-of-order market handling; blocked feed still accepts protective feedback. | Cross-process isolation, durable audit/replay, wall-clock latency and sustained capacity evidence. |
| Economic workflow | Candidate-specific synthetic quote simulator screening, independent account histories, close-fragment and liability reports, chronological train/validation from simulator. | Venue realism, exact stop/take cause, complete lifecycle/portfolio analytics, walk-forward/stress orchestration and accepted financial adapter. |
| Holdout identity | Holdout registration requires canonical manifest and supplied source bytes; source hash blocks renamed synthetic repeat attempts across restarts. | Authenticated dataset catalog, overlap analysis, content-to-file verification, OS-level isolation and approvals. |

V5 runtime code remains a historical research artifact and is **superseded** for all V6 workflows by the feedback-driven runtime. Its assumed-position behavior must not be used operationally. See [V6 review](V6_REVIEW.md) and [A24](../../adr/A24-brahma-live-strategy-runtime.md). No official phase promotion, push or merge is authorized.

## V7 focused remediation

| Capability | Current research status | Remaining gate |
| --- | --- | --- |
| Feedback safety | Protective closures retain pending intents; quarantine permits protective/fill/terminal evidence while blocking new risk; signal and submitted-order expiry are distinct; account-specific authorization quantity is mandatory. | Durable authenticated feedback, long-lived terminal ownership/conflict evidence and independent recovery approval. |
| Market scope | Queue overflow and invalid/missing/stale bars block new risk until explicit recovery and feature warm-up. | Durable queue replay, real feed completeness and process isolation. |
| Simulator evidence | Ordered synthetic lifecycle events for acceptance/rejection, fills, cancellation/expiry and protective closes; atomic in-process rollback. | Broker event authenticity, crash recovery, hedged and multi-venue semantics. |
| Screening | Original entry-order lifecycle grouping, marked equity/net, maximum equity drawdown, complete-trade count and open modeled liability. | Full cross-currency portfolio valuation, costs/MAE/MFE decomposition and real execution calibration. |
| Components | Functional bounded trend, momentum return, volatility range, UTC session and higher-timeframe mean; existing AND/OR/NOT; causal aligned completed bars. | Tick construction, multi-timeframe aggregation, holiday/DST sessions, regime/market-structure breadth and accepted contracts. |

See [V7 review](V7_REVIEW.md), [financial evidence](V7_FINANCIAL_EVIDENCE.md), [parity/components](V7_PARITY_AND_COMPONENTS.md), [workflow diagrams](V7_WORKFLOW_AND_FAILURE_PATHS.md) and [test record](V7_TEST_RESULTS.md). V5 and V6 reports remain historical evidence; V7 is the current synthetic research behavior. A24 remains owner-approved direction, not a production integration authorization.

## V8 independent continuation

| Capability | Current synthetic implementation | Remaining gate |
| --- | --- | --- |
| Feature factory | Shared registered/cached incremental Decimal streams; 36 named indicator, price action, structure and UTC functions; warm-up and volume provenance; M1/M5/M15/H1 tick aggregation. | Independent reference vectors for each indicator, venue calendars, bounded tick burst capacity and authenticated source. |
| Runtime safety | Original source timestamp freshness, retained terminal intent history with saturation quarantine, protective observation during quarantine without capacity release. | Durable authenticated broker evidence and recovery; accepted Guardian and F1/F2 integration. |
| Multi-timeframe | Explicit completed higher streams merged by availability into the historical simulator bridge; shared runtime semantics. | Production feed sequence and stronger missing-window/calendar handling. |
| Screening and VISHNU | Exact marked/drawdown/liability thresholds; lazy bounded feature combinations, filters and protective-level proposals. | Strategy-specific risk authority integration, accepted rule catalog and wider semantic validation. |
| Validation | Actual simulator walk-forward, complete-trade block bootstrap, parameter sensitivity and spread stress; holdout partition denied. | Secure holdout isolation, independent acceptance criteria and execution calibration. |

See [V8 review](V8_REVIEW.md), [feature semantics](V8_FEATURE_FACTORY.md) and [evidence/test record](V8_EVIDENCE_AND_TESTS.md). V8 is a local experimental continuation. No official phase promotion or deployment is authorized.

## V9 independent continuation

| Capability | Current synthetic implementation | Remaining gate |
| --- | --- | --- |
| Indicators | Configurable bounded memory supports 100/200-period SMA/EMA/WMA; corrected ROC/MFI; explicit Wilder RSI/ATR/ADX, MACD signal/histogram and stochastic %D. Every exposed name has at least one independent synthetic arithmetic vector. | Broader nonlinear and cross-library numerical vectors, market-specific warm-up conventions and missing-data semantics. |
| Shared calculation | Exact scope/spec registry reuse, bounded registry, rolling SMA/WMA sums and fast EMA/MACD/OBV updates. | Measured production throughput and memory; no benchmark authorized here. |
| Discovery | Predeclared capped grid, numeric levels, feature crossover, slope, two-point divergence and sequential conditions with compatibility checks. | Pivot-based divergence and accepted strategy grammar/risk policy. |
| Validation | Training-only walk-forward selection, frozen test evaluation, purge, explicit eligibility, train sensitivity and selection-frequency evidence; higher-timeframe replay on every validation path. | Secure holdout, process/durable state continuity and independent acceptance criteria. |

See [V9 review](V9_REVIEW.md), [reference vectors](V9_REFERENCE_EVIDENCE.md) and [validation/parity record](V9_VALIDATION_AND_PARITY.md). This is local research, not formal phase advancement.

## V10 independent scalability continuation

| Capability | Implemented research behavior | Remaining gate |
| --- | --- | --- |
| Validation integrity | Ordered strict chronology; no overlapping test slices; causal feature-only warm-up including higher-timeframe crossover fencing. | Continuous economic state across folds, accepted session/gap policy and secure holdout. |
| Data provenance | Explicit optional bar timeframe, aligned contiguous synthetic cadence, consistent real/tick/missing volume in Parquet, replay and features. | Authenticated venue data, calendar-aware gaps and unit/source validation. |
| Shared preliminary screen | Bounded `FeatureTape` and exact PyArrow Decimal predicate masks reused across candidates; no-entry rejection only, all uncertain cases deferred to event replay. | Independent broad parity and measured resource/capacity evidence. |
| Candidate orchestration | Lazy grid up to 100,000 declared combinations, 64-candidate batches, semantic duplicate feedback, per-candidate SQLite checkpoint/resume and bounded window interface. | Full 1,000+ run, multi-window state/financial aggregation, Kaggle environment and operations approval. |

See [V10 review](V10_REVIEW.md), [acceleration assessment](V10_ACCELERATION_ASSESSMENT.md) and [evidence/tests](V10_EVIDENCE_AND_TESTS.md). No accepted application module, dependency or production backend changed.

## Final targeted remediation — pending independent review

| Capability | Implemented synthetic behavior | Remaining gate |
| --- | --- | --- |
| Mixed timeframe batches | Candidate-specific higher-stream subsets in economic screening; exact batch scope union required. | Accepted live feed alignment and authenticated source. |
| Checkpoint provenance | Plan/dataset/boundary/configuration/engine/candidate bindings; payload digest and restore validation; incompatible legacy schema rejected. | Reviewed migration, adversarial authentication and physical durability. |
| Session gaps | Explicit aligned `market_closed` interval declarations across Parquet, feature tape, replay and validation. | Verified venue calendar and session-specific feature reset policy. |
| Research job interface | Lazy candidate factory to existing preliminary screen, economic replay and validation; structured per-candidate outcomes and bounded replay budget. | External scheduler authorization, final result persistence, resource and retry controls. |

See [final remediation review](V11_FINAL_REMEDIATION_REVIEW.md). Local VISHNU operation remains intact. Engine freeze awaits independent review.

## V11 final correction and local freeze

Mixed single/higher-timeframe candidate sets now validate using candidate-specific streams. `decision_start` fences all validation scoring while keeping prior bars as feature warm-up. The versioned job manifest and result records are JSON-serializable and preserve exact financial scalars; generator resolution remains a caller responsibility. Warm-up, budget and insufficient-validation deferrals remain explicit. The local research engine is frozen after 187 passing serial synthetic tests; independent review and all official gates remain open. See [frozen interface handoff](V11_FROZEN_INTEGRATION_INTERFACE.md).
