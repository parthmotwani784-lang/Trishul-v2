# VISHNU Dataset and Feature Qualification Report (V1)

> Historical evidence; see [independent corrections and qualification](VISHNU_INDEPENDENT_REVIEW_REPORT.md).
> Payload/source classification, feature computation and availability were corrected on 2026-12-27.

**Stage:** V1 — Dataset and feature qualification
**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Verified baseline:** eb60f493d304a03419e8dfd3364adc8162a50f59
**Tests:** test_dataset_qualification: 6 passed; test_feature_qualification: 5 passed

## 1. Purpose

V1 qualifies small deterministic synthetic research datasets and feature configurations: provenance and immutable identity, coverage and integrity evidence, timestamp/symbol/feature alignment, missing and duplicate detection, feature availability timestamps, chronological train/validation/out-of-sample partitions, look-ahead and information-leakage prevention, explicit warm-up and insufficient-data handling, and reproducible dataset/feature fingerprints.

Only synthetic datasets are used. The HistData archive is never accessed, scanned, read, or modified. Synthetic qualification never certifies actual historical datasets.

## 2. Components

### `src/vishnu/fixtures/synthetic.py`

- `utc()` — deterministic, second-aligned UTC timestamps.
- `make_synthetic_bars()` — bounded (1–10,000 bars), strictly ordered, causal synthetic bar stream; every bar's `available_at` is after its `event_at` (feature consumption is causal); `Bar` validated through `research_factory.Bar`.
- `make_synthetic_dataset()` — `research_factory.Dataset` over a synthetic bar stream; dataset identity derived from contents (version, instrument, timeframe, partition, start/end, availability cutoff, lineage); any change to bars, window, or provenance changes the manifest.

### `src/vishnu/dataset_qualification.py` — `DatasetQualifier`

- `qualify(dataset, bars)` — dataset qualification without mutation:
  - Provenance and immutable identity (`DatasetIdentity` with SHA-256 content fingerprint).
  - Integrity: UTC timestamps, `start < end`, `available_at >= event_at` for every bar, bar OHLC validity, strictly increasing `event_at`.
  - Coverage and integrity evidence: symbol/timeframe coverage, row counts within `MAX_ROWS`.
  - Alignment: timestamp/symbol/feature alignment across the bar stream.
  - Missing data and duplicate detection: duplicate `event_at` rejected; gaps reported.
  - Feature availability timestamps from `availability_cutoff`.
  - Registration in `validation_registry.ValidationRegistry` (read-only identity binding; no mutation of existing rows).
- `chronology_parts(samples, train_end, validation_end, test_start)` — chronological train/validation/test partition delegating to `research_factory.partitions()`; enforces `train_end < validation_end < test_start` so no look-ahead leakage crosses a boundary; returns typed partition bounds.

### `src/vishnu/feature_qualification.py` — `FeatureQualifier`

- `qualify(spec, dataset, factory)` — feature configuration qualification:
  - `FeatureSpec` validated (period/fast/slow/multiplier/max_bars/signal_period bounds); invalid specs rejected with reasons.
  - Reproducible `FeatureKey` fingerprint via `research_factory.feature_key(dataset, implementation, parameters)` — parameters joined as `key=value` pairs; any parameter change produces a different key.
  - Warm-up handling: warm-up bars derived from `FeatureSpec.slow` (default dominates); insufficient warm-up defers qualification with an explicit reason; never fabricates warm-up data.
  - `stream_value()` — causal feature stream value at a given timestamp from `shared_features.FeatureStream`/`SharedFeatureFactory` (read-only reuse); no future-bar access.
- All delegation targets are existing baseline contracts (`research_factory`, `shared_features`); VISHNU adds typed qualification workflows only.

## 3. Evidence

- 11 V1 tests pass (6 dataset + 5 feature): valid qualification, invalid spec rejection, reproducible fingerprint, duplicate detection, warm-up deferral, causal stream values, partition boundary enforcement.
- All datasets synthetic and disposable (max 10,000 rows bound enforced in fixture).
- No Historical Data Factory reader was pointed at the active archive.

## 4. Limitations

- Warm-up and drawdown calculation details for live account compatibility are not owner-approved fixtures; see `VISHNU_REMAINING_INTEGRATION_GATES.md`.
- Qualification is on synthetic data only; it is evidence of pipeline behavior, not of historical dataset quality.
