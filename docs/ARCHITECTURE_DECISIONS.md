# Architecture decision register

Confirmed by prior owner direction: separate new V2 repository; preserve Trishul and ROLEX; modular monolith first with future deployable services; reuse existing modules where suitable. A01–A10 directions approved; detailed policies remain gated. Record date, owner, alternatives, evidence, consequences and status for each ADR under docs/adr/ before implementation relying on it.

| ID | Approved direction | Required evidence/approval |
|---|---|---|
| A01 | Transactional account/portfolio ledger, atomic reservations and fencing; SQLite candidate | Durability, contention, ambiguous ACK/restart tests; owner approves store |
| A02 | Account-affine terminal sessions, isolated workers | MT5 topology and credential isolation; demo scope approval |
| A03 | Versioned firm rule semantics | Verified program evidence, timezone/DST, fees/cash, thresholds and protective precedence |
| A04 | Fail-closed new risk, durable kill latch, separate protective exits | Stale cutoffs, disconnect, flatten/retry and reset policy approval |
| A05 | Authenticated scoped adapters, isolated research, explicit promotion | Threat model, secrets, roles, retention and deployment approval |
| A06 | Immutable strategy identity and locked chronological gates | Data windows, purge/embargo, thresholds, forward evidence and parity criteria |
| A07 | MT5-first demo; benchmark LEAN/Nautilus; NT8 deferred | Common fixtures, portable builds, platform access and owner scope |
| A08 | Immutable approved rules/artifacts and revocation | Signing/activation/rollback and retention approval |
| A09 | Bounded hot path, isolated cold path, measured SLOs | Reproducible baseline and owner-approved budgets |
| A10 | Brahma disabled for execution until calibrated | Labels, quality, freshness, retraining and decision policy |
| A24 | Brahma coordinates market data and rules; a dedicated runtime evaluates approved strategies using shared causal features | Supersedes A10's Brahma predictor allocation; authenticated feeds, reviewed contract migration, production isolation and existing safety gates remain open |

Source: docs/migration/10_open_architecture_decisions.md. Additional proposed decisions: Python/Pydantic/FastAPI, Parquet/DuckDB, initial package layout, exact ten-gate taxonomy, roadmap phase ordering. Ratify or revise before dependent work. No unapproved ADR may silently become production policy.


## Owner authorization — 2026-12-11

A01–A10 architecture directions approved. Phase 0 documentation gate accepted for limited Phase 1 offline foundation. Owner authorizes Python 3.12, src layout, uv, setuptools, pytest, Ruff, mypy, Windows/Linux CI and required foundation dependency installation. Exact compatible versions to be pinned and documented. No source ports until rights verified; synthetic fixtures only. Detailed risk policies, runtime evidence, storage selection, platform topology and deployment remain gated. No broker connections or orders. Phase 2 requires separate approval.


## 2026-12-14 owner approval
A11 remains proposed. A12–A23 approved as offline directions; see [decision record](adr/A12-A23-risk-state-redesign.md). Implementation acceptance, performance, production storage and Shiva remain gated.

| ID | Approved direction | Evidence / constraint |
|---|---|---|
| A12 | Single logical owner of risk mutations | deterministic ordering, durable atomic shared budget |
| A13 | Continuous incremental RAM state | rebuildable from committed evidence, no dropped significant observations |
| A14 | Lightweight internal objects, Pydantic boundaries | differential validation and immutable evidence parity |
| A15 | SQLite WAL FULL evaluation | compare DELETE EXTRA, crash/recovery and durability; no production selection |
| A16 | Short atomic transactions and explicit partial-wave semantics | per-account outcomes, no hidden partial commits |
| A17 | Independent account execution default | shared portfolio conservation, deterministic allocation; collective legacy path retained |
| A18 | Guardian priority and durable protection | bounded nonpreemptive groups, sustained starvation tests |
| A19 | Retain Decimal/Fraction | exact sizing and conversion; no lossy approximation |
| A20 | Isolated profiling and representative benchmarks | all outcomes, sustainable feed, memory and I/O |
| A21 | No additional paid infrastructure | existing host, locked tools; no new dependency without approval |
| A22 | Safety parity and recovery before promotion | persistent holds, unknown ACK, fences, oracle tests |
| A23 | Focused time-boxed redesign before separate offline Shiva decision | stop for review; existing pre-P8 gate remains until explicit owner revision |

## 2026-12-26 — Notification Delivery ND-ADR-001 v2

The owner selected Alternative 3: a bounded, terminable provider operation
boundary owned by the existing NotificationManager, dispatcher and SQLite
outbox. See [ND-ADR-001 v2](notifications/ND_ADR_001_v2_TERMINABLE_WORKER_DECISION.md)
for exact bindings, OS ownership, deadlines, credential/IPC boundaries,
quarantine and required qualification. This authorizes the specified offline
implementation; it does not close implementation, Linux runtime, operational
credential integration, durability or production gates. No additional manager,
dispatcher, scheduler, database, credential store or risk authority is approved.
Original v1 and audit evidence remain preserved. No blueprint or phase change.
