# V9 independent feature correctness and discovery review

Base: V8 research commit `580952f2cef79f2102bf64a17faec3d721f2661e`; cumulative accepted-main base `5f1c4567ec394e6b3dd7b0df878bf59f0f177303`. Work remains local on `research/backtesting-validation-factory`. A24 remains the approved research direction; no accepted production authority or phase is advanced.

## Changes

| Area | V9 behavior | Verification |
| --- | --- | --- |
| Period and memory bounds | Removed 64-period limits in legacy rolling mean and composed components. `FeatureSpec.max_bars` is configurable from the minimum required through 4096; default 512. Registered streams use only their required bounded window, including SMA/EMA/WMA 100 and 200. Registry capacity is bounded. | Long-period vectors and registry-capacity tests |
| Correctness | ROC now compares the close with **n completed intervals ago**, requiring n+1 closes. MFI classifies flow by typical-price direction; zero-flow returns neutral 50. Flat RSI is neutral 50. | Independent ROC/MFI and zero-denominator vectors |
| Variants | Legacy simple rolling RSI/ATR/ADX retain their prior names. Explicit `rsi_wilder`, `atr_wilder`, `adx_wilder`, `macd_signal`, `macd_histogram` and fast `stochastic_d` are executable. | Hand-calculated Wilder recurrence and 42-name vector suite |
| Incremental reuse | SMA and WMA maintain running sums; EMA/MACD/OBV avoid materializing price windows. Scope-indexed registry reuses exact `(instrument,timeframe,spec)` streams. | Shared identity and 100/200 vectors |
| VISHNU | Predeclared bounded parameter grid over feature, threshold, mode, stop and take. Executable level, cross, slope, two-point divergence and consecutive-bar predicates; incompatible indicator/mode and same-feature crossover pairs fail closed. | Search bounds, compatibility and causal condition tests |
| Validation | Higher-timeframe streams flow through screening, replay, original validation, actual-result validation and new walk-forward selection. Each fold scores all predeclared candidates on training data, freezes one choice, then evaluates only that choice on untouched test data. Purge and minimum complete-trade/liability gates are explicit. | Positive higher-timeframe validation and test-leakage instrumentation |

## Workflow

```mermaid
flowchart LR
  F[Predeclared bounded feature grid] --> C[Immutable candidate identities]
  D[Research bars and causal higher bars] --> T[Training slice]
  C --> T --> R[Complete-trade and liability metrics]
  R --> S[Training-only selection and frozen identity]
  D --> U[Untouched next test slice]
  S --> U --> O[Test outcome, including failures]
  O --> A[Descriptive report and independent review]
```

The test slice cannot select a candidate, alter parameters or rescue a failed training gate. The function reports all training candidate outcomes, the selected digest, training score spread, test outcome and cross-fold selection frequency. `validate_actual` restricts parameter-sensitivity replays to the first training slice. `walk_forward_select` accepts only at most eight frozen candidate digests and at most eight folds. None of these application checks enforce operating-system holdout isolation.

## Remaining blockers

Indicator vectors are synthetic arithmetic references, not parity against a second market-data vendor or broker chart. Legacy `adx` remains a rolling-DX approximation; `adx_wilder` implements Wilder smoothing. MACD EMA seeds at the first close and its signal seeds at the first available MACD line; other platforms may use different warm-up conventions. `stochastic_d` is a simple average of fast %K, not slow stochastic. Divergence is a bounded two-point slope disagreement, not a pivot or confirmed market-structure divergence. Venue sessions, calendar gaps, real volume provenance, exact production signal contracts, authenticated feedback, durable recovery, F1/F2 integration and secure holdout access remain open. Walk-forward simulator state resets at partition boundaries; live carry-over and independent holdout approval remain future gates. No historical archive, heavy benchmark, broker or dependency changes were used.

Adding explicit component/specification fields changes experimental strategy configuration digests. The bounded V6 fixture retained its financial outcomes after V9, but emitted new strategy IDs. Any future accepted registry integration needs an explicit versioned identity migration and reapproval; existing approval IDs must never be silently reused.

Next gate: independent review of the local commit, cumulative patch, numerical vectors and synthetic results. No push or merge is authorized.
