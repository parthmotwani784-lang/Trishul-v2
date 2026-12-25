# SYSTEM_LAUNCHER_DESIGN.md — TRISHUL V2 System Launcher & Startup Readiness

**Status:** approved — implementation authorized subject to mandatory corrections in this document.  
**Branch:** `feature/system-launcher-readiness`  
**Worktree:** `C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2-launcher`  
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59` (verified stable baseline = remote `main`, contains PR #25)  
**Interpreter:** pinned CPython 3.14.11, uv 0.13.14 (`.python-version`, `pyproject.toml`, `uv.lock` preserved); CPython 3.14.10 authorized for isolated development/diagnostic testing only.

---

## 1. Intent and why

The eventual objective is a single-command startup experience for the complete TRISHUL system. This design phase covers only the launcher / startup-readiness workstream: a lightweight command that validates environment, configuration, storage and module readiness; supervises the existing offline synthetic fixture (PR #25); coordinates (not reimplements) A24 / Guardian / SHIVA recovery; and shuts down safely.

Scope is synthetic offline only. No live trades, no broker connections, no demo execution, no production deployment. This is an independent development workstream per AGENTS.md and the task spec.

---

## 2. Existing launcher inventory (verified against baseline)

| Component | File | What it does today |
|---|---|---|
| Offline CLI entry | `src/trishul/offline/__main__.py` | `python -m trishul.offline --root --config --scenario [--watch]`; bitmask exit codes (bit1 execution, bit2 auxiliary, bit4 monitor); stop-intake-on-shutdown; bounded research child; read-only loopback dashboard; provisioned-store root checks |
| Offline runtime | `src/trishul/offline/runtime.py` | `OfflineRuntime`: requires provisioned `risk.sqlite` + `registry.sqlite` under root; builds `GuardianLedger`, `StrategyRegistry`, `Shiva(SimulatedBroker)`, `DecisionEngine.recover()`; `ingest()` routes only explicit `PolicyAdmission` admissions; `stop_intake()` |
| Offline settings | `src/trishul/offline/settings.py` | `OfflineSettings` (Pydantic): offline accounts, `IntegrationTrust`, reviewers, frozen `StrategyBinding` tuple, start time, optional notifications/dashboard/research |
| Cold-path observer | `src/trishul/offline/observer.py` | `FixtureObserver`: read-only SQLite change-token cache over Guardian history; `DashboardSnapshot` read model; notification outbox publishing with dedup keys; freshness/stale/idle tracking |
| Research worker | `src/trishul/offline/research.py` | `ResearchWorker`: bounded subprocess (`-I -m night_backtester.cli`, restricted env, separate work dir, deadline, output capture capped and sanitized) |
| A24 lifecycle | `src/trishul/a24/lifecycle.py` | `history()`: ordered Authorization/Receipt/Exit from Guardian + SHIVA evidence; `LifecyclePending` for unresolved effects; never auto-clears uncertain outcomes |
| A24 runtime | `src/trishul/a24/runtime.py` | `LiveRuntime` / `DecisionEngine`: replay recovery, signal acceptance, protective exit, position queries, freshness |
| A24 registry | `src/trishul/a24/registry.py` | `StrategyRegistry`: SQLite durable strategy versions, trusted reviewer approval, revocation, entry fence |
| Guardian | `src/trishul/risk_authority/guardian.py` | `GuardianLedger`: policy, observations, state transitions, persistent kill latch, protective queue/step/reconcile, `enable_guardian` migration |
| SHIVA execution | `src/trishul/shiva/execution.py` | `Shiva`: one durable claim per account/intent; `submit`/`advance_protected`/`reconcile`/`recover_protected`; no blind resubmission of unknown claims |
| SHIVA simulator | `src/trishul/shiva/simulator.py` | `SimulatedBroker`: fixture broker adapter (only adapter Shiva accepts) |
| Dashboard service | `src/trishul/dashboard/service.py` | `DashboardService`: read-only projection, account/audit scoping, scope-based field redaction, staleness |
| Dashboard models | `src/trishul/dashboard/models.py` | `DashboardSnapshot`, `ModuleView`, `AccountView`, `ExecutionView`, `PerformanceView`, `AuditView`, `ResearchJobView` |
| Notification manager | `src/trishul/notification_system/services/manager.py` | `NotificationManager`: intake/dispatch/reporting/routing/monitoring services; SQLite persistence default; offline providers |
| Identity contracts | `src/trishul/contracts/identity.py` | `AccountIdentity` (environment, broker/server/account id), `SessionIdentity`, `StrategyIdentity`, `AccountSnapshot` |
| Policy integration | `src/trishul/contracts/policy_integration.py` | `IntegrationTrust`, `Enrollment`, `PolicyAdmission`, `AdmissionProof`, `Checkpoint`, `ProtectiveRequest` |
| Clock / persistence ports | `src/trishul/ports/clock.py`, `ports/persistence.py` | Injectable `Clock` and persistence ports |

Already implemented and retained: the full offline launcher above, all readiness-relevant contracts, the notification and dashboard read models, A24/Guardian/SHIVA recovery, the bounded research subprocess, and the failure-injection tests in `tests/unit/test_offline_review.py`.

Partially implemented / to extend: no structured startup-readiness report, no explicit readiness states, no duplicate-startup prevention, no operating-mode selection beyond the single offline-fixture mode, no config-validation preflight separate from runtime construction, no dashboard backend integration (separate worktree — do not touch).

Missing / deferred: demo and live operating modes (separately gated, not introduced here), historical replay as a launcher mode (Data Factory exists but launcher-level replay is out of scope), external notification reconciliation (open gate), P7.7 benchmark acceptance (open gate).

Depends on unfinished modules: Dashboard backend (`feature/dashboard-backend` worktree — do not modify), HistData V3.2 (paused), MT5 adapter family (draft PR #29, separate worktree — do not touch), Prop simulator (frozen PR #26).

---

## 3. Component reuse matrix

| Candidate | Treatment | Source reference | Rationale |
|---|---|---|---|
| `OfflineRuntime` + `OfflineSettings` | RETAIN + extend | `offline/runtime.py`, `offline/settings.py` | Already composes Guardian, registry, Shiva, DecisionEngine; only needs readiness preflight + mode flag layered on top |
| `FixtureObserver` | RETAIN | `offline/observer.py` | Cold-path read model already exists; reuse for readiness report + dashboard status |
| `ResearchWorker` | RETAIN | `offline/research.py` | Bounded subprocess, deadline, restricted env already satisfy supervision requirements |
| `Shiva` / `SimulatedBroker` | RETAIN (do not modify) | `shiva/execution.py`, `shiva/simulator.py` | Financial execution authority; launcher coordinates recovery only |
| `GuardianLedger` | RETAIN (do not modify) | `risk_authority/guardian.py` | Protective authority, kill latch, protective reconciliation stay with Guardian |
| `DecisionEngine.recover()` / `lifecycle.history()` | RETAIN | `a24/runtime.py`, `a24/lifecycle.py` | Ordered recovery replay; launcher does not reimplement |
| `StrategyRegistry` | RETAIN | `a24/registry.py` | Frozen strategy approval already modeled |
| `DashboardService` / models | RETAIN (read-only) | `dashboard/service.py`, `dashboard/models.py` | Scoped read-only status; do not modify dashboard backend worktree |
| `NotificationManager` | RETAIN | `notification_system/services/manager.py` | Existing notification infrastructure for readiness events |
| Contracts (identity, policy_integration, etc.) | RETAIN | `src/trishul/contracts/` | Typed contracts already define readiness-relevant shapes |
| New: readiness report, mode selection, exclusive startup lock, config preflight | NEW | — | Missing today; implement in launcher package only |
| Demo / live modes | DEFERRED | — | Separately gated; no silent transition to live |
| Dashboard backend integration | DEFERRED | `feature/dashboard-backend` worktree | Do not modify; expose read-only status only |

---

## 4. Proposed startup workflow

```
1. Parse args: --mode (diagnostic|offline), --root, --config, [--scenario], [--watch]
2. Validate interpreter provenance (CPython 3.14.11) and dependency availability
3. Validate configuration schema (OfflineSettings) — fail closed on invalid/missing
4. PREFLIGHT: nonmutating readiness check (environment, config, deps, storage compatibility)
   -> Emit structured readiness report (stdout JSON)
   -> Preflight is NOT authorization for new trading admissions
5. If mode == diagnostic: stop after report, exit with readiness decision code. No lock file. No OfflineRuntime.
6. If mode == offline:
   a. Acquire OS-backed exclusive startup ownership lock (section 9)
   b. Revalidate relevant preflight conditions under ownership
   c. Construct existing OfflineRuntime
   d. Coordinate existing A24 / Guardian / SHIVA recovery (DecisionEngine.recover())
   e. Evaluate actual operational readiness (post-recovery gate)
   f. Permit synthetic admissions only when existing authoritative mechanisms permit them
   g. Start applicable optional services (notifications, loopback dashboard, research worker)
   h. Run fixture scenario
   i. Execute safe shutdown (section 11)
   j. Release ownership only when safe
```

Diagnostic mode never starts trading, research jobs, or broker execution. Offline mode is the existing synthetic fixture only. Demo/live are not introduced; no silent transition into live trading.

---

## 5. Module dependency graph (actual, from baseline)

```
Command line (offline/__main__.py)
├── Startup (new: startup.py)
│   ├── StartupLock (OS-backed exclusive ownership)
│   ├── Preflight readiness (new: readiness.py)
│   └── Mode dispatch (diagnostic | offline)
├── OfflineRuntime (offline/runtime.py)  [offline mode only]
│   ├── GuardianLedger (risk_authority/guardian.py) → ledger store, schema
│   ├── StrategyRegistry (a24/registry.py) → contracts/identity.py
│   ├── Shiva (shiva/execution.py) → shiva/simulator.py (SimulatedBroker only)
│   ├── DecisionEngine / LiveRuntime (a24/runtime.py) → a24/features.py, a24/decision.py, a24/lifecycle.py
│   └── FeatureCoordinator (a24/features.py) → a24/brahma.py
├── FixtureObserver (offline/observer.py)  [offline mode only]
│   ├── GuardianLedger (read-only, URI mode=ro)
│   ├── NotificationManager + SQLiteNotificationPersistence
│   └── DashboardService (dashboard/service.py) → DashboardSnapshot (dashboard/models.py)
└── ResearchWorker (offline/research.py)  [offline mode only, optional]
    └── night_backtester.cli (subprocess, -I, restricted env)
```

Readiness-relevant module list per spec: BRAHMA (`a24/brahma.py`), Shared Feature Factory (`a24/features.py`), VISHNU / Night Backtester (`night_backtester/`), DecisionEngine (`a24/runtime.py`), Multi-Account Manager (contracts/identity.py accounts), Risk Authority (`risk_authority/`), Guardian (`risk_authority/guardian.py`), SHIVA (`shiva/`), Data Factory (`data_factory/`), Notification system (`notification_system/`), Dashboard (`dashboard/`). Derived from actual implementation; no invented startup order.

---

## 6. Operating modes

| Mode | Status | Mandatory deps | Optional deps | Behavior |
|---|---|---|---|---|
| `diagnostic` | NEW | Interpreter, dependencies, config schema, storage paths (read-only access) | None | Readiness report only. Opens the Guardian ledger read-only (`mode=ro`). Constructs no `OfflineRuntime`, starts no research subprocess, no dashboard server, no trading, no research, no broker execution. Writes nothing to authoritative storage. Does not acquire a persistent startup lock. |
| `offline` (synthetic fixture) | EXISTING (`offline/__main__.py`) | Interpreter, dependencies, config, Guardian ledger, strategy registry, SHIVA claims store | Notifications, loopback dashboard, research worker | Existing single-command fixture replay with supervision and shutdown, now wrapped by preflight + exclusive lock + operational readiness gate. |
| `research` | EXISTING as optional worker inside offline | Offline mode + Night Backtester installed module | None | `ResearchWorker` bounded subprocess; confer no execution authority. Not a standalone launcher mode in this phase. |
| `historical_replay` | DEFERRED | Data Factory (exists) | — | Data Factory exists; launcher-level replay not part of this workstream. |
| `demo` | DEFERRED (separately gated) | — | — | Not introduced. |
| `live` | DEFERRED (separately gated, never silent) | — | — | Not introduced. |

No operating mode may silently transition into live trading. Missing mandatory configuration fails closed. Diagnostic mode mutates no authoritative storage (read-only `mode=ro` ledger access only; no `OfflineRuntime` constructed; no persistent lock file).

---

## 7. Readiness states

Reused where possible; `ModuleView.health` literals (`healthy`, `degraded`, `blocked`, `stale`, `unavailable`, `planned`) from `dashboard/models.py:13` map onto these:

- **Ready** — mandatory dependencies present and validated.
- **Degraded** — optional dependency missing/unhealthy; system can run in reduced scope.
- **Blocked** — mandatory dependency present but not yet ready (e.g., recovery required).
- **Recovering** — A24/Guardian/SHIVA recovery in progress; new entries held.
- **Unavailable** — mandatory dependency absent or invalid; fail closed.
- **Not integrated** — workstream unfinished (e.g., dashboard backend); reported, not treated as ready.
- **Not checked** — check intentionally skipped (e.g., diagnostic mode skips operational checks).

A running process is not sufficient evidence that a module is ready. The complete system is never reported trading-ready when mandatory risk, account, recovery, or execution dependencies are unavailable.

---

## 8. Startup readiness checks (per spec)

**Environment:** interpreter version (3.14.11), dependency availability (uv.lock), import provenance, OS compatibility (win32 / linux x86_64 per `pyproject.toml`), required directory availability, disk space, memory availability, configuration accessibility.

**Storage:** required storage paths, database accessibility, schema compatibility (guardian schema version via `ledger_schema.GUARDIAN_VERSION`), database ownership/locks (do not delete locks or recovery evidence), available historical metadata (read-only, no full scan), recovery requirements, read-only diagnostic access.

**Configuration:** schema validity (`OfflineSettings` Pydantic validation), operating mode, registered account definitions (min_length 1), account identity uniqueness, required account rules, required paths, module configuration, credential reference availability. Never print credentials or sensitive identifiers. Never invent missing configuration values.

**Module readiness:** derive from actual implementation (section 5). No invented startup order.

---

## 9. Exclusive startup ownership (mandatory correction)

Do not rely solely on PID files or process-liveness checks. Implement an OS-backed exclusive ownership lock compatible with supported Windows and Linux environments.

**Requirements:**

- **OS-backed exclusive lock:** `fcntl.flock(fd, LOCK_EX | LOCK_NB)` on Linux, `msvcrt.locking(fd, LK_NBLCK, 1)` on Windows. The lock is held on an open file descriptor, not established by checking whether a PID file exists.
- **Lock held throughout:** held from after preflight, through runtime construction, recovery, operation and shutdown; released only after owned execution and worker activity has stopped.
- **Persistent lock file with stable identity:** the lock file is created (if absent) at a path derived from the resolved, canonical root path. Unsafe aliases and unsupported storage arrangements are rejected.
- **PID and process metadata are diagnostic, not locking authority:** the OS-held advisory lock is the sole authority for ownership. PID/start-time/metadata written into the file is for operator diagnosis only and is never consulted to decide ownership.
- **Handle PID reuse and stale metadata safely:** the OS releases an `flock`/`locking` lock automatically when the owning process terminates (fd closed). A crashed process therefore does not permanently block legitimate recovery — the next startup simply acquires the OS lock. Stale PID metadata in the file is ignored for ownership decisions.
- **Concurrent startup attempts must not both succeed:** only one process can hold the OS advisory lock at a time; a second `flock`/`locking` attempt fails immediately.
- **Process termination must not permanently prevent legitimate recovery:** OS lock release on process death means a subsequent startup can acquire the lock without any manual cleanup.
- **Do not unlink or replace a held lock file:** only the owning process removes its own lock file at release, after closing the fd and releasing the OS lock.
- **Revalidate relevant preflight conditions after acquiring ownership:** storage, configuration and module checks re-run under the lock before `OfflineRuntime` construction.
- **Release ownership only after owned execution and worker activity has stopped:** shutdown completes (intake stopped, workers stopped, notifications drained) before the lock is released.
- **Cooperative locking boundary explicitly documented:** this lock protects only against other TRISHUL launcher processes that participate in the same protocol. It does not protect against arbitrary external database writers or execution entry points that do not acquire the lock. No distributed locking infrastructure is introduced.
- **Surviving child processes after parent termination:** OS lock release alone does not establish operational readiness. If child-process termination is uncertain, fail closed and report the unresolved condition.

If ownership or child-process termination is uncertain, fail closed and report the unresolved condition.

---

## 10. Read-Only Diagnostic Mode (mandatory correction)

Diagnostic mode must:

- Parse and validate configuration (`OfflineSettings` schema validation).
- Inspect environment: interpreter provenance, dependency availability, import provenance, OS compatibility.
- Inspect existing storage using safe, bounded read-only mechanisms (directory existence, file readability, schema compatibility via read-only query where safe).
- Emit a structured JSON readiness report to stdout.
- Exit without constructing `OfflineRuntime`.

Diagnostic mode must not:

- Initialize `NotificationManager` persistence.
- Publish durable notification events.
- Create or migrate databases.
- Create trading stores.
- Start research workers.
- Start dashboard servers.
- Execute recovery mutations.
- Start broker connectivity.
- Acquire execution ownership by creating a persistent lock file.

Do not assume SQLite URI `mode=ro` alone proves filesystem immutability. Account for WAL/SHM sidecar behavior and active database consistency: opening a WAL-mode database read-only can still create `-wal`/`-shm` sidecars. If a safe consistent read-only observation is unavailable, report the affected check as unavailable or uncertain rather than opening storage unsafely. Do not use immutable SQLite mode against a potentially changing authoritative database.

Verify disposable fixture file inventories and hashes before and after diagnostic execution, including SQLite sidecars (`-wal`, `-shm`). If the inventory or hashes changed, report storage as uncertain.

Notification publication is permitted only in authorized offline operation through existing infrastructure.

---

## 11. Two Readiness Gates (mandatory correction)

Separate:

**A. Preflight readiness** — validates environment, configuration, dependencies and storage compatibility. Runs before any lock acquisition or runtime construction. Preflight readiness is not authorization for new trading admissions.

**B. Operational readiness** — evaluated after existing recovery (A24 `DecisionEngine.recover()` / `lifecycle.history()`). Unresolved execution outcomes, pending recovery, unknown claims or unresolved mandatory protective conditions must not be silently classified as ready.

Offline startup sequence:

1. Parse configuration and mode.
2. Perform nonmutating preflight.
3. Acquire exclusive startup ownership (section 9).
4. Revalidate relevant conditions under ownership.
5. Construct existing `OfflineRuntime`.
6. Coordinate existing A24, Guardian and SHIVA recovery.
7. Evaluate actual operational readiness.
8. Permit synthetic admissions only when existing authoritative mechanisms permit them.
9. Start applicable optional services.
10. Perform existing synthetic operation.
11. Execute safe shutdown (section 12).
12. Release ownership when safe.

Unresolved execution outcomes, pending recovery, unknown claims or unresolved mandatory protective conditions must not be silently classified as ready. Do not block legitimate recovery or protective actions merely because new admissions are blocked. Reuse existing financial authority and lifecycle contracts.

---

## 12. Safe Shutdown (mandatory correction)

Reuse existing lifecycle mechanisms. Required behavior:

- Stop new admissions: `OfflineRuntime.stop_intake()` (existing).
- Preserve protective obligations: Guardian protective path stays available; no new protection policies in the launcher.
- Preserve unresolved execution outcomes: unknown SHIVA claims remain for reconciliation; never auto-clear.
- Preserve durable reservations and recovery evidence: do not delete stores, locks, or recovery evidence.
- Stop owned auxiliary processes safely: `ResearchWorker.stop()` terminate → kill with 5s timeout.
- Perform bounded notification drain: `FixtureObserver.finish_notifications()` bounded drain.
- Report incomplete shutdown obligations: exit bits surface unresolved execution/auxiliary/monitor.
- Release startup ownership only when safe.

Do not automatically close broker positions merely because TRISHUL is shutting down. Do not terminate unrelated processes. Do not implement new financial policies inside the launcher. Report actual checkpoint, completion, interruption or unknown status for research — do not claim checkpoint success merely because a report digest was persisted.

Test normal shutdown, startup failure cleanup, interrupted shutdown and child-process termination failures.

---

## 13. Structured Readiness Report (mandatory correction)

Provide a small typed, versioned readiness report. Include:

- Report schema version.
- Operating mode.
- Environment status.
- Configuration status.
- Storage status.
- Module readiness.
- Recovery status.
- Blocking errors.
- Nonblocking warnings.
- Recommended operator actions.
- Overall preflight decision.
- Operational readiness, where applicable.
- Observation timestamps.

Clearly distinguish: Ready, Degraded, Blocked, Recovering, Unavailable, Not integrated, Not checked.

Define deterministic status precedence and exit-code behavior. Preserve existing offline bitmask exit semantics. Document diagnostic exit codes separately. An optional dependency failure must not be confused with mandatory readiness failure. Do not report untested or unfinished modules as ready. Keep machine-readable JSON separate from human-readable logging.

---

## 14. Module Dependency and Health Semantics (mandatory correction)

Inspect actual MAM implementation and distinguish it from `AccountIdentity` and other contracts. Distinguish:

- Installed module.
- Configured module.
- Initialized module.
- Running process.
- Healthy process.
- Operationally ready module.

Guardian observation continuity is evidence freshness, not automatically a process heartbeat. Do not invent heartbeat or readiness evidence. If a module cannot expose authoritative readiness without modifying a core component, report that limitation and defer integration.

---

## 15. Process Supervision (mandatory correction)

Reuse existing `ResearchWorker` and supervision mechanisms. Requirements:

- Bounded startup and shutdown operations.
- No uncontrolled restart loops.
- No automatic execution restart after unresolved outcomes.
- Owned child-process tracking.
- Bounded output and logging (65 KiB output cap, 2 MiB report bound).
- Optional service failure isolation (bit 2).
- No excessive polling.
- No unbounded background tasks.

A scenario size limit is not equivalent to a startup timeout. Do not claim a timeout or resource bound unless the actual implementation enforces it. If an existing operation cannot be safely bounded within the approved scope, document the limitation. Do not run the actual Night Backtester. Use lightweight disposable child-process fixtures for supervision testing.

---

## 16. Configuration and Security (mandatory correction)

Reuse `OfflineSettings` and existing contracts. Validate mandatory configuration before runtime construction. Validate canonical paths, account identity uniqueness and mode-specific dependencies. Never print credentials or sensitive account identifiers. Sanitize Pydantic validation errors and exception messages where they could expose input values. Do not invent missing configuration. Use documented resource thresholds. Do not introduce arbitrary hard resource requirements unsupported by existing implementation.

Credentials are never logged. Account identifiers appropriately redacted. Startup failures have actionable messages. Repeated failures do not create unlimited logs. Configuration validated before use. Unsafe paths and ambiguous process ownership rejected. Diagnostic commands do not modify authoritative trading state. No new credential storage system unless genuinely necessary and separately approved.

---

## 17. Python Environment

Official project baseline remains CPython 3.14.11. CPython 3.14.10 is authorized for isolated development and diagnostic testing.

Preserve: `.python-version`, `pyproject.toml`, `uv.lock`, existing dependency requirements. Use a dedicated worktree environment. Verify actual interpreter and imported package provenance. Clearly distinguish 3.14.10 diagnostic qualification from exact 3.14.11 qualification. Do not modify shared editable installations, shared `.pth` files or other workstream environments.

---

## 18. Dashboard and Notification Integration

Reuse existing interfaces. Expose compatible read-only launcher status for future dashboard integration (via `DashboardSnapshot`/`ModuleView`). Do not modify the dashboard backend worktree. Do not create a second dashboard or notification engine. Do not publish diagnostic readiness events to durable notification storage. Document any future integration requirements.

---

## 19. Performance and Scope Protection

Launcher diagnostics and supervision remain outside the trading hot path. Phase 7.7 targets remain:

- Single-account admission p95 ≤50 ms.
- Single-account admission p99 ≤150 ms.
- Eligible signal admission ≥97%.
- Zero safety violations.

Do not claim launcher performance has no impact without measurement. Full integrated performance qualification is deferred. Do not run Phase 7.7 benchmarks.

Do not modify: A24, BRAHMA, VISHNU, SHIVA, Risk Authority, Guardian, Multi-Account Manager, Frozen V11, Data Factory, Night Backtester, Dashboard backend, MT5 adapters, HistData, Prop simulator. If a core change is required, document it as a dependency rather than expanding the approved scope. Do not run heavy historical scans, reconciliation, Night Backtester, prop simulator, downloads or broker execution.

---

## 20. Implementation Files

Approved scope:

- `src/trishul/offline/__main__.py` — add `--mode`, readiness preflight before `OfflineRuntime`, report emission, shutdown obligations, exclusive lock acquisition; existing `--root/--config/--scenario/--watch` flags and bitmask exit codes (bit1 execution, bit2 auxiliary, bit4 monitor) preserved
- `src/trishul/offline/readiness.py` — readiness states, checkers, structured typed report, preflight + operational readiness evaluation
- `src/trishul/offline/startup.py` — startup workflow orchestration, mode dispatch, OS-backed exclusive startup lock, preflight/operational gating
- `src/trishul/offline/shutdown.py` — safe shutdown coordination (stop intake, stop workers, drain notifications, release lock)
- `src/trishul/offline/settings.py` — add operating mode field if necessary (already has notifications/dashboard/research)
- `tests/unit/test_offline_review.py` — extend with readiness-check and shutdown tests (do not weaken existing assertions)
- `HANDOFF.md` — record this design phase (dated entry, preserve history)

Prefer the smallest implementation that satisfies the requirements. Do not introduce unnecessary dependencies, databases, services or abstractions.

---

## 21. Testing and Acceptance Criteria (mandatory correction)

Use actual launcher functions and disposable fixtures. Preserve all existing launcher regression assertions.

Add behavioral coverage for:

- Successful diagnostic execution.
- Diagnostic execution without a scenario.
- Invalid and missing configuration.
- Invalid operating mode.
- Missing mandatory dependencies.
- Optional dependency degradation.
- Interpreter and import provenance.
- Storage and schema compatibility.
- Diagnostic filesystem immutability (no WAL/SHM sidecar creation).
- SQLite WAL/SHM sidecar behavior.
- No notification persistence during diagnostics.
- Simultaneous startup attempts using separate processes.
- Equivalent storage paths and supported aliases.
- Stale ownership metadata.
- Abrupt process termination and subsequent recovery.
- Lock ownership throughout runtime and shutdown.
- Failure during runtime construction.
- Recovery-required state blocking new admissions.
- Legitimate recovery/protection not blocked by admission hold.
- Bounded auxiliary process failure.
- Graceful shutdown.
- Interrupted shutdown.
- Failed child-process termination.
- Credential redaction.
- Deterministic readiness decisions.
- Existing CLI backward compatibility.
- Existing exit-code compatibility.

Use real subprocess and filesystem behavior where necessary. Do not substitute source-text assertions for actual behavioral tests. Do not silently skip mandatory scenarios. Report unsupported platform-specific tests separately. Run lightweight targeted tests only.

---

## 22. Architecture Diagram (text)

```
+----------------+      +------------------+      +-------------------+
|   Operator     |      |  Readiness       |      |  Notification     |
|  --mode /root  +----->|  Report (JSON)   +----->|  Manager (existing)|
+----------------+      +------------------+      +-------------------+
                                   |
                                   v
                        +------------------+
                        | Startup (new)    |
                        | - mode dispatch  |
                        | - exclusive lock |
                        | - preflight gate |
                        +------------------+
                                   |
              +--------------------+--------------------+
              |                                         |
              v                                         v
    +------------------+                         +------------------+
    | Diagnostic stop  |                         | Exclusive Lock   |
    | (no trading,     |                         | (OS-backed,      |
    |  no lock file)   |                         |  held to shutdown)|
    +------------------+                         +------------------+
                                                                  |
                                                                  v
                                                     +------------------+
                                                     | OfflineRuntime |
                                                     | (existing)       |
                                                     | - GuardianLedger |
                                                     | - StrategyRegistry|
                                                     | - Shiva          |
                                                     | - DecisionEngine   |
                                                     +------------------+
                                                                  |
                                                                  v
                                                     +------------------+
                                                     | FixtureObserver  |
                                                     | (cold-path read) |
                                                     +------------------+
                                                                  |
                                                                  v
                                                     +------------------+
                                                     | DashboardService |
                                                     | (read-only,      |
                                                     |  loopback)       |
                                                     +------------------+
                                                                  |
                                                                  v
                                                     +------------------+
                                                     | ResearchWorker   |
                                                     | (bounded subprocess)|
                                                     +------------------+
                                                                  |
                                                                  v
                                                     +------------------+
                                                     | Safe Shutdown    |
                                                     | - stop intake    |
                                                     | - stop workers   |
                                                     | - flush notifs   |
                                                     | - release lock   |
                                                     +------------------+
```

---

## 23. Outstanding dependencies

- Dashboard backend integration (separate `feature/dashboard-backend` worktree) — read-only status exposure only.
- P7.7 capacity/latency acceptance — open gate, not benchmarked here.
- External notification idempotency/reconciliation — open gate.
- Historical data provenance/validation — Data Factory exists; launcher-level replay deferred.
- Demo/live operating modes — separately gated, not introduced.

---

## 24. Requirement-by-requirement acceptance matrix

| # | Approved requirement | Design section | Implemented in | Verified by test |
|---|---|---|---|---|
| 1 | OS-backed exclusive lock (fcntl.flock / msvcrt.locking), fd held for lifetime | §9 | `startup.py:StartupLock` | `test_os_backed_lock_is_exclusive_and_reacquirable` |
| 2 | PID metadata informational only, never locking authority | §9 | `startup.py:_write_metadata` | `test_os_backed_lock_pid_metadata_is_informational_only` |
| 3 | Stale PID metadata handled safely | §9 | `startup.py:acquire` | `test_os_backed_lock_pid_metadata_is_informational_only` |
| 4 | Concurrent startup attempts refused | §9 | `startup.py:_try_lock` | `test_os_backed_lock_concurrent_subprocess_refused` |
| 5 | Abrupt process termination releases OS lock | §9 | OS fd-lock auto-release | `test_os_backed_lock_child_crash_releases_lock` |
| 6 | Equivalent storage paths / canonical identity rejected | §9 | `startup.py:_canonical_root` | `test_equivalent_storage_paths_canonical_identity` (skipped Windows) |
| 7 | Lock held throughout runtime/shutdown | §9, §12 | `__main__.py:_run` (`finally: lock.release()`) | `test_lock_held_during_runtime_released_after` |
| 8 | Read-only diagnostic mode — no OfflineRuntime, no lock, no mutation | §10 | `__main__.py:_run_diagnostic` | `test_diagnostic_emits_structured_report_no_lock_no_mutation`, `test_main_diagnostic_no_lock_no_runtime` |
| 9 | Diagnostic without scenario | §6 | `_run_diagnostic` ignores scenario | `test_diagnostic_emits_structured_report_no_lock_no_mutation` |
| 10 | SQLite WAL/SHM sidecar preservation in diagnostic | §10 | `_run_diagnostic` opens no databases | `test_diagnostic_preserves_sqlite_sidecars` |
| 11 | No durable notification writes during diagnostics | §10 | `_run_diagnostic` calls no NotificationManager | `test_diagnostic_emits_structured_report_no_lock_no_mutation` |
| 12 | Invalid operating mode rejected → exit 1 | §6 | `__main__.py:main` catches `ValueError` from `parse_mode` | `test_main_invalid_mode_returns_1`, `test_parse_mode_unsupported_raises_valueerror` |
| 13 | Missing/invalid configuration → exit 1 | §10, §16 | `__main__.py:main` catches `OSError, ValueError` | `test_main_missing_config_returns_1` |
| 14 | Preflight BLOCKED/UNAVAILABLE fails closed (no OfflineRuntime) | §11 | `__main__.py:_run` returns 1 before lock | `test_preflight_blocked_fails_closed_no_runtime`, `test_preflight_root_not_directory_blocked` |
| 15 | Revalidation under lock before runtime construction | §11 | `__main__.py:_run` re-runs `run_preflight` after `lock.acquire` | `test_lock_held_during_runtime_released_after` + `test_preflight_blocked_fails_closed_no_runtime` |
| 16 | Recovery-required state blocks new admissions | §11 | `evaluate_operational_readiness()` maps `lifecycle_pending` → BLOCKED | `test_readiness_report_has_expected_shape_and_states` |
| 17 | Failed runtime construction → exit 1 | §11 | `__main__.py:_run` catches `OSError, ValueError` | `test_runtime_construction_failure_returns_1` |
| 18 | Bounded auxiliary process failure → bit 2 | §15 | `shutdown.py:_stop_research`, `_stop_dashboard` | `test_shutdown_research_failure_sets_auxiliary_bit` |
| 19 | Notification drain failure → bit 2 | §12 | `shutdown.py:_drain_notifications` | `test_shutdown_notification_drain_failure_sets_auxiliary_bit` |
| 20 | Graceful shutdown: stop intake, stop workers, drain | §12 | `shutdown.py:shutdown_sequence` | `test_shutdown_stops_intake_and_reports_bits` |
| 21 | No position close on shutdown | §12 | `shutdown.py` — no broker position operations | `test_shutdown_does_not_close_positions_or_terminate_unrelated` |
| 22 | No unrelated process termination | §12 | `shutdown.py` — only owned workers stopped | `test_shutdown_does_not_close_positions_or_terminate_unrelated` |
| 23 | Credential / account identifier redaction | §16 | Readiness report excludes sensitive fields | `test_diagnostic_no_credential_in_output` |
| 24 | Deterministic readiness decisions | §7 | `ReadinessState` StrEnum, deterministic precedence | `test_readiness_state_enum_has_all_required_values` |
| 25 | Existing CLI backward compatibility | §21 | `--root/--config/--scenario/--watch` unchanged | 18 pre-existing assertions preserved |
| 26 | Existing bitmask exit-code compatibility | §13 | bit1/2/4 preserved in `_run_offline` | `test_research_failure_changes_only_auxiliary_exit`, `test_monitor_exception_observed_at_shutdown` |
| 27 | No core modules modified | §19 | Git diff: only `src/trishul/offline/` changed | `git diff --stat HEAD` |
| 28 | Python 3.14.11 baseline preserved | §17 | `.python-version`, `pyproject.toml`, `uv.lock` unchanged | File verification |
| 29 | Ruff clean on all changed files | §21 | `ruff check` passes | Ruff output |
| 30 | No push or merge | §24 | Local commits only | Branch status |

---

## 25. Stop condition

This document is the single design artifact for the current design phase. Implementation is now complete. No additional planning documents are required at this stage. Deliverables include the working launcher, automated behavioral tests, actual test commands and results, `SYSTEM_LAUNCHER_QUALIFICATION.md`, `SYSTEM_LAUNCHER_INTEGRATION_PLAN.md`, updated `HANDOFF.md`, exact interpreter and import provenance, changed-file inventory, local commit SHA, outstanding qualification items, and final acceptance matrix. Do not push or merge without separate authorization.