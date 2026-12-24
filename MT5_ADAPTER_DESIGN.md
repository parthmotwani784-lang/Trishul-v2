# MT5 Adapter Family — Design

**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable main)
**Branch:** `feature/mt5-adapter-family`
**Worktree:** `TRISHUL-V2-adapters`
**Python:** 3.14.10 (dedicated venv; MetaTrader5 5.0.6231 verified compatible — see qualification)
**Runtime dep:** pydantic==2.14.4 (inherited from baseline); MetaTrader5==5.0.6231 installed in dedicated venv only for demo qualification

## Intent and why

TRISHUL V2 needs three operational MT5 adapters — Market Data (BRAHMA), Account (Multi-Account Manager / Risk Authority / Guardian), and Execution (SHIVA) — plus a shared MT5 Connector and deterministic mock transport. The adapters bridge the official MetaTrader5 Python API to the existing V2 contracts in `src/trishul/contracts/`. They are developed independently of SHIVA, BRAHMA, Risk Authority, and Guardian active runtimes, using mock transport for deterministic offline tests and the official MT5 Python API only for authorized demo qualification.

## Goals

1. Shared MT5 Connector: terminal/broker/server/account identity, session management, account-affine routing, health, timeouts, reconnection, error normalization, credential-reference handling, bounded buffering, injectable transport.
2. Market Data Adapter: live bid/ask ticks, OHLCV, spread, symbol discovery, broker suffix mapping, canonical instrument mapping, instrument specs, trading sessions, timestamp normalization, stale/missing detection, duplicate/out-of-order handling, reconnection and gap recovery, bounded buffering.
3. Account Adapter: balance, equity, margin, free margin, floating/realized P&L, positions, pending orders, deal history, commission/swap, currency, leverage, netting/hedging mode, snapshot freshness and completeness, strict account identity verification.
4. Execution Adapter: market/limit/stop order translation, SL/TP, modification, cancellation, position closure, partial fills, broker rejection codes, order/deal/position IDs, lost acknowledgement, unknown outcomes, duplicate request prevention — never blindly retries an uncertain execution.
5. Deterministic mock transport for offline regression tests and failure injection.
6. Official MT5 Python API transport for authorized demo qualification (Stage A/B read-only; Stage C requires separate approval).

## Non-goals

- No competing Data Factory.
- No indicators, strategy logic, or predictions inside adapters.
- No separate execution ledger or risk authority.
- No modification of SHIVA, BRAHMA, Risk Authority, Guardian, MAM, or shared contracts.
- No connection to SHIVA's active execution path; SHIVA's SimulatedBroker restriction preserved.
- No live trading, real accounts, or broker credentials committed/logged.
- No C#, gRPC, or sidecar infrastructure.

## Anti-goals (failure even if technically works)

- Cross-account contamination (observations or execution requests leaking between accounts).
- Blind retry of an order with an uncertain previous outcome.
- Interpreting missing observations as zero exposure.
- Silently increasing authorized volume or risk during normalization.
- Activating a real MT5 terminal or submitting real orders during offline tests.

## Constraints

- Python 3.14 baseline (`>=3.14,<3.15`); dedicated venv; no shared venv modification.
- `requires-python = ">=3.14,<3.15"`; runtime dep `pydantic==2.14.4` only; no dependency installs in core project lockfile without review.
- All contracts in `src/trishul/contracts/` are preserved unchanged.
- V2 `OrderIntent.order_type` is `Literal["market", "limit"]` — no "stop" type exists; stop orders require a documented contract extension.
- Many V2 contracts validate `environment == "offline"`; the MT5 adapter operates against `environment = "demo"`. Adapter-produced contract instances carry the demo environment; contract validation that requires offline applies to V2 internal components, not to the adapter's own observations.
- Do not modify Phase 7.7, HistData repair, PR #26 recovery, frozen V11, or other worktrees.
- Offline tests must not accidentally activate a real MT5 terminal or submit orders.

## Approaches considered

**A — New lightweight Python adapters (approved).** Protocol-based transport abstraction, mock-first, official MT5 API transport added only for demo qualification. Simple, contract-compatible, independently testable.

**B — Reuse legacy TRISHUL/ROLEX MT5 code.** Rejected: legacy bridges are C#/MQL5/gRPC with named pipes, mutable state, and documented defects (D06 account mismatch, D11 insecure transport, D16 credential leakage). Migration matrix classifies them as REBUILD. AGENTS.md preserves Trishul/ROLEX unchanged.

**C — Refactor the MetaEA Bridge.** Rejected: gRPC/protobuf, C# named-pipe sidecar, MQL5 EA — incompatible with the V2 Python stack.

## Parts of the how (as decided)

### Package layout

```
src/trishul/adapters/mt5/
  __init__.py        # public exports
  errors.py          # normalized MT5 error space
  transport.py       # MT5Transport protocol + MockTransport + MT5PythonApiTransport
  connector.py       # MT5Connector (identity, session, account-affine routing, health)
  mappings.py        # symbol mapping, broker suffix, canonical instrument mapping
  market_data.py     # MarketDataAdapter
  account.py         # AccountAdapter
  execution.py       # ExecutionAdapter
```

### Transport protocol (`transport.py`)

```python
class MT5Transport(Protocol):
    def connect(self, credential_ref: str) -> ConnectionInfo: ...
    def disconnect(self) -> None: ...
    def is_connected(self) -> bool: ...
    def send(self, request: MT5Request) -> MT5Response: ...
    def health(self) -> HealthStatus: ...
```

- **MockTransport**: deterministic, programmable responses, failure injection (connection loss, timeout, lost ack, unknown outcome, partial fill, duplicate, rejection, stale data). Used by all offline tests.
- **MT5PythonApiTransport**: wraps the official `MetaTrader5` package. Only instantiated for authorized demo qualification. Not imported by default; import guarded so offline tests never trigger it.

### Connector (`connector.py`)

`MT5Connector` owns one transport per account. Account-affine routing: `route(account_id)` returns the session for that account; no session switching between accounts during active operations. Responsibilities:
- Terminal identification (`terminal_info`)
- Broker/server identification
- Account identity (`account_info` → `AccountIdentity`)
- Session management (open/close/health/reconnect per account)
- Timeouts and reconnection with backoff
- Error normalization (MT5 error codes → `MT5Error`)
- Credential-reference handling (opaque reference, never stored in plaintext)
- Bounded queues for in-flight requests per account

### Market Data Adapter (`market_data.py`)

Reuses `src/trishul/data_factory/ticks.py` (`Tick`, `SymbolMapping`, `normalize_quotes`) and `src/trishul/data_factory/mt5_history.py` (`HistoryReader` protocol pattern). Produces `MarketEvent` / `Quote` / `ClosedBar` / `InstrumentSpec` contract instances. Bounded tick buffer per symbol. Stale detection via `freshness_at()`. Duplicate/out-of-order handling via `normalize_quotes`. Multiple distinct quotes sharing one timestamp preserved (dedup key includes `tick_id`).

### Account Adapter (`account.py`)

Produces `AccountSnapshot` and account observations from `account_info`, `positions_get`, `orders_get`, `history_deals_get`. Strict account identity verification on every read — rejects if terminal/account/broker/server identity doesn't match the expected `AccountIdentity`. Freshness and completeness flags; missing observations are never interpreted as zero exposure.

### Execution Adapter (`execution.py`)

Translates `OrderIntent` → MT5 `order_send` request and MT5 response → `ExecutionReport`. Volume/price normalization per `InstrumentSpec` (tick_size, point_size, quantity_step, minimum_quantity). Never silently increases volume. Broker rejection codes normalized to `ExecutionReport(status="rejected")`. Lost acknowledgement → `status="unknown"` with no resubmission. Duplicate request prevention via `idempotency_key`. Supports `order_check` (non-executing) where applicable. Stop orders: V2 contract has no "stop" order type; adapter maps stop intent internally and documents the required contract extension.

### Mock transport for tests

`MockTransport` accepts a script of canned responses/failures. Every adapter test injects mock transport. No test imports or initializes `MetaTrader5`.

### Python 3.14.11 note

Python 3.14.11 is not available as a uv-managed install or download; the dedicated venv uses CPython 3.14.10. MetaTrader5 5.0.6231 is verified compatible with CPython 3.14.10 on Windows (all transport methods exercise successfully against the live demo terminal). This is a minor patch difference and does not affect protocol-based offline development or demo qualification. If the official MetaTrader5 package is found incompatible with a future 3.14.x, the incompatibility will be documented in `MT5_ADAPTER_QUALIFICATION.md`.

## What's left to the builder

- Exact field-level mapping from MT5 API responses to V2 contract instances (symbol suffixes, tick/point sizes, filling modes, enforcement rules).
- `MT5PythonApiTransport` implementation (only after `MetaTrader5` compatibility is verified).
- Stage C bounded demo execution completed within approved limits (EURUSD, 5/5 submissions, 0 positions, 0 orders remaining); see `MT5_ADAPTER_QUALIFICATION.md` and `MT5_ADAPTER_INTEGRATION_PLAN.md` for results. Any future live demo execution requires separate owner approval and a fresh submission budget.
