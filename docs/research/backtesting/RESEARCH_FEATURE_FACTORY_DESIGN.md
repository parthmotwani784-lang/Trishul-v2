# Research Feature Factory

`features` emits per-bar close-to-close returns, rolling close mean and rolling mean absolute price change for periods 2–256. Each output carries the current bar availability time and uses only previous or current closes. The function expects chronological validated bars from the data view. It is a bounded moving window, and no permanent cache is created.

`FeatureKey` includes instrument, timeframe, dataset version, lineage, partition, implementation version, sorted parameters, start/end and availability cutoff. These keys distinguish research from holdout and different cutoff scopes. A future cache must also verify file hashes, enforce authorization, record dependency and transformation versions and prevent a caller from mislabelling a partition. Current key construction is descriptive and implements no cache isolation.

ATR, standard deviation volatility, session ranges, swing highs/lows, market structure, liquidity, fair value gaps, regime classification and multi-timeframe joins are design-only. For confirmed swings, the availability timestamp must include all right-hand confirmation bars. Higher-timeframe values must become visible only after the bar closes and arrives. Reuse feature results across candidates with identical validated key fields and bounded eviction.

