# Trishul repository inventory

| Item | Observation |
|---|---|
| Local checkout | `../Trishul` |
| Origin match | Local Git config matches `parthmotwani784-lang/Trishul` |
| Branch and commit | `master` tracking `origin/master`, `ffa5c16afaa405b4d8b0b82f664d92a33c4bacea` |
| Working tree | Clean, 677 tracked files, zero ignored or untracked files reported |
| Languages | Python research/backends, MQL5 EA/includes, C# .NET/NinjaScript, TypeScript/React, PowerShell, protobuf, YAML/JSON/TOML and Jinja templates |
| Tracked state stores | No SQLite database file. Runtime SQLite audit code, local JSON outputs, Parquet and in-memory bridge/account state are present. |

“Entrypoint” below means a source-defined executable boundary. Build and operational readiness require runtime evidence.

| Area | Entrypoints and active-source candidates | Configuration, state and integration |
|---|---|---|
| Trade execution | `ea/meta_ea/src/MetaEA.mq5:99,237,276,308,498` exposes EA init/tick/timer/trade callbacks and order submission. `Router.mqh`, `RiskManager.mqh` and the 21 strategy includes at lines 23–43 are reachable from the EA source. | `ea/meta_ea/config/account_mapping.json`, `ea/meta_ea/config/sizing.json`, `FirmTemplates.mqh` and generated firm data include. Current-terminal state and in-memory strategy/account arrays. |
| MetaEA sidecar | `bridges/metaea_bridge/server/bridge_server.py:538` starts gRPC. `bridges/metaea_bridge/connector/Program.cs:75` handles named-pipe JSON to gRPC. Protobuf sources reside under `proto/` and `connector/`. | gRPC registration, routing, risk/kill checks, closed-trade reporting, health, equity/alert streams, rules and strategy settings. `server/config.yaml`, root `config/firms.yaml`, thread pool, state dictionaries and file TradeList writer. MQL client calls a declared transport whose definition was not found in unpacked MQL sources. |
| MT5 research adapter | `bridges/mt5/mcp_server/mcp_server.py:603,635` exposes HTTP and stdio MCP. `bridges/mt5/connector/Program.cs:71,143,240` provides TCP, compile and tester handling. `bridges/mt5/auto_backtest.py:49` and `bridges/mt5/unified_backtest.py:1280` expose offline CLIs. `bridges/mt5/ea/BridgeEA.mq5`, sample `MACrossoverStrategy.mq5`. | `bridges/mt5/config.yaml` sets terminal location, timeouts, ports and output dirs. MT5/MetaEditor, Windows .NET, JSON/socket or file reports. Separate from the MetaEA execution bridge. |
| NT8 research adapter | `bridges/nt8/python/pipeline.py:405,490,598`; `bridges/nt8/csharp/BacktestBridge.cs:21,53,105,151`; `bridges/nt8/python/run_backtest_to_dash.py:20`. | `bridges/nt8/config.json`, C# templates and compile-signal/result files, NinjaTrader + pywinauto. Explicit mock mode and GUI tester automation. |
| LEAN and NautilusTrader | `bridges/lean/src/trishul_lean_bridge/lean_engine.py:56,115` uses CLI/project/Docker tooling. `scripts/backtest/run_nautilus_backtests.py:44,127,172` constructs a standalone research prototype. | LEAN `pyproject.toml`, source translators and data adapter registry. Nautilus prototype imports external local strategy files/params. |
| Analytics and dashboard | `dash/quant_dash/ui/backend.py:216,483,564,702,1136,1211` provides FastAPI health/rules/instruments, MT5/NT8 research, simulation and rules WebSocket. `dash/quant_dash/ui/react/package.json` and lockfile build the UI. | `config/instruments.yaml`, `config/firms.yaml`, `config/system.yaml`; rules snapshots, WebSocket clients and result files. `dash/quant_dash/` contains simulator, vectorized and event-shaped backtests, correlation/statistics/Monte Carlo, and portfolio/router optimization. |
| Research, rules and audit workers | `loops/run_all_loops.py:254,304`, `loops/deploy_loops.py:251,284`, `loops/research/orchestrator.py:769,1043`, `loops/research/auto_pipeline.py:156,1486`, `loops/audit/trade_ingest.py:38,325`, `loops/rules_watcher/watcher.py:88`, sibling `scheduler.py` modules and `loops/setup_scheduler.ps1`. | File-backed hypothesis/cards, results, trade/statistical audit and rule diffs, optional YAML write, calendar/task triggers, public firm websites and optional Discord/Telegram/email/webhook notifications. Audit ingest uses SQLite, JSON and MT5 export file loaders. |
| Data pipeline | `bridges/mt5/data_pipeline/daily_update.py:82,98`; `backfill_historical.py`, `dukascopy_downloader.py:37,174,377`, `synthetic_data.py`, report conversion and PowerShell task installation in the same subtree. | 78 tracked Parquet partitions under `bridges/mt5/data/history/Bars/EURUSD/`, 13 files each for D1/H1/H4/M1/M5/M15 from named 2023-12 to 2024-12 partitions. Presence/ranges come from paths. Bar quality, coverage within partitions and provenance remain unverified. `tests/temp_data/EURUSD_M15.csv` is a test fixture. Broker snapshots and `data/backtests/` results are separate artifacts. |

## Packaging, CI and code status

- Python dependencies in root `requirements.txt`, UI and bridge requirements, LEAN setuptools `pyproject.toml`, and `scripts/pyproject.toml` for tooling. C# connector projects under `bridges/metaea_bridge/connector/` and `bridges/mt5/connector/`. React/Vite lockfile in `dash/quant_dash/ui/react/`. Platform projects depend on MetaEditor or NinjaTrader to build/run target-platform code.
- `.github/workflows/repo-hygiene.yml` runs hygiene, Ruff and a root `pytest tests/` job (line 188). That target omits the sibling LEAN and MetaEA bridge test trees. `.github/workflows/daily-data-update.yml` schedules data pulls and uploads artifacts. Its line 80 refers to `scripts/data_pipeline/daily_update.py`, absent from the tracked tree, while `bridges/mt5/data_pipeline/daily_update.py` exists. CI execution history was outside the audit.
- Maintainable source candidates follow the entrypoint paths above. `scripts/sweep/`, `scripts/validation/`, `scripts/backtest/` and the four Nautilus external strategy references are exploratory or operational tooling. `loops/research/bridges/` contains data snapshots nested under a loop, with no separate Python bridge package there. Research scripts, documented results and live connectors carry different evidence.
- Generated and bundled files include `bridges/metaea_bridge/connector/{bin,obj,publish}/`, protobuf stubs under `proto/` and `server/`, `ea/meta_ea/src/FirmTemplates_Generated.mqh`, three EA ZIPs and `loops/rules_watcher.7z`. The 202 tracked DLLs and four EXEs belong to build/runtime output rather than reviewed application source. ZIP listings were examined without extraction. Binary contents, signatures and the 7z archive internals were out of scope.
- Documentation includes root `README.md` and `CLAUDE.md`, bridge and dashboard notes, `bridges/lean/README.md`, and `vault/obsidian/` hypotheses, backtest notes, patterns, firm notes, regimes, books, session and kill-condition notes. Repository documentation was treated as descriptive data.

The [dependency map](04_dependency_map.md) lists third-party dependencies and interfaces. The [component comparison](03_component_comparison.md) and [migration matrix](06_file_level_migration_matrix.csv) record exact class/function candidates and status.

## Inventory counts

| Top-level path | Files |
|---|---:|
| `(root files)` | 6 |
| `.github` | 2 |
| `bridges` | 415 |
| `config` | 4 |
| `dash` | 78 |
| `ea` | 36 |
| `loops` | 38 |
| `scripts` | 56 |
| `tests` | 24 |
| `vault` | 18 |

| Subtree | Files |
|---|---:|
| `.github/workflows` | 2 |
| `bridges/lean` | 23 |
| `bridges/metaea_bridge` | 261 |
| `bridges/mt5` | 117 |
| `bridges/nt8` | 14 |
| `dash/quant_dash` | 78 |
| `ea/meta_ea` | 36 |
| `loops/audit` | 9 |
| `loops/research` | 13 |
| `loops/rules_watcher` | 11 |
| `scripts/analysis` | 12 |
| `scripts/backtest` | 4 |
| `scripts/maintenance` | 8 |
| `scripts/sweep` | 21 |
| `scripts/validation` | 8 |
| `tests/temp_data` | 3 |
| `vault/obsidian` | 18 |

Extensions by count: `.dll` 202, `.py` 166, `.parquet` 78, `.md` 43, `.json` 29, `.mqh` 28, `.tsx` 22, `.cs` 16, `.ts` 12, `.cache` 11, `.txt` 8, `.j2` 7, `.yaml` 6, `.exe` 4, `.ps1` 4, `.xml` 4, `.mq5` 4, `.pdb` 3, `.html` 3, `.zip` 3, `.yml` 2, `.toml` 2, `.proto` 2, `.csproj` 2, `.protodep` 2, `.editorconfig` 2, `.js` 2, `.example` 1, `(none)` 1, `.props` 1, `.targets` 1, `.up2date` 1, `.err` 1, `.svg` 1, `.css` 1, `.7z` 1, `.csv` 1.

## Test-named Python files

Counts are static AST counts of `test_*` functions and methods. A zero can still mean inline assertions, a manual script or a terminal integration harness. The audit did not run these files.

| Path | Named tests |
|---|---:|
| `bridges/lean/tests/test_cli_wrapper.py` | 5 |
| `bridges/lean/tests/test_dukascopy_adapter.py` | 4 |
| `bridges/lean/tests/test_result_parser.py` | 6 |
| `bridges/lean/tests/test_strategy_translator.py` | 7 |
| `bridges/metaea_bridge/server/test_basic.py` | 1 |
| `bridges/metaea_bridge/server/test_client.py` | 1 |
| `scripts/validation/test_bollinger.py` | 0 |
| `scripts/validation/test_one_strategy.py` | 0 |
| `scripts/validation/test_supertrend_xauusd.py` | 0 |
| `scripts/validation/test_usdjpy_backtest.py` | 0 |
| `scripts/validation/test_xauusd_fxt_to_parquet.py` | 0 |
| `tests/test_all_loops.py` | 0 |
| `tests/test_auto_pipeline_integration.py` | 1 |
| `tests/test_kill_switch_direct.py` | 0 |
| `tests/test_loops_fast.py` | 0 |
| `tests/test_monte_carlo.py` | 0 |
| `tests/test_nt8_bridge_integration.py` | 2 |
| `tests/test_p0_strategies.py` | 0 |
| `tests/test_p1_strategies.py` | 0 |
| `tests/test_p2_strategies.py` | 0 |
| `tests/test_pipeline_integration.py` | 1 |
| `tests/test_prop_backtest.py` | 0 |
| `tests/test_prop_kill.py` | 0 |
| `tests/test_prop_kill_deep.py` | 0 |
| `tests/test_prop_simulator.py` | 0 |
| `tests/test_quant_dash.py` | 0 |
| `tests/test_stage2_gate.py` | 1 |
| `tests/test_stage2_gate_simple.py` | 1 |
