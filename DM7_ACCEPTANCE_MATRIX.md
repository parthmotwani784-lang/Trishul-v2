# DM-7 acceptance matrix

Design status is owner approval pending. The runtime rows below are future
qualification criteria. Existing evidence is independently scoped.

| Requirement | Design evidence | Future acceptance proof |
|---|---|---|
| Preserve prior freezes | [DM-6 freeze record](DM6_OFFLINE_FREEZE_RECORD.md) and unchanged DM-1 through DM-6 lineage | Match the 700 source and 702 installed-wheel regression cases. Verify credential isolation, protected retirement, receipt holds, version history and execution-disabled defaults. |
| Unified shell and existing monitor | [Architecture](DM7_ARCHITECTURE.md) and sources at `159b221` and `add6756` | Actual browser monitoring, management and Launcher tabs. Verify existing scoped read results, unsupported verbs and logout/reload. Prior read-only viewer still works under its existing boundary. |
| Scoped controls and data | [Security design](DM7_SECURITY_DESIGN.md) and DM-3 receipts/session precedent | Separate grants and recent auth for start and stop. Reject missing, split-dimension, wrong profile or withdrawn grants. Cross-profile audit and receipt isolation. No state changes on GET. |
| Bounded, secure hosting | DM-3 exact admission plus proposed package allowlist | Test verified HTTPS, exact Host/Origin, CSRF, CSP and allowed packaged assets. Reject unlisted assets, unknown routes and unsupported verbs. Prove no network listener expansion. |
| Safe readiness and diagnostics | `run_preflight`, `ModuleView`, source pin evidence in [reuse matrix](DM7_REUSE_MATRIX.md) | Missing package or wrong CPython/filesystem/trust blocks start. Test optional degradation, side-effect-free allowlisted diagnostic imports, unchanged fixture state, stale/wrong-generation snapshots and fail-closed required evidence. |
| Exclusive ownership | Existing OS locking plus persistent-file correction proposal | Concurrent CLI/UI startup, release/reacquire handoff, same-root aliases, stale PID, root changed underneath an owner, duplicate instances and old/wrong owner refusal. Test Windows and Linux with disposable roots. |
| Crash and original recovery | DM-3 original claims plus proposed owner evidence | Kill fixture at boundaries before claim commit, after claim, after lock, after child creation, before readiness publication, after fence, during protected drain, after owner completion and before management receipt. Verify no re-effect, unknown hold retention and exact lookup completion. |
| Owned process teardown | Launcher worker handles and proposed continuity binding | Simulate PID reuse, stale generation, orphaned child and sibling processes. Verify no broad cleanup, exact generation enforcement, bounded cold-child teardown, and lock release only after quiescence proof. |
| Fail-closed admission with protection | Existing A24 fixture and separately gated Phase 7.7/Guardian/SHIVA authority | Fence reserve, prepare, permit and final dispatch races. Preserve authorized protection and reconciliation with unresolved orders, stale authority, open obligations and health failures. Confirm loss of lease does not get treated as a safe stop. Operational control remains gated until this authority is independently qualified. |
| Resource and health isolation | Existing bounded observer/cache and DM-3 admission controls | Use bounded synthetic queues, small fixtures, deliberately slow snapshots and hanging cold workers. Verify state ages and health reason codes, memory/queue bounds, notification drain outcomes, and independent protective continuity. |
| Build and rollback | [Implementation plan](DM7_IMPLEMENTATION_PLAN.md) | Reproducible wheel/import provenance on CPython 3.14.11, strict mypy, Ruff, formatting, dependency lock and actual browser checks. Rehearse static-shell rollback and refuse writer downgrade when original outcomes remain held. |
| Deferred capabilities remain unavailable | [DM-6 remaining delegates](DM6_REMAINING_DELEGATE_MATRIX.md) | UI and API exercise absence of budget apply, pending delegate writes, native-provider actions, runtime account lifecycle, broker/live modes, arbitrary processes and unapproved research. |

The design review verifies documents, approved scope, source lineage and
archive checksums. It contributes no new operational qualification.
