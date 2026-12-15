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
