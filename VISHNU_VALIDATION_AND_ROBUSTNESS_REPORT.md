# VISHNU Validation and Robustness Report (V3/V4)

> Historical evidence; see [independent corrections and qualification](VISHNU_INDEPENDENT_REVIEW_REPORT.md).
> Validation folds, duplicate screening, exact economic conversion and partial-rule
> qualification were corrected on 2026-12-27. Descriptive robustness stays unverified.

**Stage:** V3 — Screening and validation; V4 — Robustness and prop-firm compatibility
**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Verified baseline:** eb60f493d304a03419e8dfd3364adc8162a50f59
**Tests:** test_screening: 7 passed; test_robustness: 7 passed

## 1. Purpose

V3 implements configurable qualification workflows for candidate screening, training/validation separation, independent out-of-sample evaluation, walk-forward validation, parameter selection without out-of-sample optimization, transaction-cost/spread/commission/slippage assumptions, insufficient-sample and invalid-evidence handling, explicit rejection reasons, and reproducible evaluation reports.

V4 implements qualification workflows for parameter sensitivity, market-regime robustness, trading-cost sensitivity, drawdown analysis, strategy risk requirements, rule-version-specific prop-firm compatibility, account-specific compatibility, and unsupported/uncertain rule handling — with clear rejection and unverified classifications.

All economic replay is delegated to existing baseline contracts (`pipeline_v6.screen_composed`, `validation_v8.validate_actual`, `validation_v8.walk_forward_select`, `economic_simulator`). VISHNU adds typed workflows, explicit rejection reasons, and reproducible reports. No fabricated performance measurements; no universal profitability thresholds without owner-approved configuration.

## 2. Components

### `src/vishnu/screening.py` — `ScreeningEngine` and `ValidationEngine`

- `ScreeningEngine.screen(strategies, bars, config)` — wraps `pipeline_v6.screen_composed`; typed `ScreeningResult` with `qualified`/`rejected`/`deferred` verdicts and explicit `rejection_reason`; chronological partition guards (train/validation split from `research_factory.partitions`); no strategy is screened twice with different identities (identity computed once per candidate).
- `ValidationEngine.validate(strategy, bars, partition)` — wraps `validation_v8.validate_actual`; typed `ValidationResult`; independent out-of-sample evaluation on the declared partition only.
- `walk_forward_select(...)` — parameter selection bounded to training slices; walk-forward folds via `validation_v8.walk_forward_select` (anchored/rolling, non-overlapping); out-of-sample folds never used for tuning.
- Transaction-cost assumptions (spread, commission, slippage) passed through as configuration (`spread`, `max_fill`, `portfolio_limit`); never hardcoded as acceptance thresholds.
- Insufficient samples or invalid evidence → `deferred` verdict with reason; never qualified by default.
- Reproducible evaluation reports: deterministic seeds, deterministic experiment identity.

### `src/vishnu/robustness.py` — `RobustnessEngine` and `CompatibilityEngine`

- `RobustnessEngine.assess(strategy, bars, ...)` — walk-forward validation with parameter sensitivity (`sensitivity_variants`), cost stress (`stress_spreads`), session gaps; drawdown analysis descriptive only; result carries `RobustnessResult` with descriptive metrics, no profitability claim ("historical robustness does not guarantee future profitability").
- `CompatibilityEngine.assess_account(strategy, bars, rule_resolver, account)` — rule-version-specific prop-firm compatibility via injected `rule_resolver` (no hardcoded rules; no RulesWatcher replacement):
  - Supported rule with pass → compatible.
  - Unsupported/unknown rule → `unverified` (`None`), never approved.
  - Authoritative rule evidence required; unresolved evidence → unverified.
  - Governing 4% max strategy drawdown-risk envelope enforced against the governing definitions; account-specific limits may be stricter and are checked first.
  - Guardian protection and stricter account limits are never bypassed.
- No behavioral substitution; no inference of applicability from firm name.

## 3. Evidence

- 14 V3/V4 tests pass: typed screening results, empty/too-many-strategy handling, non-chronological/empty partition rejection, typed validation results, walk-forward with no candidates, robustness descriptive result, cost-stress sensitivity, unsupported rule → unverified, authoritative rule → compatible, stricter account limit → incompatible, resolver failure → unverified.
- All results descriptive; no profit-factor/Sharpe/win-rate/min-trade thresholds invented.
- Rejection reasons explicit and testable.

## 4. Limitations

- Daily/trailing drawdown calculations and owner-approved drawdown fixtures are not yet defined; compatibility on drawdown grounds is marked unverified where fixtures are absent (see `VISHNU_REMAINING_INTEGRATION_GATES.md`).
- Prop-firm rule resolution depends on an injected resolver; no default rule database is implemented (unknown = unverified by design).
