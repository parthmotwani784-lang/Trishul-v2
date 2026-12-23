# MT5 Adapter Family — Reuse Decision

**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable main)
**Branch:** `feature/mt5-adapter-family`
**Study time-box:** ~30 minutes active work

## Candidates compared

| Candidate | Source | Form | Language | Classification (per docs/migration/) |
|-----------|--------|------|----------|--------------------------------------|
| New lightweight adapters | n/a | New implementation | Python | NEW |
| Original TRISHUL `bridges/mt5/` | External pinned checkout | C#/.NET connector + MCP server | C# | REBUILD |
| Original TRISHUL `bridges/metaea_bridge/` | External pinned checkout | gRPC/protobuf server + C# named pipe + MQL5 EA | C#/MQL5 | REBUILD |
| ROLEX `mt5_connector.py` | External pinned checkout | MT5 connector class | Python | REFACTOR candidate |
| ROLEX `mt5_adapter.py` | External pinned checkout | Read-only MT5 snapshot adapter | Python | REFACTOR candidate |
| ROLEX timezone-safe MT5 observation code | External pinned checkout | MT5 observation helpers | Python | REFACTOR candidate |
| V2 `src/trishul/data_factory/mt5_history.py` | This repo (baseline) | Read-only MT5 history collector via `HistoryReader` protocol | Python | REUSE (protocol pattern only) |
| V2 `src/trishul/data_factory/ticks.py` | This repo (baseline) | `Tick`, `SymbolMapping`, `normalize_quotes` | Python | REUSE |
| V2 `src/trishul/contracts/` | This repo (baseline) | `OrderIntent`, `ExecutionReport`, `InstrumentSpec`, `AccountSnapshot`, etc. | Python | REUSE (contracts unchanged) |

## Comparison

| Criterion | New adapters (A) | Legacy reuse (B) | MetaEA refactor (C) |
|-----------|-----------------|------------------|---------------------|
| Implementation effort | Low — clean Python, contract-aligned | High — C#/MQL5/gRPC, mutable state, insecure transport | High — gRPC, named pipe, MQL5, Python interop |
| Dependencies | pydantic only (offline); MetaTrader5 only for demo | C# runtime, MetaTrader5 terminal, gRPC | C# runtime, gRPC, protobuf, MQL5 |
| Python 3.14 compatibility | Native | N/A (C#) | N/A (C#/MQL5) |
| Reliability | Deterministic mock transport; new code | Legacy defects D01–D16 (account mismatch, insecure transport, kill handling, credential leakage) | Legacy defects; distributed state |
| Multi-account support | Account-affine by design | Unclear; legacy switches accounts | Unclear; shared terminal |
| Maintainability | Single Python package, testable | Foreign code not in this checkout | Foreign code, multiple languages |
| Resource consumption | Minimal | C# sidecar + terminal | C# sidecar + terminal + gRPC |
| Contract compatibility | Direct mapping to V2 contracts | Needs translation layer | Needs translation layer |
| Existing contract compatibility | Native | None | None |

## Decision: Develop new (Approach A)

Developing new lightweight adapters is easier and cleaner than migrating legacy code. The legacy TRISHUL/ROLEX MT5 code is classified REBUILD/REFACTOR with documented defects (D06 account mismatch, D11 insecure transport, D16 credential leakage). AGENTS.md preserves Trishul and ROLEX unchanged. No automatic next phase.

## What is reused

- **V2 contracts** (`src/trishul/contracts/`): `OrderIntent`, `ExecutionReport`, `InstrumentSpec`, `AccountSnapshot`, `AccountIdentity`, `SessionIdentity`, `MarketEvent`, `Quote`, `ClosedBar`, `MarketData` — preserved unchanged, used as the wire boundary.
- **V2 data_factory patterns** (`ticks.py`, `mt5_history.py`): `Tick`, `SymbolMapping`, `normalize_quotes`, and the `HistoryReader` protocol pattern — reused for market data normalization and read-only history collection. No competing Data Factory is created.
- **V2 error/validation style**: strict pydantic models, `frozen=True`, `extra="forbid"`, `schema_version=1`.

## What is not reused

- No ROLEX strategy engines.
- No legacy MT5/MetaEA bridge code (C#/MQL5/gRPC/named pipe).
- No SimulatedBroker from SHIVA (restriction preserved; adapter uses mock transport only).
- No legacy account routing or credential handling.

## What is newly developed

- Shared MT5 Connector (`connector.py`)
- Transport protocol + mock transport + MT5 Python API transport stub (`transport.py`)
- Market Data Adapter (`market_data.py`)
- Account Adapter (`account.py`)
- Execution Adapter (`execution.py`)
- Error normalization (`errors.py`)
- Symbol/broker-suffix/canonical mapping (`mappings.py`)
- Unit and contract tests (mock transport only)
- `MT5_ADAPTER_DESIGN.md`, `MT5_ADAPTER_QUALIFICATION.md`, `MT5_ADAPTER_INTEGRATION_PLAN.md`, `HANDOFF.md`
