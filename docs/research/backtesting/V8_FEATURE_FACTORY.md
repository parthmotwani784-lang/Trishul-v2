# V8 shared feature semantics

`shared_features.py` uses immutable `FeatureSpec` parameters and bounded incremental streams keyed by `(instrument, timeframe, spec)`. Registration reuses the same stream for every strategy. Only completed bars ordered by `(available_at, event_at)` advance it; exact duplicate bars do not. New feature values are unavailable until their full warm-up. `Runtime` skips decisions with missing primary or higher evidence, including expressions containing `NOT`, so missing data cannot become a true entry predicate.

Implemented synthetic functions: SMA, EMA, WMA, MACD line, RSI, stochastic %K, stochastic RSI, CCI, Williams %R, ROC, ATR, Bollinger upper/lower, Keltner upper/lower, Donchian upper/lower, population standard deviation, rolling VWAP, OBV, MFI, tick volume, range, bullish bar, breakout high/low, rolling support/resistance, simple trend regime, UTC hour, ADX, Supertrend, and Ichimoku conversion/base and projected spans. EMA/MACD seed at the first close. RSI and ATR use simple rolling windows. ADX uses a rolling DX average, not Wilder smoothing. Ichimoku projected spans use values from 26 bars earlier. These conventions are implementation choices and require market-specific review before any accepted contract.

Volume indicators require an explicit `volume_kind` of `real` or `tick` paired with volume. The Parquet research projection reads both fields when present; incomplete schema fails. Tick volume is a count/provided synthetic quantity and does not imply exchange volume. VWAP is a rolling typical-price weighted value, not session-anchored venue VWAP. Session features are UTC-only; exchange calendars, DST transitions and rollover schedules are unsupported. Support/resistance and regime use narrow mechanical definitions; discretionary structure, liquidity zones, harmonic patterns and order-book features are unsupported. The generic numeric predicates allow VISHNU to combine indicators and filters with AND/OR/NOT and explicit stop/take proposals; they do not infer accepted prop-firm rules.

```mermaid
sequenceDiagram
  participant Feed as Completed bar feed
  participant Factory as Shared Feature Factory
  participant Runtime as Strategy Runtime
  participant Sim as Synthetic simulator
  Feed->>Factory: Ordered available bar
  Factory->>Factory: Update each unique spec once
  Factory-->>Runtime: Warm values and source provenance
  Runtime->>Runtime: Check source age and higher timeframe alignment
  Runtime-->>Sim: Account-specific proposal
  Sim-->>Runtime: Explicit lifecycle feedback
```

`CompletedBarAggregator` emits an M1/M5/M15/H1 bar only on receipt of a tick in the following bucket. The output's `available_at` is that receipt time; gaps cannot be hidden by rewriting source time. It retains constant-size OHLC state, rejects mixed volume provenance and fails closed at a configurable tick-count bound. A production aggregation interface still needs authenticated feed sequence, gap recovery and venue calendar.
