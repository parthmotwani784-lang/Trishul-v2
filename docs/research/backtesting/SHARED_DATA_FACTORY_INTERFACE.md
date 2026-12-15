# Shared Data Factory interface

```mermaid
flowchart TD
 D[Single versioned Data Factory] --> V[Vishnu research view]
 D --> S[Screening bar view]
 D --> B[Event quote and bar replay view]
 D --> X[Validation view with sealed holdout policy]
 D --> E[Future compatible live event boundary]
```

`DataProvider` defines a version, instrument, timeframe, bounded time range, availability cutoff and batch size. Other required views include ticks, bid/ask, OHLC, sessions, instrument metadata, economic events, features and coverage quality. Only `ParquetResearchView.bars` is implemented. It opens one explicitly supplied synthetic Parquet file, scans bounded Arrow batches and refuses manifests labeled validation or holdout. Its row limit bounds the fixture, and it filters event and availability times. It does not verify that file bytes belong to the claimed dataset version or lineage. Partition labels cannot protect against a caller supplying another file or importing Arrow directly. Production needs trusted catalog path resolution, immutable checksums, entitlements, timezone and quality checks, selective row-group filters, verified lineage and read-only service enforcement. A cutoff must not replace per-decision feature availability checks.

The current synthetic fixture is created under pytest's temporary directory. No migration path or historical partition is involved. The same source data and immutable version should serve consumers without per-module historical databases.

