# ROLEX repository inventory

| Item | Observation |
|---|---|
| Local checkout | `../ROLEX` |
| Origin match | Local Git config matches `parthmotwani784-lang/ROLEX` |
| Branch and commit | `master` tracking `origin/master`, `afd70cbd031de741c72e7cb04969a99904ffc0ca` |
| Working tree | Clean, 693 tracked files, zero ignored or untracked files reported |
| Languages | Python, Windows batch and PowerShell launchers, YAML/JSON configuration, CSV data/output and Markdown docs. No tracked MQL5 or C# application source. |
| CI/build | No tracked GitHub Actions, root Python packaging manifest or lockfile. Several stage-local requirements and direct Python/Windows launchers. |
| Runtime state | Stage-local SQLite TradeJournal code. Account, risk and strategy state are mostly process local. No tracked database file or root daemon. |

The checkout is a collection of versioned-by-folder snapshots and experiments. Version names, report headers and saved result files establish provenance cues rather than working behavior or preferred maturity.

| Family | Entrypoints / content | Classification and integration |
|---|---|---|
| Baseline / stages 4 and 5 | `propfirm- Full/main.py`, `propfirm-bot-stage4-complete/main.py`, `propfirm-bot-stage5-complete/main.py:43`; local `run_backtest.py`, five `strategies/` files and local `config/firms.yaml`. | Stage 5 preserves the most useful behavior-guard and rule candidates from this family. Main selects one terminal using Python MetaTrader5, polls symbols and submits orders. SQLite journal, CLI reports and scripted tests. Stage 4/Full are older references with substantial overlap. |
| Stage 6 and integration | `propfirm-bot-stage6-complete/engine/risk_engine.py:153` is pure sizing/exposure logic. `propfirm-bot-stage6-integration/stage6work/stage6_mt5_dry_run.py` and `engine/mt5_adapter.py:19,28,36,59` link it to terminal snapshots. | Stage 6 risk core and integration copy are byte-identical. Local profile YAMLs and tests exist in both trees. Dry-run source can connect to a terminal and was not run. |
| Stage 6 final, 7, 7b and 9 | `stage6b_mt5_readonly.py`, `stage7_demo_execution.py`, and Stage 9's `stage8_strategy_dry_run.py`, `stage9_backtest.py` plus `tools/export_mt5_csv.py`. Stage 9 execution copy at `propfirm-bot-stage9-ote-backtest/stage7_demo_execution.py:27`. | Diagnostic account snapshot, explicit one-off demo send, zoneinfo and OTE signal prototypes. The four `engine/account_state.py` files in these snapshots are byte-identical. The 7b and 9 `time_utils.py` files and their tests are also identical. Stage 9 CSV replay prints signals. |
| Six-engine and causal research | `PROP_FIRM_BOT_STAGE10_SIX_BACKTEST_ENGINES/engines/engine_1_trend_pullback.py` through `engine_6_ote_smc.py` share `common.py` and six strategy YAMLs. `ENGINE6_CAUSAL_FINAL_AUDITED/engines/engine_6_ote_smc_causal.py:5,83` and staged Stage 10–12 alternatives provide separate replay candidates. | Experimental MT5 data/metadata and pandas/NumPy backtests. Includes Fib symmetry/correction, mean reversion, box breakout and OTE/SMC. Saved outputs and local audit claims require out-of-sample and runtime verification. |
| Other research variants | `BRAINSTORM_*`, `ICT_EA_*`, `ENGINE6_FIB_SENSITIVITY_TEST/`, `STAGE12_ENGINE6_TIMEFRAME_MATRIX/` and `STRATEGY_2A_2B_MACRO_SD/`. | Experimental variants, nested duplicate folder names, CSV/JSON run outputs, parameter grids, PDF/XLSX references and ZIP bundles. Some runners pull market data directly via MT5. |
| Terminal probes | `mt5-connection-test/test_mt5_connection.py`; `mt5-stage4-5-trade-test/mt5_stage4_5_trade_test.py`. | Historical terminal and transaction harnesses, excluded from execution. |
| API/workers/UI | Stage 5's polling loop and manual experiment runners are the observed worker equivalents. No shared HTTP/RPC application, dashboard, Rules Watcher, or Nautilus/LEAN/NT8 integration identified. | External interfaces center on MT5; local CSV/JSON/YAML/SQLite. No root scheduler/orchestrator. |

## Data, generated files and documentation

- `propfirm-bot-stage9-ote-backtest/XAUUSD_M15.csv` is an input to the Stage 9 replay. Most of the 240 CSVs are research trades, comparison matrices or summaries. Quality, licensing and exact price coverage require a separate dataset audit.
- Tracked artifacts include 53 Python bytecode files, 138 JSON files mixing reports and configs, four ZIP archives, a PDF and an XLSX. ZIP member counts came from listing only. The three Fib research ZIPs and one Strategy 2A/2B ZIP are snapshots/output bundles.
- `propfirm-bot-stage4-complete/AUDIT_REPORT.md`, `propfirm-bot-stage5-complete/STAGE5_TEST_REPORT.md`, stage READMEs, `BRAINSTORM_FIB_V3_MT5_FITTED/BRAINSTORM_FIB_V3_MT5_FITTED/FIT_REPORT.md` and `ote.txt` are historical evidence sources. Stage-local launchers assume environment and CWD conventions. Neither historical result tables nor printed PASS markers establish current execution.
- Exact duplicates independently checked by SHA-256 include Stage 4/5 `backtest/engine.py` and the `core/multi_account_manager.py` copies in Full, Stage 4 and Stage 5. These examples affect selection of migration candidates.

The [comparison](03_component_comparison.md) and [migration matrix](06_file_level_migration_matrix.csv) carry focused class/function, dependency and acceptance-test references.

## Inventory counts

| Top-level path | Files |
|---|---:|
| `BRAINSTORM_0000_FIB_REVERSAL_BACKTEST` | 39 |
| `BRAINSTORM_FIB_V2` | 9 |
| `BRAINSTORM_FIB_V2_1_RR_GRID` | 199 |
| `BRAINSTORM_FIB_V2_FIXED` | 48 |
| `BRAINSTORM_FIB_V3_MT5_FITTED` | 14 |
| `ENGINE6_CAUSAL_FINAL_AUDITED` | 10 |
| `ENGINE6_FIB_SENSITIVITY_TEST` | 21 |
| `ICT_EA_MULTITIMEFRAME_EXACT_REFERENCE` | 13 |
| `ICT_EA_MULTITIMEFRAME_MATRIX` | 13 |
| `ICT_EA_REPO_LOGIC_BACKTEST` | 8 |
| `mt5-connection-test` | 2 |
| `mt5-stage4-5-trade-test` | 2 |
| `(root files)` | 1 |
| `PROP_FIRM_BOT_STAGE10_SIX_BACKTEST_ENGINES` | 38 |
| `propfirm- Full` | 25 |
| `propfirm-bot-stage4-complete` | 31 |
| `propfirm-bot-stage5-complete` | 36 |
| `propfirm-bot-stage6-complete` | 13 |
| `propfirm-bot-stage6-final-complete` | 6 |
| `propfirm-bot-stage6-integration` | 17 |
| `propfirm-bot-stage7-controlled-demo` | 8 |
| `propfirm-bot-stage7b-timezone-safe` | 17 |
| `propfirm-bot-stage9-ote-backtest` | 41 |
| `STAGE10_ENGINE2_ENGINE6_FINAL_AUDITED_NO_ERRORS` | 6 |
| `STAGE11_ENGINE6_CORRECTED_ROBUSTNESS` | 14 |
| `STAGE12_ENGINE6_FINAL` | 4 |
| `STAGE12_ENGINE6_TIMEFRAME_MATRIX` | 11 |
| `STRATEGY_2A_2B_MACRO_SD` | 47 |

Extensions by count: `.csv` 240, `.py` 154, `.json` 138, `.pyc` 53, `.md` 34, `.yaml` 32, `.txt` 25, `.bat` 8, `.zip` 4, `(none)` 2, `.pdf` 1, `.xlsx` 1, `.ps1` 1.

## Test-named Python files

Counts are static AST counts of `test_*` functions and methods. A zero can still mean inline assertions, a manual script or a terminal integration harness. The audit did not run these files.

| Path | Named tests |
|---|---:|
| `ENGINE6_CAUSAL_FINAL_AUDITED/tests/test_audit.py` | 0 |
| `mt5-connection-test/test_mt5_connection.py` | 0 |
| `propfirm-bot-stage4-complete/tests/test_core.py` | 7 |
| `propfirm-bot-stage5-complete/tests/test_core.py` | 7 |
| `propfirm-bot-stage5-complete/tests/test_stage5.py` | 9 |
| `propfirm-bot-stage6-complete/tests/test_stage6.py` | 6 |
| `propfirm-bot-stage6-final-complete/tests/test_stage6b.py` | 0 |
| `propfirm-bot-stage6-integration/stage6work/tests/test_stage6.py` | 6 |
| `propfirm-bot-stage7-controlled-demo/tests/test_stage6b.py` | 0 |
| `propfirm-bot-stage7b-timezone-safe/tests/test_stage6b.py` | 0 |
| `propfirm-bot-stage7b-timezone-safe/tests/test_time_utils.py` | 0 |
| `propfirm-bot-stage9-ote-backtest/tests/test_ote.py` | 0 |
| `propfirm-bot-stage9-ote-backtest/tests/test_stage6b.py` | 0 |
| `propfirm-bot-stage9-ote-backtest/tests/test_stage8.py` | 0 |
| `propfirm-bot-stage9-ote-backtest/tests/test_time_utils.py` | 0 |
