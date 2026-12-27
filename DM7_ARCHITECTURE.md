# DM-7 Launcher and Dashboard architecture

**Status** Proposed for owner design approval. Starting point is the
[DM-6 offline freeze](DM6_OFFLINE_FREEZE_RECORD.md) at `6b43077`.
The [existing phase plan](DASHBOARD_MANAGEMENT_IMPLEMENTATION_PLAN.md)
defines the unified UI and documents launcher supervision. This review
designs the supervision boundary and approval gates. Any later code change
to Launcher supervision or enablement of a process control requires
explicit owner scope and an approved narrow authority decision.

## Component and authority boundaries

```mermaid
flowchart LR
    B[Browser dashboard shell] --> H[DM-3 same-origin HTTPS admission]
    H --> O[Read-only DashboardService and SnapshotSource]
    H --> M[DM-1 through DM-6 management routes]
    H --> L[Proposed scoped launcher control adapter]
    L --> S[Existing Launcher ownership and supervision]
    S --> E[Approved synthetic profile and owned services]
    S --> R[Owning runtime recovery interfaces]
    E --> O
    R --> O
```

The browser reuses the monitoring terminal and the account/module
management components under distinct monitoring, management and Launcher
tabs. Monitoring reuses DashboardService scoping and retains read-only
endpoints. Management remains on DM-3 session, grant and receipt paths.
Launcher status is an allowlisted projection through the Dashboard read
model. Launcher commands go through the management boundary to the designated
Launcher owner. Only the Launcher can attest process ownership, and only
the runtime can attest reconciliation, risk admission and protection.

There is one writer per approved Launcher profile and runtime storage
root. A separately scoped management endpoint can start or stop the approved
fixture via the existing owner only after its contract is qualified. The
proposed control bridge stays reachable after a child exits so users can
read final status and original receipts. A local CLI or approved host
service bootstraps that bridge. The browser cannot bootstrap its own
server. The existing standalone viewer remains available under its
existing operating model.

## Dashboard controls and readiness

| Surface | Display or command | Admission and outcome |
|---|---|---|
| Launcher overview | Approved profile, instance generation, process state, degraded services, recovery and protection status, observation age | Read grant scoped to the profile. Use Launcher evidence for process state and authoritative observations for domain state. |
| Readiness details | Required and optional dependencies, reason, freshness, known missing evidence and recommended local action | Reuse redacted ReadinessReport and ModuleView projection. Display whether a check measures importability, liveness, recovery or authoritative readiness. |
| Run diagnostics | Bounded preflight against one approved profile | Read-only capability check. No runtime construction, lock acquisition, writable authoritative store, job or notification. |
| Start offline profile | One approved synthetic profile and expected instance generation | Explicit start grant and recent authentication. Persist original command, run preflight and acquire ownership. Report accepted, recovering, blocked, running offline or unknown. |
| Request safe stop | The exact owned instance and generation, with shutdown and protection summary | Separate stop grant and recent authentication. Use authoritative new-intake fence and drain status. Show incomplete protection or unresolved shutdown explicitly. |
| Inspect or recover request | Original operation and original profile scope | Appropriately scoped original lookup. Show result without restarting or stopping again. |

Initial integration can expose read-only status and diagnostics when those
paths qualify. Start and stop controls remain unavailable until the
ownership, recovery and protection prerequisites qualify. Pending requests
are isolated by profile, instance generation, operation kind and original
receipt. Session loss or reload does not clear the authoritative pending
state. Restart has no compound command in this proposal. A subsequent
start requires verified stop completion and fresh authorization. Force
stop, order actions, account lifecycle, broker/live modes, scheduler
activation and arbitrary process selection remain gated.

Report process liveness, dependency freshness, recovery and execution
availability as separate values. A healthy process, optional module
presence, stale snapshot or a zero exit code cannot authorize execution.
Keep the [DM-6 remaining delegate matrix](DM6_REMAINING_DELEGATE_MATRIX.md)
visible in availability decisions, including pending budget persistence,
other writers and runtime lifecycle.

## Dependency ordering

1. **Read-only preflight.** Resolve a server-registered local profile,
   executable and wheel identity, exact CPython 3.14.11, locked
   dependencies, synthetic storage class and root, fixture inputs,
   capacity, TLS assets and owned endpoints. Missing mandatory inputs
   block start. Optional modules can be degraded if the selected
   profile establishes their independence from authority and protection.
2. **Claim ownership and revalidate.** Claim the original start operation,
   acquire the existing OS startup lock and verify canonical root identity,
   current authority, dependencies and resource limits under the lock.
   Stage the owned instance and its readiness generation before child
   activation. Initial new intake stays closed.
3. **Recover under ownership.** Reuse A24, Guardian and SHIVA recovery
   boundaries. Establish or retain protective workers and reconcile
   outstanding obligations and intents. Require current, matching
   authority evidence before making changes to admission. Runtime code
   retains the final authorization check.
4. **Publish safe readiness.** Start bounded observation and the
   separately scoped management/read surface. Enable optional, reviewed
   fixture components only after dependency checks. The first candidate
   profile excludes research, native credential use, real feeds and broker
   adapters. Process readiness never changes account execution defaults.
5. **Shutdown.** Follow the protection-first sequence in the
   [security design](DM7_SECURITY_DESIGN.md). Retain the instance and
   pending operation until ownership and shutdown are positively verified.

See the [reuse matrix](DM7_REUSE_MATRIX.md) for current source limits and
the [implementation plan](DM7_IMPLEMENTATION_PLAN.md) for approval gates.
