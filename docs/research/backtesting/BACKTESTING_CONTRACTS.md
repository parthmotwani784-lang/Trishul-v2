# Experimental contracts and fixture assumptions

`MarketEvent` from accepted `contracts.market` supplies instrument, UTC event and received times plus a Quote or ClosedBar. Events must be strictly sorted by received time, event time and event ID. The simulator exposes one event per strategy callback. It cannot inspect or restrict state captured by the callback. Reject duplicate ordering keys and non-offline events.

`Order` supplies a unique ID, side, positive Decimal quantity, market/limit/stop type and optional stop/take. It represents a synthetic unit-notional cash instrument, not an approved order intent. `Config` provides initial cash, event-time latency, constant adverse price slippage, per-unit commission, signed swap charge per event, per-event partial-fill cap and deterministic rejected IDs. Cost parameters are synthetic and instrument currency conversion and contract multipliers are absent.

An order enters the pending queue after its signal event, so its earliest match is a later event whose receipt time reaches its active time. Buy executes at ask plus slippage and sell at bid minus slippage. A limit is checked against the final slipped price. Size is capped per order per event; capacity is not shared across orders. A limit or stop remains pending until matched or end of input. The simulator records end-of-data unfilled status.

A bracket is created for each filled entry portion. On a later quote a long stop triggers on bid at or below stop and take on bid at or above take. Short triggers use ask. Exit prices use that quote with adverse slippage. Triggered exits are capped by current net position and fill cap to avoid reversal. No independent bracket ordering, exchange queue, expiry, cancel/replace or gap calibration is modeled. Do not mix discretionary exits and multiple strategy-owned bracket entries in this early prototype. A close-only bar is a synthetic zero-spread quote at bar close. Its high/low cannot establish which threshold occurred first.

Cash changes by signed units times fill price and commission. Mark-to-market uses bid for long and ask for short. Swap is a synthetic per-event charge rather than calendar rollover. `Result` retains fills, rejections, pending outcomes, cash, net position, cost and per-event equity. The implementation does not provide broker margin, separate balances per account, currencies, verified instrument tick size, protective order guarantees or a ledger-backed risk reservation.

`metrics` returns implemented account measures and explicit None for unavailable trade-level measures. `chronological_split` is an in-memory partition with an embargo and no sealed holdout. Future contracts require immutable dataset and strategy IDs, configuration hashes, account identity, policy revision, broker economics, availability provenance, market precision, fill and lifecycle evidence, random seed and explicit rejection/unknown outcomes.


The optional risk callback is a fixture hook. None permits all synthetic offers, and a false result records risk_denied. It must never be interpreted as a real risk authorization. Arithmetic uses Decimal with a bounded 80-digit replay context. Unbounded precision and instrument quantization are not guaranteed. The event list, callback and output are memory resident.

## V2 contract boundary

contracts_v2.py defines experimental instrument, conversion, simulated order,
policy result, data provider, execution adapter and validation manifest
interfaces. They are descriptions and do not perform execution, enforce market
sessions or establish durable risk liabilities. MockPolicy returns unknown.
research_factory.py uses frozen Pydantic records for a scoped dataset, bar and
strategy, plus an in-memory registry and bounded synthetic Parquet batches.

V2 adds stop-entry triggering on the next qualifying executable quote and a Cancel instruction processed after matching the current event. Cancellation does not retroactively prevent a fill on that same event.
