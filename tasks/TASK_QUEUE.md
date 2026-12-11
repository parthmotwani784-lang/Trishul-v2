# Task queue

Only CURRENT_TASK.md may authorize work. Governance and owner approval gates take precedence. Never auto-advance.

| ID | Task | State |
|---|---|---|
| P0.5 | Audit closure and proposed ADRs | ACCEPTED — documentation |
| P1 | Repository foundation | READY — authorized |
| P2 | Core contracts | BLOCKED: Phase 1 approval |
| P3–P16 | Remaining roadmap | BLOCKED: preceding gates |

See docs/ROADMAP.md for scope. Architect publishes next task after owner authorization.


## Owner authorization — 2026-12-11

A01–A10 architecture directions approved. Phase 0 documentation gate accepted for limited Phase 1 offline foundation. Owner authorizes Python 3.12, src layout, uv, setuptools, pytest, Ruff, mypy, Windows/Linux CI and required foundation dependency installation. Exact compatible versions to be pinned and documented. No source ports until rights verified; synthetic fixtures only. Detailed risk policies, runtime evidence, storage selection, platform topology and deployment remain gated. No broker connections or orders. Phase 2 requires separate approval.
