# A02 — Account-affine execution topology

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with execution and operations review

## Context

D06/D10/D15. Existing routing selects a logical account but does not bind every send to that account's terminal. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Bind each isolated execution worker and persistent session to environment, broker, server and account. Obtain authoritative snapshots from the same bound session. Route concurrently across accounts with ordered transitions per account where causality requires it.
- Issue monotonically versioned leases for session ownership. Revalidate identity and the current lease on reconnect and immediately before dispatch. Fence old workers. Deny new risk for stale, wrong-account or unrecognized sessions.
- Dispatch only A01-committed authorized intents and retain tracking through partial, delayed or unknown acknowledgements. Do not perform an unconstrained retry after uncertain transmission. Use reconciliation to decide release, resumption or operator escalation.
- Use separate terminal processes per account as a topology candidate. Persistent sessions are conditional on supported adapter behavior. Agree on restart supervision and lease expiry before a broker-facing trial.

## Alternatives considered

A global MT5 binding or switching the active account inside one worker is easier initially and leaves isolation unverified. An independently authenticated adapter process per account gives stronger fault boundaries with additional operations.

## Consequences and unresolved details

Process/session count affects host capacity. Identity and lease freshness checks consume dispatch budget and are part of correctness. Platform limits remain unverified.

## Acceptance and owner approval

Run two fake terminals with identical symbols and different accounts, simultaneous dispatch, reconnect to wrong account, stale worker fencing, delayed ACK, and recovery isolation. Demo topology requires separate owner approval and identity proof.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
