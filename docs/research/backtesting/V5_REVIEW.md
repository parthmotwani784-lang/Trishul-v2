# V5 independent research review

V6 update: the feedback-driven runtime in `strategy_v6.py` supersedes this report's position-assuming V5 runtime for current research workflows. A24 resolves the owner-direction conflict for future architecture, while official accepted-file migration remains pending.

Scope: local experimental branch `research/backtesting-validation-factory`, continuing V4 `e17ea3b`. Accepted baseline remains `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. No official phase or production contract is promoted.

## Implemented and verified

`strategy_v5.py` defines a frozen, content-digested bar strategy with stable name/version, instrument/timeframe, warm-up period, proposal levels and research provenance. Supported executable modes are a rolling-mean momentum rule and its mean-reversion complement. They evaluate completed bars only. A bounded, incremental mean is shared by strategies with identical instrument, timeframe and period. Unknown components and invalid financial proposals are rejected. Rule candidates need no data; a synthetic calibrated candidate reads only an authorized research partition. The research registry tracks duplicates and structured rejection feedback.

`pipeline_v5.py` screens each candidate's actual reference-price signals, routes them through a synthetic decision gate, and drives the V4 economic simulator with account-specific orders. The screen uses a mid-price approximation and a configurable per-side cost. It is an early filter, not a broker or margin model. The simulator path retains quote bid/ask, fractional liability, per-account margin and synthetic stop/take mechanics. The validation function evaluates a chronological train and validation partition from actual strategy behavior and emits a reproducible digest. It is descriptive; it does not constitute locked holdout validation, walk-forward acceptance or independent approval.

The same `StrategyRuntime.on_bar` is used in historical replay and the preloaded offline continuous evaluator. Signal identity binds immutable strategy configuration, source event and action. The runtime rejects conflicting or older bars and deduplicates identical last events. Synthetic decisions reject expired signals and account-ineligible or repeated delivery. There is no call to Vishnu, backtesting or the validation registry in the evaluator. Approval objects are explicit fixture records, not authenticated production approvals.

V4 remediation: the mutation journal now recognizes both positional and keyword `offer` invocation, removes new order identity on rollback, detects conflicting duplicate order payloads, and refuses identical quotes paired with different liquidity. Negative gap stress is invalid. The synthetic holdout registry can bind SHA-256 of supplied source bytes separately from manifest name, blocks relabeling across partitions, and prevents repeat attempts through a renamed manifest after restart. Legacy registrations without source bytes remain bypassable. This is application control, not operating-system isolation.

## Measured synthetic evidence

Final serial research tests: **30 passed in 2.02 seconds** on Python 3.14.11. Ruff and `git diff --check` passed. No heavy benchmark or historical data was used. The deterministic workflow generated three candidates, rejected one mean-reversion candidate with `minimum_net`, and produced distinct simulation actions and closed results for the two rules. In the fixture, momentum closed net was -62 USD per account and mean reversion +58 USD per account; each retained open modeled liability at fixture end. The mid-price screen gave different net outcomes (1.4 and -2.6 price units). These figures are synthetic examples, not strategy performance estimates. The report digest and candidate IDs are produced by `workflow_v5.py` at runtime.

The same ordered completed-bar fixture produced byte-for-byte equal `Signal` objects and feature state in historical and offline-live evaluation. An unavailable research service is not used by the preloaded evaluator. Both account histories were independent. Existing and new test results do not establish cross-process scheduling, durable signal delivery, crash recovery or low latency.

## Unfinished requirements and blockers

The strategy contract currently supports only two completed-bar mean rules. Tick, forming-bar, multi-timeframe, session, regime, volume, trailing-stop, cooldown and account-dependent strategy state are unimplemented. The screen does not model fills, partial fills, spreads, slippage or portfolio constraints; the event simulator handles a subset but does not model venue behavior. The V4 ledger's partial-close fragments still lack complete lifecycle, spread/slippage attribution and synchronized cross-currency portfolio equity. The V5 validation orchestration is train/validation only; parameter sensitivity, walk-forward, Monte Carlo, regime and cross-instrument evaluation remain disconnected from executable outcomes. No secure holdout service or durable approved registry exists. No activation, rollback, suspension, protective-exit handoff, worker isolation, bounded runtime queue, metrics pipeline or broker interface was implemented.

The accepted blueprint assigns Brahma prediction/regime evidence. The requested live data/account-rule role conflicts with it; see proposed ADR. No accepted module was changed. Phase 7.7 authorization, F1/F2 broker ownership and contradictory evidence remediation, and production policy/Guardian integration remain separate gates. No production approval or deployment is inferred from this prototype.

## Verification record

Run from the isolated research worktree with the existing Python 3.14.11 environment, `PYTHONPATH=src;research/backtesting`, disabled pytest plugin autoload and one worker. Commands: `python -B -m pytest -q -p no:cacheprovider research/backtesting` (30 passed); `python -B -m ruff check research/backtesting` (passed); `python -B research/backtesting/workflow_v5.py` (completed with three candidates, two distinct simulator histories, one screen rejection and holdout denials). No performance claim is made.
