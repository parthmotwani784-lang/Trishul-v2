# A05 — Security, scoped access and environment promotion

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with security and operations review

## Context

D06/D11/D12/D16 and the Phase 0 security review. Bridge trust, environment configuration and account authority are incomplete. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Authenticate execution endpoints and authorize actor, action, environment and account scope. Bind adapter identity and scoped revocable credentials to the current session. Use protected local or network transport and reject unsupported authentication at startup.
- Keep secrets outside source and logs with environment-specific injection and least privilege. Use synthetic identifiers and protected retention. Review certificate, rotation, revocation, permissions and auditing independently of the adapter's application rules.
- Separate research/compiler workers from execution accounts, credentials and network capability. Make the dashboard read-only by default. Separate job submission roles from cancel/reset/activation powers.
- Use explicit offline, demo and live capabilities. Offline cannot initialize trading SDKs or reach broker endpoints. Paper simulation and demo broker capabilities are distinct. Canary is demo-only until separate live authorization, and a release approval grants no broker permissions by itself.

## Alternatives considered

Loopback or unchecked metadata can be useful low-risk boundaries for inert testing. Neither asserts production caller identity. OS-bound local authentication and remote mTLS are possible adapter-specific choices.

## Consequences and unresolved details

Separate identities and deployment roots increase operational administration. Document who may grant, revoke and review permissions and who can access audit records.

## Acceptance and owner approval

Threat-model review, configuration denial, wrong-environment, stale/revoked scope and account mismatch tests, research isolation and redacted logging. Approve promotion criteria and emergency authorization before connecting any platform.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
