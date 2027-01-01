# DASHBOARD_BACKEND_INTEGRATION_PLAN.md

TRISHUL V2 — Dashboard Backend Integration Plan
Branch: `feature/dashboard-backend`
Base: verified stable origin/main at `eb60f493d304a03419e8dfd3364adc8162a50f59`
Date: 2026-12-25

---

## 1. Purpose

Document the eventual integration points between the dashboard backend and upstream TRISHUL modules. The dashboard is implemented as a read-only observer on verified stable baseline `eb60f493`. All upstream modules currently report `unavailable` (no live integration). This plan defines the compatible read interfaces that will allow each module to be swapped in when its contract is stable.

No changes are made to BRAHMA, VISHNU, SHIVA, Risk Authority, Guardian, MAM, A24 runtime, shared financial contracts, Frozen V11, MT5 adapter worktree, Phase 7.7 worktree, or HistData repair workstream.

## 2. Integration contract: `SnapshotSource`

Every upstream module integrates through the existing `SnapshotSource` protocol (`src/trishul/dashboard/service.py`):

```python
class SnapshotSource(Protocol):
    """Cold-path adapter: returns a bounded immutable read model, never mutations."""

    def read_snapshot(self, at: datetime) -> DashboardSnapshot: ...
```

Each module source:
- Returns a `DashboardSnapshot` fragment containing only its owned fields.
- Reports `unavailable` (provenance `unavailable`) when no authoritative evidence exists.
- Never mutates trading state.
- Never blocks the trading hot path.

## 3. Per-module integration points

| Module | Dashboard source | Upstream contract | Integration trigger | Status |
|---|---|---|---|---|
| BRAHMA | `brahma_source.py` | `market.InstrumentSpec`, `market.Quote`, `market.MarketEvent` | Feed adapter exposes `read_snapshot(at)` | Unavailable — no feed connected |
| VISHNU | `vishnu_source.py` | Strategy registry, screening results, validation status | Strategy contracts expose read port | Unavailable — research branch unfinished |
| SHIVA | `shiva_source.py` | `execution.ExecutionReport`, `execution.OrderIntent` | Execution reports expose read port | Unavailable — no SHIVA integration |
| Multi-Account Manager | `mam_source.py` | `accounts.AccountProfile`, `identity.AccountSnapshot`, `identity.SessionIdentity` | Account registry exposes read port | Unavailable — no MAM adapter |
| Risk Authority | `risk_source.py` | `policy_integration.Checkpoint`, `risk.RiskRequest`, `firm.FirmRule` | Risk calculations expose read port | Unavailable — no live risk integration |
| Guardian | `guardian_source.py` | `guardian.GuardianProtection`, `guardian.GuardianReceipt`, `decision.GuardianState` | Guardian state exposes read port | Unavailable — no Guardian adapter |
| Data Factory | `data_factory_source.py` | Dataset metadata, partition coverage, ingestion reports | Metadata reports expose read port | Unavailable — archive repair unfinished |
| Night Backtester | `night_backtester_source.py` | `night_backtester.contracts.checkpoint.PipelineCheckpoint` | Checkpoint service exposes read port | Unavailable — no job integration |
| Notifications | `notifications_source.py` | `NotificationPersistencePort`, `NotificationMonitoringPort` | Durable store exposes read port | Unavailable — no store connected |

## 4. Field ownership during integration

When a real module adapter is connected, `CompositeSnapshotSource` enforces field ownership:

| Field group | Owning module | Enforced by |
|---|---|---|
| Account identity, currency, balance, equity, available_margin, trading_restricted, occupancy_available | Multi-Account Manager | `CompositeSnapshotSource` |
| Drawdowns, risk_state, exposure_risk | Risk Authority | `CompositeSnapshotSource` |
| guardian_mode | Guardian | `CompositeSnapshotSource` |
| Execution evidence | SHIVA | `CompositeSnapshotSource` |
| Strategies | VISHNU | `CompositeSnapshotSource` |
| Research jobs | Night Backtester | `CompositeSnapshotSource` |
| Coverage | Data Factory | `CompositeSnapshotSource` |
| Notifications | Notifications system | `CompositeSnapshotSource` |

A source never overwrites a field owned by another module. Account identities and session evidence are validated for consistency; cross-account or stale-session evidence is rejected.

## 5. Integration sequence (future)

1. Upstream module stabilizes its read contract (frozen pydantic models, read-only port).
2. Module dashboard source is updated to consume the real contract instead of returning `unavailable`.
3. `CompositeSnapshotSource` field ownership verified against real data.
4. Dashboard tests extended with real contract fixtures (still synthetic — no live trading).
5. Performance isolation re-validated against real module read latency.
6. Owner approval before any integration is promoted.

## 6. What is NOT integrated

- Phase 7.7 Candidate A canonical integration (unfinished; dashboard reports `unavailable`).
- HistData archive repair (unfinished; Data Factory reports `unavailable`).
- MT5 adapter family (unfinished; no MT5 connectivity in dashboard).
- PR #26 simulator review (unfinished; no simulator accounting in dashboard).
- Live broker connectivity (not authorized; execution reports remain `planned`/`unavailable`).

## 7. Backward compatibility

- `GET /api/v1/snapshot` contract preserved; existing clients unaffected.
- `DashboardService.view(principal, at)` signature unchanged.
- `Principal` scopes unchanged; `notifications` scope added to `Scope` literal and `ALL_SCOPES`.
- `DashboardSnapshot` fields additive only; no existing field removed or repurposed.

## 8. Rollback

All dashboard changes are additive (new source files, extended models/service/web). The existing dashboard package on `eb60f493` remains functional if the new sources are disconnected. Rolling back means removing `src/trishul/dashboard/sources/` and reverting `service.py`/`web.py`/`models.py` to baseline.
