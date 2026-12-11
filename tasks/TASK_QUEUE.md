# Task queue

Only CURRENT_TASK.md may authorize work. Governance and owner approval gates take precedence. Never auto-advance.

| ID | Task | State |
|---|---|---|
| P0.5 | Audit closure and proposed ADRs | ACCEPTED — documentation |
| P1 | Repository foundation | ACCEPTED — merged |
| P2 | Core contracts | READY — authorized |
| P3 | Data Factory — real Dukascopy and MT5 historical data | PLANNED; blocked on Phase 2 acceptance and scope authorization |
| P4–P16 | Remaining roadmap | BLOCKED: preceding gates |

See docs/ROADMAP.md for scope. Architect publishes next task after owner authorization.


## Owner authorization — 2026-12-11

A01–A10 architecture directions approved. Phase 0 documentation gate accepted for limited Phase 1 offline foundation. Owner authorizes Python 3.12, src layout, uv, setuptools, pytest, Ruff, mypy, Windows/Linux CI and required foundation dependency installation. Exact compatible versions to be pinned and documented. No source ports until rights verified; synthetic fixtures only. Detailed risk policies, runtime evidence, storage selection, platform topology and deployment remain gated. No broker connections or orders. Phase 2 requires separate approval.


## Owner acceptance — Phase 1
Owner accepted Phase 1 and authorized Phase 2 core contracts/events with Pydantic and required offline tests. Reviewed head c53d06e75d3ea49dfadd3eae6209997f3e07bfb0; CI run 48844863938 successful on Windows/Linux; PR #1 merged at 55930f597bb5c93128f6cf5ebc8883c88dcde4df. Windows egress rules are executable-scoped, not a production sandbox. Cross-platform wheel byte identity not established. No broker connections, legacy ports or later phases authorized.


Phase 3 revised plan: [P3_DATA_FACTORY.md](P3_DATA_FACTORY.md). Real historical data for research; synthetic fixtures for offline CI. No change to current execution authorization.
