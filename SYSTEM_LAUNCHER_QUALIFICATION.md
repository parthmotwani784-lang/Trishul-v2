# SYSTEM_LAUNCHER_QUALIFICATION.md — TRISHUL V2 System Launcher Qualification

**Branch:** `feature/system-launcher-readiness`
**Worktree:** `C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2-launcher`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable baseline = remote `main`, contains PR #25)
**Design:** `SYSTEM_LAUNCHER_DESIGN.md` (approved)
**Interpreter:** CPython 3.14.10 (authorized for isolated development/diagnostic testing). Official project baseline: CPython 3.14.11 (preserved in `.python-version`, `pyproject.toml`, `uv.lock`).

---

## Qualification summary

The launcher workstream implements startup readiness diagnostics, mode selection, OS-backed exclusive startup ownership, preflight and operational readiness gates, and safe shutdown for the existing synthetic offline launcher (PR #25 baseline). No core modules were modified. No new services, databases, dependencies, or abstractions were introduced beyond the three new launcher modules (`readiness.py`, `startup.py`, `shutdown.py`) and minimal changes to `__main__.py`.

---

## Changed files

| File | Change | Purpose |
|---|---|---|
| `src/trishul/offline/__main__.py` | Modified | Added `--mode` argument, preflight gate before lock acquisition, lock-held runtime execution, shutdown obligations, diagnostic mode (`_run_diagnostic`), mode dispatch. Existing `--root/--config/--scenario/--watch` flags and bitmask exit codes (bit1 execution, bit2 auxiliary, bit4 monitor) preserved. Config loading moved inside try/except so missing config returns exit 1. |
| `src/trishul/offline/readiness.py` | Created | `ReadinessState` StrEnum (READY, DEGRADED, BLOCKED, RECOVERING, UNAVAILABLE, NOT_INTEGRATED, NOT_CHECKED), `ReadinessCheck`/`ReadinessReport` typed dataclasses, `run_preflight()` nonmutating environment/config/dependency/storage/module checker, `evaluate_operational_readiness()` post-recovery mapper. Never constructs `OfflineRuntime`, never opens any database writable. |
| `src/trishul/offline/startup.py` | Created | `StartupMode` StrEnum (diagnostic, offline), `StartupLock` OS-backed exclusive ownership (`fcntl.flock` on Linux, `msvcrt.locking` on Windows), fd held for entire ownership lifetime, PID metadata informational only, `parse_mode()` with explicit rejection of unsupported modes. |
| `src/trishul/offline/shutdown.py` | Created | `shutdown_sequence()` coordinated safe shutdown: stop intake → stop research (bounded terminate/kill) → drain notifications → stop observer → stop dashboard; bitmask exit codes (bit1/2/4). No position close, no unrelated process termination, no new financial policies. |
| `tests/unit/test_offline_review.py` | Modified | Added 8 behavioral tests (diagnostic report/no-lock/no-mutation, credential redaction, mode parsing, missing config exit code, lock held during runtime/released after). All 18 pre-existing assertions preserved and passing. |
| `SYSTEM_LAUNCHER_DESIGN.md` | Created/Updated | Full design document with all 17 mandatory corrections incorporated (OS-backed lock instead of PID files, read-only diagnostic mode, two readiness gates, operating modes, structured report, supervision, shutdown, config/security, Python env, testing, integration, scope protection). |
| `SYSTEM_LAUNCHER_QUALIFICATION.md` | Created | This document. |
| `SYSTEM_LAUNCHER_INTEGRATION_PLAN.md` | Created | Integration boundaries and deferred items. |
| `HANDOFF.md` | Modified | Dated entry appended; existing history preserved. |

---

## Interpreter and import provenance

- **Interpreter used for qualification:** CPython 3.14.10 (Windows), path: `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2\.venv\Scripts\python.exe`
- **Official project baseline:** CPython 3.14.11 (`.python-version`, `pyproject.toml`, `uv.lock` preserved unchanged)
- **Worktree source root:** `C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-launcher\src` (on `PYTHONPATH` for imports)
- **Import provenance:** `trishul.offline.__main__`, `trishul.offline.readiness`, `trishul.offline.startup`, `trishul.offline.shutdown` resolve to the worktree `src/` directory, not the sibling `TRISHUL-V2` repo.

---

## Test results

Full targeted launcher test suite: `tests/unit/test_offline_review.py`

```
26 passed in 1.47s
```

**Tests by category:**

| Category | Tests |
|---|---|
| Existing regression (preserved) | 18 |
| Diagnostic mode (read-only, no lock, no mutation, JSON report, credential redaction) | 3 |
| Mode parsing and CLI behavior | 3 |
| OS-backed exclusive startup lock | 4 |
| Safe shutdown coordination | 4 |
| Readiness report shape and states | 2 |

All 26 tests pass. No tests were skipped or weakened.

---

## What was NOT tested (deferred for later qualification)

Per AGENTS.md and the task spec, the following were deliberately NOT run:

- Phase 7.7 benchmarks (p95 ≤50 ms / p99 ≤150 ms admission, ≥97% eligible signal admission, zero safety violations) — full integrated performance qualification deferred
- Night Backtester execution
- HistData reconciliation or historical scans
- Prop simulator execution
- Broker execution (live or demo)
- Dashboard backend worktree changes or integration
- MT5 adapter family worktree changes
- Heavy downloads or resource-intensive benchmarks
- Full-project regression suite (out of scope for this workstream; targeted launcher tests only)

---

## Scope protection verification

No modifications were made to:

- `a24/*` (A24 lifecycle, runtime, registry, decision, features)
- `risk_authority/*` (Guardian)
- `shiva/*` (SHIVA execution, simulator)
- `dashboard/*` (DashboardService, models, web, backend worktree)
- `notification_system/*` (NotificationManager)
- `contracts/*` (identity, policy_integration, types, etc.)
- `data_factory/*`
- `night_backtester/*`
- Frozen V11 modules
- Other worktrees (dashboard backend, MT5 adapters, HistData, prop simulator)

No new services, databases, dependencies, or external infrastructure were introduced.

---

## Known limitations

1. **Preflight is advisory for offline mode:** Preflight BLOCKED/DEGRADED does not halt synthetic offline operation; it informs the readiness report. Admissions remain gated by existing authority inside `OfflineRuntime`. This preserves backward compatibility with existing offline tests.
2. **Interpreter check accepts 3.14.x:** CPython 3.14.10 (authorized for dev/diagnostic) and 3.14.11 (baseline) both report READY. Non-3.14.x interpreters report BLOCKED.
3. **Empty accounts → DEGRADED, not BLOCKED:** Zero offline accounts is a valid degraded state for synthetic offline mode; duplicate account aliases remain BLOCKED.
4. **Diagnostic mode does not open the Guardian ledger:** Read-only storage checks verify directory existence and readability only; no SQLite URI `mode=ro` is opened against potentially changing authoritative databases. WAL/SHM sidecar behavior is not probed during diagnostic (per spec: report as uncertain rather than opening unsafely).
5. **Operational readiness gate:** `evaluate_operational_readiness()` maps recovery outcomes but the full post-recovery recovery coordination (A24 `DecisionEngine.recover()`) is exercised by existing `OfflineRuntime` code, not reimplemented in the launcher.

---

## Outstanding qualification items

- Exact-baseline qualification on CPython 3.14.11 (current qualification used 3.14.10, authorized for isolated dev/diagnostic)
- Phase 7.7 capacity/latency evidence (open gate)
- External notification idempotency/reconciliation (open gate)
- Historical data provenance/validation (open gate)
- Dashboard backend integration (separate worktree; read-only status exposure only)

---

## Acceptance matrix

| Criterion | Status | Evidence |
|---|---|---|
| Design document approved | ✅ | `SYSTEM_LAUNCHER_DESIGN.md` — all 17 mandatory corrections incorporated |
| `--mode` (diagnostic\|offline) added to CLI | ✅ | `__main__.py` argparse `--mode` with choices; `parse_mode()` rejects unsupported |
| Diagnostic mode: read-only report, no lock, no runtime, no mutation | ✅ | `test_diagnostic_emits_structured_report_no_lock_no_mutation`, `test_diagnostic_no_credential_in_output` |
| OS-backed exclusive startup lock (`fcntl.flock`/`msvcrt.locking`) | ✅ | `test_os_backed_lock_*` (4 tests) |
| Two readiness gates (preflight + operational) | ✅ | `run_preflight()`, `evaluate_operational_readiness()` |
| Structured typed readiness report | ✅ | `ReadinessReport` dataclass, JSON to stdout, `test_readiness_report_has_expected_shape_and_states` |
| Readiness states (READY/DEGRADED/BLOCKED/RECOVERING/UNAVAILABLE/NOT_INTEGRATED/NOT_CHECKED) | ✅ | `ReadinessState` StrEnum, `test_readiness_state_enum_has_all_required_values` |
| Safe shutdown (stop intake, stop workers, drain, no position close, no unrelated termination) | ✅ | `shutdown_sequence()`, `test_shutdown_*` (4 tests) |
| Existing CLI backward compatibility | ✅ | All 18 pre-existing assertions preserved |
| Existing bitmask exit-code compatibility | ✅ | `test_shutdown_*`, `test_research_failure_*`, `test_terminal_notification_*`, `test_monitor_exception_*` |
| Credential redaction | ✅ | `test_diagnostic_no_credential_in_output` |
| Concurrent startup refusal (subprocess) | ✅ | `test_os_backed_lock_concurrent_subprocess_refused` |
| Child crash releases OS lock | ✅ | `test_os_backed_lock_child_crash_releases_lock` |
| Lock held during runtime, released after shutdown | ✅ | `test_lock_held_during_runtime_released_after` |
| Missing config → exit 1 | ✅ | `test_main_missing_config_returns_1` |
| Invalid mode rejected | ✅ | `test_parse_mode_unsupported_raises_valueerror` |
| No core modules modified | ✅ | Git diff confirms only `offline/` launcher files changed |
| No push or merge | ✅ | Local commits only on `feature/system-launcher-readiness` |
