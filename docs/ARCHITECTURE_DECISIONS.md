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

Source: docs/migration/10_open_architecture_decisions.md. Additional proposed decisions: Python/Pydantic/FastAPI, Parquet/DuckDB, initial package layout, exact ten-gate taxonomy, roadmap phase ordering. Ratify or revise before dependent work. No unapproved ADR may silently become production policy.


## Owner authorization — 2026-12-11

A01–A10 architecture directions approved. Phase 0 documentation gate accepted for limited Phase 1 offline foundation. Owner authorizes Python 3.12, src layout, uv, setuptools, pytest, Ruff, mypy, Windows/Linux CI and required foundation dependency installation. Exact compatible versions to be pinned and documented. No source ports until rights verified; synthetic fixtures only. Detailed risk policies, runtime evidence, storage selection, platform topology and deployment remain gated. No broker connections or orders. Phase 2 requires separate approval.
