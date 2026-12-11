# A08 — Immutable artifact and rule approval

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with research, risk and security review

## Context

D04/D05/D14. Current strategy cards and rule file publication do not establish immutable provenance and revocable execution eligibility. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Store strategy builds, validation evidence and canonical rule versions as content-addressed immutable revisions. Record upstream licenses, digests, exact staged data and the signed or otherwise attributable approval record.
- Separate research approval from environment activation. Use explicit effective dates, activation, revocation and rollback events. Rollback selects a still-approved immutable revision and records the reason and scope.
- Check digest integrity, active scope and revocation at risk/dispatch decision boundaries. If approval data is stale or unavailable, deny new risk. Preserve independent protective authority and auditability.
- Log outcomes with immutable identifiers and evidence links. Candidate, revoked and superseded records remain available for traceability under the approved retention policy.

## Alternatives considered

Mutable YAML and in-place strategy directory updates are convenient for research, but they cannot guarantee execution of the reviewed digest.

## Consequences and unresolved details

Approval availability and cache invalidation affect risk uptime. Signing technology, keys, retention and emergency revocation latency are open.

## Acceptance and owner approval

Prove mutated artifact, stale approval, wrong environment, revocation race and rollback behavior with offline fixtures. Risk and research owners approve authorities and evidence retention.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
