# V10 acceleration library assessment

This assessment used documentation and a bounded synthetic PyArrow feasibility check. It did not install a package or run a sustained benchmark. Pinned project requirements already include PyArrow `26.0.1` and DuckDB `2.0.1`; Polars and NumPy are not declared project dependencies.

| Library | Documented fit | V10 decision and gate |
| --- | --- | --- |
| [PyArrow compute](https://arrow.apache.org/docs/python/compute.html) | Native array comparison and Boolean kernels over bounded columns. | Used for exact Decimal preliminary predicates after exact round-trip verification. Unsupported decimal precision defers to replay. No accepted financial arithmetic moves to Arrow. |
| [DuckDB Parquet](https://duckdb.org/docs/data/parquet) | Column projection and filter pushdown for larger immutable datasets. | Already pinned; promising for future synthetic/reviewed Data Factory projections. No database or production backend choice was made. Requires causal availability and source-identity parity checks before use in strategy evaluation. |
| [Polars lazy](https://docs.pola.rs/user-guide/lazy/optimizations/) | Lazy query optimization and common-subplan elimination. | Not declared; no install. Evaluate only after dependency/governance approval and exact Decimal, warm-up and time-alignment parity tests. |
| [NumPy broadcasting](https://numpy.org/doc/stable/user/basics.broadcasting.html) | Fast numerical array operations. | Not declared; no install. Binary float thresholds may change boundary decisions, so it is unsuitable for exclusion or financial authority without a separately proved conservative policy. |

The chosen split is narrow: PyArrow accelerates exact, representable research predicates across bars; `FeatureTape` shares calculations across candidate strategies; the existing event-driven simulator remains the source of financial screening results. No runtime throughput, speedup or 1,000-candidate completion claim is made from the small tests.
