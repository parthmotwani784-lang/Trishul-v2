# A11 — Prepared risk state and durable authorization

**Status** Proposed for independent review

**Revision** 0.1, 2026-12-14

**Decision owner** Project owner, with architecture, execution, and operations review

## Context

P7.5 moved much of policy evaluation outside the SQLite write transaction.
The shared portfolio still couples accounts through evidence lineage and headroom.
Full policy evaluation on a stale-proof fallback can extend a transaction that
also delays independently authorized protection.

## Proposed decision

- Keep SQLite v6 as the offline reference. Build a bounded, replaceable
  per-account read projection from one committed database snapshot. Link each
  projection to the account and approved-policy versions, the checkpoint,
  session fence, and Guardian head. Refresh peer inputs whenever their scoped
  version changes. Expired projections or unknown scope refuse new risk.
- Run strategy, sizing, frame, news and operational evidence checks for each
  signal. Pre-encode reservation artifacts only after those checks. Reuse
  them for the same validated in-process request.
- Recheck authority and allocate in deterministic portfolio/account order
  in one durable transaction. Rebase a peer proof only for covered,
  monotonic cash consumption with no portfolio membership rules. Return
  explicit invalidation on other changes. Reconcile uncertain outcomes by
  the original request.
- Retain an independent reserved queue for authorized protection. Submit
  an intact regular batch as one job. Protection can pass waiting regular
  work between jobs. Active transactions retain their place and an active
  batch can exceed the illustrative protection deadline.

## Alternatives considered

A live projection service, smaller independently committed batches, native
code, free-threaded deployment, and a PostgreSQL migration each change the
evidence or operating model. The current proposal keeps those decisions open.
The accepted synchronous evaluator remains available for oracle comparisons,
operational policy holds, and rollback.

## Acceptance and owner approval

Review the [P7.6 specification](../specifications/PHASE_07_6_HOT_PATH.md)
and [measurement results](../research/PHASE_07_6_HOT_PATH_RESULTS.md).
The prototype requires representative admitted throughput, sustained
protective service, restart and recovery evidence, and equivalent policy
hold semantics before replacing any accepted entry point. Production use,
backend selection, and Phase 8 require explicit owner authorization.
