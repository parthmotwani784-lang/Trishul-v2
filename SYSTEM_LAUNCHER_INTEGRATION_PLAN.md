# SYSTEM_LAUNCHER_INTEGRATION_PLAN.md — TRISHUL V2 System Launcher Integration Plan

**Branch:** `feature/system-launcher-readiness`
**Worktree:** `C:/Users/motwa/Downloads/TradingProjects/TRISHUL-V2-launcher`
**Baseline:** `eb60f493d304a03419e8dfd3364adc8162a50f59`
**Design:** `SYSTEM_LAUNCHER_DESIGN.md` (approved)

---

## Integration boundaries

The launcher workstream integrates only within the existing `src/trishul/offline/` package. It does not cross into any other workstream or core module.

| Boundary | Integration point | Direction | Status |
|---|---|---|---|
| `OfflineRuntime` | Constructed by launcher after preflight + lock; `stop_intake()` called during shutdown | Launcher → existing | Preserved, unchanged |
| `FixtureObserver` | Constructed by launcher; `start()`/`stop()`/`refresh()`/`finish_notifications()`/`notification_health()`/`read_snapshot()` called | Launcher → existing | Preserved, unchanged |
| `ResearchWorker` | Constructed optionally by launcher; `start()`/`stop()`/`view()` called | Launcher → existing | Preserved, unchanged |
| `DashboardService` / `make_server` | Optional loopback dashboard server started by launcher | Launcher → existing | Preserved, unchanged |
| `NotificationManager` | Via `FixtureObserver.notifications` path; no direct launcher interaction | Launcher → existing (indirect) | Preserved, unchanged |
| `A24` (`DecisionEngine.recover()`, `lifecycle.history()`) | Recovery orchestrated by `OfflineRuntime`, not directly by launcher | Existing → existing | Not touched |
| `Guardian` / `SHIVA` | Protective and execution authority retained; launcher coordinates recovery only | Existing → existing | Not touched |
| Dashboard backend | Read-only `DashboardSnapshot`/`ModuleView` status exposed for future integration | Launcher → future | Deferred (separate worktree — do not modify) |
| Notification system | Read-only status exposure; no diagnostic events published to durable storage | Launcher → existing | Preserved, unchanged |

---

## What the launcher does NOT integrate with (deferred)

| Item | Reason | Owner |
|---|---|---|
| Dashboard backend worktree | Separate independent workstream; do not modify | Dashboard backend team |
| HistData V3.2 | Temporarily paused pending Codex | HistData team |
| MT5 adapter family (draft PR #29) | Separate worktree; do not touch | MT5 team |
| Prop simulator (frozen PR #26) | Frozen pending review | Prop simulator team |
| Phase 7.7 benchmarks | Open gate; full integrated performance qualification deferred | Phase 7.7 team |
| Demo / live operating modes | Separately gated; not introduced in this phase | Owner authorization required |
| Historical replay | Data Factory exists; launcher-level replay out of scope | Owner authorization required |
| External notification reconciliation | Open gate | Owner authorization required |

---

## Future integration requirements (documented, not implemented)

1. **Dashboard backend readiness status:** Future work should expose launcher `ReadinessReport` fields via `ModuleView` for dashboard consumption. No changes to dashboard backend in this phase.
2. **Operational readiness gate wiring:** `evaluate_operational_readiness()` maps recovery outcomes to readiness states. Future work should wire this into `OfflineRuntime`'s recovery path so that unresolved outcomes block admissions.
3. **Persistent notification of readiness events:** Diagnostic mode explicitly does NOT publish to durable notification storage. Future offline-mode readiness events may use the existing `NotificationManager` if separately approved.
4. **CPython 3.14.11 exact-baseline qualification:** Current qualification used CPython 3.14.10 (authorized for isolated dev/diagnostic). Exact-baseline qualification on 3.14.11 remains outstanding.

---

## No changes to

- `a24/*`, `risk_authority/*`, `shiva/*`, `dashboard/*`, `notification_system/*`, `contracts/*`, `data_factory/*`, `night_backtester/*`
- Frozen V11 modules
- `.python-version`, `pyproject.toml`, `uv.lock`
- Other worktrees or shared environments

---

## Rollback plan

All changes are additive within `src/trishul/offline/`:
- `readiness.py`, `startup.py`, `shutdown.py` are new files (safe to remove)
- `__main__.py` changes are minimal (added `--mode`, preflight, lock, diagnostic path); the original `_run_offline` function and all existing CLI flags/exit codes are preserved
- `tests/unit/test_offline_review.py` additions are new tests; all 18 pre-existing assertions unchanged

Rollback = revert the branch commit(s); no core module migration or data migration is involved.
