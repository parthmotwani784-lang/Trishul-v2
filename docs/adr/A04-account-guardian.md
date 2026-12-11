# A04 — Account Guardian and protective authority

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with risk and operations review

## Context

D08/D10/D12/D13. Existing realized-loss checks, transient kill flags and floating enforcement gaps cannot establish a continuous guardian. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Use an independent logical guardian per account, observing equity, cumulative and floating losses, exposure, margin, snapshot freshness, connectivity and broker-event continuity. Keep monitoring operational when research/dashboard fails.
- Deny new risk when required input, authorized state, rule or session identity is unknown or stale. Persist account and strategy kill latches with triggering evidence and revision. Apply the latch through every open-risk path, including reconnect.
- Treat cancel and protective exits as separately scoped, auditable operations. Evaluate intent and exposure effect and forbid exposure-increasing reversals under protective authorization. Keep requests idempotent and use bounded retries after verified reconciliation.
- Reconcile on restart before reopening. Require explicit authorized reset, a valid account snapshot and resolved ambiguous state. Agree on close-versus-hold behavior and escalation if protective orders cannot be confirmed.

## Alternatives considered

A strategy-local kill flag alone fails to cover every entry path. A single fleet-wide kill action can complement per-account ownership but has separate authorization and failure scope.

## Consequences and unresolved details

New-risk denial can reduce availability during outages. Unconfirmed protective outcomes must remain visible and cannot erase the latch.

## Acceptance and owner approval

Inject floating-only breach, stale feed, wrong identity, malformed response, disconnection, partial close, lost acknowledgement, crash and operator reset. Confirm denies and emergency rights are independent and evidence is durable.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
