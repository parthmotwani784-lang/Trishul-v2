# VISHNU Robustness and Prop-Firm Compatibility Design — V4

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — robustness and prop-firm compatibility (V4)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V4 robustness and prop-firm compatibility analysis for VISHNU. Design document only — no product code. VISHNU reports strategy risk characteristics and compatibility evidence only; it does not set acceptance thresholds, authorize strategies, or replace RulesWatcher / Risk Authority / Guardian.

All calculations reuse existing baseline functions; thresholds are proposed for owner review or require explicit validated research-policy configuration — never invented by VISHNU.

## 2. Existing baseline contracts reused (V4)

| Calculation | Source | Reuse decision |
|---|---|---|
| Gross vs net P&L | `trade_analytics.py: summarize()` (gross/net per instrument), `lifecycle_summary()` | Reuse unchanged |
| Profit factor, win rate, expectancy | `research_factory.py: trade_metrics()` | Reuse unchanged |
| Sharpe / Sortino | `research_factory.py: return_ratios()` | Reuse unchanged |
| Max drawdown | `research_factory.py: screen()` (peak-to-value drawdown); `trade_analytics` lifecycle_summary | Reuse unchanged |
| Trade count / sample sufficiency | `trade_metrics()` (len(profits)); `validate_actual` (complete_trade_samples == 0 → deferred) | Reuse unchanged |
| Parameter sensitivity | `research_factory.py: sensitivity()`; `validation_v8` (≤8 sensitivity candidates) | Reuse unchanged |
| Trading-cost sensitivity | `validation_v8` (stress_spreads); `research_factory.screen(cost=...)` | Reuse unchanged |
| Adverse slippage scenarios | `validation_v3.execution_stress(profits, max_extra_cost, seed, samples)` | Reuse unchanged |
| Regime dependence | `shared_features.SUPPORTED` includes `trend_regime`; `strategy_v6` regime components | Reuse unchanged |
| Concentration/exposure | `trade_analytics.portfolio()` (by-instrument grouping) | Reuse unchanged |
| Deterministic bootstrap | `research_factory.bootstrap_blocks()` | Reuse unchanged |
| Equity-series integrity | `validate_actual` (marked_net, max_equity_drawdown, open_liability per fold) | Reuse unchanged |
| Prop-firm rule evidence | `src/trishul/rule_evidence.py`, `src/trishul/ruleswatcher.py` (referenced only) | Reuse referenced, not modified |
| Account scope | `src/trishul/a24/registry.py: StrategyRegistry` (accounts tuple, 1–100 unique) | Reuse unchanged |

## 3. V4 robustness calculations (descriptive, no thresholds)

### 3.1 Net vs gross results

`trade_analytics.summarize(account)` returns `gross` and `net` per instrument (net = gross − exit_fee − entry_fee − swap) plus `closed_net`. VISHNU reports both; net is the risk-relevant figure.

### 3.2 Drawdown and equity-series integrity

`screen()` computes peak-to-value drawdown over returns. `validate_actual()` returns `max_equity_drawdown` and `open_liability` per fold. `lifecycle_summary` marks open equity.

Design: VISHNU reports maximum drawdown per fold and aggregate; equity-series integrity is bounded by `validate_completed_batch` chronology and completed-bar causality.

### 3.3 Maximum drawdown

Reported as peak-to-trough decline on the equity/returns series (Decimal precision 80). No acceptance threshold invented.

### 3.4 Daily drawdown

Derived from per-day equity slices (not a separate baseline primitive). VISHNU documents daily drawdown as a proposed calculation requiring owner-approved fixtures before use.

### 3.5 Trailing drawdown

Not a baseline primitive. VISHNU documents trailing drawdown as a proposed calculation requiring owner approval (prop-firm relevance: trailing max-drawdown limits).

### 3.6 Trade count and sample sufficiency

`trade_metrics()` uses `len(profits)`. `validate_actual` defers when `complete_trade_samples == 0` (`insufficient_validation_trades`). VISHNU reports trade count as sample sufficiency evidence; no minimum-trade threshold invented.

### 3.7 Profit factor

`trade_metrics()` returns `profit_factor = gross_profit / gross_loss` (None if no losses). Reported descriptively.

### 3.8 Expectancy

`trade_metrics()` returns `expectancy = sum(profits) / len(profits)`. Reported descriptively.

### 3.9 Risk-adjusted returns

`return_ratios(returns, periods_per_year, target)` returns `sharpe` and `sortino` (None when undefined: len<2 or zero variance/downside). Reported descriptively.

### 3.10 Parameter sensitivity

`research_factory.sensitivity(configurations, evaluate, limit=32)` preserves every result for a predeclared bounded parameter set. `validation_v8` runs ≤8 sensitivity candidates with exact higher-stream union.

Design: VISHNU reports sensitivity across the declared set; no selection of "best" without independent review.

### 3.11 Trading-cost sensitivity

`validation_v8.validate_actual(stress_spreads=...)` (≤8 spreads, each >= base spread) and `research_factory.screen(cost=...)`. VISHNU reports how metrics degrade under higher spreads.

### 3.12 Adverse slippage scenarios

`validation_v3.execution_stress(profits, seed, samples, max_extra_cost)` subtracts up to `max_extra_cost` per trade across bootstrap paths. VISHNU reports adverse-cost paths.

### 3.13 Regime dependence

`shared_features.SUPPORTED` includes `trend_regime` and `utc_hour`; `strategy_v6` supports `regime` category components (`feature_above`/`feature_below` for regime). VISHNU reports performance by regime where regime features are declared.

### 3.14 Concentration and exposure characteristics

`trade_analytics.portfolio(accounts)` groups by instrument (gross/net/count). `lifecycle_summary` reports open liability and MAE/MFE. VISHNU reports concentration by instrument and exposure (open liability).

### 3.15 Strategy robustness

Combines the above descriptively: Monte Carlo paths (bootstrap_blocks), stress paths (execution_stress), sensitivity results, fold consistency. VISHNU reports robustness as a profile, not a pass/fail score.

### 3.16 Rejection / insufficient-evidence conditions

VISHNU flags insufficient evidence when: zero complete trades, undefined Sharpe/Sortino, deferred stages (warmup/replay-budget/trades), missing higher-timeframe sources, or mixed volume provenance. Unknown compatibility remains explicit (never inferred as compatible).

## 4. Prop-firm compatibility design (V4)

### 4.1 Multi-account compatibility

TRISHUL V2 supports accounts with different rule sets and permitted risk budgets. VISHNU designs account-specific compatibility evidence:
- A strategy could be compatible with one account but incompatible with another.
- Compatibility is determined using actual approved rules and strategy-risk representations (RulesWatcher / rule evidence, referenced).
- VISHNU does not infer applicability merely from a firm's name.
- VISHNU does not automatically resize, leverage, or authorize a strategy to fit an account (Risk Authority / Multi-Account Manager responsibilities).

### 4.2 Compatibility evidence states

VISHNU distinguishes, per (strategy, account, rule-set):
1. `verified_rule_compatibility` — actual approved rules checked against strategy risk characteristics.
2. `historical_performance` — descriptive backtest results (not proof of future compatibility).
3. `hypothetical_stress` — cost/spread/slippage stress paths.
4. `unknown_or_unsupported` — rule not covered by authoritative contracts.
5. `actual_live_authorization` — not granted by VISHNU (separately gated).

Unknown compatibility remains explicit.

### 4.3 Prop-firm rule reuse (not replacement)

VISHNU reuses `src/trishul/rule_evidence.py` and `src/trishul/ruleswatcher.py` as authoritative rule contracts. VISHNU does not hardcode or invent prop-firm rules, does not replace RulesWatcher, and does not become a prop-firm rule authority.

## 5. Drawdown distinctions (safety)

VISHNU explicitly distinguishes:
- Historical maximum strategy drawdown (backtest observation).
- Projected risk (stress/sensitivity model output).
- Per-trade risk (stop_distance-based proposal).
- Account-specific permitted drawdown (Risk Authority / Guardian decision, not VISHNU).

The owner's previously stated maximum 4% drawdown requirement is represented by the actual approved contracts (Risk Authority/Guardian); VISHNU reports strategy drawdown characteristics for those authorities to evaluate.

## 6. No invented thresholds

VISHNU does not invent acceptance thresholds for profitability, Sharpe ratio, win rate, minimum trades, robustness, or cost assumptions. Thresholds are proposed for owner review or require explicit validated research-policy configuration.

## 7. Stop point

V4 robustness and prop-firm compatibility design complete: calculations mapped to baseline functions, drawdown distinctions stated, multi-account compatibility states defined, prop-firm rule reuse confirmed, no thresholds invented. No product code. Proceed to design documents 8–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
