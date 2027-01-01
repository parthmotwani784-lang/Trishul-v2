# VISHNU Dataset and Feature Qualification Design — V1

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — dataset qualification workflows (V1)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V1 dataset and feature qualification workflows for VISHNU. This is a design document only — no product code. Every workflow reuses existing baseline contracts; where the baseline lacks a capability, the design proposes an adapter or a separately gated extension, never a new data-acquisition system.

Governing rule: VISHNU consumes qualified datasets and provenance through existing Data Factory contracts; it never accesses, scans, repairs, or modifies the active historical archive. Small disposable synthetic datasets are used for offline qualification.

## 2. Existing baseline contracts reused (V1)

| Capability | Source | Reuse decision |
|---|---|---|
| Dataset identity + UTC bars | `research_factory.py: Dataset, Bar, SessionGap` | Reuse unchanged |
| Dataset partition enforcement | `research_factory.Dataset.partition` Literal["research","validation","holdout"] | Reuse unchanged |
| Feature lineage key | `research_factory.py: FeatureKey, feature_key()` | Reuse unchanged |
| Causal feature computation | `shared_features.py: FeatureSpec, FeatureStream, SharedFeatureFactory, CompletedBarAggregator` | Reuse unchanged |
| Immutable dataset journal | `validation_registry.py: ValidationRegistry.register_dataset()` | Reuse unchanged |
| Completed-bar validation | `pipeline_v6.py: validate_completed_batch()` | Reuse unchanged |

## 3. V1 dataset qualification workflows

### 3.1 Dataset identity and immutable manifest

Each research dataset is bound to an immutable manifest:

```
DatasetManifest = {
  version: str,
  instrument: str,
  timeframe: str,
  partition: "research" | "validation" | "holdout",
  start: datetime (UTC),
  end: datetime (UTC),
  availability_cutoff: datetime (UTC),
  lineage: str,
  manifest_hash: sha256,
  row_count: int,
  volume_kind: "real" | "tick" | null,
  source_provenance: str,       # synthetic fixture identifier only
}
```

Reuse: `research_factory.Dataset` already carries `version`, `instrument`, `timeframe`, `partition`, `start`, `end`, `availability_cutoff`, `lineage`, with UTC enforcement and `start < end`. `validation_registry.ValidationRegistry.register_dataset()` binds a manifest digest with immutable triggers (no update/delete).

Design: VISHNU computes `manifest_hash = sha256(canonical_json(manifest))` and registers via `ValidationRegistry.register_dataset(manifest, partition, source_bytes=...)`. Holdout requires mandatory `source_bytes` and a canonical holdout manifest (existing behavior).

### 3.2 Instrument and timeframe coverage

VISHNU declares the instrument/timeframe pairs it is qualified to research. Coverage is a property of the registered dataset manifest, not inferred from file existence.

Reuse: `Dataset.instrument`, `Dataset.timeframe`; `ParquetResearchView.bars()` validates `bar.timeframe == dataset.timeframe` and rejects mismatches.

Design: VISHNU maintains a research coverage table keyed by `(instrument, timeframe, dataset_version)`. A dataset is usable only if its manifest is registered and its partition is visible to the requesting consumer (`ValidationRegistry.view(consumer)`).

### 3.3 Data integrity and provenance

Integrity checks reuse baseline validation:
- `Bar` model validates OHLC (`low <= min(open,close) <= max(open,close) <= high`), positive finite prices, `available_at >= event_at`, paired `volume`/`volume_kind`, timeframe enum {M1,M5,M15,H1}.
- `ParquetResearchView` enforces strict bar ordering (`(available_at, event_at)` strict), single `volume_kind` per dataset, exact timeframe cadence with declared `SessionGap` exceptions, `availability_cutoff` filter.
- `validate_completed_batch` rejects mixed/misaligned timeframe batches and noncausal availability.

Design: VISHNU qualifies a dataset only if every bar passes `Bar.model_validate` and the full batch passes `validate_completed_batch`. Provenance = `source_provenance` (synthetic fixture identifier). No real-credentials or archive provenance.

### 3.4 Timestamp and timezone handling

All timestamps are UTC (`utcoffset() == timedelta(0)`), enforced by `Dataset`, `Bar`, `SessionGap`, and `CompletedBarAggregator`. `CompletedBarAggregator` emits a bar only after the first tick of its successor is available (`available_at >= bucket + period`).

Design: VISHNU rejects any dataset or bar with non-UTC timestamps. Availability cutoff (`availability_cutoff`) is the causal availability bound; bars with `available_at > cutoff` are excluded from the research view.

### 3.5 Source event time and causal availability

`Bar.event_at` is the source event time; `Bar.available_at` is when it became available. `ParquetResearchView` filters `bar.available_at <= dataset.availability_cutoff`. `FeatureStream.update` rejects `key <= last_key` (out-of-order or conflicting).

Design: VISHNU computes features only on completed bars where `available_at <= availability_cutoff`. No future-bar access: the completed-bar aggregator and feature stream enforce causality by construction.

### 3.6 Duplicate and conflicting observations

`ParquetResearchView` raises on non-strict ordering (`key <= last`), which catches duplicate `(available_at, event_at)` keys. Mixed `volume_kind` in one dataset raises. `validate_completed_batch` rejects mixed volume provenance.

Design: VISHNU treats any duplicate/conflicting observation as a dataset-quality rejection; the dataset is not qualified until the source is corrected (outside VISHNU scope — no fabrication).

### 3.7 Missing partitions and gaps

Missing intervals are represented only as explicitly declared `SessionGap(previous_at, next_at, reason="market_closed")`. Undeclared or mismatched gaps fail closed (`ParquetResearchView`, `validate_completed_batch`).

Design: VISHNU never interpolates or fabricates missing bars. A gap not declared as `market_closed` makes the dataset unqualified for the affected range.

### 3.8 Calendar evidence and unknown closures

Calendar evidence is explicit: only `reason="market_closed"` gaps are permitted, and they are synthetic assertions, not authenticated venue-calendar evidence (cited V11 limitation). Real holidays, DST/session transitions, and feed completeness remain open.

Design: VISHNU records calendar evidence as declared gaps only and marks unknown closures as `unqualified` for the affected range. No automatic closure inference.

### 3.9 Train/validation/test segmentation

`research_factory.partitions(samples, train_end, validation_end, test_start)` purges observations crossing boundaries and embargoes until `test_start`, with strict `train_end < validation_end < test_start`. `walk_forward(count, train, test, step)` generates bounded non-overlapping folds.

Design: VISHNU segments chronologically only. No random shuffle across train/validation/test. Purged observations are excluded from scoring, never silently included.

### 3.10 Dataset version and reproducibility

`Dataset.version` + `Dataset.lineage` + `manifest_hash` bind a dataset version. `FeatureKey` binds dataset version/lineage/partition to feature implementation/parameters/window.

Design: VISHNU reproduces research only against the exact registered `manifest_hash`. Version changes require a new manifest registration (immutable triggers prevent in-place modification).

### 3.11 Data quality rejection criteria

A dataset is rejected if any of:
- non-UTC timestamps or `start >= end`
- bar fails `Bar` model validation (OHLC, positivity, finiteness, pairing)
- non-strict bar ordering or duplicate keys
- mixed `volume_kind` within a dataset
- timeframe mismatch with `dataset.timeframe`
- undeclared or mismatched gap
- `availability_cutoff < end`
- any bar with `available_at > availability_cutoff` included in research view

### 3.12 Historical revision tracking

Manifest immutability (SQLite triggers in `ValidationRegistry`) prevents revision in place. A revised dataset is a new manifest with a new `version`/`manifest_hash`.

Design: VISHNU records revision history implicitly through distinct manifest digests; no silent repair of legacy manifests (existing `BatchCheckpoint` behavior: legacy schema rejected for reviewed migration).

### 3.13 Explicit unavailable and unqualified data states

VISHNU distinguishes:
- `qualified` — manifest registered, all integrity checks passed, partition visible to consumer
- `unqualified` — dataset exists but failed one or more quality criteria
- `unavailable` — no dataset manifest for the requested `(instrument, timeframe, window)`

Unqualified/unavailable datasets are never treated as usable merely because they exist.

## 4. V1 feature qualification workflows

### 4.1 Feature configuration

`FeatureSpec` (bounded: name in 40-supported set, `2 <= period < max_bars <= 4096`, `2 <= fast < slow < max_bars`, positive finite multiplier, ichimoku/adx constraints) defines one feature. `SharedFeatureFactory.register(instrument, timeframe, spec)` creates one `FeatureStream` per spec, capacity-bounded (`max_streams` 1–4096).

Design: VISHNU qualifies a feature configuration only if `FeatureSpec.__post_init__` passes and the stream stays within `max_streams`.

### 4.2 Feature lineage

`research_factory.feature_key(dataset, implementation, parameters)` produces `FeatureKey` binding instrument/timeframe/dataset-version/lineage/partition/implementation/parameters/start/end/availability_cutoff.

Design: VISHNU keys every computed feature column by its `FeatureKey`; the same feature with different parameters or dataset is a different lineage.

### 4.3 Indicator and feature dependency graphs

`SharedFeatureFactory` groups streams by `(instrument, timeframe)` scope (`by_scope`). `FeatureStream.update(bar)` applies one update per unique completed bar.

Design: VISHNU builds feature dependency graphs by scope; each stream updates independently on its `(instrument, timeframe)` bars. Cross-timeframe features (higher_bars) are supplied explicitly by the caller (`research_job.higher_bars`), never inferred.

### 4.4 Warm-up requirements

`FeatureStream.value` is `None` until the window fills (`updates >= period` for SMA/EMA etc.; ichimoku needs 78 bars; ADX needs 2n+1). `validate_actual` requires `decision_start` such that `len(bars) - decision_start >= 6` and `train >= 1`.

Design: VISHNU treats pre-warmup bars as warm-up only (no decisions); features are `None` until sufficient history. Warm-up bars feed features but are excluded from train/test/stress scoring (cited V11 interface behavior).

### 4.5 Missing-feature handling

`FeatureStream.value` is `None` when insufficient history; `FeatureTape.column` raises `LookupError("insufficient_feature_warmup")` if all values in decision range are None; `screen_batches` records `status="deferred"` with reason `insufficient_feature_warmup`.

Design: VISHNU never substitutes a missing feature. Missing features defer the candidate; no silent indicator substitution.

### 4.6 Causal feature availability

Feature values are computed only from bars with `available_at <= availability_cutoff` and `event_at` within the dataset window. `CompletedBarAggregator` guarantees completed-bar causality.

Design: VISHNU computes features in availability-time order; no feature value reflects data not yet available at its decision point.

### 4.7 Feature consistency across datasets and timeframes

`FeatureKey` includes `dataset_version`, `lineage`, `partition`, `start`, `end`, `availability_cutoff`; the same `FeatureSpec` on a different dataset version is a different key. `SharedFeatureFactory.by_scope` groups by `(instrument, timeframe)`.

Design: VISHNU guarantees feature consistency by key; cross-dataset comparisons require identical `FeatureKey` components except the values being compared.

### 4.8 Deterministic preprocessing

All feature computations use `Decimal` precision 80 (`localcontext`), deterministic iteration order, no randomness in feature streams. `bootstrap_blocks` and `trade_sequence` use explicit seeds.

Design: VISHNU preprocessing is deterministic for a fixed dataset, feature spec, and seed.

### 4.9 Strategy parameter identity and reproducible engine execution

`Strategy.id` / `ExecutableStrategy.configuration_digest` / `identity` bind parameters to identity. `screen_batch` and `BatchCheckpoint` bind results to `candidate.identity` and `configuration_digest`.

Design: VISHNU reproduces engine execution only against the exact registered configuration digest.

### 4.10 Normalized result contracts

`screen()` returns `{"status","score","drawdown","trades","reasons"}`; `screen_batch()` returns sorted `(candidate.id, result)`; `run_research_job()` yields `trishul.research.result.v1` results.

Design: VISHNU normalizes all research results through these contracts; no ad-hoc result shapes.

## 5. Data leakage prevention (V1)

| Leakage vector | Prevention mechanism (baseline) |
|---|---|
| Look-ahead bias | `Bar.available_at >= event_at`; `CompletedBarAggregator` emits only after successor tick available; `FeatureStream` rejects out-of-order bars |
| Future-bar access | research view filters `available_at <= availability_cutoff`; `ParquetResearchView` rejects bars after cutoff |
| Training info into validation/test | `partitions()` purge/embargo; `walk_forward()` non-overlapping folds; `validate_actual` excludes pre-`decision_start` bars from scoring |
| Full-dataset preprocessing leakage | Feature streams update one bar at a time; no full-dataset fit/transform; warm-up excluded from scoring |
| Silent indicator substitution | `FeatureSpec.name` must be in the 40-supported set; missing features defer, never substitute |
| Fabricated execution | `screen()` is a buy-hold proxy, explicitly "no P&L claim"; economic replay uses `economic_simulator`, no fabricated fills |

## 6. Synthetic datasets (V1 offline qualification)

VISHNU uses small disposable synthetic datasets only:
- Generated in-memory or as small Parquet/JSON fixtures (within `max_rows=10000` bound of `ParquetResearchView`).
- Instruments/timeframes drawn from {M1, M5, M15, H1}.
- No historical archive files, no real credentials, no account identifiers.

## 7. Gated items (not V1)

- Actual historical-data qualification using the archive: gated (Phase 3 paused; no archive access).
- Authenticated venue calendar / real holidays / DST verification: open (cited V11 limitation); VISHNU uses declared `market_closed` gaps only.

## 8. Stop point

V1 dataset and feature qualification design complete: workflows map to baseline contracts (`research_factory`, `shared_features`, `pipeline_v6`, `validation_registry`), leakage prevention enumerated, synthetic-dataset scope stated, gated items identified. No product code. Proceed to design documents 5–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
