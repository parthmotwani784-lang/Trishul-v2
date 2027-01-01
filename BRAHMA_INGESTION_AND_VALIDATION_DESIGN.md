# BRAHMA Ingestion and Validation Design — B2

**Worktree:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-brahma`
**Branch:** `feature/brahma-market-data-readiness`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`

## 1. Scope

Designs BRAHMA's ingestion, normalization, and validation layer (B2). Reuses existing Data Factory contracts where possible; adds no product code in Stage B0. All rules are specified so they can be implemented directly against baseline contracts.

Never silently fabricate market prices, volume, or timestamps. Do not reject valid source formats merely because they differ from MT5.

## 2. Provider-independent ingestion port (port contract)

```
FeedPort (port — no implementation in Stage B0)
  subscribe(feed_id, instrument, mode, on_observation) -> Subscription
  unsubscribe(subscription) -> None
  capabilities(feed_id) -> FeedCapabilities   # supports_ticks, supports_bars, exposes_sequences, ...
  status(feed_id) -> FeedStatus               # connected / disconnected / degraded / failed / unknown

FeedSubscription (port)
  feed_id: Identifier
  instrument: Identifier
  mode: "tick" | "bar"
  acknowledged: bool   # set by FeedWorker after first valid observation
  epoch: int           # connection/session epoch at subscribe time

FeedCapabilities (contract, frozen, schema_version=1)
  feed_id: Identifier
  provider: Identifier
  supports_tick: bool
  supports_bar: bool
  exposes_sequence: bool       # false -> SequenceGapDetector reports "unsupported", never fabricates
  max_subscription_count: int  # bounded
```

Rationale: `a24/brahma.py` has no subscribe/ack lifecycle; MT5 adapter `MarketDataAdapter` does one-shot reads (`read_tick`, `read_bars`). BRAHMA introduces the port as a new contract. Data Factory `Tick`, `SymbolMapping`, `Instrument`, `normalize_quotes` are reused unchanged.

## 3. Feed and instrument identities

```
FeedIdentity (contract)
  provider: Identifier        # e.g. "dukascopy", "mt5", "synthetic"
  feed_id: Identifier         # configured feed name
  instrument: Identifier      # canonical instrument (from InstrumentSpec.canonical_symbol)
  source_symbol: str          # provider-local symbol
  mode: "tick" | "bar"

InstrumentSpec (existing — contracts/market.py:23, PORT with SymbolResolver)
  instrument_id, canonical_symbol, valuation_account, observed_at, expires_at,
  quote_currency, tick_size, point_size, tick_value, tick_value_currency,
  quantity_step, minimum_quantity, display_pip
```

`SymbolResolver` (new, BRAHMA-owned) resolves `source_symbol -> InstrumentSpec` using `SymbolMapping` from `data_factory/ticks.py` (`resolve_symbol` requires exactly one mapping per (source, symbol)). Reuses `DUKASCOPY`/`GOLD`/`EURUSD`/`GBPUSD`/`USDJPY` fixtures as reference mappings; BRAHMA configures its own mappings via `BRAHMACfg` without modifying `ticks.py`.

## 4. Tick and bar subscriptions

Subscription modes: `"tick"` (per-tick observations) and `"bar"` (completed bars via `calendar.closed_bars`).

Flow:
1. `FeedPort.subscribe(feed_id, instrument, mode, on_observation)`.
2. `FeedWorker` opens connection on `connection_epoch`, validates capabilities, acknowledges subscription.
3. Observations flow through `on_observation` callback bounded by `BoundedFeedQueue`.
4. `unsubscribe` ends the subscription; workers do not auto-resubscribe after shutdown.

No unbounded subscriptions: `max_subscription_count` per feed (bounded, config-validated).

## 5. Validation rules (all synchronous, per observation; never blocking the admission hot path)

### 5.1 Tick validation (`TickValidator`)

Reuses `src/trishul/data_factory/ticks.py` `Tick.__post_init__` validations:

| Rule | Rejects | Evidence emitted |
|------|---------|------------------|
| Unknown source | `source not in {dukascopy, histdata, mt5, synthetic}` | rejection + "unsupported source" |
| Unknown availability basis | `availability not in {observed_receipt, event_time_proxy}` | rejection |
| Invalid availability | `available_at < event_at` or (`availability == event_time_proxy` and `available_at != event_at`) | rejection |
| Missing lineage | empty `instrument` / `source_symbol` / `tick_id` | rejection |
| Invalid sequence | not int or not in [0, 2^63) | rejection |
| Non-finite price / out of Parquet range | bid/ask not finite Decimal, exponent < -18, or adjusted() >= 20 | rejection |
| Crossed quote | `bid > ask` | rejection (Tick ordered_quote equivalent) |
| Invalid size | size not finite Decimal or < 0 | rejection |
| Size without semantics | `size_basis == "unavailable"` but size present | rejection |
| Future timestamp | `event_at > now + tolerance` | rejection + clock anomaly |
| Receipt before event | `received_at < event_at` (MarketEvent.causal_timestamp) | rejection |

Valid ticks are normalized via `normalize_quotes` (identity dedup by `(source, instrument, source_symbol, tick_id)`, sort by `(event_at, sequence, tick_id)`).

### 5.2 Bar validation (`BarValidator`)

Reuses `ClosedBar.bounded_prices` (`low <= min(open, close) <= max(open, close) <= high`) and `calendar.closed_bars`.

| Rule | Rejects | Evidence |
|------|---------|----------|
| OHLC inconsistency | open/close outside [low, high] | rejection |
| Multi-feed bar | ticks from more than one (source, instrument, source_symbol) | rejection (`closed_bars` enforces "one feed only") |
| Empty bar | no ticks in period | no bar emitted (not an error; quiet period != data loss) |
| Future bar | `opens_at >= event_at` (MarketEvent causal) | rejection |

### 5.3 Spread validation

Spread = `exact_difference(ask, bid)` (reuses `Tick.spread`). No instrument-spec-driven spread-limit validation exists at baseline; BRAHMA emits spread as an observation field without imposing a universal limit (assignment forbids inventing universal thresholds). A per-instrument `max_spread` may be configured in `BRAHMACfg` if the owner approves.

## 6. Normalization

`Normalizer` reuses `normalize_quotes(ticks)` from `data_factory/ticks.py`:
- Collapses exact-identity replays (same `(source, instrument, source_symbol, tick_id)`).
- Raises on conflicting quote identity (same key, different values) — rejection evidence, never silent overwrite.
- Sorts by `(event_at, sequence, tick_id)`.

For bars, `closed_bars(ticks, session, period, basis, as_of)` builds causal bid/ask bars within a `Session` with availability cutoff `as_of`.

## 7. Source-specific symbol mappings

`SymbolResolver` uses `SymbolMapping` (source-scoped: `dukascopy`/`histdata`/`mt5`/`synthetic`) and `resolve_symbol`. Source-provided symbols that differ from canonical form are accepted if a mapping exists; unmapped source symbols produce rejection evidence, not a fabricated canonical mapping.

## 8. Feed provenance

Every observation carries: `source` (provider), `instrument`, `source_symbol`, `tick_id`, `sequence`, `event_at` (source timestamp), `available_at` (local receipt), `availability` basis. `MarketEvent` carries `environment` and `received_at` with causal validation. Provenance is immutable on the `Tick`/`MarketEvent` contracts.

## 9. Explicit states

| State | Meaning | Produced by |
|-------|---------|-------------|
| valid | observation passed all validation | TickValidator/BarValidator |
| rejected | observation failed validation; reason recorded | validators |
| duplicate | identity replay collapsed by normalize_quotes | Normalizer |
| out_of_order | sequence/event_at non-monotonic (handled by freshness/gap layer) | SequenceGapDetector |
| unsupported | provider exposes no sequence numbers | SequenceGapDetector |
| unknown | clock state or calendar not yet known | ClockIntegrity / freshness layer |

Rejection is always truthful: reason, feed, instrument, observation identity, and timestamp are recorded; no substitution or interpolation.

## 10. Existing vs proposed contracts

| Concern | Existing (baseline) | Proposed (BRAHMA) |
|---------|---------------------|-------------------|
| Tick contract | `Tick` (data_factory/ticks.py:84) | Reused unchanged |
| Quote/bar contracts | `Quote`/`ClosedBar` (market.py) | Reused unchanged |
| Market event | `MarketEvent` (market.py:99) | Reused unchanged |
| Symbol mapping | `SymbolMapping`/`resolve_symbol` (ticks.py:26/63) | Reused; `SymbolResolver` wraps it |
| Normalization | `normalize_quotes` (ticks.py:152) | Reused unchanged |
| OHLC consistency | `ClosedBar.bounded_prices` (market.py:89) | Reused unchanged |
| UTC timestamps | `UtcTime`/`utc_datetime` (types.py) | Reused unchanged |
| Source vs receipt | `Tick.event_at`/`available_at`/`availability` | Reused unchanged |
| Ingestion port | none | New `FeedPort`/`FeedSubscription` |
| Feed capabilities | none | New `FeedCapabilities` |
| Symbol resolver | none | New `SymbolResolver` (wraps existing `resolve_symbol`) |
| Validators | none | New `TickValidator`/`BarValidator` (rules reuse existing contracts) |

## 11. Safety invariants (B2)

1. No fabricated prices, volume, or timestamps — rejected observations are never replaced with invented values.
2. Invalid observations rejected truthfully with reason and identity.
3. Duplicates collapsed by exact identity only; conflicting identity = rejection, not silent overwrite.
4. Quiet periods (no ticks) are not treated as data loss — no bar emitted, no error.
5. No universal spread/timing thresholds invented; thresholds are config-validated only.
6. All validation synchronous and non-blocking; never in the risk admission hot path.
7. Immutable frozen contracts (`Contract` base, `schema_version=1`, `extra="forbid"`).

## 12. Open decisions (require owner input)

- Default `max_spread` per instrument (or none — assignment forbids inventing thresholds).
- `clock_tolerance` for future-timestamp rejection.
- Whether `on_observation` is push (callback) or pull (queue poll) — design assumes bounded push queue.

## 13. File inventory (design only; no code created in Stage B0)

| File | Status |
|------|--------|
| BRAHMA_INGESTION_AND_VALIDATION_DESIGN.md | new |
| src/trishul/brahma/ports.py | not created (post-approval) |
| src/trishul/brahma/ingest.py | not created (post-approval) |
| src/trishul/brahma/synthetic.py | not created (offline test only, behind flag) |

No existing files modified.