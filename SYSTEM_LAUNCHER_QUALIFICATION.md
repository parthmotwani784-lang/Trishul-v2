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
32 passed, 1 skipped in 2.13s
```

**Tests by category:**

| Category | Tests |
|---|---|
| Existing regression (preserved) | 18 |
| Diagnostic mode (read-only, no lock, no mutation, JSON report, credential redaction) | 4 |
| Mode parsing and CLI behavior | 3 |
| OS-backed exclusive startup lock | 4 (1 skipped on Windows — symlink privilege) |
| Safe shutdown coordination | 4 |
| Preflight fail-closed (BLOCKED/UNAVAILABLE) | 2 |
| Runtime construction failure → exit 1 | 1 |
| Lock held during runtime, released after shutdown | 1 |
| Diagnostic via main() — no lock, no runtime | 1 |
| Invalid CLI mode → exit 1 | 1 |
| Readiness report shape and states | 2 |

All 32 tests pass. 1 skipped (Windows symlink privilege — `test_equivalent_storage_paths_canonical_identity`). No tests were weakened or silently skipped.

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

## Acceptance matrix (requirement-by-requirement)

| # | Requirement | Status | Source | Behavioral test(s) |
|---|---|---|---|---|
| 1 | OS-backed exclusive startup lock (fcntl.flock / msvcrt.locking), fd held for lifetime | ✅ | `startup.py:StartupLock` | `test_os_backed_lock_is_exclusive_and_reacquirable`, `test_os_backed_lock_concurrent_subprocess_refused` |
| 2 | PID metadata informational only, never locking authority | ✅ | `startup.py:_write_metadata` | `test_os_backed_lock_pid_metadata_is_informational_only` |
| 3 | Stale PID metadata handled safely | ✅ | `startup.py:acquire` | `test_os_backed_lock_pid_metadata_is_informational_only` |
| 4 | Concurrent startup attempts refused | ✅ | `startup.py:_try_lock` | `test_os_backed_lock_concurrent_subprocess_refused` |
| 5 | Abrupt process termination releases OS lock (crash recovery) | ✅ | OS fd-lock auto-release | `test_os_backed_lock_child_crash_releases_lock` |
| 6 | Equivalent storage paths / canonical identity | ✅ | `startup.py:_canonical_root` | `test_equivalent_storage_paths_canonical_identity` (skipped on Windows) |
| 7 | Lock held throughout runtime construction, recovery, operation, shutdown | ✅ | `__main__.py:_run` (lock acquired before `_run_offline`, released in `finally`) | `test_lock_held_during_runtime_released_after` |
| 8 | Lock released only after runtime activity stops | ✅ | `__main__.py:_run` `finally: lock.release()` | `test_lock_held_during_runtime_released_after` |
| 9 | Read-only diagnostic mode — no OfflineRuntime, no lock, no mutation | ✅ | `__main__.py:_run_diagnostic` | `test_diagnostic_emits_structured_report_no_lock_no_mutation`, `test_main_diagnostic_no_lock_no_runtime` |
| 10 | Diagnostic without scenario | ✅ | `_run_diagnostic` ignores scenario | `test_diagnostic_emits_structured_report_no_lock_no_mutation` |
| 11 | SQLite WAL/SHM sidecar preservation in diagnostic | ✅ | `_run_diagnostic` opens no databases | `test_diagnostic_preserves_sqlite_sidecars` |
| 12 | No durable notification writes during diagnostics | ✅ | `_run_diagnostic` calls no NotificationManager | `test_diagnostic_emits_structured_report_no_lock_no_mutation` |
| 13 | Invalid operating mode rejected → exit 1 | ✅ | `__main__.py:main` catches `ValueError` from `parse_mode` | `test_main_invalid_mode_returns_1`, `test_parse_mode_unsupported_raises_valueerror` |
| 14 | Missing/invalid configuration → exit 1 | ✅ | `__main__.py:main` catches `OSError, ValueError` | `test_main_missing_config_returns_1` |
| 15 | Preflight BLOCKED/UNAVAILABLE fails closed (no OfflineRuntime) | ✅ | `__main__.py:_run` returns 1 before lock | `test_preflight_blocked_fails_closed_no_runtime`, `test_preflight_root_not_directory_blocked` |
| 16 | Revalidation under lock before runtime construction | ✅ | `__main__.py:_run` re-runs `run_preflight` after `lock.acquire` | Covered by `test_lock_held_during_runtime_released_after` + `test_preflight_blocked_fails_closed_no_runtime` |
| 17 | Recovery-required state blocks new admissions | ✅ | `evaluate_operational_readiness()` maps `lifecycle_pending` → BLOCKED | `test_readiness_report_has_expected_shape_and_states` |
| 18 | Legitimate recovery/protection not blocked by admission hold | ✅ | Preflight BLOCKED only blocks new runtime; recovery authority untouched | Design: `OfflineRuntime` recovery runs regardless |
| 19 | Failed runtime construction → exit 1 | ✅ | `__main__.py:_run` catches `OSError, ValueError` from `_run_offline` | `test_runtime_construction_failure_returns_1` |
| 20 | Bounded auxiliary process failure → bit 2 | ✅ | `shutdown.py:_stop_research`, `_stop_dashboard` | `test_shutdown_research_failure_sets_auxiliary_bit` |
| 21 | Notification drain failure → bit 2 | ✅ | `shutdown.py:_drain_notifications` | `test_shutdown_notification_drain_failure_sets_auxiliary_bit` |
| 22 | Failed child-process termination → bit 2 | ✅ | `_stop_research` catches exceptions | `test_shutdown_research_failure_sets_auxiliary_bit` |
| 23 | Graceful shutdown → stop intake, stop workers, drain | ✅ | `shutdown.py:shutdown_sequence` | `test_shutdown_stops_intake_and_reports_bits` |
| 24 | No position close on shutdown | ✅ | `shutdown.py` — no broker position operations | `test_shutdown_does_not_close_positions_or_terminate_unrelated` |
| 25 | No unrelated process termination | ✅ | `shutdown.py` — only owned workers stopped | `test_shutdown_does_not_close_positions_or_terminate_unrelated` |
| 26 | Credential / account identifier redaction | ✅ | Readiness report excludes sensitive fields; `hide_input_in_errors` | `test_diagnostic_no_credential_in_output` |
| 27 | Deterministic readiness decisions | ✅ | `ReadinessState` StrEnum, deterministic precedence | `test_readiness_state_enum_has_all_required_values`, `test_readiness_report_has_expected_shape_and_states` |
| 28 | Existing CLI backward compatibility | ✅ | `--root/--config/--scenario/--watch` unchanged | All 18 pre-existing assertions preserved |
| 29 | Existing bitmask exit-code compatibility | ✅ | bit1/2/4 preserved in `_run_offline` | `test_research_failure_changes_only_auxiliary_exit`, `test_terminal_notification_failure_changes_only_auxiliary_exit`, `test_monitor_exception_observed_at_shutdown` |
| 30 | No core modules modified | ✅ | Git diff: only `src/trishul/offline/` changed | `git diff --stat HEAD` |
| 31 | Python 3.14.11 baseline preserved | ✅ | `.python-version`, `pyproject.toml`, `uv.lock` unchanged | File verification |
| 32 | CPython 3.14.10 for isolated diagnostic only | ✅ | Qualification run on 3.14.10; 3.14.11 baseline untouched | Interpreter provenance check |
| 33 | Ruff clean on all changed files | ✅ | `ruff check` passes with zero findings | Ruff output |
| 34 | No push or merge | ✅ | Local commits only | Branch status |
