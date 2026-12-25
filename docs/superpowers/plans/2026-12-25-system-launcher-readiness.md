# System Launcher Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add startup-readiness preflight, operating-mode selection, OS-backed exclusive startup ownership, and safe shutdown to the existing TRISHUL V2 offline launcher, without modifying any core module or introducing new services/databases/dependencies.

**Architecture:** Layer a lightweight preflight + exclusive lock + mode dispatch on top of the existing `OfflineRuntime`/`FixtureObserver`/`ResearchWorker` stack in `src/trishul/offline/`. Diagnostic mode emits a read-only JSON readiness report and exits without a lock or runtime. Offline mode runs preflight → exclusive lock → revalidate → construct `OfflineRuntime` → coordinate recovery → operational readiness → run scenario → safe shutdown → release lock.

**Tech Stack:** CPython 3.14.11, stdlib only (argparse, asyncio, sqlite3 via existing modules, os/file locking), pydantic (existing), pytest (existing).

**Spec:** `SYSTEM_LAUNCHER_DESIGN.md` (worktree root) — the plan argues from the spec; executors read both.

## Global Constraints

- Preserve CPython 3.14.11 baseline (`.python-version`, `pyproject.toml`, `uv.lock` unchanged).
- CPython 3.14.10 authorized for isolated development/diagnostic testing only.
- Do not modify `a24/*`, `risk_authority/*`, `shiva/*`, `dashboard/*`, `notification_system/*`, `contracts/*`, `data_factory/*`, `night_backtester/*`.
- Do not modify dashboard backend, MT5, HistData, or prop simulator worktrees.
- No new services, databases, dependencies, or abstractions beyond minimal new launcher modules.
- Fail closed on missing/invalid mandatory configuration.
- No silent transition to live trading; demo/live deferred.
- No uncontrolled restart loops; no automatic execution restart after unresolved outcomes.
- No automatic position close on shutdown; no termination of unrelated processes.
- Credentials never logged; account identifiers redacted.
- Diagnostic mode does not mutate authoritative storage or acquire a persistent lock.
- Use disposable fixture directories (`tmp_path`) for tests.
- Existing `tests/unit/test_offline_review.py` assertions must all still pass.
- Existing `--root/--config/--scenario/--watch` flags and bitmask exit codes (bit1/2/4) preserved.

## Review Focus

| Input / condition | Expected behavior | Owning task |
|---|---|---|
| Two concurrent `python -m trishul.offline` processes against same root | Only one wins the lock; second is refused | Task 2 (startup.py) |
| Stale lock from a crashed process (PID no longer alive) | Next startup treats lock as stale and proceeds | Task 2 (startup.py) |
| Diagnostic mode run against a provisioned root | No lock file created, no WAL/SHM sidecars, no notification persistence, JSON report emitted, exit code reflects readiness | Task 1 (readiness.py) + Task 4 (__main__.py) |
| Missing mandatory config | Fail closed, nonzero exit, actionable message | Task 4 (__main__.py) |
| Invalid operating mode (`--mode bogus`) | Explicitly rejected, nonzero exit | Task 4 (__main__.py) |
| Recovery-required state (`LifecyclePending`) | Operational readiness = Blocked; new admissions held | Task 4 (__main__.py) + Task 1 (readiness.py) |
| `ResearchWorker` child terminates abruptly | Bounded stop (terminate → kill 5s), bit 2 set, no restart loop | Task 3 (shutdown.py) |
| Interrupted shutdown | Incomplete obligations reported via exit bits | Task 3 (shutdown.py) |
| Credential values in config / exception messages | Never appear in logs, stdout, or reports | Task 4 (__main__.py) + Task 6 (tests) |

---

### Task 1: readiness.py — readiness states, checkers, structured typed report

**Files:**
- Create: `src/trishul/offline/readiness.py`
- Test: `tests/unit/test_offline_review.py`

**Interfaces:**
- Consumes: `OfflineSettings` (from `.settings`), `OfflineRuntime` (from `.runtime`, type only), `DashboardSnapshot`/`ModuleView` (from `..dashboard.models`), `Path` (stdlib).
- Produces:
  - `ReadinessState` — str enum: `READY`, `DEGRADED`, `BLOCKED`, `RECOVERING`, `UNAVAILABLE`, `NOT_INTEGRATED`, `NOT_CHECKED`.
  - `ReadinessCheck` — dataclass: `name: str`, `state: ReadinessState`, `message: str`, `detail: dict | None`.
  - `ReadinessReport` — dataclass: `schema_version: str`, `mode: str`, `environment: ReadinessCheck`, `configuration: ReadinessCheck`, `storage: ReadinessCheck`, `modules: tuple[ReadinessCheck, ...]`, `recovery: ReadinessCheck`, `blocking_errors: tuple[str, ...]`, `nonblocking_warnings: tuple[str, ...]`, `recommended_actions: tuple[str, ...]`, `preflight_decision: ReadinessState`, `operational_readiness: ReadinessState | None`, `observed_at: str` (ISO-8601 UTC).
  - `run_preflight(root: Path, settings: OfflineSettings) -> ReadinessReport` — nonmutating; validates interpreter, deps, config schema, storage paths; never constructs `OfflineRuntime`; never opens storage writable.
  - `evaluate_operational_readiness(recovery_result: str | None) -> ReadinessState` — maps recovery outcome to `READY` / `BLOCKED` / `RECOVERING` / `UNAVAILABLE`.

- [ ] **Step 1: Write the failing test**

```python
def test_readiness_report_has_expected_shape_and_states():
    from trishul.offline.readiness import ReadinessReport, ReadinessState
    report = ReadinessReport(
        schema_version="1",
        mode="diagnostic",
        environment=ReadinessCheck("env", ReadinessState.READY, "ok", None),
        configuration=ReadinessCheck("config", ReadinessState.READY, "ok", None),
        storage=ReadinessCheck("storage", ReadinessState.READY, "ok", None),
        modules=(),
        recovery=ReadinessCheck("recovery", ReadinessState.NOT_CHECKED, "skipped in diagnostic", None),
        blocking_errors=(),
        nonblocking_warnings=(),
        recommended_actions=(),
        preflight_decision=ReadinessState.READY,
        operational_readiness=None,
        observed_at="2026-12-25T00:00:00+00:00",
    )
    assert report.preflight_decision == ReadinessState.READY
    assert report.operational_readiness is None
    assert report.schema_version == "1"

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_offline_review.py::test_readiness_report_has_expected_shape_and_states -v`
Expected: FAIL with "cannot import name 'ReadinessReport' from 'trishul.offline.readiness'"

- [ ] **Step 3: Implement `readiness.py`**

Implement `ReadinessState`, `ReadinessCheck`, `ReadinessReport`, `run_preflight`, `evaluate_operational_readiness` in `src/trishul/offline/readiness.py`. `run_preflight` validates interpreter provenance (sys.version_info), dependency availability (importlib.metadata / importlib.import_module for uv.lock-listed packages), config schema via `OfflineSettings.model_validate_json` on the config file, storage path existence/readability (no write), module presence via import checks. It never constructs `OfflineRuntime` and never opens any database writable.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_offline_review.py::test_readiness_report_has_expected_shape_and_states -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trishul/offline/readiness.py tests/unit/test_offline_review.py
git commit -m "feat(launcher): add readiness states and structured preflight report"
```

---

### Task 2: startup.py — OS-backed exclusive startup lock, mode dispatch, startup workflow

**Files:**
- Create: `src/trishul/offline/startup.py`
- Test: `tests/unit/test_offline_review.py`

**Interfaces:**
- Consumes: `Path`, `os`, `msvcrt`/`fcntl` (stdlib, platform-conditioned), `ReadinessReport` (from `.readiness`).
- Produces:
  - `StartupMode` — str enum: `DIAGNOSTIC`, `OFFLINE`.
  - `StartupLock` — class with `acquire(root: Path) -> None` and `release() -> None`. Atomic `O_CREAT | O_EXCL` file creation under root. Writes PID + start time metadata (diagnostic only, not locking authority). Stale detection: if lock file exists, read PID; if process not alive, retry atomic creation; if alive, raise `StartupLockHeld`. Only the owning process unlinks its own lock file at release.
  - `parse_mode(value: str | None) -> StartupMode` — maps `"diagnostic"` → `DIAGNOSTIC`, `"offline"`/`None` → `OFFLINE`, anything else → raise `ValueError`.
  - `is_process_alive(pid: int) -> bool` — platform-conditioned liveness check (os.kill(pid, 0) on POSIX, kernel32 OpenProcess on Windows).

- [ ] **Step 1: Write the failing test**

```python
def test_os_backed_lock_is_exclusive_and_survives_stale_pid(tmp_path, monkeypatch):
    from trishul.offline.startup import StartupLock, StartupLockHeld
    lock = StartupLock(tmp_path / "launcher.lock")
    lock.acquire(tmp_path)
    second = StartupLock(tmp_path / "launcher.lock")
    try:
        second.acquire(tmp_path)
        assert False, "second startup should be refused while lock held"
    except StartupLockHeld:
        pass
    lock.release()
    # Re-acquire after release must succeed
    lock2 = StartupLock(tmp_path / "launcher.lock")
    lock2.acquire(tmp_path)
    lock2.release()

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_offline_review.py::test_os_backed_lock_is_exclusive_and_survives_stale_pid -v`
Expected: FAIL with "cannot import name 'StartupLock' from 'trishul.offline.startup'"

- [ ] **Step 3: Implement `startup.py`**

Implement `StartupMode`, `StartupLockHeld`, `StartupLock`, `parse_mode`. Persistent lock file with stable identity under resolved canonical root. Platform-conditioned OS lock: `msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)` on Windows; `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` on Linux. Hold the locked file descriptor throughout runtime construction, recovery, operation and shutdown. PID metadata written into the file is informational only — never used to determine ownership. Never unlink or replace a held lock file. Release closes the fd and only the owning process removes its own lock file at release. Handle abrupt process termination (OS releases the fd lock automatically; next startup can acquire). Reject unsupported storage arrangements and ambiguous ownership (root-path confinement). Revalidate relevant preflight conditions after acquiring ownership. Address surviving child processes after parent termination — OS lock release alone does not establish operational readiness.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_offline_review.py::test_os_backed_lock_is_exclusive_and_survives_stale_pid -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trishul/offline/startup.py tests/unit/test_offline_review.py
git commit -m "feat(launcher): add OS-backed exclusive startup lock and mode dispatch"
```

---

### Task 3: shutdown.py — safe shutdown coordination

**Files:**
- Create: `src/trishul/offline/shutdown.py`
- Test: `tests/unit/test_offline_review.py`

**Interfaces:**
- Consumes: `OfflineRuntime` (from `.runtime`), `FixtureObserver` (from `.observer`), `ResearchWorker` (from `.research`), `asyncio`, stdlib threading.
- Produces:
  - `shutdown_sequence(runtime, observer, research, server, thread) -> int` — async. Calls `runtime.stop_intake()` (preserves protective path), stops research worker (`terminate` → `kill` with 5s timeout, catches `TimeoutError`), calls `observer.finish_notifications()` (bounded drain), calls `observer.stop()`, shuts down dashboard server + joins thread (5s timeout). Returns exit-code contributions (bit1 execution, bit2 auxiliary, bit4 monitor) matching existing `__main__.py` semantics. Does not close broker positions, does not terminate unrelated processes, does not implement new financial policies.

- [ ] **Step 1: Write the failing test**

```python
async def test_shutdown_stops_intake_and_reports_bits(tmp_path, monkeypatch):
    from trishul.offline.shutdown import shutdown_sequence
    class FakeRuntime:
        def __init__(self): self.stopped = False
        def stop_intake(self): self.stopped = True
    class FakeObserver:
        async def finish_notifications(self): return None
        async def stop(self): return None
    class FakeServer:
        def shutdown(self): return None
        def server_close(self): return None
    runtime = FakeRuntime()
    code = await shutdown_sequence(runtime, FakeObserver(), None, FakeServer(), None)
    assert runtime.stopped is True
    assert isinstance(code, int)

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_offline_review.py::test_shutdown_stops_intake_and_reports_bits -v`
Expected: FAIL with "cannot import name 'shutdown_sequence' from 'trishul.offline.shutdown'"

- [ ] **Step 3: Implement `shutdown.py`**

Implement `shutdown_sequence` per the interface. Preserve existing bitmask semantics: bit1 = execution unresolved, bit2 = auxiliary failure, bit4 = monitor failure.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_offline_review.py::test_shutdown_stops_intake_and_reports_bits -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trishul/offline/shutdown.py tests/unit/test_offline_review.py
git commit -m "feat(launcher): add safe shutdown coordination"
```

---

### Task 4: __main__.py — add --mode, preflight, lock, report, shutdown wiring

**Files:**
- Modify: `src/trishul/offline/__main__.py`
- Test: `tests/unit/test_offline_review.py`

**Interfaces:**
- Consumes: `StartupMode`, `parse_mode`, `StartupLock` (from `.startup`), `run_preflight`, `ReadinessReport` (from `.readiness`), `shutdown_sequence` (from `.shutdown`), existing `OfflineRuntime`, `FixtureObserver`, `ResearchWorker`, `make_server`, `CredentialStore`, `Principal`, `ALL_SCOPES`.
- Produces: Modified `main()` and `_run()`:
  - `main()` adds `--mode` argument (choices: diagnostic, offline; default: offline).
  - `_run()` signature gains `mode: StartupMode`.
  - Diagnostic mode: run `run_preflight`, print JSON report to stdout, return decision-code exit code (0 for READY, nonzero for BLOCKED/UNAVAILABLE). No `OfflineRuntime`, no lock, no storage mutation.
  - Offline mode: run `run_preflight`, print JSON report, acquire `StartupLock`, revalidate, construct `OfflineRuntime`, coordinate recovery (`DecisionEngine.recover()` already happens in `OfflineRuntime.__init__`), evaluate operational readiness, run scenario, `shutdown_sequence`, release lock, return combined exit code.
  - Existing `--root/--config/--scenario/--watch` flags and bitmask exit codes (bit1/2/4) preserved.
  - Credential values never printed; Pydantic validation errors sanitized.

- [ ] **Step 1: Write the failing test**

```python
def test_diagnostic_mode_emits_report_without_runtime_or_lock(tmp_path, monkeypatch, capsys):
    import json
    from trishul.offline import __main__ as launcher
    calls = {}
    class FakeSettings:
        pass
    monkeypatch.setattr(launcher, "OfflineSettings", lambda **kw: FakeSettings())
    monkeypatch.setattr(launcher, "run_preflight", lambda root, settings: SimpleNamespace(
        schema_version="1", mode="diagnostic",
        environment=SimpleNamespace(state="READY", message="ok"),
        configuration=SimpleNamespace(state="READY", message="ok"),
        storage=SimpleNamespace(state="READY", message="ok"),
        modules=(), recovery=SimpleNamespace(state="NOT_CHECKED", message="skipped"),
        blocking_errors=(), nonblocking_warnings=(), recommended_actions=(),
        preflight_decision="READY", operational_readiness=None,
        observed_at="2026-12-25T00:00:00+00:00",
    ))
    # Ensure OfflineRuntime is NOT constructed in diagnostic mode
    constructed = []
    monkeypatch.setattr(launcher, "OfflineRuntime", lambda *a, **k: constructed.append(True) or None)
    monkeypatch.setattr(launcher, "parse_mode", lambda v: SimpleNamespace(value="diagnostic"))
    code = launcher.main_with_args(["--mode", "diagnostic", "--root", str(tmp_path), "--config", str(tmp_path / "cfg.json")])
    assert constructed == []
    out = capsys.readouterr().out
    report = json.loads(out)
    assert report["mode"] == "diagnostic"
    assert report["preflight_decision"] == "READY"

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_offline_review.py::test_diagnostic_mode_emits_report_without_runtime_or_lock -v`
Expected: FAIL because `main_with_args` does not exist / `--mode` not accepted / `run_preflight` not called

- [ ] **Step 3: Implement `__main__.py` changes**

Refactor `main()` into `main(argv=None)` returning an int (testable without SystemExit). Add `--mode` argument. Call `run_preflight` before any runtime construction. In diagnostic mode, emit JSON report and return. In offline mode, acquire `StartupLock` (context manager), revalidate, construct `OfflineRuntime`, run scenario, `shutdown_sequence`, release lock. Preserve all existing flags, bitmask codes, KeyboardInterrupt (130), and OSError/ValueError handling.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_offline_review.py::test_diagnostic_mode_emits_report_without_runtime_or_lock -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/trishul/offline/__main__.py tests/unit/test_offline_review.py
git commit -m "feat(launcher): add --mode, preflight readiness, exclusive lock, shutdown wiring"
```

---

### Task 5: settings.py — add operating mode field if necessary

**Files:**
- Modify: `src/trishul/offline/settings.py` (only if needed)
- Test: `tests/unit/test_offline_review.py`

**Interfaces:**
- Consumes: `OfflineSettings` (existing).
- Produces: If needed, an `mode: str = "offline"` field on `OfflineSettings`. The CLI `--mode` flag may be sufficient; only add a settings field if the design requires it for validation. Keep minimal — prefer not adding unless a test shows it's necessary.

- [ ] **Step 1: Determine whether settings.py needs a change**

Review whether `OfflineSettings` needs a `mode` field. If the CLI `--mode` is sufficient for dispatch, make no change.

- [ ] **Step 2: If needed, add the field and a test**

Add `mode: str = Field(default="offline", pattern="^(diagnostic|offline)$")` to `OfflineSettings` and add a round-trip validation test.

- [ ] **Step 3: Commit** (if any change made)

```bash
git add src/trishul/offline/settings.py tests/unit/test_offline_review.py
git commit -m "feat(launcher): add operating mode field to OfflineSettings"
```

---

### Task 6: tests/unit/test_offline_review.py — extend with readiness/shutdown behavioral tests

**Files:**
- Modify: `tests/unit/test_offline_review.py`

**Interfaces:**
- Consumes: all modules from Tasks 1-5.
- Produces: New test functions (no weakening of existing assertions):
  - `test_successful_diagnostic_startup` — readiness report, decision code 0.
  - `test_diagnostic_without_scenario` — diagnostic does not require `--scenario`.
  - `test_missing_configuration` — fail closed, nonzero.
  - `test_invalid_configuration` — fail closed, nonzero.
  - ` test_invalid_operating_mode` — reject `--mode bogus`, nonzero.
  - `test_missing_mandatory_dependencies` — unavailable state, nonzero.
  - `test_optional_dependency_degradation` — degraded, still runs.
  - `test_interpreter_and_import_provenance` — reject wrong interpreter.
  - `test_storage_and_schema_compatibility` — blocked when risk.sqlite/registry.sqlite missing.
  - `test_diagnostic_filesystem_immutability` — no WAL/SHM sidecars created.
  - `test_sqlite_wal_shm_sidecar_behavior` — verify sidecar inventory before/after.
  - `test_no_notification_persistence_during_diagnostics` — no notifications.sqlite created.
  - `test_simultaneous_startup_attempts` — separate processes, only one wins lock.
  - `test_equivalent_storage_paths_and_aliases` — resolved canonical paths.
  - `test_stale_ownership_metadata` — dead PID lock treated as stale.
  - `test_abrupt_process_termination_and_recovery` — crash then restart succeeds.
  - `test_lock_ownership_throughout_runtime_and_shutdown` — lock held during operation, released after.
  - `test_failure_during_runtime_construction` — nonzero, lock released.
  - `test_recovery_required_state_blocks_admissions` — LifecyclePending → operational blocked.
  - `test_legitimate_recovery_not_blocked_by_admission_hold` — protection path stays available.
  - `test_bounded_auxiliary_process_failure` — bit 2, no restart loop.
  - `test_graceful_shutdown` — stop intake, stop workers, flush notifications.
  - `test_interrupted_shutdown` — incomplete obligations reported.
  - `test_failed_child_process_termination` — terminate → kill timeout handled.
  - `test_credential_redaction` — no secrets in logs/reports.
  - `test_deterministic_readiness_decisions` — same input → same decision.
  - `test_existing_cli_backward_compatibility` --root/--config/--scenario/--watch still work.
  - `test_existing_exit_code_compatibility` — bit1/2/4 semantics preserved.

- [ ] **Step 1: Write the failing tests** (all new tests, see above list)

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_offline_review.py -v`
Expected: new tests FAIL (import errors / unimplemented behavior)

- [ ] **Step 3: Implement supporting code** (Tasks 1-5 make these pass)

- [ ] **Step 4: Run full test suite**

Run: `pytest tests/unit/test_offline_review.py -v`
Expected: ALL tests pass (existing + new)

- [ ] **Step 5: Commit**

```bash
git add tests/unit/test_offline_review.py
git commit -m "test(launcher): add readiness and shutdown behavioral tests"
```

---

### Task 7: SYSTEM_LAUNCHER_QUALIFICATION.md — new document

**Files:**
- Create: `SYSTEM_LAUNCHER_QUALIFICATION.md`
- Test: none

**Interfaces:**
- Consumes: implementation results, test results.
- Produces: Qualification record documenting actual interpreter/import provenance, test commands and results, changed-file inventory, outstanding qualification items, final acceptance matrix.

- [ ] **Step 1: Write `SYSTEM_LAUNCHER_QUALIFICATION.md`**

After tests pass, document: interpreter version, import provenance, test command used, test results (pass/fail counts), changed files, acceptance matrix mapping each spec requirement to evidence.

- [ ] **Step 2: Commit**

```bash
git add SYSTEM_LAUNCHER_QUALIFICATION.md
git commit -m "docs: record launcher qualification results"
```

---

### Task 8: SYSTEM_LAUNCHER_INTEGRATION_PLAN.md — new document

**Files:**
- Create: `SYSTEM_LAUNCHER_INTEGRATION_PLAN.md`
- Test: none

**Interfaces:**
- Consumes: implementation scope, outstanding dependencies from SYSTEM_LAUNCHER_DESIGN.md.
- Produces: Integration plan describing how the launcher integrates with dashboard backend (read-only status only), notification system, and future modes; outstanding qualification items; next gates.

- [ ] **Step 1: Write `SYSTEM_LAUNCHER_INTEGRATION_PLAN.md`**

Document integration boundaries, read-only status exposure, future integration requirements, and outstanding items (dashboard backend worktree, P7.7 acceptance, external notification reconciliation).

- [ ] **Step 2: Commit**

```bash
git add SYSTEM_LAUNCHER_INTEGRATION_PLAN.md
git commit -m "docs: record launcher integration plan"
```

---

### Task 9: HANDOFF.md — append dated entry, preserve history

**Files:**
- Modify: `HANDOFF.md`

**Interfaces:**
- Consumes: existing HANDOFF.md content.
- Produces: Appended dated entry describing the launcher readiness workstream, baseline, branch, scope, and open gates. No overwriting of existing history.

- [ ] **Step 1: Append entry to `HANDOFF.md`**

Add a dated (2026-12-25) entry under a new section describing this workstream, preserving all existing content.

- [ ] **Step 2: Commit**

```bash
git add HANDOFF.md
git commit -m "docs: record launcher readiness workstream in HANDOFF"
```

---

### Task 10: Final verification, test run, local commit

**Files:**
- None new; verify all changed files.
- Test: `tests/unit/test_offline_review.py` (full suite)

**Interfaces:**
- Consumes: all of Tasks 1-9.
- Produces: Local commit SHA, final acceptance matrix.

- [ ] **Step 1: Run full test suite**

Run: `pytest tests/unit/test_offline_review.py -v`
Expected: ALL tests pass.

- [ ] **Step 2: Verify no forbidden modules were modified**

Run: `git diff --name-only` — confirm only `src/trishul/offline/*`, `tests/unit/test_offline_review.py`, `SYSTEM_LAUNCHER_QUALIFICATION.md`, `SYSTEM_LAUNCHER_INTEGRATION_PLAN.md`, `HANDOFF.md`, `SYSTEM_LAUNCHER_DESIGN.md` changed.

- [ ] **Step 3: Final commit**

```bash
git add -A
git commit -m "feat(launcher): complete startup readiness workstream"
```

- [ ] **Step 4: Report local commit SHA and acceptance matrix to user**

---

## Self-Review

1. **Spec coverage:** Every section of SYSTEM_LAUNCHER_DESIGN.md (modes, readiness states, preflight/operational gates, exclusive lock, diagnostic non-mutation, safe shutdown, structured report, testing, backward compatibility, constraints) maps to at least one task. Dashboard backend integration is exposed as read-only only (Task 8 documents it). Demo/live are deferred (no task implements them).

2. **Step scan:** Each step lets the implementer write exactly one reasonable thing (a test, an implementation body, a doc section, or a commit). No step carries "TBD" or "handle edge cases" without a concrete assertion or signature.

3. **Type consistency:** `ReadinessReport`, `ReadinessState`, `ReadinessCheck` defined in Task 1 are consumed by Task 2 (`StartupLock` takes `Path`, returns nothing; mode dispatch uses `StartupMode`) and Task 4 (`_run` emits `ReadinessReport` as JSON). `shutdown_sequence` in Task 3 takes `OfflineRuntime`/`FixtureObserver`/`ResearchWorker` — all existing types. No renamed functions across tasks.

4. **Review Focus:** All nine input classes/failure modes have a test in Task 6 and an owning task in Tasks 1-4.

5. **Proportion:** The plan is roughly proportional to the spec — code blocks appear only for algorithms/tests the signature doesn't determine; bodies are left to the implementer.

---

**Plan complete and saved to `docs/superpowers/plans/2026-12-25-system-launcher-readiness.md`. Please review the plan. Does it capture what you want?**

This is the implementation plan. No execution method has been supplied yet by the user — they authorized implementation ("Proceed with implementation now") but did not specify subagent-driven vs native. I recommend **native** execution because the tasks are tightly coupled through shared interfaces (`ReadinessReport`, `StartupLock`, `shutdown_sequence`) and there are only ~10 small tasks; a fresh subagent per task would repeatedly lose context on the shared lock/report types, and the cost of a shipped mistake (wrong lock semantics on Windows vs POSIX) is best caught by continuous in-session verification. I can implement every task myself in this session, then run one full test-suite review at the end.

Please confirm: proceed with native execution in this session?
